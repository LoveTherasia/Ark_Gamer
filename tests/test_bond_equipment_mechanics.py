from __future__ import annotations

import pytest

from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import (
    DeterministicBattleSimulator,
    _apply_skill_stats,
    _bb_with_layers,
    _gain_sp,
    _make_enemy_state,
    _make_operator_state,
    _operator_skill_cost,
    _sync_cell_stats,
)
from ark_gamer.simulator.effect_coverage import _item_key_status
from ark_gamer.simulator.scenario import (
    SimEffect,
    SimEnemy,
    SimOperator,
    SimScenario,
    SimSkill,
)

RANGE = [
    GridPosition(row=0, col=1),
    GridPosition(row=0, col=2),
    GridPosition(row=0, col=3),
]


def _operator(
    *,
    atk: float = 100.0,
    hp: float = 1000.0,
    interval: float = 0.5,
    defense: float = 100.0,
    block: int = 1,
    equipment: list[SimEffect] | None = None,
    bonds: list[SimEffect] | None = None,
    skills: list[SimSkill] | None = None,
) -> SimOperator:
    return SimOperator(
        operator_id="op",
        name="测试干员",
        hp=hp,
        atk=atk,
        defense=defense,
        block=block,
        attack_interval=interval,
        position=GridPosition(row=0, col=1),
        range_tiles=list(RANGE),
        equipment=equipment or [],
        bonds=bonds or [],
        skills=skills or [],
    )


def _enemy(*, hp: float = 10_000.0, defense: float = 0.0) -> SimEnemy:
    return SimEnemy(
        enemy_id="enemy",
        hp=hp,
        atk=0,
        defense=defense,
        speed=0,
        count=1,
        spawn_interval_s=0,
        path=[
            GridPosition(row=0, col=3),
            GridPosition(row=0, col=2),
            GridPosition(row=0, col=1),
            GridPosition(row=0, col=0),
        ],
    )


def test_bond_layer_parser_handles_per_stack_only_and_caps() -> None:
    per_stack = SimEffect(
        source_id="preciShip",
        name="精密",
        kind="bond",
        layers=10,
        bb={"atk_per_stack": 0.012},
    )
    assert _bb_with_layers(per_stack)["atk"] == pytest.approx(0.12)

    capped = SimEffect(
        source_id="ursusShip",
        name="乌萨斯",
        kind="bond",
        layers=10,
        bb={
            "damage_one_minus_base": 0.15,
            "damage_one_minus_per_stack": 0.0005,
            "damage_one_minus_max": 0.155,
        },
    )
    bb = _bb_with_layers(capped)
    assert bb["damage_one_minus"] == pytest.approx(0.155)

    dot = SimEffect(
        source_id="iberiaShip",
        name="伊比利亚",
        kind="bond",
        layers=10,
        bb={"dot_atk_scale_base": 0.11, "dot_atk_scale_per_stack": 0.0006},
    )
    assert _bb_with_layers(dot)["dot_atk_scale"] == pytest.approx(0.116)


def test_bond_damage_one_minus_feeds_damage_taken() -> None:
    bond = SimEffect(
        source_id="ursusShip",
        name="乌萨斯",
        kind="bond",
        layers=10,
        bb={
            "damage_one_minus_base": 0.15,
            "damage_one_minus_per_stack": 0.0005,
            "damage_one_minus_max": 0.155,
        },
    )
    state = _make_operator_state(_operator(bonds=[bond]))
    assert state.damage_taken_mult == pytest.approx(1.0 - 0.155)


def test_bond_dot_is_applied_on_damage_and_ticks() -> None:
    bond = SimEffect(
        source_id="iberiaShip",
        name="伊比利亚",
        kind="bond",
        layers=0,
        bb={"dot_atk_scale_base": 0.5, "dot_atk_scale_per_stack": 0.0, "dot_duration": 10},
    )
    operator = _operator(bonds=[bond])
    scenario = SimScenario(
        scenario_id="bond-dot",
        life=5,
        max_time_s=2.2,
        operators=[operator],
        enemies=[_enemy(hp=50_000)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "dot:applied" in result.applied_effects
    assert "dot:tick" in result.applied_effects
    assert result.damage_by_type.get("arts", 0.0) > 0


def test_equipment_cell_stats_scale_with_blocked_and_redeploy() -> None:
    equipment = SimEffect(
        name="不退者力场",
        kind="equipment",
        bb={
            "hp_cell": 0.2,
            "def_cell": 0.2,
            "atk_cell": 0.2,
            "block_cnt_cell": 1,
            "layer_max": 2,
        },
    )
    state = _make_operator_state(_operator(equipment=[equipment]))
    # atk_cell/block_cnt_cell use the first deploy layer immediately.
    assert state.atk == pytest.approx(120.0)
    assert state.block == 2
    assert state.max_hp == pytest.approx(1000.0)
    assert state.defense == pytest.approx(100.0)

    held = [_make_enemy_state(_enemy(), 0.0) for _ in range(2)]
    for enemy in held:
        enemy.blocked_by = state
        state.blocked.append(enemy)
    _sync_cell_stats(state)
    assert state.max_hp == pytest.approx(1400.0)
    assert state.hp == pytest.approx(1400.0)
    assert state.defense == pytest.approx(140.0)

    state.redeploy_count = 1
    _sync_cell_stats(state)
    assert state.atk == pytest.approx(140.0)
    assert state.block == 3  # base 1 + 2 cell layers

    state.blocked.clear()
    _sync_cell_stats(state)
    assert state.max_hp == pytest.approx(1000.0)
    assert state.defense == pytest.approx(100.0)


def test_equipment_cell_stats_survive_skill_snapshot() -> None:
    equipment = SimEffect(name="力场", kind="equipment", bb={"def_cell": 0.5})
    skill = SimSkill(
        skill_id="s",
        name="技能",
        sp_cost=0,
        duration=10,
        def_pct=1.0,
    )
    state = _make_operator_state(_operator(equipment=[equipment], skills=[skill]))
    _apply_skill_stats(state, 0.0)
    assert state.defense == pytest.approx(200.0)

    held = _make_enemy_state(_enemy(), 0.0)
    held.blocked_by = state
    state.blocked.append(held)
    _sync_cell_stats(state)
    assert state.defense == pytest.approx(300.0)
    state.skill_until = 0.0
    from ark_gamer.simulator.deterministic import _revert_skill_stats

    _revert_skill_stats(state)
    assert state.defense == pytest.approx(150.0)


def test_equipment_sp_cost_scale_and_min() -> None:
    equipment = SimEffect(
        name="可靠怀表",
        kind="equipment",
        bb={"sp_cost_scale": 0.5, "sp_cost_min": 3},
    )
    skill = SimSkill(skill_id="s", name="技能", sp_cost=20, duration=10)
    state = _make_operator_state(_operator(equipment=[equipment], skills=[skill]))
    assert _operator_skill_cost(state) == pytest.approx(10.0)
    _gain_sp(state, 7.0, 0.0)
    assert state.sp == pytest.approx(7.0)
    _gain_sp(state, 100.0, 0.0)
    assert state.sp == pytest.approx(10.0)

    cheap_skill = SimSkill(skill_id="cheap", name="低费", sp_cost=4, duration=10)
    cheap = _make_operator_state(_operator(equipment=[equipment], skills=[cheap_skill]))
    assert _operator_skill_cost(cheap) == pytest.approx(3.0)


def _run_with_equipment(bb: dict[str, float], *, max_time_s: float = 0.2):
    equipment = SimEffect(name="on-hit", kind="equipment", bb=bb)
    scenario = SimScenario(
        scenario_id="equip-on-hit",
        life=5,
        max_time_s=max_time_s,
        operators=[_operator(equipment=[equipment])],
        enemies=[_enemy(hp=50_000)],
    )
    return DeterministicBattleSimulator().simulate_scenario(scenario)


def test_equipment_on_hit_cold() -> None:
    result = _run_with_equipment({"prob": 1.0, "cold": 1.5})
    assert "status:cold" in result.applied_effects


def test_equipment_on_hit_disarm() -> None:
    result = _run_with_equipment({"prob": 1.0, "disarmed_duration": 2.0})
    assert "status:disarm" in result.applied_effects


def test_equipment_on_hit_palsy() -> None:
    result = _run_with_equipment({"palsy_prob": 1.0})
    assert "status:palsy" in result.applied_effects


def test_equipment_attract_on_skill_start() -> None:
    equipment = SimEffect(
        name="不退者卫护系统",
        kind="equipment",
        bb={"attract_duration": 3.0, "range_radius": 2.5},
    )
    skill = SimSkill(skill_id="s", name="技能", sp_cost=0, duration=2)
    scenario = SimScenario(
        scenario_id="equip-attract",
        life=5,
        max_time_s=0.2,
        auto_cast_skills=True,
        operators=[_operator(equipment=[equipment], skills=[skill])],
        enemies=[_enemy(hp=50_000)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "equipment:attract" in result.applied_effects
    assert "status:attract" in result.applied_effects


def test_equipment_item_keys_are_reported_supported() -> None:
    for key, bb in (
        ("hp_cell", {"hp_cell": 0.2}),
        ("def_cell", {"def_cell": 0.2}),
        ("atk_cell", {"atk_cell": 0.2}),
        ("block_cnt_cell", {"block_cnt_cell": 1}),
        ("palsy_prob", {"palsy_prob": 0.05}),
        ("disarmed_duration", {"prob": 0.1, "disarmed_duration": 2}),
        ("attract_duration", {"attract_duration": 3}),
        ("sp_cost_scale", {"sp_cost_scale": 0.8}),
        ("sp_cost_min", {"sp_cost_min": 3}),
        ("cold", {"prob": 0.2, "cold": 1.5}),
    ):
        assert _item_key_status({"bb": bb}, key) == "supported", key


def test_lethania_atk_base_uses_the_generic_bond_layer_path() -> None:
    """Lethania's base attack is already executed as ``atk_base + per_stack * layers``.

    The engine expands the unprefixed bond fields; ``big_prob_*`` and the ally
    summoning itself have no execution path and stay unsupported.
    """

    bond = SimEffect(
        source_id="lethaniaShip",
        name="莱塔尼亚",
        kind="bond",
        layers=10,
        bb={"atk_base": 0.3, "atk_per_stack": 0.01},
    )
    assert _bb_with_layers(bond)["atk"] == pytest.approx(0.4)
    state = _make_operator_state(_operator(bonds=[bond]))
    assert state.atk == pytest.approx(140.0)
