from __future__ import annotations

from pathlib import Path

from ark_gamer.decision.candidates import ScoredAction
from ark_gamer.schemas.action import BuyAction, RefreshAction
from ark_gamer.simulator.enemy_generator import seed_from_battle_id
from ark_gamer.training import ActionTypeBandit, TrainingStep, TrajectoryWriter, read_steps


def test_bandit_reranks_and_updates() -> None:
    buy = ScoredAction(action=BuyAction(slot=0), score=3.0)
    refresh = ScoredAction(action=RefreshAction(), score=3.5)
    bandit = ActionTypeBandit(weights={"buy": 2.0})
    ranked = bandit.rerank([buy, refresh])
    assert ranked[0].action.kind == "buy"

    before = bandit.weights["buy"]
    bandit.update("buy", reward=5.0)
    assert bandit.weights["buy"] > before
    bandit.update("buy", reward=-5.0)
    assert bandit.weights["buy"] < before + 1.0


def test_trajectory_records_match_seed(tmp_path: Path) -> None:
    path = tmp_path / "trajectory.jsonl"
    writer = TrajectoryWriter(path)
    battle_id = "1ksvgob-1.1.1.n:test"
    writer.append(
        TrainingStep(
            episode="e",
            round=1,
            battle_id=battle_id,
            match_seed=seed_from_battle_id(battle_id),
        )
    )
    step = read_steps(path)[0]
    assert step.battle_id == battle_id
    assert step.match_seed == seed_from_battle_id(battle_id)


def test_bandit_save_load(tmp_path: Path) -> None:
    path = tmp_path / "policy.json"
    bandit = ActionTypeBandit(weights={"deploy": 1.5}, baseline=0.5)
    bandit.save(path)
    loaded = ActionTypeBandit.load(path)
    assert loaded.weights == bandit.weights
    assert loaded.baseline == bandit.baseline


def test_trajectory_jsonl_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "trajectory.jsonl"
    writer = TrajectoryWriter(path)
    step = TrainingStep(
        episode="ep1",
        round=1,
        state={"gold": 4},
        action_kinds=["buy", "deploy"],
        reward=-2.0,
        life_before=28,
        life_after=26,
        battle={"killed": 3, "total": 5},
    )
    writer.append(step)
    steps = read_steps(path)
    assert len(steps) == 1
    assert steps[0].reward == -2.0
    assert steps[0].battle["killed"] == 3
