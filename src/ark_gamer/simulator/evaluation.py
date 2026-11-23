"""Counterfactual deployment evaluation on the deterministic simulator.

Each candidate deployment is simulated against the same wave; the planner picks
the highest simulated reward. This is simulation-based credit assignment at the
battle level, not a full-match policy.
"""

from __future__ import annotations

import random
import statistics
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from ..schemas.common import PLAYABLE_DIRECTIONS, GridPosition
from ..schemas.simulation import SimulationResult
from .deterministic import DeterministicBattleSimulator
from .scenario import SimScenario, turn_offset


def result_reward(result: SimulationResult) -> float:
    """Battle reward used by planning/training.

    ``result.warnings`` are diagnostic only (including the operator-lost
    message) and deliberately do not enter the reward or training signal.
    """

    killed = sum(event.count for event in result.kills)
    leaks = sum(event.count for event in result.leaks)
    return killed - leaks - 0.5 * result.hp_lost


def _place_operator(
    scenario: SimScenario,
    position: GridPosition,
    direction: str,
) -> SimScenario:
    operators = []
    for index, operator in enumerate(scenario.operators):
        if index != 0:
            operators.append(operator)
            continue
        range_tiles = [
            GridPosition(
                row=position.row + turn_offset(d_row, d_col, direction)[0],
                col=position.col + turn_offset(d_row, d_col, direction)[1],
            )
            for d_row, d_col in operator.range_offsets
        ]
        operators.append(
            operator.model_copy(
                update={
                    "position": position,
                    "direction": direction,
                    "range_tiles": range_tiles,
                }
            )
        )
    return scenario.model_copy(
        update={
            "operators": operators,
            "scenario_id": f"{scenario.scenario_id}-{position.row},{position.col}-{direction}",
        }
    )


def _jitter_spawns(scenario: SimScenario, seed: int) -> SimScenario:
    rng = random.Random(seed)
    enemies = [
        enemy.model_copy(
            update={
                "spawn_at_s": max(
                    0.0,
                    enemy.spawn_at_s + rng.uniform(-1.5, 1.5),
                )
            }
        )
        for enemy in scenario.enemies
    ]
    return scenario.model_copy(
        update={
            "enemies": enemies,
            "scenario_id": f"{scenario.scenario_id}-seed{seed}",
        }
    )


@dataclass(frozen=True)
class EpisodeOutcome:
    seed: int
    rule_reward: float
    planner_reward: float
    rule_leaks: int
    planner_leaks: int
    rule_hp_lost: int
    planner_hp_lost: int
    rule_position: str
    planner_position: str
    planner_direction: str
    candidate_count: int


def evaluate_deployment_policy(
    base: SimScenario,
    melee_tiles: Iterable[GridPosition],
    *,
    seeds: Iterable[int] = range(1, 31),
) -> dict[str, Any]:
    if not base.operators:
        raise ValueError("deployment evaluation needs at least one operator")
    tiles = list(melee_tiles)
    if not tiles:
        raise ValueError("deployment evaluation needs at least one melee tile")
    directions = [direction.value.upper() for direction in PLAYABLE_DIRECTIONS]
    simulator = DeterministicBattleSimulator()

    base_position = base.operators[0].position
    base_direction = base.operators[0].direction.upper()
    episodes: list[EpisodeOutcome] = []

    for seed in seeds:
        scenario = _jitter_spawns(base, int(seed))
        candidates = [
            (tile, direction, _place_operator(scenario, tile, direction))
            for tile in tiles
            for direction in directions
        ]
        evaluations = [
            (
                tile,
                direction,
                result,
                result_reward(result),
            )
            for tile, direction, candidate in candidates
            for result in [simulator.simulate_scenario(candidate, seed=int(seed))]
        ]
        rule = next(
            (
                item
                for item in evaluations
                if item[0].key() == base_position.key() and item[1] == base_direction
            ),
            evaluations[0],
        )
        best = max(
            evaluations,
            key=lambda item: (
                item[3],
                -sum(event.count for event in item[2].leaks),
                -item[2].hp_lost,
            ),
        )
        rule_leaks = sum(event.count for event in rule[2].leaks)
        planner_leaks = sum(event.count for event in best[2].leaks)
        episodes.append(
            EpisodeOutcome(
                seed=int(seed),
                rule_reward=rule[3],
                planner_reward=best[3],
                rule_leaks=rule_leaks,
                planner_leaks=planner_leaks,
                rule_hp_lost=rule[2].hp_lost,
                planner_hp_lost=best[2].hp_lost,
                rule_position=rule[0].key(),
                planner_position=best[0].key(),
                planner_direction=best[1],
                candidate_count=len(evaluations),
            )
        )

    rule_rewards = [episode.rule_reward for episode in episodes]
    planner_rewards = [episode.planner_reward for episode in episodes]
    improvement = sum(1 for episode in episodes if episode.planner_reward > episode.rule_reward)
    return {
        "episodes": [episode.__dict__ for episode in episodes],
        "summary": {
            "episodes": len(episodes),
            "candidates_per_episode": episodes[0].candidate_count if episodes else 0,
            "rule_mean_reward": statistics.mean(rule_rewards) if rule_rewards else 0,
            "rule_std_reward": statistics.pstdev(rule_rewards) if len(rule_rewards) > 1 else 0,
            "planner_mean_reward": statistics.mean(planner_rewards) if planner_rewards else 0,
            "planner_std_reward": statistics.pstdev(planner_rewards)
            if len(planner_rewards) > 1
            else 0,
            "rule_perfect_rate": sum(
                1 for episode in episodes if episode.rule_leaks == 0 and episode.rule_hp_lost == 0
            )
            / len(episodes),
            "planner_perfect_rate": sum(
                1
                for episode in episodes
                if episode.planner_leaks == 0 and episode.planner_hp_lost == 0
            )
            / len(episodes),
            "planner_improved_rate": improvement / len(episodes),
            "rule_mean_leaks": statistics.mean(episode.rule_leaks for episode in episodes),
            "planner_mean_leaks": statistics.mean(episode.planner_leaks for episode in episodes),
        },
    }
