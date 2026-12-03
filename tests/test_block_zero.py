from __future__ import annotations

from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import (
    _apply_skill_stats,
    _make_enemy_state,
    _make_operator_state,
    _revert_skill_stats,
)
from ark_gamer.simulator.effects import skill_from_record
from ark_gamer.simulator.scenario import SimEnemy, SimOperator


def test_block_cnt_zero_releases_blocked_enemy_and_restores() -> None:
    """舍身突击's block_cnt:0 must set block to zero, not be ignored.

    Stronghold-Protocol's generic kit builds mods with ``v !== 0``, so it drops
    this key; the current game data and the Python core both treat it as a real
    "block becomes 0" mod.
    """

    skill = skill_from_record(
        {
            "skillId": "skchr_estell_2",
            "name": "舍身突击",
            "skillType": "MANUAL",
            "duration": 15,
            "bb": {"atk": 1, "block_cnt": 0},
        }
    )
    assert skill is not None
    assert skill.block_set == 0

    operator = SimOperator(
        operator_id="op",
        name="艾丝黛尔",
        hp=2000,
        atk=500,
        block=1,
        attack_interval=1.2,
        position=GridPosition(row=5, col=5),
        direction="RIGHT",
        range_tiles=[GridPosition(row=5, col=5), GridPosition(row=5, col=6)],
        skills=[skill],
    )
    state = _make_operator_state(operator)
    enemy = _make_enemy_state(
        SimEnemy(
            enemy_id="enemy",
            hp=1000,
            atk=0,
            speed=0,
            path=[GridPosition(row=5, col=6), GridPosition(row=5, col=7)],
        ),
        0.0,
    )
    state.blocked.append(enemy)
    enemy.blocked_by = state
    assert state.block == 1

    _apply_skill_stats(state, 1.0)
    assert state.block == 0
    assert enemy.blocked_by is None
    assert enemy not in state.blocked

    _revert_skill_stats(state)
    assert state.block == 1
