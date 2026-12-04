"""Equipment use, consume-on-equip, return and item merge."""

from __future__ import annotations

from typing import Any

from ..data.stronghold_data import StrongholdData
from ..simulator.enemy_generator import Rng
from .inventory import Inventory, Piece
from .pool import SharedPool


class EquipmentSystem:
    def __init__(self, data: StrongholdData) -> None:
        self.data = data

    def equip(
        self,
        player: Any,
        inventory: Inventory,
        item_uid: int,
        operator_uid: int,
        *,
        rng: Rng | None = None,
        pool: SharedPool | None = None,
    ) -> dict[str, Any]:
        item = inventory.find(item_uid)
        operator = inventory.find(operator_uid)
        if item is None or operator is None or item.kind != "item" or not operator.is_chess:
            return {"ok": False, "reason": "bad_target"}
        raw = self.data.items.get(item.piece_id) or {}
        kind = str(raw.get("kind") or "")
        if kind == "consume_on_equip":
            inventory.remove(item_uid)
            self._apply_consume(player, inventory, operator, raw, rng=rng, pool=pool)
            return {"ok": True, "reason": None, "consumed": True}
        if not inventory.equip(item_uid, operator_uid):
            return {"ok": False, "reason": "equip_full"}
        return {"ok": True, "reason": None, "consumed": False}

    def _apply_consume(
        self,
        player: Any,
        inventory: Inventory,
        operator: Piece,
        raw: dict[str, Any],
        *,
        rng: Rng | None = None,
        pool: SharedPool | None = None,
    ) -> None:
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
            elif key == "use_equip_next_gold":
                count = max(0, int(bb.get("count") or 0))
                player.pending_funds = float(getattr(player, "pending_funds", 0.0) or 0.0) + count
            elif key == "gain_coin_when_round_start":
                count = max(0, int(bb.get("count") or 0))
                player.item_round_coins = int(getattr(player, "item_round_coins", 0) or 0) + count
            elif key == "use_equip_take_shop":
                self._take_shop_chess(player, inventory, max(1, int(bb.get("count") or 1)), rng)
            elif key == "equip_destory_first_bond_char":
                self._grant_first_bond(player, inventory, operator, bb, rng=rng, pool=pool)

    def _take_shop_chess(
        self,
        player: Any,
        inventory: Inventory,
        count: int,
        rng: Rng | None,
    ) -> None:
        shop = getattr(player, "shop", None)
        slots = getattr(shop, "slots", None)
        if not isinstance(slots, list):
            return
        for _ in range(min(10, count)):
            indices = [
                index
                for index, slot in enumerate(slots)
                if slot is not None and slot.kind == "chess" and not slot.sold
            ]
            if not indices:
                return
            index = rng.pick(indices) if rng is not None else indices[0]
            slot = slots[index]
            if slot is None:
                continue
            inventory.add_chess(slot.item_id, allow_temp=True)
            slots[index] = None

    def _grant_first_bond(
        self,
        player: Any,
        inventory: Inventory,
        operator: Piece,
        bb: dict[str, Any],
        *,
        rng: Rng | None,
        pool: SharedPool | None,
    ) -> None:
        if rng is None or pool is None:
            return
        raw_chess = self.data.chess.get(operator.piece_id) or {}
        bonds = [str(bond) for bond in raw_chess.get("bonds") or []]
        if not bonds:
            return
        bond = bonds[0]
        shop = getattr(player, "shop", None)
        level = int(getattr(shop, "level", 1) or 1)

        def matches(chess_id: str, _entry: dict[str, int]) -> bool:
            row = self.data.chess.get(chess_id) or {}
            return bond in (row.get("bonds") or [])

        for _ in range(min(10, max(1, int(bb.get("count") or 1)))):
            chosen = pool.roll(rng, max_tier=level, filter_fn=matches)
            if chosen is None:
                return
            piece = inventory.add_chess(str(chosen), allow_temp=True)
            if piece is not None:
                pool.take(str(chosen), 3 if piece.golden else 1, overdraw=True)

    def prep_end_layers(self, player: Any, inventory: Inventory) -> list[tuple[str, int]]:
        """Equipped ``prep_end_act_bond`` items add layers to the carrier's active bonds."""

        grants: list[tuple[str, int]] = []
        for chess in inventory.all_chess():
            bonds = [
                str(bond)
                for bond in ((self.data.chess.get(chess.piece_id) or {}).get("bonds") or [])
            ]
            if not bonds:
                continue
            for item_id in chess.items:
                raw = self.data.items.get(item_id) or {}
                if not isinstance(raw, dict) or raw.get("kind") == "consume_on_equip":
                    continue
                for buff in raw.get("buffs") or []:
                    if not isinstance(buff, dict):
                        continue
                    if str(buff.get("key") or "") != "prep_end_act_bond":
                        continue
                    params = buff.get("bb")
                    count = int((params or {}).get("count") or 1) if isinstance(params, dict) else 1
                    for bond in bonds:
                        grants.append((bond, max(1, count)))
        return grants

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
