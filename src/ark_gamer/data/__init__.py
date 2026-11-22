"""Data-source loaders for external game data."""

from __future__ import annotations

from .stronghold_data import (
    StrongholdData,
    knowledge_bundle_from_stronghold,
    load_enemy_catalog_from_stronghold,
    load_stronghold_data,
)

__all__ = [
    "StrongholdData",
    "knowledge_bundle_from_stronghold",
    "load_enemy_catalog_from_stronghold",
    "load_stronghold_data",
]
