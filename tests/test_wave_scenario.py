from __future__ import annotations

import json
from pathlib import Path

import pytest

from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.scenario import SimOperator, SimScenario
from ark_gamer.simulator.wave_scenario import build_wave_scenario

DATA = Path(__file__).resolve().parents[1] / ".external" / "Stronghold-Protocol" / "data"
VERSION_DATA = DATA / "versions" / "act3autochess-v3_1"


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
                "talents": {
                    "bb": {
                        "Passive.magic_max_count": 4,
                        "Mode_Shushi_Passive.max_hp": 2000,
                        "Mode_Shushi_Passive.base_attack_time": 3,
                    }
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
                "devices": [
                    {
                        "key": "trap_water",
                        "alias": "trap_water#1",
                        "pos": [5, 5],
                        "role": "waterPlatform",
                        "active": True,
                    }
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
    walk = next(enemy for enemy in scenario.enemies if not enemy.flying)
    assert walk.modes is not None
    assert walk.modes.magic_hits == 4
    assert walk.modes.arts is not None
    assert walk.modes.arts.max_hp == 2000
    assert walk.modes.arts.attack_interval == 3
    assert "5,5" in scenario.ranged_deployable_tiles
    assert scenario.tile_specials["5,5"] == "waterPlatform"
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.hp_lost >= 1


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_wave_devices_branches_and_overrides_are_applied() -> None:
    scenario = build_wave_scenario(
        VERSION_DATA,
        "act3autochess_h07_04",
        [],
        round_number=1,
    )
    devices = {device.alias for device in scenario.devices}
    assert {"trap_039_dstnta#1", "trap_039_dstnta#2", "trap_039_dstnta#3", "trap_039_dstnta#4"} <= (
        devices
    )
    dslily = next(enemy for enemy in scenario.enemies if enemy.enemy_id == "enemy_1521_dslily")
    # Override sets ATK 480 / RES 40 before the round-1 ATK scale (0.7).
    assert dslily.atk == pytest.approx(336.0)
    assert dslily.res == pytest.approx(40.0)
    tentacle = next(skill for skill in dslily.skills if skill.prefab_key == "SummonTentac")
    assert {position.key() for position in tentacle.summon_positions} == {
        "5,9",
        "5,11",
        "3,9",
        "3,11",
    }


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_summon_tentacle_stuns_operators_on_branch_tiles() -> None:
    wave = build_wave_scenario(
        VERSION_DATA,
        "act3autochess_h07_04",
        [],
        round_number=1,
    )
    dslily = next(enemy for enemy in wave.enemies if enemy.enemy_id == "enemy_1521_dslily")
    dslily.path = [GridPosition(row=3, col=10), GridPosition(row=3, col=11)]
    dslily.atk = 0.0
    dslily.hp = 100000.0
    dslily.skills = [
        skill.model_copy(update={"init_cooldown": 0.0})
        for skill in dslily.skills
        if skill.prefab_key == "SummonTentac"
    ]
    operator = SimOperator(
        operator_id="op",
        name="op",
        hp=5000,
        atk=0,
        defense=500,
        block=0,
        attack_interval=1.2,
        position=GridPosition(row=5, col=9),
        direction="RIGHT",
        range_tiles=[GridPosition(row=5, col=9)],
    )
    scenario = SimScenario(
        scenario_id="dslily-tentacle",
        life=28,
        max_time_s=1.0,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[dslily],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    assert "enemy-skill:SummonTentac:stun" in result.applied_effects
    assert "status:stun" in result.applied_effects
