from __future__ import annotations

import json
from pathlib import Path

import pytest

from ark_gamer.data import (
    knowledge_bundle_from_stronghold,
    load_enemy_catalog_from_stronghold,
    load_stronghold_data,
)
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


def test_full_data_loader_and_knowledge_bundle(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    _write(data_dir / "config.json", {"modes": {}})
    _write(
        data_dir / "chess.json",
        {
            "chess_a": {
                "chessId": "chess_a",
                "name": "干员A",
                "bonds": ["bond_a"],
                "profession": "TANK",
                "position": "MELEE",
                "stats": {"maxHp": 100, "atk": 10},
            }
        },
    )
    _write(data_dir / "enemies.json", {"enemy_a": {"key": "enemy_a", "name": "敌人A"}})
    _write(data_dir / "items.json", {"item_a": {"itemId": "item_a", "name": "装备A"}})
    _write(data_dir / "bonds.json", {"bond_a": {"name": "盟约A"}})
    _write(
        data_dir / "bosses.json",
        {"boss_a": {"bossId": "boss_a", "name": "领袖A", "enemyKey": "enemy_a"}},
    )
    _write(data_dir / "waves.json", {"wave_a": {"id": "wave_a"}})
    _write(data_dir / "stages.json", {"stage_a": {"id": "stage_a", "name": "关卡A"}})
    _write(data_dir / "garrisons.json", {})
    _write(
        data_dir / "bands.json",
        {"band_a": {"bandId": "band_a", "name": "策略A", "bondIds": ["bond_a"]}},
    )

    data = load_stronghold_data(data_dir)
    assert data.summary()["chess"] == 1
    assert data.summary()["bonds"] == 1
    bundle = knowledge_bundle_from_stronghold(data_dir, version="v1")
    entity_ids = {entity.entity_id for entity in bundle.entities}
    assert {
        "chess_a",
        "bond_a",
        "item_a",
        "enemy_a",
        "boss:boss_a",
        "wave_a",
        "stage_a",
        "band_a",
    } <= entity_ids
    relation_kinds = {relation.kind for relation in bundle.relations}
    assert {"contributes_to_bond", "uses_enemy", "strategy_synergy"} <= relation_kinds
