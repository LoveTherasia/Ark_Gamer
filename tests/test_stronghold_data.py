from __future__ import annotations

import json
from pathlib import Path

import pytest

from ark_gamer.data import load_enemy_catalog_from_stronghold
from ark_gamer.errors import DataValidationError, UnknownScalingKeyError
from ark_gamer.schemas.enemy import EnemyContext
from ark_gamer.simulator.enemy_stats import compute_effective_stats


def _write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def test_loads_real_shape_and_applies_round_scale(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    _write(
        data_dir / "config.json",
        {
            "modes": {
                "mode_test": {
                    "enemyScale": {
                        "1": {"hp": 0.5, "atk": 0.8, "speed": 1.2},
                        "2": {"hp": 0.75, "atk": 0.9, "speed": 1.0},
                    }
                }
            }
        },
    )
    _write(
        data_dir / "enemies.json",
        {
            "enemy_a": {
                "name": "测试敌人",
                "rank": "NORMAL",
                "stats": {
                    "maxHp": 1000,
                    "atk": 100,
                    "def": 50,
                    "res": 10,
                    "bat": 1.5,
                    "moveSpeed": 2.0,
                    "blockCnt": 1,
                    "massLevel": 2,
                },
                "tags": ["test"],
            }
        },
    )

    catalog = load_enemy_catalog_from_stronghold(data_dir, "mode_test")
    assert catalog.profile.profile_id == "stronghold-mode_test"
    assert catalog.profile.rounds[1].hp == 0.5
    enemy = catalog.get_enemy("enemy_a")
    assert enemy.base.hp == 1000
    assert enemy.base.attack_interval == 1.5

    stats = compute_effective_stats(
        enemy,
        catalog.profile,
        EnemyContext(round=1),
    )
    assert stats.hp == 500
    assert stats.atk == 80
    assert stats.move_speed == pytest.approx(2.4)

    with pytest.raises(UnknownScalingKeyError, match="round 9"):
        compute_effective_stats(enemy, catalog.profile, EnemyContext(round=9))


def test_rejects_unknown_mode(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    _write(data_dir / "config.json", {"modes": {}})
    _write(data_dir / "enemies.json", {})
    with pytest.raises(DataValidationError, match="unknown mode"):
        load_enemy_catalog_from_stronghold(data_dir, "missing")
