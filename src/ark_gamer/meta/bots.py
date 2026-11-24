"""Bot seats, AI takeover and disconnect handling."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..simulator.enemy_generator import Rng, derive_seed
from .bands import band_ids
from .drafts import SpCard


@dataclass
class BotController:
    seed: int = 1
    name: str = "bot"

    def __post_init__(self) -> None:
        self.rng = Rng(derive_seed(self.seed, f"bot:{self.name}"))

    def pick_band(self, data: Any, taken: set[str], *, allowed: list[str] | None = None) -> str:
        choices = [band_id for band_id in (allowed or band_ids(data, "")) if band_id not in taken]
        return self.rng.pick(choices) if choices else ""

    def pick_card(self, cards: list[SpCard], taken: set[int]) -> int | None:
        available = [card.idx for card in cards if card.idx not in taken]
        return self.rng.pick(available) if available else None

    def pick_shop(self, slots: list[Any]) -> int | None:
        available = [
            index
            for index, slot in enumerate(slots)
            if slot is not None and not getattr(slot, "sold", False)
        ]
        return self.rng.pick(available) if available else None
