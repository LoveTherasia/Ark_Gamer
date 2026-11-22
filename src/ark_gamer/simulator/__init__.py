"""Enemy scaling and battle simulation."""

from __future__ import annotations

from .deterministic import DeterministicBattleSimulator
from .enemy_stats import (
    compute_effective_stats,
    effective_stats_as_rows,
    load_enemy_catalog,
    scaling_breakdown,
)
from .engine import BattleSimulator, PlaceholderSimulator
from .evaluation import evaluate_deployment_policy, result_reward
from .reference import NodeReferenceSimulator
from .scenario import SimEnemy, SimOperator, SimScenario
from .stronghold_scenario import (
    build_scenario_from_files,
    build_scenario_from_observation,
    melee_tiles_from_observation,
)
from .wave_scenario import build_wave_scenario

__all__ = [
    "BattleSimulator",
    "DeterministicBattleSimulator",
    "NodeReferenceSimulator",
    "PlaceholderSimulator",
    "SimEnemy",
    "SimOperator",
    "SimScenario",
    "build_scenario_from_files",
    "build_scenario_from_observation",
    "build_wave_scenario",
    "compute_effective_stats",
    "effective_stats_as_rows",
    "evaluate_deployment_policy",
    "load_enemy_catalog",
    "melee_tiles_from_observation",
    "result_reward",
    "scaling_breakdown",
]
