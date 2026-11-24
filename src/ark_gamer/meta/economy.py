"""Shop, income, prices, level-up, refresh and sell rules."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..data.stronghold_data import StrongholdData
from ..simulator.enemy_generator import Rng
from .inventory import Inventory, Piece
from .pool import SharedItemPool, SharedPool, base_chess_id, is_golden

DEFAULT_INCOME = [0, 4, 5, 6, 7, 8, 9, 10, 11, 12, 12, 12, 12, 12, 12, 12]
DEFAULT_CHESS_PRICE = {1: 2, 2: 3, 3: 3, 4: 3, 5: 4, 6: 4}
DEFAULT_SELL = 1
DEFAULT_REFRESH = 1
DEFAULT_UPGRADE = [5, 8, 11, 12, 13]
DEFAULT_SLOTS = {
    1: (3, 1),
    2: (4, 1),
    3: (4, 1),
    4: (5, 1),
    5: (5, 1),
    6: (5, 1),
}
DEFAULT_MAX_LEVEL = 6


@dataclass
class ShopSlot:
    kind: str
    item_id: str
    base_price: int
    frozen: bool = False
    sold: bool = False

    @property
    def price(self) -> int:
        return max(0, self.base_price)


@dataclass
class ShopState:
    level: int = 1
    upgrade_price: int = 5
    slots: list[ShopSlot | None] = field(default_factory=list)
    frozen: bool = False
    free_refreshes: int = 0
    refreshes: int = 0
    refreshes_round: int = 0
    buys: int = 0
    sells: int = 0
    spent_this_round: float = 0.0
    spent_total: float = 0.0


class Economy:
    """A single-player economy using the mode's config values."""

    def __init__(
        self,
        data: StrongholdData,
        mode_id: str,
        *,
        solo: bool = True,
    ) -> None:
        self.data = data
        self.mode_id = mode_id
        mode = (data.config.get("modes") or {}).get(mode_id) or {}
        economy = data.config.get("economy") or {}
        self.income_table = economy.get("income") or DEFAULT_INCOME
        self.income_cap = int(economy.get("incomeCap") or 12)
        self.chess_prices = economy.get("chessPrice") or {}
        self.sell_table = economy.get("chessSell") or {}
        self.refresh_price = max(0, int(economy.get("refreshPrice") or DEFAULT_REFRESH))
        self.upgrade_prices = mode.get("upgradePrices") or DEFAULT_UPGRADE
        self.max_level = int(mode.get("maxShopLevel") or DEFAULT_MAX_LEVEL)
        self.shop_slots = mode.get("shopSlots") or {}
        self.solo = solo
        self.item_pool = SharedItemPool(data)

    def income(self, round_number: int) -> int:
        if 0 <= round_number < len(self.income_table):
            return max(0, int(self.income_table[round_number]))
        return max(0, min(self.income_cap, 3 + round_number))

    def chess_price(self, chess_id: str) -> int:
        raw = self.data.chess.get(chess_id) or {}
        golden = is_golden(self.data, chess_id)
        tier = int(raw.get("tier") or 1)
        row = self.chess_prices.get(str(tier)) or self.chess_prices.get(tier)
        if isinstance(row, dict):
            value = row.get("golden" if golden else "normal")
            if isinstance(value, int):
                return max(0, value)
        price = raw.get("price")
        if isinstance(price, int):
            return max(0, price)
        return DEFAULT_CHESS_PRICE.get(tier, 3)

    def sell_price(self, chess_id: str) -> int:
        raw = self.data.chess.get(chess_id) or {}
        golden = is_golden(self.data, chess_id)
        tier = int(raw.get("tier") or 1)
        row = self.sell_table.get(str(tier)) or self.sell_table.get(tier)
        if isinstance(row, dict):
            value = row.get("golden" if golden else "normal")
            if isinstance(value, int):
                return max(0, value)
        price = raw.get("sellPrice")
        if isinstance(price, int):
            return max(0, price)
        return DEFAULT_SELL

    def slots_for_level(self, level: int) -> tuple[int, int]:
        row = self.shop_slots.get(str(level))
        if isinstance(row, dict):
            return int(row.get("chess") or 0), int(row.get("item") or 0)
        return DEFAULT_SLOTS.get(level, DEFAULT_SLOTS[6])

    def upgrade_price_for(self, level: int) -> int:
        if level >= self.max_level:
            return 0
        index = level - 1
        if index < len(self.upgrade_prices):
            return max(0, int(self.upgrade_prices[index]))
        return 99

    def start_round(
        self,
        player: Any,
        round_number: int,
        pool: SharedPool,
        rng: Rng,
        *,
        income_override: int | None = None,
    ) -> int:
        income = self.income(round_number) if income_override is None else int(income_override)
        pending = float(getattr(player, "pending_funds", 0.0) or 0.0)
        player.funds = max(0, int(player.funds) + income + pending)
        if hasattr(player, "pending_funds"):
            player.pending_funds = 0.0
        shop: ShopState = player.shop
        if round_number > 1:
            shop.upgrade_price = max(0, shop.upgrade_price - 1)
        shop.spent_this_round = 0.0
        shop.refreshes_round = 0
        self.roll_shop(player, pool, rng, keep_frozen=True)
        return income

    def _roll_chess(self, pool: SharedPool, rng: Rng, level: int) -> ShopSlot | None:
        chess_id = pool.roll(rng, max_tier=level)
        if chess_id is None:
            return None
        return ShopSlot("chess", chess_id, self.chess_price(chess_id))

    def _roll_item(self, rng: Rng, level: int) -> ShopSlot | None:
        ids = [
            str(item_id)
            for item_id, raw in self.data.items.items()
            if isinstance(raw, dict)
            and int(raw.get("tier") or 1) <= level
            and not raw.get("shopExcluded")
            and not raw.get("hideInShop")
        ]
        item_id = self.item_pool.pick(rng, ids)
        if item_id is None:
            return None
        raw = self.data.items.get(item_id) or {}
        return ShopSlot("item", item_id, int(raw.get("price") or 2))

    def roll_shop(
        self,
        player: Any,
        pool: SharedPool,
        rng: Rng,
        *,
        keep_frozen: bool = False,
    ) -> None:
        shop: ShopState = player.shop
        chess_count, item_count = self.slots_for_level(shop.level)
        old = list(shop.slots)
        old_chess = [slot for slot in old if slot is not None and slot.kind == "chess"]
        old_items = [slot for slot in old if slot is not None and slot.kind == "item"]
        slots: list[ShopSlot | None] = []
        for index in range(chess_count):
            kept = (
                old_chess[index]
                if keep_frozen
                and index < len(old_chess)
                and old_chess[index] is not None
                and old_chess[index].frozen
                and not old_chess[index].sold
                else None
            )
            slots.append(kept if kept is not None else self._roll_chess(pool, rng, shop.level))
        for index in range(item_count):
            kept = (
                old_items[index]
                if keep_frozen
                and index < len(old_items)
                and old_items[index] is not None
                and old_items[index].frozen
                and not old_items[index].sold
                else None
            )
            slots.append(kept if kept is not None else self._roll_item(rng, shop.level))
        for slot in slots:
            if slot is not None:
                slot.frozen = shop.frozen
        shop.slots = slots

    def buy(
        self,
        player: Any,
        slot_index: int,
        pool: SharedPool,
        inventory: Inventory,
        *,
        price_override: int | None = None,
    ) -> dict[str, Any]:
        shop: ShopState = player.shop
        if slot_index < 0 or slot_index >= len(shop.slots):
            return {"ok": False, "reason": "bad_target"}
        slot = shop.slots[slot_index]
        if slot is None:
            return {"ok": False, "reason": "bad_target"}
        if slot.sold:
            return {"ok": False, "reason": "sold_out"}
        price = max(0, int(price_override if price_override is not None else slot.price))
        if player.funds + 1e-9 < price:
            return {"ok": False, "reason": "no_funds"}
        piece: Piece | None = None
        if slot.kind == "chess":
            if inventory.hand_full and not any(
                item is not None
                and item.is_chess
                and not item.golden
                and base_chess_id(self.data, item.piece_id)
                == base_chess_id(self.data, slot.item_id)
                for item in inventory.hand
            ):
                return {"ok": False, "reason": "hand_full"}
            piece = inventory.add_chess(slot.item_id)
            if piece is None:
                return {"ok": False, "reason": "hand_full"}
            pool.take(base_chess_id(self.data, slot.item_id), 1, overdraw=True)
        else:
            piece = inventory.add_item(slot.item_id, allow_temp=True)
            if piece is None:
                return {"ok": False, "reason": "hand_full"}
        player.funds -= price
        shop.spent_this_round += price
        shop.spent_total += price
        shop.buys += 1
        slot.sold = True
        return {"ok": True, "reason": None, "piece": piece, "price": price}

    def refresh(self, player: Any, pool: SharedPool, rng: Rng) -> dict[str, Any]:
        shop: ShopState = player.shop
        free = shop.free_refreshes > 0
        price = 0 if free else self.refresh_price
        if not free and player.funds < price:
            return {"ok": False, "reason": "no_funds", "price": price}
        if free:
            shop.free_refreshes -= 1
        else:
            player.funds -= price
            shop.spent_this_round += price
            shop.spent_total += price
        shop.frozen = False
        shop.refreshes += 1
        shop.refreshes_round += 1
        self.roll_shop(player, pool, rng, keep_frozen=False)
        return {"ok": True, "reason": None, "price": price, "free": free}

    def toggle_freeze(self, player: Any) -> bool:
        shop: ShopState = player.shop
        shop.frozen = not shop.frozen
        for slot in shop.slots:
            if slot is not None and not slot.sold:
                slot.frozen = shop.frozen
        return shop.frozen

    def level_up(self, player: Any) -> dict[str, Any]:
        shop: ShopState = player.shop
        if shop.level >= self.max_level:
            return {"ok": False, "reason": "max_level"}
        price = shop.upgrade_price
        if player.funds < price:
            return {"ok": False, "reason": "no_funds", "price": price}
        player.funds -= price
        shop.spent_this_round += price
        shop.spent_total += price
        shop.level += 1
        shop.upgrade_price = self.upgrade_price_for(shop.level)
        chess_count, item_count = self.slots_for_level(shop.level)
        existing = [slot for slot in shop.slots if slot is not None]
        chess_slots: list[ShopSlot | None] = []
        item_slots: list[ShopSlot | None] = []
        for slot in existing:
            if slot.kind == "chess" and len(chess_slots) < chess_count:
                chess_slots.append(slot)
            elif slot.kind == "item" and len(item_slots) < item_count:
                item_slots.append(slot)
        while len(chess_slots) < chess_count:
            chess_slots.append(None)
        while len(item_slots) < item_count:
            item_slots.append(None)
        shop.slots = [*chess_slots, *item_slots]
        return {"ok": True, "reason": None, "price": price, "level": shop.level}

    def sell(
        self,
        player: Any,
        uid: int,
        pool: SharedPool,
        inventory: Inventory,
    ) -> dict[str, Any]:
        piece = inventory.find(uid)
        if piece is None or not piece.is_chess:
            return {"ok": False, "reason": "bad_target"}
        gain = self.sell_price(piece.piece_id)
        copies = 3 if piece.golden else 1
        base = base_chess_id(self.data, piece.piece_id)
        inventory.remove(uid)
        pool.give(base, copies)
        for item_id in piece.items:
            inventory.add_item(item_id, allow_temp=True)
        piece.items.clear()
        player.funds += gain
        player.shop.sells += 1
        return {"ok": True, "reason": None, "gain": gain}
