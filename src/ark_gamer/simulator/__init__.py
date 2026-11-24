"""Enemy scaling and battle simulation."""

from __future__ import annotations

from .boss import BossEncounter, BossEncounterResult, BossPool, pair_players
from .deterministic import DeterministicBattleSimulator
from .enemy_generator import (
    GeneratedSpawn,
    GeneratedWave,
    MatchWavesSetup,
    Rng,
    build_generated_wave,
    derive_seed,
    seed_from_battle_id,
    setup_match_waves,
)
from .enemy_stats import (
    compute_effective_stats,
    effective_stats_as_rows,
    load_enemy_catalog,
    scaling_breakdown,
)
from .engine import BattleSimulator, PlaceholderSimulator
from .evaluation import evaluate_deployment_policy, result_reward
from .hooks import HookBus, HookEvent
from .kits import Kit, SkillKit, build_kit, kitted_char_ids
from .multiplayer import FieldResult, FieldSpec, MultiplayerRound, MultiplayerRoundResult
from .professions import ProfessionProfile, profile_for
from .reference import NodeReferenceSimulator
from .scenario import SimEnemy, SimOperator, SimScenario, SimTokenSpawn
from .stronghold_scenario import (
    build_scenario_from_files,
    build_scenario_from_observation,
    melee_tiles_from_observation,
)
from .timing import TICKS_PER_SECOND, frame_seconds, ticks_for_seconds
from .token_spawns import build_token_spawns
from .unite import UnitePlan, UniteResult, plan_unite, run_unite
from .wave_scenario import build_wave_scenario

__all__ = [
    "TICKS_PER_SECOND",
    "BattleSimulator",
    "BossEncounter",
    "BossEncounterResult",
    "BossPool",
    "DeterministicBattleSimulator",
    "FieldResult",
    "FieldSpec",
    "GeneratedSpawn",
    "GeneratedWave",
    "HookBus",
    "HookEvent",
    "Kit",
    "MatchWavesSetup",
    "MultiplayerRound",
    "MultiplayerRoundResult",
    "NodeReferenceSimulator",
    "PlaceholderSimulator",
    "ProfessionProfile",
    "Rng",
    "SimEnemy",
    "SimOperator",
    "SimScenario",
    "SimTokenSpawn",
    "SkillKit",
    "UnitePlan",
    "UniteResult",
    "build_generated_wave",
    "build_kit",
    "build_scenario_from_files",
    "build_scenario_from_observation",
    "build_token_spawns",
    "build_wave_scenario",
    "compute_effective_stats",
    "derive_seed",
    "effective_stats_as_rows",
    "evaluate_deployment_policy",
    "frame_seconds",
    "kitted_char_ids",
    "load_enemy_catalog",
    "melee_tiles_from_observation",
    "pair_players",
    "plan_unite",
    "profile_for",
    "result_reward",
    "run_unite",
    "scaling_breakdown",
    "seed_from_battle_id",
    "setup_match_waves",
    "ticks_for_seconds",
]
