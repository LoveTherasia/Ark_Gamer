from __future__ import annotations

import json
from pathlib import Path

from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.wave_scenario import build_wave_scenario


def _write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _data_dir(tmp_path: Path) -> Path:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    for name in ("items", "bonds", "bosses", "stages", "garrisons", "bands"):
        _write(data_dir / f"{name}.json", {})
    _write(
        data_dir / "config.json",
        {
            "modes": {
                "mode_single_normal": {"enemyScale": {"5": {"hp": 1.0, "atk": 1.0, "speed": 1.0}}}
            }
        },
    )
    _write(
        data_dir / "chess.json",
        {
            "chess_a": {
                "name": "坦克",
                "position": "MELEE",
                "stats": {"maxHp": 2000, "atk": 300, "def": 300, "res": 0, "blockCnt": 2, "bat": 1},
                "rangeGrid": [[0, 0], [0, 1]],
            }
        },
    )
    _write(
        data_dir / "enemies.json",
        {
            "enemy_walk": {
                "name": "地面敌人",
                "stats": {
                    "maxHp": 1000,
                    "atk": 100,
                    "def": 0,
                    "res": 0,
                    "bat": 1.5,
                    "moveSpeed": 1,
                    "motion": "WALK",
                },
            },
            "enemy_fly": {
                "name": "飞行敌人",
                "isFlyEnemy": True,
                "stats": {
                    "maxHp": 1000,
                    "atk": 100,
                    "def": 0,
                    "res": 0,
                    "bat": 1.5,
                    "moveSpeed": 1,
                    "motion": "FLY",
                },
            },
        },
    )
    _write(
        data_dir / "waves.json",
        {
            "wave_a": {
                "id": "wave_a",
                "maxPlayTime": 30,
                "moveMultiplier": 1,
                "routes": [
                    {"start": [9, 10], "end": [9, 2], "checkpoints": []},
                    {"start": [12, 10], "end": [9, 2], "checkpoints": []},
                ],
                "spawns": [
                    {"time": 1, "key": "enemy_walk", "count": 1, "interval": 1, "routeIndex": 0},
                    {"time": 1, "key": "enemy_fly", "count": 1, "interval": 1, "routeIndex": 1},
                ],
            }
        },
    )
    return data_dir


def test_wave_scenario_multi_route_and_gate(tmp_path: Path) -> None:
    data_dir = _data_dir(tmp_path)
    scenario = build_wave_scenario(
        data_dir,
        "wave_a",
        [("chess_a", GridPosition(row=9, col=3), "RIGHT")],
        round_number=5,
    )
    assert len(scenario.operators) == 1
    assert len(scenario.enemies) == 2
    paths = {enemy.path[0].key() for enemy in scenario.enemies}
    assert paths == {"9,10", "12,10"}
    assert any(enemy.flying for enemy in scenario.enemies)
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.hp_lost >= 1
