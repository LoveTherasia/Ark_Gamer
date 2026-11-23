from __future__ import annotations

from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.scenario import (
    SimEnemy,
    SimOperator,
    SimScenario,
    SimSkill,
    SimTokenSpawn,
)
from ark_gamer.simulator.token_spawns import build_token_spawns

ROOT = Path(__file__).resolve().parents[1]
ACT3_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data" / "versions" / "act3autochess-v3_1"


def _has_data() -> bool:
    return (ACT3_DATA / "config.json").is_file() and (ACT3_DATA / "chess.json").is_file()


def test_skill_spawns_token_and_token_attacks() -> None:
    operator = SimOperator(
        operator_id="summoner",
        name="summoner",
        hp=1000,
        atk=0,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        range_offsets=[(0, 1), (0, 2)],
        skills=[
            SimSkill(
                skill_id="spawn",
                name="spawn",
                duration=5,
                sp_cost=0,
                init_sp=1,
                sp_type="INCREASE_WITH_TIME",
            )
        ],
        token_spawns=[
            SimTokenSpawn(
                token_id="token_test",
                name="token",
                trigger="skill_start",
                skill_id="spawn",
                duration=2,
                spawn_mode="adjacent",
                hp=100,
                atk=100,
                block=0,
                attack_interval=0.5,
                range_offsets=[(0, 0)],
                damage_type="phys",
            )
        ],
    )
    enemy = SimEnemy(
        enemy_id="enemy",
        hp=10000,
        atk=0,
        speed=0,
        count=1,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
    )
    scenario = SimScenario(
        scenario_id="token",
        operators=[operator],
        enemies=[enemy],
        max_time_s=0.6,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "token:spawn:token_test" in result.applied_effects
    assert result.damage_by_type["phys"] > 0


def test_token_expires_after_duration() -> None:
    operator = SimOperator(
        operator_id="summoner",
        name="summoner",
        hp=1000,
        atk=0,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        range_offsets=[(0, 1)],
        skills=[
            SimSkill(
                skill_id="spawn",
                name="spawn",
                duration=5,
                sp_cost=0,
                init_sp=1,
                sp_type="INCREASE_WITH_TIME",
            )
        ],
        token_spawns=[
            SimTokenSpawn(
                token_id="token_test",
                name="token",
                trigger="skill_start",
                skill_id="spawn",
                duration=1,
                spawn_mode="adjacent",
                hp=100,
                atk=0,
                block=0,
                attack_interval=1,
            )
        ],
    )
    scenario = SimScenario(
        scenario_id="token-expire",
        operators=[operator],
        enemies=[
            SimEnemy(
                enemy_id="enemy",
                hp=10000,
                atk=0,
                speed=0,
                count=1,
                path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
            )
        ],
        max_time_s=1.2,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "token:expire:token_test" in result.applied_effects


@pytest.mark.skipif(not _has_data(), reason="Stronghold 0.4.0 data is not installed")
def test_act3_token_spawn_rules() -> None:
    data = load_stronghold_data(ACT3_DATA)
    cases = [
        ("char_2015_dusk", "skchr_dusk_3", "token_10015_dusk_drgn", "attack"),
        ("char_4016_kazema", "skchr_kazema_2", "token_10022_kazema_shadow", "skill_start"),
        ("char_1014_nearl2", "skchr_nearl2_3", "token_10019_nearl2_sword", "skill_start"),
        ("char_391_rosmon", "skchr_rosmon_3", "token_10012_rosmon_shield", "skill_start"),
        ("char_484_robrta", "skchr_robrta_2", "token_10018_robrta_mach", "skill_end"),
    ]
    for char_id, skill_id, token_id, trigger in cases:
        spawns = build_token_spawns(data.tokens, char_id, skill_id)
        assert spawns, (char_id, skill_id)
        assert spawns[0].token_id == token_id
        assert spawns[0].trigger == trigger
        assert spawns[0].hp > 0
