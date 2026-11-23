from __future__ import annotations

import json
from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.scenario import SimEnemy, SimScenario
from ark_gamer.simulator.wave_scenario import make_operator

ROOT = Path(__file__).resolve().parents[1]
ACT2_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "upstream_battle_basic.json"
ROUTE = [
    GridPosition(row=9, col=10),
    GridPosition(row=9, col=9),
    GridPosition(row=9, col=8),
    GridPosition(row=9, col=7),
    GridPosition(row=9, col=6),
    GridPosition(row=9, col=5),
    GridPosition(row=9, col=4),
    GridPosition(row=9, col=3),
    GridPosition(row=9, col=2),
]


def _enemy(data, count: int, interval: float) -> SimEnemy:
    stats = data.enemies["enemy_1007_slime"]["stats"]
    return SimEnemy(
        enemy_id="enemy_1007_slime",
        hp=stats["maxHp"],
        atk=stats["atk"],
        defense=stats["def"],
        res=stats["res"],
        speed=stats["moveSpeed"],
        attack_interval=stats["bat"],
        count=count,
        spawn_interval_s=interval,
        path=ROUTE,
    )


@pytest.mark.skipif(
    not ACT2_DATA.exists() or not FIXTURE.exists(),
    reason="Stronghold 0.4.0 data / upstream fixture is not installed",
)
@pytest.mark.parametrize(
    "case",
    ["clear_one", "leak_one", "leak_two", "clear_two", "clear_three"],
)
def test_python_matches_upstream_js_basic_battle(case: str) -> None:
    data = load_stronghold_data(ACT2_DATA)
    expected = json.loads(FIXTURE.read_text(encoding="utf-8"))[case]
    operators = []
    if not case.startswith("leak"):
        operators.append(
            make_operator(
                data,
                "chess_char_1_01_a",
                GridPosition(row=9, col=3),
                "RIGHT",
                apply_effects=False,
            )
        )
    count = 3 if case == "clear_three" else 2 if case in {"leak_two", "clear_two"} else 1
    interval = 1.0 if count > 1 else 0.0
    scenario = SimScenario(
        scenario_id=f"golden-{case}",
        life=28,
        max_time_s=40,
        operators=operators,
        enemies=[_enemy(data, count, interval)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    killed = sum(event.count for event in result.kills)
    leaked = sum(event.count for event in result.leaks)
    assert killed == expected["killed"]
    assert leaked == expected["leaked"]
    assert result.damage_by_type.get("phys", 0.0) == pytest.approx(expected["damage"], abs=1.0)
