from __future__ import annotations

from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import (
    _make_enemy_state,
    _make_operator_state,
    _skill_needs_target,
    _try_activate_skill,
)
from ark_gamer.simulator.scenario import SimEnemy, SimOperator, SimSkill


def _operator(skill: SimSkill) -> SimOperator:
    return SimOperator(
        operator_id="op",
        name="测试干员",
        hp=1000,
        atk=100,
        block=1,
        attack_interval=1.0,
        position=GridPosition(row=5, col=5),
        direction="RIGHT",
        range_tiles=[
            GridPosition(row=5, col=5),
            GridPosition(row=5, col=6),
            GridPosition(row=5, col=7),
        ],
        skills=[skill],
    )


def _enemy(col: int) -> object:
    return _make_enemy_state(
        SimEnemy(
            enemy_id="enemy",
            hp=1000,
            atk=0,
            speed=0,
            path=[GridPosition(row=5, col=col), GridPosition(row=5, col=col + 1)],
        ),
        0.0,
    )


def _ready(state, *, take_damage: bool = False) -> None:
    state.sp = state.skill.sp_cost
    state.take_damage_ready = take_damage


def test_take_damage_targeted_skill_needs_a_target() -> None:
    skill = SimSkill(
        skill_id="arc",
        name="反击电弧",
        skill_type="MANUAL",
        trigger="TAKE_DAMAGE",
        sp_cost=10,
        duration=5,
        damage_type="arts",
        max_targets=1,
        bb={"attack@stun": 1},
    )
    state = _make_operator_state(_operator(skill))
    _ready(state, take_damage=True)

    _try_activate_skill(state, 1.0, auto=True, enemies=[], operators=[])
    assert state.cast_used is False

    _try_activate_skill(state, 1.0, auto=True, enemies=[_enemy(6)], operators=[])
    assert state.cast_used is True


def test_take_damage_self_buff_casts_without_a_target() -> None:
    skill = SimSkill(
        skill_id="charge",
        name="舍身突击",
        skill_type="MANUAL",
        trigger="TAKE_DAMAGE",
        sp_cost=10,
        duration=5,
        bb={"atk": 1.0, "block_cnt": 0},
    )
    state = _make_operator_state(_operator(skill))
    _ready(state, take_damage=True)

    _try_activate_skill(state, 1.0, auto=True, enemies=[], operators=[])
    assert state.cast_used is True


def test_skill_range_trigger_checks_the_skill_range() -> None:
    skill = SimSkill(
        skill_id="far",
        name="远程技能",
        skill_type="MANUAL",
        trigger="SKILL_RANGE",
        sp_cost=10,
        duration=5,
        range_grid=[(0, 2)],
    )
    state = _make_operator_state(_operator(skill))
    _ready(state)

    # (5, 6) is in the attack range but not in the skill's (0, 2) grid.
    _try_activate_skill(state, 1.0, auto=True, enemies=[_enemy(6)], operators=[])
    assert state.cast_used is False

    _try_activate_skill(state, 1.0, auto=True, enemies=[_enemy(7)], operators=[])
    assert state.cast_used is True


def test_sp_full_skill_casts_without_an_enemy() -> None:
    skill = SimSkill(
        skill_id="full",
        name="技力满",
        skill_type="MANUAL",
        trigger="SP_FULL",
        sp_cost=10,
        duration=5,
    )
    state = _make_operator_state(_operator(skill))
    _ready(state)

    _try_activate_skill(state, 1.0, auto=True, enemies=[], operators=[])
    assert state.cast_used is True


def test_skill_needs_target_classification() -> None:
    attack_skill = SimSkill(
        skill_id="a",
        skill_type="MANUAL",
        damage_type="arts",
        bb={"attack@stun": 1},
    )
    self_buff = SimSkill(skill_id="b", skill_type="MANUAL", bb={"atk": 1.0, "def": 0.5})
    assert _skill_needs_target(attack_skill) is True
    assert _skill_needs_target(self_buff) is False
