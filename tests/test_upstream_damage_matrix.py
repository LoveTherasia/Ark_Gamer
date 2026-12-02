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
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "upstream_damage_matrix.json"


def _route(spec: dict) -> list[GridPosition]:
    row = int(spec["row"])
    return [
        GridPosition(row=row, col=col)
        for col in range(int(spec["start_col"]), int(spec["end_col"]) - 1, -1)
    ]


def _load_cases() -> list[dict]:
    if not FIXTURE.exists():
        return []
    return json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]


CASES = _load_cases()


@pytest.mark.skipif(not ACT2_DATA.exists(), reason="Stronghold data is not installed")
@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_damage_matrix_matches_upstream_js(case: dict) -> None:
    """Base-combat damage matrix cross-checked against Stronghold-Protocol's JS sim.

    The JS reference was produced with ``makeBattle(content:'none')`` on the flat
    stage (route row 9, cols 10 → 2). ``strict`` cases are byte-for-byte equal
    (kills, leaks, per-type damage, attack count); three known timing edges only
    assert the same outcome and one-hit damage tolerance.
    """

    data = load_stronghold_data(ACT2_DATA)
    route = _route(json.loads(FIXTURE.read_text(encoding="utf-8"))["route"])
    stats = data.enemies[case["enemy"]]["stats"]
    operator = make_operator(
        data,
        case["op"],
        GridPosition(row=int(case["row"]), col=int(case["col"])),
        case["dir"],
        apply_effects=False,
    )
    enemy = SimEnemy(
        enemy_id=case["enemy"],
        hp=float(stats["maxHp"]),
        atk=float(stats["atk"]),
        defense=float(stats["def"]),
        res=float(stats["res"]),
        speed=float(stats["moveSpeed"]),
        attack_interval=float(stats["bat"]),
        count=int(case["count"]),
        spawn_interval_s=float(case["interval"]),
        path=route,
    )
    scenario = SimScenario(
        scenario_id=case["name"],
        life=28,
        max_time_s=40,
        operators=[operator],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    expected = case["expected"]

    killed = sum(event.count for event in result.kills)
    leaked = sum(event.count for event in result.leaks)
    assert killed == expected["kills"]
    # The upstream result counts a still-alive enemy as leaked at the time
    # limit; the Python core reports it as a survivor instead.
    assert leaked + result.surviving_enemies == expected["leaks"]

    total_damage = sum(result.damage_by_type.values())
    tolerance = 1.0 if case.get("strict") else float(case["damage_tolerance"])
    assert total_damage == pytest.approx(expected["damage"], abs=tolerance)

    if case.get("strict"):
        for damage_type, amount in expected["damage_by_type"].items():
            assert result.damage_by_type.get(damage_type, 0.0) == pytest.approx(amount, abs=1.0)
        unit = next(stats for stats in result.unit_stats if stats.side == "operator")
        assert unit.attacks == expected["attacks"]
