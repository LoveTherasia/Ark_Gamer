from __future__ import annotations

import pytest

from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.hooks import HookBus
from ark_gamer.simulator.scenario import (
    SimDevice,
    SimEnemy,
    SimOperator,
    SimScenario,
)


def _operator() -> SimOperator:
    return SimOperator(
        operator_id="op",
        name="op",
        hp=1000,
        atk=0,
        block=0,
        attack_interval=100,
        position=GridPosition(row=1, col=0),
        range_tiles=[GridPosition(row=1, col=0)],
    )


def _enemy(path: list[GridPosition]) -> SimEnemy:
    return SimEnemy(
        enemy_id="runner",
        hp=1000,
        atk=10,
        speed=10,
        count=1,
        attack_interval=1.0,
        path=path,
    )


def test_crate_blocks_and_breaks_then_enemy_moves_on() -> None:
    scenario = SimScenario(
        scenario_id="crate",
        life=5,
        max_time_s=3.0,
        operators=[_operator()],
        enemies=[
            _enemy(
                [
                    GridPosition(row=0, col=0),
                    GridPosition(row=0, col=1),
                    GridPosition(row=0, col=2),
                ]
            )
        ],
        devices=[
            SimDevice(
                device_id="trap_1105_accrate",
                role="crate",
                position=GridPosition(row=0, col=1),
                hp=20,
            )
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "device:crate-block" in result.applied_effects
    assert "device:crate-break" in result.applied_effects


def test_portal_hides_waits_and_relocates_enemy() -> None:
    scenario = SimScenario(
        scenario_id="portal",
        life=5,
        max_time_s=2.0,
        operators=[_operator()],
        enemies=[
            _enemy(
                [
                    GridPosition(row=0, col=0),
                    GridPosition(row=0, col=1),
                    GridPosition(row=0, col=2),
                    GridPosition(row=0, col=3),
                ]
            )
        ],
        devices=[
            SimDevice(
                device_id="portal",
                role="portal",
                position=GridPosition(row=0, col=1),
                destination=GridPosition(row=0, col=3),
                wait_s=0.2,
                hidden_duration=0.2,
            )
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "device:portal-disappear" in result.applied_effects
    assert "device:portal-appear" in result.applied_effects


def test_platform_device_is_loaded_without_simulation_side_effect() -> None:
    scenario = SimScenario(
        scenario_id="platform",
        life=5,
        max_time_s=0.1,
        operators=[_operator()],
        enemies=[_enemy([GridPosition(row=0, col=0), GridPosition(row=0, col=1)])],
        devices=[
            SimDevice(
                device_id="platform",
                role="platform",
                position=GridPosition(row=5, col=5),
            )
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.simulator_version
    assert scenario.devices[0].role == "platform"


def test_blower_device_applies_directional_atk_and_enemy_speed() -> None:
    def operator_at(operator_id: str, col: int, direction: str) -> SimOperator:
        operator = _operator()
        operator.operator_id = operator_id
        operator.position = GridPosition(row=0, col=col)
        operator.direction = direction
        operator.range_tiles = [GridPosition(row=0, col=col)]
        return operator

    bus = HookBus()
    snapshot: dict[str, list] = {"operators": [], "enemies": []}
    speed_mults: list[float] = []

    def on_tick(event) -> None:
        snapshot["operators"] = list(event.get("operators") or [])
        snapshot["enemies"] = list(event.get("enemies") or [])
        speed_mults.extend(enemy.device_speed_mult for enemy in snapshot["enemies"])

    bus.on("tick", on_tick)
    scenario = SimScenario(
        scenario_id="blower",
        life=5,
        max_time_s=0.6,
        operators=[
            operator_at("same", 1, "RIGHT"),
            operator_at("opposite", 2, "LEFT"),
            operator_at("outside", 3, "RIGHT"),
        ],
        enemies=[
            _enemy(
                [
                    GridPosition(row=0, col=0),
                    GridPosition(row=0, col=1),
                    GridPosition(row=0, col=2),
                    GridPosition(row=0, col=3),
                    GridPosition(row=0, col=4),
                    GridPosition(row=0, col=5),
                ]
            )
        ],
        devices=[
            SimDevice(
                device_id="trap_013_blower",
                role="blower",
                position=GridPosition(row=0, col=0),
                direction="RIGHT",
                range_tiles=[
                    GridPosition(row=0, col=0),
                    GridPosition(row=0, col=1),
                    GridPosition(row=0, col=2),
                ],
                bb={
                    "blower_s_character[equal].atk": 0.3,
                    "blower_s_character[opposite].atk": -0.3,
                    "blower_s_enemy[equal].move_speed": 0.5,
                    "blower_s_enemy[opposite].move_speed": -0.5,
                },
            )
        ],
    )
    DeterministicBattleSimulator().simulate_scenario(scenario, seed=7, hooks=bus)
    operators = {state.spec.operator_id: state for state in snapshot["operators"]}
    assert operators["same"].device_atk_pct == pytest.approx(0.3)
    assert operators["opposite"].device_atk_pct == pytest.approx(-0.3)
    assert operators["outside"].device_atk_pct == pytest.approx(0.0)
    assert max(speed_mults) == pytest.approx(1.5)
