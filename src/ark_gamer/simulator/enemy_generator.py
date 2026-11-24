"""Deterministic enemy generation (the official RandomEnemyGenerater rules).

This is the Python counterpart of Stronghold-Protocol's
``server/match/waves.js``: a match seed drives the stage draw, the three (or,
in 规程 solo, two) training types, the 15-round type schedule and every
round's special/normal/elite pick.  The template spawn actions then replace
their placeholders and recompute counts/timing, exactly like the client.

The implementation is deliberately data-driven: it reads ``factions.json``,
``config.json``, ``waves.json`` and ``enemies.json`` and does not hard-code
act2/act3.  The PRNG and the seed derivation mirror ``server/sim/rng.js``
(mulberry32 + the same int32 hash), so a JS/Python pair with the same seed
produces the same picks.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Any

from ..data.stronghold_data import StrongholdData
from ..errors import DataValidationError

ACLOON = "enemy_9012_acloon"
DEFAULT_PLACEHOLDERS = {
    "N": {"slot": "N", "cls": "normal", "fly": False},
    "E": {"slot": "E", "cls": "elite", "fly": False},
    "S": {"slot": "S", "cls": "special", "fly": False},
    "NF": {"slot": "NF", "cls": "normal", "fly": True},
    "EF": {"slot": "EF", "cls": "elite", "fly": True},
    "SF": {"slot": "SF", "cls": "special", "fly": True},
}


def _f32(value: float) -> float:
    return struct.unpack("<f", struct.pack("<f", float(value)))[0]


def _imul(left: int, right: int) -> int:
    return ((left & 0xFFFFFFFF) * (right & 0xFFFFFFFF)) & 0xFFFFFFFF


def derive_seed(seed: int, salt: str) -> int:
    """Stronghold-Protocol / server/sim/rng.js ``deriveSeed``."""

    h = (int(seed) & 0xFFFFFFFF) ^ 0x85EBCA6B
    for ch in str(salt):
        h = _imul(h ^ ord(ch), 0x9E3779B1)
        h ^= h >> 13
    return h & 0xFFFFFFFF


class Rng:
    """mulberry32 with the helpers used by the generator."""

    def __init__(self, seed: int) -> None:
        self._state = (int(seed) & 0xFFFFFFFF) or 0x9E3779B9

    def state(self) -> int:
        return self._state

    def next(self) -> float:
        self._state = (self._state + 0x6D2B79F5) & 0xFFFFFFFF
        t = self._state
        t = _imul(t ^ (t >> 15), t | 1)
        t = (t ^ (t + _imul(t ^ (t >> 7), t | 61))) & 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296.0

    def int(self, limit: int) -> int:
        return int(self.next() * max(0, limit))

    def chance(self, probability: float) -> bool:
        return self.next() < probability

    def pick(self, values: list[Any]) -> Any:
        if not values:
            return None
        return values[min(len(values) - 1, self.int(len(values)))]

    def shuffle(self, values: list[Any]) -> list[Any]:
        for index in range(len(values) - 1, 0, -1):
            other = self.int(index + 1)
            values[index], values[other] = values[other], values[index]
        return values

    def weighted(self, pairs: list[tuple[Any, float]]) -> Any:
        total = sum(max(0.0, float(weight)) for _, weight in pairs)
        if total <= 0:
            return pairs[0][0] if pairs else None
        roll = self.next() * total
        for value, weight in pairs:
            roll -= max(0.0, float(weight))
            if roll < 0:
                return value
        return pairs[-1][0]


@dataclass(frozen=True)
class GeneratedSpawn:
    time: float
    enemy_key: str
    count: int
    interval: float
    route_index: int
    action_index: int
    slot: str | None = None
    bounty_id: str = ""
    bounty_coin: int = 0
    bounty_owner: str = ""


@dataclass(frozen=True)
class Bounty:
    """A 悬赏 card owned by one player."""

    bounty_id: str
    enemy_key: str
    count: int = 1
    coin: int = 0
    payout: str = "kill"
    owner: str = ""
    rounds: int = 1


@dataclass(frozen=True)
class GeneratedWave:
    template_id: str | None
    spawns: tuple[GeneratedSpawn, ...]
    pick: dict[str, Any] | None
    routes: tuple[dict[str, Any], ...] = ()


@dataclass(frozen=True)
class MatchWavesSetup:
    seed: int
    mode_id: str
    solo: bool
    stage_id: str | None
    factions: tuple[str, ...]
    boss_id: str | None
    hidden_boss_id: str | None
    type_slots: tuple[str, ...]
    picks: tuple[dict[str, Any] | None, ...] = field(default_factory=tuple)

    def pick(self, round_number: int) -> dict[str, Any] | None:
        if 1 <= round_number < len(self.picks):
            return self.picks[round_number]
        return None


def seed_from_battle_id(battle_id: str) -> int:
    """Recover the match seed from a battleId prefix.

    Format: ``<seed36>[-<matchNo36>].<round>.<seq>[.<fieldId>]``.
    """

    prefix = str(battle_id).split(".", 1)[0]
    seed36 = prefix.split("-", 1)[0]
    if not seed36:
        raise DataValidationError(f"battleId has no seed prefix: {battle_id!r}")
    try:
        return int(seed36, 36) & 0xFFFFFFFF
    except ValueError as exc:
        raise DataValidationError(f"battleId seed prefix is not base36: {battle_id!r}") from exc


def _generation(data: StrongholdData) -> dict[str, Any]:
    generation = data.factions.get("generation")
    return generation if isinstance(generation, dict) else {}


def _mode(data: StrongholdData, mode_id: str) -> dict[str, Any]:
    mode = data.config.get("modes", {}).get(mode_id)
    if not isinstance(mode, dict):
        raise DataValidationError(f"unknown mode {mode_id!r}")
    return mode


def _int_or(value: Any, default: int) -> int:
    return int(value) if isinstance(value, (int, float)) else default


def is_fly_key(data: StrongholdData, key: str) -> bool:
    raw = data.enemies.get(key)
    if not isinstance(raw, dict):
        return False
    if isinstance(raw.get("isFlyEnemy"), bool):
        return bool(raw["isFlyEnemy"])
    stats = raw.get("stats") or {}
    return str(stats.get("motion") or "").upper() == "FLY"


def attr_power(data: StrongholdData, key: str) -> float:
    raw = data.enemies.get(key)
    if not isinstance(raw, dict):
        return 0.0
    if isinstance(raw.get("attrPower"), (int, float)):
        return float(raw["attrPower"])
    stats = raw.get("stats") or {}
    factors = _generation(data).get("beFactors") or {}
    atk = _f32(float(stats.get("atk") or 0) * float(factors.get("atk", 5)))
    hp = _f32(float(stats.get("maxHp") or 0) * float(factors.get("hp", 1)))
    defense = _f32(float(stats.get("def") or 0) * float(factors.get("def", 3)))
    power = _f32(_f32(atk + hp) + defense)
    power = _f32(power + _f32(float(factors.get("res", 3)) * float(stats.get("res") or 0)))
    return power


def _be_factor(data: StrongholdData, key: str) -> float:
    raw = data.enemies.get(key) or {}
    value = raw.get("beFactor") if isinstance(raw, dict) else None
    return float(value) if isinstance(value, (int, float)) and value > 0 else 1.0


def round_half_even(value: float) -> int:
    floor = int(value // 1)
    fraction = value - floor
    if fraction == 0.5:
        return floor if floor % 2 == 0 else floor + 1
    return int(value + 0.5)


def replaced_count(data: StrongholdData, template_key: str, count: int, new_key: str) -> int:
    generation = _generation(data)
    minimum = max(1, _int_or(generation.get("minReplacedEnemyCount"), 1))
    maximum = max(minimum, _int_or(generation.get("maxReplacedEnemyCount"), 5))
    origin = _f32(
        _f32(float(count) * attr_power(data, template_key)) / _be_factor(data, template_key)
    )
    unit = _f32(attr_power(data, new_key) / _be_factor(data, new_key))
    if unit <= 0:
        return minimum
    ratio = _f32(origin / unit)
    return max(minimum, min(maximum, round_half_even(ratio)))


def _placeholder_map(data: StrongholdData) -> dict[str, dict[str, Any]]:
    placeholders = _generation(data).get("placeholders")
    if isinstance(placeholders, dict) and placeholders:
        return {str(key): value for key, value in placeholders.items() if isinstance(value, dict)}
    slots = data.factions.get("templateSlots")
    result: dict[str, dict[str, Any]] = {}
    if isinstance(slots, dict):
        for slot, key in slots.items():
            if slot in DEFAULT_PLACEHOLDERS and isinstance(key, str):
                result[key] = dict(DEFAULT_PLACEHOLDERS[slot])
    return result


def _entries(data: StrongholdData) -> list[dict[str, Any]]:
    entries = data.factions.get("entries")
    if not isinstance(entries, dict):
        return []
    result = [
        dict(entry)
        for entry in entries.values()
        if isinstance(entry, dict) and isinstance(entry.get("key"), str)
    ]
    result.sort(key=lambda entry: str(entry["key"]))
    return result


def _type_count(data: StrongholdData, type_id: str, solo: bool) -> int:
    types = data.factions.get("types") or {}
    row = types.get(type_id) if isinstance(types, dict) else None
    if not isinstance(row, dict):
        return 3
    if solo:
        value = row.get("countSingle")
        if isinstance(value, (int, float)) and value > 0:
            return int(value)
    value = row.get("count")
    return int(value) if isinstance(value, (int, float)) and value > 0 else 3


def _special_type_count(data: StrongholdData, solo: bool) -> int:
    generation = _generation(data)
    if solo:
        value = generation.get("specialEnemyNumSingle")
        if isinstance(value, (int, float)) and value > 0:
            return int(value)
    return _int_or(generation.get("specialEnemyNum"), 3)


def _first_half_max(data: StrongholdData) -> int:
    generation = _generation(data)
    return _int_or(
        generation.get("firstHalfMaxRound"), _int_or(generation.get("maxLevelCnt"), 15) // 2
    )


def make_type_schedule(
    data: StrongholdData,
    rng: Rng,
    factions: list[str] | tuple[str, ...],
    *,
    solo: bool,
) -> list[str]:
    generation = _generation(data)
    maximum = min(256, max(0, _int_or(generation.get("maxLevelCnt"), 15)))
    fill = generation.get("fillType") or generation.get("alwaysIncludedType") or "SPECIAL"
    slots: list[str] = []
    for type_id in factions:
        for _ in range(_type_count(data, type_id, solo)):
            if len(slots) >= maximum:
                break
            slots.append(type_id)
    while len(slots) < maximum:
        slots.append(str(fill))
    rng.shuffle(slots)
    return slots


def _pick_attached(
    data: StrongholdData,
    rng: Rng,
    values: Any,
) -> str | None:
    if not isinstance(values, list):
        return None
    keys = []
    for value in values:
        key = value.get("key") if isinstance(value, dict) else value
        if isinstance(key, str) and key in data.enemies and key != ACLOON:
            keys.append(key)
    return rng.pick(keys) if keys else None


def pick_round_entry(
    data: StrongholdData,
    rng: Rng,
    type_id: str,
    round_number: int,
    *,
    mode_id: str,
    solo: bool,
    _fallback: bool = False,
) -> dict[str, Any] | None:
    mode = _mode(data, mode_id)
    inactive = set(mode.get("inactiveEnemyKeys") or mode.get("inactiveEnemyKey") or [])
    half = round_number <= _first_half_max(data)
    candidates = [
        entry
        for entry in _entries(data)
        if entry.get("type") == type_id
        and bool(entry.get("firstHalf")) == half
        and entry.get("key") not in inactive
        and entry.get("key") in data.enemies
        and entry.get("key") != ACLOON
    ]
    if not candidates and type_id != "SPECIAL" and not _fallback:
        return pick_round_entry(
            data,
            rng,
            "SPECIAL",
            round_number,
            mode_id=mode_id,
            solo=solo,
            _fallback=True,
        )
    if not candidates:
        return None
    entry = rng.weighted([(item, float(item.get("weight") or 1)) for item in candidates])
    if not isinstance(entry, dict):
        return None
    key = str(entry["key"])
    return {
        "round": round_number,
        "type": str(entry.get("type") or type_id),
        "key": key,
        "normal": _pick_attached(data, rng, entry.get("N")),
        "elite": _pick_attached(data, rng, entry.get("E")),
        "fly": bool(entry.get("fly"))
        if isinstance(entry.get("fly"), bool)
        else is_fly_key(data, key),
        "firstHalf": half,
    }


def setup_match_waves(
    data: StrongholdData,
    seed: int,
    *,
    mode_id: str,
    solo: bool,
) -> MatchWavesSetup:
    mode = _mode(data, mode_id)
    rng = Rng(derive_seed(seed, "setup"))

    stage_pairs: list[tuple[str, float]] = []
    for stage_id in mode.get("stages") or []:
        stage = data.stages.get(stage_id)
        if not isinstance(stage, dict) or stage.get("active") is False:
            continue
        weight = stage.get("weight")
        if isinstance(weight, (int, float)) and weight > 0:
            stage_pairs.append((str(stage_id), float(weight)))
    stage_id = rng.weighted(stage_pairs) if stage_pairs else None
    if stage_id is None:
        active = sorted(
            str(key)
            for key, value in data.stages.items()
            if isinstance(value, dict) and value.get("active") is not False
        )
        stage_id = active[0] if active else None

    types = data.factions.get("types") or {}
    random_types = (
        sorted(
            str(type_id)
            for type_id, value in types.items()
            if isinstance(value, dict) and value.get("involveRandom")
        )
        if isinstance(types, dict)
        else []
    )
    rng.shuffle(random_types)
    chosen_order = random_types[: min(_special_type_count(data, solo), len(random_types))]
    factions = sorted(
        chosen_order,
        key=lambda type_id: int((types.get(type_id) or {}).get("sortId") or 9),
    )

    boss_id = (
        rng.weighted(
            [(str(key), float(value)) for key, value in (mode.get("bossWeights") or {}).items()]
        )
        if isinstance(mode.get("bossWeights"), dict)
        else None
    )
    hidden_boss_id = (
        rng.weighted(
            [
                (str(key), float(value))
                for key, value in (mode.get("hiddenBossWeights") or {}).items()
            ]
        )
        if isinstance(mode.get("hiddenBossWeights"), dict)
        else None
    )

    schedule_rng = Rng(derive_seed(rng.state(), "waves:schedule"))
    # The schedule uses the shuffled pick order; the published factions list
    # is sorted by sortId (the client's briefing order).
    type_slots = make_type_schedule(data, schedule_rng, chosen_order, solo=solo)
    picks: list[dict[str, Any] | None] = [None]
    for round_number in range(1, len(type_slots) + 1):
        picks.append(
            pick_round_entry(
                data,
                schedule_rng,
                type_slots[round_number - 1],
                round_number,
                mode_id=mode_id,
                solo=solo,
            )
        )
    return MatchWavesSetup(
        seed=int(seed) & 0xFFFFFFFF,
        mode_id=mode_id,
        solo=solo,
        stage_id=stage_id,
        factions=tuple(factions),
        boss_id=boss_id,
        hidden_boss_id=hidden_boss_id,
        type_slots=tuple(type_slots),
        picks=tuple(picks),
    )


def _class_of(data: StrongholdData, key: str) -> str:
    fly = is_fly_key(data, key)
    raw = data.enemies.get(key) or {}
    rank = str(raw.get("rank") or "") if isinstance(raw, dict) else ""
    elite = rank == "ELITE"
    if fly:
        return "EF" if elite else "NF"
    return "E" if elite else "N"


def _template_id_for_round(
    data: StrongholdData,
    mode: dict[str, Any],
    setup: MatchWavesSetup,
    round_number: int,
) -> str | None:
    rounds = mode.get("rounds") or {}
    row = rounds.get(str(round_number)) if isinstance(rounds, dict) else None
    if not isinstance(row, dict):
        return None
    is_boss = round_number == mode.get("bossRound")
    is_hidden = round_number == mode.get("hiddenRound")
    if is_boss or is_hidden:
        templates = row.get("bossTemplates")
        if isinstance(templates, dict) and templates:
            wanted = setup.hidden_boss_id if is_hidden else setup.boss_id
            template = templates.get(wanted) if wanted else None
            if not isinstance(template, str):
                template = next(
                    (value for value in templates.values() if isinstance(value, str)),
                    None,
                )
            if isinstance(template, str):
                if setup.solo and not template.endswith("_s") and f"{template}_s" in data.waves:
                    template = f"{template}_s"
                elif not setup.solo and template.endswith("_s"):
                    base = template[:-2]
                    if base in data.waves:
                        template = base
                return template
    template = row.get("template")
    return str(template) if isinstance(template, str) else None


def template_spawns(
    data: StrongholdData,
    wave: dict[str, Any],
    pick: dict[str, Any] | None,
) -> list[GeneratedSpawn]:
    placeholders = _placeholder_map(data)
    result: list[GeneratedSpawn] = []
    for action_index, spawn in enumerate(wave.get("spawns") or []):
        if not isinstance(spawn, dict):
            continue
        action = str(spawn.get("action") or "SPAWN").upper()
        if action != "SPAWN":
            continue
        key0 = spawn.get("key") or spawn.get("enemyKey")
        if not isinstance(key0, str) or key0 == ACLOON:
            continue
        count = max(1, min(50, int(spawn.get("count") or 1)))
        interval = max(0.0, float(spawn.get("interval") or 0))
        time_s = max(0.0, float(spawn.get("time") or 0))
        route_index = int(spawn.get("routeIndex") or 0)
        window = count * interval
        key = key0
        tag = str(spawn.get("tag") or "")
        placeholder = None if tag in {"boss", "part"} else placeholders.get(key0)
        if placeholder and pick:
            new_key = (
                pick.get("key")
                if placeholder.get("cls") == "special"
                else pick.get("elite")
                if placeholder.get("cls") == "elite"
                else pick.get("normal")
            )
            if isinstance(new_key, str) and new_key in data.enemies:
                if is_fly_key(data, new_key) != bool(placeholder.get("fly")):
                    continue
                count = replaced_count(data, key0, count, new_key)
                interval = max(window / count, 0.05 * window) if count > 0 else 0.0
                key = new_key
        if key not in data.enemies:
            continue
        result.append(
            GeneratedSpawn(
                time=time_s,
                enemy_key=key,
                count=count,
                interval=interval if count > 1 else 0.0,
                route_index=route_index,
                action_index=action_index,
                slot=str(spawn.get("slot") or _class_of(data, key)),
            )
        )
    return result


def _route_for_motion(wave: dict[str, Any], fly: bool) -> int:
    routes = wave.get("routes") or []
    for index, route in enumerate(routes):
        if not isinstance(route, dict):
            continue
        motion = str(route.get("motion") or "").upper()
        if (fly and motion == "FLY") or (not fly and motion not in {"FLY", "E_NUM"}):
            return index
    return 0


def _bounty_host_index(
    data: StrongholdData,
    wave: dict[str, Any],
    fly: bool,
) -> int:
    slots = data.factions.get("templateSlots")
    slots = slots if isinstance(slots, dict) else {}
    want = slots.get("NF" if fly else "N")
    first = -1
    for index, spawn in enumerate(wave.get("spawns") or []):
        if not isinstance(spawn, dict):
            continue
        if str(spawn.get("action") or "SPAWN").upper() != "SPAWN":
            continue
        if first < 0:
            first = index
        if want and (spawn.get("key") or spawn.get("enemyKey")) == want:
            return index
    return first


def with_bounties(
    data: StrongholdData,
    round_number: int,
    wave: dict[str, Any],
    spawns: list[GeneratedSpawn],
    bounties: tuple[Bounty, ...],
) -> list[GeneratedSpawn]:
    """Insert bounty units into the host walker/flyer action and retime its window."""

    if not bounties:
        return spawns
    groups: dict[int, list[Bounty]] = {}
    for bounty in bounties:
        raw = data.enemies.get(bounty.enemy_key)
        if not isinstance(raw, dict):
            continue
        fly = is_fly_key(data, bounty.enemy_key)
        host_idx = _bounty_host_index(data, wave, fly)
        groups.setdefault(host_idx, []).append(bounty)
    result = list(spawns)
    for host_index, cards in groups.items():
        raw_spawns = wave.get("spawns") or []
        host_spawn: dict[str, Any] | None = (
            raw_spawns[host_index]
            if 0 <= host_index < len(raw_spawns) and isinstance(raw_spawns[host_index], dict)
            else None
        )
        pre_delay = max(0.0, float(host_spawn.get("time") or 0)) if host_spawn else 4.0
        window = 0.0
        if host_spawn:
            window = max(1, int(host_spawn.get("count") or 1)) * max(
                0.0, float(host_spawn.get("interval") or 0)
            )
        own = [spawn for spawn in result if spawn.action_index == host_index]
        own_markers: list[Bounty | None] = []
        for spawn in own:
            own_markers.extend([None] * spawn.count)
        marker_list: list[Bounty | None] = list(own_markers)
        bounty_markers: list[Bounty] = []
        for bounty in cards:
            bounty_markers.extend([bounty] * max(1, min(20, bounty.count)))
        for insertion_index, bounty_marker in enumerate(bounty_markers):
            marker_list.insert(
                int((insertion_index + 1) * len(marker_list) / (len(bounty_markers) + 1)),
                bounty_marker,
            )
        total = len(marker_list)
        step = max(window / total, 0.05 * window) if total > 0 and window > 0 else 0.0
        if total == 0:
            continue
        result = [spawn for spawn in result if spawn.action_index != host_index]
        index = 0
        while index < total:
            current_marker = marker_list[index]
            end = index + 1
            while end < total and marker_list[end] is current_marker:
                end += 1
            run = end - index
            time_s = pre_delay + index * step
            if current_marker is None:
                template = own[0] if own else None
                if template is not None:
                    result.append(
                        GeneratedSpawn(
                            time=time_s,
                            enemy_key=template.enemy_key,
                            count=run,
                            interval=step if run > 1 else 0.0,
                            route_index=template.route_index,
                            action_index=host_index,
                            slot=template.slot,
                        )
                    )
            else:
                result.append(
                    GeneratedSpawn(
                        time=time_s,
                        enemy_key=current_marker.enemy_key,
                        count=run,
                        interval=step if run > 1 else 0.0,
                        route_index=_route_for_motion(
                            wave, is_fly_key(data, current_marker.enemy_key)
                        ),
                        action_index=host_index,
                        slot=_class_of(data, current_marker.enemy_key),
                        bounty_id=current_marker.bounty_id,
                        bounty_coin=(
                            0
                            if current_marker.payout == "perfect"
                            else max(0, int(current_marker.coin))
                        ),
                        bounty_owner=current_marker.owner,
                    )
                )
            index = end
    result.sort(key=lambda spawn: (spawn.time, spawn.action_index))
    return result


def build_generated_wave(
    data: StrongholdData,
    setup: MatchWavesSetup,
    round_number: int,
    bounties: tuple[Bounty, ...] = (),
) -> GeneratedWave:
    mode = _mode(data, setup.mode_id)
    template_id = _template_id_for_round(data, mode, setup, round_number)
    wave = data.waves.get(template_id) if template_id else None
    if not isinstance(wave, dict):
        return GeneratedWave(template_id=template_id, spawns=(), pick=setup.pick(round_number))
    pick = setup.pick(round_number)
    return GeneratedWave(
        template_id=template_id,
        spawns=tuple(
            with_bounties(
                data,
                round_number,
                wave,
                template_spawns(data, wave, pick),
                bounties,
            )
        ),
        pick=pick,
        routes=tuple(route for route in wave.get("routes") or [] if isinstance(route, dict)),
    )
