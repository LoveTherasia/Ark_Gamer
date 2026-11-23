"""Parse stored Stronghold data into engine-facing effect models.

The game data stores effects as blackboard dictionaries (``bb``/``bbStr``).
This module keeps the raw values and extracts only the fields the deterministic
engine can execute: stat percentages, attack interval, target count, SP, and
damage type. Unknown fields stay in ``bb`` for future modeling; they are not
silently converted into invented values.
"""

from __future__ import annotations

from typing import Any

from .scenario import SimEffect, SimEnemySkill, SimSkill


def _numeric_bb(raw: Any) -> dict[str, float]:
    if not isinstance(raw, dict):
        return {}
    result: dict[str, float] = {}
    for key, value in raw.items():
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            result[str(key)] = float(value)
    return result


def _damage_type(*, desc: str, fallback: str | None = None) -> str | None:
    if "真实伤害" in desc:
        return "true"
    if "法术伤害" in desc:
        return "arts"
    if "物理伤害" in desc:
        return "phys"
    return fallback


def _first_number(bb: dict[str, float], *keys: str) -> float | None:
    for key in keys:
        if key in bb:
            return bb[key]
    return None


def skill_from_record(raw: dict[str, Any], *, active: bool = True) -> SimSkill:
    """Convert one ``chess.skills[]`` record into a ``SimSkill``."""

    bb = _numeric_bb(raw.get("bb"))
    desc = str(raw.get("desc") or "")
    trigger = raw.get("trigger") or {}
    sp_type = str(raw.get("spType") or "INCREASE_WITH_TIME")
    max_targets = _first_number(bb, "attack@max_target", "max_target", "max_targets")
    interval_pct = _first_number(bb, "base_attack_time")
    atk_scale = _first_number(bb, "attack@atk_scale", "atk_scale")
    hit_times = _first_number(bb, "attack@times", "times")
    stun = _first_number(bb, "attack@stun", "stun")
    freeze = _first_number(bb, "attack@freeze", "freeze")
    sleep = _first_number(bb, "attack@sleep", "sleep")
    fear = _first_number(bb, "attack@fear", "fear")
    slow = _first_number(bb, "attack@sluggish", "sluggish")
    cold = _first_number(bb, "attack@cold", "cold")
    levitate = _first_number(bb, "attack@levitate", "levitate")
    stun_prob = _first_number(bb, "attack@buff_prob", "attack@prob", "prob")
    range_grid_raw = raw.get("rangeGrid")
    range_grid = None
    if isinstance(range_grid_raw, list):
        range_grid = [
            (int(point[0]), int(point[1]))
            for point in range_grid_raw
            if isinstance(point, (list, tuple)) and len(point) >= 2
        ]
    return SimSkill(
        skill_id=str(raw.get("skillId") or "skill"),
        name=str(raw.get("name") or ""),
        level=max(1, int(raw.get("level") or 1)),
        skill_type=str(raw.get("skillType") or "MANUAL"),
        duration=max(0.0, float(raw.get("duration") or 0)),
        sp_cost=max(0.0, float(raw.get("spCost") or 0)),
        init_sp=max(0.0, float(raw.get("initSp") or 0)),
        max_charges=max(1, int(raw.get("maxChargeTime") or 1)),
        increment=max(0.01, float(raw.get("increment") or 1.0)),
        duration_type=str(raw.get("durationType") or "NONE"),
        prefab_id=str(raw.get("prefabId") or ""),
        description=desc,
        range_grid=range_grid,
        sp_type=sp_type,
        trigger=str(trigger.get("rawRule") or trigger.get("rule") or "DEFAULT"),
        bb=bb,
        damage_type=_damage_type(desc=desc),
        max_targets=max(1, int(max_targets or 1)),
        atk_pct=float(_first_number(bb, "atk") or 0),
        attack_interval_mult=max(0.05, 1.0 + float(interval_pct or 0)),
        atk_scale=max(0.0, float(atk_scale or 1)),
        hit_times=max(1, int(hit_times or 1)),
        stun_duration=max(0.0, float(stun or 0)),
        freeze_duration=max(0.0, float(freeze or 0)),
        sleep_duration=max(0.0, float(sleep or 0)),
        fear_duration=max(0.0, float(fear or 0)),
        slow_duration=max(0.0, float(slow or 0)),
        slow_mult=0.2,
        cold_duration=max(0.0, float(cold or 0)),
        levitate_duration=max(0.0, float(levitate or 0)),
        stun_prob=min(1.0, max(0.0, float(1.0 if stun_prob is None else stun_prob))),
        active=active,
    )


def select_skill(
    chess_raw: dict[str, Any],
    *,
    skill_name: str | None = None,
) -> SimSkill | None:
    """Pick the skill the observation shows, else the default skill."""

    skills = [s for s in chess_raw.get("skills") or [] if isinstance(s, dict)]
    if not skills:
        return None
    selected = None
    if skill_name:
        selected = next((s for s in skills if s.get("name") == skill_name), None)
    if selected is None:
        selected = next((s for s in skills if s.get("isDefault")), None)
    if selected is None:
        selected = skills[-1]
    return skill_from_record(selected)


def talent_effects(chess_raw: dict[str, Any]) -> list[SimEffect]:
    """Extract numeric talent/trait effects for one operator."""

    effects: list[SimEffect] = []
    trait = chess_raw.get("trait")
    if isinstance(trait, dict):
        bb = _numeric_bb(trait.get("bb"))
        if bb:
            effects.append(
                SimEffect(
                    source_id="trait",
                    name="trait",
                    desc=str(trait.get("desc") or ""),
                    kind="trait",
                    bb=bb,
                )
            )
    for index, talent in enumerate(chess_raw.get("talents") or []):
        if not isinstance(talent, dict) or talent.get("hidden"):
            continue
        bb = _numeric_bb(talent.get("bb"))
        if not bb:
            continue
        effects.append(
            SimEffect(
                source_id=f"talent:{index}:{talent.get('name') or ''}",
                name=str(talent.get("name") or f"talent-{index}"),
                desc=str(talent.get("desc") or ""),
                kind="talent",
                bb=bb,
            )
        )
    return effects


def equipment_effect(item_raw: dict[str, Any]) -> SimEffect | None:
    """Combine one item's numeric buffs into a single effect."""

    bb: dict[str, float] = {}
    strings: dict[str, str] = {}
    for buff in item_raw.get("buffs") or []:
        if not isinstance(buff, dict):
            continue
        bb.update(_numeric_bb(buff.get("bb")))
        for key, value in (buff.get("bbStr") or {}).items():
            if isinstance(value, str):
                strings[str(key)] = value
    if not bb:
        return None
    if strings.get("key") == "periodic_damage" and "damage" in bb:
        bb["self_damage_per_sec"] = bb.pop("damage")
    return SimEffect(
        source_id=str(item_raw.get("itemId") or item_raw.get("id") or ""),
        name=str(item_raw.get("name") or ""),
        desc=str(item_raw.get("desc") or ""),
        kind="equipment",
        bb=bb,
    )


def bond_effect(
    bond_raw: dict[str, Any],
    *,
    layers: float,
    active: bool,
) -> SimEffect | None:
    """Build a bond effect; layer-scaled base fields stay explicit."""

    if not active:
        return None
    bb = _numeric_bb(bond_raw.get("bb"))
    if not bb:
        return None
    return SimEffect(
        source_id=str(bond_raw.get("bondId") or ""),
        name=str(bond_raw.get("name") or ""),
        desc=str(bond_raw.get("desc") or ""),
        kind="bond",
        layers=max(0.0, float(layers)),
        bb=bb,
    )


_ENEMY_STAT_KEYS = {
    "atk",
    "max_hp",
    "def",
    "magic_resistance",
    "attack_speed",
    "move_speed",
    "block_cnt",
    "damage_resistance",
    "range_radius",
}


def _enemy_stat_bb(raw: Any) -> dict[str, float]:
    """Flatten namespaced enemy blackboards to the supported stat keys."""

    result: dict[str, float] = {}
    for key, value in _numeric_bb(raw).items():
        final = key.rsplit(".", 1)[-1]
        if final in _ENEMY_STAT_KEYS:
            result[final] = result.get(final, 0.0) + value
    return result


def enemy_talent_effects(enemy_raw: dict[str, Any]) -> list[SimEffect]:
    """Extract numeric enemy talents that the engine can execute."""

    effects: list[SimEffect] = []
    talents = enemy_raw.get("talents") or {}
    if not isinstance(talents, dict):
        return effects
    bb = _enemy_stat_bb(talents.get("bb"))
    if bb:
        effects.append(
            SimEffect(
                source_id="enemy-talents",
                name="enemy-talents",
                kind="enemy_talent",
                bb=bb,
            )
        )
    return effects


def enemy_skills(enemy_raw: dict[str, Any]) -> list[SimEnemySkill]:
    """Convert enemy skill records into timed attack/buff descriptors."""

    result: list[SimEnemySkill] = []
    for index, raw in enumerate(enemy_raw.get("skills") or []):
        if not isinstance(raw, dict):
            continue
        bb = _numeric_bb(raw.get("bb"))
        bb_str_raw = raw.get("bbStr")
        bb_str: dict[str, Any] = bb_str_raw if isinstance(bb_str_raw, dict) else {}
        summon_key = bb_str.get("enemy_key") or bb_str.get("summon_enemy_key")
        if not isinstance(summon_key, str):
            summon_key = None
        atk_scale = float(bb.get("atk_scale") or bb.get("damage_scale") or 1.0)
        stun = float(bb.get("stun") or bb.get("attack@stun") or 0.0)
        freeze = float(bb.get("freeze") or bb.get("attack@freeze") or 0.0)
        sleep = float(bb.get("sleep") or bb.get("attack@sleep") or 0.0)
        fear = float(bb.get("fear") or bb.get("attack@fear") or 0.0)
        slow = float(bb.get("sluggish") or bb.get("attack@sluggish") or 0.0)
        cold = float(bb.get("cold") or bb.get("attack@cold") or 0.0)
        levitate = float(bb.get("levitate") or bb.get("attack@levitate") or 0.0)
        prob = float(bb.get("prob") or bb.get("attack@prob") or 1.0)
        move_speed = float(bb.get("move_speed") or 1.0)
        result.append(
            SimEnemySkill(
                skill_id=str(raw.get("skillId") or raw.get("prefabKey") or f"enemy-skill-{index}"),
                prefab_key=str(raw.get("prefabKey") or ""),
                name=str(raw.get("name") or raw.get("prefabKey") or ""),
                cooldown=max(0.0, float(raw.get("cooldown") or 0.0)),
                init_cooldown=max(0.0, float(raw.get("initCooldown") or 0.0)),
                sp_cost=max(0, int(raw.get("spCost") or 0)),
                duration=max(0.0, float(raw.get("duration") or bb.get("duration") or 0.0)),
                atk_scale=max(0.0, atk_scale),
                max_targets=max(1, int(bb.get("max_target") or 1)),
                hit_times=max(1, int(bb.get("times") or 1)),
                stun=max(0.0, stun),
                freeze=max(0.0, freeze),
                sleep=max(0.0, sleep),
                fear=max(0.0, fear),
                slow=max(0.0, slow),
                slow_mult=0.2,
                cold=max(0.0, cold),
                levitate=max(0.0, levitate),
                stun_prob=min(1.0, max(0.0, prob)),
                damage=max(0.0, float(bb.get("damage") or 0.0)),
                atk_pct=float(bb.get("atk") or 0.0),
                def_pct=float(bb.get("def") or 0.0),
                max_hp_pct=float(bb.get("max_hp") or 0.0),
                attack_speed=float(bb.get("attack_speed") or 0.0),
                move_speed=max(0.01, move_speed),
                damage_resistance=min(1.0, max(0.0, float(bb.get("damage_resistance") or 0.0))),
                heal_ratio=max(0.0, float(bb.get("hp_ratio") or 0.0)),
                summon_key=summon_key,
                summon_count=max(1, int(bb.get("count") or bb.get("cnt") or 1)),
                bb=bb,
            )
        )
    return result


def band_effects(band_raw: dict[str, Any]) -> list[SimEffect]:
    """Extract only combat-stat buffs from a strategy (band) record."""

    effects: list[SimEffect] = []
    for index, buff in enumerate(band_raw.get("buffs") or []):
        if not isinstance(buff, dict):
            continue
        bb = _numeric_bb(buff.get("bb"))
        if not bb:
            continue
        effects.append(
            SimEffect(
                source_id=f"band:{index}",
                name=str(band_raw.get("name") or band_raw.get("bandId") or ""),
                desc=str(band_raw.get("desc") or ""),
                kind="band",
                bb=bb,
            )
        )
    return effects
