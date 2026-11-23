from __future__ import annotations

from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.professions import profile_for
from ark_gamer.simulator.scenario import SimEnemy, SimOperator, SimScenario
from ark_gamer.simulator.wave_scenario import make_operator

ROOT = Path(__file__).resolve().parents[1]
ACT3_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data" / "versions" / "act3autochess-v3_1"


def test_profile_table() -> None:
    assert profile_for("fastshot").target_priority == "fly"
    assert profile_for("splashcaster").splash_radius == pytest.approx(1.1)
    assert profile_for("sword").hit_times == 2
    assert profile_for("artsfghter").damage_type == "arts"
    assert profile_for("centurion").hit_all_blocked
    assert profile_for("slower").slow_duration > 0


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold 0.4.0 data is not installed")
def test_make_operator_applies_profession_profile() -> None:
    data = load_stronghold_data(ACT3_DATA)
    chess_id = next(
        key
        for key, value in data.chess.items()
        if isinstance(value, dict) and value.get("subProfessionId") == "splashcaster"
    )
    operator = make_operator(data, chess_id, GridPosition(row=9, col=5))
    assert operator.sub_profession == "splashcaster"
    assert operator.splash_radius == pytest.approx(1.1)


def test_splash_damage_hits_neighbours() -> None:
    operator = SimOperator(
        operator_id="op",
        name="op",
        hp=1000,
        atk=100,
        block=1,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        range_tiles=[GridPosition(row=0, col=3)],
        splash_radius=1.0,
        splash_ratio=0.5,
    )
    enemies = [
        SimEnemy(
            enemy_id="main",
            hp=1000,
            atk=0,
            speed=0,
            count=1,
            path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)],
        ),
        SimEnemy(
            enemy_id="neighbour",
            hp=1000,
            atk=0,
            speed=0,
            count=1,
            path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)],
        ),
    ]
    scenario = SimScenario(
        scenario_id="splash",
        life=5,
        max_time_s=0.1,
        operators=[operator],
        enemies=enemies,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.damage_by_type["phys"] == pytest.approx(150.0)
