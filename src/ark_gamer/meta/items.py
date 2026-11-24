"""Equipment use, consume-on-equip, return and item merge."""

from __future__ import annotations

from typing import Any

from ..data.stronghold_data import StrongholdData
from .inventory import Inventory, Piece


class EquipmentSystem:
    def __init__(self, data: StrongholdData) -> None:
        self.data = data

    def equip(
        self,
        player: Any,
        inventory: Inventory,
        item_uid: int,
        operator_uid: int,
    ) -> dict[str, Any]:
        item = inventory.find(item_uid)
        operator = inventory.find(operator_uid)
        if item is None or operator is None or item.kind != "item" or not operator.is_chess:
            return {"ok": False, "reason": "bad_target"}
        raw = self.data.items.get(item.piece_id) or {}
        kind = str(raw.get("kind") or "")
        if kind == "consume_on_equip":
            inventory.remove(item_uid)
            self._apply_consume(player, operator, raw)
            return {"ok": True, "reason": None, "consumed": True}
        if not inventory.equip(item_uid, operator_uid):
            return {"ok": False, "reason": "equip_full"}
        return {"ok": True, "reason": None, "consumed": False}

    def _apply_consume(self, player: Any, operator: Piece, raw: dict[str, Any]) -> None:
        for buff in raw.get("buffs") or []:
            if not isinstance(buff, dict):
                continue
            key = str(buff.get("key") or "")
            raw_bb = buff.get("bb")
            bb: dict[str, Any] = raw_bb if isinstance(raw_bb, dict) else {}
            if key == "equip_destory_gain_random_coin":
                minimum = int(bb.get("min") or 1)
                maximum = int(bb.get("max") or minimum)
                player.funds += max(minimum, min(maximum, minimum))
            elif key == "use_equip_bond_layer":
                layers = int(bb.get("layer") or 0)
                raw_chess = self.data.chess.get(operator.piece_id) or {}
                for bond in raw_chess.get("bonds") or []:
                    player.bond_layers[str(bond)] = player.bond_layers.get(str(bond), 0) + layers

    def unequip(
        self,
        inventory: Inventory,
        operator_uid: int,
        item_id: str,
    ) -> bool:
        return inventory.unequip(operator_uid, item_id)

    def merge(self, inventory: Inventory) -> Piece | None:
        groups: dict[str, list[Piece]] = {}
        for item in inventory.all_items():
            if item in inventory.temp:
                continue
            raw = self.data.items.get(item.piece_id) or {}
            if not raw.get("mergeable") or raw.get("isGolden"):
                continue
            base = str(raw.get("baseId") or item.piece_id)
            groups.setdefault(base, []).append(item)
        for items in groups.values():
            if len(items) < 2:
                continue
            first = items[0]
            raw = self.data.items.get(first.piece_id) or {}
            golden_id = raw.get("upgradeChessId") or raw.get("goldenId")
            if not isinstance(golden_id, str) or golden_id not in self.data.items:
                continue
            for item in items[:2]:
                inventory.remove(item.uid)
            return inventory.add_item(golden_id, allow_temp=True)
        return None
