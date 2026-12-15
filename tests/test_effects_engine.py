from __future__ import annotations

import json
from pathlib import Path

import pytest

from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import (
    DeterministicBattleSimulator,
    _apply_enemy_damage_decay,
    _enemy_attack_power,
    _enemy_damage_taken_mult,
    _enemy_defense,
    _make_enemy_state,
    _sync_enemy_refraction,
)
from ark_gamer.simulator.effect_coverage import effect_coverage
from ark_gamer.simulator.effects import (
    bond_effect,
    bond_global_effects,
    doc_bond_spec,
    enemy_aura_effect,
    enemy_conditional_stats,
    enemy_death_effects,
    enemy_echo_ratios,
    enemy_mode_effect,
    enemy_normal_attack_profile,
    enemy_normal_target_caps,
    enemy_rebirth_effect,
    enemy_shield_effects,
    enemy_skills,
    enemy_summon_rules,
    enemy_talent_effects,
    kjerag_giant_spawn,
    skill_from_record,
    ursus_bond_spec,
)
from ark_gamer.simulator.hooks import HookBus
from ark_gamer.simulator.scenario import (
    SimDocBond,
    SimEffect,
    SimEnemy,
    SimEnemyConfinement,
    SimEnemyDeathSpawn,
    SimEnemySkill,
    SimOperator,
    SimSargonBond,
    SimScenario,
    SimSkill,
)

ROOT = Path(__file__).resolve().parents[1]
V3_1_1_DATA = (
    ROOT / ".external" / "Stronghold-Protocol" / "data" / "versions" / "act3autochess-v3_1_1"
)


def _real_data():
    from ark_gamer.data.stronghold_data import load_stronghold_data

    return load_stronghold_data(V3_1_1_DATA)


def _chess_skill(chess: dict, skill_id: str) -> dict:
    return next(skill for skill in chess.get("skills") or [] if skill.get("skillId") == skill_id)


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


def test_attached_element_gauge_bursts() -> None:
    skill = SimSkill(
        skill_id="element-gauge",
        name="灼燃附着",
        sp_cost=0,
        duration=30,
        sp_type="INCREASE_WITH_TIME",
        element="burn",
        element_gauge_ratio=1.0,
    )
    scenario = SimScenario(
        scenario_id="element-gauge",
        life=5,
        operators=[_operator(skills=[skill])],
        enemies=[_enemy(hp=100000)],
        max_time_s=10,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "element:burn" in result.events
    assert "element:burst:burn" in result.events


def test_skill_parser_reads_attached_element_damage() -> None:
    attached = skill_from_record(
        {
            "skillId": "ep-attached",
            "name": "附着",
            "skillType": "MANUAL",
            "duration": 10,
            "bb": {"ep_damage_ratio": 0.2},
            "desc": "攻击时附带攻击力20%的灼燃损伤",
        }
    )
    assert attached.element == "burn"
    assert attached.element_gauge_ratio == 0.2
    assert attached.element_of_damage is False

    of_damage = skill_from_record(
        {
            "skillId": "ep-damage",
            "name": "伤害比例",
            "skillType": "MANUAL",
            "duration": 10,
            "bb": {"ep_damage_ratio": 0.5},
            "desc": "造成伤害50%的凋亡损伤",
        }
    )
    assert of_damage.element == "apoptosis"
    assert of_damage.element_of_damage is True


def test_skill_parser_reads_generic_blackboard_aliases() -> None:
    skill = skill_from_record(
        {
            "skillId": "generic-aliases",
            "name": "通用别名",
            "skillType": "MANUAL",
            "duration": 10,
            "bb": {
                "attack@atk": 0.4,
                "skill@def": 0.2,
                "attack@max_target": 3,
                "attack@base_attack_time": -0.25,
                "def_penetrate_fixed": 120,
                "magic_resist_penetrate_fixed": 15,
                "def_penetrate": 0.3,
                "one_minus_status_resistance": -0.5,
                "attack@heal_scale": 1.2,
            },
            "desc": "攻击力提升，治疗友方单位",
        }
    )
    assert skill.atk_pct == 0.4
    assert skill.def_pct == 0.2
    assert skill.max_targets == 3
    assert skill.bat_pct == -0.25
    assert skill.def_ignore_flat == 120
    assert skill.res_ignore_flat == 15
    assert skill.def_ignore_pct == 0.3
    assert skill.status_resist == 0.5
    assert skill.ally_heal_scale == 1.2


def test_skill_parser_reads_projectile_speed_fields() -> None:
    skill = skill_from_record(
        {
            "skillId": "projectile-speed",
            "duration": 10,
            "bb": {
                "attack@projectile_move_speed": 1.0,
                "attack@projectile_turn_speed": 5.0,
                "projectile_life_time": 3.5,
                "projectile_move_scale": 0.05,
            },
        }
    )
    assert skill.projectile_speed == 1.0
    assert skill.projectile_turn_speed == 5.0
    assert skill.projectile_life_time == 3.5
    assert skill.enemy_projectile_scale == 0.05


def test_skill_parser_reads_element_variants() -> None:
    skill = skill_from_record(
        {
            "skillId": "element-variants",
            "duration": 10,
            "bb": {
                "attack@ep_damage_ratio": 0.15,
                "ep_damage_ratio_boss": 0.2124,
                "attack@extra_ep_damage_scale": 0.3,
                "talent@ep_break_recover_speed": 0.5,
                "agoat2_s_1[aura].ep_heal_ratio": 0.06,
            },
            "desc": "攻击附带凋亡损伤",
        }
    )
    assert skill.element == "apoptosis"
    assert skill.element_gauge_ratio == 0.15
    assert skill.element_gauge_ratio_boss == 0.2124
    assert skill.extra_element_damage_scale == 0.3
    assert skill.element_burst_recover_speed == 0.5
    assert skill.element_heal_ratio == 0.06


@pytest.mark.skipif(not V3_1_1_DATA.exists(), reason="Stronghold data is not installed")
def test_v3_1_1_operator_element_ratios_attach_only_own_hits() -> None:
    data = _real_data()

    caledo_s1 = skill_from_record(_chess_skill(data.chess["chess_char_1_20_a"], "skchr_caledo_1"))
    assert caledo_s1.element == "necrosis"
    assert caledo_s1.element_gauge_ratio == pytest.approx(0.5)
    assert caledo_s1.element_of_damage is False

    # The plain 0.15 conversion is shadowed by ``attack@ep_damage_ratio``
    # (0.25) for the on-hit rider.
    caledo_s2 = skill_from_record(_chess_skill(data.chess["chess_char_1_20_a"], "skchr_caledo_2"))
    assert caledo_s2.element == "necrosis"
    assert caledo_s2.element_gauge_ratio == pytest.approx(0.25)

    clemnt = skill_from_record(_chess_skill(data.chess["chess_char_6_04_a"], "skchr_clemnt_1"))
    assert clemnt.element == "erosion"
    assert clemnt.element_gauge_ratio == pytest.approx(0.25)
    assert clemnt.element_of_damage is True

    # 余 S1 is a retaliatory burn and 酒神 S3 is a per-second DoT; neither is
    # this skill's own per-hit gauge.
    yu = skill_from_record(_chess_skill(data.chess["chess_char_4_07_a"], "skchr_yu_1"))
    assert yu.element == "burn"
    assert yu.element_gauge_ratio == 0.0

    phatm_s3 = skill_from_record(_chess_skill(data.chess["chess_char_6_07_a"], "skchr_phatm2_3"))
    assert phatm_s3.element == "neural"
    assert phatm_s3.element_gauge_ratio == 0.0


@pytest.mark.skipif(not V3_1_1_DATA.exists(), reason="Stronghold data is not installed")
def test_v3_1_1_element_token_and_m_ratios_are_parsed_but_partial() -> None:
    data = _real_data()
    phatm_s2 = skill_from_record(_chess_skill(data.chess["chess_char_6_07_a"], "skchr_phatm2_2"))
    assert phatm_s2.element == "neural"
    assert phatm_s2.element_gauge_ratio == 0.0
    assert phatm_s2.element_gauge_ratio_token == pytest.approx(0.15)

    vvana_talent = data.chess["chess_char_5_11_a"]["talents"][0]["bb"]
    assert vvana_talent["ep_damage_ratio_m"] == 0.0

    rows = {row["key"]: row for row in effect_coverage(V3_1_1_DATA)["keys"]}
    assert rows["ep_damage_ratio_token"]["status"] == "partial"
    assert rows["ep_damage_ratio_m"]["status"] == "partial"


@pytest.mark.skipif(not V3_1_1_DATA.exists(), reason="Stronghold data is not installed")
def test_v3_1_1_enemy_element_ratio_feeds_skill_or_flame_zone() -> None:
    data = _real_data()
    flame = next(
        skill
        for skill in enemy_skills(data.enemies["enemy_1174_duholy"])
        if skill.prefab_key == "Flame"
    )
    assert flame.zone is not None
    assert flame.zone.element == "burn"
    assert flame.zone.element_amount == pytest.approx(900.0)

    mlasrt = enemy_skills(data.enemies["enemy_1183_mlasrt"])[0]
    assert mlasrt.element == "erosion"
    assert mlasrt.bb["ep_damage_ratio"] == pytest.approx(0.35)


def test_skill_parser_reads_main_target_stun() -> None:
    skill = skill_from_record(
        {
            "skillId": "stun-main",
            "duration": 10,
            "bb": {"attack@stun": 0.8, "attack@stun_main": 1.5},
        }
    )
    assert skill.stun_duration == 0.8
    assert skill.stun_main_duration == 1.5


def test_make_operator_state_applies_element_talents() -> None:
    from ark_gamer.simulator.deterministic import _make_operator_state

    operator = _operator(
        talents=[
            SimEffect(
                name="元素天赋",
                kind="talent",
                bb={
                    "ep_heal_ratio": 0.5,
                    "ep_heal_scale": 1.2,
                    "ep_damage_resistance": 0.12,
                    "damage_scale_cold": 1.27,
                    "damage_scale_freeze": 1.54,
                },
            )
        ]
    )
    state = _make_operator_state(operator)
    assert state.element_heal_ratio == 0.5
    assert state.element_heal_scale == 1.2
    assert state.element_gauge_resist == 12.0
    assert state.damage_scale_cold == 1.27
    assert state.damage_scale_freeze == 1.54


def test_skill_parser_reads_generic_start_effects() -> None:
    shield = skill_from_record(
        {
            "skillId": "shield",
            "duration": 8,
            "bb": {"shield_max_hp_ratio": 0.4, "shield_max_duration": 5},
            "desc": "获得屏障",
        }
    )
    assert shield.shield_ratio == 0.4
    assert shield.shield_duration == 5

    loss = skill_from_record(
        {
            "skillId": "loss",
            "duration": 8,
            "bb": {"hp_ratio": 0.15},
            "desc": "立即流失15%当前生命值",
        }
    )
    assert loss.self_damage_ratio == 0.15
    assert loss.self_heal_ratio == 0

    heal = skill_from_record(
        {
            "skillId": "heal",
            "duration": 8,
            "bb": {"hp_ratio": 0.4},
            "desc": "立即恢复最大生命的40%",
        }
    )
    assert heal.self_heal_ratio == 0.4
    assert heal.self_damage_ratio == 0

    stop = skill_from_record(
        {
            "skillId": "stop",
            "duration": 8,
            "desc": "停止攻击，防御力提升",
            "bb": {"def": 1.0},
        }
    )
    assert stop.no_attack is True


def test_skill_parser_uses_unique_scale_variant_as_fallback() -> None:
    single = skill_from_record(
        {
            "skillId": "single-scale",
            "duration": 10,
            "bb": {"atk_scale_2": 2.5},
        }
    )
    assert single.atk_scale == 2.5

    split = skill_from_record(
        {
            "skillId": "split-scale",
            "duration": 10,
            "bb": {"atk_scale_1": 1.0, "atk_scale_2": 0.5},
        }
    )
    assert split.atk_scale == 1.0


def test_skill_extra_hit_and_counter_are_executed() -> None:
    extra = SimSkill(
        skill_id="extra",
        name="追加伤害",
        sp_cost=0,
        duration=10,
        atk_scale=1.0,
        extra_hit_scale=0.5,
        extra_hit_damage_type="arts",
    )
    scenario = SimScenario(
        scenario_id="extra-hit",
        life=5,
        operators=[_operator(skills=[extra])],
        enemies=[_enemy(hp=1000)],
        max_time_s=1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "skill:extra-hit" in result.events

    counter = SimSkill(
        skill_id="counter",
        name="反击",
        sp_cost=0,
        duration=10,
        counter_scale=1.0,
        counter_damage_type="arts",
    )
    operator = _operator(hp=5000, skills=[counter])
    operator.no_attack = True
    operator.block = 1
    enemy = _enemy(hp=5000)
    enemy.atk = 100
    enemy.attack_interval = 0.5
    enemy.speed = 1.0
    scenario = SimScenario(
        scenario_id="counter",
        life=5,
        operators=[operator],
        enemies=[enemy],
        max_time_s=5,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "skill:counter" in result.events


def test_skill_defense_penetration_changes_damage() -> None:
    skill = SimSkill(
        skill_id="pen",
        name="穿甲",
        sp_cost=0,
        duration=1,
        atk_scale=1.0,
        def_ignore_flat=100,
    )
    scenario = SimScenario(
        scenario_id="pen",
        life=5,
        operators=[_operator(skills=[skill])],
        enemies=[_enemy(hp=150, defense=100)],
        max_time_s=1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    enemy_stats = next(stat for stat in result.unit_stats if stat.side == "enemy")
    assert enemy_stats.damage_taken >= 100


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
        max_time_s=6,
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
        max_time_s=6,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "enemy-summon:enemy_child" in result.applied_effects


def test_enemy_normal_target_caps_parse_passive_blackboard() -> None:
    assert enemy_normal_target_caps(
        {
            "talents": {
                "bb": {
                    "Passive.attack@max_target": 3,
                    "Passive.attack@batch_max_target": 6,
                }
            }
        }
    ) == (3, 6)
    assert enemy_normal_target_caps(
        {
            "talents": {
                "bb": {
                    "Passive.attack@max_target": 4,
                    "Passive.attack@batch_max_target": 8,
                }
            }
        }
    ) == (4, 8)
    # The batch cap never lowers the per-attack cap; missing keys mean single target.
    assert enemy_normal_target_caps({"talents": {"bb": {"Passive.attack@max_target": 3}}}) == (3, 3)
    assert enemy_normal_target_caps({"talents": {"bb": {}}}) == (1, 1)


def _positioned_operator(operator_id: str, row: int, col: int, *, hp: float) -> SimOperator:
    position = GridPosition(row=row, col=col)
    return SimOperator(
        operator_id=operator_id,
        name=operator_id,
        hp=hp,
        atk=0,
        block=0,
        attack_interval=100,
        position=position,
        range_tiles=[position],
    )


def test_enemy_normal_attack_hits_highest_hp_extra_targets() -> None:
    enemy = _enemy(hp=10_000)
    enemy.atk = 100
    enemy.speed = 0
    enemy.attack_interval = 100
    enemy.apply_way = "RANGED"
    enemy.range_radius = 3
    enemy.normal_targets = 2
    enemy.normal_batch_max_target = 6
    operators = [
        _positioned_operator("op_high", 0, 1, hp=900),
        _positioned_operator("op_mid", 0, 2, hp=600),
        _positioned_operator("op_low", 1, 3, hp=300),
    ]
    scenario = SimScenario(
        scenario_id="enemy-multi-target",
        life=5,
        operators=operators,
        enemies=[enemy],
        max_time_s=1.0,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    stats = {item.unit_id: item for item in result.unit_stats}
    assert stats["operator:op_high"].damage_taken == pytest.approx(100.0)
    assert stats["operator:op_mid"].damage_taken == pytest.approx(100.0)
    assert "operator:op_low" not in stats or stats["operator:op_low"].damage_taken == 0
    assert "enemy:multi-target" in result.applied_effects


def test_enemy_normal_attack_cap_three_hits_three_operators() -> None:
    enemy = _enemy(hp=10_000)
    enemy.atk = 100
    enemy.speed = 0
    enemy.attack_interval = 100
    enemy.apply_way = "RANGED"
    enemy.range_radius = 3
    enemy.normal_targets = 3
    enemy.normal_batch_max_target = 8
    operators = [
        _positioned_operator("op_a", 0, 1, hp=900),
        _positioned_operator("op_b", 0, 2, hp=600),
        _positioned_operator("op_c", 1, 3, hp=300),
    ]
    scenario = SimScenario(
        scenario_id="enemy-multi-target-three",
        life=5,
        operators=operators,
        enemies=[enemy],
        max_time_s=1.0,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    stats = {item.unit_id: item for item in result.unit_stats}
    for operator_id in ("operator:op_a", "operator:op_b", "operator:op_c"):
        assert stats[operator_id].damage_taken == pytest.approx(100.0)
    assert "enemy:multi-target" in result.applied_effects


def test_enemy_skill_delay_is_parsed_and_resolves_after_windup() -> None:
    parsed = enemy_skills(
        {
            "skills": [
                {
                    "prefabKey": "ThrowEnemy",
                    "cooldown": 0,
                    "bb": {"delay": 0.5, "cnt": 1},
                    "bbStr": {"enemy_key": "enemy_child"},
                }
            ]
        }
    )
    assert parsed[0].cast_delay == pytest.approx(0.5)

    def scenario(max_time_s: float) -> SimScenario:
        parent = _enemy(hp=10_000)
        parent.atk = 0
        parent.speed = 0
        parent.attack_interval = 100
        parent.apply_way = "RANGED"
        parent.range_radius = 3
        parent.skills = [
            SimEnemySkill(
                skill_id="throw",
                prefab_key="ThrowEnemy",
                summon_key="enemy_child",
                cast_delay=0.5,
                sp_cost=0,
                cooldown=0,
            )
        ]
        child = _enemy(hp=100)
        child.enemy_id = "enemy_child"
        child.spawn_at_s = 999
        operator = _positioned_operator("op", 0, 2, hp=1000)
        return SimScenario(
            scenario_id=f"enemy-delay-{max_time_s}",
            life=5,
            operators=[operator],
            enemies=[parent, child],
            max_time_s=max_time_s,
        )

    early = DeterministicBattleSimulator().simulate_scenario(scenario(0.4))
    assert "enemy-skill:cast-delay" in early.applied_effects
    assert "enemy-summon:enemy_child" not in early.applied_effects

    resolved = DeterministicBattleSimulator().simulate_scenario(scenario(1.5))
    assert "enemy-skill:cast-delay" in resolved.applied_effects
    assert "enemy-summon:enemy_child" in resolved.applied_effects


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
        max_time_s=6,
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


def test_skill_record_splits_percent_and_flat_stats() -> None:
    skill = skill_from_record(
        {
            "skillId": "mixed",
            "duration": 10,
            "bb": {
                "atk": 1.0,
                "max_hp": 0.3,
                "def": 0.1,
                "magic_resistance": 0.6,
                "attack_speed": 20,
                "base_attack_time": -0.8,
                "hp_recovery_per_sec": 25,
                "taunt_level": 1,
            },
        }
    )
    assert skill.atk_pct == 1.0
    assert skill.atk_flat == 0.0
    assert skill.hp_pct == 0.3
    assert skill.def_pct == 0.1
    assert skill.res_mul == 1.6
    assert skill.attack_speed == 20
    assert skill.bat_pct == -0.8
    assert skill.hp_regen == 25
    assert skill.taunt == 1

    flat = skill_from_record(
        {
            "skillId": "flat",
            "duration": 10,
            "bb": {
                "def": 45,
                "max_hp": 5000,
            },
        }
    )
    assert flat.def_flat == 45
    assert flat.def_pct == 0.0
    assert flat.hp_flat == 5000
    assert flat.hp_pct == 0.0


def test_enemy_charge_effect() -> None:
    from ark_gamer.simulator.effects import enemy_charge_effect

    charge = enemy_charge_effect(
        {
            "talents": {
                "bb": {
                    "Charge.max_stack_cnt": 5,
                    "Charge.atk": 0.2,
                    "Charge.attack@chain.atk_scale": 0.75,
                    "Charge.attack@chain.max_target": 2,
                    "Charge.attack@selector.stack_per_extra": 1,
                }
            }
        }
    )
    assert charge is not None
    assert charge.max_stacks == 5
    assert charge.atk_per_stack == 0.2
    assert charge.chain_scale == 0.75
    assert charge.chain_targets == 2
    assert charge.targets_per_stack == 1
    assert enemy_charge_effect({"talents": {"bb": {"atk": 1}}}) is None


def test_enemy_stack_effect() -> None:
    from ark_gamer.simulator.effects import enemy_stack_effect

    stack = enemy_stack_effect(
        {
            "talents": {
                "bb": {
                    "SkillTrigger.interval": 6,
                    "SkillTrigger.max_stack_cnt": 10,
                }
            },
            "skills": [
                {
                    "prefabKey": "ForeverEnhance",
                    "bb": {"move_speed_add": 0.2, "atk_add": 0.2},
                }
            ],
        }
    )
    assert stack is not None
    assert stack.interval == 6
    assert stack.max_stacks == 10
    assert stack.atk_add == 0.2
    assert stack.speed_add == 0.2
    assert enemy_stack_effect({"talents": {"bb": {"atk": 1}}}) is None


def test_skill_move_speed_slow() -> None:
    from ark_gamer.simulator.effects import skill_from_record

    skill = skill_from_record(
        {
            "skillId": "slow",
            "name": "阻滞",
            "skillType": "MANUAL",
            "duration": 10,
            "bb": {"attack@move_speed": -0.3},
        }
    )
    assert skill.slow_duration == 1.0
    assert abs(skill.slow_mult - 0.7) < 1e-9


def test_projectile_boom_and_ability_range_parsing() -> None:
    from ark_gamer.simulator.effects import (
        enemy_projectile_boom_effect,
        skill_from_record,
    )

    zone = enemy_projectile_boom_effect(
        {
            "talents": {
                "bb": {
                    "ProjectileBoomRange.attack@projectile_range": 1.5,
                    "ProjectileBoomRange.attack@projectile_life_time": 3,
                    "ProjectileBoomRange.attack@value": 150,
                }
            }
        }
    )
    assert zone is not None
    assert zone.radius == 1.5
    assert zone.duration == 3
    assert zone.damage_low == 150
    assert zone.damage_type == "arts"

    skill = skill_from_record(
        {
            "skillId": "skill",
            "name": "test",
            "skillType": "MANUAL",
            "duration": 10,
            "bb": {"ability_range_radius": 2},
        }
    )
    assert skill.ability_range_radius == 2


def test_enemy_revive_effect() -> None:
    from ark_gamer.simulator.effects import enemy_revive_effect

    revive = enemy_revive_effect(
        {
            "talents": {
                "bb": {
                    "Revive[Trigger].prop_max_hp": 5,
                    "Revive[Trigger].interval": 10,
                    "Aura.max_damage_block_cnt": 5,
                }
            }
        }
    )
    assert revive is not None
    assert revive.hits == 5
    assert revive.delay == 10
    assert revive.shield_hits == 5
    assert enemy_revive_effect({"talents": {"bb": {"atk": 1}}}) is None


def test_operator_cost_modifiers() -> None:
    from ark_gamer.simulator.effects import operator_cost_modifiers

    delta, refund = operator_cost_modifiers(
        {
            "talents": [
                {"bb": {"runtime_cost": -3, "cost": -1}},
                {"bb": {"withdraw_cost_recover_ratio": 1}},
            ],
            "trait": {"bb": {"extra_cost": -2}},
        }
    )
    assert delta == -6
    assert refund == 1


def test_boom_cycle_hits_and_death_heal() -> None:
    interval, hits = enemy_normal_attack_profile(
        {
            "talents": {
                "bb": {
                    "Boom.attack@times": 3,
                    "Boom.attack@cooldown": 4,
                    "Boom.attack@attack_cd": 3,
                }
            }
        }
    )
    assert interval == 7
    assert hits == 3
    assert enemy_normal_attack_profile({"talents": {"bb": {}}}) == (0.0, 1)

    explosion, _zone, _spawns = enemy_death_effects(
        {
            "talents": {
                "bb": {
                    "Boom.projectile_range": 1.2,
                    "Boom.heal_scale": 5,
                }
            }
        },
        attack=300,
    )
    assert explosion is not None
    assert explosion.radius == 1.2
    assert explosion.heal == 1500
    assert explosion.damage == 0


def test_enemy_confinement_effect_parses_prisoner_states() -> None:
    from ark_gamer.simulator.effects import enemy_confinement_effect

    confinement = enemy_confinement_effect(
        {
            "talents": {
                "bb": {
                    "confinement.times": 4,
                    "confinement.attack_speed": -50,
                    "confinement.def": 300,
                    "liberty.atk": 0.5,
                    "liberty.magic_resistance": 40,
                    "liberty.hp_recovery_per_sec": 150,
                    "liberty.def_penetrate": 0.8,
                    "confinement.max_stack_cnt": -1,
                }
            }
        }
    )
    assert confinement is not None
    assert confinement.attacks == 4
    assert confinement.attack_speed == -50
    assert confinement.defense == 300
    assert confinement.liberty_atk == 0.5
    assert confinement.liberty_res == 40
    assert confinement.liberty_hp_regen == 150
    assert confinement.liberty_def_penetrate == 0.8
    assert enemy_confinement_effect({"talents": {"bb": {"atk": 10}}}) is None


def test_confinement_interval_and_release_bonuses() -> None:
    from ark_gamer.simulator.deterministic import (
        _enemy_attack_power,
        _enemy_defense,
        _make_enemy_state,
    )

    enemy = _enemy(hp=100)
    enemy.atk = 100
    enemy.defense = 100
    enemy.attack_interval = 1.0
    enemy.confinement = SimEnemyConfinement(
        attacks=4,
        attack_speed=-50,
        defense=300,
        liberty_atk=0.5,
    )
    state = _make_enemy_state(enemy, 0.0)
    assert state.confined is True
    assert state.interval == 2.0
    assert state.released_interval == 1.0
    assert _enemy_defense(state, 0.0) == 400
    assert _enemy_attack_power(state, 0.0) == 100
    state.confined = False
    assert _enemy_defense(state, 0.0) == 100
    assert _enemy_attack_power(state, 0.0) == 150


def test_enemy_aura_effect_parses_generic_auras() -> None:
    from ark_gamer.simulator.effects import enemy_aura_effect

    block_aura = enemy_aura_effect(
        {"talents": {"bb": {"Aura.range_radius": 1.8, "Aura.block_cnt": -1}}}
    )
    assert block_aura is not None
    assert block_aura.radius == 1.8
    assert block_aura.block_penalty == 1

    self_aura = enemy_aura_effect(
        {"talents": {"bb": {"aura.atk": 0.15, "aura.max_valid_stack_cnt": 6}}}
    )
    assert self_aura is not None
    assert self_aura.self_atk_per_token == 0.15
    assert self_aura.self_atk_max_tokens == 6

    ally_aura = enemy_aura_effect(
        {
            "talents": {
                "bb": {
                    "aura.enemy_dsuply_t[attr_buff].atk": 0.1,
                    "aura.enemy_dsuply_t[attr_buff].max_valid_stack_cnt": 5,
                }
            }
        }
    )
    assert ally_aura is not None
    assert ally_aura.ally_atk_pct == 0.1
    assert ally_aura.ally_atk_max_stacks == 5

    aspd_aura = enemy_aura_effect(
        {
            "talents": {
                "bb": {
                    "Aura.base_attack_speed": 20,
                    "Aura.attack_speed_per_stack": 0,
                }
            }
        }
    )
    assert aspd_aura is not None
    assert aspd_aura.operator_aspd == 20

    assert enemy_aura_effect({"talents": {"bb": {"atk": 10}}}) is None


@pytest.mark.skipif(not V3_1_1_DATA.exists(), reason="Stronghold data is not installed")
def test_v3_1_1_aura_radius_executes_only_runtime_auras() -> None:
    from ark_gamer.simulator.effects import enemy_aura_effect

    data = _real_data()

    block_aura = enemy_aura_effect(data.enemies["enemy_9034_acblk"])
    assert block_aura is not None
    assert block_aura.radius == pytest.approx(1.8)
    assert block_aura.block_penalty == 1

    # 一个乐部's ASPD aura is the generic operator ASPD field; its stackStep
    # has no bond-layer consumer (per_stack is 0 in the shipped record).
    chorus = enemy_aura_effect(data.enemies["enemy_9026_acltm"])
    assert chorus is not None
    assert chorus.operator_aspd == pytest.approx(20.0)

    # 9030's nearby-death summon, 10229's AuraAttributeUp, 1425's chimera aura
    # and 1288/1292's burning-reed aura have no deterministic runtime field.
    for enemy_id in (
        "enemy_9030_acpara",
        "enemy_10229_agactr_2",
        "enemy_1425_lrcmra",
        "enemy_1288_duskls",
        "enemy_1292_duskld",
    ):
        assert enemy_aura_effect(data.enemies[enemy_id]) is None, enemy_id


@pytest.mark.skipif(not V3_1_1_DATA.exists(), reason="Stronghold data is not installed")
def test_v3_1_1_aura_element_coverage_is_honest() -> None:
    rows = {row["key"]: row for row in effect_coverage(V3_1_1_DATA)["keys"]}
    expected = {
        "Aura.range_radius": ("partial", 2),
        "Aura.stackStep": ("unsupported", 1),
        "AuraAttributeUp.range_radius": ("partial", 1),
        "OrigAura.sp_recover_ratio": ("unsupported", 2),
        "aura.enemy_talent_disabled": ("unsupported", 3),
        "aura.interval": ("unsupported", 2),
        "aura.range_radius": ("partial", 3),
        "ep_damage_ratio": ("partial", 45),
        "ep_damage_ratio_m": ("partial", 2),
        "ep_damage_ratio_token": ("partial", 2),
    }
    for key, (status, count) in expected.items():
        assert rows[key]["status"] == status, key
        assert rows[key]["count"] == count, key

    # Lumen S1's HoT interval is present in the real record but has no
    # periodic ally-heal consumer; the skill remains a documented gap.
    lumen = _chess_skill(_real_data().chess["chess_char_4_06_a"], "skchr_lumen_1")
    assert lumen["bb"]["aura.interval"] == pytest.approx(1.0)
    assert skill_from_record(lumen).ally_heal_scale == 0.0


def test_aura_block_penalty_reduces_effective_block() -> None:
    from ark_gamer.simulator.deterministic import (
        _effective_block,
        _make_operator_state,
    )

    operator = _operator()
    operator.block = 2
    state = _make_operator_state(operator)
    assert _effective_block(state) == 2
    state.block_penalty = 1
    assert _effective_block(state) == 1
    state.block_penalty = 3
    assert _effective_block(state) == 0


def test_aura_attack_multiplier_scales_enemy_power() -> None:
    from ark_gamer.simulator.deterministic import (
        _enemy_attack_power,
        _make_enemy_state,
    )

    enemy = _enemy(hp=100)
    enemy.atk = 100
    state = _make_enemy_state(enemy, 0.0)
    assert _enemy_attack_power(state, 0.0) == 100
    state.aura_atk_mult = 1.5
    assert _enemy_attack_power(state, 0.0) == 150


def test_blocker_bonus_increases_effective_block() -> None:
    from ark_gamer.simulator.deterministic import (
        _effective_block,
        _make_enemy_state,
        _make_operator_state,
    )

    operator = _operator()
    operator.block = 1
    state = _make_operator_state(operator)
    enemy = _enemy(hp=100)
    enemy.blocker_block_bonus = 1
    enemy.blocker_block_bonus_max = 6
    enemy_state = _make_enemy_state(enemy, 0.0)
    enemy_state.blocked_by = state
    state.blocked.append(enemy_state)
    assert _effective_block(state) == 2


def test_enemy_first_attack_and_headshot_talents() -> None:
    from ark_gamer.simulator.deterministic import _make_enemy_state

    enemy = _enemy(hp=1000)
    enemy.talents = [
        SimEffect(
            name="first/headshot",
            kind="enemy_talent",
            bb={
                "first_atk_scale": 1.5,
                "headshot_atk_scale": 2.0,
                "bleeding_damage": 100.0,
                "bleeding_duration": 10.0,
            },
        )
    ]
    state = _make_enemy_state(enemy, 0.0)
    assert state.first_attack_scale == 1.5
    assert state.headshot_scale == 2.0
    assert state.bleeding_damage == 100.0
    assert state.bleeding_duration == 10.0


def test_enemy_bleeding_namespace_configures_on_hit_dot() -> None:
    from ark_gamer.simulator.deterministic import _make_enemy_state

    effects = enemy_talent_effects(
        {
            "talents": {
                "bb": {
                    "Bleeding.attack@bleeding_damage": 100.0,
                    "Bleeding.attack@duration": 10.0,
                    "Bleeding.interval": 0.5,
                }
            }
        }
    )
    assert len(effects) == 1
    bb = effects[0].bb
    assert bb["bleeding_damage"] == 100.0
    assert bb["bleeding_duration"] == 10.0
    assert bb["bleeding_interval"] == 0.5

    enemy = _enemy(hp=1000.0)
    enemy.talents = effects
    state = _make_enemy_state(enemy, 0.0)
    assert state.bleeding_damage == 100.0
    assert state.bleeding_duration == 10.0
    assert state.bleeding_interval == 0.5
    assert state.bleeding_max_hp_ratio == 0.0
    # A duration-bearing record is an on-hit bleed, not a self drain.
    assert state.bleeding_self_next == -1.0


def test_enemy_bleeding_hp_ratio_is_self_drain_without_duration() -> None:
    from ark_gamer.simulator.deterministic import _make_enemy_state

    effects = enemy_talent_effects(
        {"talents": {"bb": {"Bleeding.hp_ratio": 0.1, "Bleeding.interval": 2.0}}}
    )
    enemy = _enemy(hp=1000.0)
    enemy.talents = effects
    state = _make_enemy_state(enemy, 5.0)
    assert state.bleeding_max_hp_ratio == 0.1
    assert state.bleeding_interval == 2.0
    # No duration: the summon record drains its own HP every interval.
    assert state.bleeding_self_next == 7.0


def test_enemy_death_effects_read_deathrattle_keys() -> None:
    explosion, _death_zone, spawns = enemy_death_effects(
        {
            "talents": {
                "bb": {
                    "deathrattle.delay": 0.2,
                    "deathrattle.cnt": 3,
                    "deathrattle.offset_bound": 0.2,
                },
                "bbStr": {"deathrattle.enemy_key": "enemy_child"},
            }
        }
    )
    assert explosion is None
    assert len(spawns) == 1
    assert spawns[0].key == "enemy_child"
    assert spawns[0].count == 3
    assert spawns[0].delay == 0.2
    assert spawns[0].offset_bound == 0.2


def test_enemy_death_effects_read_boom_scale() -> None:
    explosion, _death_zone, spawns = enemy_death_effects(
        {"talents": {"bb": {"boom.atk_scale": 2.0}}},
        attack=100.0,
    )
    assert spawns == []
    assert explosion is not None
    assert explosion.damage == 200.0
    assert explosion.damage_type == "phys"

    freezing, _, _ = enemy_death_effects(
        {"talents": {"bb": {"boom.atk_scale": 1.0, "boom.freeze": 5, "boom.cold": 3}}},
        attack=100.0,
    )
    assert freezing is not None
    assert freezing.freeze == 5
    assert freezing.cold == 3


def test_enemy_death_effects_read_polluted_zone() -> None:
    _, zone, spawns = enemy_death_effects(
        {
            "talents": {
                "bb": {
                    "PollutedDie.projectile_range": 2,
                    "PollutedDie.projectile_life_time": 8,
                    "PollutedDie.polluted_damage_low": 50,
                    "PollutedDie.polluted_damage_high": 25,
                }
            }
        }
    )
    assert spawns == []
    assert zone is not None
    assert zone.radius == 2
    assert zone.duration == 8
    assert zone.damage_low == 50
    assert zone.damage_high == 25


def test_enemy_death_effects_read_official_keys() -> None:
    explosion, _death_zone, spawns = enemy_death_effects(
        {
            "talents": {
                "bb": {"DeadSpawn.cnt": 2, "DeadSpawn.cnt_add": -1},
                "bbStr": {"DeadSpawn.enemy_key": "enemy_child"},
            }
        }
    )
    assert explosion is None
    assert [(spawn.key, spawn.count) for spawn in spawns] == [("enemy_child", 1)]

    explosion, _death_zone, spawns = enemy_death_effects(
        {
            "talents": {
                "bb": {"DeadBoom.duration": 15, "DeadBoom.attack_speed": -40},
                "bbStr": {"DeadSpawn.enemy_key": "enemy_child"},
            }
        },
        attack=310,
    )
    assert explosion is not None
    assert explosion.damage == 310
    assert explosion.damage_type == "arts"
    assert explosion.attack_speed_debuff == 40
    assert explosion.debuff_duration == 15


def test_enemy_death_effects_fold_dead_boom_tick_only_with_interval() -> None:
    # PRTS: 烹泉减益 = ASPD -40 plus an extra ``attack_speed_add`` layer every
    # ``interval`` seconds.  The blast loop has one debuff slot, so the extra
    # layer is folded once into the initial cut; interval is still the gate
    # that proves the tick exists.
    explosion, _death_zone, _spawns = enemy_death_effects(
        {
            "talents": {
                "bb": {
                    "DeadBoom.duration": 15,
                    "DeadBoom.interval": 3,
                    "DeadBoom.attack_speed": -40,
                    "DeadBoom.attack_speed_add": -7,
                }
            }
        },
        attack=310,
    )
    assert explosion is not None
    assert explosion.attack_speed_debuff == pytest.approx(47.0)
    assert explosion.debuff_duration == pytest.approx(15.0)

    # Without a tick period the addend has no carrier and is not invented as
    # an immediate cut.
    explosion, _death_zone, _spawns = enemy_death_effects(
        {
            "talents": {
                "bb": {
                    "DeadBoom.duration": 15,
                    "DeadBoom.attack_speed": -40,
                    "DeadBoom.attack_speed_add": -7,
                }
            }
        },
        attack=310,
    )
    assert explosion is not None
    assert explosion.attack_speed_debuff == pytest.approx(40.0)


def test_enemy_death_spawns_from_catalog() -> None:
    parent = _enemy(hp=100)
    parent.death_spawns = [SimEnemyDeathSpawn(key="child", count=1)]
    child = _enemy(hp=100)
    child.enemy_id = "child"
    child.spawn_at_s = 999
    operator = _operator(atk=1000, interval=0.1)
    operator.block = 1
    scenario = SimScenario(
        scenario_id="death-spawn",
        life=5,
        operators=[operator],
        enemies=[parent],
        spawn_catalog=[child],
        max_time_s=1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "enemy:death-spawn:child" in result.events


def test_skill_record_runtime_kinds() -> None:
    ammo = skill_from_record(
        {
            "skillId": "ammo",
            "skillType": "AUTO",
            "durationType": "AMMO",
            "duration": 0,
            "bb": {"attack@trigger_time": 4},
        }
    )
    assert ammo.runtime_kind == "ammo"
    assert ammo.ammo == 4

    toggle = skill_from_record(
        {
            "skillId": "toggle",
            "duration": -1,
            "desc": "攻击力+43%，持续时间无限",
        }
    )
    assert toggle.runtime_kind == "toggle"

    instant = skill_from_record(
        {
            "skillId": "instant",
            "duration": -1,
            "desc": "下次攻击造成攻击力120%的物理伤害",
        }
    )
    assert instant.runtime_kind == "instant"


def test_static_talent_flat_def_is_not_a_multiplier() -> None:
    talent = SimEffect(name="交叉掩护", kind="talent", bb={"def": 45})
    operator = _operator(hp=20000, talents=[talent])
    operator.defense = 100
    operator.block = 1
    enemy = _enemy(hp=10000)
    enemy.atk = 10000
    enemy.speed = 1
    enemy.path = [
        GridPosition(row=0, col=2),
        GridPosition(row=0, col=1),
        GridPosition(row=0, col=0),
    ]
    taken: list[float] = []
    bus = HookBus()

    def _capture(event) -> None:
        target = event.get("target")
        if getattr(getattr(target, "spec", None), "operator_id", None) == "op":
            taken.append(float(event["amount"]))

    bus.on("damaged", _capture)
    scenario = SimScenario(
        scenario_id="flat-def",
        life=5,
        operators=[operator],
        enemies=[enemy],
        max_time_s=2.5,
    )
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert taken
    # 10000 - (100 base + 45 flat); the old bug used 100 * (1 + 45)
    assert taken[0] == 9855


def test_bond_effect_gates_tier_two_and_layer_milestones() -> None:
    victoria = {
        "bondId": "victoriaShip",
        "thresholds": [3, 6],
        "bb": {
            "base_damage_scale": 1.25,
            "atk_normal_equip": 0.4,
            "atk_golden_equip": 0.4,
            "power_bond_char_cnt": 6,
            "power_def_penetrate": 0.3,
        },
    }
    tier_one = bond_effect(victoria, layers=0, active=True, count=3)
    assert tier_one is not None
    assert "atk_normal_equip" not in tier_one.bb
    assert "def_ignore_pct" not in tier_one.bb
    tier_two = bond_effect(victoria, layers=0, active=True, count=6)
    assert tier_two is not None
    assert tier_two.bb["atk_normal_equip"] == 0.4
    assert tier_two.bb["def_ignore_pct"] == 0.3

    raid = {
        "bondId": "raidShip",
        "thresholds": [2],
        "bb": {
            "base_atk": 0.25,
            "power_bond_stack_cnt": 50,
            "power_attack_speed": 50,
        },
    }
    low = bond_effect(raid, layers=49, active=True, count=2)
    assert low is not None and "attack_speed" not in low.bb
    high = bond_effect(raid, layers=50, active=True, count=2)
    assert high is not None
    globals_low = bond_global_effects(raid, layers=49, active=True)
    globals_high = bond_global_effects(raid, layers=50, active=True)
    assert globals_low == []
    assert globals_high and globals_high[0].bb["attack_speed"] == 50

    stead = bond_effect(
        {"bondId": "steadShip", "thresholds": [3], "bb": {"base_max_hp": 0.1}},
        layers=0,
        active=True,
        count=3,
    )
    assert stead is not None and stead.scope == "all"
    preci = bond_effect(
        {"bondId": "preciShip", "thresholds": [2, 3], "bb": {"base_atk": 0.1}},
        layers=0,
        active=True,
        count=3,
    )
    assert preci is not None and preci.scope == "ranged"


def test_bond_equipment_atk_bonus_scales_per_item() -> None:
    bond = bond_effect(
        {
            "bondId": "victoriaShip",
            "thresholds": [3, 6],
            "bb": {"atk_normal_equip": 0.4, "atk_golden_equip": 0.4},
        },
        layers=0,
        active=True,
        count=6,
    )
    assert bond is not None
    equipment = [
        SimEffect(source_id="item_a", kind="equipment", bb={}),
        SimEffect(source_id="item_b", kind="equipment", bb={}),
        SimEffect(source_id="item_c_b", kind="equipment", bb={}),
    ]
    operator = _operator(atk=100, interval=100, equipment=equipment)
    operator.bonds.append(bond)
    scenario = SimScenario(
        scenario_id="bond-equipment-atk",
        life=5,
        operators=[operator],
        enemies=[_enemy(hp=250)],
        max_time_s=0.05,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    # 100 × (1 + 0.4×3 + (0.4+0.4)×1) = 260 → the 250 HP enemy dies.
    assert sum(event.count for event in result.kills) == 1


def test_bond_penetration_ignores_defense() -> None:
    bond = bond_effect(
        {
            "bondId": "preciShip",
            "thresholds": [2, 3],
            "bb": {"power_def_penetrate": 0.5, "power_magic_resist_penetrate": 0.5},
        },
        layers=0,
        active=True,
        count=3,
    )
    assert bond is not None
    operator = _operator(atk=200, interval=100)
    operator.bonds.append(bond)
    scenario = SimScenario(
        scenario_id="bond-penetration",
        life=5,
        operators=[operator],
        enemies=[_enemy(hp=1000, defense=100)],
        max_time_s=0.05,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.damage_by_type["phys"] == pytest.approx(150.0)


def test_swift_bond_maps_to_skill_end_sp_not_revive() -> None:
    from ark_gamer.simulator.deterministic import _make_operator_state

    swift = bond_effect(
        {
            "bondId": "swiftShip",
            "thresholds": [2],
            "bb": {"base_prob": 1.0, "prob_per_stack": 0.0, "normal_sp": 12},
        },
        layers=0,
        active=True,
        count=2,
    )
    assert swift is not None
    spec = _operator()
    spec.bonds.append(swift)
    state = _make_operator_state(spec)
    assert state.skill_end_sp_chance == pytest.approx(1.0)
    assert state.skill_end_sp_amount == pytest.approx(12.0)
    assert state.revive_chance == 0.0

    indom = bond_effect(
        {
            "bondId": "indomShip",
            "thresholds": [2],
            "bb": {"base_prob": 1.0, "prob_per_stack": 0.0},
        },
        layers=0,
        active=True,
        count=2,
    )
    assert indom is not None
    spec = _operator()
    spec.bonds.append(indom)
    state = _make_operator_state(spec)
    assert state.revive_chance == pytest.approx(1.0)
    assert state.skill_end_sp_chance == 0.0


def test_sunt_bond_applies_atk_to_golden_scope() -> None:
    from ark_gamer.simulator.deterministic import _make_operator_state

    sunt = bond_effect(
        {
            "bondId": "suntShip",
            "thresholds": [2, 5],
            "bb": {"power_atk": 0.3, "power_char_cnt": 2, "sp_ratio": 0.7},
        },
        layers=0,
        active=True,
        count=2,
    )
    assert sunt is not None
    assert sunt.scope == "golden"
    spec = _operator(atk=100)
    spec.golden = True
    spec.bonds.append(sunt)
    state = _make_operator_state(spec)
    assert state.atk == pytest.approx(130.0)


def test_sargon_bond_periodic_tile() -> None:
    operator = _operator(atk=0, interval=100)
    enemy = _enemy(hp=10000, defense=0)
    scenario = SimScenario(
        scenario_id="sargon-bond",
        life=5,
        operators=[operator],
        enemies=[enemy],
        max_time_s=6,
        sargon_bond=SimSargonBond(
            member_ids=["op"],
            layers=0,
            slow_base=0.2,
            slow_max=0.6,
            magic_interval=1,
            magic_base=100,
            bind_duration=1,
        ),
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "bond:sargon:slow" in result.events
    assert "bond:sargon:magic" in result.events
    assert result.damage_by_type.get("arts", 0) > 0


def test_kjerag_giant_spawn_scales_with_layers() -> None:
    spawn = kjerag_giant_spawn(
        {
            "enemy_9024_acsgnt": {
                "name": "巨像",
                "stats": {"maxHp": 1000, "atk": 100, "def": 10, "res": 20, "bat": 1.5},
                "talents": {
                    "bb": {
                        "BondBuff.stackStep": 3,
                        "BondBuff.base_atk": 0.5,
                        "BondBuff.attack_per_stack": 0.01,
                        "BondBuff.base_max_hp": 0,
                        "BondBuff.max_hp_per_stack": 0.02,
                        "BlockEnemy.block_cnt": 3,
                    }
                },
            }
        },
        layers=30,
    )
    assert spawn is not None
    assert spawn.hp == pytest.approx(1200.0)
    assert spawn.atk == pytest.approx(160.0)
    assert spawn.block == 3


def test_ursus_temp_layers_grow_after_kill() -> None:
    from ark_gamer.simulator.scenario import SimUrsusBond

    bus = HookBus()
    seen: list[float] = []

    def _capture(event) -> None:
        if event.get("time", 0.0) < 0.2:
            return
        operators = event.get("operators") or []
        if operators:
            seen.append(float(operators[0].atk))

    bus.on("tick", _capture)
    operator = _operator(atk=100, interval=0.1)
    enemy = _enemy(hp=50, defense=0)
    survivor = _enemy(hp=100000, defense=0)
    survivor.enemy_id = "survivor"
    scenario = SimScenario(
        scenario_id="ursus-temp",
        life=5,
        operators=[operator],
        enemies=[enemy, survivor],
        max_time_s=1,
        ursus_bond=SimUrsusBond(
            member_ids=["op"],
            layers=0,
            atk_base=0.35,
            hp_base=0.1,
            atk_per_stack=0.0075,
            hp_per_stack=0.003,
            temp_layers=2,
            power_temp_layers=4,
        ),
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert seen
    assert seen[-1] > 100.5
    assert "bond:ursus:temp" in result.events


def test_ursus_spec_reads_temp_keys() -> None:
    spec = ursus_bond_spec(
        {
            "bondId": "ursusShip",
            "bb": {
                "power_bond_char_cnt": 6,
                "temp_bond_stack_cnt": 2,
                "temp_bond_stack_cnt[power]": 4,
                "atk_base": 0.35,
                "atk_per_stack": 0.0075,
                "hp_base": 0.1,
                "hp_per_stack": 0.003,
            },
        },
        member_ids=["op"],
        layers=12,
        count=6,
    )
    assert spec is not None
    assert spec.power is True
    assert spec.temp_layers == 2
    assert spec.power_temp_layers == 4
    assert spec.atk_per_stack == pytest.approx(0.0075)


def test_doc_bond_spec_reads_values() -> None:
    spec = doc_bond_spec(
        {
            "bondId": "docShip",
            "bb": {
                "heal_base": 0.1,
                "heal_per_stack": 0.005,
                "ep_heal_base": 0.02,
                "ep_heal_per_stack": 0.001,
                "damage_res_base": 0.1,
                "damage_res_per_stack": 0.01,
                "power_bond_char_cnt": 3,
            },
        },
        member_ids=["op"],
        layers=10,
        count=3,
    )
    assert spec is not None
    assert spec.power is True
    assert spec.heal_base == pytest.approx(0.1)
    assert spec.heal_per_stack == pytest.approx(0.005)
    assert spec.res_base == pytest.approx(0.1)


def test_doc_bond_reduces_damage_for_allies_in_range() -> None:
    healer = _operator(atk=0, interval=100)
    healer.operator_id = "healer"
    ally = _operator(hp=1000, atk=0, interval=100)
    ally.operator_id = "ally"
    ally.position = GridPosition(row=0, col=2)
    ally.block = 1
    enemy = _enemy(hp=10000)
    enemy.atk = 100
    enemy.attack_interval = 0.1
    enemy.speed = 1
    enemy.path = [
        GridPosition(row=0, col=3),
        GridPosition(row=0, col=2),
        GridPosition(row=0, col=1),
        GridPosition(row=0, col=0),
    ]
    taken: list[float] = []
    bus = HookBus()

    def _capture(event) -> None:
        target = event.get("target")
        if getattr(getattr(target, "spec", None), "operator_id", None) == "ally":
            taken.append(float(event["amount"]))

    bus.on("damaged", _capture)
    scenario = SimScenario(
        scenario_id="doc-bond",
        life=5,
        operators=[healer, ally],
        enemies=[enemy],
        max_time_s=3,
        doc_bond=SimDocBond(
            member_ids=["healer"],
            res_base=0.5,
            power=True,
        ),
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert "bond:doc:res" in result.events
    assert taken
    assert all(amount <= 50.0 + 1e-9 for amount in taken)


def test_bond_effect_merges_effect_record_params() -> None:
    effect = bond_effect(
        {
            "bondId": "yanShip",
            "effectId": "bondeffect_yan",
            "thresholds": [3, 6, 9],
            "bb": {"base_atk": 0.23},
        },
        layers=0,
        active=True,
        count=9,
        effect_raw={
            "params": {
                "power_bond_char_cnt": 6,
                "ex_bond_char_cnt": 9,
                "atk": 1.5,
                "damage_resistance": 0.9,
            }
        },
    )
    assert effect is not None
    assert effect.bb["ex_bond_char_cnt"] == 9
    assert effect.bb["atk"] == 1.5
    assert effect.bb["damage_resistance"] == 0.9


def test_hp_aspd_talent_scales_to_min_hp_ratio() -> None:
    from ark_gamer.simulator.deterministic import _hp_aspd_bonus, _make_operator_state

    operator = _operator(
        talents=[
            SimEffect(
                name="坚忍",
                kind="talent",
                bb={"min_attack_speed": 100, "min_hp_ratio": 0.4},
            )
        ]
    )
    state = _make_operator_state(operator)
    state.hp = state.max_hp
    assert _hp_aspd_bonus(state) == pytest.approx(0.0)
    state.hp = state.max_hp * 0.7
    assert _hp_aspd_bonus(state) == pytest.approx(50.0)
    state.hp = state.max_hp * 0.4
    assert _hp_aspd_bonus(state) == pytest.approx(100.0)
    state.hp = state.max_hp * 0.1
    assert _hp_aspd_bonus(state) == pytest.approx(100.0)


def test_not_combat_is_skill_start_tremble_only() -> None:
    branch = skill_from_record(
        {
            "skillId": "skchr_branch_2",
            "desc": "技能开启时使自身周围的地面敌人战栗5秒；攻击力+100%",
            "bb": {"not_combat": 5, "atk": 1.0},
            "duration": 15,
        }
    )
    assert branch.tremble_duration == pytest.approx(5.0)

    mechanic = skill_from_record(
        {
            "skillId": "skchr_mcnist_2",
            "desc": "屏障被摧毁时对周围敌人造成攻击力200%的法术伤害和2秒的战栗",
            "bb": {"not_combat": 2},
            "duration": -1,
        }
    )
    assert mechanic.tremble_duration == pytest.approx(0.0)

    unrelated = skill_from_record(
        {
            "skillId": "unrelated",
            "desc": "技能开启时攻击力提升",
            "bb": {"not_combat": 3},
            "duration": 5,
        }
    )
    assert unrelated.tremble_duration == pytest.approx(0.0)


def test_enemy_rebirth_effect_parses_both_spellings() -> None:
    uppercase = enemy_rebirth_effect(
        {
            "talents": {
                "bb": {
                    "Reborn.duration": 5,
                    "Reborn.hp_ratio": 0.5,
                    "Reborn.invincible": 10,
                }
            }
        }
    )
    assert uppercase is not None
    assert uppercase.key == ""
    assert uppercase.hp_ratio == pytest.approx(0.5)
    assert uppercase.delay == pytest.approx(5.0)
    assert uppercase.invulnerable == pytest.approx(10.0)

    lowercase = enemy_rebirth_effect(
        {"talents": {"bb": {"reborn.duration": 3, "reborn.invincible": 0}}}
    )
    assert lowercase is not None
    # The upstream reborn() default is full HP when no hp_ratio is given.
    assert lowercase.hp_ratio == pytest.approx(1.0)
    assert lowercase.delay == pytest.approx(3.0)

    assert enemy_rebirth_effect({"talents": {"bb": {"AtkUp.atk": 0.5}}}) is None


def test_enemy_stat_bb_keeps_only_unconditional_stats() -> None:
    """Gated namespaces must not leak their tail key into permanent stats."""

    effects = enemy_talent_effects(
        {
            "talents": {
                "bb": {
                    "refracting.magic_resistance": 70,
                    "stone.def": 800,
                    "stone.magic_resistance": 30,
                    "def_reduce.def": -4000,
                    "def_reduce.magic_resistance": -160,
                    "atkup.atk": 1.0,
                    "enhance.def": 1000,
                    "triggerrage.attack_speed": 100,
                    "Unrecognised.atk": 5.0,
                }
            }
        }
    )
    # Every namespaced layer is conditional: no flat stat effect is emitted.
    assert effects == []
    # 折射's RES is carried by its own state-machine fields instead.
    conditional = enemy_conditional_stats({"talents": {"bb": {"refracting.magic_resistance": 70}}})
    assert conditional["refraction_res"] == pytest.approx(70.0)
    for key in ("def", "max_hp", "atk", "attack_speed", "move_speed", "range_radius"):
        assert key not in conditional


def test_enemy_mode_effect_parses_three_forms_without_enemy_id() -> None:
    raw = {
        "talents": {
            "bb": {
                "Passive.phy_max_count": 4,
                "Passive.magic_max_count": 4,
                "Mode_Fuchou_Anger.atk": 1,
                "Mode_Fuchou_Passive.max_hp": 4000,
                "Mode_Fuchou_Passive.atk": 500,
                "Mode_Fuchou_Passive.def": 250,
                "Mode_Fuchou_Passive.magic_resistance": 20,
                "Mode_Fuchou_Passive.move_speed": -0.55,
                "Mode_Fuchou_Passive.base_attack_time": 1.3,
                "Mode_Shushi_Passive.max_hp": 2000,
                "Mode_Shushi_Passive.atk": 300,
                "Mode_Shushi_Passive.def": 200,
                "Mode_Shushi_Passive.magic_resistance": 30,
                "Mode_Shushi_Passive.move_speed": -0.4,
                "Mode_Shushi_Passive.base_attack_time": 3,
                "Mode_Youling_Passive.max_hp": 0,
                "Mode_Youling_Passive.atk": 0,
                "Mode_Youling_Passive.def": 0,
                "Mode_Youling_Passive.magic_resistance": 0,
                "Mode_Youling_Passive.move_speed": 0,
                "Mode_Youling_Passive.base_attack_time": 0,
            }
        }
    }
    modes = enemy_mode_effect(raw)
    assert modes is not None
    assert modes.phys_hits == 4
    assert modes.magic_hits == 4
    assert modes.physical is not None
    assert modes.physical.max_hp == pytest.approx(4000.0)
    assert modes.physical.atk == pytest.approx(500.0)
    assert modes.physical.defense == pytest.approx(250.0)
    assert modes.physical.res == pytest.approx(20.0)
    assert modes.physical.attack_interval == pytest.approx(1.3)
    assert modes.physical.move_speed == pytest.approx(-0.55)
    assert modes.arts is not None
    assert modes.arts.attack_interval == pytest.approx(3.0)
    assert modes.blocked is not None
    assert modes.blocked.atk == 0
    # ``Mode_Fuchou_Anger.atk`` has no semantics and must not create a form.
    assert enemy_mode_effect({"talents": {"bb": {"Mode_Fuchou_Anger.atk": 1}}}) is None


def test_enemy_conditional_stats_parse_low_hp_and_def_decay() -> None:
    low_hp = enemy_conditional_stats({"talents": {"bb": {"atkup.atk": 0.5, "atkup.hp_ratio": 0.5}}})
    assert low_hp == {
        "low_hp_atk_pct": pytest.approx(0.5),
        "low_hp_atk_threshold": pytest.approx(0.5),
    }

    # 寻仇者 has no hp_ratio key; upstream hard-codes the half-HP gate.
    assert enemy_conditional_stats({"talents": {"bb": {"atkup.atk": 1.0}}}) == {
        "low_hp_atk_pct": pytest.approx(1.0),
        "low_hp_atk_threshold": pytest.approx(0.5),
    }
    # Stacking / phase / death-trigger variants stay unapplied.
    assert (
        enemy_conditional_stats({"talents": {"bb": {"atkup.atk": 0.07, "atkup.max_stack_cnt": 28}}})
        == {}
    )
    assert enemy_conditional_stats({"talents": {"bb": {"atkup1.atk": 0.4}}}) == {}
    assert enemy_conditional_stats({"talents": {"bb": {"stone.def": 800}}}) == {}
    assert enemy_conditional_stats({"talents": {"bb": {"enhance.atk": 700}}}) == {}
    assert enemy_conditional_stats({"talents": {"bb": {"triggerrage.atk": 0.8}}}) == {}

    decay = enemy_conditional_stats(
        {
            "talents": {
                "bb": {
                    "def_reduce.max_stack_cnt": 80,
                    "def_reduce.def": -4000,
                    "def_reduce.magic_resistance": -160,
                }
            }
        }
    )
    assert decay == {
        "def_decay_max_stacks": 80,
        "def_decay_def": pytest.approx(-4000.0),
        "def_decay_res": pytest.approx(-160.0),
    }


def test_enemy_conditional_stats_parse_refraction_and_enhance_death_stacks() -> None:
    conditional = enemy_conditional_stats(
        {
            "talents": {
                "bb": {
                    "refracting.magic_resistance": 70,
                    "Refracting.max_hp": 1,
                    "refracting.attack_speed": -50,
                    "refracting.duration": 3,
                    "refracting.range_radius": 1.2,
                    "refracting.acrefd[magic-resistance].magic_resistance": 10,
                    "enhance.atk": 0.1,
                    "enhance.attack_speed": 5,
                    "enhance.max_stack_cnt": 10,
                    # 家族灭迹人: the 清算时刻 state is not modelled, so these
                    # conditional stats must not leak into the runtime fields.
                    "Passive.atk": 0.15,
                    "Passive.def": 0.15,
                    "Passive.attack_speed": 50,
                    "Passive.max_stack_cnt": 5,
                    "Passive.sp": 1,
                    "Passive.phy_max_count": 4,
                    "Passive.magic_max_count": 4,
                }
            }
        }
    )
    assert conditional["refraction_res"] == pytest.approx(70.0)
    assert conditional["refraction_hp_ratio"] == pytest.approx(1.0)
    assert conditional["refracting_aspd_debuff"] == pytest.approx(50.0)
    assert conditional["refracting_debuff_duration"] == pytest.approx(3.0)
    assert conditional["death_res_bonus"] == pytest.approx(10.0)
    assert conditional["death_res_radius"] == pytest.approx(1.2)
    assert conditional["enhance_death_max_stacks"] == 10
    assert conditional["enhance_death_atk"] == pytest.approx(0.1)
    assert conditional["enhance_death_aspd"] == pytest.approx(5.0)
    for key in ("atk", "def", "attack_speed", "max_stack_cnt", "sp"):
        assert key not in conditional


def test_refraction_res_toggles_with_silence_and_max_hp_is_lost_once() -> None:
    enemy = SimEnemy(
        enemy_id="mirror",
        hp=1000,
        res=0,
        speed=0,
        path=[
            GridPosition(row=0, col=3),
            GridPosition(row=0, col=2),
        ],
        refraction_res=70,
        refraction_hp_ratio=1.0,
    )
    state = _make_enemy_state(enemy, 0.0)
    assert state.res == pytest.approx(70.0)
    assert state.max_hp == pytest.approx(2000.0)
    assert state.hp == pytest.approx(2000.0)
    assert state.refraction_res_active

    state.silence_until = 5.0
    assert _sync_enemy_refraction(state, 1.0)
    assert state.res == pytest.approx(0.0)
    assert state.max_hp == pytest.approx(1000.0)
    assert state.hp == pytest.approx(1000.0)
    assert state.refraction_hp_lost

    # The max-HP layer is gone for good, the RES comes back with the silence.
    state.silence_until = -1.0
    assert not _sync_enemy_refraction(state, 6.0)
    assert state.res == pytest.approx(70.0)
    assert state.max_hp == pytest.approx(1000.0)


def test_low_hp_atk_bonus_applies_only_below_threshold() -> None:
    enemy = SimEnemy(
        enemy_id="low-hp",
        hp=1000,
        atk=100,
        speed=0,
        path=[
            GridPosition(row=0, col=3),
            GridPosition(row=0, col=2),
        ],
        low_hp_atk_pct=0.5,
        low_hp_atk_threshold=0.5,
    )
    state = _make_enemy_state(enemy, 0.0)
    assert _enemy_attack_power(state, 0.0) == pytest.approx(100.0)
    state.hp = 500.0
    assert _enemy_attack_power(state, 0.0) == pytest.approx(150.0)


def test_def_reduce_stacks_each_damage_instance_and_caps() -> None:
    enemy = SimEnemy(
        enemy_id="def-decay",
        hp=10000,
        atk=0,
        defense=3300,
        res=60,
        speed=0,
        path=[
            GridPosition(row=0, col=3),
            GridPosition(row=0, col=2),
        ],
        def_decay_max_stacks=80,
        def_decay_def=-4000,
        def_decay_res=-160,
    )
    state = _make_enemy_state(enemy, 0.0)
    for _ in range(160):
        _apply_enemy_damage_decay(state)
    assert state.def_decay_stacks == 80
    assert _enemy_defense(state, 0.0) == pytest.approx(0.0)
    assert state.res == pytest.approx(0.0)
    # Further hits stay at the cap.
    assert _apply_enemy_damage_decay(state) is False
    assert state.def_decay_stacks == 80


def test_def_reduce_is_applied_by_operator_damage() -> None:
    enemy = SimEnemy(
        enemy_id="def-decay-live",
        hp=10000,
        atk=0,
        defense=3300,
        res=60,
        speed=0,
        path=[
            GridPosition(row=0, col=3),
            GridPosition(row=0, col=2),
        ],
        def_decay_max_stacks=80,
        def_decay_def=-4000,
        def_decay_res=-160,
    )
    operator = _operator(atk=100, interval=0.5)
    operator.range_tiles = [
        GridPosition(row=0, col=1),
        GridPosition(row=0, col=2),
        GridPosition(row=0, col=3),
    ]
    scenario = SimScenario(
        scenario_id="def-decay-live",
        life=5,
        max_time_s=2,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=1)
    assert "enemy-talent:def-decay" in result.applied_effects


def test_enemy_shield_effects_parse_spawn_shields() -> None:
    shields = enemy_shield_effects(
        {
            "stats": {"maxHp": 1000},
            "talents": {
                "bb": {
                    "M0Shield.init_shield_hp_ratio": 0.05,
                    "Shield.block_damage_cnt": 0,
                    "Shield.max_block_damage_cnt": 1,
                }
            },
        }
    )
    assert [(shield.amount, shield.hits) for shield in shields] == [
        (pytest.approx(50.0), 0),
        (0.0, 1),
    ]
    assert shields[1].damage_types == ["phys", "arts"]

    flat = enemy_shield_effects(
        {
            "stats": {"maxHp": 1000},
            "skills": [{"prefabKey": "RefreshShield", "bb": {"dynamic": 500}}],
        }
    )
    assert len(flat) == 1
    assert flat[0].amount == pytest.approx(500.0)
    assert flat[0].damage_types == ["arts"]

    # A skill's dynamic value wins over the talent-level initial barrier.
    deduped = enemy_shield_effects(
        {
            "stats": {"maxHp": 1000},
            "talents": {"bb": {"shield.dynamic": 400}},
            "skills": [{"prefabKey": "RefreshShield", "bb": {"dynamic": 500}}],
        }
    )
    assert [shield.amount for shield in deduped] == [pytest.approx(500.0)]

    ratio = enemy_shield_effects(
        {
            "stats": {"maxHp": 1000},
            "skills": [{"prefabKey": "refreshshield", "bb": {"hp_ratio": 0.1}}],
        },
        max_hp=2000,
    )
    assert [shield.amount for shield in ratio] == [pytest.approx(200.0)]
    assert enemy_shield_effects({"stats": {"maxHp": 1000}}) == []


def test_enemy_death_effects_match_spawn_namespaces_case_insensitively() -> None:
    _, _, spawns = enemy_death_effects(
        {
            "talents": {
                "bb": {
                    "deathrattle.delay": 0.2,
                    "deathrattle.cnt": 2,
                    "deathrattle.offset_bound": 0.3,
                },
                "bbStr": {"DeathRattle.enemy_key": "enemy_child"},
            }
        }
    )
    assert [(spawn.key, spawn.count, spawn.delay, spawn.offset_bound) for spawn in spawns] == [
        ("enemy_child", 2, pytest.approx(0.2), pytest.approx(0.3))
    ]

    _, _, attack_spawns = enemy_death_effects(
        {
            "talents": {
                "bb": {"attack.delay": 0.4, "attack.cnt": 1},
                "bbStr": {"Attack.enemy_key": "enemy_attack_child"},
            }
        }
    )
    assert [(spawn.key, spawn.delay) for spawn in attack_spawns] == [
        ("enemy_attack_child", pytest.approx(0.4))
    ]


REAL_ENEMIES = (
    Path(__file__).resolve().parents[1]
    / ".external"
    / "Stronghold-Protocol"
    / "data"
    / "versions"
    / "act3autochess-v3_1"
    / "enemies.json"
)


@pytest.mark.skipif(not REAL_ENEMIES.exists(), reason="Stronghold data not synced")
def test_enemy_rebirth_and_shield_records_match_real_data() -> None:
    records = json.loads(REAL_ENEMIES.read_text(encoding="utf-8"))

    rebirth = enemy_rebirth_effect(records["enemy_1539_reid"])
    assert rebirth is not None
    assert rebirth.key == ""
    assert rebirth.hp_ratio == pytest.approx(0.5)
    assert rebirth.delay == pytest.approx(5.0)

    barrier = enemy_shield_effects(records["enemy_10127_rkmbst_2"])
    assert [shield.amount for shield in barrier] == [pytest.approx(0.05 * 27500)]
    assert barrier[0].hits == 0

    hit_shield = enemy_shield_effects(records["enemy_1249_lysdb_2"])
    assert [(shield.amount, shield.hits) for shield in hit_shield] == [(0.0, 1)]

    arts_barrier = enemy_shield_effects(records["enemy_1511_mdrock"])
    assert [shield.amount for shield in arts_barrier] == [pytest.approx(5500.0)]
    assert arts_barrier[0].damage_types == ["arts"]

    _, _, spawns = enemy_death_effects(records["enemy_1162_magmot"])
    assert [spawn.key for spawn in spawns] == ["enemy_1161_tidmag"]


@pytest.mark.skipif(not REAL_ENEMIES.exists(), reason="Stronghold data not synced")
def test_enemy_attack_channels_match_real_data() -> None:
    records = json.loads(REAL_ENEMIES.read_text(encoding="utf-8"))

    # 自制投石机: three stones 0.3 s apart.  The data's 0.5 projectile_range is
    # the 入戏-only radius, so the generic 1.5 splash is used.
    catapult = records["enemy_10162_mnctpt"]
    assert enemy_normal_attack_profile(catapult) == (pytest.approx(0.0), 3)
    catapult_bb = enemy_talent_effects(catapult)[0].bb
    assert catapult_bb["normal_attack_volley_times"] == 3
    assert catapult_bb["normal_attack_volley_interval"] == pytest.approx(0.3)
    assert catapult_bb["normal_attack_volley_radius"] == pytest.approx(1.5)

    # 陷落雪祀: three total targets, per-jump 0.85 decay, 1.6-tile jumps and
    # the data's freeze key executed as the upstream cold status.
    snow = records["enemy_2050_smsha"]
    snow_bb = enemy_talent_effects(snow)[0].bb
    assert snow_bb["normal_attack_chain_targets"] == 3
    assert snow_bb["normal_attack_chain_scale"] == pytest.approx(0.85)
    assert snow_bb["normal_attack_chain_radius"] == pytest.approx(1.6)
    assert snow_bb["normal_attack_cold"] == pytest.approx(4.5)

    # 萨卡兹子裔轰击者: delayed physical shell.
    shell = records["enemy_1361_dthrow"]
    shell_bb = enemy_talent_effects(shell)[0].bb
    assert shell_bb["normal_attack_shell_delay"] == pytest.approx(4.0)
    assert shell_bb["normal_attack_shell_radius"] == pytest.approx(1.1)
    if "normal_attack_shell_offset_bound" in shell_bb:
        assert shell_bb["normal_attack_shell_offset_bound"] >= 0

    # 假想敌：械: Summon.attack@hit_times is the number of extra jumps.
    mech = records["enemy_9029_acfnc_2"]
    mech_bb = enemy_talent_effects(mech)[0].bb
    assert mech_bb["normal_attack_chain_jumps"] == 2
    assert mech_bb["normal_attack_chain_scale"] == pytest.approx(0.8)
    assert mech_bb["normal_attack_chain_radius"] == pytest.approx(2.5)


@pytest.mark.skipif(not REAL_ENEMIES.exists(), reason="Stronghold data not synced")
def test_enemy_talent_state_applies_attack_and_summon_params() -> None:
    records = json.loads(REAL_ENEMIES.read_text(encoding="utf-8"))
    enemy = _enemy(hp=1000)
    enemy.talents = enemy_talent_effects(records["enemy_10162_mnctpt"])
    state = _make_enemy_state(enemy, 0.0)
    assert state.normal_volley_times == 3
    assert state.normal_volley_interval == pytest.approx(0.3)
    assert state.normal_volley_radius == pytest.approx(1.5)

    snow = _enemy(hp=1000)
    snow.talents = enemy_talent_effects(records["enemy_2050_smsha"])
    snow_state = _make_enemy_state(snow, 0.0)
    assert snow_state.normal_chain_targets == 3
    assert snow_state.normal_cold == pytest.approx(4.5)

    shell = _enemy(hp=1000)
    shell.talents = enemy_talent_effects(records["enemy_1361_dthrow"])
    shell_state = _make_enemy_state(shell, 0.0)
    assert shell_state.normal_shell_delay == pytest.approx(4.0)
    assert shell_state.normal_shell_radius == pytest.approx(1.1)


@pytest.mark.skipif(not REAL_ENEMIES.exists(), reason="Stronghold data not synced")
def test_summon_death_count_debuff_and_hp_ratio() -> None:
    records = json.loads(REAL_ENEMIES.read_text(encoding="utf-8"))

    # Bone defender: Summon.cnt is the number of blood ambers left on death.
    _, _, spawns = enemy_death_effects(records["enemy_1363_spnshd_2"])
    assert [(spawn.key, spawn.count) for spawn in spawns] == [("enemy_1367_dseed", 2)]

    enemy = _enemy(hp=1000)
    enemy.talents = enemy_talent_effects(records["enemy_1363_spnshd_2"])
    state = _make_enemy_state(enemy, 0.0)
    assert state.taken_aspd_debuff == pytest.approx(40.0)
    assert state.taken_aspd_debuff_duration == pytest.approx(5.0)

    # 假想敌：胄's summoned drone spawns with half max HP.
    boss_skills = enemy_skills(records["enemy_9013_acstmk_2"])
    summon = next(skill for skill in boss_skills if skill.prefab_key == "2")
    assert summon.summon_key == "enemy_1005_yokai"
    assert summon.summon_hp_ratio == pytest.approx(0.5)

    # 杰斯顿's reborn.sp -1 is carried on the rebirth model (clamped at runtime).
    rebirth = enemy_rebirth_effect(records["enemy_1516_jakill"])
    assert rebirth is not None
    assert rebirth.sp == pytest.approx(-1.0)


@pytest.mark.skipif(not REAL_ENEMIES.exists(), reason="Stronghold data not synced")
def test_madness_low_hp_dr_and_normal_target_cap() -> None:
    records = json.loads(REAL_ENEMIES.read_text(encoding="utf-8"))
    raw = records["enemy_9033_acdeer"]

    # “萨米的意志”: 生命值低于一半时受到的物理与法术伤害降低; the data only
    # carries the 0.6 reduction, so the half-HP gate comes from the ability text.
    assert enemy_conditional_stats(raw) == {
        "low_hp_dr_value": pytest.approx(0.6),
        "low_hp_dr_threshold": pytest.approx(0.5),
    }
    # ``Madness.enemy_smdeer_mad[attack].max_cnt`` raises the normal-attack cap.
    assert enemy_normal_target_caps(raw) == (2, 2)

    enemy = _enemy(hp=240000)
    enemy.normal_targets = 2
    enemy.low_hp_dr_value = 0.6
    enemy.low_hp_dr_threshold = 0.5
    state = _make_enemy_state(enemy, 0.0)
    assert state.spec.normal_targets == 2
    assert _enemy_damage_taken_mult(state, "arts") == pytest.approx(1.0)
    state.hp = state.max_hp * 0.5
    assert _enemy_damage_taken_mult(state, "arts") == pytest.approx(0.4)
    # The reduction covers 物理与法术 only; true damage ignores it.
    assert _enemy_damage_taken_mult(state, "true") == pytest.approx(1.0)
    state.hp = state.max_hp * 0.51
    assert _enemy_damage_taken_mult(state, "arts") == pytest.approx(1.0)


@pytest.mark.skipif(not V3_1_1_DATA.exists(), reason="Stronghold data is not installed")
def test_v3_1_1_split_and_death_choice_rules_are_parsed_but_partial() -> None:
    data = _real_data()

    split = enemy_summon_rules(data.enemies["enemy_1436_dsdivi"])
    assert split is not None and split.split is not None
    trigger = split.split
    assert trigger.hp_ratio == pytest.approx(0.5)
    assert trigger.interval == pytest.approx(0.3)
    assert trigger.talent_offset_bound == pytest.approx(0.2)
    # ``kitDsdivi`` casts the skill row with the skill's 0.3 offset; the
    # talent's 0.interval / 0.offset_bound are never read upstream.
    assert trigger.skill_offset_bound == pytest.approx(0.3)
    assert trigger.child_key == "enemy_1436_dsdivi"

    # The prefab-0 row is the talent listener's split action, not an auto
    # skill: keeping it would summon a full-HP copy on the first strike.
    assert enemy_skills(data.enemies["enemy_1436_dsdivi"]) == []
    assert enemy_skills(data.enemies["enemy_1437_dsfull"]) == []

    choice = enemy_summon_rules(data.enemies["enemy_1437_dsfull"])
    assert choice is not None and choice.death_choice is not None
    assert choice.death_choice.candidates == (
        "enemy_1434_dsshel",
        "enemy_1436_dsdivi",
        "enemy_1433_dsbasi",
    )
    assert choice.death_choice.prob1 == pytest.approx(0.0)
    assert choice.death_choice.prob2 == pytest.approx(0.5)
    assert choice.death_choice.count == 1

    stronger = enemy_summon_rules(data.enemies["enemy_1437_dsfull_2"])
    assert stronger is not None and stronger.death_choice is not None
    assert stronger.death_choice.prob2 == pytest.approx(0.7)

    # No weighted death table exists in the runtime: never invent a fixed
    # child from 0.prob1 / 0.prob2 / 0.cnt.
    assert enemy_death_effects(data.enemies["enemy_1437_dsfull"])[2] == []

    rows = {row["key"]: row for row in effect_coverage(V3_1_1_DATA)["keys"]}
    for key in ("0.cnt", "0.hp_ratio", "0.interval", "0.offset_bound", "0.prob1", "0.prob2"):
        assert rows[key]["status"] == "partial", key
        assert rows[key]["count"] == 2, key
        assert rows[key]["sources"] == ["enemy.talent"], key


@pytest.mark.skipif(not V3_1_1_DATA.exists(), reason="Stronghold data is not installed")
def test_v3_1_1_pipe_bosses_keep_periodic_summon_families_partial() -> None:
    data = _real_data()

    for enemy_id in ("enemy_9021_acduml", "enemy_9021_acduml_2", "enemy_9022_acdumm"):
        rules = enemy_summon_rules(data.enemies[enemy_id])
        assert rules is not None and rules.periodic is not None, enemy_id
        periodic = rules.periodic
        assert periodic.key == "enemy_9023_acdums", enemy_id
        assert periodic.high_hp_interval == pytest.approx(40.0), enemy_id
        assert periodic.low_hp_interval == pytest.approx(20.0), enemy_id
        # 1.hp_ratio selects the low-HP cadence; it is parsed as context only.
        assert periodic.hp_threshold == pytest.approx(0.5), enemy_id
        assert rules.split is None and rules.death_choice is None, enemy_id

    rows = {row["key"]: row for row in effect_coverage(V3_1_1_DATA)["keys"]}
    for key, count in (
        ("1.acduml_t_1[high_hp].interval", 2),
        ("1.acduml_t_1[low_hp].interval", 2),
        ("1.acdumm_t_1[high_hp].interval", 1),
        ("1.acdumm_t_1[low_hp].interval", 1),
    ):
        assert rows[key]["status"] == "partial", key
        assert rows[key]["count"] == count, key


@pytest.mark.skipif(not V3_1_1_DATA.exists(), reason="Stronghold data is not installed")
def test_talent_listener_split_is_not_cast_on_first_strike() -> None:
    data = _real_data()
    record = data.enemies["enemy_1436_dsdivi"]
    enemy = _enemy(hp=record["stats"]["maxHp"])
    enemy.enemy_id = "enemy_1436_dsdivi"
    enemy.atk = record["stats"]["atk"]
    enemy.apply_way = "RANGED"
    enemy.range_radius = 3.0
    enemy.damage_type = "arts"
    enemy.skills = enemy_skills(record)
    enemy.talents = enemy_talent_effects(record)
    operator = _operator(atk=10, interval=0.5, hp=100000)
    operator.position = GridPosition(row=0, col=1)
    scenario = SimScenario(
        scenario_id="split-listener",
        operators=[operator],
        enemies=[enemy],
        max_time_s=10,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert not any(event.startswith("enemy-summon:") for event in result.events)
    operator_stats = next(item for item in result.unit_stats if item.unit_id == "operator:op")
    assert operator_stats.damage_taken > 0


@pytest.mark.skipif(not V3_1_1_DATA.exists(), reason="Stronghold data is not installed")
def test_v3_1_1_spring_hit_shield_uses_block_damage_max_times() -> None:
    data = _real_data()

    # 9020 碎铳之簧: 频次护盾 — five damage instances, any HP damage type.
    # ``1.shield_ratio`` (9018's arts pool) has no modelled shield yet, so the
    # two sibling records must not inherit a hit shield.
    shields = enemy_shield_effects(data.enemies["enemy_9020_actrpc"])
    assert [(shield.hits, shield.amount) for shield in shields] == [(5, 0.0)]
    assert shields[0].damage_types == []
    assert shields[0].group == "spring"
    assert enemy_shield_effects(data.enemies["enemy_9018_actrpa"]) == []
    assert enemy_shield_effects(data.enemies["enemy_9019_actrpb"]) == []

    # The 25 s re-raise window is surfaced but has no scheduler, so it stays
    # partial while the hit count itself is executed.
    spring_bb = enemy_talent_effects(data.enemies["enemy_9020_actrpc"])[0].bb
    assert spring_bb["spring_regenerate_duration"] == pytest.approx(25.0)
    rows = {row["key"]: row for row in effect_coverage(V3_1_1_DATA)["keys"]}
    assert rows["1.block_damage_max_times"]["status"] == "supported"
    assert rows["1.block_damage_max_times"]["count"] == 1
    assert rows["1.regenerate_duration"]["status"] == "partial"
    assert rows["1.regenerate_duration"]["count"] == 3

    # End to end: exactly the five shield hits are absorbed before HP damage
    # starts (the same run without the layer takes five more hits).
    def run(shielded: bool):
        operator = _operator(atk=100, hp=100000, interval=0.2)
        operator.position = GridPosition(row=0, col=1)
        enemy = _enemy(hp=2500000)
        enemy.enemy_id = "enemy_9020_actrpc"
        enemy.atk = 0
        enemy.path = [
            GridPosition(row=0, col=3),
            GridPosition(row=0, col=2),
            GridPosition(row=0, col=1),
        ]
        if shielded:
            enemy.shields = enemy_shield_effects(data.enemies["enemy_9020_actrpc"])
        scenario = SimScenario(
            scenario_id="spring-hit-shield",
            operators=[operator],
            enemies=[enemy],
            max_time_s=1.5,
        )
        result = DeterministicBattleSimulator().simulate_scenario(scenario)
        stats = next(item for item in result.unit_stats if item.side == "enemy")
        return result, stats.damage_taken

    shielded_result, shielded_damage = run(True)
    assert "shield:absorb" in shielded_result.applied_effects
    _, bare_damage = run(False)
    assert shielded_damage > 0
    assert bare_damage - shielded_damage == pytest.approx(5 * 100)


@pytest.mark.skipif(not V3_1_1_DATA.exists(), reason="Stronghold data is not installed")
def test_v3_1_1_actoxi_death_cloud_is_ingested_from_the_talent_effect() -> None:
    data = _real_data()
    record = data.enemies["enemy_9006_actoxi"]

    # 假想敌：蚀裂: the death cloud's radius / lifetime / tick / damage scale
    # travel through ``enemy_talent_effects`` — the exact keys the runtime
    # death hook reads.  A lone scale (no radius/lifetime) stays inert.
    talent = enemy_talent_effects(record)
    assert len(talent) == 1
    cloud_bb = talent[0].bb
    assert cloud_bb["1.projectile_range"] == pytest.approx(0.8)
    assert cloud_bb["1.projectile_life_time"] == pytest.approx(8.0)
    assert cloud_bb["1.interval"] == pytest.approx(1.0)
    assert cloud_bb["1.damage_atk_scale"] == pytest.approx(0.15)
    assert enemy_talent_effects({"talents": {"bb": {"1.damage_atk_scale": 0.15}}}) == []

    rows = {row["key"]: row for row in effect_coverage(V3_1_1_DATA)["keys"]}
    assert rows["1.damage_atk_scale"]["status"] == "supported"
    # ``1.interval`` is mixed: the 蚀裂 tick runs, the 元核孽生者 neural pulse
    # has no first-damage trigger, so the aggregated key stays partial.
    assert rows["1.interval"]["status"] == "partial"
    assert rows["1.interval"]["count"] == 3

    # Real data end to end: the operator stands on the death tile and takes
    # arts ticks (400 ATK × 0.15 = 60 per second).
    operator = _operator(atk=1000, hp=100000, interval=0.5)
    operator.position = GridPosition(row=0, col=2)
    operator.range_tiles = [
        GridPosition(row=0, col=2),
        GridPosition(row=0, col=3),
    ]
    operator.block = 1
    enemy = _enemy(hp=50)
    enemy.enemy_id = "enemy_9006_actoxi"
    enemy.atk = 400
    enemy.path = [GridPosition(row=0, col=2), GridPosition(row=0, col=3)]
    enemy.talents = talent
    standby = _enemy(hp=100000)
    standby.enemy_id = "standby"
    standby.path = [GridPosition(row=5, col=5), GridPosition(row=5, col=6)]
    scenario = SimScenario(
        scenario_id="actoxi-death-cloud",
        operators=[operator],
        enemies=[enemy, standby],
        max_time_s=3.0,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "enemy:death-cloud" in result.applied_effects
    assert "enemy:death-zone-tick" in result.applied_effects


@pytest.mark.skipif(not V3_1_1_DATA.exists(), reason="Stronghold data is not installed")
def test_v3_1_1_helm_low_hp_damage_reduction_uses_hp_ratio() -> None:
    data = _real_data()

    # 假想敌：胄: 1.hp_ratio 0.2 gates a ×0.5 physical/arts reduction carried by
    # 1.damage_scale.  管/弦 spell 1.hp_ratio 0.5 for their summon cadence and
    # must not gain a DR layer.
    for enemy_id in ("enemy_9013_acstmk", "enemy_9013_acstmk_2"):
        conditional = enemy_conditional_stats(data.enemies[enemy_id])
        assert conditional == {
            "low_hp_dr_value": pytest.approx(0.5),
            "low_hp_dr_threshold": pytest.approx(0.2),
        }, enemy_id
    for enemy_id in ("enemy_9021_acduml", "enemy_9022_acdumm"):
        assert enemy_conditional_stats(data.enemies[enemy_id]) == {}, enemy_id

    enemy = _enemy(hp=1000)
    enemy.low_hp_dr_value = 0.5
    enemy.low_hp_dr_threshold = 0.2
    state = _make_enemy_state(enemy, 0.0)
    assert _enemy_damage_taken_mult(state, "arts") == pytest.approx(1.0)
    state.hp = state.max_hp * 0.2
    assert _enemy_damage_taken_mult(state, "arts") == pytest.approx(0.5)
    assert _enemy_damage_taken_mult(state, "phys") == pytest.approx(0.5)
    # 物理与法术 only; true damage ignores the layer.
    assert _enemy_damage_taken_mult(state, "true") == pytest.approx(1.0)
    state.hp = state.max_hp * 0.21
    assert _enemy_damage_taken_mult(state, "arts") == pytest.approx(1.0)

    rows = {row["key"]: row for row in effect_coverage(V3_1_1_DATA)["keys"]}
    # The 胄 entries execute; the 管/弦 summon-cadence entries do not, so the
    # aggregated key stays partial.
    assert rows["1.hp_ratio"]["status"] == "partial"
    assert rows["1.hp_ratio"]["count"] == 5


@pytest.mark.skipif(not V3_1_1_DATA.exists(), reason="Stronghold data is not installed")
def test_v3_1_1_generic_long_tail_statuses_and_surfaced_values() -> None:
    data = _real_data()
    rows = {row["key"]: row for row in effect_coverage(V3_1_1_DATA)["keys"]}

    expected = {
        "1.block_damage_max_times": ("supported", 1),
        "1.damage_atk_scale": ("supported", 1),
        "1.disarmed_duration": ("partial", 1),
        "1.dynamic": ("partial", 3),
        "1.hit_times_to_switch": ("unsupported", 1),
        "1.hp_ratio": ("partial", 5),
        "1.interval": ("partial", 3),
        "1.prob": ("partial", 2),
        "1.range_radius": ("partial", 2),
        "1.regenerate_duration": ("partial", 3),
    }
    for key, (status, count) in expected.items():
        assert rows[key]["status"] == status, key
        assert rows[key]["count"] == count, key
        assert rows[key]["sources"] == ["enemy.talent"], key

    # 王权号令 equipment rows: the operator-held barrier and the wand's
    # first-hit disarm are surfaced but have no pickup runtime.
    wand_bb = enemy_talent_effects(data.enemies["enemy_10030_vtwand"])[0].bb
    assert wand_bb["equipment_barrier_amount"] == pytest.approx(2000.0)
    assert wand_bb["equipment_disarmed_duration"] == pytest.approx(3.0)
    sword_bb = enemy_talent_effects(data.enemies["enemy_10028_vtswd"])[0].bb
    assert sword_bb == {"equipment_barrier_amount": pytest.approx(2000.0)}
    vest_bb = enemy_talent_effects(data.enemies["enemy_10029_vtshld"])[0].bb
    assert vest_bb == {"equipment_barrier_amount": pytest.approx(5000.0)}

    # 元核孽生者: the neural pulse is not approximated into an aura, so the
    # parse deliberately returns nothing.
    for enemy_id in ("enemy_1439_dslntf", "enemy_1439_dslntf_2"):
        assert enemy_talent_effects(data.enemies[enemy_id]) == [], enemy_id


@pytest.mark.skipif(not V3_1_1_DATA.exists(), reason="Stronghold data is not installed")
def test_v3_1_1_second_talent_family_is_surfaced_without_guessing() -> None:
    data = _real_data()

    # 王权号令 equipment (WP14-b03): the ``2.vts*`` second talent repeats the
    # holder numbers of the generic ``1.*`` block upstream ``kitLion`` reads,
    # so both spellings fold into one canonical field.
    assert enemy_talent_effects(data.enemies["enemy_10028_vtswd"])[0].bb == {
        "equipment_barrier_amount": pytest.approx(2000.0)
    }
    assert enemy_talent_effects(data.enemies["enemy_10029_vtshld"])[0].bb == {
        "equipment_barrier_amount": pytest.approx(5000.0)
    }
    # 冲击式施术单元: the ``2.*`` block additionally carries the operator-held
    # rider (10 s 战栗 + 800 flat arts, gated by the 0.1 s ``2.work_time``
    # window) and the 3 s disarm duplicate.
    assert enemy_talent_effects(data.enemies["enemy_10030_vtwand"])[0].bb == {
        "equipment_barrier_amount": pytest.approx(2000.0),
        "equipment_disarmed_duration": pytest.approx(3.0),
        "equipment_tremble_duration": pytest.approx(10.0),
        "equipment_bonus_arts_damage": pytest.approx(800.0),
        "equipment_tremble_window": pytest.approx(0.1),
    }
    # A record that only carries the ``2.*`` spelling still surfaces the
    # barrier; the wand rider needs its own ``2.vtwand.`` block, so a lone
    # ``2.not_combat`` / ``2.value`` outside it is not read as a held-item hit.
    assert enemy_talent_effects(
        {"talents": {"bb": {"2.vtswd.dynamic": 2000, "2.not_combat": 10, "2.value": 800}}}
    )[0].bb == {"equipment_barrier_amount": pytest.approx(2000.0)}

    # 假想敌：铳: the consecutive-same-target ASPD ramp (80 per stack, 5 cap)
    # is carried as evidence only.  ``_EnemyState`` has no per-target attack
    # history, so the spawn interval must stay at its base value — a flat
    # ``attack_speed`` talent would have shortened it by 80 %.
    for enemy_id in ("enemy_9017_achunt", "enemy_9017_achunt_2"):
        record = data.enemies[enemy_id]
        talent = enemy_talent_effects(record)
        assert talent[0].bb == {
            "same_target_aspd_step": pytest.approx(80.0),
            "same_target_aspd_max_stacks": 5,
            "gun_charge_duration": pytest.approx(15.0),
            "gun_charge_move_speed": pytest.approx(2.0),
            "gun_charge_atk_scale": pytest.approx(1.2 if enemy_id == "enemy_9017_achunt" else 1.5),
        }, enemy_id
        enemy = _enemy(hp=record["stats"]["maxHp"])
        enemy.enemy_id = enemy_id
        enemy.attack_interval = 2.0
        enemy.talents = talent
        state = _make_enemy_state(enemy, 0.0)
        assert state.interval == pytest.approx(2.0), enemy_id
        assert state.base_interval == pytest.approx(2.0), enemy_id
        assert state.enhance_aspd == 0.0, enemy_id
    # The pair is a complete family: a step without its cap is not a ramp.
    assert enemy_talent_effects({"talents": {"bb": {"2.attack_speed": 80}}}) == []

    # 炎佑 (9012_acloon) is played as an ally token upstream and 余音's form
    # switch (9023_acdums) has no runtime machine: neither record may leak the
    # raw ``2.atk`` / ``2.move_speed`` / ``2.range_radius`` numbers into the
    # flat talent stats.
    for enemy_id in ("enemy_9012_acloon", "enemy_9023_acdums"):
        assert enemy_talent_effects(data.enemies[enemy_id]) == [], enemy_id

    rows = {row["key"]: row for row in effect_coverage(V3_1_1_DATA)["keys"]}
    expected = {
        "2.hit_times_to_switch": ("unsupported", 1),
        "2.max_stack_cnt": ("partial", 2),
        "2.max_valid_stack_cnt": ("unsupported", 2),
        "2.not_combat": ("partial", 1),
        "2.range_radius": ("partial", 1),
        "2.value": ("partial", 1),
        "2.vtshld.dynamic": ("partial", 1),
        "2.vtswd.dynamic": ("partial", 1),
        "2.vtwand.disarmed_duration": ("partial", 1),
        "2.vtwand.dynamic": ("partial", 1),
    }
    for key, (status, count) in expected.items():
        assert rows[key]["status"] == status, key
        assert rows[key]["count"] == count, key
        assert rows[key]["sources"] == ["enemy.talent"], key


@pytest.mark.skipif(not V3_1_1_DATA.exists(), reason="Stronghold data is not installed")
def test_v3_1_1_third_fourth_and_named_long_tail_keys() -> None:
    data = _real_data()

    # 冲击式施术单元 (WP14-b04): ``2.work_time`` is the 0.1 s window gating the
    # operator-held rider.  It travels with the same ``2.vtwand.`` block as the
    # 战栗/bonus values and must not create a flat stat layer.
    wand_bb = enemy_talent_effects(data.enemies["enemy_10030_vtwand"])[0].bb
    assert wand_bb["equipment_tremble_window"] == pytest.approx(0.1)
    wand_enemy = _enemy(hp=100)
    wand_enemy.atk = 100.0
    wand_enemy.attack_interval = 10.0
    wand_enemy.talents = enemy_talent_effects(data.enemies["enemy_10030_vtwand"])
    wand_state = _make_enemy_state(wand_enemy, 0.0)
    assert wand_state.atk == pytest.approx(100.0)
    assert wand_state.interval == pytest.approx(10.0)
    # A lone ``2.work_time`` without the wand block is not a rider.
    assert enemy_talent_effects({"talents": {"bb": {"2.work_time": 0.1}}}) == []

    # 假想敌：铳: ``3.duration`` / ``3.move_speed`` / ``3.atk_scale`` form the
    # 【最终之罚】 dash family behind the prefab-"1" row.  The lane engine has
    # no free-dash state, so the values are evidence only and neither the
    # spawn interval nor the ATK may change.
    for enemy_id, scale in (("enemy_9017_achunt", 1.2), ("enemy_9017_achunt_2", 1.5)):
        record = data.enemies[enemy_id]
        talent = enemy_talent_effects(record)
        assert talent[0].bb["gun_charge_duration"] == pytest.approx(15.0), enemy_id
        assert talent[0].bb["gun_charge_move_speed"] == pytest.approx(2.0), enemy_id
        assert talent[0].bb["gun_charge_atk_scale"] == pytest.approx(scale), enemy_id
        enemy = _enemy(hp=record["stats"]["maxHp"])
        enemy.enemy_id = enemy_id
        enemy.atk = float(record["stats"]["atk"])
        enemy.attack_interval = 2.0
        enemy.talents = talent
        state = _make_enemy_state(enemy, 0.0)
        assert state.interval == pytest.approx(2.0), enemy_id
        assert state.atk == pytest.approx(750.0), enemy_id
    # Without the prefab-"1" row the keys have no handler upstream.
    assert (
        enemy_talent_effects(
            {"talents": {"bb": {"3.duration": 15}}, "skills": [{"prefabKey": "7"}]}
        )
        == []
    )

    # 元核孽生者: 0.4.2 ``kitNucleus`` reads only ``0.move_speed`` and the
    # ``1.*`` neural pulse.  The ``3.*`` shell pair stays partial (no shell
    # entity yet) and must not be approximated into an aura or a flat stat.
    for enemy_id in ("enemy_1439_dslntf", "enemy_1439_dslntf_2"):
        assert enemy_talent_effects(data.enemies[enemy_id]) == [], enemy_id

    # “裂管之音”/“断弦之音”: ``kitEcho`` reads the passion (gold) / depassion
    # (dark) pair in its 合奏 skill.  The pair is parsed, but the record's
    # talent effects stay empty: no form machine means no flat stat leak.
    echoes = enemy_echo_ratios(data.enemies["enemy_9023_acdums"])
    assert echoes is not None
    assert echoes.passion == pytest.approx(0.3)
    assert echoes.depassion == pytest.approx(0.5)
    assert enemy_talent_effects(data.enemies["enemy_9023_acdums"]) == []
    # The pair is only read by the 合奏 skill row.
    assert (
        enemy_echo_ratios(
            {
                "talents": {
                    "bb": {
                        "4.ep_damage_ratio_passion": 0.3,
                        "4.ep_damage_ratio_depassion": 0.5,
                    }
                },
                "skills": [{"prefabKey": "1"}],
            }
        )
        is None
    )

    # 假想敌：械: ``Armor.hp_ratio`` is the one-shot sub-50 % 冲击之械 summon
    # gate.  The hidden form summons on spawn and has no gate.
    base_mech = enemy_talent_effects(data.enemies["enemy_9029_acfnc"])
    assert base_mech[0].bb["armor_summon_hp_ratio"] == pytest.approx(0.5)
    hidden_mech = enemy_talent_effects(data.enemies["enemy_9029_acfnc_2"])
    assert "armor_summon_hp_ratio" not in hidden_mech[0].bb

    # 萨卡兹骸骨卫士长: ``BmbcarBuff.range_radius`` (the 反巫术变位炸弹 aura)
    # has no reader in 0.4.2 ``kitSpnshd``; only the Summon.* pair surfaces and
    # no fabricated aura may appear.
    bone_bb = enemy_talent_effects(data.enemies["enemy_1363_spnshd_2"])[0].bb
    assert bone_bb == {
        "taken_attack_speed_debuff": pytest.approx(40.0),
        "taken_debuff_duration": pytest.approx(5.0),
    }
    assert enemy_aura_effect(data.enemies["enemy_1363_spnshd_2"]) is None

    # 淤困之茧: ``Bundling.duration`` is the 25 s bind duration of ``kitWeb``.
    assert enemy_talent_effects(data.enemies["enemy_9036_acweb"])[0].bb == {
        "web_bind_duration": pytest.approx(25.0)
    }

    # “复仇者”: ``AtkUp.damage_resistance`` is 0 and no upstream reader applies
    # it; the executed low-HP layer still comes from AtkUp.atk / atkup.hp_ratio.
    avenger = data.enemies["enemy_1539_reid"]
    assert enemy_talent_effects(avenger) == []
    conditional = enemy_conditional_stats(avenger)
    assert conditional["low_hp_atk_pct"] == pytest.approx(1.8)
    assert conditional["low_hp_atk_threshold"] == pytest.approx(0.5)

    rows = {row["key"]: row for row in effect_coverage(V3_1_1_DATA)["keys"]}
    expected = {
        "2.work_time": ("unsupported", 1),
        "3.duration": ("partial", 2),
        "3.hp_ratio": ("partial", 2),
        "3.range_radius": ("partial", 2),
        "4.ep_damage_ratio_depassion": ("partial", 1),
        "4.ep_damage_ratio_passion": ("partial", 1),
        "Armor.hp_ratio": ("partial", 1),
        "AtkUp.damage_resistance": ("partial", 1),
        "BmbcarBuff.range_radius": ("partial", 1),
        "Bundling.duration": ("partial", 1),
    }
    for key, (status, count) in expected.items():
        assert rows[key]["status"] == status, key
        assert rows[key]["count"] == count, key
        assert rows[key]["sources"] == ["enemy.talent"], key
