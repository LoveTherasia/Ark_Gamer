"""Equipment use, consume-on-equip, return and item merge."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..data.stronghold_data import StrongholdData
from ..simulator.enemy_generator import Rng
from .inventory import Inventory, Piece
from .pool import SharedPool, base_chess_id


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
        refresh_bond: Callable[[Any, str, int], None] | None = None,
    ) -> dict[str, Any]:
        item = inventory.find(item_uid)
        operator = inventory.find(operator_uid)
        if item is None or operator is None or item.kind != "item" or not operator.is_chess:
            return {"ok": False, "reason": "bad_target"}
        raw = self.data.items.get(item.piece_id) or {}
        kind = str(raw.get("kind") or "")
        if kind == "consume_on_equip":
            inventory.remove(item_uid)
            self._apply_consume(
                player,
                inventory,
                operator,
                raw,
                rng=rng,
                pool=pool,
                item_uid=item_uid,
                refresh_bond=refresh_bond,
            )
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
        item_uid: int = 0,
        refresh_bond: Callable[[Any, str, int], None] | None = None,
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
            elif key == "equip_destory_gain_coin":
                values = getattr(player, "item_growth", None)
                amount = int(bb.get("value") or 0)
                if isinstance(values, dict):
                    amount = int(values.pop(item_uid, amount))
                player.funds += max(0, amount)
            elif key == "equip_use_main_bond":
                if refresh_bond is None:
                    continue
                raw_chess = self.data.chess.get(operator.piece_id) or {}
                bonds = [str(bond) for bond in raw_chess.get("bonds") or []]
                if bonds:
                    refresh_bond(player, bonds[0], max(1, int(bb.get("count") or 1)))
            elif key == "use_equip_reward_same_tier":
                self._reward_same_tier(player, inventory, operator, rng=rng, pool=pool)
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
            elif key == "use_equip_spe_goods_first_bond":
                self._special_first_bond(player, inventory, operator, bb, rng=rng, pool=pool)
            elif key == "use_equip_spe_goods_equip":
                self._special_equip(player, inventory, bb, rng=rng)
            elif key == "equip_tier_recr_gift":
                self._tier_recruit_gift(player, inventory, operator, bb, rng=rng, pool=pool)
            elif key == "equip_use_deploy":
                limit = max(0, int(bb.get("count") or 0))
                if limit:
                    inventory.board_size = max(inventory.board_size, limit)
            elif key == "equip_destory_first_bond_char":
                self._grant_first_bond(player, inventory, operator, bb, rng=rng, pool=pool)

    @staticmethod
    def _special_shop_counts(bb: dict[str, Any]) -> tuple[int, int]:
        """Return ``(options, picks)`` for the special-shop item handlers.

        The 4-cost 寻呼模块/促销券 spell the option count as ``option_count``
        plus ``select_count``, while 信标 uses ``refresh_cnt``/``choice_cnt``.
        Both pairs mean the same thing: show N candidates and take K for free.
        """

        options = int(bb.get("option_count", bb.get("refresh_cnt", 0)) or 0)
        picks = int(bb.get("select_count", bb.get("choice_cnt", 1)) or 1)
        options = max(0, min(10, options))
        picks = max(0, min(options, picks))
        return options, picks

    @staticmethod
    def _shop_level(player: Any) -> int:
        shop = getattr(player, "shop", None)
        return max(1, int(getattr(shop, "level", 1) or 1))

    def _special_first_bond(
        self,
        player: Any,
        inventory: Inventory,
        operator: Piece,
        bb: dict[str, Any],
        *,
        rng: Rng | None,
        pool: SharedPool | None,
    ) -> None:
        """``use_equip_spe_goods_first_bond``: free pick from first-bond chess."""

        if rng is None or pool is None:
            return
        raw_chess = self.data.chess.get(operator.piece_id) or {}
        bonds = [str(bond) for bond in raw_chess.get("bonds") or []]
        if not bonds:
            return
        bond = bonds[0]
        level = self._shop_level(player)
        options, picks = self._special_shop_counts(bb)
        if not options or not picks:
            return

        def matches(chess_id: str, _entry: dict[str, int]) -> bool:
            row = self.data.chess.get(chess_id) or {}
            return bond in (row.get("bonds") or []) and int(row.get("tier") or 1) <= level

        candidates: list[str] = []
        for _ in range(options):
            chosen = pool.roll(rng, max_tier=level, filter_fn=matches)
            if chosen is None:
                break
            if chosen not in candidates:
                candidates.append(str(chosen))
        for chess_id in candidates[:picks]:
            self._grant_chess(inventory, pool, chess_id)

    def _special_equip(
        self,
        player: Any,
        inventory: Inventory,
        bb: dict[str, Any],
        *,
        rng: Rng | None,
    ) -> None:
        """``use_equip_spe_goods_equip``: free pick from shop-tier items."""

        if rng is None:
            return
        options, picks = self._special_shop_counts(bb)
        if not options or not picks:
            return
        level = self._shop_level(player)
        pool_ids = [
            str(item_id)
            for item_id, raw in self.data.items.items()
            if isinstance(raw, dict)
            and int(raw.get("tier") or 1) <= level
            and not raw.get("shopExcluded")
            and not raw.get("hideInShop")
        ]
        candidates: list[str] = []
        for _ in range(options):
            available = [item_id for item_id in pool_ids if item_id not in candidates]
            if not available:
                break
            chosen = rng.pick(available)
            if chosen is None:
                break
            candidates.append(str(chosen))
        for item_id in candidates[:picks]:
            inventory.add_item(item_id, allow_temp=True)

    def _tier_recruit_gift(
        self,
        player: Any,
        inventory: Inventory,
        operator: Piece,
        bb: dict[str, Any],
        *,
        rng: Rng | None,
        pool: SharedPool | None,
    ) -> None:
        """``equip_tier_recr_gift``: destroy both pieces, pick a same-tier chess."""

        if rng is None or pool is None:
            return
        raw_chess = self.data.chess.get(operator.piece_id) or {}
        tier = max(1, min(6, int(raw_chess.get("tier") or 1)))
        level = self._shop_level(player)
        options, picks = self._special_shop_counts(bb)
        candidates: list[str] = []
        if tier <= level and options and picks:

            def matches(chess_id: str, _entry: dict[str, int]) -> bool:
                row = self.data.chess.get(chess_id) or {}
                return int(row.get("tier") or 1) == tier

            for _ in range(options):
                chosen = pool.roll(rng, tier=tier, filter_fn=matches)
                if chosen is None:
                    break
                if chosen not in candidates:
                    candidates.append(str(chosen))
        # The item is consumed by ``equip``; 信标 also destroys the target.
        inventory.remove(operator.uid)
        for chess_id in candidates[:picks]:
            self._grant_chess(inventory, pool, chess_id)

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

    def _reward_same_tier(
        self,
        player: Any,
        inventory: Inventory,
        operator: Piece,
        *,
        rng: Rng | None,
        pool: SharedPool | None,
    ) -> None:
        """``use_equip_reward_same_tier``: duplicate the carrier or roll its tier."""

        if rng is None or pool is None:
            return
        raw = self.data.chess.get(operator.piece_id) or {}
        base = base_chess_id(self.data, operator.piece_id)
        tier = max(1, min(6, int(raw.get("tier") or 1)))
        copies = sum(
            1
            for piece in inventory.all_chess()
            if not piece.golden and base_chess_id(self.data, piece.piece_id) == base
        )
        if copies >= 2:
            self._grant_chess(inventory, pool, base)
            return

        def matches(chess_id: str, _entry: dict[str, int]) -> bool:
            row = self.data.chess.get(chess_id) or {}
            return not row.get("isGolden") and int(row.get("tier") or 1) == tier

        chosen = pool.roll(rng, max_tier=tier, filter_fn=matches)
        if chosen is not None:
            self._grant_chess(inventory, pool, str(chosen))

    @staticmethod
    def _grant_chess(inventory: Inventory, pool: SharedPool, chess_id: str) -> None:
        piece = inventory.add_chess(chess_id, allow_temp=True)
        if piece is not None:
            pool.take(chess_id, 3 if piece.golden else 1, overdraw=True)

    def grow_held_values(self, player: Any, inventory: Inventory) -> dict[int, int]:
        """Advance ``equip_destory_gain_coin`` passbooks held for another round."""

        values = getattr(player, "item_growth", None)
        if not isinstance(values, dict):
            values = {}
            player.item_growth = values
        for item in inventory.all_items():
            raw = self.data.items.get(item.piece_id) or {}
            for buff in raw.get("buffs") or []:
                if not isinstance(buff, dict):
                    continue
                if str(buff.get("key") or "") != "equip_destory_gain_coin":
                    continue
                params = buff.get("bb")
                bb: dict[str, Any] = params if isinstance(params, dict) else {}
                delta = int(bb.get("delta") or 0)
                if delta <= 0:
                    continue
                start = int(bb.get("value") or 0)
                values[item.uid] = values.get(item.uid, start) + delta
        return values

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
