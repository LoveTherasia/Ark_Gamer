"""Prep/economy hooks of regulation bonds.

Ported from the bundled Stronghold-Protocol 0.4.0 reference implementation
(``server/sim/content/bonds/addon/meta.js``).  Only hooks the Python match can
execute are modeled; battle-side bond effects stay in ``simulator.effects``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..data.bond_keys import SUPPORTED_BOND_BUFF_KEYS
from ..data.stronghold_data import StrongholdData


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
