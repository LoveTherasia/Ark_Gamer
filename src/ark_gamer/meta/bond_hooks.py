"""Prep/economy hooks of regulation bonds.

Ported from the bundled Stronghold-Protocol 0.4.0 reference implementation
(``server/sim/content/bonds/addon/meta.js``).  Only hooks the Python match can
execute are modeled; battle-side bond effects stay in ``simulator.effects``.

The helpers at the bottom project the battle-side numbers that the reference
battle implementation reads (``server/sim/content/bonds/regulation.js``:
``installIberia`` / ``installLethania``).  They deliberately do not claim a
combat execution path: the deterministic simulator owns that, and until it
consumes them the corresponding keys stay ``unsupported``/``partial`` in the
coverage report.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..data.bond_keys import SUPPORTED_BOND_BUFF_KEYS
from ..data.stronghold_data import StrongholdData

# Battle-side blackboard prefixes of the two season bonds handled below.
_IBERIA_SPEED = "act3autochess_bond_eff_iberia[enemy][speed]"
_LETHANIA = "act3autochess_bond_eff_lethania[enemy]"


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


class BondHooks:
    """Prep-side hooks of one bond, parsed from ``data/bonds.json``."""

    def __init__(self, data: StrongholdData, bond_id: str) -> None:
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
        """All buff blackboards of this bond, later records winning."""

        merged: dict[str, Any] = {}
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
