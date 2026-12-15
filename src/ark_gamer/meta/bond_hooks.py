"""Prep/economy hooks of regulation bonds.

Ported from the bundled Stronghold-Protocol 0.4.0 reference implementation
(``server/sim/content/bonds/addon/meta.js``).  Only hooks the Python match can
execute are modeled; battle-side bond effects stay in ``simulator.effects``.

The helpers at the bottom project the battle-side numbers that the reference
battle implementation reads (``server/sim/content/bonds/regulation.js``:
``installIberia`` / ``installLethania`` / ``kjeragColdWind``) and the extra
member tier gated by ``ex_bond_char_cnt`` (``core.js`` ``reached``).  The
simulator's wave exporter already feeds the exported ``coldWind`` device from
the same three storm fields, but no deterministic battle schedules the gusts
and the cold→freeze pairing itself, so those keys stay ``partial`` in the
coverage report; the extra tier is read but no combat effect consumes it yet.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..data.bond_keys import SUPPORTED_BOND_BUFF_KEYS
from ..data.stronghold_data import StrongholdData

# Battle-side blackboard prefixes of the season bonds handled below.
_IBERIA_SPEED = "act3autochess_bond_eff_iberia[enemy][speed]"
_LETHANIA = "act3autochess_bond_eff_lethania[enemy]"
# 谢拉格 6-member cold wind (devices.js ``kjeragColdWind``): the bond effect
# blackboard keeps these under their own namespace.
_KJERAG_STORM = "bond_eff_kjerag[storm]"


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class BondBuff:
    key: str
    bb: dict[str, Any]


def _effect_bb(effect: Any) -> dict[str, Any]:
    """Merged blackboard of one ``effects.json`` record.

    The reference ``bbOf`` prefers the bond record and falls back to the effect
    record, so a band that swaps the effect id still finds the parameters.  The
    flat ``params`` map repeats them and wins here; the bond record is merged on
    top of this by :meth:`BondHooks._merged_bb`.
    """

    if not isinstance(effect, dict):
        return {}
    merged: dict[str, Any] = {}
    for buff in effect.get("buffs") or []:
        if not isinstance(buff, dict):
            continue
        bb = buff.get("bb")
        if isinstance(bb, dict):
            merged.update(bb)
        strings = buff.get("bbStr")
        if isinstance(strings, dict):
            merged.update(strings)
    params = effect.get("params")
    if isinstance(params, dict):
        merged.update(params)
    return merged


@dataclass(frozen=True)
class KjeragStorm:
    """谢拉格 6 人寒风 battle parameters (``kjeragColdWind``).

    Reference: 0.4.2 ``server/sim/content/devices.js`` ``startColdWind`` plus
    ``server/sim/battle/status.js``.  The first gust lands ``interval`` seconds
    after battle start (``startColdWind`` falls back to ``interval`` when no
    separate first delay is given) and repeats every ``interval`` seconds.  A
    gust applies the ``cold`` (寒冷) status for
    ``base_time + time_per_stack × live bond layers`` seconds to every deployed,
    alive, non-hidden enemy on the field — no damage and no move-speed slow.
    A cold enemy that is hit by cold again pairs into ``freeze`` lasting the
    longer of the two cold spans, so the wind alone chains freezes.  The wind
    only runs on the bond's upper (6-member) tier, not per layer.
    """

    interval: float
    base_time: float
    time_per_stack: float

    @property
    def enabled(self) -> bool:
        """``startColdWind`` needs a positive interval and cold duration."""

        return self.interval > 0 and (self.base_time > 0 or self.time_per_stack > 0)

    @property
    def first_gust(self) -> float:
        """Seconds from battle start to the first gust."""

        return max(0.0, self.interval)

    def duration(self, layers: int) -> float:
        """Cold seconds at ``layers`` live 谢拉格 bond layers."""

        return max(0.0, self.base_time + self.time_per_stack * max(0, int(layers)))

    def gust_times(self, until: float) -> tuple[float, ...]:
        """Return the deterministic gust instants through ``until`` seconds."""

        if not self.enabled or until < self.first_gust:
            return ()
        count = int((float(until) - self.first_gust) // self.interval) + 1
        return tuple(self.first_gust + index * self.interval for index in range(count))

    def apply_gust(
        self,
        time_s: float,
        layers: int,
        *,
        cold_until: float = -1.0,
        freeze_until: float = -1.0,
    ) -> tuple[float, float]:
        """Apply one wind gust to an enemy's cold/freeze timers.

        A second gust while cold is active creates freeze, matching the
        reference status pairing.  The returned timers are absolute seconds.
        """

        if not self.enabled:
            return cold_until, freeze_until
        duration = self.duration(layers)
        if duration <= 0:
            return cold_until, freeze_until
        new_cold_until = max(float(cold_until), float(time_s) + duration)
        new_freeze_until = float(freeze_until)
        if float(cold_until) > float(time_s):
            new_freeze_until = max(new_freeze_until, float(time_s) + duration)
        return new_cold_until, new_freeze_until


class BondHooks:
    """Prep-side hooks of one bond, parsed from ``data/bonds.json``."""

    def __init__(
        self,
        data: StrongholdData,
        bond_id: str,
        *,
        effect_id: str | None = None,
    ) -> None:
        self.data = data
        self.bond_id = bond_id
        rows: list[BondBuff] = []
        raw = data.bonds.get(bond_id)
        if isinstance(raw, dict):
            for buff in raw.get("buffs") or []:
                if not isinstance(buff, dict):
                    continue
                bb = buff.get("bb")
                merged = dict(bb) if isinstance(bb, dict) else {}
                strings = buff.get("bbStr")
                if isinstance(strings, dict):
                    merged.update(strings)
                rows.append(BondBuff(key=str(buff.get("key") or ""), bb=merged))
        self.buffs = tuple(rows)
        self.effect_id = (
            effect_id
            if effect_id is not None
            else (str(raw.get("effectId") or "") if isinstance(raw, dict) else "")
        )
        self.effect_bb = _effect_bb(data.effects.get(self.effect_id)) if self.effect_id else {}

    # ------------------------------------------------------------------ metadata
    @property
    def supported_keys(self) -> tuple[str, ...]:
        return tuple(
            sorted({buff.key for buff in self.buffs if buff.key in SUPPORTED_BOND_BUFF_KEYS})
        )

    @property
    def unsupported_keys(self) -> tuple[str, ...]:
        return tuple(
            sorted({buff.key for buff in self.buffs if buff.key not in SUPPORTED_BOND_BUFF_KEYS})
        )

    def _buff(self, key: str) -> dict[str, Any]:
        for buff in self.buffs:
            if buff.key == key:
                return buff.bb
        return {}

    @property
    def thresholds(self) -> tuple[int, ...]:
        """Member thresholds of the bond record, ascending.

        ``ex_bond_char_cnt`` is deliberately absent: the extra tier is a
        separate gate, not one more entry in this list.
        """

        raw = self.data.bonds.get(self.bond_id)
        if not isinstance(raw, dict):
            return ()
        values = raw.get("thresholds")
        if isinstance(values, list):
            return tuple(sorted(int(value) for value in values if isinstance(value, (int, float))))
        active_count = raw.get("activeCount")
        return (int(active_count),) if isinstance(active_count, (int, float)) else ()

    # ------------------------------------------------------------------ 助力 deputShip
    def activated_layers(self, tier: int) -> int:
        """Layers every active bond gains at prep end (助力)."""

        bb = self._buff("bond_activated_add_layer")
        if not bb:
            return 0
        if tier >= 2 and "more_layer" in bb:
            return max(0, _int(bb.get("more_layer"), 0))
        return max(0, _int(bb.get("layer"), 0))

    # ------------------------------------------------------------------ 远见 visiShip
    def layer_coin(self) -> tuple[int, int]:
        """``(every N layers, coins)`` of ``bond_layer_gain_coin``."""

        bb = self._buff("bond_layer_gain_coin")
        step = _int(bb.get("layer"), 0)
        count = _int(bb.get("count"), 0)
        if step <= 0 or count <= 0:
            return 0, 0
        return step, count

    def discount_tiers(self) -> list[int]:
        """Layer thresholds of the permanent shop discount, ascending."""

        bb = self._buff("bond_goods_disc_tier2")
        raw = bb.get("layer_list")
        if isinstance(raw, str):
            values = [_int(piece.strip(), -1) for piece in raw.split(",")]
        elif isinstance(raw, list):
            values = [_int(piece, -1) for piece in raw]
        else:
            values = []
        return sorted(value for value in values if value >= 0)

    def discount_amount(self) -> int:
        return max(0, _int(self._buff("bond_goods_disc_tier2").get("discount"), 0))

    # ------------------------------------------------------------------ 奇迹 miraShip
    def mira_free_chance(self, layers: int) -> float:
        bb = self._buff("bond_refresh_shop_next_free")
        if not bb:
            return 0.0
        return max(
            0.0,
            min(
                1.0, _float(bb.get("baseprob"), 0.0) + _float(bb.get("prob"), 0.0) * max(0, layers)
            ),
        )

    def mira_force_tier_layer(self) -> int:
        """From this many layers every manual refresh forces a shop-tier chess."""

        return max(0, _int(self._buff("bond_layer_shop_same_tier").get("layer"), 0))

    # ------------------------------------------------------------------ battle-side parameters
    # The reference battle installers read these fields from the same
    # ``env_gbuff_new`` records.  ``bond_keys.SUPPORTED_BOND_BUFF_KEYS`` only
    # lists the prep keys, so coverage keeps these honest until the simulator
    # consumes the projections below.

    def _merged_bb(self) -> dict[str, Any]:
        """Effect record then bond buffs, the bond record winning.

        The reference ``bbOf`` reads the bond record first and falls back to the
        effect record (a band can swap the effect id).  Keeping the effect
        record as the base gives the same answer for this season's records and
        still resolves an effect-only key such as 炎's old ``ex_bond_char_cnt``.
        """

        merged = dict(self.effect_bb)
        for buff in self.buffs:
            merged.update(buff.bb)
        return merged

    def _battle_value(self, *keys: str, default: float) -> float:
        """First present key among ``keys`` (prefixed then unprefixed)."""

        bb = self._merged_bb()
        for key in keys:
            if key in bb:
                return _float(bb[key], default)
        return default

    def iberia_slow(self) -> tuple[int, float, float]:
        """``(stack cap, duration seconds, move-speed delta per stack)``.

        ``speed.max_stack_cnt`` caps the slow stacks an enemy can carry and
        ``speed.speed_duration`` refreshes the debuff on every hit; the move
        multiplier is ``max(0, 1 + move_speed * stacks)`` (reference
        ``installIberia``).  This is an enemy-side battle input, not a bond
        layer cap.
        """

        cap = max(0, _int(self._battle_value(f"{_IBERIA_SPEED}.max_stack_cnt", default=20)))
        duration = max(0.0, self._battle_value(f"{_IBERIA_SPEED}.speed_duration", default=10.0))
        move = self._battle_value(f"{_IBERIA_SPEED}.move_speed", default=-0.04)
        return cap, duration, move

    def iberia_slow_multiplier(self, stacks: int) -> float:
        """Move multiplier after ``stacks`` slow stacks, clamped by the cap."""

        cap, _duration, move = self.iberia_slow()
        effective = min(cap, max(0, int(stacks)))
        return max(0.0, 1.0 + move * effective)

    def lethania_attack_bonus(self, layers: int) -> float:
        """ATK bonus of a Lethania member: ``atk_base + atk_per_stack * layers``."""

        base = self._battle_value(f"{_LETHANIA}.atk_base", "atk_base", default=0.0)
        per_stack = self._battle_value(f"{_LETHANIA}.atk_per_stack", "atk_per_stack", default=0.0)
        return base + per_stack * max(0, int(layers))

    def lethania_power_count(self) -> int:
        """Distinct-member threshold that unlocks the upgraded summons."""

        return max(
            0,
            _int(
                self._battle_value(
                    f"{_LETHANIA}.power_bond_char_cnt", "power_bond_char_cnt", default=0
                )
            ),
        )

    def lethania_big_prob(self, layers: int) -> float:
        """Chance of the big summon: ``min(max, base + per_stack * layers)``.

        Requires the ally-summon probability roll, which the deterministic
        simulator does not implement yet.
        """

        base = self._battle_value(f"{_LETHANIA}.big_prob_base", "big_prob_base", default=0.0)
        per_stack = self._battle_value(
            f"{_LETHANIA}.big_prob_per_stack", "big_prob_per_stack", default=0.0
        )
        cap = self._battle_value(f"{_LETHANIA}.big_prob_max", "big_prob_max", default=1.0)
        return max(0.0, min(cap, base + per_stack * max(0, int(layers))))

    def lethania_summon_caps(self) -> tuple[int, int]:
        """Living-summon caps without / with the member threshold reached."""

        return (
            max(0, _int(self._battle_value(f"{_LETHANIA}.summon_cnt_max_1", default=10))),
            max(0, _int(self._battle_value(f"{_LETHANIA}.summon_cnt_max_2", default=20))),
        )

    # ------------------------------------------------------------------ 谢拉格 kjeragShip
    def kjerag_storm(self) -> KjeragStorm | None:
        """谢拉格 6 人寒风的参数; ``None`` when the record has no usable numbers.

        Reads ``bond_eff_kjerag[storm].interval`` / ``.base_time`` /
        ``.time_per_stack`` from the bond record, falling back to the
        ``bondeffect_kjerag`` record that carries the same three fields.
        """

        storm = KjeragStorm(
            interval=max(0.0, self._battle_value(f"{_KJERAG_STORM}.interval", default=0.0)),
            base_time=max(0.0, self._battle_value(f"{_KJERAG_STORM}.base_time", default=0.0)),
            time_per_stack=max(
                0.0, self._battle_value(f"{_KJERAG_STORM}.time_per_stack", default=0.0)
            ),
        )
        return storm if storm.enabled else None

    def kjerag_power_count(self) -> int:
        """Distinct members that unlock the cold wind (``power_bond_char_cnt``)."""

        return max(0, _int(self._battle_value("power_bond_char_cnt", default=0)))

    def kjerag_storm_ready(self, count: int) -> bool:
        """Whether ``count`` distinct 谢拉格 members start the cold wind."""

        need = self.kjerag_power_count()
        return need > 0 and self.kjerag_storm() is not None and int(count) >= need

    # ------------------------------------------------------------------ extra member tier
    def ex_bond_count(self) -> int:
        """``ex_bond_char_cnt``: members needed for the bond's extra upper tier.

        It is a tier past the listed ``thresholds`` (炎's 9-member tier, on top
        of its [3, 6]), not the ordinary power tier, so it is never folded into
        ``thresholds``/``tier``.  ``0`` means the record has no extra tier, and
        the reference then never reaches it on version data.
        """

        return max(0, _int(self._merged_bb().get("ex_bond_char_cnt"), 0))

    def ex_bond_reached(self, count: int, tier: int = 0) -> bool:
        """Whether the extra upper tier is reached.

        Mirrors ``core.js`` ``reached``: the member count must reach
        ``ex_bond_char_cnt``, or — when the count is also a listed threshold —
        the bond tier must already cover it.  A record without the key has no
        extra tier, unlike the ordinary ``power_bond_char_cnt`` gate.
        """

        need = self.ex_bond_count()
        if need <= 0:
            return False
        if max(0, int(count)) >= need:
            return True
        thresholds = self.thresholds
        if need in thresholds:
            return max(0, int(tier)) >= thresholds.index(need) + 1
        return False
