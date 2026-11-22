"""Load the real Stronghold-Protocol data files into project schemas.

The game's `enemies.json` carries base stats; `config.json` carries a per-mode,
per-round `enemyScale` table. This module keeps that distinction explicit:
base values are not treated as effective values.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..errors import DataValidationError
from ..schemas.enemy import (
    EnemyBaseStats,
    EnemyCatalog,
    EnemyDefinition,
    ScalingProfile,
    StatMultipliers,
)


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DataValidationError(f"missing Stronghold data file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise DataValidationError(f"invalid JSON in {path}: {exc}") from exc


def load_enemy_catalog_from_stronghold(
    data_dir: str | Path,
    mode_id: str = "mode_single_normal",
    *,
    data_version: str = "stronghold-0.3.3",
) -> EnemyCatalog:
    """Build an `EnemyCatalog` from a Stronghold-Protocol `data/` directory."""

    root = Path(data_dir)
    config = _read_json(root / "config.json")
    enemies = _read_json(root / "enemies.json")
    if not isinstance(config, dict) or not isinstance(enemies, dict):
        raise DataValidationError("Stronghold config/enemies must be JSON objects")

    modes = config.get("modes")
    if not isinstance(modes, dict) or mode_id not in modes:
        known = ", ".join(sorted(modes)[:8]) if isinstance(modes, dict) else "none"
        raise DataValidationError(f"unknown mode {mode_id!r}; known: {known}")
    mode = modes[mode_id]
    if not isinstance(mode, dict):
        raise DataValidationError(f"mode {mode_id!r} is not an object")

    rounds: dict[int, StatMultipliers] = {}
    for round_key, row in (mode.get("enemyScale") or {}).items():
        if not isinstance(row, dict):
            continue
        try:
            round_number = int(round_key)
        except (TypeError, ValueError):
            continue
        rounds[round_number] = StatMultipliers(
            hp=float(row.get("hp", 1.0)),
            atk=float(row.get("atk", 1.0)),
            move_speed=float(row.get("speed", 1.0)),
        )

    definitions: list[EnemyDefinition] = []
    for enemy_id, raw in enemies.items():
        if not isinstance(raw, dict):
            continue
        stats = raw.get("stats")
        if not isinstance(stats, dict) or stats.get("maxHp") is None:
            continue
        try:
            base = EnemyBaseStats(
                hp=float(stats["maxHp"]),
                atk=float(stats.get("atk", 0)),
                defense=float(stats.get("def", 0)),
                res=min(100.0, max(0.0, float(stats.get("res", 0)))),
                attack_interval=float(stats.get("bat", 1.0)),
                move_speed=float(stats.get("moveSpeed", 1.0)),
                block=int(stats.get("blockCnt", 0)),
                weight=int(stats.get("massLevel", 0)),
                tags=[tag for tag in raw.get("tags", []) if isinstance(tag, str)],
            )
        except (TypeError, ValueError):
            continue
        definitions.append(
            EnemyDefinition(
                enemy_id=str(enemy_id),
                name=str(raw.get("name") or enemy_id),
                base=base,
                tags=[tag for tag in raw.get("tags", []) if isinstance(tag, str)],
                notes=f"Stronghold data; rank={raw.get('rank')}",
            )
        )

    if not definitions:
        raise DataValidationError(f"no usable enemies in {root / 'enemies.json'}")

    profile = ScalingProfile(
        profile_id=f"stronghold-{mode_id}",
        data_version=data_version,
        rounds=rounds,
    )
    return EnemyCatalog(
        data_version=data_version,
        profile=profile,
        enemies=definitions,
    )
