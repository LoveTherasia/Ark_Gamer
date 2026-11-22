"""Build a deterministic scenario from a real stronghold observation.

The observation already carries joined operator stats, effective wave stats,
ranges, lane tiles, and spawn times. This builder keeps those values explicit
and never substitutes synthetic enemy numbers.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..errors import DataValidationError
from ..schemas.common import GridPosition
from .scenario import SimEnemy, SimOperator, SimScenario


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DataValidationError(f"missing Stronghold data file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise DataValidationError(f"invalid JSON in {path}: {exc}") from exc


def _turned(d_row: int, d_col: int, direction: str) -> tuple[int, int]:
    if direction == "UP":
        return d_col, -d_row
    if direction == "LEFT":
        return -d_row, -d_col
    if direction == "DOWN":
        return -d_col, d_row
    return d_row, d_col


def _range_offsets(piece: dict[str, Any]) -> list[tuple[int, int]]:
    raw = piece.get("range") or []
    if raw:
        return [(int(d_row), int(d_col)) for d_row, d_col in raw]
    row = int(piece.get("row", 0))
    col = int(piece.get("col", 0))
    direction = str(piece.get("dir") or "RIGHT").upper()
    result: list[tuple[int, int]] = []
    for tile in piece.get("range_tiles") or []:
        d_row = int(tile[0]) - row
        d_col = int(tile[1]) - col
        if direction == "UP":
            d_row, d_col = -d_col, d_row
        elif direction == "LEFT":
            d_row, d_col = -d_row, -d_col
        elif direction == "DOWN":
            d_row, d_col = d_col, -d_row
        result.append((d_row, d_col))
    return result


def _range_tiles(piece: dict[str, Any]) -> list[GridPosition]:
    raw_tiles = piece.get("range_tiles") or []
    if raw_tiles:
        return [GridPosition(row=int(row), col=int(col)) for row, col in raw_tiles]
    direction = str(piece.get("dir") or "RIGHT").upper()
    row = int(piece.get("row", 0))
    col = int(piece.get("col", 0))
    result: list[GridPosition] = []
    for d_row, d_col in piece.get("range") or []:
        turned_row, turned_col = _turned(int(d_row), int(d_col), direction)
        result.append(GridPosition(row=row + turned_row, col=col + turned_col))
    return result


def _mode_id(raw: dict[str, Any]) -> str:
    room = raw.get("room") or {}
    mode = str(room.get("mode") or "solo").lower()
    difficulty = str(room.get("difficulty") or "NORMAL").lower()
    prefix = "multi" if mode == "coop" else "single"
    return f"mode_{prefix}_{difficulty}"


def _max_time(config: dict[str, Any], mode_id: str, round_number: int) -> float:
    mode = (config.get("modes") or {}).get(mode_id) or {}
    row = (mode.get("rounds") or {}).get(str(round_number)) or {}
    value = row.get("combatTimeLimit")
    return float(value) if value else 60.0


def _lane_for_gate(lanes: list[dict[str, Any]], gate: str | None) -> list[GridPosition]:
    candidates = [
        lane for lane in lanes if isinstance(lane, dict) and isinstance(lane.get("tiles"), list)
    ]
    if not candidates:
        raise DataValidationError("observation has no usable field.lanes")
    if len(candidates) == 1:
        selected = candidates[0]
    else:
        starts = [int(lane["tiles"][0][0]) for lane in candidates]
        target = min(starts) if (gate or "").lower() == "lower" else max(starts)
        selected = candidates[starts.index(target)]
    return [GridPosition(row=int(row), col=int(col)) for row, col in selected["tiles"]]


def build_scenario_from_observation(
    raw: dict[str, Any],
    data_dir: str | Path,
    *,
    scenario_id: str = "stronghold-live",
) -> SimScenario:
    root = Path(data_dir)
    config = _read_json(root / "config.json")
    chess = _read_json(root / "chess.json")
    enemies_data = _read_json(root / "enemies.json")

    field = raw.get("field") or {}
    lanes = field.get("lanes") or []
    round_number = int(raw.get("round") or 1)
    mode_id = _mode_id(raw)

    operators: list[SimOperator] = []
    for piece in raw.get("board") or []:
        if not isinstance(piece, dict) or piece.get("row") is None:
            continue
        chess_id = str(piece.get("id"))
        stats = (chess.get(chess_id) or {}).get("stats") or {}
        operators.append(
            SimOperator(
                uid=piece.get("uid"),
                operator_id=chess_id,
                name=str(piece.get("name") or chess_id),
                hp=float(piece.get("hp") or stats.get("maxHp") or 1),
                atk=float(piece.get("atk") or stats.get("atk") or 0),
                defense=float(piece.get("def") or stats.get("def") or 0),
                res=float(piece.get("res") or stats.get("res") or 0),
                block=int(piece.get("block") or stats.get("blockCnt") or 0),
                attack_interval=float(stats.get("bat") or 1.0),
                damage_type=str(piece.get("dmg") or "phys"),
                position=GridPosition(
                    row=int(piece["row"]),
                    col=int(piece["col"]),
                ),
                range_tiles=_range_tiles(piece),
                range_offsets=_range_offsets(piece),
                direction=str(piece.get("dir") or "RIGHT"),
            )
        )

    enemies: list[SimEnemy] = []
    for preview in raw.get("next_enemies") or []:
        if not isinstance(preview, dict):
            continue
        enemy_key = str(preview.get("key") or preview.get("id"))
        stats = (enemies_data.get(enemy_key) or {}).get("stats") or {}
        path = _lane_for_gate(lanes, preview.get("gate"))
        enemies.append(
            SimEnemy(
                enemy_id=enemy_key,
                name=str(preview.get("name") or enemy_key),
                hp=float(preview.get("hp_now") or preview.get("hp") or stats.get("maxHp") or 1),
                atk=float(preview.get("atk_now") or preview.get("atk") or stats.get("atk") or 0),
                defense=float(preview.get("def") or stats.get("def") or 0),
                res=float(preview.get("res") or stats.get("res") or 0),
                speed=float(preview.get("speed") or stats.get("moveSpeed") or 1),
                attack_interval=float(stats.get("bat") or 1.5),
                damage_type=str(preview.get("dmg") or "phys"),
                spawn_at_s=float(preview.get("at_s") or 0),
                count=max(1, int(preview.get("count") or 1)),
                leak_damage=max(0, int(preview.get("boss_lp") or 1)),
                path=path,
            )
        )

    if not enemies:
        raise DataValidationError("observation has no next_enemies to simulate")

    me = raw.get("me") or {}
    return SimScenario(
        scenario_id=scenario_id,
        life=max(1, int(me.get("lp") or 1)),
        max_time_s=_max_time(config, mode_id, round_number),
        operators=operators,
        enemies=enemies,
        notes=[
            f"built from stronghold observation mode={mode_id} round={round_number}",
            "phase-1 core: skills/talents/bonds/equipment/enemy abilities not modeled",
        ],
    )


def build_scenario_from_files(
    observation_path: str | Path,
    data_dir: str | Path,
    *,
    scenario_id: str = "stronghold-live",
) -> SimScenario:
    raw = _read_json(Path(observation_path))
    return build_scenario_from_observation(raw, data_dir, scenario_id=scenario_id)


def melee_tiles_from_observation(raw: dict[str, Any]) -> list[GridPosition]:
    field = raw.get("field") or {}
    return [
        GridPosition(row=int(row), col=int(col)) for row, col in field.get("deploy_melee") or []
    ]
