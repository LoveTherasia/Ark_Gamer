from __future__ import annotations

import json
from pathlib import Path

from ark_gamer.simulator.stronghold_scenario import build_scenario_from_observation


def _write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def test_builds_scenario_from_observation_shape(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    _write(
        data_dir / "config.json",
        {"modes": {"mode_single_normal": {"rounds": {"1": {"combatTimeLimit": 45}}}}},
    )
    _write(
        data_dir / "chess.json",
        {
            "chess_a": {
                "stats": {
                    "maxHp": 2000,
                    "atk": 300,
                    "def": 400,
                    "res": 0,
                    "blockCnt": 3,
                    "bat": 1.0,
                }
            }
        },
    )
    _write(
        data_dir / "enemies.json",
        {
            "enemy_a": {
                "stats": {
                    "maxHp": 1000,
                    "atk": 100,
                    "def": 50,
                    "res": 0,
                    "bat": 1.5,
                    "moveSpeed": 1,
                },
                "talents": {
                    "bb": {
                        "Passive.phy_max_count": 4,
                        "Mode_Fuchou_Passive.atk": 500,
                        "Mode_Fuchou_Passive.move_speed": -0.55,
                    }
                },
            }
        },
    )
    raw = {
        "round": 1,
        "room": {"mode": "solo", "difficulty": "NORMAL"},
        "me": {"lp": 10},
        "board": [
            {
                "uid": 2,
                "id": "chess_a",
                "name": "测试干员",
                "row": 9,
                "col": 3,
                "dir": "RIGHT",
                "hp": 2000,
                "atk": 300,
                "def": 400,
                "res": 0,
                "block": 3,
                "dmg": "phys",
                "range_tiles": [[9, 3], [9, 4], [9, 5]],
            }
        ],
        "next_enemies": [
            {
                "key": "enemy_a",
                "name": "测试敌人",
                "hp_now": 750,
                "atk_now": 70,
                "def": 50,
                "res": 0,
                "speed": 1,
                "at_s": 2,
                "count": 2,
                "gate": "lower",
                "boss_lp": 1,
            }
        ],
        "field": {
            "lanes": [
                {"tiles": [[9, 10], [9, 9], [9, 8], [9, 7], [9, 6], [9, 5], [9, 4], [9, 3], [9, 2]]}
            ]
        },
    }
    scenario = build_scenario_from_observation(raw, data_dir)
    assert scenario.life == 10
    assert scenario.max_time_s == 45
    assert len(scenario.operators) == 1
    assert scenario.operators[0].attack_interval == 1.0
    assert scenario.operators[0].range_tiles[1].key() == "9,4"
    assert scenario.enemies[0].hp == 750
    assert scenario.enemies[0].atk == 70
    assert scenario.enemies[0].modes is not None
    assert scenario.enemies[0].modes.phys_hits == 4
    assert scenario.enemies[0].modes.physical is not None
    assert scenario.enemies[0].modes.physical.atk == 500
    assert scenario.enemies[0].modes.physical.move_speed == -0.55
    assert scenario.enemies[0].path[0].key() == "9,10"
    assert len(scenario.enemies[0].path) == 9
