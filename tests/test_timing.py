from __future__ import annotations

import pytest

from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.hooks import HookBus
from ark_gamer.simulator.scenario import SimEnemy, SimOperator, SimScenario, SimSkill
from ark_gamer.simulator.timing import TICKS_PER_SECOND, frame_seconds, ticks_for_seconds


def _operator(*, interval: float = 1.2) -> SimOperator:
    return SimOperator(
        operator_id="op",
        name="op",
        hp=1000,
        atk=10,
        block=1,
        attack_interval=interval,
        position=GridPosition(row=0, col=1),
        range_tiles=[GridPosition(row=0, col=3)],
    )


def _enemy() -> SimEnemy:
    return SimEnemy(
        enemy_id="enemy",
        hp=100000,
        atk=0,
        speed=0,
        count=1,
        path=[
            GridPosition(row=0, col=3),
            GridPosition(row=0, col=2),
            GridPosition(row=0, col=1),
        ],
    )


def test_frame_rounding() -> None:
    assert TICKS_PER_SECOND == 30
    assert ticks_for_seconds(1.2) == 36
    assert ticks_for_seconds(1.25) == 38
    assert ticks_for_seconds(0.2) == 6
    assert frame_seconds(1.25) == pytest.approx(38 / 30)


def test_attack_times_are_frame_aligned() -> None:
    bus = HookBus()
    times: list[float] = []
    bus.on("after_attack", lambda event: times.append(event["time"]))
    scenario = SimScenario(
        scenario_id="timing-attack",
        life=5,
        max_time_s=3.7,
        operators=[_operator(interval=1.25)],
        enemies=[_enemy()],
    )
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert len(times) >= 3
    assert times[0] == 0.0
    assert times[1] == pytest.approx(38 / 30)
    assert times[2] == pytest.approx(76 / 30)


def test_skill_duration_ends_on_a_frame() -> None:
    operator = _operator(interval=100)
    operator.skills = [
        SimSkill(
            skill_id="skill",
            name="skill",
            duration=0.2,
            sp_cost=1,
            init_sp=1,
            sp_type="INCREASE_WITH_TIME",
            active=True,
        )
    ]
    operator.sp_recovery = 0
    bus = HookBus()
    ends: list[float] = []
    bus.on("skill_end", lambda event: ends.append(event["time"]))
    scenario = SimScenario(
        scenario_id="timing-skill",
        life=5,
        max_time_s=0.5,
        operators=[operator],
        enemies=[_enemy()],
    )
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert ends
    assert ends[0] == pytest.approx(0.2)
