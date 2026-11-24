from __future__ import annotations

import pytest

from ark_gamer.schemas.common import GridPosition
from ark_gamer.schemas.simulation import SimulationOutcome
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.scenario import SimEnemy, SimOperator, SimScenario


def _operator(
    *,
    hp: float = 1000,
    atk: float = 100,
    block: int = 1,
    row: int = 0,
    col: int = 1,
    interval: float = 0.5,
) -> SimOperator:
    return SimOperator(
        operator_id="op",
        name="测试干员",
        hp=hp,
        atk=atk,
        block=block,
        attack_interval=interval,
        position=GridPosition(row=row, col=col),
        range_tiles=[
            GridPosition(row=row, col=col),
            GridPosition(row=row, col=col + 1),
            GridPosition(row=row, col=col + 2),
        ],
    )


def _enemy(**kwargs) -> SimEnemy:
    defaults = {
        "enemy_id": "enemy",
        "hp": 100,
        "atk": 0,
        "speed": 1.0,
        "count": 1,
        "path": [
            GridPosition(row=0, col=3),
            GridPosition(row=0, col=2),
            GridPosition(row=0, col=1),
            GridPosition(row=0, col=0),
        ],
    }
    defaults.update(kwargs)
    return SimEnemy(**defaults)


def test_terrain_path_replans_around_static_wall() -> None:
    from ark_gamer.simulator.deterministic import find_terrain_path

    path = find_terrain_path(0, 0, 0, 3, ["..#.", "...."])
    assert path
    assert path[0].key() == "0,0"
    assert path[-1].key() == "0,3"
    assert all(item.key() != "0,2" for item in path)
    assert len(path) > 4


def test_terrain_path_snaps_an_off_grid_body_to_a_passable_cell() -> None:
    from ark_gamer.simulator.deterministic import find_terrain_path

    path = find_terrain_path(0, 2, 0, 4, ["..#...", "......"])
    assert path
    assert path[-1].key() == "0,4"
    assert all(item.key() != "0,2" for item in path)


def test_terrain_path_returns_empty_when_goal_is_walled_off() -> None:
    from ark_gamer.simulator.deterministic import find_terrain_path

    assert find_terrain_path(0, 0, 0, 4, ["..#..", "..#..", "..#.."]) == []


def test_block_kept_through_stun_freeze_and_unbalance_only() -> None:
    from ark_gamer.simulator.deterministic import _enemy_keeps_block, _make_enemy_state

    enemy = _make_enemy_state(_enemy(), 0.0)
    enemy.stun_until = 1.0
    assert _enemy_keeps_block(enemy, 0.0)
    enemy.freeze_until = 1.0
    assert _enemy_keeps_block(enemy, 0.0)
    enemy.unbalance_until = 1.0
    assert _enemy_keeps_block(enemy, 0.0)
    enemy.sleep_until = 1.0
    assert not _enemy_keeps_block(enemy, 0.0)
    enemy.sleep_until = -1.0
    enemy.fear_until = 1.0
    assert not _enemy_keeps_block(enemy, 0.0)
    enemy.fear_until = -1.0
    enemy.levitate_until = 1.0
    assert not _enemy_keeps_block(enemy, 0.0)
    enemy.levitate_until = -1.0
    enemy.spec.unblockable = True
    assert not _enemy_keeps_block(enemy, 0.0)


def test_enemy_target_priority_is_blocker_then_taunt_then_deploy_order() -> None:
    from ark_gamer.simulator.deterministic import (
        _enemy_target,
        _make_enemy_state,
        _make_operator_state,
    )

    enemy = _make_enemy_state(
        _enemy(hp=1000, atk=10, range_radius=3, apply_way="RANGED"),
        0.0,
    )

    def operator(operator_id: str, col: int, *, aggro: int, taunt: int = 0):
        return _make_operator_state(
            SimOperator(
                operator_id=operator_id,
                name=operator_id,
                hp=1000,
                atk=0,
                block=1,
                attack_interval=1.0,
                position=GridPosition(row=0, col=col),
                range_tiles=[],
                aggro_seq=aggro,
                taunt=taunt,
            )
        )

    blocker = operator("blocker", 2, aggro=0)
    taunt = operator("taunt", 3, aggro=1, taunt=2)
    latest = operator("latest", 4, aggro=9)
    candidates = [latest, taunt, blocker]
    enemy.blocked_by = blocker
    assert _enemy_target(enemy, candidates) is blocker
    enemy.blocked_by = None
    assert _enemy_target(enemy, candidates) is taunt
    taunt.taunt = 0
    assert _enemy_target(enemy, candidates) is latest


def test_default_tick_is_one_thirtieth() -> None:
    scenario = SimScenario(scenario_id="tick", life=1)
    assert scenario.tick_s == pytest.approx(1.0 / 30.0)


def test_basic_block_and_kill() -> None:
    scenario = SimScenario(
        scenario_id="basic",
        life=5,
        operators=[_operator(atk=100)],
        enemies=[_enemy(hp=50)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.outcome is SimulationOutcome.WIN
    assert result.hp_lost == 0
    assert result.surviving_enemies == 0
    assert result.kills[0].count == 1
    assert not result.leaks


def test_block_capacity_leaks_extra_enemy() -> None:
    scenario = SimScenario(
        scenario_id="block-one",
        life=5,
        operators=[_operator(atk=0, block=1)],
        enemies=[_enemy(hp=100, count=2, spawn_interval_s=0.2)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.hp_lost >= 1
    assert result.leaks
    assert result.leaks[0].count >= 1


def test_no_operator_all_leak() -> None:
    scenario = SimScenario(
        scenario_id="no-op",
        life=3,
        operators=[],
        enemies=[_enemy(count=2, spawn_interval_s=0.1)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.hp_lost == 2
    assert result.leaks[0].count == 2
    assert result.outcome is SimulationOutcome.PARTIAL


def test_round_life_loss_is_capped_at_ten() -> None:
    scenario = SimScenario(
        scenario_id="life-cap",
        life=28,
        operators=[],
        enemies=[_enemy(count=12, spawn_interval_s=0.05)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.hp_lost == 10
    assert result.leaks[0].count == 12
    assert result.leaks[0].hp_lost == 12
    assert "life:cap" in result.applied_effects
    assert result.outcome is SimulationOutcome.PARTIAL


def test_round_life_loss_cap_covers_a_large_single_leak() -> None:
    scenario = SimScenario(
        scenario_id="life-cap-boss",
        life=28,
        operators=[],
        enemies=[_enemy(leak_damage=15)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.hp_lost == 10
    assert result.leaks[0].hp_lost == 15
    assert "life:cap" in result.applied_effects


def test_dp_accrues_on_each_frame() -> None:
    scenario = SimScenario(
        scenario_id="dp",
        life=5,
        max_time_s=0.5,
        dp_init=5,
        dp_per_sec=1,
        dp_max=99,
        operators=[_operator(atk=0, block=0)],
        enemies=[_enemy(hp=1000, speed=0)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.dp_final == pytest.approx(5 + 16 / 30)


def test_block_weight_consumes_capacity() -> None:
    scenario = SimScenario(
        scenario_id="block-weight",
        life=5,
        operators=[_operator(atk=0, block=1)],
        enemies=[_enemy(hp=100, block_weight=2)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.leaks
    assert result.leaks[0].count == 1


def test_flying_enemy_ignores_block() -> None:
    scenario = SimScenario(
        scenario_id="flying",
        life=3,
        operators=[_operator(atk=0, block=3)],
        enemies=[_enemy(flying=True)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.leaks[0].count == 1
    assert result.hp_lost == 1


def test_ranged_enemy_stops_to_attack_instead_of_walking_through() -> None:
    scenario = SimScenario(
        scenario_id="ranged",
        life=5,
        max_time_s=6,
        operators=[_operator(atk=0, block=0)],
        enemies=[
            _enemy(
                hp=1000,
                atk=10,
                range_radius=3,
                apply_way="RANGED",
                attack_interval=0.5,
                speed=1.0,
            )
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.hp_lost == 0
    assert result.surviving_enemies == 1


def test_enemy_attack_windup_delays_the_strike() -> None:
    scenario = SimScenario(
        scenario_id="windup",
        life=5,
        max_time_s=1.5,
        operators=[_operator(hp=10, atk=0, block=0)],
        enemies=[
            _enemy(
                hp=1000,
                atk=100,
                range_radius=3,
                apply_way="RANGED",
                attack_interval=10,
                attack_windup=2.0,
                speed=1.0,
            )
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert not any("operator lost" in warning for warning in result.warnings)
    assert result.surviving_enemies == 1


def test_elemental_damage_uses_element_resistance() -> None:
    operator = _operator(atk=100, interval=100)
    operator.damage_type = "elemental"
    scenario = SimScenario(
        scenario_id="elemental",
        life=5,
        max_time_s=0.1,
        operators=[operator],
        enemies=[_enemy(hp=1000, element_res=50, speed=0)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.damage_by_type["elemental"] == pytest.approx(50.0)


def test_operator_skill_applies_slow_cold_and_levitate_statuses() -> None:
    from ark_gamer.simulator.scenario import SimSkill

    for field, event in (
        ("slow_duration", "status:slow"),
        ("cold_duration", "status:cold"),
        ("levitate_duration", "status:levitate"),
    ):
        operator = _operator(atk=10, interval=0.5)
        operator.skills = [
            SimSkill(
                skill_id=field,
                name=field,
                duration=1.0,
                sp_cost=0,
                active=True,
                stun_prob=1.0,
                **{field: 1.0},
            )
        ]
        scenario = SimScenario(
            scenario_id=field,
            life=5,
            max_time_s=0.5,
            operators=[operator],
            enemies=[_enemy(hp=1000, speed=0)],
        )
        result = DeterministicBattleSimulator().simulate_scenario(scenario)
        assert event in result.applied_effects


def test_charged_skill_uses_multiple_charges() -> None:
    from ark_gamer.simulator.hooks import HookBus
    from ark_gamer.simulator.scenario import SimSkill

    operator = _operator(atk=0, interval=100)
    operator.sp_recovery = 1
    operator.skills = [
        SimSkill(
            skill_id="charged",
            name="charged",
            duration=1.0,
            sp_cost=1,
            init_sp=2,
            max_charges=2,
            sp_type="INCREASE_WITH_TIME",
            active=True,
        )
    ]
    scenario = SimScenario(
        scenario_id="charged",
        life=5,
        max_time_s=1.5,
        operators=[operator],
        enemies=[_enemy(hp=1000, speed=0)],
    )
    bus = HookBus()
    starts: list[float] = []
    bus.on("skill_start", lambda event: starts.append(event["time"]))
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert starts[0] == 0.0
    assert len(starts) == 2


def test_on_deploy_skill_casts_once_at_battle_start() -> None:
    from ark_gamer.simulator.hooks import HookBus
    from ark_gamer.simulator.scenario import SimSkill

    operator = _operator(atk=0, interval=100)
    operator.skills = [
        SimSkill(
            skill_id="deploy",
            name="deploy",
            duration=1.0,
            sp_cost=0,
            sp_type="ON_DEPLOY",
            active=True,
        )
    ]
    scenario = SimScenario(
        scenario_id="on-deploy",
        life=5,
        max_time_s=3.0,
        operators=[operator],
        enemies=[_enemy(hp=1000, speed=0)],
    )
    bus = HookBus()
    starts: list[float] = []
    bus.on("skill_start", lambda event: starts.append(event["time"]))
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert starts == [0.0]


def test_skill_range_grid_is_used_while_active() -> None:
    from ark_gamer.simulator.scenario import SimSkill

    operator = _operator(atk=100, interval=0.5)
    operator.range_tiles = [GridPosition(row=0, col=1)]
    operator.range_offsets = []
    operator.skills = [
        SimSkill(
            skill_id="range",
            name="range",
            duration=10.0,
            sp_cost=0,
            range_grid=[(0, 2)],
            active=True,
        )
    ]
    scenario = SimScenario(
        scenario_id="skill-range",
        life=5,
        max_time_s=0.1,
        operators=[operator],
        enemies=[_enemy(hp=1000, speed=0)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.damage_by_type.get("phys", 0) > 0


def test_deterministic_repeat() -> None:
    simulator = DeterministicBattleSimulator()
    scenario = SimScenario(
        scenario_id="same",
        life=5,
        operators=[_operator()],
        enemies=[_enemy(count=3, spawn_interval_s=0.3)],
    )
    first = simulator.simulate_scenario(scenario, seed=7)
    second = simulator.simulate_scenario(scenario, seed=7)
    assert first.model_dump() == second.model_dump()


def test_path_must_be_contiguous() -> None:
    with pytest.raises(ValueError, match="contiguous"):
        SimEnemy(
            enemy_id="bad",
            hp=10,
            path=[GridPosition(row=0, col=0), GridPosition(row=1, col=1)],
        )
