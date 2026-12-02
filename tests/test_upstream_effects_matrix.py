from __future__ import annotations

import json
from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.hooks import HookBus
from ark_gamer.simulator.scenario import SimEnemy, SimScenario
from ark_gamer.simulator.wave_scenario import make_operator

ROOT = Path(__file__).resolve().parents[1]
ACT2_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "upstream_effects_matrix.json"


def _load_payload() -> dict:
    if not FIXTURE.exists():
        return {"cases": []}
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


PAYLOAD = _load_payload()
CASES = PAYLOAD.get("cases", [])


@pytest.mark.skipif(not ACT2_DATA.exists(), reason="Stronghold data is not installed")
@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_effects_matrix_matches_upstream_js(case: dict) -> None:
    """Skills/talents cross-checked against Stronghold-Protocol's generic content.

    A stationary training dummy keeps every case on the same target so the test
    measures skill/talent values, not movement or leak timing. Both engines use
    their automatic cast policy; the fixture records the JS result.
    """

    payload = PAYLOAD
    dummy = payload["dummy"]
    data = load_stronghold_data(ACT2_DATA)
    route = [GridPosition(row=9, col=col) for col in range(10, 1, -1)]
    operator = make_operator(
        data,
        case["op"],
        GridPosition(row=int(case["row"]), col=int(case["col"])),
        case["dir"],
        apply_effects=True,
    )
    enemy = SimEnemy(
        enemy_id="dummy",
        hp=float(dummy["hp"]),
        atk=float(case.get("dummy_atk", dummy["atk"])),
        defense=float(dummy["def"]),
        res=float(dummy["res"]),
        speed=float(case.get("dummy_speed", dummy["speed"])),
        attack_interval=float(dummy["bat"]),
        count=1,
        spawn_interval_s=0.0,
        path=route,
    )
    scenario = SimScenario(
        scenario_id=case["name"],
        life=28,
        max_time_s=float(payload["time_limit"]),
        auto_cast_skills=True,
        operators=[operator],
        enemies=[enemy],
    )
    bus = HookBus()
    casts = 0

    def on_skill_start(event) -> None:
        nonlocal casts
        casts += 1

    bus.on("skill_start", on_skill_start)
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7, hooks=bus)
    expected = case["expected"]

    assert sum(event.count for event in result.kills) == 0
    # Upstream reports a dummy still alive at the time limit as leaked; the
    # Python core reports it as a survivor instead.
    assert (
        sum(event.count for event in result.leaks) + result.surviving_enemies == expected["leaks"]
    )
    total = sum(result.damage_by_type.values())
    tolerance = 1.0 if case.get("strict") else float(case["damage_tolerance"])
    assert total == pytest.approx(expected["damage"], abs=tolerance)

    if expected["casts"] > 0:
        assert casts >= 1
    else:
        assert casts == 0

    if case.get("strict"):
        for damage_type, amount in expected["damage_by_type"].items():
            assert result.damage_by_type.get(damage_type, 0.0) == pytest.approx(amount, abs=1.0)
        unit = next(stats for stats in result.unit_stats if stats.side == "operator")
        assert unit.attacks == expected["attacks"]
        assert casts == expected["casts"]
