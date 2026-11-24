"""Shared chess/item pools and merge helpers."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..data.stronghold_data import StrongholdData
from ..simulator.enemy_generator import Rng

DEFAULT_COPIES = {1: 12, 2: 14, 3: 18, 4: 16, 5: 8, 6: 5}
DEFAULT_ITEM_COPIES = {1: 10, 2: 10, 3: 8, 4: 8, 5: 6, 6: 4}


def base_chess_id(data: StrongholdData, chess_id: str) -> str:
    raw = data.chess.get(chess_id) or {}
    return str(raw.get("baseId") or chess_id)


def is_golden(data: StrongholdData, chess_id: str) -> bool:
    return bool((data.chess.get(chess_id) or {}).get("isGolden"))


def chess_tier(data: StrongholdData, chess_id: str) -> int:
    raw = data.chess.get(chess_id) or {}
    try:
        return int(raw.get("tier") or 1)
    except (TypeError, ValueError):
        return 1


class SharedPool:
    """Copy-weighted shared chess pool (co-op stock can be doubled)."""

    def __init__(
        self,
        data: StrongholdData,
        *,
        banned: set[str] | None = None,
        coop_multiplier: int = 1,
    ) -> None:
        self.data = data
        economy = data.config.get("economy") or {}
        copies_value = economy.get("poolCopies") or DEFAULT_COPIES
        copies = {
            str(key): int(value)
            for key, value in copies_value.items()
            if isinstance(value, (int, float))
        }
        self.entries: dict[str, dict[str, int]] = {}
        ban = banned or set()
        for chess_id, raw in data.chess.items():
            if not isinstance(raw, dict):
                continue
            if not raw.get("visible") or raw.get("isGolden") or raw.get("isDiy"):
                continue
            if raw.get("isHidden") or chess_id in ban:
                continue
            tier = chess_tier(data, chess_id)
            base = int(copies.get(str(tier), DEFAULT_COPIES.get(tier, 10)))
            cap = base * max(1, coop_multiplier)
            if cap > 0:
                self.entries[chess_id] = {"cap": cap, "left": cap, "tier": tier}
        self.banned = sorted(ban)

    def has(self, chess_id: str) -> bool:
        return chess_id in self.entries

    def cap(self, chess_id: str) -> int:
        return self.entries.get(chess_id, {}).get("cap", 0)

    def left(self, chess_id: str) -> int:
        return max(0, self.entries.get(chess_id, {}).get("left", 0))

    def take(self, chess_id: str, count: int = 1, *, overdraw: bool = False) -> int:
        entry = self.entries.get(chess_id)
        if entry is None or count <= 0:
            return 0
        amount = int(count) if overdraw else min(max(0, entry["left"]), int(count))
        entry["left"] -= amount
        return amount

    def give(self, chess_id: str, count: int = 1) -> int:
        entry = self.entries.get(chess_id)
        if entry is None or count <= 0:
            return 0
        amount = min(entry["cap"] - entry["left"], int(count))
        entry["left"] += amount
        return amount

    def roll(
        self,
        rng: Rng,
        *,
        max_tier: int = 6,
        tier: int | None = None,
        filter_fn=None,
    ) -> str | None:
        candidates: list[tuple[str, int]] = []
        for chess_id, entry in self.entries.items():
            if entry["left"] <= 0:
                continue
            if tier is not None and entry["tier"] != tier:
                continue
            if tier is None and entry["tier"] > max_tier:
                continue
            if filter_fn is not None and not filter_fn(chess_id, entry):
                continue
            candidates.append((chess_id, entry["left"]))
        if not candidates:
            return None
        choice = rng.weighted([(value, weight) for value, weight in candidates])
        return str(choice) if choice is not None else None

    def snapshot(self) -> dict[str, int]:
        return {chess_id: max(0, entry["left"]) for chess_id, entry in self.entries.items()}

    def total_left(self) -> int:
        return sum(max(0, entry["left"]) for entry in self.entries.values())


@dataclass
class SharedItemPool:
    data: StrongholdData
    debt: dict[str, int] = field(default_factory=dict)

    def cap(self, item_id: str) -> int | None:
        raw = self.data.items.get(item_id) or {}
        if not isinstance(raw, dict) or raw.get("shopExcluded") or raw.get("hideInShop"):
            return None
        economy = self.data.config.get("economy") or {}
        copies = economy.get("itemPoolCopies") or DEFAULT_ITEM_COPIES
        try:
            tier = int(raw.get("tier") or 1)
        except (TypeError, ValueError):
            tier = 1
        value = copies.get(tier)
        return int(value) if isinstance(value, int) and value >= 0 else None

    def left(self, item_id: str, held: int = 0) -> int:
        cap = self.cap(item_id)
        if cap is None:
            return 10**9
        return max(0, cap - held - self.debt.get(item_id, 0))

    def can_gain(self, item_id: str, held: int = 0) -> bool:
        return self.left(item_id, held) >= 1

    def owe(self, item_id: str, count: int = 1) -> int:
        if self.cap(item_id) is None or count <= 0:
            return 0
        self.debt[item_id] = self.debt.get(item_id, 0) + int(count)
        return int(count)

    def repay(self, item_id: str, count: int = 1) -> int:
        current = self.debt.get(item_id, 0)
        amount = min(current, max(0, count))
        if amount:
            self.debt[item_id] = current - amount
            if self.debt[item_id] <= 0:
                del self.debt[item_id]
        return amount

    def pick(self, rng: Rng, ids: list[str], weights: list[float] | None = None) -> str | None:
        pairs = [
            (item_id, weights[index] if weights and index < len(weights) else 1.0)
            for index, item_id in enumerate(ids)
            if self.can_gain(item_id)
        ]
        if not pairs:
            return None
        choice = rng.weighted(pairs)
        return str(choice) if choice is not None else None


def merge_chess_id(data: StrongholdData, chess_id: str) -> str | None:
    raw = data.chess.get(chess_id) or {}
    golden = raw.get("goldenId") or raw.get("upgradeChessId")
    if isinstance(golden, str) and golden in data.chess:
        return golden
    return None
