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


def test_mire_controller_stacks_aspd_and_move_speed_and_clears_on_leave() -> None:
    bus = HookBus()
    snapshots: list[tuple[int, float, float]] = []

    def on_tick(event) -> None:
        for enemy in event.get("enemies") or []:
            snapshots.append(
                (
                    enemy.mire_stacks,
                    enemy.terrain_aspd,
                    enemy.terrain_move_mult,
                )
            )

    bus.on("tick", on_tick)
    enemy = _enemy(
        [
            GridPosition(row=0, col=1),
            GridPosition(row=0, col=2),
        ]
    )
    enemy.weight = 3
    enemy.speed = 0.0
    scenario = SimScenario(
        scenario_id="mire",
        life=5,
        max_time_s=1.4,
        operators=[_operator()],
        enemies=[enemy],
        tile_specials={"0,1": "mire"},
        devices=[
            SimDevice(
                device_id="trap_098_mire",
                role="mireController",
                position=GridPosition(row=5, col=5),
                bb={
                    "attack_speed": -0.05,
                    "max_stack_cnt": 10,
                    "move_speed": -0.05,
                    "value": 3,
                },
            )
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=2, hooks=bus)
    assert snapshots
    assert max(row[0] for row in snapshots) >= 4
    assert min(row[1] for row in snapshots) == pytest.approx(-20.0)
    assert min(row[2] for row in snapshots) == pytest.approx(0.8)
    assert result.applied_effects


def test_deepsea_tide_controller_ticks_true_damage_and_slows() -> None:
    bus = HookBus()
    snapshots: list[tuple[float, float, float]] = []

    def on_tick(event) -> None:
        for enemy in event.get("enemies") or []:
            snapshots.append(
                (
                    enemy.hp,
                    enemy.terrain_aspd,
                    enemy.terrain_move_mult,
                )
            )

    bus.on("tick", on_tick)
    enemy = _enemy(
        [
            GridPosition(row=0, col=1),
            GridPosition(row=0, col=2),
        ]
    )
    enemy.hp = 1000
    enemy.speed = 0.0
    scenario = SimScenario(
        scenario_id="deepsea",
        life=5,
        max_time_s=2.2,
        operators=[_operator()],
        enemies=[enemy],
        tile_specials={"0,1": "deepsea"},
        devices=[
            SimDevice(
                device_id="trap_042_tidectrl",
                role="tideController",
                position=GridPosition(row=5, col=5),
                bb={
                    "skill_max_trigger_time": 1,
                    "sea_drown[enemy].damage": 40,
                    "sea_drown[enemy].attack_speed": -0.6,
                    "sea_drown[enemy].move_speed": 0.6,
                },
            )
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=2, hooks=bus)
    assert "device:deepsea" in result.applied_effects
    assert min(row[1] for row in snapshots) == pytest.approx(-60.0)
    assert min(row[2] for row in snapshots) == pytest.approx(0.6)
    assert min(row[0] for row in snapshots) <= 1000.0 - 80.0


def test_cold_wind_gusts_every_interval_and_freezes_an_already_cold_enemy() -> None:
    bus = HookBus()
    frozen: list[bool] = []

    def on_tick(event) -> None:
        for enemy in event.get("enemies") or []:
            frozen.append(enemy.freeze_until > 0)

    bus.on("tick", on_tick)
    enemy = _enemy(
        [
            GridPosition(row=0, col=1),
            GridPosition(row=0, col=2),
        ]
    )
    enemy.speed = 0.0
    scenario = SimScenario(
        scenario_id="coldwind",
        life=5,
        max_time_s=1.2,
        operators=[_operator()],
        enemies=[enemy],
        devices=[
            SimDevice(
                device_id="trap_1112_acblzd",
                role="coldWind",
                position=GridPosition(row=5, col=5),
                bb={"interval": 0.5, "duration": 2.0},
            )
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=2, hooks=bus)
    assert "device:cold-wind" in result.applied_effects
    assert any(frozen)


def test_sandstorm_global_pulse_and_attack_reduction() -> None:
    bus = HookBus()
    operator_atk_mult: list[float] = []
    operator_hp: list[float] = []
    enemy_move_mults: list[float] = []

    def on_tick(event) -> None:
        for operator in event.get("operators") or []:
            operator_atk_mult.append(operator.atk_debuff_mult)
            operator_hp.append(operator.hp)
        for enemy in event.get("enemies") or []:
            enemy_move_mults.append(enemy.device_speed_mult)

    bus.on("tick", on_tick)
    enemy = _enemy(
        [
            GridPosition(row=0, col=1),
            GridPosition(row=0, col=2),
        ]
    )
    enemy.hp = 1000
    enemy.speed = 0.0
    scenario = SimScenario(
        scenario_id="sandstorm",
        life=5,
        max_time_s=2.2,
        operators=[_operator()],
        enemies=[enemy],
        devices=[
            SimDevice(
                device_id="trap_036_storm",
                role="sandstorm",
                position=GridPosition(row=5, col=5),
                bb={
                    "damage": 100,
                    "interval": 2,
                    "atk": -0.5,
                    "sand_storm[enemy].move_speed": -0.4,
                    "duration": 10,
                },
            )
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=2, hooks=bus)
    assert "device:sandstorm" in result.applied_effects
    assert min(operator_atk_mult) == pytest.approx(0.5)
    assert min(enemy_move_mults) == pytest.approx(0.6)
    assert min(operator_hp) <= 900.0


def test_turret_scales_attack_speed_with_highest_bond_layers_and_applies_fragile() -> None:
    bus = HookBus()
    snapshots: list[tuple[float, float]] = []

    def on_tick(event) -> None:
        for enemy in event.get("enemies") or []:
            snapshots.append((enemy.hp, enemy.fragile_scale))

    bus.on("tick", on_tick)
    enemy = _enemy(
        [
            GridPosition(row=0, col=2),
            GridPosition(row=0, col=3),
        ]
    )
    enemy.hp = 1000
    enemy.speed = 0.0
    scenario = SimScenario(
        scenario_id="turret",
        life=5,
        max_time_s=0.5,
        bond_layers={"testShip": 100.0},
        operators=[_operator()],
        enemies=[enemy],
        devices=[
            SimDevice(
                device_id="trap_1104_aclasert",
                role="turret",
                position=GridPosition(row=0, col=0),
                active=True,
                atk=900,
                attack_speed=100,
                base_attack_time=4,
                range_tiles=[GridPosition(row=0, col=2)],
                bb={
                    "attack_speed_per_stack": 1,
                    "max_attack_speed": 300,
                    "damage_scale_per_stack": 0.001,
                    "max_damage_scale": 1.3,
                    "fragile_duration": 2,
                },
            )
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=2, hooks=bus)
    assert "device:turret" in result.applied_effects
    assert snapshots
    assert min(row[0] for row in snapshots) <= 100.0
    # L=100 => 1 + 0.1 fragile; ``max_damage_scale`` 1.3 caps the bonus at
    # 0.3, so 100 layers is 0.1 and 400 layers would be 0.3.
    assert max(row[1] for row in snapshots) == pytest.approx(0.1)
