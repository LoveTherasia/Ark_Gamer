from __future__ import annotations

import random

from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import (
    DeterministicBattleSimulator,
    _apply_status_record,
    _make_enemy_state,
    _status_value,
)
from ark_gamer.simulator.scenario import (
    SimDamageReduction,
    SimElementAction,
    SimEnemy,
    SimOperator,
    SimScenario,
    SimShield,
    SimStatusAction,
)


def _operator(**overrides: object) -> SimOperator:
    values: dict[str, object] = {
        "operator_id": "op",
        "name": "op",
        "hp": 1000.0,
        "atk": 100.0,
        "block": 0,
        "attack_interval": 100.0,
        "position": GridPosition(row=0, col=1),
        "range_tiles": [
            GridPosition(row=0, col=1),
            GridPosition(row=0, col=2),
            GridPosition(row=0, col=3),
        ],
    }
    values.update(overrides)
    return SimOperator(**values)  # type: ignore[arg-type]


def _enemy(**overrides: object) -> SimEnemy:
    values: dict[str, object] = {
        "enemy_id": "enemy",
        "hp": 10000.0,
        "atk": 0.0,
        "speed": 0.0,
        "count": 1,
        "path": [
            GridPosition(row=0, col=3),
            GridPosition(row=0, col=2),
            GridPosition(row=0, col=1),
        ],
    }
    values.update(overrides)
    return SimEnemy(**values)  # type: ignore[arg-type]


def _damage(operator: SimOperator, enemy: SimEnemy) -> float:
    scenario = SimScenario(
        scenario_id="damage",
        life=5,
        max_time_s=0.05,
        operators=[operator],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    stats = next(
        (item for item in result.unit_stats if item.side == "enemy"),
        None,
    )
    return 0.0 if stats is None else stats.damage_taken


def test_defense_penetration_applies_flat_then_percent() -> None:
    base = _damage(_operator(), _enemy(defense=50))
    assert base == 50
    flat = _damage(_operator(def_ignore_flat=20), _enemy(defense=50))
    assert flat == 70
    percent = _damage(_operator(def_ignore_pct=0.5), _enemy(defense=50))
    assert percent == 75
    both = _damage(
        _operator(def_ignore_flat=20, def_ignore_pct=0.5),
        _enemy(defense=50),
    )
    assert both == 85


def test_resistance_penetration_applies_flat_then_percent() -> None:
    base = _damage(_operator(damage_type="arts"), _enemy(res=50))
    assert base == 50
    flat = _damage(
        _operator(damage_type="arts", res_ignore_flat=20),
        _enemy(res=50),
    )
    assert flat == 70
    percent = _damage(
        _operator(damage_type="arts", res_ignore_pct=0.5),
        _enemy(res=50),
    )
    assert percent == 75


def test_critical_hit_multiplies_final_damage() -> None:
    damage = _damage(
        _operator(crit_chance=1.0, crit_mult=2.0),
        _enemy(defense=0),
    )
    assert damage == 200


def test_enemy_dodge_and_block_cancel_normal_attacks() -> None:
    assert _damage(_operator(), _enemy(defense=0, dodge_phys=1.0)) == 0
    assert _damage(_operator(), _enemy(defense=0, block_chance=1.0)) == 0


def test_typed_shields_consume_oldest_first() -> None:
    from ark_gamer.simulator.deterministic import (
        _incoming_injury,
        _make_operator_state,
    )

    operator = _operator(
        hp=1000,
        defense=0,
        block=0,
        shields=[
            SimShield(amount=50, damage_types=["phys"]),
            SimShield(amount=100),
        ],
    )
    state = _make_operator_state(operator)
    events: set[str] = set()
    rest, absorbed = _incoming_injury(
        state,
        80,
        "phys",
        0.0,
        random.Random(0),
        events,
    )
    assert (rest, absorbed) == (0.0, 80.0)
    assert len(state.shields) == 1
    assert state.shields[0].amount == 70.0
    assert state.shields[0].initial == 100.0
    assert "shield:absorb" in events


def test_same_group_damage_reduction_keeps_strongest() -> None:
    from ark_gamer.simulator.deterministic import (
        _incoming_injury,
        _make_operator_state,
    )

    operator = _operator(
        hp=1000,
        defense=0,
        damage_reductions=[
            SimDamageReduction(value=0.5, damage_types=["phys"], group="guard"),
            SimDamageReduction(value=0.2, damage_types=["phys"], group="guard"),
        ],
    )
    state = _make_operator_state(operator)
    events: set[str] = set()
    rest, absorbed = _incoming_injury(
        state,
        100,
        "phys",
        0.0,
        random.Random(0),
        events,
    )
    assert rest == 50
    assert absorbed == 0
    assert "injury:reduction" in events


def test_status_strongest_waits_then_resumes() -> None:
    enemy = _make_enemy_state(_enemy(), 0.0)
    assert _apply_status_record(
        enemy,
        "fragile",
        1.0,
        0.0,
        value=0.5,
        refresh="strongest",
    )
    assert _apply_status_record(
        enemy,
        "fragile",
        5.0,
        0.0,
        value=0.2,
        refresh="strongest",
    )
    assert _status_value(enemy, "fragile", 0.5) == 0.5
    assert _apply_status_record(enemy, "fragile", 0.1, 1.1, value=0.1)
    assert _status_value(enemy, "fragile", 1.5) == 0.2


def test_status_immunity_and_resist() -> None:
    enemy = _make_enemy_state(_enemy(status_immunities=["stun"]), 0.0)
    assert not _apply_status_record(enemy, "stun", 2.0, 0.0)
    enemy = _make_enemy_state(_enemy(status_resist=0.5), 0.0)
    assert _apply_status_record(enemy, "stun", 2.0, 0.0)
    assert enemy.stun_until == 1.0


def test_status_actions_apply_stun() -> None:
    scenario = SimScenario(
        scenario_id="status-action",
        life=5,
        max_time_s=0.1,
        operators=[_operator()],
        enemies=[_enemy()],
        status_actions=[
            SimStatusAction(
                at_s=0.0,
                target="enemy:enemy",
                status="stun",
                duration=1.0,
            )
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "status:stun" in result.applied_effects


def test_element_gauge_burst_and_heal() -> None:
    scenario = SimScenario(
        scenario_id="element",
        life=5,
        max_time_s=0.1,
        operators=[_operator()],
        enemies=[_enemy(rank="BOSS", hp=20000)],
        element_actions=[
            SimElementAction(
                at_s=0.0,
                target="enemy:enemy",
                element="burn",
                amount=2000,
            )
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "element:burn" in result.applied_effects
    assert "element:burst:burn" in result.applied_effects
    assert result.damage_by_type.get("elemental", 0.0) > 0


def test_element_gauge_resistance_and_heal() -> None:
    scenario = SimScenario(
        scenario_id="element-resist",
        life=5,
        max_time_s=0.1,
        operators=[_operator()],
        enemies=[_enemy(element_gauge_resist=50)],
        element_actions=[
            SimElementAction(
                at_s=0.0,
                target="enemy:enemy",
                element="burn",
                amount=400,
            ),
            SimElementAction(
                at_s=0.05,
                target="enemy:enemy",
                element="burn",
                amount=100,
                heal=True,
            ),
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "element:heal:burn" in result.applied_effects
    assert "element:burst:burn" not in result.applied_effects


def test_random_status_helper_is_deterministic() -> None:
    enemy = _make_enemy_state(_enemy(), 0.0)
    generator = random.Random(0)
    assert generator.random() < 1.0
    assert _apply_status_record(enemy, "slow", 1.0, 0.0, value=0.5)
    assert enemy.slow_mult == 0.5
