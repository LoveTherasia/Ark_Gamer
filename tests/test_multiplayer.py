from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.boss import BossPool, boss_max_hp, pair_players
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.multiplayer import FieldResult, FieldSpec, MultiplayerRound
from ark_gamer.simulator.scenario import (
    SimEnemy,
    SimOperator,
    SimScenario,
)
from ark_gamer.simulator.unite import plan_unite, run_unite

ACT3_DATA = (
    Path(__file__).resolve().parents[1]
    / ".external"
    / "Stronghold-Protocol"
    / "data"
    / "versions"
    / "act3autochess-v3_1"
)


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_multiplayer_round_attributes_lp_per_player() -> None:
    round_result = MultiplayerRound(
        ACT3_DATA,
        match_seed=1,
        round_number=1,
        seed=11,
        solo=False,
    ).run(
        [
            FieldSpec("p1", life=28),
            FieldSpec("p2", life=28),
        ]
    )
    assert set(round_result.fields) == {"p1", "p2"}
    assert round_result.composition
    for field in round_result.fields.values():
        assert field.scenario.owner_player_id == field.player_id
        assert all(enemy.owner_player_id == field.player_id for enemy in field.scenario.enemies)
        assert 0 <= field.lp_loss <= 10
        assert field.life_after == max(0, field.life_before - field.lp_loss)
    assert set(round_result.leaks_by_player()) == {"p1", "p2"}


def test_unite_plan_selects_perfect_helpers() -> None:
    def field(player_id: str, leaks: dict[str, int], damage: float) -> FieldResult:
        return FieldResult(
            player_id=player_id,
            half="L",
            life_before=28,
            leaks=leaks,
            leak_damage=sum(leaks.values()),
            lp_loss=sum(leaks.values()),
            life_after=28 - sum(leaks.values()),
            scenario=SimScenario(scenario_id=player_id, operators=[], enemies=[]),
            result=SimpleNamespace(damage_by_type={"phys": damage}),
        )

    plan = plan_unite(
        [
            field("leaker", {"enemy": 2}, 10),
            field("helperA", {}, 500),
            field("helperB", {}, 300),
        ]
    )
    assert plan is not None
    assert plan.leakers == ("leaker",)
    assert plan.helpers == ("helperA", "helperB")


def test_unite_runs_and_attributes_losses_to_leaker() -> None:
    def field(player_id: str, leaks: dict[str, int], life: int) -> FieldResult:
        scenario = SimScenario(
            scenario_id=player_id,
            life=life,
            max_time_s=0.1,
            operators=[],
            enemies=[
                SimEnemy(
                    enemy_id="enemy",
                    hp=10,
                    atk=0,
                    speed=100,
                    count=1,
                    path=[GridPosition(row=0, col=0), GridPosition(row=0, col=1)],
                )
            ],
        )
        return FieldResult(
            player_id=player_id,
            half="L",
            life_before=life,
            leaks=leaks,
            leak_damage=sum(leaks.values()),
            lp_loss=sum(leaks.values()),
            life_after=life - sum(leaks.values()),
            scenario=scenario,
            result=SimpleNamespace(damage_by_type={"phys": 10}),
        )

    round_result = SimpleNamespace(
        fields={
            "leaker": field("leaker", {"enemy": 2}, 10),
            "helper": field("helper", {}, 10),
        },
        perfect_players=("helper",),
        leakers=("leaker",),
    )
    plan = plan_unite(round_result)  # type: ignore[arg-type]
    assert plan is not None
    unite = run_unite(round_result, plan)  # type: ignore[arg-type]
    assert "leaker" in unite.fields
    assert unite.fields["leaker"].lp_loss >= 0


def test_boss_pairing_and_shared_pool() -> None:
    pairs = pair_players(["a", "b", "c"], seed=3)
    assert sorted(player for pair in pairs for player in pair) == ["a", "b", "c"]
    assert len(pairs) == 2
    pool = BossPool("boss", max_hp=100.0, hp=100.0)
    assert pool.add_damage(30, "p1") == 30
    assert pool.add_damage(80, "p2") == 70
    assert pool.dead
    assert pool.damage_by_player == {"p1": 30.0, "p2": 70.0}


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_boss_hp_table_and_part_damage_transfer() -> None:
    data = load_stronghold_data(ACT3_DATA)
    assert boss_max_hp(data, "mode_single_5", "boss_1") > 0
    operator = SimOperator(
        operator_id="op",
        name="op",
        hp=1000,
        atk=100,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        range_tiles=[GridPosition(row=0, col=1), GridPosition(row=0, col=2)],
        damage_type="true",
    )
    part = SimEnemy(
        enemy_id="part",
        hp=500,
        atk=0,
        speed=0,
        count=1,
        part_of="boss",
        damage_transfer_ratio=0.5,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
    )
    boss = SimEnemy(
        enemy_id="boss",
        hp=1000,
        atk=0,
        speed=0,
        count=1,
        rank="BOSS",
        path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)],
    )
    scenario = SimScenario(
        scenario_id="boss-part",
        life=5,
        max_time_s=0.1,
        operators=[operator],
        enemies=[part, boss],
    )
    transfers: list[tuple[str, float]] = []

    def sink(pool_id: str, amount: float, owner: str) -> None:
        transfers.append((pool_id, amount))

    DeterministicBattleSimulator().simulate_scenario(
        scenario,
        seed=1,
        shared_damage_sink=sink,
    )
    assert any(pool_id == "boss" and amount == 50 for pool_id, amount in transfers)
