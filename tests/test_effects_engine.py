from __future__ import annotations

from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.scenario import (
    SimEffect,
    SimEnemy,
    SimEnemySkill,
    SimOperator,
    SimScenario,
    SimSkill,
)


def _operator(
    *,
    atk: float = 100,
    hp: float = 1000,
    interval: float = 0.5,
    skills: list[SimSkill] | None = None,
    talents: list[SimEffect] | None = None,
    equipment: list[SimEffect] | None = None,
) -> SimOperator:
    return SimOperator(
        operator_id="op",
        name="测试干员",
        hp=hp,
        atk=atk,
        block=0,
        attack_interval=interval,
        position=GridPosition(row=0, col=1),
        range_tiles=[
            GridPosition(row=0, col=1),
            GridPosition(row=0, col=2),
            GridPosition(row=0, col=3),
        ],
        skills=skills or [],
        talents=talents or [],
        equipment=equipment or [],
    )


def _enemy(*, hp: float, defense: float = 0, count: int = 1) -> SimEnemy:
    return SimEnemy(
        enemy_id="enemy",
        hp=hp,
        atk=0,
        defense=defense,
        speed=0,
        count=count,
        spawn_interval_s=0,
        path=[
            GridPosition(row=0, col=3),
            GridPosition(row=0, col=2),
            GridPosition(row=0, col=1),
            GridPosition(row=0, col=0),
        ],
    )


def test_skill_grants_atk_multiplier_multi_target_and_arts_damage() -> None:
    skill = SimSkill(
        skill_id="skill",
        name="多目标法术",
        sp_cost=0,
        duration=100,
        sp_type="INCREASE_WITH_TIME",
        atk_pct=1.0,
        max_targets=3,
        damage_type="arts",
    )
    scenario = SimScenario(
        scenario_id="skill-multi-target",
        life=5,
        operators=[_operator(skills=[skill])],
        enemies=[_enemy(hp=150, defense=100, count=3)],
        max_time_s=1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert sum(event.count for event in result.kills) == 3
    assert result.damage_by_type.get("arts", 0) > 0
    assert "skill:多目标法术" in result.applied_effects


def test_static_talent_and_equipment_modifiers_are_applied() -> None:
    talent = SimEffect(name="攻击天赋", kind="talent", bb={"atk": 0.5})
    equipment = SimEffect(name="攻击装备", kind="equipment", bb={"atk": 0.2})
    scenario = SimScenario(
        scenario_id="static-effects",
        life=5,
        operators=[_operator(talents=[talent], equipment=[equipment])],
        enemies=[_enemy(hp=170)],
        max_time_s=0.05,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert sum(event.count for event in result.kills) == 1
    assert "talent:攻击天赋" in result.applied_effects
    assert "equipment:攻击装备" in result.applied_effects


def test_bond_layer_scaling_is_applied() -> None:
    bond = SimEffect(
        source_id="testShip",
        name="测试盟约",
        kind="bond",
        layers=10,
        bb={"base_atk": 0.2, "atk_per_stack": 0.01},
    )
    scenario = SimScenario(
        scenario_id="bond-scaling",
        life=5,
        operators=[_operator()],
        enemies=[_enemy(hp=130)],
        max_time_s=0.05,
    )
    scenario.operators[0].bonds.append(bond)
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert sum(event.count for event in result.kills) == 1
    assert "bond:测试盟约" in result.applied_effects


def test_skill_charges_with_time_and_activates() -> None:
    skill = SimSkill(
        skill_id="time-skill",
        name="时间充能",
        sp_cost=1,
        duration=10,
        sp_type="INCREASE_WITH_TIME",
        atk_pct=1.0,
    )
    scenario = SimScenario(
        scenario_id="time-sp",
        life=5,
        operators=[_operator(interval=2.0, skills=[skill])],
        enemies=[_enemy(hp=250)],
        max_time_s=2.1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert sum(event.count for event in result.kills) == 1
    assert "skill:时间充能" in result.applied_effects


def test_operator_skill_stun_is_recorded() -> None:
    skill = SimSkill(
        skill_id="stun-skill",
        name="眩晕技能",
        sp_cost=0,
        duration=10,
        stun_duration=1,
        stun_prob=1,
    )
    scenario = SimScenario(
        scenario_id="operator-stun",
        life=5,
        operators=[_operator(skills=[skill])],
        enemies=[_enemy(hp=1000, count=1)],
        max_time_s=1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "status:stun" in result.applied_effects


def test_enemy_skill_stun_is_recorded() -> None:
    enemy = _enemy(hp=1000)
    enemy.speed = 1
    enemy.skills = [
        SimEnemySkill(
            skill_id="enemy-stun",
            prefab_key="stuncombat",
            stun=2,
            stun_prob=1,
            sp_cost=0,
        )
    ]
    operator = _operator(atk=0, hp=1000)
    operator.block = 1
    scenario = SimScenario(
        scenario_id="enemy-stun",
        life=5,
        operators=[operator],
        enemies=[enemy],
        max_time_s=4,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "status:stun" in result.applied_effects
    assert "enemy-skill:stuncombat" in result.applied_effects


def test_enemy_skill_can_summon_child() -> None:
    parent = _enemy(hp=1000)
    parent.speed = 1
    parent.skills = [
        SimEnemySkill(
            skill_id="summon",
            prefab_key="summon",
            summon_key="enemy_child",
            sp_cost=0,
            cooldown=0,
        )
    ]
    child = _enemy(hp=100)
    child.enemy_id = "enemy_child"
    child.spawn_at_s = 999
    operator = _operator(atk=0, hp=1000)
    operator.block = 1
    scenario = SimScenario(
        scenario_id="summon",
        life=5,
        operators=[operator],
        enemies=[parent, child],
        max_time_s=4,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "enemy-summon:enemy_child" in result.applied_effects


def test_bond_revive_restores_operator_once() -> None:
    revive = SimEffect(
        source_id="indomShip",
        name="不屈",
        kind="bond",
        bb={"base_prob": 1.0, "prob_per_stack": 0.0},
    )
    operator = _operator(hp=10)
    operator.block = 1
    operator.bonds.append(revive)
    enemy = _enemy(hp=1000)
    enemy.atk = 10000
    enemy.speed = 1
    scenario = SimScenario(
        scenario_id="revive",
        life=5,
        operators=[operator],
        enemies=[enemy],
        max_time_s=4,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "bond:revive" in result.applied_effects
    assert any("operator revived" in warning for warning in result.warnings)


def test_enemy_does_not_move_before_spawn_time() -> None:
    enemy = _enemy(hp=100)
    enemy.spawn_at_s = 5
    enemy.speed = 3
    scenario = SimScenario(
        scenario_id="spawn-timing",
        life=5,
        operators=[],
        enemies=[enemy],
        max_time_s=4.9,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.leaks == []
    assert result.surviving_enemies == 1


def test_equipment_self_damage_can_defeat_operator() -> None:
    equipment = SimEffect(
        name="源石溶剂",
        kind="equipment",
        bb={"self_damage_per_sec": 100},
    )
    scenario = SimScenario(
        scenario_id="self-damage",
        life=5,
        operators=[_operator(hp=100, equipment=[equipment])],
        enemies=[_enemy(hp=10000, count=1)],
        max_time_s=2,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert any("operator lost" in warning for warning in result.warnings)
