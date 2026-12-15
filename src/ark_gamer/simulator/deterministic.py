"""Deterministic phase-1 battle engine with data-driven effect support.

Supported now: one or more lanes, timed spawns, ground blocking, target
selection, basic physical/arts/true attacks, operator HP, enemy HP, leaks and
life loss, plus numeric effects parsed from real chess/item/bond/band data:

- talent/equipment/bond/band stat modifiers;
- selected operator skill activation, SP charging, duration, ATK/interval
  modifiers, multi-target attacks and damage-type overrides;
- equipment self-damage such as 源石溶剂.

Still not modeled: exact attack animations/projectiles, enemy skills/talents,
most non-stat bond effects, stuns/fear, and map devices. Results expose
``applied_effects`` and warnings so callers can see what was executed.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable
from dataclasses import dataclass, field

from ..errors import DataValidationError
from ..schemas.common import GridPosition
from ..schemas.simulation import (
    Fidelity,
    KillEvent,
    LeakEvent,
    SimulationOutcome,
    SimulationResult,
    TokenStats,
    UnitStats,
)
from .hooks import HookBus
from .kits import Dot, Kit, OnHitDebuff, OnHitStatus, SkillKit, Talent, build_kit
from .scenario import (
    SimDevice,
    SimEffect,
    SimEnemy,
    SimEnemyDeathZone,
    SimEnemySkill,
    SimOperator,
    SimScenario,
    SimSkill,
    SimTokenSpawn,
    turn_offset,
)
from .timing import frame_seconds

# Official push distance (tiles) per 受力等级 (force - weight).
PUSH_TILES: dict[int, float] = {
    -2: 0.12,
    -1: 0.44,
    0: 1.7,
    1: 2.14,
    2: 2.96,
    3: 3.53,
}
PULL_WEAK_SHARE = 0.35
PULL_CRAWL = 0.03
PULL_ORIGIN = 0.5
PULL_STOP_RADIUS = 0.6708
PUSH_UNBALANCE: dict[int, float] = {-2: 0.2, -1: 0.4, 0: 0.8, 1: 0.9, 2: 32 / 30, 3: 35 / 30}
PULL_UNBALANCE = 1.0
PULL_UNBALANCE_WEAK = 0.5
UNBALANCE_MIN = 0.1
DISPLACE_COLLISION_STUN = 0.5
# Stronghold Protocol caps a round's life loss regardless of how many leaks occur.
MAX_ROUND_LIFE_LOSS = 10
# Upstream plays enemy movement as ``moveSpeed × MOVE_SCALE`` tiles per second
# (Stronghold-Protocol ``server/sim/constants.js``: ``MOVE_SCALE = 0.5``).
ENEMY_MOVE_SCALE = 0.5
# Enemy ranged shots use the upstream "enemy" projectile speed (tiles/s).
ENEMY_PROJECTILE_SPEED = 10.0
# Skills whose blackboard negative stats debuff operators instead of the enemy.
OPERATOR_DEBUFF_SKILLS: frozenset[str] = frozenset(
    {
        "AcidRain",
        "AtkDesWeaken",
        "Bound",
        "FearCage",
        "Roar",
        "SandStorm",
    }
)
# Enemy skills that leave a lingering zone rather than resolving a single hit.
ENEMY_ZONE_SKILLS: frozenset[str] = frozenset({"AcidRain", "Flame"})
OPERATOR_PROJECTILE_SPEEDS: dict[str, float] = {
    "arrow": 14.0,
    "bolt": 11.0,
    "bomb": 8.0,
    "lob": 8.0,
    "orb": 10.0,
    "drone": 16.0,
    "boomerang": 15.0,
}
BOOMERANG_RETURN_SPEED = 3.75
# 注能魂灵法骸 ``summonFireball`` (``max_projectile_count``): every cooldown the
# caster adds one fragment, up to the blackboard cap.  Fragments orbit the
# caster at radius 1 tile / 2 rad/s and are consumed by the first operator
# within 0.4 tiles (upstream ``kitLrmzrd`` in
# ``server/sim/content/enemies/regulation.js``).
ORBIT_FRAGMENT_RADIUS = 1.0
ORBIT_FRAGMENT_ANGULAR_SPEED = 2.0
ORBIT_FRAGMENT_HIT_RADIUS = 0.4
ORBIT_FRAGMENT_ARC = 2.0 * math.pi / 3.0
# Deferred projectile keys from the V3_1_1 audit (kept partial/unsupported):
# - ``projectile_delay_time`` on an operator skill is the lifetime of its
#   lingering ground field (upstream kits read it as ``zone_duration``).  The
#   christ/podego/greyy2/hbound/tinman kits already build that field, so a
#   generic field here would double-apply it; only the boomerang's
#   ``attack@projectile_delay_time`` is executed by this loop.
# - ``projectile_move_speed`` / ``projectile_extend`` / ``projectile_extend_max``
#   describe 引星棘刺's drifting alchemy unit: the unit travels at
#   ``projectile_move_speed`` tiles/s and 心相 extends its duration by
#   ``min(projectile_extend, projectile_extend_max)`` while another operator
#   stands in range.  The loop has no drifting operator zone (the thorn2 kit
#   records the omission).
# - ``talent@max_cast_tile_count`` caps 圣聆初雪's snow spread; snow tiles are
#   not modeled by the sbell2 kit.  ``time_each_tile`` is the BuildBridge
#   cadence and is documented in ``battle_grid`` (bridges are precomputed).
# Equipment ``palsy_prob`` carries no duration in the item blackboard.  Use the
# neural-burst palsy duration the engine already executes (15 s) instead of
# inventing a new number.
EQUIPMENT_PALSY_DURATION = 15.0


@dataclass
class _SkillSnapshot:
    max_hp: float
    defense: float
    res: float
    interval: float
    taunt: int
    block: int
    damage_taken_mult: float
    cell_hp_mult: float = 1.0
    cell_def_mult: float = 1.0
    cell_atk_mult: float = 1.0
    cell_block_applied: int = 0


@dataclass
class _ShieldState:
    amount: float
    hits: int = 0
    types: frozenset[str] = frozenset()
    keep_empty: bool = False
    until: float = -1.0
    duration: float = 0.0
    initial: float = 0.0
    group: str = ""
    seq: int = 0

    def absorbs(self, damage_type: str) -> bool:
        return not self.types or damage_type in self.types

    def expired(self, time_s: float) -> bool:
        return self.until >= 0 and time_s + 1e-9 >= self.until


@dataclass
class _StatusRecord:
    key: str
    until: float
    value: float = 0.0
    stacks: int = 1
    seq: int = 0
    refresh: str = "extend"
    source: object | None = None


@dataclass
class _ElementDot:
    target: object
    element: str
    amount: float
    damage_type: str
    until: float
    next_tick: float
    interval: float
    source: object | None = None


@dataclass
class _DeviceState:
    spec: SimDevice
    hp: float
    alive: bool = True
    next_attack: float = 0.0
    hidden_until: float = -1.0
    portal_used: bool = False
    portal_wait_until: float = -1.0
    # ``turret`` attack cooldown / ``coldWind`` gust / ``sandstorm`` pulse.
    turret_next: float = 0.0
    cold_wind_next: float = -1.0
    sandstorm_next: float = -1.0
    sandstorm_until: float = -1.0


@dataclass
class _OperatorState:
    spec: SimOperator
    hp: float
    max_hp: float
    atk: float
    defense: float
    res: float
    interval: float
    block: int
    sp: float
    block_penalty: int = 0
    taunt: int = 0
    charges: int = 0
    skill: SimSkill | None = None
    kit: Kit | None = None
    skill_kit: SkillKit | None = None
    skill_snapshot: _SkillSnapshot | None = None
    ignored_static_keys: set[str] = field(default_factory=set)
    ammo_remaining: int = 0
    skill_unlimited: bool = False
    next_attack: float = 0.0
    skill_until: float = -1.0
    skill_started_at: float = 0.0
    burst_pending: bool = False
    cast_used: bool = False
    cast_ready_at: float = 0.0
    take_damage_ready: bool = False
    self_damage_per_sec: float = 0.0
    sp_recovery: float = 0.0
    sp_gain_on_damage: float = 0.0
    skill_end_sp_chance: float = 0.0
    skill_end_sp_amount: float = 0.0
    skill_end_sp_power_chance: float = 0.0
    skill_end_sp_power_amount: float = 0.0
    bonus_initial_sp: float = 0.0
    damage_mult: float = 1.0
    damage_taken_mult: float = 1.0
    bond_doc_res: float = 0.0
    static_def_ignore_pct: float = 0.0
    static_res_ignore_pct: float = 0.0
    static_def_ignore_flat: float = 0.0
    static_res_ignore_flat: float = 0.0
    status_resist: float = 0.0
    redeploy_multiplier: float = 1.0
    element_heal_ratio: float = 0.0
    element_heal_scale: float = 1.0
    element_gauge_resist: float = 0.0
    aura_element_heal_ratio: float = 0.0
    aura_element_gauge_resist: float = 0.0
    element_burst_recover_speed: float = 0.0
    element_damage_mult: float = 1.0
    arcane_idle_delay: float = 0.0
    arcane_step_interval: float = 0.0
    arcane_step: float = 0.0
    arcane_max: float = 0.0
    damage_scale_cold: float = 1.0
    damage_scale_freeze: float = 1.0
    dot_damage: float = 0.0
    dot_damage_type: str = "arts"
    dot_until: float = -1.0
    dot_next: float = 0.0
    dot_interval: float = 1.0
    dot_source: _EnemyState | None = None
    hp_regen: float = 0.0
    hp_regen_ratio: float = 0.0
    shield: float = 0.0
    shield_initial: float = 0.0
    shield_until: float = -1.0
    shield_duration: float = 0.0
    shields: list[_ShieldState] = field(default_factory=list)
    damage_reductions: list[tuple[float, frozenset[str], str, int, int]] = field(
        default_factory=list
    )
    statuses: list[_StatusRecord] = field(default_factory=list)
    element_gauges: dict[str, float] = field(default_factory=dict)
    element_burst_until: float = -1.0
    element_burst_element: str = ""
    aura_atk_pct: float = 0.0
    aura_def_pct: float = 0.0
    aura_aspd: float = 0.0
    # Blower device: ATK percentage from the airflow direction, reset each tick.
    device_atk_pct: float = 0.0
    aura_res_flat: float = 0.0
    aura_dr: float = 0.0
    aura_regen_ratio: float = 0.0
    aspd_bonus: float = 0.0
    aspd_bonus_until: float = -1.0
    aspd_debuff: float = 0.0
    aspd_debuff_until: float = -1.0
    # Terrain ``mire`` ASPD layer applied while the operator stands on the
    # tile; recalculated each frame and cleared on leaving.
    terrain_aspd: float = 0.0
    mire_stacks: int = 0
    mire_next: float = -1.0
    mire_active: bool = False
    atk_debuff_mult: float = 1.0
    atk_debuff_until: float = -1.0
    stack_aspd: float = 0.0
    # Generic 坚忍 fallback parsed from talent blackboards (min_attack_speed /
    # min_hp_ratio).  Kit Talent.hp_aspd_* overrides these when present.
    hp_aspd_max: float = 0.0
    hp_aspd_threshold: float = 0.0
    # Equipment ``*_cell`` stats.  HP/DEF scale with the number of currently
    # blocked enemies; ATK/block scale with the deploy layer (1 + redeploys,
    # capped by ``layer_max``).  The applied trackers let a later sync compose
    # with skill/other-aura stat changes instead of overwriting them.
    cell_hp: float = 0.0
    cell_def: float = 0.0
    cell_atk: float = 0.0
    cell_block: int = 0
    cell_layer_max: int = 0
    cell_hp_mult: float = 1.0
    cell_def_mult: float = 1.0
    cell_atk_mult: float = 1.0
    cell_block_applied: int = 0
    cell_syncing: bool = False
    redeploy_count: int = 0
    # Equipment on-hit statuses / skill-start attract.
    equip_cold_prob: float = 0.0
    equip_cold_duration: float = 0.0
    equip_palsy_prob: float = 0.0
    equip_disarm_prob: float = 0.0
    equip_disarm_duration: float = 0.0
    equip_attract_duration: float = 0.0
    equip_attract_radius: float = 0.0
    # Equipment skill-cost scaling and generic bond DoT.
    sp_cost_scale: float = 1.0
    sp_cost_min: float = 0.0
    bond_dot_scale: float = 0.0
    bond_dot_duration: float = 0.0
    # Iberia bond: every hit adds one slow stack (``max_stack_cnt`` cap) and
    # refreshes ``speed_duration``; the shared slow fields drive movement.
    bond_slow_cap: int = 0
    bond_slow_duration: float = 0.0
    bond_slow_move: float = 0.0
    first_damage_targets: set[int] = field(default_factory=set)
    stack_timer: float = 0.0
    stack_count: int = 0
    kill_stack_count: int = 0
    base_atk: float = 0.0
    static_atk_pct: float = 0.0
    static_atk_flat: float = 0.0
    ramp_atk_pct: float = 0.0
    ramp_accum: float = 0.0
    funnel_target_key: int | None = None
    funnel_scale: float = 1.0
    stored_energy: int = 0
    ammo: int = 0
    reload_accum: float = 0.0
    last_attack_at: float = -1.0
    doll_active: bool = False
    doll_until: float = -1.0
    doll_used: bool = False
    summon_ready_done: bool = False
    start_tokens_spawned: bool = False
    token_stacks: int = 1
    token_stack_max: int = 1
    token_stack_interval: float = 0.0
    token_stack_timer: float = 0.0
    token_stack_block: int = 0
    token_fatal_stack_loss: bool = False
    token_split_every: int = 0
    token_split_duration: float = 0.0
    token_steal_atk: float = 0.0
    token_steal_atk_max: float = 0.0
    token_steal_def: float = 0.0
    token_steal_def_max: float = 0.0
    token_is_clone: bool = False
    token_attack_count: int = 0
    token_stolen_atk: float = 0.0
    token_stolen_def: float = 0.0
    counter_ready_at: float = 0.0
    stun_until: float = -1.0
    freeze_until: float = -1.0
    sleep_until: float = -1.0
    fear_until: float = -1.0
    silence_until: float = -1.0
    disarm_until: float = -1.0
    levitate_until: float = -1.0
    slow_until: float = -1.0
    slow_mult: float = 1.0
    cold_until: float = -1.0
    revive_chance: float = 0.0
    revive_used: bool = False
    undying_used: bool = False
    on_kill_atk_count: int = 0
    applied: list[str] = field(default_factory=list)
    blocked: list[_EnemyState] = field(default_factory=list)
    skill_was_active: bool = False


@dataclass
class _ZoneState:
    source: _OperatorState
    row: int
    col: int
    radius: float
    until: float
    next_pulse: float
    interval: float
    scale: float
    damage_type: str
    statuses: tuple[OnHitStatus, ...] = ()
    regen_ratio: float = 0.0


@dataclass
class _EnemyState:
    spec: SimEnemy
    spawn_at: float
    hp: float
    atk: float
    defense: float
    res: float
    speed: float
    interval: float
    max_hp: float
    spawn_announced: bool = False
    rebirth_used: bool = False
    # ``stone.*`` first-knockout statue state.
    stone_used: bool = False
    stone_active: bool = False
    stone_until: float = -1.0
    stone_def_flat: float = 0.0
    stone_res_flat: float = 0.0
    # ``triggerrage.*`` partner-death enrage (persistent once triggered).
    rage_active: bool = False
    rage_atk_pct: float = 0.0
    rage_move_mult: float = 1.0
    # ``refracting.*`` REFLECTION state (RES while unsilenced, max-HP lost on
    # the first silence) and the ``enhance.*`` death-stack counters.
    refraction_res_active: bool = False
    refraction_hp_lost: bool = False
    enhance_stacks: int = 0
    enhance_atk_pct: float = 0.0
    enhance_aspd: float = 0.0
    unblockable_until: float = -1.0
    aura_next: float = 0.0
    progress: float = 0.0
    row: float = 0.0
    col: float = 0.0
    off_path: bool = False
    repath: list[GridPosition] = field(default_factory=list)
    repath_index: int = 0
    repath_failed: bool = False
    unbalance_until: float = -1.0
    channel_until: float = -1.0
    next_attack: float = 0.0
    confined: bool = False
    confinement_count: int = 0
    released_interval: float = 0.0
    hp_regen: float = 0.0
    downed: bool = False
    revive_hits_left: int = 0
    revive_until: float = -1.0
    revive_exhausted: bool = False
    stack_count: int = 0
    stack_next: float = -1.0
    stack_atk_pct: float = 0.0
    charge_stacks: int = 0
    damage_taken_mult: float = 1.0
    shields: list[_ShieldState] = field(default_factory=list)
    damage_reductions: list[tuple[float, frozenset[str], str, int, int]] = field(
        default_factory=list
    )
    statuses: list[_StatusRecord] = field(default_factory=list)
    element_gauges: dict[str, float] = field(default_factory=dict)
    element_burst_until: float = -1.0
    element_burst_element: str = ""
    stun_until: float = -1.0
    freeze_until: float = -1.0
    sleep_until: float = -1.0
    fear_until: float = -1.0
    fear_source_row: float = -1.0
    fear_source_col: float = -1.0
    fear_target_row: float = -1.0
    fear_target_col: float = -1.0
    fear_next_decision: float = 0.0
    attract_until: float = -1.0
    attract_row: float = -1.0
    attract_col: float = -1.0
    hidden_until: float = -1.0
    teleport_index: int = 0
    silence_until: float = -1.0
    disarm_until: float = -1.0
    stealth_until: float = -1.0
    camou_until: float = -1.0
    invulnerable_until: float = -1.0
    groundbind_until: float = -1.0
    palsy_until: float = -1.0
    tremble_until: float = -1.0
    taunt_until: float = -1.0
    fragile_until: float = -1.0
    fragile_scale: float = 0.0
    slow_until: float = -1.0
    slow_mult: float = 1.0
    # Iberia bond slow stack accounting.  ``slow_mult`` / ``slow_until`` stay
    # the single movement-debuff state; these two fields only cap and refresh
    # the stack count that produces that multiplier.
    slow_stacks: int = 0
    slow_stack_until: float = -1.0
    cold_until: float = -1.0
    bind_until: float = -1.0
    levitate_until: float = -1.0
    atk_debuff_mult: float = 1.0
    atk_debuff_until: float = -1.0
    aura_atk_mult: float = 1.0
    # ``defup.def`` aura: flat DEF granted by nearby enemies this frame.
    aura_def_flat: float = 0.0
    # ``traitAbility.base_attack_time`` partner buff already subtracted from
    # ``interval`` so the per-frame sync can restore it without drift.
    partner_interval_applied: float = 0.0
    # ``Passive.*`` unblocked pulse / speed ramp scheduling.
    passive_next: float = -1.0
    speed_ramp_next: float = -1.0
    # ``Mode_*_Passive`` three-form boss state (physical / arts hits, blocked).
    mode_phys_hits: int = 0
    mode_magic_hits: int = 0
    mode_form: str = ""
    mode_forms_applied: set[str] = field(default_factory=set)
    mode_origin_speed: float = 0.0
    # Blower device: movement multiplier from the airflow direction, reset each tick.
    device_speed_mult: float = 1.0
    # Terrain (mire/deepsea) layer: recalculated each frame from the current tile.
    terrain_aspd: float = 0.0
    terrain_move_mult: float = 1.0
    mire_stacks: int = 0
    mire_next: float = -1.0
    mire_active: bool = False
    deepsea_active: bool = False
    deepsea_next: float = -1.0
    def_debuff_flat: float = 0.0
    def_debuff_until: float = -1.0
    # ``def_reduce.*`` accumulation (persistent; survives DEF buff expiry).
    def_decay_stacks: int = 0
    def_decay_flat: float = 0.0
    dot_damage: float = 0.0
    dot_damage_type: str = "arts"
    dot_until: float = -1.0
    dot_next: float = 0.0
    dot_interval: float = 1.0
    dot_source: _OperatorState | None = None
    bond_dot_stacks: int = 0
    arts_fragile_value: float = 0.0
    arts_fragile_until: float = -1.0
    rupture_until: float = -1.0
    rupture_next: float = 0.0
    rupture_interval: float = 2.0 / 30.0
    rupture_per_tile: float = 0.0
    rupture_damage_type: str = "true"
    rupture_last_row: float = 0.0
    rupture_last_col: float = 0.0
    rupture_source: _OperatorState | None = None
    base_atk: float = 0.0
    base_defense: float = 0.0
    base_res: float = 0.0
    base_speed: float = 0.0
    base_interval: float = 1.0
    base_max_hp: float = 0.0
    base_damage_taken_mult: float = 1.0
    def_ignore_flat: float = 0.0
    def_ignore_pct: float = 0.0
    res_ignore_flat: float = 0.0
    res_ignore_pct: float = 0.0
    status_resist: float = 0.0
    element_gauge_resist: float = 0.0
    aura_element_gauge_resist: float = 0.0
    element_damage_mult: float = 1.0
    element_burst_recover_speed: float = 0.0
    first_attack_scale: float = 1.0
    first_attack_used: bool = False
    headshot_scale: float = 1.0
    headshot_used: bool = False
    headshot_disarm: float = 0.0
    headshot_sp: float = 0.0
    bleeding_damage: float = 0.0
    bleeding_duration: float = 0.0
    # ``Bleeding.hp_ratio`` / ``Bleeding.interval``: target max-HP ratio per
    # tick when a duration is present, or the summon record's own HP loss when
    # it has no duration (see ``effects._enemy_bleeding_config``).
    bleeding_max_hp_ratio: float = 0.0
    bleeding_interval: float = 1.0
    bleeding_self_next: float = -1.0
    # ``Attack.attack@*`` / ``Summon.attack@*`` normal-attack configuration.
    normal_volley_times: int = 0
    normal_volley_interval: float = 0.0
    normal_volley_radius: float = 0.0
    normal_shell_delay: float = -1.0
    normal_shell_radius: float = 0.0
    normal_shell_offset_bound: float = 0.0
    normal_chain_targets: int = 0
    normal_chain_jumps: int = 0
    normal_chain_scale: float = 1.0
    normal_chain_radius: float = 0.0
    normal_cold: float = 0.0
    # ``Summon.attack_speed`` / ``Summon.duration`` on-taken-damage debuff.
    taken_aspd_debuff: float = 0.0
    taken_aspd_debuff_duration: float = 0.0
    buff_until: float = -1.0
    buff_atk_pct: float = 0.0
    buff_def_pct: float = 0.0
    buff_attack_speed: float = 0.0
    buff_move_speed: float = 1.0
    buff_damage_resistance: float = 0.0
    skill_sp: list[float] = field(default_factory=list)
    skill_next: list[float] = field(default_factory=list)
    # ``summonFireball`` (注能魂灵法骸): ``(angle, atk_scale)`` orbiting
    # fragments spawned by ``max_projectile_count``.  Each fragment is removed
    # by the first operator it touches.
    orbit_fragments: list[tuple[float, float]] = field(default_factory=list)
    blocked_by: _OperatorState | None = None
    blocked_device: object | None = None
    portal_until: float = -1.0
    portal_row: float = -1.0
    portal_col: float = -1.0
    pending_target: _OperatorState | None = None
    pending_strike_at: float = 0.0
    hold_until: float = -1.0
    cross_shot_at: float = -1.0
    cross_dir_row: int = 0
    cross_dir_col: int = 0
    cross_atk_scale: float = 1.0
    cross_stun: float = 0.0
    bomb_release_at: float = -1.0
    bomb_land_at: float = -1.0
    bomb_done_at: float = -1.0
    bomb_atk: float = 0.0
    bomb_target: _OperatorState | None = None
    bomb_row: int = 0
    bomb_col: int = 0
    bomb_skill_index: int = -1
    seed_target: _OperatorState | None = None
    seed_atk: float = 0.0
    seed_row: float = 0.0
    seed_col: float = 0.0
    deatheye_target: _OperatorState | None = None
    deatheye_until: float = -1.0
    deatheye_next: float = -1.0
    deatheye_skill_index: int = -1
    cannon_until: float = -1.0
    cannon_next: float = -1.0
    cannon_shots: int = 0
    cannon_row: int = 0
    cannon_col: int = 0
    cannon_atk: float = 0.0
    cannon_skill_index: int = -1
    stuncombat_count: int = 0
    stuncombat_every: int = 0
    stuncombat_duration: float = 0.0
    pending_skill_at: float = -1.0
    pending_skill_index: int = -1
    pending_skill_target: _OperatorState | None = None
    delayed_at: float = -1.0
    delayed_targets: list[tuple[_OperatorState, int, int]] = field(default_factory=list)
    delayed_atk: float = 0.0
    delayed_damage_type: str = "arts"
    delayed_cancel_on_stun: bool = False
    rush_until: float = -1.0
    rush_mult: float = 1.0
    # ``M0SpeedUp.*`` (吉兆飞鳞): the first damage taken grants a timed
    # movement multiplier.  The blackboard keys are namespaced talent values,
    # so they are read from ``spec.talents`` (see ``_enemy_talent_values``).
    first_damage_speed_up_used: bool = False
    speed_up_until: float = -1.0
    speed_up_mult: float = 1.0
    chimera_active: bool = False
    chimera_next: float = -1.0
    shield_burst_at: float = -1.0
    shield_burst_atk: float = 0.0
    shield_burst_radius: float = 0.0
    pollute_until: float = -1.0
    pollute_next: float = -1.0
    pollute_row: int = 0
    pollute_col: int = 0
    pollute_low: float = 0.0
    pollute_high: float = 0.0
    # Pending one-shot enemy-skill blasts (DriftSand/C4/CrossBomb/Bomb).
    skill_blasts: list[_EnemyBlast] = field(default_factory=list)
    # ``Bomb`` fires once, on the first damage taken while unblocked.
    bomb_volley_used: bool = False


@dataclass
class _EnemyBlast:
    """A scheduled enemy-skill blast that resolves on its own tile.

    ``cross`` selects the manhattan "plus" shape (DriftSand); otherwise the
    blast is a round radius.  ``radius == 0`` hits only the exact tile.
    """

    at: float
    row: float
    col: float
    radius: float
    atk: float
    damage_type: str
    prefab: str
    cross: bool = False


@dataclass
class _Projectile:
    """A homing enemy shot settled in the projectile phase."""

    source: _EnemyState
    target: _OperatorState
    row: float
    col: float
    speed: float = ENEMY_PROJECTILE_SPEED
    age: float = 0.0
    delay: float = 0.0
    life_time: float = 0.0


@dataclass
class _OperatorProjectile:
    source: _OperatorState
    target: _EnemyState | None
    row: float
    col: float
    speed: float
    attack: float = 0.0
    atk_scale: float = 1.0
    damage_type: str = "phys"
    active: bool = False
    skill_kit: SkillKit | None = None
    talent: Talent | None = None
    returning: bool = False
    return_to: _OperatorState | None = None
    # ``attack@projectile_delay_time``: the boomerang stays at the impact point
    # for this long before it starts flying home.
    return_delay: float = 0.0
    visual: str = "arrow"
    turn_speed: float = 0.0
    dir_row: float = 0.0
    dir_col: float = 0.0
    life_time: float = 0.0
    age: float = 0.0


class _EventSet(set[str]):
    """Deduplicated combat-event set that also preserves first-seen order."""

    def __init__(self) -> None:
        super().__init__()
        self.log: list[str] = []

    def add(self, item: str) -> None:
        if item not in self:
            self.log.append(item)
        super().add(item)


def _damage(
    attack: float,
    defense: float,
    res: float,
    damage_type: str,
    element_res: float = 0.0,
    *,
    def_ignore_flat: float = 0.0,
    def_ignore_pct: float = 0.0,
    res_ignore_flat: float = 0.0,
    res_ignore_pct: float = 0.0,
) -> float:
    if attack <= 0:
        return 0.0
    if damage_type == "true":
        return attack
    if damage_type == "elemental":
        return max(attack * (1.0 - element_res / 100.0), attack * 0.05)
    if damage_type == "arts":
        effective_res = max(0.0, res - res_ignore_flat) * (1.0 - max(0.0, min(1.0, res_ignore_pct)))
        return max(attack * (1.0 - min(100.0, effective_res) / 100.0), attack * 0.05)
    effective_def = max(0.0, defense - def_ignore_flat) * (1.0 - max(0.0, min(1.0, def_ignore_pct)))
    return max(attack - effective_def, attack * 0.05)


def cap_damage(target: _EnemyState, amount: float) -> float:
    """Apply an enemy's per-hit damage cap (0 = uncapped)."""

    cap = target.spec.damage_cap
    return min(amount, cap) if cap > 0 else amount


def apply_hp_loss(target: _EnemyState, amount: float) -> float:
    """Independent HP-loss entry: no damage event, no DEF/RES, no cap."""

    applied = min(max(0.0, amount), max(0.0, target.hp))
    target.hp -= applied
    return applied


def apply_source_less_damage(
    target: _EnemyState,
    attack: float,
    damage_type: str = "true",
    *,
    defense: float = 0.0,
    res: float = 0.0,
    element_res: float = 0.0,
) -> float:
    """Damage with no source/credit; still applies type mitigation and cap."""

    amount = cap_damage(
        target,
        _damage(attack, defense, res, damage_type, element_res),
    )
    applied = min(amount, max(0.0, target.hp))
    target.hp -= applied
    return applied


def _damage_types(types: tuple[str, ...] | list[str] | frozenset[str]) -> frozenset[str]:
    return frozenset(str(item).lower() for item in types if str(item))


def _shields_of(state: _OperatorState | _EnemyState) -> list[_ShieldState]:
    return state.shields


def _grant_shield(
    state: _OperatorState | _EnemyState,
    amount: float,
    *,
    types: tuple[str, ...] | list[str] = (),
    hits: int = 0,
    duration: float = 0.0,
    keep_empty: bool = False,
    group: str = "",
    time_s: float = 0.0,
) -> None:
    """Append one shield layer; older layers are consumed first."""

    if amount <= 0 and hits <= 0:
        return
    state.shields.append(
        _ShieldState(
            amount=max(0.0, amount),
            hits=max(0, hits),
            types=_damage_types(types),
            keep_empty=keep_empty,
            duration=max(0.0, duration),
            until=time_s + duration if duration > 0 else -1.0,
            initial=max(0.0, amount),
            group=group,
            seq=len(state.shields),
        )
    )
    if isinstance(state, _OperatorState):
        _sync_legacy_shield(state)


def _sync_legacy_shield(state: _OperatorState) -> None:
    total = sum(layer.amount for layer in state.shields)
    state.shield = total
    state.shield_initial = max([layer.initial for layer in state.shields], default=0.0)


def _consume_shields(
    state: _OperatorState | _EnemyState,
    amount: float,
    damage_type: str,
    time_s: float,
) -> tuple[float, float, bool]:
    """Consume typed shields oldest-first. Returns (rest, absorbed, fully_absorbed)."""

    if amount <= 0:
        return amount, 0.0, False
    rest = amount
    absorbed = 0.0
    for layer in list(state.shields):
        if rest <= 1e-9:
            break
        if layer.expired(time_s):
            state.shields.remove(layer)
            continue
        if not layer.absorbs(damage_type):
            continue
        if layer.hits > 0:
            layer.hits -= 1
            absorbed += rest
            rest = 0.0
            continue
        if layer.amount <= 1e-9:
            continue
        take = min(layer.amount, rest)
        layer.amount -= take
        rest -= take
        absorbed += take
        if layer.amount <= 1e-9:
            layer.amount = 0.0
    while state.shields:
        layer = state.shields[0]
        if layer.keep_empty or layer.amount > 1e-9 or layer.hits > 0:
            break
        if layer.expired(time_s):
            state.shields.pop(0)
            continue
        if layer.keep_empty:
            break
        state.shields.pop(0)
    if isinstance(state, _OperatorState):
        _sync_legacy_shield(state)
    return rest, absorbed, rest <= 1e-9


def _reduction_share(
    state: _OperatorState | _EnemyState,
    damage_type: str,
    time_s: float,
) -> float:
    """Sum the strongest reduction of each named group (different groups stack)."""

    strongest: dict[str, float] = {}
    for value, types, group, seq, _priority in sorted(
        state.damage_reductions,
        key=lambda entry: (-entry[4], entry[3]),
    ):
        if types and damage_type not in types:
            continue
        name = group or f"anonymous:{seq}"
        strongest[name] = max(strongest.get(name, 0.0), value)
    return min(1.0, sum(strongest.values()))


def _active_status_records(
    state: _OperatorState | _EnemyState,
    key: str,
    time_s: float,
) -> list[_StatusRecord]:
    return [
        record for record in state.statuses if record.key == key and time_s + 1e-9 < record.until
    ]


def _status_until(
    state: _OperatorState | _EnemyState,
    key: str,
    time_s: float,
) -> float:
    return max(
        (record.until for record in _active_status_records(state, key, time_s)),
        default=-1.0,
    )


def _status_value(
    state: _OperatorState | _EnemyState,
    key: str,
    time_s: float,
    default: float = 0.0,
) -> float:
    records = _active_status_records(state, key, time_s)
    return max((record.value for record in records), default=default)


def _set_status_field(
    state: _OperatorState | _EnemyState,
    key: str,
    until: float,
    value: float,
) -> None:
    """Mirror a generic status record into the legacy per-status fields."""

    simple = {
        "stun": "stun_until",
        "freeze": "freeze_until",
        "sleep": "sleep_until",
        "fear": "fear_until",
        "silence": "silence_until",
        "disarm": "disarm_until",
        "levitate": "levitate_until",
        "cold": "cold_until",
        "bind": "bind_until",
        "sluggish": "bind_until",
        "invulnerable": "invulnerable_until",
        "taunt": "taunt_until",
        "groundbind": "groundbind_until",
        "tremble": "tremble_until",
    }
    field_name = simple.get(key)
    if field_name is not None and hasattr(state, field_name):
        setattr(state, field_name, max(getattr(state, field_name), until))
        return
    if key == "slow":
        if until > state.slow_until:
            state.slow_until = until
            state.slow_mult = value if 0 < value <= 1 else 1.0
        else:
            state.slow_mult = min(state.slow_mult, value if 0 < value <= 1 else 1.0)
        return
    if key == "weaken":
        if isinstance(state, _EnemyState):
            if getattr(state, "atk_debuff_until", -1.0) < until:
                state.atk_debuff_mult = min(state.atk_debuff_mult, value)
            else:
                state.atk_debuff_mult = min(state.atk_debuff_mult, value)
            state.atk_debuff_until = max(state.atk_debuff_until, until)
        return
    if key == "fragile":
        if isinstance(state, _EnemyState):
            state.fragile_scale = max(state.fragile_scale, value)
            state.fragile_until = max(state.fragile_until, until)
        return
    if key == "palsy" and isinstance(state, _EnemyState):
        state.palsy_until = max(state.palsy_until, until)
        state.disarm_until = max(state.disarm_until, until)
        return
    if key == "stealth" and isinstance(state, _EnemyState):
        state.stealth_until = max(state.stealth_until, until)
        return
    if key == "camou" and isinstance(state, _EnemyState):
        state.camou_until = max(state.camou_until, until)


def _status_immune(
    target: _OperatorState | _EnemyState,
    key: str,
    requested_refresh: str,
) -> bool:
    if requested_refresh == "force":
        return False
    return key.lower() in {name.lower() for name in target.spec.status_immunities}


def _target_status_resist(
    target: _OperatorState | _EnemyState,
    time_s: float,
) -> float:
    resist = max(target.spec.status_resist, getattr(target, "status_resist", 0.0))
    if isinstance(target, _OperatorState):
        skill = target.skill
        if skill is not None and _skill_is_active(target, time_s):
            resist += skill.status_resist
    return max(0.0, min(1.0, resist))


def _apply_status_record(
    target: _OperatorState | _EnemyState,
    key: str,
    duration: float,
    time_s: float,
    *,
    value: float = 0.0,
    refresh: str = "extend",
    stacks: int = 1,
    max_stacks: int = 1,
    source: object | None = None,
) -> bool:
    """Apply one status using replace/extend/stack/independent/keep/strongest."""

    key = key.lower()
    refresh = (refresh or "extend").lower()
    if duration <= 0:
        return False
    if _status_immune(target, key, refresh):
        return False
    resist = _target_status_resist(target, time_s)
    duration *= 1.0 - resist
    if duration <= 1e-9:
        return False
    same = [record for record in target.statuses if record.key == key]
    active_same = _active_status_records(target, key, time_s)
    if refresh == "keep" and active_same:
        return False
    if refresh == "independent":
        limit = max(1, max_stacks)
        if len(active_same) >= limit:
            oldest = min(active_same, key=lambda record: record.seq)
            oldest.until = time_s - 1e-9
        target.statuses.append(
            _StatusRecord(
                key=key,
                until=time_s + duration,
                value=value,
                stacks=max(1, stacks),
                seq=len(target.statuses),
                refresh=refresh,
                source=source,
            )
        )
    elif refresh == "stack" and active_same:
        record = max(active_same, key=lambda item: item.until)
        record.stacks = min(
            max(record.stacks, max_stacks),
            record.stacks + max(1, stacks),
        )
        record.until = time_s + duration
        record.value = max(record.value, value)
    elif refresh == "strongest":
        for record in list(same):
            if time_s + 1e-9 >= record.until:
                target.statuses.remove(record)
        strongest = max(active_same, key=lambda record: record.value, default=None)
        wait = max(0.0, strongest.until - time_s) if strongest is not None else 0.0
        if strongest is not None and value <= strongest.value + 1e-12:
            # A weaker effect waits until the stronger one ends, then runs for its own duration.
            until = time_s + wait + duration
        else:
            until = time_s + duration
        target.statuses.append(
            _StatusRecord(
                key=key,
                until=until,
                value=value,
                stacks=max(1, stacks),
                seq=len(target.statuses),
                refresh=refresh,
                source=source,
            )
        )
    elif refresh == "replace":
        for record in same:
            target.statuses.remove(record)
        target.statuses.append(
            _StatusRecord(
                key=key,
                until=time_s + duration,
                value=value,
                stacks=max(1, stacks),
                seq=len(target.statuses),
                refresh=refresh,
                source=source,
            )
        )
    elif active_same:
        record = max(active_same, key=lambda item: item.until)
        record.until = max(record.until, time_s + duration)
        record.value = max(record.value, value)
        record.stacks = max(record.stacks, max(1, stacks))
    else:
        target.statuses.append(
            _StatusRecord(
                key=key,
                until=time_s + duration,
                value=value,
                stacks=max(1, stacks),
                seq=len(target.statuses),
                refresh=refresh,
                source=source,
            )
        )
    active = _active_status_records(target, key, time_s)
    until = max((record.until for record in active), default=time_s + duration)
    effective_value = value
    if key in {"slow", "weaken", "fragile"}:
        effective_value = max((record.value for record in active), default=value)
    _set_status_field(target, key, until, effective_value)
    return True


def _expire_statuses(state: _OperatorState | _EnemyState, time_s: float) -> None:
    expired = [record for record in state.statuses if time_s + 1e-9 >= record.until]
    if not expired:
        return
    for record in expired:
        state.statuses.remove(record)
    # Restore each key from the strongest surviving record (a waiting weaker effect resumes here).
    for key in {record.key for record in expired}:
        active = _active_status_records(state, key, time_s)
        if not active:
            continue
        value = max((record.value for record in active), default=0.0)
        until = max(record.until for record in active)
        _set_status_field(state, key, until, value)


def _elemental_scale(
    target: _OperatorState | _EnemyState,
    damage_type: str,
) -> float:
    return target.spec.elemental_taken_mult if damage_type == "elemental" else 1.0


def _attacker_penetration(
    source: _OperatorState | _EnemyState | None,
    *,
    skill_kit: SkillKit | None = None,
    talent: Talent | None = None,
    active: bool = False,
) -> tuple[float, float, float, float]:
    """(def_flat, def_pct, res_flat, res_pct) from the source and its live skill."""

    if source is None:
        return 0.0, 0.0, 0.0, 0.0
    spec = source.spec
    def_flat = spec.def_ignore_flat
    def_pct = spec.def_ignore_pct
    res_flat = spec.res_ignore_flat
    res_pct = spec.res_ignore_pct
    if isinstance(source, _OperatorState):
        def_flat += source.static_def_ignore_flat
        res_flat += source.static_res_ignore_flat
        def_pct += source.static_def_ignore_pct
        res_pct += source.static_res_ignore_pct
        if active:
            skill = source.skill
            if skill is not None:
                def_flat += skill.def_ignore_flat
                def_pct += skill.def_ignore_pct
                res_flat += skill.res_ignore_flat
            if skill_kit is not None:
                def_flat += skill_kit.def_ignore_flat
                res_flat += skill_kit.res_ignore_flat
        if talent is not None:
            res_flat += talent.res_ignore_flat
    elif isinstance(source, _EnemyState):
        def_flat += source.def_ignore_flat
        def_pct += source.def_ignore_pct
        res_flat += source.res_ignore_flat
        res_pct += source.res_ignore_pct
    return def_flat, def_pct, res_flat, res_pct


def find_terrain_path(
    start_row: int,
    start_col: int,
    goal_row: int,
    goal_col: int,
    terrain: list[str],
    flying: bool = False,
) -> list[GridPosition]:
    """Shortest 4-direction path over the static terrain map.

    The path avoids ``#`` for ground units.  An empty terrain map or a flying
    unit only checks the rectangle bounds.  A body standing between tiles (or
    pushed into a wall corner) snaps to the nearest passable cell before the
    search, so displacement can always route back to the track.  Returns an
    empty list when no path exists.
    """

    if not terrain:
        return [GridPosition(row=goal_row, col=goal_col)]
    rows = len(terrain)
    cols = max((len(row) for row in terrain), default=0)

    def passable(row: int, col: int) -> bool:
        if row < 0 or col < 0 or row >= rows or col >= cols:
            return False
        if col >= len(terrain[row]):
            return False
        return True if flying else terrain[row][col] != "#"

    def nearest_passable(row: int, col: int) -> tuple[int, int] | None:
        best: tuple[int, int, int] | None = None
        for candidate_row in range(rows):
            line = terrain[candidate_row]
            for candidate_col in range(len(line)):
                if not passable(candidate_row, candidate_col):
                    continue
                distance = abs(candidate_row - row) + abs(candidate_col - col)
                key = (distance, candidate_row, candidate_col)
                if best is None or key < best:
                    best = key
        return None if best is None else (best[1], best[2])

    if not passable(goal_row, goal_col):
        return []
    if not passable(start_row, start_col):
        nearest = nearest_passable(start_row, start_col)
        if nearest is None:
            return []
        start_row, start_col = nearest
    start = (start_row, start_col)
    goal = (goal_row, goal_col)
    if start == goal:
        return [GridPosition(row=goal_row, col=goal_col)]
    previous: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
    queue = [start]
    head = 0
    while head < len(queue) and goal not in previous:
        row, col = queue[head]
        head += 1
        for next_row, next_col in (
            (row + 1, col),
            (row, col + 1),
            (row - 1, col),
            (row, col - 1),
        ):
            point = (next_row, next_col)
            if point in previous or not passable(next_row, next_col):
                continue
            previous[point] = (row, col)
            queue.append(point)
    if goal not in previous:
        return []
    path: list[GridPosition] = []
    cursor: tuple[int, int] | None = goal
    while cursor is not None:
        path.append(GridPosition(row=cursor[0], col=cursor[1]))
        cursor = previous[cursor]
    path.reverse()
    return path


def _current_tile(enemy: _EnemyState):
    if enemy.off_path:
        return GridPosition(
            row=round(enemy.row),
            col=round(enemy.col),
        )
    index = min(int(enemy.progress), len(enemy.spec.path) - 1)
    return enemy.spec.path[index]


def _enemy_hidden_from_targeting(
    enemy: _EnemyState,
    operator: _OperatorState,
    time_s: float,
    *,
    aoe: bool = False,
) -> bool:
    if enemy.blocked_by is operator:
        return False
    if enemy.spec.untargetable or time_s + 1e-9 < enemy.sleep_until:
        return True
    hidden = time_s + 1e-9 < enemy.stealth_until or time_s + 1e-9 < enemy.hidden_until
    if not aoe:
        hidden = hidden or time_s + 1e-9 < enemy.camou_until
    return hidden


def _enemy_damage_scale(enemy: _EnemyState, time_s: float) -> float:
    if time_s + 1e-9 < enemy.invulnerable_until:
        return 0.0
    if time_s + 1e-9 < enemy.fragile_until:
        return 1.0 + max(0.0, enemy.fragile_scale)
    return 1.0


def _enemy_has_prefab(enemy: _EnemyState, prefab: str) -> bool:
    return any(skill.prefab_key == prefab for skill in enemy.spec.skills)


def _enemy_target_in_range(enemy: _EnemyState, operator: _OperatorState) -> bool:
    if enemy.blocked_by is operator:
        return True
    if enemy.spec.apply_way == "MELEE" or enemy.spec.range_radius <= 0:
        return False
    tile = _current_tile(enemy)
    distance = math.hypot(
        operator.spec.position.row - tile.row,
        operator.spec.position.col - tile.col,
    )
    return distance <= enemy.spec.range_radius + 0.25


def _enemy_target(
    enemy: _EnemyState,
    operators: list[_OperatorState],
) -> _OperatorState | None:
    if enemy.stone_active:
        return None
    if enemy.blocked_by is not None and enemy.blocked_by in operators:
        return enemy.blocked_by
    if enemy.spec.apply_way == "MELEE" or enemy.spec.range_radius <= 0:
        return None
    ground_only = _enemy_has_prefab(enemy, "PollutedRangedAtk")
    candidates = [
        operator
        for operator in operators
        if operator.hp > 0
        and not operator.spec.untargetable
        and not (ground_only and operator.spec.flying)
        and _enemy_target_in_range(enemy, operator)
    ]
    if not candidates:
        return None
    return max(
        candidates,
        key=lambda operator: (
            operator.taunt,
            operator.spec.aggro_seq,
        ),
    )


def _enemy_skill_targets(
    enemy: _EnemyState,
    primary: _OperatorState,
    skill: SimEnemySkill,
    operators: list[_OperatorState],
) -> list[_OperatorState]:
    """Fan one enemy skill out to ``max_targets`` distinct operators.

    The single-target path is unchanged when the cap is 1.  Extra targets use
    normal-attack reach and ordering (a blocker first, then the highest-HP
    operators by aggro).  Area skills already fan out through ``aoe_radius``,
    so they stay on the primary target to avoid double-hitting the same unit.
    """

    limit = max(1, skill.max_targets)
    if skill.batch_max_target > 0:
        limit = min(limit, skill.batch_max_target)
    if limit <= 1 or skill.aoe_radius > 0:
        return [primary]

    def in_reach(ally: _OperatorState) -> bool:
        if _enemy_target_in_range(enemy, ally):
            return True
        return enemy.spec.apply_way != "MELEE" and enemy.spec.range_radius <= 0

    candidates = [
        ally
        for ally in operators
        if ally is not primary and ally.hp > 0 and not ally.spec.untargetable and in_reach(ally)
    ]
    candidates.sort(
        key=lambda ally: (
            0 if enemy.blocked_by is ally else 1,
            -ally.hp,
            ally.spec.aggro_seq,
        )
    )
    targets = [primary]
    seen = {id(primary)}
    for ally in candidates:
        if id(ally) in seen:
            continue
        targets.append(ally)
        seen.add(id(ally))
        if len(targets) >= limit:
            break
    return targets


def _bb_with_layers(effect: SimEffect) -> dict[str, float]:
    """Expand layer-scaled bond fields into engine-friendly keys."""

    bb = dict(effect.bb)
    layers = max(0.0, float(effect.layers))
    # The data spells layer-scaled bond stats as ``<stem>_base`` +
    # ``<stem>_per_stack`` (+ optional ``<stem>_max``).  A few families also
    # prefix the whole stat (``base_max_hp`` / ``base_atk``), so both forms are
    # accepted; only the first matching base spelling is used so aliases never
    # overwrite each other.  ``_per_stack`` alone means "base 0", which is how
    # several bonds (preciShip/raidShip/deputShip/victoriaShip) store a value.
    for target_key, base_keys, stack_key in (
        ("atk", ("base_atk", "atk_base"), "atk_per_stack"),
        ("max_hp", ("base_max_hp", "hp_base"), "max_hp_per_stack"),
        ("def", ("base_def", "def_base"), "def_per_stack"),
        ("attack_speed", ("base_attack_speed", "attack_speed_base"), "attack_speed_per_stack"),
        (
            "damage_scale",
            (
                "base_damage_scale",
                "damage_scale_base",
                "base_ex_damage_scale",
                "ex_damage_scale_base",
            ),
            "damage_scale_per_stack",
        ),
        (
            "magic_resistance",
            ("magic_resistance_base", "magic_res_base"),
            "magic_resistance_per_stack",
        ),
        ("dot_atk_scale", ("dot_atk_scale_base",), "dot_atk_scale_per_stack"),
    ):
        if target_key == "damage_scale":
            stack_key = (
                "ex_damage_scale_per_stack"
                if "ex_damage_scale_per_stack" in bb and "damage_scale_per_stack" not in bb
                else stack_key
            )
        elif target_key == "magic_resistance":
            stack_key = (
                "magic_res_per_stack" if "magic_res_base" in bb else "magic_resistance_per_stack"
            )
        base_key = next((name for name in base_keys if name in bb), None)
        if base_key is not None or stack_key in bb:
            bb[target_key] = (
                float(bb.get(base_key, 0.0) if base_key else 0.0)
                + float(bb.get(stack_key, 0.0)) * layers
            )
    if "damage_one_minus_base" in bb or "damage_one_minus_per_stack" in bb:
        # UruSus upper tier converts part of incoming damage into a 10 s HP
        # drain; the lane engine approximates it as a damage-taken cut.
        value = (
            float(bb.get("damage_one_minus_base", 0.0))
            + float(bb.get("damage_one_minus_per_stack", 0.0)) * layers
        )
        cap = bb.get("damage_one_minus_max")
        if cap is not None:
            value = min(value, float(cap))
        bb["damage_one_minus"] = max(0.0, value)
    return bb


_STATIC_ALIAS_PREFIXES = ("attack@", "skill@")
# Battle-side blackboard prefix of the Iberia bond slow (data/bonds.json).
_IBERIA_SLOW_PREFIX = "act3autochess_bond_eff_iberia[enemy][speed]"


def _static_alias_key(key: str) -> str:
    """Map ``attack@atk`` / ``skill@def`` to the stat the engine consumes."""

    for prefix in _STATIC_ALIAS_PREFIXES:
        if key.startswith(prefix):
            return key[len(prefix) :]
    return key


def _apply_static_effects(state: _OperatorState, effects: list[SimEffect]) -> None:
    """Apply all stat-like numeric blackboard entries before combat starts."""

    atk_pct = 0.0
    atk_flat = 0.0
    hp_mult = 1.0
    hp_flat = 0.0
    def_mult = 1.0
    def_flat = 0.0
    res_mult = 1.0
    res_flat = 0.0
    aspd = 0.0
    interval_pct = 0.0
    block_add = 0
    damage_mult = 1.0
    damage_taken_mult = 1.0
    self_damage = 0.0
    sp_recovery = 0.0
    sp_gain = 0.0
    initial_sp = 0.0
    revive_chance = 0.0
    skill_end_sp_chance = 0.0
    skill_end_sp_amount = 0.0
    skill_end_sp_power_chance = 0.0
    skill_end_sp_power_amount = 0.0
    hp_regen = 0.0
    hp_regen_ratio = 0.0
    taunt = 0
    equip_atk_normal = 0.0
    equip_atk_golden = 0.0
    def_ignore_pct = 0.0
    res_ignore_pct = 0.0
    def_ignore_flat = 0.0
    res_ignore_flat = 0.0
    status_resist = 0.0
    redeploy_multiplier = 1.0
    element_heal_ratio = 0.0
    element_heal_scale = 1.0
    element_gauge_resist = 0.0
    aura_element_gauge_resist = 0.0
    element_burst_recover_speed = 0.0
    element_damage_mult = 1.0
    arcane_idle_delay = 0.0
    arcane_step_interval = 0.0
    arcane_step = 0.0
    arcane_max = 0.0
    damage_scale_cold = 1.0
    damage_scale_freeze = 1.0
    hp_aspd_max = 0.0
    hp_aspd_threshold = 0.0
    cell_hp = 0.0
    cell_def = 0.0
    cell_atk = 0.0
    cell_block = 0
    cell_layer_max = 0
    equip_cold_prob = 0.0
    equip_cold_duration = 0.0
    equip_palsy_prob = 0.0
    equip_disarm_prob = 0.0
    equip_disarm_duration = 0.0
    equip_attract_duration = 0.0
    equip_attract_radius = 0.0
    sp_cost_scale = 1.0
    sp_cost_min = 0.0
    bond_dot_scale = 0.0
    bond_dot_duration = 0.0
    bond_slow_cap = 0
    bond_slow_duration = 0.0
    bond_slow_move = 0.0

    def _pct_or_flat(value: float) -> tuple[float, float]:
        if abs(value) > 5:
            return 0.0, value
        return value, 0.0

    for effect in effects:
        bb = _bb_with_layers(effect)
        applied = False
        # ``min_attack_speed`` / ``min_hp_ratio`` are a pair that describes
        # 坚忍 (HP-conditioned ASPD), not standalone stats.
        talent_hp_aspd = (
            effect.kind == "talent" and "min_attack_speed" in bb and "min_hp_ratio" in bb
        )
        for raw_key, value in bb.items():
            if effect.kind == "talent" and raw_key in state.ignored_static_keys:
                continue
            key = _static_alias_key(raw_key)
            if key != raw_key and key in bb:
                # Plain stat wins over its attack@/skill@ alias (upstream
                # generic getter), so the two are never summed twice.
                continue
            if key == "atk":
                pct, flat = _pct_or_flat(value)
                # negative ATK lines are conditional debuffs, not self stats
                if flat >= 0:
                    atk_flat += flat
                    applied = True
                if pct >= 0:
                    # Official DIRECT_BONUS_STACKING is 'add': every direct ATK%
                    # source (talent, equipment, bond, skill) sums on base ATK.
                    atk_pct += pct
                    applied = True
            elif key == "max_hp":
                pct, flat = _pct_or_flat(value)
                hp_mult *= 1.0 + pct
                hp_flat += flat
                applied = True
            elif key == "def":
                pct, flat = _pct_or_flat(value)
                if flat >= 0:
                    def_flat += flat
                    applied = True
                if pct >= 0:
                    def_mult *= 1.0 + pct
                    applied = True
            elif key == "magic_resistance":
                if abs(value) < 1:
                    res_mult *= max(0.0, 1.0 + value)
                else:
                    res_flat += value
                applied = True
            elif key == "attack_speed":
                aspd += value
                applied = True
            elif key == "min_attack_speed":
                if talent_hp_aspd:
                    candidate = max(0.0, value)
                    if candidate > hp_aspd_max:
                        hp_aspd_max = candidate
                        hp_aspd_threshold = min(
                            1.0,
                            max(0.0, float(bb["min_hp_ratio"])),
                        )
                    applied = True
            elif key == "min_hp_ratio":
                if talent_hp_aspd:
                    applied = True
            elif key == "base_attack_time":
                interval_pct += value
                applied = True
            elif key in {"block_cnt", "block"}:
                block_add += int(value)
                applied = True
            elif key == "taunt_level":
                taunt += int(value)
                applied = True
            elif key == "atk_normal_equip":
                equip_atk_normal += value
                applied = True
            elif key == "atk_golden_equip":
                equip_atk_golden += value
                applied = True
            elif key == "def_ignore_pct":
                def_ignore_pct += value
                applied = True
            elif key == "res_ignore_pct":
                res_ignore_pct += value
                applied = True
            elif key == "def_penetrate_fixed":
                def_ignore_flat += max(0.0, value)
                applied = True
            elif key == "magic_resist_penetrate_fixed":
                res_ignore_flat += max(0.0, value)
                applied = True
            elif key == "def_penetrate":
                if 0.0 < value <= 1.0:
                    def_ignore_pct += value
                    applied = True
            elif key == "one_minus_status_resistance":
                if value < 0:
                    status_resist += -value
                    applied = True
            elif key == "damage_resistance_base":
                if 0.0 < value < 1.0:
                    damage_taken_mult *= max(0.0, 1.0 - value)
                    applied = True
            elif key == "respawn_time":
                if 0.0 < value <= 2.0:
                    redeploy_multiplier *= value
                    applied = True
                elif -1.0 <= value < 0.0:
                    redeploy_multiplier *= max(0.1, 1.0 + value)
                    applied = True
            elif key == "ep_heal_ratio":
                element_heal_ratio += max(0.0, value)
                applied = True
            elif key == "ep_heal_scale":
                if value > 0:
                    element_heal_scale *= value
                    applied = True
            elif key == "ep_damage_resistance":
                if 0.0 < value <= 1.0:
                    if (
                        effect.kind == "talent"
                        and "攻击范围内" in effect.desc
                        and ("友方" in effect.desc or "友军" in effect.desc)
                    ):
                        aura_element_gauge_resist += value * 100.0
                    else:
                        element_gauge_resist += value * 100.0
                    applied = True
            elif key == "ep_break_recover_speed_base":
                element_burst_recover_speed += max(0.0, value)
                applied = True
            elif key == "ep_break_recover_speed_per_stack":
                element_burst_recover_speed += max(0.0, value) * effect.layers
                applied = True
            elif key in {
                "ep_damage_scale",
                "element_atk_scale",
                "element_damage_scale",
                "element_multiplier",
            }:
                if value > 0:
                    element_damage_mult *= value
                    applied = True
            elif key == "arcane_idle_delay":
                arcane_idle_delay += max(0.0, value)
                applied = True
            elif key == "arcane_step_interval":
                arcane_step_interval += max(0.0, value)
                applied = True
            elif key == "arcane_step":
                arcane_step += max(0.0, value)
                applied = True
            elif key == "arcane_max":
                arcane_max = max(arcane_max, max(0.0, value))
                applied = True
            elif key == "damage_scale_cold":
                if value > 0:
                    damage_scale_cold *= value
                    applied = True
            elif key == "damage_scale_freeze":
                if value > 0:
                    damage_scale_freeze *= value
                    applied = True
            elif key == "damage_scale":
                if value > 0:
                    damage_mult *= value
                    applied = True
            elif key == "damage_resistance":
                damage_taken_mult *= max(0.0, 1.0 - value)
                applied = True
            elif key == "damage_one_minus" and effect.kind == "bond":
                damage_taken_mult *= max(0.0, 1.0 - min(1.0, max(0.0, value)))
                applied = True
            elif key == "dot_atk_scale" and effect.kind == "bond":
                if value > 0:
                    bond_dot_scale = max(bond_dot_scale, value)
                    bond_dot_duration = max(
                        bond_dot_duration,
                        max(0.0, float(bb.get("dot_duration", 10.0) or 10.0)),
                    )
                    applied = True
            elif key == f"{_IBERIA_SLOW_PREFIX}.max_stack_cnt" and effect.kind == "bond":
                bond_slow_cap = max(bond_slow_cap, max(0, int(value)))
                applied = True
            elif key == f"{_IBERIA_SLOW_PREFIX}.speed_duration" and effect.kind == "bond":
                bond_slow_duration = max(bond_slow_duration, max(0.0, value))
                applied = True
            elif key == f"{_IBERIA_SLOW_PREFIX}.move_speed" and effect.kind == "bond":
                if value < 0:
                    bond_slow_move = min(bond_slow_move, value)
                applied = True
            elif key == "hp_recovery_per_sec":
                hp_regen += max(0.0, value)
                applied = True
            elif key == "hp_recovery_per_sec_by_max_hp_ratio":
                hp_regen_ratio += max(0.0, value)
                applied = True
            elif key == "hp_cell" and effect.kind == "equipment":
                cell_hp = max(cell_hp, max(0.0, value))
                applied = True
            elif key == "def_cell" and effect.kind == "equipment":
                cell_def = max(cell_def, max(0.0, value))
                applied = True
            elif key == "atk_cell" and effect.kind == "equipment":
                cell_atk = max(cell_atk, max(0.0, value))
                applied = True
            elif key == "block_cnt_cell" and effect.kind == "equipment":
                cell_block += max(0, int(value))
                applied = True
            elif key == "layer_max" and effect.kind == "equipment":
                cell_layer_max = max(cell_layer_max, max(0, int(value)))
                applied = True
            elif key == "cold" and effect.kind == "equipment" and "prob" in bb:
                chance = max(0.0, float(bb["prob"]))
                if chance > equip_cold_prob:
                    equip_cold_prob = chance
                    equip_cold_duration = max(0.0, value)
                applied = True
            elif key == "disarmed_duration" and effect.kind == "equipment":
                chance = max(0.0, float(bb.get("prob", 0.0)))
                if chance > equip_disarm_prob:
                    equip_disarm_prob = chance
                    equip_disarm_duration = max(0.0, value)
                applied = True
            elif key == "palsy_prob" and effect.kind == "equipment":
                equip_palsy_prob = max(equip_palsy_prob, max(0.0, value))
                applied = True
            elif key == "attract_duration" and effect.kind == "equipment":
                equip_attract_duration = max(equip_attract_duration, max(0.0, value))
                equip_attract_radius = max(
                    equip_attract_radius,
                    max(0.0, float(bb.get("range_radius", 1.0) or 1.0)),
                )
                applied = True
            elif key == "sp_cost_scale" and effect.kind == "equipment":
                sp_cost_scale *= max(0.0, value)
                applied = True
            elif key == "sp_cost_min" and effect.kind == "equipment":
                sp_cost_min = max(sp_cost_min, max(0.0, value))
                applied = True
            elif key == "base_prob" and effect.kind == "bond":
                if effect.source_id == "swiftShip":
                    skill_end_sp_chance = (
                        value + float(bb.get("prob_per_stack", 0.0)) * effect.layers
                    )
                elif effect.source_id == "indomShip":
                    revive_chance = value + float(bb.get("prob_per_stack", 0.0)) * effect.layers
                applied = True
            elif key == "normal_sp" and effect.kind == "bond" and effect.source_id == "swiftShip":
                skill_end_sp_amount += max(0.0, value)
                applied = True
            elif key == "power_sp" and effect.kind == "bond" and effect.source_id == "swiftShip":
                skill_end_sp_power_amount += max(0.0, value)
                skill_end_sp_power_chance = max(
                    skill_end_sp_power_chance,
                    float(bb.get("base_prob", 0.0))
                    + float(bb.get("prob_per_stack", 0.0)) * effect.layers,
                )
                applied = True
            elif key == "self_damage_per_sec":
                self_damage += max(0.0, value)
                applied = True
            elif key == "sp_recovery_per_sec":
                sp_recovery += max(0.0, value)
                applied = True
            elif key == "sp":
                if effect.kind == "bond":
                    initial_sp += max(0.0, value)
                else:
                    sp_gain += max(0.0, value)
                applied = True
        if applied:
            state.applied.append(f"{effect.kind}:{effect.name or effect.source_id}")

    if equip_atk_normal or equip_atk_golden:
        equipped = state.spec.equipment
        normal = len(equipped)
        golden = sum(1 for item in equipped if item.source_id.endswith("_b"))
        atk_pct += equip_atk_normal * normal + (equip_atk_normal + equip_atk_golden) * golden
    state.static_atk_pct += atk_pct
    state.static_atk_flat += atk_flat
    # Flat ATK is added before the percentage sum (upstream units.js:
    # (base + atkFlat) * (1 + atkPct)).
    state.atk = (state.base_atk + state.static_atk_flat) * (1.0 + state.static_atk_pct)
    state.static_def_ignore_pct = min(
        1.0,
        max(0.0, state.static_def_ignore_pct + def_ignore_pct),
    )
    state.static_res_ignore_pct = min(
        1.0,
        max(0.0, state.static_res_ignore_pct + res_ignore_pct),
    )
    state.static_def_ignore_flat += max(0.0, def_ignore_flat)
    state.static_res_ignore_flat += max(0.0, res_ignore_flat)
    state.status_resist = min(1.0, max(0.0, state.status_resist + status_resist))
    state.redeploy_multiplier = max(
        0.1,
        state.redeploy_multiplier * redeploy_multiplier,
    )
    state.element_heal_ratio += element_heal_ratio
    state.element_heal_scale *= element_heal_scale
    state.element_gauge_resist = min(
        100.0,
        state.element_gauge_resist + element_gauge_resist,
    )
    state.aura_element_gauge_resist = min(
        100.0,
        state.aura_element_gauge_resist + aura_element_gauge_resist,
    )
    state.element_burst_recover_speed += element_burst_recover_speed
    state.element_damage_mult *= element_damage_mult
    state.arcane_idle_delay += arcane_idle_delay
    state.arcane_step_interval += arcane_step_interval
    state.arcane_step += arcane_step
    state.arcane_max = max(state.arcane_max, arcane_max)
    state.damage_scale_cold *= damage_scale_cold
    state.damage_scale_freeze *= damage_scale_freeze
    new_max_hp = state.max_hp * hp_mult + hp_flat
    if new_max_hp > state.max_hp:
        state.hp += new_max_hp - state.max_hp
    state.max_hp = max(1.0, new_max_hp)
    state.hp = min(state.hp, state.max_hp)
    state.defense = state.defense * def_mult + def_flat
    state.res = max(0.0, min(100.0, state.res * res_mult + res_flat))
    state.interval *= max(0.05, 1.0 + interval_pct)
    if aspd:
        state.interval /= max(0.1, 1.0 + aspd / 100.0)
    state.block = max(0, state.block + block_add)
    state.taunt += taunt
    state.damage_mult *= damage_mult
    state.damage_taken_mult *= max(0.0, damage_taken_mult)
    state.self_damage_per_sec += self_damage
    state.sp_recovery += sp_recovery
    state.sp_gain_on_damage += sp_gain
    state.bonus_initial_sp += initial_sp
    state.revive_chance = max(state.revive_chance, revive_chance)
    state.skill_end_sp_chance = max(state.skill_end_sp_chance, skill_end_sp_chance)
    state.skill_end_sp_amount = max(state.skill_end_sp_amount, skill_end_sp_amount)
    state.skill_end_sp_power_chance = max(
        state.skill_end_sp_power_chance,
        skill_end_sp_power_chance,
    )
    state.skill_end_sp_power_amount = max(
        state.skill_end_sp_power_amount,
        skill_end_sp_power_amount,
    )
    state.hp_regen += hp_regen
    state.hp_regen_ratio += hp_regen_ratio
    if hp_aspd_max > 0:
        # Kit builders may already carry this talent; ``_hp_aspd_bonus``
        # prefers the kit value so the two paths never stack.
        state.hp_aspd_max = max(state.hp_aspd_max, hp_aspd_max)
        state.hp_aspd_threshold = hp_aspd_threshold
    state.cell_hp += cell_hp
    state.cell_def += cell_def
    state.cell_atk += cell_atk
    state.cell_block += cell_block
    state.cell_layer_max = max(state.cell_layer_max, cell_layer_max)
    state.equip_cold_prob = max(state.equip_cold_prob, equip_cold_prob)
    state.equip_cold_duration = max(state.equip_cold_duration, equip_cold_duration)
    state.equip_palsy_prob = max(state.equip_palsy_prob, equip_palsy_prob)
    state.equip_disarm_prob = max(state.equip_disarm_prob, equip_disarm_prob)
    state.equip_disarm_duration = max(state.equip_disarm_duration, equip_disarm_duration)
    state.equip_attract_duration = max(state.equip_attract_duration, equip_attract_duration)
    state.equip_attract_radius = max(state.equip_attract_radius, equip_attract_radius)
    state.sp_cost_scale *= sp_cost_scale
    state.sp_cost_min = max(state.sp_cost_min, sp_cost_min)
    state.bond_dot_scale = max(state.bond_dot_scale, bond_dot_scale)
    state.bond_dot_duration = max(state.bond_dot_duration, bond_dot_duration)
    state.bond_slow_cap = max(state.bond_slow_cap, bond_slow_cap)
    state.bond_slow_duration = max(state.bond_slow_duration, bond_slow_duration)
    state.bond_slow_move = min(state.bond_slow_move, bond_slow_move)
    _sync_cell_stats(state)


def _make_operator_state(spec: SimOperator) -> _OperatorState:
    skill = next((item for item in spec.skills if item.active), None)
    kit = build_kit(spec)
    state = _OperatorState(
        spec=spec,
        hp=spec.hp,
        max_hp=spec.hp,
        atk=spec.atk,
        base_atk=spec.atk,
        defense=spec.defense,
        res=spec.res,
        interval=spec.attack_interval,
        block=spec.block,
        sp=(skill.init_sp if skill else 0.0),
        taunt=spec.taunt,
        skill=skill,
        kit=kit,
        ignored_static_keys=set(kit.ignored_talent_keys) if kit else set(),
        ramp_atk_pct=spec.ramp_init,
        funnel_scale=spec.funnel_init or 1.0,
        sp_recovery=spec.sp_recovery,
        status_resist=spec.status_resist,
        redeploy_multiplier=spec.redeploy_multiplier,
        element_gauge_resist=spec.element_gauge_resist,
    )
    if spec.ramp_max > 0:
        state.block = 0
    state.ammo = spec.ammo_max
    _apply_static_effects(
        state,
        [
            *(
                effect
                for effect in spec.talents
                if not (spec.ignore_trait_static and effect.kind == "trait")
            ),
            *spec.equipment,
            *spec.bonds,
            *spec.band_effects,
        ],
    )
    state.sp += state.bonus_initial_sp
    if kit is not None and kit.talent.on_deploy_shield_ratio > 0:
        amount = state.max_hp * kit.talent.on_deploy_shield_ratio
        _grant_shield(
            state,
            amount,
            duration=frame_seconds(kit.talent.on_deploy_shield_duration),
            time_s=0.0,
        )
        state.applied.append("talent:deploy-shield")
    for shield in spec.shields:
        _grant_shield(
            state,
            shield.amount,
            types=shield.damage_types,
            hits=shield.hits,
            duration=frame_seconds(shield.duration),
            keep_empty=shield.keep_empty,
            group=shield.group,
            time_s=0.0,
        )
    for index, reduction in enumerate(spec.damage_reductions):
        state.damage_reductions.append(
            (
                reduction.value,
                _damage_types(reduction.damage_types),
                reduction.group,
                index,
                reduction.priority,
            )
        )
    if state.skill is not None:
        skill = state.skill
        skill_cost = _operator_skill_cost(state)
        if skill.max_charges > 1 and skill_cost > 0:
            while state.sp + 1e-9 >= skill_cost and state.charges < skill.max_charges:
                state.sp -= skill_cost
                state.charges += 1
        state.sp = min(state.sp, skill_cost)
    state.hp = min(state.hp, state.max_hp)
    return state


def _make_enemy_state(spec: SimEnemy, spawn_at: float) -> _EnemyState:
    atk_mult = 1.0
    hp_mult = 1.0
    def_mult = 1.0
    res_flat = 0.0
    aspd = 0.0
    speed_mult = 1.0
    damage_taken_mult = 1.0
    def_ignore_flat = 0.0
    def_ignore_pct = 0.0
    res_ignore_flat = 0.0
    res_ignore_pct = 0.0
    status_resist = 0.0
    element_gauge_resist = 0.0
    element_damage_mult = 1.0
    element_burst_recover_speed = 0.0
    first_attack_scale = 1.0
    headshot_scale = 1.0
    headshot_disarm = 0.0
    headshot_sp = 0.0
    bleeding_damage = 0.0
    bleeding_duration = 0.0
    bleeding_max_hp_ratio = 0.0
    bleeding_interval = 1.0
    normal_volley_times = 0
    normal_volley_interval = 0.0
    normal_volley_radius = 0.0
    normal_shell_delay = -1.0
    normal_shell_radius = 0.0
    normal_shell_offset_bound = 0.0
    normal_chain_targets = 0
    normal_chain_jumps = 0
    normal_chain_scale = 1.0
    normal_chain_radius = 0.0
    normal_cold = 0.0
    taken_aspd_debuff = 0.0
    taken_aspd_debuff_duration = 0.0
    for effect in spec.talents:
        for key, value in effect.bb.items():
            if key == "atk":
                atk_mult *= 1.0 + value
            elif key == "max_hp":
                hp_mult *= 1.0 + value
            elif key == "def":
                def_mult *= 1.0 + value
            elif key == "magic_resistance":
                res_flat += value
            elif key == "attack_speed":
                aspd += value
            elif key == "move_speed":
                if value > 0:
                    speed_mult *= value
            elif key == "damage_resistance":
                damage_taken_mult *= max(0.0, 1.0 - value)
            elif key == "def_penetrate_fixed":
                def_ignore_flat += max(0.0, value)
            elif key == "magic_resist_penetrate_fixed":
                res_ignore_flat += max(0.0, value)
            elif key == "def_penetrate":
                if 0.0 < value <= 1.0:
                    def_ignore_pct += value
            elif key == "magic_resist_penetrate":
                if 0.0 < value <= 1.0:
                    res_ignore_pct += value
            elif key == "one_minus_status_resistance" and value < 0:
                status_resist += -value
            elif key == "ep_damage_resistance":
                if 0.0 < value <= 1.0:
                    element_gauge_resist += value * 100.0
            elif key == "ep_damage_scale":
                if value > 0:
                    element_damage_mult *= value
            elif key == "ep_break_recover_speed":
                element_burst_recover_speed += max(0.0, value)
            elif key == "first_atk_scale":
                first_attack_scale *= max(0.0, value)
            elif key == "headshot_atk_scale":
                headshot_scale *= max(0.0, value)
            elif key == "headshot_disarmed_duration":
                headshot_disarm += max(0.0, value)
            elif key == "headshot_sp":
                headshot_sp += value
            elif key == "bleeding_damage":
                bleeding_damage += max(0.0, value)
            elif key == "bleeding_duration":
                bleeding_duration = max(bleeding_duration, value)
            elif key == "bleeding_max_hp_ratio":
                bleeding_max_hp_ratio += max(0.0, value)
            elif key == "bleeding_interval":
                bleeding_interval = max(0.05, value)
            elif key == "normal_attack_volley_times":
                normal_volley_times = max(0, int(value))
            elif key == "normal_attack_volley_interval":
                normal_volley_interval = max(0.0, value)
            elif key == "normal_attack_volley_radius":
                normal_volley_radius = max(0.0, value)
            elif key == "normal_attack_shell_delay":
                normal_shell_delay = max(0.0, value)
            elif key == "normal_attack_shell_radius":
                normal_shell_radius = max(0.0, value)
            elif key == "normal_attack_shell_offset_bound":
                normal_shell_offset_bound = max(0.0, value)
            elif key == "normal_attack_chain_targets":
                normal_chain_targets = max(0, int(value))
            elif key == "normal_attack_chain_jumps":
                normal_chain_jumps = max(0, int(value))
            elif key == "normal_attack_chain_scale":
                normal_chain_scale = max(0.0, value)
            elif key == "normal_attack_chain_radius":
                normal_chain_radius = max(0.0, value)
            elif key == "normal_attack_cold":
                normal_cold = max(0.0, value)
            elif key == "taken_attack_speed_debuff":
                taken_aspd_debuff = max(0.0, value)
            elif key == "taken_debuff_duration":
                taken_aspd_debuff_duration = max(0.0, value)
    interval = spec.attack_interval
    if aspd:
        interval /= max(0.1, 1.0 + aspd / 100.0)
    # ``refracting.*`` is active from spawn (the enemy is unsilenced), so the
    # RES and max-HP layers are part of the initial state; the per-tick sync
    # removes them while a silence is active.
    refraction_res = max(0.0, min(100.0, spec.refraction_res))
    refraction_hp_ratio = max(0.0, spec.refraction_hp_ratio)
    max_hp = spec.hp * hp_mult * (1.0 + refraction_hp_ratio)
    confined, confined_interval, released_interval = _enemy_confinement_intervals(
        spec,
        max(0.05, interval),
    )
    state = _EnemyState(
        spec=spec,
        spawn_at=spawn_at,
        hp=max_hp,
        max_hp=max_hp,
        atk=spec.atk * atk_mult,
        defense=spec.defense * def_mult,
        res=min(
            100.0,
            spec.res
            + res_flat
            + (spec.enhance.res_flat if spec.enhance is not None else 0.0)
            + refraction_res,
        ),
        speed=spec.speed * speed_mult,
        interval=confined_interval if confined else released_interval,
        confined=confined,
        released_interval=released_interval,
        channel_until=(
            spawn_at + frame_seconds(spec.channel_duration) if spec.channel_duration > 0 else -1.0
        ),
        stealth_until=(
            spawn_at + frame_seconds(spec.stealth_duration) if spec.stealth_duration > 0 else -1.0
        ),
        camou_until=(
            spawn_at + frame_seconds(spec.camou_duration) if spec.camou_duration > 0 else -1.0
        ),
        aura_next=spawn_at if spec.aura is not None else 0.0,
        passive_next=(
            spawn_at if spec.passive is not None and spec.passive.unblocked_interval > 0 else -1.0
        ),
        speed_ramp_next=(
            spawn_at + spec.passive.speed_interval
            if spec.passive is not None and spec.passive.speed_interval > 0
            else -1.0
        ),
        stack_next=(spawn_at + spec.stack.interval if spec.stack is not None else -1.0),
        damage_taken_mult=max(0.0, damage_taken_mult),
        base_atk=spec.atk * atk_mult,
        base_defense=spec.defense * def_mult,
        base_res=min(100.0, spec.res + res_flat + refraction_res),
        base_speed=spec.speed * speed_mult,
        base_interval=released_interval,
        base_max_hp=max_hp,
        mode_origin_speed=spec.speed * speed_mult,
        refraction_res_active=refraction_res > 0,
        refraction_hp_lost=False,
        base_damage_taken_mult=max(0.0, damage_taken_mult),
        def_ignore_flat=max(0.0, def_ignore_flat),
        def_ignore_pct=min(1.0, max(0.0, def_ignore_pct)),
        res_ignore_flat=max(0.0, res_ignore_flat),
        res_ignore_pct=min(1.0, max(0.0, res_ignore_pct)),
        status_resist=min(1.0, max(0.0, status_resist)),
        element_gauge_resist=min(
            100.0,
            max(0.0, spec.element_gauge_resist + element_gauge_resist),
        ),
        element_damage_mult=max(0.0, element_damage_mult),
        element_burst_recover_speed=max(0.0, element_burst_recover_speed),
        first_attack_scale=max(0.0, first_attack_scale),
        headshot_scale=max(0.0, headshot_scale),
        headshot_disarm=max(0.0, headshot_disarm),
        headshot_sp=headshot_sp,
        bleeding_damage=max(0.0, bleeding_damage),
        bleeding_duration=max(0.0, bleeding_duration),
        bleeding_max_hp_ratio=max(0.0, bleeding_max_hp_ratio),
        bleeding_interval=max(0.05, bleeding_interval),
        normal_volley_times=normal_volley_times,
        normal_volley_interval=normal_volley_interval,
        normal_volley_radius=normal_volley_radius,
        normal_shell_delay=normal_shell_delay,
        normal_shell_radius=normal_shell_radius,
        normal_shell_offset_bound=normal_shell_offset_bound,
        normal_chain_targets=normal_chain_targets,
        normal_chain_jumps=normal_chain_jumps,
        normal_chain_scale=normal_chain_scale,
        normal_chain_radius=normal_chain_radius,
        normal_cold=normal_cold,
        taken_aspd_debuff=taken_aspd_debuff,
        taken_aspd_debuff_duration=taken_aspd_debuff_duration,
        bleeding_self_next=(
            spawn_at + bleeding_interval
            if bleeding_max_hp_ratio > 0 and bleeding_duration <= 0 and bleeding_interval > 0
            else -1.0
        ),
        row=float(spec.path[0].row),
        col=float(spec.path[0].col),
        skill_sp=[float(skill.initial_sp) for skill in spec.skills],
        skill_next=[spawn_at + skill.init_cooldown for skill in spec.skills],
    )
    for skill in spec.skills:
        if skill.prefab_key == "stuncombat":
            state.stuncombat_every = max(1, skill.sp_cost + 1)
            state.stuncombat_duration = skill.stun
    for shield in spec.shields:
        _grant_shield(
            state,
            shield.amount,
            types=shield.damage_types,
            hits=shield.hits,
            duration=frame_seconds(shield.duration),
            keep_empty=shield.keep_empty,
            group=shield.group,
            time_s=spawn_at,
        )
    for index, reduction in enumerate(spec.damage_reductions):
        state.damage_reductions.append(
            (
                reduction.value,
                _damage_types(reduction.damage_types),
                reduction.group,
                index,
                reduction.priority,
            )
        )
    return state


def _expire_enemy_buff(state: _EnemyState, time_s: float) -> None:
    if state.buff_until < 0 or time_s + 1e-9 < state.buff_until:
        return
    state.atk = state.base_atk
    state.defense = state.base_defense
    state.max_hp = state.base_max_hp
    state.speed = state.base_speed
    state.interval = state.base_interval
    state.damage_taken_mult = state.base_damage_taken_mult
    state.buff_until = -1.0
    state.buff_atk_pct = 0.0
    state.buff_def_pct = 0.0
    state.buff_attack_speed = 0.0
    state.buff_move_speed = 1.0
    state.buff_damage_resistance = 0.0


def _apply_enemy_buff(state: _EnemyState, skill: SimEnemySkill, time_s: float) -> bool:
    """Apply only positive self-buffs to the enemy.

    Negative ``atk``/``attack_speed`` blackboard values are hostile debuffs
    aimed at operators (Roar, SandStorm, ...).  They must never be folded into
    the enemy's own stats; unknown negative prefabs are simply skipped.
    """

    atk_pct = max(0.0, skill.atk_pct)
    def_pct = max(0.0, skill.def_pct)
    max_hp_pct = max(0.0, skill.max_hp_pct)
    attack_speed = max(0.0, skill.attack_speed)
    move_speed = skill.move_speed if skill.move_speed > 1.0 else 1.0
    damage_resistance = max(0.0, skill.damage_resistance)
    has_buff = (
        atk_pct != 0
        or def_pct != 0
        or max_hp_pct != 0
        or attack_speed != 0
        or move_speed != 1.0
        or damage_resistance != 0
    )
    if not has_buff:
        return False
    if state.buff_until >= 0:
        _expire_enemy_buff(state, time_s)
    state.buff_until = time_s + frame_seconds(max(0.05, skill.duration or 0.05))
    state.buff_atk_pct = atk_pct
    state.buff_def_pct = def_pct
    state.buff_attack_speed = attack_speed
    state.buff_move_speed = move_speed
    state.buff_damage_resistance = damage_resistance
    state.atk = state.base_atk * (1.0 + atk_pct)
    state.defense = state.base_defense * (1.0 + def_pct)
    state.max_hp = state.base_max_hp * (1.0 + max_hp_pct)
    state.hp = min(state.hp, state.max_hp)
    state.speed = state.base_speed * move_speed
    state.interval = state.base_interval / max(0.1, 1.0 + attack_speed / 100.0)
    state.damage_taken_mult = state.base_damage_taken_mult * max(0.0, 1.0 - damage_resistance)
    return True


def _operator_disabled(state: _OperatorState, time_s: float) -> bool:
    return (
        time_s + 1e-9 < state.stun_until
        or time_s + 1e-9 < state.freeze_until
        or time_s + 1e-9 < state.sleep_until
        or time_s + 1e-9 < state.fear_until
        or time_s + 1e-9 < state.levitate_until
    )


def _operator_can_block(state: _OperatorState, time_s: float) -> bool:
    """Stun and freeze do not free the enemies an operator holds."""

    return not (
        time_s + 1e-9 < state.sleep_until
        or time_s + 1e-9 < state.fear_until
        or time_s + 1e-9 < state.levitate_until
    )


def block_radius(flying: bool, scale: float = 1.0) -> float:
    """Enemy body radius used for blocking (ground 0.7071, air 0.8944)."""

    return (0.8944 if flying else 0.7071) * scale


def _enemy_disabled(state: _EnemyState, time_s: float) -> bool:
    return (
        time_s + 1e-9 < state.stun_until
        or time_s + 1e-9 < state.freeze_until
        or time_s + 1e-9 < state.sleep_until
        or time_s + 1e-9 < state.fear_until
        or time_s + 1e-9 < state.levitate_until
        or time_s + 1e-9 < state.unbalance_until
        or time_s + 1e-9 < state.hidden_until
    )


def _enemy_hard_disabled(state: _EnemyState, time_s: float) -> bool:
    return (
        time_s + 1e-9 < state.stun_until
        or time_s + 1e-9 < state.freeze_until
        or time_s + 1e-9 < state.sleep_until
        or time_s + 1e-9 < state.levitate_until
        or time_s + 1e-9 < state.unbalance_until
        or time_s + 1e-9 < state.hidden_until
    )


def _enemy_keeps_block(state: _EnemyState, time_s: float) -> bool:
    """Whether the enemy can still be blocked while its action is disabled.

    Stun, freeze and unbalance stop movement and attacks but do not free the
    enemy from blocking (SIM.md §1.2; ai.js ``updateEnemy``).  Sleep, fear,
    levitate and ``unblockable`` do.
    """

    if state.spec.unblockable or time_s + 1e-9 < state.unblockable_until:
        return False
    return not (
        time_s + 1e-9 < state.sleep_until
        or time_s + 1e-9 < state.fear_until
        or time_s + 1e-9 < state.levitate_until
        or time_s + 1e-9 < state.attract_until
        or time_s + 1e-9 < state.hidden_until
    )


def _enemy_heading(enemy: _EnemyState) -> tuple[int, int]:
    """Signed 4-direction heading from the current path progress."""

    if enemy.off_path:
        return 0, 0
    path = enemy.spec.path
    if len(path) < 2:
        return 0, 0
    index = min(max(0, int(enemy.progress)), len(path) - 2)
    current = path[index]
    following = path[index + 1]
    return (
        (following.row > current.row) - (following.row < current.row),
        (following.col > current.col) - (following.col < current.col),
    )


def _enemy_talent_values(state: _EnemyState) -> dict[str, float]:
    """Merge numeric namespaced enemy talent keys carried on ``spec.talents``.

    ``effects.enemy_talent_effects`` drops namespaced keys (``M0SpeedUp.*``,
    ``1.projectile_*``, ``epdamage.*``): flattening them there would apply
    conditional buffs unconditionally.  The deterministic runtime reads them
    from the talent effect when a scenario carries the raw blackboard; the
    remaining ingestion gap is tracked per key in the WP report.

    Unsupported here: ``MoveSpeedUp.speed_up_duration`` (salt-cannon release),
    ``M1SpeedUp.*`` (carrying mode) and ``bridge_duration`` (upstream 0.4.2
    leaves bridges out too).
    """

    values: dict[str, float] = {}
    for effect in state.spec.talents:
        for key, value in effect.bb.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                values[str(key)] = float(value)
    return values


def _enemy_move_multiplier(state: _EnemyState, time_s: float) -> float:
    multiplier = 1.0
    if time_s + 1e-9 < state.slow_until:
        multiplier *= max(0.0, state.slow_mult)
    if time_s + 1e-9 < state.rush_until:
        multiplier *= max(0.0, state.rush_mult)
    if time_s + 1e-9 < state.speed_up_until:
        multiplier *= max(0.0, state.speed_up_mult)
    multiplier *= max(0.0, state.device_speed_mult)
    multiplier *= max(0.0, state.terrain_move_mult)
    multiplier *= max(0.0, state.rage_move_mult)
    return multiplier


def _apply_enemy_mode(
    enemy: _EnemyState,
    mode: str,
    time_s: float,
    events: set[str],
) -> bool:
    """Apply one ``Mode_*_Passive`` form, once per form.

    Absolute fields replace the base/current stat; a zero value means the data
    omitted the field and the stat is preserved (``Mode_Youling_Passive`` is
    entirely zero).  ``move_speed`` is a delta on the spawn speed.
    """

    modes = enemy.spec.modes
    if modes is None or mode in enemy.mode_forms_applied:
        return False
    stats = getattr(modes, mode, None)
    if stats is None:
        return False
    enemy.mode_forms_applied.add(mode)
    enemy.mode_form = mode
    if stats.max_hp > 0:
        enemy.max_hp = stats.max_hp
        enemy.base_max_hp = stats.max_hp
        enemy.hp = min(enemy.hp, enemy.max_hp)
    if stats.atk > 0:
        enemy.atk = stats.atk
        enemy.base_atk = stats.atk
    if stats.defense > 0:
        enemy.defense = stats.defense
        enemy.base_defense = stats.defense
    if stats.res > 0:
        enemy.res = min(100.0, stats.res)
        enemy.base_res = min(100.0, stats.res)
    if stats.attack_interval > 0:
        enemy.interval = stats.attack_interval
        enemy.base_interval = stats.attack_interval
    if stats.move_speed != 0:
        enemy.base_speed = max(0.0, enemy.mode_origin_speed + stats.move_speed)
        enemy.speed = enemy.base_speed
    events.add(f"enemy:mode:{mode}")
    return True


def _maybe_switch_enemy_mode(
    enemy: _EnemyState,
    time_s: float,
    events: set[str],
) -> None:
    modes = enemy.spec.modes
    if modes is None:
        return
    if (
        modes.physical is not None
        and modes.phys_hits > 0
        and enemy.mode_phys_hits >= modes.phys_hits
        and _apply_enemy_mode(enemy, "physical", time_s, events)
    ):
        return
    if (
        modes.arts is not None
        and modes.magic_hits > 0
        and enemy.mode_magic_hits >= modes.magic_hits
        and _apply_enemy_mode(enemy, "arts", time_s, events)
    ):
        return
    if modes.blocked is not None and enemy.blocked_by is not None:
        _apply_enemy_mode(enemy, "blocked", time_s, events)


def _record_enemy_mode_hit(
    enemy: _EnemyState,
    damage_type: str,
    time_s: float,
    events: set[str],
) -> None:
    """Count one physical/arts hit and evaluate the mode thresholds."""

    if enemy.spec.modes is None:
        return
    kind = damage_type.lower()
    if kind in {"phys", "physical"}:
        enemy.mode_phys_hits += 1
    elif kind in {"arts", "magic"}:
        enemy.mode_magic_hits += 1
    else:
        return
    _maybe_switch_enemy_mode(enemy, time_s, events)


def _enemy_interval(state: _EnemyState) -> float:
    """Attack interval after the current terrain / enhancement ASPD layers."""

    interval = state.interval
    if state.terrain_aspd:
        interval /= max(0.1, 1.0 + state.terrain_aspd / 100.0)
    if state.enhance_aspd:
        interval /= max(0.1, 1.0 + state.enhance_aspd / 100.0)
    return max(0.05, interval)


def _sync_enemy_refraction(enemy: _EnemyState, time_s: float) -> bool:
    """Toggle the REFLECTION RES / max-HP layers with the silence state.

    Upstream ``refraction()`` applies RES while the owner is not silenced;
    ``Refracting.max_hp`` is dropped permanently the first time a silence
    starts.  Returns whether the max-HP layer was lost this tick.
    """

    res_bonus = max(0.0, enemy.spec.refraction_res)
    silenced = time_s + 1e-9 < enemy.silence_until
    if res_bonus > 0:
        if silenced and enemy.refraction_res_active:
            enemy.res = max(0.0, enemy.res - res_bonus)
            enemy.refraction_res_active = False
        elif not silenced and not enemy.refraction_res_active:
            enemy.res = min(100.0, enemy.res + res_bonus)
            enemy.refraction_res_active = True

    hp_ratio = max(0.0, enemy.spec.refraction_hp_ratio)
    if hp_ratio > 0 and silenced and not enemy.refraction_hp_lost:
        enemy.refraction_hp_lost = True
        enemy.max_hp = max(1.0, enemy.max_hp / (1.0 + hp_ratio))
        enemy.base_max_hp = max(1.0, enemy.base_max_hp / (1.0 + hp_ratio))
        enemy.hp = min(enemy.hp, enemy.max_hp)
        return True
    return False


def _apply_slow(
    state: _OperatorState | _EnemyState,
    time_s: float,
    duration: float,
    mult: float,
) -> None:
    """Apply a slow, keeping the strongest active multiplier."""

    if time_s + 1e-9 >= state.slow_until:
        state.slow_mult = mult
    else:
        state.slow_mult = min(state.slow_mult, mult)
    state.slow_until = max(state.slow_until, time_s + duration)


def _apply_bond_slow(
    target: _EnemyState,
    time_s: float,
    duration: float,
    move_per_stack: float,
    cap: int,
) -> None:
    """Add one Iberia bond slow stack, capped by ``max_stack_cnt``.

    The stack count feeds ``slow_mult`` and the shared ``_apply_slow`` state, so
    the bond never creates a second movement-debuff system.  Each hit also
    refreshes the debuff for ``speed_duration`` seconds; stacks restart from
    zero after the bond's own window lapses.
    """

    if duration <= 0 or cap <= 0 or move_per_stack >= 0:
        return
    if time_s + 1e-9 >= target.slow_stack_until:
        target.slow_stacks = 0
    target.slow_stacks = min(cap, target.slow_stacks + 1)
    target.slow_stack_until = max(target.slow_stack_until, time_s + duration)
    _apply_slow(
        target,
        time_s,
        duration,
        max(0.0, 1.0 + move_per_stack * target.slow_stacks),
    )


def _active_kit(state: _OperatorState, time_s: float) -> SkillKit | None:
    if state.skill_kit is not None and _skill_is_active(state, time_s):
        return state.skill_kit
    return None


def _absorb_shield(state: _OperatorState, damage: float) -> tuple[float, float]:
    if damage <= 0:
        return damage, 0.0
    rest, absorbed, _ = _consume_shields(state, damage, "phys", 0.0)
    return rest, absorbed


def _incoming_injury(
    target: _OperatorState | _EnemyState,
    amount: float,
    damage_type: str,
    time_s: float,
    rng: random.Random,
    events: set[str],
    *,
    skill_kit: SkillKit | None = None,
    talent: Talent | None = None,
    ignore_dodge: bool = False,
) -> tuple[float, float]:
    """Official injury approximation: reductions -> dodge -> block -> oldest shields."""

    if amount <= 0 or target.hp <= 0:
        return 0.0, 0.0
    if isinstance(target, _EnemyState) and target.downed:
        # Downed revive forms use one hit per damage event regardless of the
        # rolled amount; force the hit to be lethal so ``kill`` counts it.
        return target.hp, 0.0
    reduction = _reduction_share(target, damage_type, time_s)
    if reduction > 0:
        amount = max(0.0, amount * (1.0 - reduction))
        events.add("injury:reduction")
    dmg_key = damage_type.lower()
    if not ignore_dodge:
        dodge = 0.0
        if isinstance(target, _OperatorState):
            dodge = target.spec.dodge
            if dmg_key == "phys":
                dodge = max(dodge, target.spec.dodge_phys)
                if talent is not None:
                    dodge = max(dodge, talent.physical_dodge)
                if skill_kit is not None and _skill_is_active(target, time_s):
                    dodge = max(dodge, skill_kit.dodge_phys)
            elif dmg_key == "arts":
                dodge = max(dodge, target.spec.dodge_arts)
        else:
            if dmg_key == "phys":
                dodge = target.spec.dodge_phys
            elif dmg_key == "arts":
                dodge = target.spec.dodge_arts
        if dodge > 0 and rng.random() < min(1.0, dodge):
            events.add(f"dodge:{dmg_key}")
            return 0.0, 0.0
    block_chance = target.spec.block_chance
    if block_chance > 0 and rng.random() < min(1.0, block_chance):
        events.add("injury:block")
        if not target.spec.block_uncancellable:
            return 0.0, 0.0
    rest, absorbed, _fully = _consume_shields(target, amount, damage_type, time_s)
    if absorbed > 0:
        events.add("shield:absorb")
    return rest, absorbed


def _apply_dot(
    target: _EnemyState,
    dot: Dot,
    source: _OperatorState,
    time_s: float,
) -> None:
    if dot.damage <= 0 or dot.duration <= 0:
        return
    target.dot_damage = max(target.dot_damage, dot.damage)
    target.dot_damage_type = dot.damage_type
    target.dot_until = max(target.dot_until, time_s + frame_seconds(dot.duration))
    target.dot_interval = max(0.05, dot.interval)
    if target.dot_next <= 1e-9 or time_s + 1e-9 >= target.dot_next:
        target.dot_next = time_s + target.dot_interval
    target.dot_source = source


def _skill_is_active(state: _OperatorState, time_s: float) -> bool:
    if state.skill is None:
        return False
    if state.burst_pending:
        return True
    if state.ammo_remaining > 0:
        return True
    if state.skill_unlimited:
        return True
    return time_s + 1e-9 < state.skill_until


def _enemy_defense(enemy: _EnemyState, time_s: float) -> float:
    debuff = enemy.def_debuff_flat if time_s + 1e-9 < enemy.def_debuff_until else 0.0
    confined = enemy.spec.confinement
    bonus = confined.defense if confined is not None and enemy.confined else 0.0
    return max(0.0, enemy.defense + debuff + bonus + enemy.def_decay_flat + enemy.aura_def_flat)


def _apply_enemy_damage_decay(enemy: _EnemyState) -> bool:
    """Add one ``def_reduce`` stack per damage instance.

    The data stores the *total* DEF/RES loss at max stacks, so each instance
    applies ``total / max_stacks``.  DEF is accumulated separately because a
    temporary DEF buff restores ``enemy.defense`` from its base on expiry; RES
    has no such restore path and is adjusted in place.
    """

    spec = enemy.spec
    if spec.def_decay_max_stacks <= 0 or enemy.def_decay_stacks >= spec.def_decay_max_stacks:
        return False
    enemy.def_decay_stacks += 1
    enemy.def_decay_flat += spec.def_decay_def / spec.def_decay_max_stacks
    if spec.def_decay_res:
        enemy.res = max(
            0.0,
            min(100.0, enemy.res + spec.def_decay_res / spec.def_decay_max_stacks),
        )
    return True


def _enemy_damage_taken_mult(state: _EnemyState, damage_type: str = "") -> float:
    """Damage-taken multiplier including conditional low-HP DR.

    ``state.damage_taken_mult`` carries the unconditional stat layers and the
    active enemy skill buff; the ``Madness.damage_resistance`` threshold is
    evaluated per hit so it starts applying the moment HP drops below half.
    The reduction only covers physical and arts damage, matching the ability
    text 受到的物理与法术伤害降低.
    """

    multiplier = state.damage_taken_mult
    spec = state.spec
    if (
        damage_type in {"phys", "arts"}
        and spec.low_hp_dr_value > 0
        and spec.low_hp_dr_threshold > 0
        and state.hp <= state.max_hp * spec.low_hp_dr_threshold + 1e-9
    ):
        multiplier *= max(0.0, 1.0 - spec.low_hp_dr_value)
    return multiplier


def _enemy_attack_power(enemy: _EnemyState, time_s: float) -> float:
    mult = enemy.atk_debuff_mult if time_s + 1e-9 < enemy.atk_debuff_until else 1.0
    confined = enemy.spec.confinement
    if confined is not None and confined.attacks > 0 and not enemy.confined:
        mult *= 1.0 + confined.liberty_atk
    spec = enemy.spec
    if (
        spec.low_hp_atk_pct > 0
        and spec.low_hp_atk_threshold > 0
        and enemy.hp <= enemy.max_hp * spec.low_hp_atk_threshold + 1e-9
    ):
        mult *= 1.0 + spec.low_hp_atk_pct
    return (
        enemy.atk
        * max(0.0, mult)
        * max(0.0, 1.0 + enemy.rage_atk_pct)
        * max(0.0, enemy.aura_atk_mult)
        * max(0.0, 1.0 + enemy.stack_atk_pct)
        * max(0.0, 1.0 + enemy.enhance_atk_pct)
        * max(
            0.0,
            1.0
            + (
                enemy.spec.charge.atk_per_stack * enemy.charge_stacks
                if enemy.spec.charge is not None
                else 0.0
            ),
        )
    )


def _enemy_confinement_intervals(
    spec: SimEnemy,
    interval: float,
) -> tuple[bool, float, float]:
    """Return ``(confined, current_interval, released_interval)``."""

    confined = spec.confinement
    released = max(0.05, interval)
    if confined is None or confined.attacks <= 0:
        return False, released, released
    scale = max(0.1, 1.0 + confined.attack_speed / 100.0)
    return True, max(0.05, released / scale), released


def _enemy_arts_fragile_scale(
    target: _EnemyState,
    damage_type: str,
    time_s: float,
) -> float:
    if (
        damage_type == "arts"
        and target.arts_fragile_value > 0
        and time_s + 1e-9 < target.arts_fragile_until
    ):
        return 1.0 + target.arts_fragile_value
    return 1.0


def _stationary_target(target: _EnemyState, time_s: float) -> bool:
    return (
        target.blocked_by is not None
        or time_s + 1e-9 < target.stun_until
        or time_s + 1e-9 < target.freeze_until
        or time_s + 1e-9 < target.bind_until
        or time_s + 1e-9 < target.slow_until
    )


def _splash_cluster_scale(
    talent: Talent | None,
    target: _EnemyState,
    enemies: list[_EnemyState],
    time_s: float,
) -> float:
    if talent is None or talent.splash_cluster_min <= 0 or talent.splash_cluster_scale == 1.0:
        return 1.0
    tile = _current_tile(target)
    count = 0
    for other in enemies:
        if other.hp <= 0 or other.spawn_at > time_s + 1e-9:
            continue
        other_tile = _current_tile(other)
        if (
            math.hypot(other_tile.row - tile.row, other_tile.col - tile.col)
            <= talent.splash_cluster_radius + 1e-9
        ):
            count += 1
    return talent.splash_cluster_scale if count >= talent.splash_cluster_min else 1.0


def _skill_plain_projectile_splash(skill: SimSkill) -> float:
    """Plain ``projectile_range`` as the splash radius of a one-shot hit.

    Several single-hit skills carry the splash only as ``projectile_range``
    (怵然震爆 270 % + 1.5 tiles, 工程学十字星 220 % + 1.5, 必须开辟的通路
    135 % + 1.8).  Field skills use the same key as their ground radius while
    ``projectile_delay_time`` / ``interval`` drive the pulse, and the
    travelling heat wave puts its collider in ``projectile_range`` next to
    ``wave_speed``; those belong to their kits and must not become one blast.
    """

    bb = skill.bb
    if "interval" in bb or "projectile_delay_time" in bb:
        return 0.0
    if "hit_duration" in bb or "remaining_time" in bb or "wave_speed" in bb:
        return 0.0
    if "atk_scale" not in bb and "attack@atk_scale" not in bb:
        return 0.0
    return max(0.0, float(bb.get("projectile_range") or 0.0))


def _apply_status(
    target: _EnemyState,
    status: OnHitStatus,
    time_s: float,
    rng: random.Random,
    events: set[str],
    source: _OperatorState | None = None,
) -> None:
    if status.duration <= 0 or rng.random() >= max(0.0, min(1.0, status.chance)):
        return
    duration = frame_seconds(status.duration)
    key = status.key
    if key in target.spec.status_immunities or (
        target.cannon_until >= 0
        and time_s + 1e-9 < target.cannon_until
        and key in {"stun", "freeze", "cold", "levitate", "sleep"}
    ):
        events.add(f"status:immune:{key}")
        return
    value = status.value
    if key == "slow":
        value = max(0.05, 1.0 - status.value)
    elif key == "weaken":
        value = max(0.0, 1.0 - (status.value or 0.3))
    applied = _apply_status_record(
        target,
        key,
        duration,
        time_s,
        value=value,
        refresh="extend",
        source=source,
    )
    if not applied:
        return
    if key == "fear" and source is not None:
        target.fear_source_row = source.spec.position.row
        target.fear_source_col = source.spec.position.col
        target.fear_next_decision = time_s
    elif key == "attract":
        target.attract_until = max(target.attract_until, time_s + duration)
        if source is not None:
            target.attract_row = source.spec.position.row
            target.attract_col = source.spec.position.col
        else:
            target.attract_row = target.row
            target.attract_col = target.col
    events.add(f"status:{key}")


def _apply_equipment_on_hit(
    source: _OperatorState,
    target: _EnemyState,
    time_s: float,
    rng: random.Random,
    events: set[str],
) -> None:
    """On-hit statuses carried by the wearer's equipment blackboard."""

    if source.equip_cold_prob > 0 and source.equip_cold_duration > 0:
        _apply_status(
            target,
            OnHitStatus(
                key="cold",
                duration=source.equip_cold_duration,
                chance=source.equip_cold_prob,
            ),
            time_s,
            rng,
            events,
            source,
        )
    if source.equip_disarm_prob > 0 and source.equip_disarm_duration > 0:
        _apply_status(
            target,
            OnHitStatus(
                key="disarm",
                duration=source.equip_disarm_duration,
                chance=source.equip_disarm_prob,
            ),
            time_s,
            rng,
            events,
            source,
        )
    if source.equip_palsy_prob > 0:
        _apply_status(
            target,
            OnHitStatus(
                key="palsy",
                duration=EQUIPMENT_PALSY_DURATION,
                chance=source.equip_palsy_prob,
            ),
            time_s,
            rng,
            events,
            source,
        )


def _apply_post_damage_effects(
    source: _OperatorState | None,
    target: _EnemyState,
    applied: float,
    time_s: float,
    rng: random.Random,
    events: set[str],
) -> None:
    """Shared on-hit equipment, bond-slow and bond-DoT hook for operator damage."""

    if applied <= 0 or source is None or target.hp <= 1e-9:
        return
    _apply_equipment_on_hit(source, target, time_s, rng, events)
    if source.bond_slow_move < 0 and source.bond_slow_duration > 0:
        _apply_bond_slow(
            target,
            time_s,
            source.bond_slow_duration,
            source.bond_slow_move,
            source.bond_slow_cap,
        )
        events.add("bond:iberia:slow")
    if source.bond_dot_scale > 0 and source.bond_dot_duration > 0:
        if target.dot_source is source and target.dot_until > time_s + 1e-9:
            target.bond_dot_stacks = min(10, target.bond_dot_stacks + 1)
        else:
            target.bond_dot_stacks = 1
        tick = (
            source.atk
            * source.bond_dot_scale
            * _operator_atk_mult(source, time_s)
            * target.bond_dot_stacks
        )
        _apply_dot(
            target,
            Dot(
                damage=tick,
                duration=source.bond_dot_duration,
                interval=1.0,
                damage_type="arts",
            ),
            source,
            time_s,
        )
        events.add("dot:applied")


def _apply_enemy_debuff(
    target: _EnemyState,
    debuff: OnHitDebuff,
    time_s: float,
    rng: random.Random,
    events: set[str],
) -> None:
    if debuff.duration <= 0 or rng.random() >= max(0.0, min(1.0, debuff.chance)):
        return
    duration = frame_seconds(debuff.duration)
    if debuff.atk_pct < 0:
        target.atk_debuff_mult = min(target.atk_debuff_mult, 1.0 + debuff.atk_pct)
        target.atk_debuff_until = max(target.atk_debuff_until, time_s + duration)
        events.add("debuff:atk")
    if debuff.def_flat < 0:
        target.def_debuff_flat = min(target.def_debuff_flat, debuff.def_flat)
        target.def_debuff_until = max(target.def_debuff_until, time_s + duration)
        events.add("debuff:def")


def _operator_skill_cost(state: _OperatorState) -> float:
    """SP cost after equipment ``sp_cost_scale`` / ``sp_cost_min``."""

    skill = state.skill
    if skill is None:
        return 0.0
    cost = skill.sp_cost
    if cost <= 0:
        return cost
    scale = state.sp_cost_scale
    if abs(scale - 1.0) > 1e-9:
        cost *= max(0.0, scale)
        if state.sp_cost_min > 0:
            cost = max(state.sp_cost_min, cost)
    return max(0.0, cost)


def _gain_sp(state: _OperatorState, amount: float, time_s: float) -> None:
    skill = state.skill
    if skill is None or amount <= 0 or _skill_is_active(state, time_s):
        return
    if state.silence_until > time_s:
        return
    cost = _operator_skill_cost(state)
    if skill.max_charges <= 1:
        state.sp = min(cost, state.sp + amount)
        return
    cost = max(1e-9, cost)
    state.sp += amount
    while state.sp + 1e-9 >= cost and state.charges < skill.max_charges:
        state.sp -= cost
        state.charges += 1
    if state.charges >= skill.max_charges:
        state.sp = min(state.sp, cost)


def _consume_skill(state: _OperatorState) -> None:
    skill = state.skill
    if skill is None:
        return
    cost = _operator_skill_cost(state)
    if skill.max_charges <= 1:
        state.sp = 0.0
        return
    state.charges = max(0, state.charges - 1)
    if state.charges < skill.max_charges:
        state.sp = 0.0
    else:
        state.sp = cost


def _turn_toward(
    dir_row: float,
    dir_col: float,
    target_row: float,
    target_col: float,
    max_turn: float,
) -> tuple[float, float]:
    """Rotate a 2D direction toward another by at most ``max_turn`` radians."""

    current = math.atan2(dir_row, dir_col)
    target = math.atan2(target_row, target_col)
    diff = (target - current + math.pi) % (2.0 * math.pi) - math.pi
    diff = max(-max_turn, min(max_turn, diff))
    angle = current + diff
    return math.sin(angle), math.cos(angle)


def _effective_block(state: _OperatorState) -> int:
    """Block capacity including ``buff_to_blocker`` stacks from held enemies."""

    bonus = sum(max(0, enemy.spec.blocker_block_bonus) for enemy in state.blocked)
    cap = max((enemy.spec.blocker_block_bonus_max for enemy in state.blocked), default=0)
    if cap > 0:
        bonus = min(bonus, cap)
    return max(0, state.block + bonus - state.block_penalty)


def _release_excess_blocked(state: _OperatorState) -> None:
    used = sum(max(1, enemy.spec.block_weight) for enemy in state.blocked)
    while state.blocked and used > max(0, _effective_block(state)):
        enemy = state.blocked.pop()
        used -= max(1, enemy.spec.block_weight)
        enemy.blocked_by = None
    _sync_cell_stats(state)


def _cell_layer_stacks(state: _OperatorState) -> int:
    """Deploy layer for ``atk_cell`` / ``block_cnt_cell`` (1 + redeploys)."""

    stacks = max(1, 1 + state.redeploy_count)
    if state.cell_layer_max > 0:
        stacks = min(stacks, state.cell_layer_max)
    return stacks


def _sync_cell_stats(state: _OperatorState) -> None:
    """Apply ``hp_cell`` / ``def_cell`` / ``atk_cell`` / ``block_cnt_cell``.

    HP/DEF are scaled by the number of enemies currently in ``state.blocked``;
    ATK/block are scaled by the deploy layer.  Ratio-based application keeps
    the bonus composable with skill snapshots, bond temp HP and other auras.
    """

    if state.cell_syncing:
        return
    if not (state.cell_hp or state.cell_def or state.cell_atk or state.cell_block):
        return
    state.cell_syncing = True
    try:
        blocked = len(state.blocked)
        if state.cell_hp:
            target = 1.0 + state.cell_hp * blocked
            if abs(target - state.cell_hp_mult) > 1e-9:
                ratio = target / max(1e-9, state.cell_hp_mult)
                new_max = max(1.0, state.max_hp * ratio)
                if new_max > state.max_hp:
                    state.hp += new_max - state.max_hp
                state.max_hp = new_max
                state.hp = min(state.hp, state.max_hp)
                state.cell_hp_mult = target
        if state.cell_def:
            target = 1.0 + state.cell_def * blocked
            if abs(target - state.cell_def_mult) > 1e-9:
                state.defense = max(
                    0.0,
                    state.defense * (target / max(1e-9, state.cell_def_mult)),
                )
                state.cell_def_mult = target
        stacks = _cell_layer_stacks(state)
        if state.cell_atk:
            target = 1.0 + state.cell_atk * stacks
            if abs(target - state.cell_atk_mult) > 1e-9:
                state.atk = max(0.0, state.atk * (target / max(1e-9, state.cell_atk_mult)))
                state.cell_atk_mult = target
        if state.cell_block:
            target = state.cell_block * stacks
            if target != state.cell_block_applied:
                state.block = max(0, state.block + target - state.cell_block_applied)
                state.cell_block_applied = target
                _release_excess_blocked(state)
    finally:
        state.cell_syncing = False


def _apply_skill_stats(state: _OperatorState, time_s: float) -> None:
    skill = state.skill
    if skill is None or state.skill_snapshot is not None:
        return
    kit = state.skill_kit
    hp_pct = skill.hp_pct + (kit.hp_pct if kit else 0.0)
    hp_flat = skill.hp_flat + (kit.hp_flat if kit else 0.0)
    def_pct = skill.def_pct + (kit.def_pct if kit else 0.0)
    def_flat = skill.def_flat + (kit.def_flat if kit else 0.0)
    res_mul = skill.res_mul * (kit.res_mul if kit else 1.0)
    res_flat = skill.res_flat + (kit.res_flat if kit else 0.0)
    aspd = skill.attack_speed + (kit.aspd if kit else 0.0)
    bat_pct = skill.bat_pct + (kit.bat_pct if kit else 0.0)
    taunt = skill.taunt + (kit.taunt if kit else 0)
    block_set = kit.block_set if kit and kit.block_set is not None else skill.block_set
    damage_resistance = skill.damage_resistance
    snapshot = _SkillSnapshot(
        max_hp=state.max_hp,
        defense=state.defense,
        res=state.res,
        interval=state.interval,
        taunt=state.taunt,
        block=state.block,
        damage_taken_mult=state.damage_taken_mult,
        cell_hp_mult=state.cell_hp_mult,
        cell_def_mult=state.cell_def_mult,
        cell_atk_mult=state.cell_atk_mult,
        cell_block_applied=state.cell_block_applied,
    )
    state.skill_snapshot = snapshot
    if hp_pct or hp_flat:
        new_max = snapshot.max_hp * (1.0 + hp_pct) + hp_flat
        if new_max > snapshot.max_hp:
            state.hp += new_max - snapshot.max_hp
        state.max_hp = max(1.0, new_max)
        state.hp = min(state.hp, state.max_hp)
    if def_pct or def_flat:
        state.defense = max(0.0, snapshot.defense * (1.0 + def_pct) + def_flat)
    if res_mul != 1.0 or res_flat:
        state.res = max(0.0, min(100.0, snapshot.res * res_mul + res_flat))
    if aspd or bat_pct:
        state.interval = max(
            0.05,
            snapshot.interval / max(0.1, 1.0 + aspd / 100.0) * max(0.05, 1.0 + bat_pct),
        )
    if block_set is not None:
        state.block = max(0, block_set)
        _release_excess_blocked(state)
    elif skill.block_delta:
        state.block = max(0, snapshot.block + skill.block_delta)
        _release_excess_blocked(state)
    if damage_resistance:
        state.damage_taken_mult = snapshot.damage_taken_mult * max(0.0, 1.0 - damage_resistance)
    if taunt:
        state.taunt = max(0, snapshot.taunt + taunt)


def _revert_skill_stats(state: _OperatorState) -> None:
    snapshot = state.skill_snapshot
    if snapshot is None:
        return
    state.max_hp = snapshot.max_hp
    state.defense = snapshot.defense
    state.res = snapshot.res
    state.interval = snapshot.interval
    state.block = snapshot.block
    state.damage_taken_mult = snapshot.damage_taken_mult
    state.cell_hp_mult = snapshot.cell_hp_mult
    state.cell_def_mult = snapshot.cell_def_mult
    state.cell_atk_mult = snapshot.cell_atk_mult
    state.cell_block_applied = snapshot.cell_block_applied
    state.hp = min(state.hp, state.max_hp)
    state.skill_snapshot = None
    _sync_cell_stats(state)


def _operator_range(state: _OperatorState, time_s: float) -> list[GridPosition]:
    skill = state.skill
    radius_bonus = 0.0
    if _skill_is_active(state, time_s) and skill is not None:
        if skill.range_grid:
            tiles = [
                GridPosition(
                    row=state.spec.position.row
                    + turn_offset(d_row, d_col, state.spec.direction)[0],
                    col=state.spec.position.col
                    + turn_offset(d_row, d_col, state.spec.direction)[1],
                )
                for d_row, d_col in skill.range_grid
            ]
        else:
            tiles = list(state.spec.range_tiles)
        if skill.range_extend > 0:
            seen = {tile.key() for tile in tiles}
            delta = turn_offset(0, 1, state.spec.direction)
            for distance in range(1, skill.range_extend + 1):
                tile = GridPosition(
                    row=state.spec.position.row + delta[0] * distance,
                    col=state.spec.position.col + delta[1] * distance,
                )
                if tile.key() not in seen:
                    tiles.append(tile)
                    seen.add(tile.key())
        radius_bonus = skill.ability_range_radius
    else:
        tiles = list(state.spec.range_tiles)
        for effect in state.spec.talents:
            if effect.kind == "trait":
                radius_bonus = max(
                    radius_bonus,
                    float(effect.bb.get("attack@ability_range_radius") or 0.0),
                )
    if radius_bonus > 0:
        seen = {tile.key() for tile in tiles}
        span = math.ceil(radius_bonus)
        for d_row in range(-span, span + 1):
            for d_col in range(-span, span + 1):
                if math.hypot(d_row, d_col) > radius_bonus + 1e-9:
                    continue
                row = state.spec.position.row + d_row
                col = state.spec.position.col + d_col
                if row < 0 or col < 0:
                    continue
                tile = GridPosition(row=row, col=col)
                if tile.key() not in seen:
                    tiles.append(tile)
                    seen.add(tile.key())
    return tiles


def _kit_talent(state: _OperatorState) -> Talent | None:
    return state.kit.talent if state.kit is not None else None


def _hp_aspd_bonus(state: _OperatorState) -> float:
    talent = _kit_talent(state)
    if talent is not None and talent.hp_aspd_max > 0:
        max_bonus = talent.hp_aspd_max
        threshold = talent.hp_aspd_threshold
    elif state.hp_aspd_max > 0:
        max_bonus = state.hp_aspd_max
        threshold = state.hp_aspd_threshold
    else:
        return 0.0
    hp_ratio = max(0.0, min(1.0, state.hp / max(1.0, state.max_hp)))
    threshold = min(1.0, max(0.0, threshold))
    # 坚忍 scales linearly from full HP (0) to ``min_hp_ratio`` (max bonus)
    # and clamps below that point.
    progress = min(1.0, max(0.0, (1.0 - hp_ratio) / max(1e-6, 1.0 - threshold)))
    return max_bonus * progress


def _current_interval(state: _OperatorState, time_s: float) -> float:
    interval = state.interval
    aspd_bonus = state.stack_aspd + state.aura_aspd + state.terrain_aspd + _hp_aspd_bonus(state)
    if time_s + 1e-9 < state.aspd_bonus_until and state.aspd_bonus > 0:
        aspd_bonus += state.aspd_bonus
    if time_s + 1e-9 < state.aspd_debuff_until and state.aspd_debuff > 0:
        aspd_bonus -= state.aspd_debuff
    if aspd_bonus != 0:
        interval /= max(0.1, 1.0 + aspd_bonus / 100.0)
    return max(0.05, interval)


def _operator_defense(state: _OperatorState, time_s: float) -> float:
    guard = 0.0
    if state.spec.guard_def_pct > 0 and not _skill_is_active(state, time_s):
        guard = state.spec.guard_def_pct
    return state.defense * (1.0 + guard + state.aura_def_pct)


def _operator_atk_mult(state: _OperatorState, time_s: float) -> float:
    """Outgoing-damage multiplier from hostile ATK weaken effects."""

    if time_s + 1e-9 < state.atk_debuff_until:
        return max(0.0, state.atk_debuff_mult)
    return 1.0


def _operator_damage_taken_mult(state: _OperatorState) -> float:
    multiplier = state.damage_taken_mult * max(0.0, 1.0 - state.aura_dr)
    talent = _kit_talent(state)
    if talent is None:
        return multiplier
    hp_ratio = max(0.0, min(1.0, state.hp / max(1.0, state.max_hp)))
    if talent.dr_below_value > 0 and hp_ratio < talent.dr_below_ratio:
        multiplier *= max(0.0, 1.0 - talent.dr_below_value)
    if talent.dr_above_value > 0 and hp_ratio > talent.dr_above_ratio:
        multiplier *= max(0.0, 1.0 - talent.dr_above_value)
    return multiplier


def _operator_res(state: _OperatorState, time_s: float) -> float:
    guard = 0.0
    if state.spec.guard_res_flat > 0 and not _skill_is_active(state, time_s):
        guard = state.spec.guard_res_flat
    burn_down = _status_value(state, "burn_res_down", time_s)
    return max(0.0, min(100.0, state.res + guard + state.aura_res_flat - burn_down))


def _target_damage_scale(
    source: _OperatorState,
    target: _EnemyState,
    time_s: float,
) -> float:
    scale = 1.0
    if time_s + 1e-9 < target.cold_until:
        scale *= source.damage_scale_cold
    if time_s + 1e-9 < target.freeze_until:
        scale *= source.damage_scale_freeze
    if source.spec.ranged_scale != 1.0 and target.blocked_by is not source:
        scale *= source.spec.ranged_scale
    if source.spec.unblocked_scale != 1.0 and target.blocked_by is None:
        scale *= source.spec.unblocked_scale
    if source.spec.front_scale != 1.0 and source.spec.front_offsets:
        tile = _current_tile(target)
        offsets = {
            turn_offset(d_row, d_col, source.spec.direction)
            for d_row, d_col in source.spec.front_offsets
        }
        if (
            tile.row - source.spec.position.row,
            tile.col - source.spec.position.col,
        ) in offsets:
            scale *= source.spec.front_scale
    talent = _kit_talent(source)
    if talent is not None and talent.atk_scale_low_hp != 1.0:
        target_ratio = target.hp / max(1.0, target.max_hp)
        source_ratio = source.hp / max(1.0, source.max_hp)
        if target_ratio < source_ratio:
            scale *= talent.atk_scale_low_hp
    if talent is not None and talent.atk_scale_vs_blocked != 1.0 and target.blocked_by is source:
        scale *= talent.atk_scale_vs_blocked
    return scale


def _skill_needs_target(skill: SimSkill) -> bool:
    """Whether activating the skill needs a concrete enemy to lock on.

    Pure self-buffs (ATK / DEF / block and similar) can be activated after taking
    damage even with no enemy around. Skills that resolve an attack (damage
    override, extra targets, on-hit statuses, elements) cannot.
    """

    if skill.damage_type is not None or skill.max_targets > 1 or skill.hit_times > 1:
        return True
    if skill.element_damage > 0 or skill.element_gauge_ratio > 0:
        return True
    return any(str(key).startswith("attack@") for key in skill.bb)


def _skill_range_keys(
    state: _OperatorState,
    skill: SimSkill,
    time_s: float,
) -> set[str]:
    """Absolute tile keys of the skill's release range (attack range fallback)."""

    offsets = skill.range_grid
    if offsets:
        return {
            f"{state.spec.position.row + turn_offset(dr, dc, state.spec.direction)[0]},"
            f"{state.spec.position.col + turn_offset(dr, dc, state.spec.direction)[1]}"
            for dr, dc in offsets
        }
    return {tile.key() for tile in _operator_range(state, time_s)}


def _enemy_available(
    state: _OperatorState,
    time_s: float,
    keys: set[str] | None,
    enemies: list[_EnemyState],
) -> bool:
    return any(
        enemy.spawn_at <= time_s + 1e-9
        and enemy.hp > 0
        and not _enemy_hidden_from_targeting(enemy, state, time_s)
        and (keys is None or _current_tile(enemy).key() in keys)
        for enemy in enemies
    )


def _expire_enemy_debuffs(enemy: _EnemyState, time_s: float) -> None:
    if enemy.atk_debuff_until >= 0 and time_s + 1e-9 >= enemy.atk_debuff_until:
        enemy.atk_debuff_mult = 1.0
        enemy.atk_debuff_until = -1.0
    if enemy.def_debuff_until >= 0 and time_s + 1e-9 >= enemy.def_debuff_until:
        enemy.def_debuff_flat = 0.0
        enemy.def_debuff_until = -1.0


def _try_activate_skill(
    state: _OperatorState,
    time_s: float,
    *,
    auto: bool,
    enemies: list[_EnemyState] | None = None,
    operators: list[_OperatorState] | None = None,
    bus: HookBus | None = None,
    on_start: Callable[[_OperatorState, SimSkill, SkillKit | None], None] | None = None,
) -> None:
    skill = state.skill
    if skill is None:
        return
    manual = skill.skill_type.upper() == "MANUAL"
    if auto and manual and time_s + 1e-9 < state.cast_ready_at:
        return
    if state.doll_active and state.spec.doll_no_attack:
        return
    if time_s + 1e-9 < state.silence_until:
        return
    if skill.sp_type == "ON_DEPLOY":
        if state.cast_used or time_s > 1e-9:
            return
    elif skill.cast_at_s is not None:
        if state.cast_used or time_s + 1e-9 < skill.cast_at_s or _skill_is_active(state, time_s):
            return
    elif auto:
        if _skill_is_active(state, time_s):
            return
        if skill.max_charges > 1 and state.charges <= 0:
            return
        if skill.max_charges <= 1 and state.sp + 1e-9 < _operator_skill_cost(state):
            return
        rule = (skill.trigger or "DEFAULT").upper()
        passive_kind = (skill.runtime_kind or "").lower() in {"passive", "toggle"}
        if not passive_kind:
            if rule == "TAKE_DAMAGE":
                if not state.take_damage_ready:
                    return
                # A targeted skill cannot fire from damage alone once the enemy is
                # gone (e.g. a hazard hit); it still needs a target in its range.
                if _skill_needs_target(skill) and (
                    enemies is None
                    or not _enemy_available(
                        state,
                        time_s,
                        _skill_range_keys(state, skill, time_s),
                        enemies,
                    )
                ):
                    return
            elif rule in {"SKILL_RANGE", "CUSTOM_RANGE"}:
                if enemies is not None and not _enemy_available(
                    state,
                    time_s,
                    _skill_range_keys(state, skill, time_s),
                    enemies,
                ):
                    return
            elif rule == "GDGLOW_SKILL_2":
                if enemies is not None and not _enemy_available(state, time_s, None, enemies):
                    return
            elif rule == "SP_FULL":
                pass
            elif rule in {"DEFAULT", "SEARCH", "ACTIVE_RANGE"} and enemies is not None:
                attack_keys = {tile.key() for tile in _operator_range(state, time_s)}
                has_enemy = any(
                    enemy.spawn_at <= time_s + 1e-9
                    and (enemy.blocked_by is state or _current_tile(enemy).key() in attack_keys)
                    for enemy in enemies
                )
                if not has_enemy and operators is not None and state.spec.heal_mode:
                    has_enemy = any(
                        ally is not state and ally.hp > 0 and ally.hp < ally.max_hp
                        for ally in operators
                    )
                if not has_enemy:
                    return
    else:
        return

    state.cast_used = True
    if manual:
        state.cast_ready_at = time_s + 3.0
    state.take_damage_ready = False
    state.skill_started_at = time_s
    _consume_skill(state)
    state.skill_kit = state.kit.skills.get(skill.skill_id) if state.kit else None
    kit = state.skill_kit
    kind = (kit.runtime_kind if kit and kit.runtime_kind else skill.runtime_kind) or "duration"
    duration = kit.duration if kit is not None and kit.duration is not None else skill.duration
    state.applied.append(f"skill:{skill.name or skill.skill_id}")
    if kind == "ammo":
        state.ammo_remaining = max(
            1,
            (kit.ammo if kit and kit.ammo > 0 else 0) or skill.ammo or 1,
        )
        state.skill_until = -1.0
        state.skill_unlimited = False
        state.burst_pending = False
    elif kind in {"toggle", "passive"}:
        state.skill_unlimited = True
        state.skill_until = -1.0
        state.burst_pending = False
    elif kind == "instant":
        state.burst_pending = True
        state.skill_until = -1.0
    elif duration > 0:
        state.skill_until = time_s + frame_seconds(duration)
        state.burst_pending = False
    else:
        state.burst_pending = True
        state.skill_until = -1.0
    _apply_skill_stats(state, time_s)
    if state.spec.ramp_max > 0:
        state.block = max(0, state.spec.block)
    if kit is not None and kit.shield_ratio > 0 and duration > 0:
        amount = state.max_hp * kit.shield_ratio
        _grant_shield(
            state,
            amount,
            duration=frame_seconds(kit.shield_duration or duration),
            time_s=time_s,
        )
        state.applied.append("kit:shield")
    if kit is not None and kit.instant_heal_ratio > 0:
        state.hp = min(state.max_hp, state.hp + state.max_hp * kit.instant_heal_ratio)
        state.applied.append("kit:instant-heal")
    if kit is not None and kit.self_damage_ratio > 0:
        loss = state.max_hp * kit.self_damage_ratio
        state.hp = max(1.0, state.hp - loss)
        state.applied.append("kit:self-damage")
    # Generic blackboard effects shared by every operator: kits above win when
    # they declare the same field explicitly.
    if (kit is None or kit.shield_ratio <= 0) and skill.shield_ratio > 0:
        _grant_shield(
            state,
            state.max_hp * skill.shield_ratio,
            duration=frame_seconds(skill.shield_duration or duration),
            time_s=time_s,
        )
        state.applied.append("skill:shield")
    if (kit is None or kit.instant_heal_ratio <= 0) and skill.self_heal_ratio > 0:
        state.hp = min(state.max_hp, state.hp + state.max_hp * skill.self_heal_ratio)
        state.applied.append("skill:instant-heal")
    if (kit is None or kit.self_damage_ratio <= 0) and skill.self_damage_ratio > 0:
        state.hp = max(1.0, state.hp - state.max_hp * skill.self_damage_ratio)
        state.applied.append("skill:self-damage")
    if bus is not None:
        bus.emit("skill_start", source=state, skill=skill, kit=kit, time=time_s)
    if on_start is not None:
        on_start(state, skill, kit)
    if kind == "instant" and kit is not None and kit.immediate and kit.burst is not None:
        state.burst_pending = False
        state.skill_until = -1.0
        _revert_skill_stats(state)
        state.skill_kit = None


class DeterministicBattleSimulator:
    version = "0.2.0-effects"
    fidelity = Fidelity.BASELINE

    def simulate_scenario(
        self,
        scenario: SimScenario,
        *,
        seed: int = 0,
        hooks: HookBus | None = None,
        shared_damage_sink: Callable[[str, float, str], None] | None = None,
    ) -> SimulationResult:
        bus = hooks or HookBus()
        all_states = [_make_operator_state(spec) for spec in scenario.operators]
        operators = list(all_states)
        for state in all_states:
            if state.skill is not None and state.skill.skill_type.upper() == "MANUAL":
                state.cast_ready_at = scenario.initial_skill_cooldown_s
        if scenario.require_deployable_positions:
            invalid = []
            for operator in all_states:
                ranged = operator.spec.position_type.upper() == "RANGED"
                allowed = (
                    scenario.ranged_deployable_tiles if ranged else scenario.melee_deployable_tiles
                )
                if allowed and operator.spec.position.key() not in set(allowed):
                    invalid.append(operator.spec.operator_id)
            if invalid:
                raise DataValidationError(
                    "operators deployed on non-deployable tiles: " + ", ".join(sorted(invalid))
                )
        zones: list[_ZoneState] = []
        devices: list[_DeviceState] = [
            _DeviceState(spec=device, hp=device.hp) for device in scenario.devices if device.active
        ]
        element_dots: list[_ElementDot] = []
        death_zones: list[tuple[_EnemyState, float, float, float, float, SimEnemyDeathZone]] = []
        enemies: list[_EnemyState] = []
        for enemy_spec in scenario.enemies:
            for index in range(enemy_spec.count):
                enemies.append(
                    _make_enemy_state(
                        enemy_spec,
                        enemy_spec.spawn_at_s + index * enemy_spec.spawn_interval_s,
                    )
                )

        rng = random.Random(seed)
        kills: dict[str, int] = {}
        leaks: dict[str, tuple[int, int]] = {}
        damage_by_type: dict[str, float] = {}
        combat_events: _EventSet = _EventSet()
        unit_stats: dict[str, UnitStats] = {}
        boss_damage = 0.0
        life = scenario.life
        round_life_lost = 0
        dp = scenario.dp_init
        dp_spent = 0.0
        dp_refunded = 0.0
        retreated: dict[str, _OperatorState] = {}
        next_aggro = max((state.spec.aggro_seq for state in all_states), default=0) + 1
        retreat_applied: set[int] = set()
        redeploy_applied: set[int] = set()
        skill_actions_applied: set[int] = set()
        status_actions_applied: set[int] = set()
        element_actions_applied: set[int] = set()
        token_respawns: list[tuple[float, str, SimTokenSpawn]] = []
        pending_enemy_spawns: list[tuple[float, SimEnemy, float, float, float, bool]] = []
        removed_this_tick: list[tuple[str, object]] = []
        summon_ready: list[tuple[str, SimTokenSpawn]] = []
        summon_placements_applied: set[int] = set()
        token_stats: dict[str, TokenStats] = {}
        warnings = [
            "phase-1 core: numeric talents/equipment/bonds, selected skill, generic "
            "enemy skills and stun/freeze/sleep/fear are modeled; ally projectile flight, "
            "elements, map devices and animation timing are not"
        ]
        if scenario.economy_enabled:
            deployed = []
            for operator in operators:
                cost = max(0.0, operator.spec.deploy_cost)
                if dp + 1e-9 < cost:
                    combat_events.add(f"deploy:failed:{operator.spec.operator_id}")
                    warnings.append(f"deploy failed (DP): {operator.spec.operator_id}")
                    continue
                dp -= cost
                dp_spent += cost
                combat_events.add(f"deploy:{operator.spec.operator_id}")
                deployed.append(operator)
            operators = deployed
        for operator in operators:
            bus.emit("spawn", side="operator", unit=operator)
            bus.emit("deploy", source=operator, time=0.0)

        def operator_unit_stat(source: _OperatorState) -> UnitStats:
            key = (
                f"token:{source.spec.token_id}"
                if source.spec.is_token
                else f"operator:{source.spec.operator_id}"
            )
            stats = unit_stats.get(key)
            if stats is None:
                stats = UnitStats(
                    unit_id=key,
                    name=source.spec.name,
                    side="token" if source.spec.is_token else "operator",
                )
                unit_stats[key] = stats
            return stats

        def enemy_unit_stat(enemy: _EnemyState) -> UnitStats:
            key = f"enemy:{enemy.spec.enemy_id}"
            stats = unit_stats.get(key)
            if stats is None:
                stats = UnitStats(
                    unit_id=key,
                    name=enemy.spec.name,
                    side="enemy",
                )
                unit_stats[key] = stats
            return stats

        def record_unit_damage(source: _OperatorState, amount: float) -> None:
            if amount > 0:
                operator_unit_stat(source).damage += amount

        def record_unit_kill(source: _OperatorState) -> None:
            operator_unit_stat(source).kills += 1

        def record_unit_healing(target: _OperatorState, amount: float) -> None:
            if amount > 0:
                operator_unit_stat(target).healing += amount

        def record_unit_attack(source: _OperatorState) -> None:
            operator_unit_stat(source).attacks += 1

        def record_operator_damage_taken(target: _OperatorState, amount: float) -> None:
            if amount > 0:
                operator_unit_stat(target).damage_taken += amount

        def record_enemy_damage_taken(target: _EnemyState, amount: float) -> None:
            nonlocal boss_damage
            if _apply_enemy_damage_decay(target):
                combat_events.add("enemy-talent:def-decay")
            if amount > 0:
                enemy_unit_stat(target).damage_taken += amount
                if target.spec.rank.upper() == "BOSS":
                    boss_damage += amount

        def record_enemy_attack(source: _EnemyState) -> None:
            enemy_unit_stat(source).attacks += 1
            charge = source.spec.charge
            if (
                charge is not None
                and charge.max_stacks > 0
                and source.charge_stacks < charge.max_stacks
            ):
                source.charge_stacks += 1
                combat_events.add("enemy:charge")
            confinement = source.spec.confinement
            if confinement is None or confinement.attacks <= 0 or not source.confined:
                return
            source.confinement_count += 1
            if source.confinement_count < max(1, confinement.attacks - 1):
                return
            source.confined = False
            if source.released_interval > 0:
                source.interval = source.released_interval
            if confinement.liberty_res > 0:
                source.res = min(100.0, source.res + confinement.liberty_res)
            if confinement.liberty_hp_regen > 0:
                source.hp_regen += confinement.liberty_hp_regen
            if confinement.liberty_def_penetrate > 0:
                source.def_ignore_pct = min(
                    1.0,
                    source.def_ignore_pct + confinement.liberty_def_penetrate,
                )
            combat_events.add("enemy:liberty")

        def record_enemy_damage(source: _EnemyState, amount: float) -> None:
            if amount > 0:
                enemy_unit_stat(source).damage += amount

        def token_stat(source: _OperatorState) -> TokenStats | None:
            if not source.spec.is_token:
                return None
            stats = token_stats.get(source.spec.token_id)
            if stats is None:
                stats = TokenStats(
                    token_id=source.spec.token_id,
                    name=source.spec.name,
                )
                token_stats[source.spec.token_id] = stats
            return stats

        def record_token_damage(source: _OperatorState, amount: float) -> None:
            record_unit_damage(source, amount)
            stats = token_stat(source)
            if stats is not None and amount > 0:
                stats.damage += amount

        def record_token_kill(source: _OperatorState) -> None:
            record_unit_kill(source)
            stats = token_stat(source)
            if stats is not None:
                stats.kills += 1

        def record_token_healing(target: _OperatorState, amount: float) -> None:
            record_unit_healing(target, amount)
            stats = token_stat(target)
            if stats is not None and amount > 0:
                stats.healing += amount

        def release(enemy: _EnemyState) -> None:
            blocker = enemy.blocked_by
            if blocker is not None and enemy in blocker.blocked:
                blocker.blocked.remove(enemy)
                _sync_cell_stats(blocker)
            enemy.blocked_by = None
            if enemy.stealth_until > time_s_state[0]:
                enemy.stealth_until = max(
                    enemy.stealth_until,
                    time_s_state[0] + frame_seconds(enemy.spec.stealth_restore),
                )

        def terrain_passable(
            row: int,
            col: int,
            flying: bool,
            bridge: bool = False,
        ) -> bool:
            terrain = scenario.terrain
            if not terrain:
                return True
            if row < 0 or col < 0 or row >= len(terrain) or col >= len(terrain[row]):
                return False
            return True if flying or bridge else terrain[row][col] != "#"

        def sync_body_from_progress(enemy: _EnemyState) -> None:
            if enemy.off_path:
                return
            path = enemy.spec.path
            index = min(int(enemy.progress), len(path) - 1)
            if index >= len(path) - 1:
                enemy.row = float(path[-1].row)
                enemy.col = float(path[-1].col)
                return
            fraction = enemy.progress - index
            a = path[index]
            b = path[index + 1]
            enemy.row = a.row + (b.row - a.row) * fraction
            enemy.col = a.col + (b.col - a.col) * fraction

        def nearest_path_index(enemy: _EnemyState) -> int:
            return min(
                range(len(enemy.spec.path)),
                key=lambda index: math.hypot(
                    enemy.spec.path[index].row - enemy.row,
                    enemy.spec.path[index].col - enemy.col,
                ),
            )

        def body_blocked(
            enemy: _EnemyState,
            row: float,
            col: float,
            time_s: float,
        ) -> bool:
            for other in enemies:
                if other is enemy or other.hp <= 0:
                    continue
                if other.spawn_at > time_s + 1e-9:
                    continue
                if math.hypot(other.row - row, other.col - col) < 0.5:
                    return True
            return False

        def displacement_immune(enemy: _EnemyState, time_s: float) -> bool:
            return (
                enemy.spec.no_displace
                or time_s + 1e-9 < enemy.levitate_until
                or time_s + 1e-9 < enemy.groundbind_until
            )

        def displace_enemy(
            enemy: _EnemyState,
            distance: float,
            u_row: float,
            u_col: float,
            time_s: float,
            reason: str,
            unbalance: float,
        ) -> float:
            if displacement_immune(enemy, time_s):
                combat_events.add("displace:immune")
                return 0.0
            if enemy.spec.static_body or enemy not in enemies or enemy.hp <= 0:
                if enemy.spec.static_body:
                    combat_events.add("displace:static")
                return 0.0
            if distance <= 0:
                return 0.0
            release(enemy)
            sync_body_from_progress(enemy)
            start_row, start_col = enemy.row, enemy.col
            moved = 0.0
            blocked: str | None = None
            step = 0.1
            while moved + 1e-9 < distance:
                amount = min(step, distance - moved)
                next_row = enemy.row + u_row * amount
                next_col = enemy.col + u_col * amount
                tile_row = round(next_row)
                tile_col = round(next_col)
                bridge = _enemy_talent_values(enemy).get("bridge_duration", 0.0) > 0
                if not terrain_passable(tile_row, tile_col, enemy.spec.flying, bridge):
                    blocked = "wall"
                elif body_blocked(enemy, next_row, next_col, time_s):
                    blocked = "body"
                else:
                    blocked = None
                if blocked is None:
                    enemy.row = next_row
                    enemy.col = next_col
                    moved += amount
                    continue
                slid = False
                if abs(u_row) > 1e-9 and abs(u_col) > 1e-9:
                    for slide_row, slide_col in (
                        (u_col, -u_row),
                        (-u_col, u_row),
                    ):
                        slide_next_row = enemy.row + slide_row * amount
                        slide_next_col = enemy.col + slide_col * amount
                        slide_tile_row = round(slide_next_row)
                        slide_tile_col = round(slide_next_col)
                        if not terrain_passable(
                            slide_tile_row,
                            slide_tile_col,
                            enemy.spec.flying,
                            bridge,
                        ):
                            continue
                        if body_blocked(
                            enemy,
                            slide_next_row,
                            slide_next_col,
                            time_s,
                        ):
                            continue
                        enemy.row = slide_next_row
                        enemy.col = slide_next_col
                        moved += amount
                        blocked = None
                        slid = True
                        combat_events.add("displace:slide")
                        break
                if slid:
                    continue
                break
            if moved > 1e-9:
                enemy.off_path = True
                enemy.progress = float(nearest_path_index(enemy))
                target_index = min(
                    int(enemy.progress) + 1,
                    len(enemy.spec.path) - 1,
                )
                goal = enemy.spec.path[target_index]
                route = find_terrain_path(
                    round(enemy.row),
                    round(enemy.col),
                    goal.row,
                    goal.col,
                    scenario.terrain,
                    enemy.spec.flying,
                )
                enemy.repath = route
                enemy.repath_index = 1 if len(route) > 1 else 0
                enemy.repath_failed = False
                combat_events.add(f"displace:{reason}")
                combat_events.add("displace:repath")
                if route:
                    combat_events.add(f"displace:repath-path:{len(route)}")
            if blocked is not None:
                enemy.stun_until = max(
                    enemy.stun_until,
                    time_s + DISPLACE_COLLISION_STUN,
                )
                combat_events.add(f"displace:blocked:{blocked}")
            if unbalance > 0:
                apply_unbalance(enemy, unbalance, time_s)
            if moved <= 1e-9 and blocked is None:
                enemy.row, enemy.col = start_row, start_col
            return moved

        def effective_weight(enemy: _EnemyState) -> int:
            return max(0, int(enemy.spec.weight))

        def apply_unbalance(enemy: _EnemyState, duration: float, time_s: float) -> None:
            if duration <= 0 or enemy.spec.unbalance_immune:
                return
            enemy.unbalance_until = max(
                enemy.unbalance_until,
                time_s + max(UNBALANCE_MIN, duration),
            )
            enemy.pending_target = None
            enemy.pending_strike_at = 0.0
            enemy.next_attack = max(enemy.next_attack, time_s + duration)
            combat_events.add("status:unbalance")

        def deal_displacement_damage(
            source: _OperatorState,
            enemy: _EnemyState,
            moved: float,
            scale: float,
            damage_type: str,
            time_s: float,
        ) -> None:
            if moved <= 0 or scale <= 0 or enemy not in enemies or enemy.hp <= 0:
                return
            damage_enemy(
                source,
                enemy,
                source.atk * scale * moved,
                damage_type,
                time_s,
            )
            combat_events.add("displace:damage")

        def apply_rupture(
            source: _OperatorState,
            enemy: _EnemyState,
            skill_kit: SkillKit,
            time_s: float,
        ) -> None:
            if (
                skill_kit.rupture_duration <= 0
                or skill_kit.rupture_per_tile <= 0
                or enemy not in enemies
                or enemy.hp <= 0
            ):
                return
            if time_s + 1e-9 >= enemy.rupture_until:
                enemy.rupture_source = source
                enemy.rupture_per_tile = skill_kit.rupture_per_tile
                enemy.rupture_interval = max(1.0 / 30.0, skill_kit.rupture_interval)
                enemy.rupture_damage_type = skill_kit.rupture_damage_type
                enemy.rupture_last_row = enemy.row
                enemy.rupture_last_col = enemy.col
            enemy.rupture_until = max(
                enemy.rupture_until,
                time_s + frame_seconds(skill_kit.rupture_duration),
            )
            enemy.rupture_next = min(
                enemy.rupture_next if enemy.rupture_next > 0 else time_s + enemy.rupture_interval,
                time_s + enemy.rupture_interval,
            )
            combat_events.add("rupture:applied")

        def tick_rupture(enemy: _EnemyState, time_s: float) -> None:
            if enemy.rupture_until < 0 or enemy.rupture_source is None:
                return
            source = enemy.rupture_source
            while time_s + 1e-9 >= enemy.rupture_next and time_s <= enemy.rupture_until + 1e-9:
                delta = math.hypot(
                    enemy.row - enemy.rupture_last_row,
                    enemy.col - enemy.rupture_last_col,
                )
                enemy.rupture_last_row = enemy.row
                enemy.rupture_last_col = enemy.col
                if 1e-9 < delta <= 4.0:
                    damage_enemy(
                        source,
                        enemy,
                        enemy.rupture_per_tile * delta,
                        enemy.rupture_damage_type,
                        time_s,
                    )
                    combat_events.add("rupture:tick")
                enemy.rupture_next += enemy.rupture_interval
            if time_s + 1e-9 >= enemy.rupture_until:
                delta = math.hypot(
                    enemy.row - enemy.rupture_last_row,
                    enemy.col - enemy.rupture_last_col,
                )
                if 1e-9 < delta <= 4.0 and enemy in enemies and enemy.hp > 0:
                    damage_enemy(
                        source,
                        enemy,
                        enemy.rupture_per_tile * delta,
                        enemy.rupture_damage_type,
                        time_s,
                    )
                    combat_events.add("rupture:tick")
                enemy.rupture_until = -1.0
                enemy.rupture_source = None
                enemy.rupture_next = 0.0

        def push_enemy(
            source: _OperatorState,
            enemy: _EnemyState,
            force: int,
            mode: str,
        ) -> float:
            time_s = time_s_state[0]
            source_tile = source.spec.position
            enemy_tile = _current_tile(enemy)
            facing_row, facing_col = turn_offset(0, 1, source.spec.direction)
            radial_row = enemy_tile.row - source_tile.row
            radial_col = enemy_tile.col - source_tile.col
            distance_to_source = math.hypot(radial_row, radial_col)
            level = force - effective_weight(enemy)
            if mode == "directional":
                u_row, u_col = facing_row, facing_col
                if distance_to_source > 1e-6:
                    dot = (
                        radial_row / distance_to_source * facing_row
                        + radial_col / distance_to_source * facing_col
                    )
                    if distance_to_source < 0.25 or dot < math.sqrt(0.5):
                        level -= 2
                        u_row, u_col = radial_row, radial_col
            elif mode == "inward":
                u_row, u_col = -radial_row, -radial_col
            else:
                u_row, u_col = radial_row, radial_col
            if u_row == 0 and u_col == 0:
                u_row, u_col = facing_row, facing_col
            length = math.hypot(u_row, u_col)
            if length <= 1e-9 or level <= -3:
                return 0.0
            if displacement_immune(enemy, time_s):
                combat_events.add("displace:immune")
                return 0.0
            if enemy.spec.static_body:
                apply_unbalance(enemy, UNBALANCE_MIN, time_s)
                combat_events.add("displace:static")
                return 0.0
            distance = PUSH_TILES.get(min(3, level), 0.0)
            unbalance = PUSH_UNBALANCE.get(
                max(-2, min(3, level)),
                0.0,
            )
            apply_unbalance(enemy, unbalance, time_s)
            moved = displace_enemy(
                enemy,
                distance,
                u_row / length,
                u_col / length,
                time_s,
                "push",
                0.0,
            )
            if moved > 0:
                combat_events.add(f"displace:force:{level}")
            return moved

        def pull_enemy(
            source: _OperatorState,
            enemy: _EnemyState,
            force: int,
            mode: str,
        ) -> float:
            time_s = time_s_state[0]
            if enemy.blocked_by is source:
                return 0.0
            source_tile = source.spec.position
            sync_body_from_progress(enemy)
            if mode == "front":
                d_row, d_col = turn_offset(0, 1, source.spec.direction)
                target_row = source_tile.row + d_row * PULL_ORIGIN
                target_col = source_tile.col + d_col * PULL_ORIGIN
            else:
                target_row = float(source_tile.row)
                target_col = float(source_tile.col)
            u_row = target_row - enemy.row
            u_col = target_col - enemy.col
            full = math.hypot(u_row, u_col)
            if full <= 1e-9:
                return 0.0
            level = force - effective_weight(enemy)
            if level >= 0:
                distance = max(0.0, full - PULL_STOP_RADIUS)
            elif level == -1:
                distance = min(
                    max(0.0, full - PULL_STOP_RADIUS),
                    full * PULL_WEAK_SHARE,
                )
            elif level == -2:
                distance = min(full, PULL_CRAWL)
            else:
                return 0.0
            if displacement_immune(enemy, time_s):
                combat_events.add("displace:immune")
                return 0.0
            if enemy.spec.static_body:
                apply_unbalance(
                    enemy,
                    PULL_UNBALANCE_WEAK if level < -1 else PULL_UNBALANCE,
                    time_s,
                )
                combat_events.add("displace:static")
                return 0.0
            unbalance = PULL_UNBALANCE_WEAK if level < -1 else PULL_UNBALANCE
            apply_unbalance(enemy, unbalance, time_s)
            if distance <= 1e-9:
                return 0.0
            moved = displace_enemy(
                enemy,
                distance,
                u_row / full,
                u_col / full,
                time_s,
                "pull",
                0.0,
            )
            if moved > 0:
                combat_events.add("displace:pull")
            return moved

        def enemy_spec_by_key(key: str) -> SimEnemy | None:
            return next(
                (
                    spec
                    for spec in [*scenario.enemies, *scenario.spawn_catalog]
                    if spec.enemy_id == key
                ),
                None,
            )

        def spawn_enemy_child(
            spec: SimEnemy,
            parent: _EnemyState,
            time_s: float,
            *,
            offset_index: int = 0,
            offset_bound: float = 0.0,
        ) -> _EnemyState:
            child_spec = spec.model_copy(update={"path": parent.spec.path})
            child = _make_enemy_state(child_spec, time_s)
            child.row = parent.row
            child.col = parent.col
            if offset_bound > 0:
                offsets = (
                    (0.0, 0.0),
                    (offset_bound, 0.0),
                    (-offset_bound, 0.0),
                    (0.0, offset_bound),
                    (0.0, -offset_bound),
                )
                d_row, d_col = offsets[offset_index % len(offsets)]
                child.row += d_row
                child.col += d_col
            child.progress = parent.progress
            child.off_path = parent.off_path
            child.spawn_announced = True
            child.repath.clear()
            child.repath_index = 0
            child.repath_failed = False
            enemies.append(child)
            bus.emit("spawn", side="enemy", unit=child)
            combat_events.add(f"enemy:death-spawn:{spec.enemy_id}")
            return child

        def enter_stone(enemy: _EnemyState, time_s: float) -> bool:
            """First knockout of ``enemy_1172_dugago``: full-HP statue form."""

            stone = enemy.spec.stone
            if stone is None or enemy.stone_used or enemy.stone_active or stone.duration <= 0:
                return False
            enemy.stone_used = True
            enemy.stone_active = True
            enemy.stone_until = time_s + frame_seconds(stone.duration)
            release(enemy)
            enemy.pending_target = None
            enemy.pending_strike_at = 0.0
            enemy.hold_until = -1.0
            enemy.next_attack = time_s
            enemy.hp = enemy.max_hp
            enemy.stone_def_flat = stone.defense
            enemy.stone_res_flat = stone.res
            enemy.defense = max(0.0, enemy.defense + stone.defense)
            enemy.res = min(100.0, enemy.res + stone.res)
            enemy.unblockable_until = max(enemy.unblockable_until, enemy.stone_until)
            # ``重生``/statue cleanses every status (upstream rebirthCleanse).
            enemy.stun_until = -1.0
            enemy.freeze_until = -1.0
            enemy.sleep_until = -1.0
            enemy.fear_until = -1.0
            enemy.silence_until = -1.0
            enemy.disarm_until = -1.0
            enemy.stealth_until = -1.0
            enemy.camou_until = -1.0
            enemy.bind_until = -1.0
            enemy.levitate_until = -1.0
            enemy.atk_debuff_mult = 1.0
            enemy.atk_debuff_until = -1.0
            enemy.def_debuff_flat = 0.0
            enemy.def_debuff_until = -1.0
            enemy.slow_until = -1.0
            enemy.slow_mult = 1.0
            enemy.dot_damage = 0.0
            enemy.dot_until = -1.0
            enemy.dot_source = None
            enemy.fragile_scale = 0.0
            enemy.fragile_until = -1.0
            enemy.shields.clear()
            combat_events.add("enemy:stone")
            bus.emit("enemy_stone", enemy=enemy)
            return True

        def expire_stone(enemy: _EnemyState, time_s: float) -> None:
            if not enemy.stone_active or time_s + 1e-9 < enemy.stone_until:
                return
            enemy.stone_active = False
            enemy.stone_until = -1.0
            enemy.defense = max(0.0, enemy.defense - enemy.stone_def_flat)
            enemy.res = max(0.0, enemy.res - enemy.stone_res_flat)
            enemy.stone_def_flat = 0.0
            enemy.stone_res_flat = 0.0
            stone = enemy.spec.stone
            if stone is not None:
                # Upstream: after the statue the unit flies, attacks at the
                # data range with arts and never refills HP again.
                enemy.spec = enemy.spec.model_copy(
                    update={
                        "flying": True,
                        "apply_way": "ALL",
                        "range_radius": stone.flight_range,
                        "damage_type": stone.flight_damage_type,
                    }
                )
                enemy.unblockable_until = -1.0
            combat_events.add("enemy:stone-expire")

        def apply_rebirth(enemy: _EnemyState, time_s: float) -> bool:
            rebirth = enemy.spec.rebirth
            if rebirth is None or enemy.rebirth_used:
                return False
            new_spec = enemy_spec_by_key(rebirth.key) if rebirth.key else enemy.spec
            if new_spec is None:
                return False
            new_spec = new_spec.model_copy(update={"path": enemy.spec.path})
            release(enemy)
            enemy.spec = new_spec
            enemy.max_hp = max(1.0, new_spec.hp)
            enemy.hp = max(1.0, enemy.max_hp * rebirth.hp_ratio)
            enemy.atk = new_spec.atk
            enemy.defense = new_spec.defense
            enemy.res = new_spec.res
            enemy.speed = new_spec.speed
            (
                enemy_confined,
                enemy_confined_interval,
                enemy_released_interval,
            ) = _enemy_confinement_intervals(
                new_spec,
                max(0.05, new_spec.attack_interval),
            )
            enemy.interval = enemy_confined_interval if enemy_confined else enemy_released_interval
            enemy.confined = enemy_confined
            enemy.confinement_count = 0
            enemy.released_interval = enemy_released_interval
            enemy.hp_regen = 0.0
            enemy.base_atk = enemy.atk
            enemy.base_defense = enemy.defense
            enemy.base_res = enemy.res
            enemy.base_speed = enemy.speed
            enemy.base_interval = enemy_released_interval
            enemy.base_max_hp = enemy.max_hp
            enemy.base_damage_taken_mult = 1.0
            enemy.damage_taken_mult = 1.0
            enhance = new_spec.enhance
            if enhance is not None:
                # ``enhance.magic_resistance`` is the pre-rebirth layer; the
                # reset above already restored the base RES, so only the
                # killer form's flat layers are added here.
                enemy.defense = max(0.0, enemy.defense + enhance.reborn_def_flat)
                enemy.atk = max(0.0, enemy.atk + enhance.reborn_atk_flat)
                enemy.speed = max(0.0, enemy.speed + enhance.reborn_move_flat)
                enemy.base_defense = enemy.defense
                enemy.base_atk = enemy.atk
                enemy.base_speed = enemy.speed
                enemy.released_interval = max(
                    0.05,
                    enemy_released_interval + enhance.reborn_interval_delta,
                )
                enemy.base_interval = enemy.released_interval
                enemy.interval = enemy.released_interval
                combat_events.add("enemy:enhance")
            rebirth_sp = max(0.0, rebirth.sp)
            enemy.skill_sp = [rebirth_sp for _skill in new_spec.skills]
            enemy.skill_next = [
                time_s + frame_seconds(skill.init_cooldown) for skill in new_spec.skills
            ]
            enemy.stun_until = -1.0
            enemy.freeze_until = -1.0
            enemy.sleep_until = -1.0
            enemy.fear_until = -1.0
            enemy.silence_until = -1.0
            enemy.disarm_until = -1.0
            enemy.stealth_until = -1.0
            enemy.camou_until = -1.0
            enemy.groundbind_until = -1.0
            enemy.palsy_until = -1.0
            enemy.tremble_until = -1.0
            enemy.taunt_until = -1.0
            enemy.fragile_until = -1.0
            enemy.fragile_scale = 0.0
            enemy.slow_until = -1.0
            enemy.slow_mult = 1.0
            enemy.cold_until = -1.0
            enemy.bind_until = -1.0
            enemy.levitate_until = -1.0
            enemy.atk_debuff_mult = 1.0
            enemy.atk_debuff_until = -1.0
            enemy.def_debuff_flat = 0.0
            enemy.def_debuff_until = -1.0
            enemy.def_decay_stacks = 0
            enemy.def_decay_flat = 0.0
            enemy.dot_damage = 0.0
            enemy.dot_until = -1.0
            enemy.dot_source = None
            enemy.rupture_until = -1.0
            enemy.rupture_source = None
            enemy.arts_fragile_value = 0.0
            enemy.arts_fragile_until = -1.0
            enemy.rebirth_used = True
            enemy.invulnerable_until = time_s + frame_seconds(rebirth.invulnerable)
            enemy.unblockable_until = time_s + 0.5 if rebirth.unblockable else -1.0
            enemy.aura_next = time_s
            combat_events.add(f"enemy:rebirth:{new_spec.enemy_id}")
            bus.emit("enemy_rebirth", enemy=enemy, key=new_spec.enemy_id)
            return True

        def kill(enemy: _EnemyState) -> bool:
            if enemy in enemies and enter_stone(enemy, time_s_state[0]):
                return False
            revive = enemy.spec.revive
            if (
                enemy in enemies
                and revive is not None
                and revive.hits > 0
                and not enemy.revive_exhausted
            ):
                if not enemy.downed:
                    enemy.downed = True
                    enemy.revive_hits_left = max(1, revive.hits)
                    enemy.revive_until = time_s_state[0] + frame_seconds(revive.delay)
                    enemy.hp = 1.0
                    enemy.shields.clear()
                    enemy.unblockable_until = max(
                        enemy.unblockable_until,
                        enemy.revive_until,
                    )
                    enemy.stealth_until = max(enemy.stealth_until, enemy.revive_until)
                    if revive.shield_hits > 0:
                        for ally in enemies:
                            if ally is enemy or ally.hp <= 0:
                                continue
                            if (
                                math.hypot(ally.row - enemy.row, ally.col - enemy.col)
                                <= revive.shield_radius + 1e-9
                            ):
                                ally.shields.append(
                                    _ShieldState(
                                        amount=0.0,
                                        hits=revive.shield_hits,
                                        types=frozenset({"phys", "arts"}),
                                        group="rebirth-shield",
                                    )
                                )
                        combat_events.add("enemy:revive-shield")
                    release(enemy)
                    combat_events.add("enemy:revive-down")
                    return False
                enemy.revive_hits_left -= 1
                if enemy.revive_hits_left > 0:
                    enemy.hp = 1.0
                    combat_events.add("enemy:revive-hit")
                    return False
                enemy.downed = False
                enemy.revive_exhausted = True
                combat_events.add("enemy:revive-exhausted")
            if enemy in enemies and apply_rebirth(enemy, time_s_state[0]):
                return True
            if enemy in enemies and enemy.spec.death_explosion is not None:
                explosion = enemy.spec.death_explosion
                tile = _current_tile(enemy)
                for operator in list(operators):
                    if operator.hp <= 0:
                        continue
                    if (
                        math.hypot(
                            operator.spec.position.row - tile.row,
                            operator.spec.position.col - tile.col,
                        )
                        <= explosion.radius + 1e-9
                    ):
                        damage_operator(
                            enemy,
                            operator,
                            explosion.damage,
                            explosion.damage_type,
                            time_s_state[0],
                        )
                        if operator.hp > 0 and explosion.cold > 0:
                            _apply_status_record(
                                operator,
                                "cold",
                                explosion.cold,
                                time_s_state[0],
                            )
                            combat_events.add("status:cold")
                        if operator.hp > 0 and explosion.freeze > 0:
                            _apply_status_record(
                                operator,
                                "freeze",
                                explosion.freeze,
                                time_s_state[0],
                            )
                            combat_events.add("status:freeze")
                        if (
                            operator.hp > 0
                            and explosion.attack_speed_debuff > 0
                            and explosion.debuff_duration > 0
                        ):
                            operator.aspd_debuff = max(
                                operator.aspd_debuff,
                                explosion.attack_speed_debuff,
                            )
                            operator.aspd_debuff_until = max(
                                operator.aspd_debuff_until,
                                time_s_state[0] + frame_seconds(explosion.debuff_duration),
                            )
                            combat_events.add("status:aspd-down")
                if explosion.heal > 0:
                    for ally in list(enemies):
                        if ally is enemy or ally.hp <= 0:
                            continue
                        ally_tile = _current_tile(ally)
                        if (
                            math.hypot(
                                ally_tile.row - tile.row,
                                ally_tile.col - tile.col,
                            )
                            <= explosion.radius + 1e-9
                        ):
                            ally.hp = min(ally.max_hp, ally.hp + explosion.heal)
                    combat_events.add("enemy:death-heal")
                combat_events.add("enemy:death-explosion")
            if enemy in enemies and enemy.spec.death_spawns:
                for spawn in enemy.spec.death_spawns:
                    child_spec = enemy_spec_by_key(spawn.key)
                    if child_spec is None:
                        continue
                    for offset_index in range(spawn.count):
                        offset_row = 0.0
                        offset_col = 0.0
                        if spawn.offset_bound > 0:
                            offsets = (
                                (0.0, 0.0),
                                (spawn.offset_bound, 0.0),
                                (-spawn.offset_bound, 0.0),
                                (0.0, spawn.offset_bound),
                                (0.0, -spawn.offset_bound),
                            )
                            offset_row, offset_col = offsets[offset_index % len(offsets)]
                        if spawn.delay <= 0:
                            spawn_enemy_child(
                                child_spec,
                                enemy,
                                time_s_state[0],
                                offset_index=offset_index,
                                offset_bound=spawn.offset_bound,
                            )
                        else:
                            pending_enemy_spawns.append(
                                (
                                    time_s_state[0] + frame_seconds(spawn.delay),
                                    child_spec.model_copy(update={"path": enemy.spec.path}),
                                    enemy.row + offset_row,
                                    enemy.col + offset_col,
                                    enemy.progress,
                                    enemy.off_path,
                                )
                            )
            if enemy.spec.death_zone is not None:
                zone = enemy.spec.death_zone
                death_zones.append(
                    (
                        enemy,
                        enemy.row,
                        enemy.col,
                        time_s_state[0] + frame_seconds(zone.duration),
                        time_s_state[0],
                        zone,
                    )
                )
                combat_events.add("enemy:death-zone")
            else:
                # 假想敌：蚀裂 (``enemy_9006_actoxi``): a death cloud on the
                # killer.  The ``1.*`` namespace is a talent blackboard, so the
                # runtime reads it from ``spec.talents``; putting the cloud on
                # the death tile approximates the killer's projectile landing
                # point (continuous body positions are not modelled).
                values = _enemy_talent_values(enemy)
                cloud_radius = max(0.0, values.get("1.projectile_range", 0.0))
                cloud_life = max(0.0, values.get("1.projectile_life_time", 0.0))
                cloud_scale = max(0.0, values.get("1.damage_atk_scale", 0.0))
                if cloud_radius > 0 and cloud_life > 0 and cloud_scale > 0:
                    cloud = SimEnemyDeathZone(
                        radius=cloud_radius,
                        duration=cloud_life,
                        interval=max(0.05, values.get("1.interval", 1.0)),
                        damage_low=enemy.atk * cloud_scale,
                        damage_high=enemy.atk * cloud_scale,
                        damage_type="arts",
                    )
                    death_zones.append(
                        (
                            enemy,
                            enemy.row,
                            enemy.col,
                            time_s_state[0] + frame_seconds(cloud_life),
                            time_s_state[0],
                            cloud,
                        )
                    )
                    combat_events.add("enemy:death-cloud")
            for survivor in enemies:
                rage = survivor.spec.triggerrage
                if (
                    survivor is enemy
                    or survivor.hp <= 0
                    or survivor.rage_active
                    or rage is None
                    or not rage.partner_prefix
                    or not enemy.spec.enemy_id.startswith(rage.partner_prefix)
                ):
                    continue
                survivor.rage_active = True
                survivor.rage_atk_pct = rage.atk_pct
                survivor.rage_move_mult = rage.move_speed_mult
                if rage.attack_speed:
                    scale = max(0.1, 1.0 + rage.attack_speed / 100.0)
                    survivor.interval = max(0.05, survivor.interval / scale)
                    survivor.base_interval = survivor.interval
                    survivor.released_interval = survivor.interval
                combat_events.add("enemy:triggerrage")
            # ``enhance.*`` death-stack form (沸血骑士团精锐): each death gives
            # every living carrier one ATK%/ASPD stack up to the data cap.
            for survivor in enemies:
                if (
                    survivor is enemy
                    or survivor.hp <= 0
                    or survivor.spec.enhance_death_max_stacks <= 0
                ):
                    continue
                if survivor.enhance_stacks >= survivor.spec.enhance_death_max_stacks:
                    continue
                survivor.enhance_stacks += 1
                survivor.enhance_atk_pct = survivor.spec.enhance_death_atk * survivor.enhance_stacks
                survivor.enhance_aspd = survivor.spec.enhance_death_aspd * survivor.enhance_stacks
                combat_events.add("enemy:enhance-stack")
            # 镜波: a non-silenced death gives nearby RES to the lowest-RES enemy.
            if (
                enemy.spec.death_res_bonus > 0
                and enemy.spec.death_res_radius > 0
                and time_s_state[0] + 1e-9 >= enemy.silence_until
            ):
                candidates = [
                    survivor
                    for survivor in enemies
                    if survivor is not enemy
                    and survivor.hp > 0
                    and math.hypot(survivor.row - enemy.row, survivor.col - enemy.col)
                    <= enemy.spec.death_res_radius + 1e-9
                ]
                if candidates:
                    target = min(
                        candidates,
                        key=lambda unit: (unit.res, unit.spec.enemy_id),
                    )
                    target.res = min(100.0, target.res + enemy.spec.death_res_bonus)
                    combat_events.add("enemy:death-res")
            release(enemy)
            if enemy in enemies:
                enemies.remove(enemy)
                removed_this_tick.append(("enemy", enemy))
            kills[enemy.spec.enemy_id] = kills.get(enemy.spec.enemy_id, 0) + 1
            return True

        def remove_operator(operator: _OperatorState) -> None:
            if operator not in operators:
                return
            if operator.spec.is_token:
                death_template = operator.spec.token_spawn
                if death_template is not None and death_template.death_spawns:
                    owner = next(
                        (
                            state
                            for state in operators
                            if not state.spec.is_token
                            and state.spec.operator_id == operator.spec.owner_operator_id
                        ),
                        None,
                    )
                    if owner is not None:
                        offsets = ((0, 0), (0, 1), (1, 0), (0, -1))
                        for index, spawn in enumerate(death_template.death_spawns):
                            d_row, d_col = offsets[index % len(offsets)]
                            spawn_tokens(
                                owner,
                                "death_spawn",
                                "",
                                time_s_state[0],
                                spawns=[spawn],
                                position_override=GridPosition(
                                    row=operator.spec.position.row + d_row,
                                    col=operator.spec.position.col + d_col,
                                ),
                            )
                        combat_events.add("token:death-spawn")
                if (
                    operator.spec.auto_respawn
                    and operator.spec.respawn_time > 0
                    and operator.spec.token_spawn is not None
                ):
                    owner = next(
                        (
                            state
                            for state in operators
                            if not state.spec.is_token
                            and state.spec.operator_id == operator.spec.owner_operator_id
                        ),
                        None,
                    )
                    multiplier = owner.redeploy_multiplier if owner is not None else 1.0
                    token_respawns.append(
                        (
                            time_s_state[0]
                            + frame_seconds(operator.spec.respawn_time * multiplier),
                            operator.spec.owner_operator_id,
                            operator.spec.token_spawn.model_copy(update={"trigger": "respawn"}),
                        )
                    )
                for held in list(operator.blocked):
                    held.blocked_by = None
                operator.blocked.clear()
                if _skill_is_active(operator, time_s_state[0]):
                    bus.emit(
                        "skill_end",
                        source=operator,
                        skill=operator.skill,
                        time=time_s_state[0],
                    )
                    combat_events.add(f"skill_end:death:{operator.spec.token_id}")
                operators.remove(operator)
                removed_this_tick.append(("token", operator))
                combat_events.add(f"token:expire:{operator.spec.token_id}")
                return
            if operator.revive_chance > 0 and not operator.revive_used:
                operator.revive_used = True
                if rng.random() < operator.revive_chance:
                    operator.hp = operator.max_hp
                    operator.sp = 0.0
                    combat_events.add("bond:revive")
                    warnings.append(
                        f"operator revived: {operator.spec.name or operator.spec.operator_id}"
                    )
                    return
            for token in list(operators):
                if (
                    token.spec.is_token
                    and token.spec.remove_with_owner
                    and token.spec.owner_operator_id == operator.spec.operator_id
                ):
                    remove_operator(token)
            warnings.append(f"operator lost: {operator.spec.name or operator.spec.operator_id}")
            for held in list(operator.blocked):
                held.blocked_by = None
            operator.blocked.clear()
            if _skill_is_active(operator, time_s_state[0]):
                bus.emit(
                    "skill_end",
                    source=operator,
                    skill=operator.skill,
                    time=time_s_state[0],
                )
                combat_events.add(f"skill_end:death:{operator.spec.operator_id}")
            operators.remove(operator)
            removed_this_tick.append(("operator", operator))

        def retreat_operator(operator_id: str, time_s: float) -> None:
            nonlocal dp, dp_refunded
            state = next(
                (
                    operator
                    for operator in operators
                    if not operator.spec.is_token and operator.spec.operator_id == operator_id
                ),
                None,
            )
            if state is None:
                combat_events.add(f"retreat:missing:{operator_id}")
                return
            for token in list(operators):
                if (
                    token.spec.is_token
                    and token.spec.remove_with_owner
                    and token.spec.owner_operator_id == operator_id
                ):
                    remove_operator(token)
            release_blocked = list(state.blocked)
            for held in release_blocked:
                held.blocked_by = None
            state.blocked.clear()
            if state in operators:
                operators.remove(state)
                removed_this_tick.append(("operator", state))
            retreated[operator_id] = state
            refund = max(
                0.0,
                state.spec.deploy_cost
                * max(scenario.retreat_refund_ratio, state.spec.withdraw_refund_ratio),
            )
            applied = min(refund, max(0.0, scenario.dp_max - dp))
            dp += applied
            dp_refunded += applied
            combat_events.add(f"retreat:{operator_id}")
            bus.emit("retreat", source=state, time=time_s)

        def redeploy_operator(
            operator_id: str,
            position: GridPosition | None,
            time_s: float,
        ) -> None:
            nonlocal dp, dp_spent, next_aggro
            state = retreated.pop(operator_id, None)
            if state is None:
                combat_events.add(f"redeploy:missing:{operator_id}")
                return
            cost = max(0.0, state.spec.deploy_cost * state.redeploy_multiplier)
            if dp + 1e-9 < cost:
                retreated[operator_id] = state
                combat_events.add(f"redeploy:failed:{operator_id}")
                warnings.append(f"redeploy failed (DP): {operator_id}")
                return
            dp -= cost
            dp_spent += cost
            if position is not None:
                state.spec.position = position
            state.hp = state.max_hp
            state.sp = 0.0
            state.skill_until = -1.0
            state.skill_unlimited = False
            state.ammo_remaining = 0
            state.burst_pending = False
            state.skill_kit = None
            state.skill_snapshot = None
            state.stun_until = -1.0
            state.freeze_until = -1.0
            state.sleep_until = -1.0
            state.fear_until = -1.0
            state.silence_until = -1.0
            state.disarm_until = -1.0
            state.spec.aggro_seq = next_aggro
            next_aggro += 1
            state.summon_ready_done = False
            state.redeploy_count += 1
            _sync_cell_stats(state)
            operators.append(state)
            combat_events.add(f"redeploy:{operator_id}")
            bus.emit("spawn", side="operator", unit=state)
            bus.emit("deploy", source=state, time=time_s)

        def handle_lethal(
            operator: _OperatorState,
            source: object,
            time_s: float,
        ) -> None:
            if (
                operator.spec.doll_duration > 0
                and not operator.doll_active
                and not operator.doll_used
            ):
                operator.doll_used = True
                operator.doll_active = True
                operator.doll_until = time_s + frame_seconds(operator.spec.doll_duration)
                operator.hp = operator.max_hp
                operator.block = 0
                _release_excess_blocked(operator)
                operator.stun_until = -1.0
                operator.freeze_until = -1.0
                operator.sleep_until = -1.0
                operator.fear_until = -1.0
                operator.silence_until = -1.0
                combat_events.add("trait:doll-switch")
                return
            if (
                operator.spec.is_token
                and operator.token_fatal_stack_loss
                and operator.token_stacks > 1
            ):
                operator.token_stacks -= 1
                operator.hp = operator.max_hp
                if operator.token_stack_block > 0:
                    operator.block = operator.token_stacks * operator.token_stack_block
                    _release_excess_blocked(operator)
                combat_events.add("token:stack-loss")
                return
            kit = operator.kit
            if kit is not None and kit.talent.undying_once and not operator.undying_used:
                operator.undying_used = True
                operator.hp = 1.0
                combat_events.add("talent:undying")
                return
            # ``projectile_range`` + ``atk_scale`` on a talent is a lethal
            # blast (暴躁铁皮 荒蛮之心: 150 % ATK arts + 5 s stun within 1.7
            # tiles).  Upstream ``ver-acrbot.js`` reads the same three keys.
            if operator in operators:
                blast_radius = 0.0
                blast_scale = 0.0
                blast_stun = 0.0
                for effect in operator.spec.talents:
                    radius = max(0.0, float(effect.bb.get("projectile_range") or 0.0))
                    scale = max(0.0, float(effect.bb.get("atk_scale") or 0.0))
                    if radius <= 0 or scale <= 0:
                        continue
                    blast_radius = max(blast_radius, radius)
                    blast_scale = max(blast_scale, scale)
                    blast_stun = max(blast_stun, float(effect.bb.get("stun") or 0.0))
                if blast_radius > 0 and blast_scale > 0:
                    for enemy in list(enemies):
                        if enemy.hp <= 0 or enemy.spawn_at > time_s + 1e-9:
                            continue
                        tile = _current_tile(enemy)
                        if (
                            math.hypot(
                                tile.row - operator.spec.position.row,
                                tile.col - operator.spec.position.col,
                            )
                            > blast_radius + 1e-9
                        ):
                            continue
                        damage_enemy(
                            operator,
                            enemy,
                            operator.atk * blast_scale,
                            "arts",
                            time_s,
                        )
                        if blast_stun > 0 and enemy.hp > 0:
                            _apply_status(
                                enemy,
                                OnHitStatus(key="stun", duration=blast_stun),
                                time_s,
                                rng,
                                combat_events,
                                operator,
                            )
                    combat_events.add("talent:death-explosion")
            before = operator in operators
            remove_operator(operator)
            if before and operator not in operators:
                bus.emit("operator_down", source=source, target=operator)

        token_serial = 0

        def spawn_tokens(
            owner: _OperatorState,
            trigger: str,
            skill_id: str,
            time_s: float,
            target: _EnemyState | None = None,
            spawns: list[SimTokenSpawn] | None = None,
            position_override: GridPosition | None = None,
        ) -> None:
            nonlocal token_serial, dp, dp_spent
            for spawn in spawns if spawns is not None else owner.spec.token_spawns:
                if spawns is None and (spawn.trigger != trigger or spawn.skill_id != skill_id):
                    continue
                occupied = {state.spec.position.key() for state in operators}
                if position_override is not None:
                    positions = [position_override]
                elif spawn.spawn_mode == "target" and target is not None:
                    positions = [_current_tile(target)]
                elif spawn.spawn_mode == "owner":
                    positions = [owner.spec.position]
                elif spawn.spawn_mode == "range":
                    positions = [
                        tile for tile in owner.spec.range_tiles if tile.key() not in occupied
                    ]
                else:
                    candidates = []
                    for d_row, d_col in ((0, 1), (-1, 0), (1, 0), (0, -1)):
                        row = owner.spec.position.row + d_row
                        col = owner.spec.position.col + d_col
                        if row < 0 or col < 0:
                            continue
                        candidates.append(GridPosition(row=row, col=col))
                    positions = [tile for tile in candidates if tile.key() not in occupied]
                if not positions:
                    positions = [owner.spec.position]
                existing_count = sum(
                    1
                    for state in operators
                    if state.spec.is_token
                    and state.spec.token_id == spawn.token_id
                    and state.spec.owner_operator_id == owner.spec.operator_id
                )
                spawn_count = spawn.count
                if spawn.count_from_energy:
                    spawn_count = max(1, spawn.count + owner.stored_energy)
                    owner.stored_energy = 0
                for index in range(spawn_count):
                    tile = positions[index % len(positions)]
                    existing = next(
                        (
                            state
                            for state in operators
                            if state.spec.is_token
                            and state.spec.token_id == spawn.token_id
                            and state.spec.position.key() == tile.key()
                        ),
                        None,
                    )
                    if existing is not None:
                        if spawn.duration > 0:
                            existing.spec.expire_at = time_s + frame_seconds(spawn.duration)
                        existing.hp = existing.max_hp
                        continue
                    if spawn.deploy_limit > 0 and existing_count >= spawn.deploy_limit:
                        break
                    if scenario.economy_enabled and spawn.deploy_cost > 0:
                        if dp + 1e-9 < spawn.deploy_cost:
                            combat_events.add(f"token:deploy-failed:{spawn.token_id}")
                            continue
                        dp -= spawn.deploy_cost
                        dp_spent += spawn.deploy_cost
                    token_serial += 1
                    copy_target = None
                    if spawn.copy_owner_stats:
                        copy_candidates = [
                            candidate
                            for candidate in operators
                            if candidate is not owner
                            and not candidate.spec.is_token
                            and candidate.hp > 0
                        ]
                        if copy_candidates:
                            copy_target = min(
                                copy_candidates,
                                key=lambda candidate: math.hypot(
                                    candidate.spec.position.row - tile.row,
                                    candidate.spec.position.col - tile.col,
                                ),
                            )
                    scale = spawn.copy_stat_scale
                    spec = SimOperator(
                        operator_id=f"{spawn.token_id}@{owner.spec.operator_id}#{token_serial}",
                        name=spawn.name,
                        is_token=True,
                        token_id=spawn.token_id,
                        owner_operator_id=owner.spec.operator_id,
                        remove_with_owner=spawn.remove_with_owner,
                        expire_at=(
                            time_s + frame_seconds(spawn.duration) if spawn.duration > 0 else -1.0
                        ),
                        hp=(copy_target.max_hp * scale if copy_target is not None else spawn.hp),
                        atk=(copy_target.atk * scale if copy_target is not None else spawn.atk),
                        defense=(
                            copy_target.defense * scale
                            if copy_target is not None
                            else spawn.defense
                        ),
                        res=(copy_target.res * scale if copy_target is not None else spawn.res),
                        block=(copy_target.block if copy_target is not None else spawn.block),
                        attack_interval=(
                            copy_target.spec.attack_interval
                            if copy_target is not None
                            else spawn.attack_interval
                        ),
                        position=tile,
                        range_offsets=(
                            copy_target.spec.range_offsets
                            if copy_target is not None
                            else (spawn.range_offsets or [(0, 0)])
                        ),
                        direction=owner.spec.direction,
                        can_hit_fly=(
                            copy_target.spec.can_hit_fly
                            if copy_target is not None
                            else spawn.can_hit_fly
                        ),
                        damage_type=(
                            copy_target.spec.damage_type
                            if copy_target is not None
                            and copy_target.spec.damage_type not in {"heal", "none"}
                            else spawn.damage_type
                        ),
                        sp_recovery=0.0,
                        dodge=spawn.dodge,
                        taunt=spawn.taunt,
                        hp_drain_ratio=spawn.hp_drain_ratio,
                        respawn_time=spawn.respawn_time,
                        auto_respawn=spawn.auto_respawn,
                        token_spawn=spawn,
                        no_attack=spawn.no_attack,
                        untargetable=spawn.untargetable,
                        no_heal=spawn.no_heal,
                        trap_radius=spawn.trap_radius,
                        trap_explode_radius=spawn.trap_explode_radius,
                        trap_damage_scale=spawn.trap_damage_scale,
                        trap_stun=spawn.trap_stun,
                        aura_atk_pct=spawn.aura_atk_pct,
                        aura_def_pct=spawn.aura_def_pct,
                        aura_damage_reduction=spawn.aura_damage_reduction,
                        aura_sp_recovery=spawn.aura_sp_recovery,
                        aura_radius=spawn.aura_radius,
                        ally_shield_ratio=spawn.ally_shield_ratio,
                        token_skill_atk_scale=spawn.skill_atk_scale,
                        token_skill_stun=spawn.skill_stun,
                        token_skill_max_targets=spawn.skill_max_targets,
                        token_on_deploy_damage=spawn.on_deploy_damage,
                        token_on_deploy_stun=spawn.on_deploy_stun,
                        token_on_deploy_radius=spawn.on_deploy_radius,
                        token_def_debuff_flat=spawn.def_debuff_flat,
                        token_def_debuff_duration=spawn.def_debuff_duration,
                    )
                    state = _make_operator_state(spec)
                    state.token_stack_max = max(1, spawn.stack_max)
                    state.token_stacks = 1
                    state.token_stack_interval = spawn.stack_interval
                    state.token_stack_block = spawn.stack_block
                    state.token_fatal_stack_loss = spawn.fatal_stack_loss
                    state.token_split_every = spawn.split_every
                    state.token_split_duration = spawn.split_duration
                    state.token_steal_atk = spawn.steal_atk
                    state.token_steal_atk_max = spawn.steal_atk_max
                    state.token_steal_def = spawn.steal_def
                    state.token_steal_def_max = spawn.steal_def_max
                    state.token_is_clone = spawn.is_clone
                    if spawn.stack_block > 0:
                        state.block = spawn.stack_block
                    operators.append(state)
                    all_states.append(state)
                    stats = token_stat(state)
                    if stats is not None:
                        stats.deployed += 1
                    if spawn.shield_ratio > 0:
                        _grant_shield(
                            state,
                            state.max_hp * spawn.shield_ratio,
                            duration=frame_seconds(spawn.shield_duration),
                            time_s=time_s,
                        )
                    if spawn.ally_shield_ratio > 0:
                        shield_amount = owner.max_hp * spawn.ally_shield_ratio
                        for ally in operators:
                            if ally is state:
                                continue
                            distance = math.hypot(
                                ally.spec.position.row - tile.row,
                                ally.spec.position.col - tile.col,
                            )
                            if distance <= spawn.aura_radius + 1e-9:
                                _grant_shield(ally, shield_amount, time_s=time_s)
                    bus.emit("spawn", side="operator", unit=state)
                    bus.emit("deploy", source=state, time=time_s)
                    combat_events.add(f"token:spawn:{spawn.token_id}")
                    if trigger == "respawn":
                        combat_events.add(f"token:respawn:{spawn.token_id}")
                    if spawn.on_deploy_radius > 0:
                        victims = [
                            enemy
                            for enemy in enemies
                            if enemy.spawn_at <= time_s + 1e-9
                            and math.hypot(
                                _current_tile(enemy).row - tile.row,
                                _current_tile(enemy).col - tile.col,
                            )
                            <= spawn.on_deploy_radius + 1e-9
                        ]
                        for enemy in victims:
                            if spawn.on_deploy_damage > 0:
                                amount = owner.atk * spawn.on_deploy_damage
                                amount = _damage(
                                    amount,
                                    _enemy_defense(enemy, time_s),
                                    enemy.res,
                                    spawn.damage_type,
                                    enemy.spec.element_res,
                                )
                                damage_enemy(
                                    owner,
                                    enemy,
                                    amount,
                                    spawn.damage_type,
                                    time_s,
                                )
                            if spawn.on_deploy_stun > 0 and enemy in enemies:
                                enemy.stun_until = max(
                                    enemy.stun_until,
                                    time_s + spawn.on_deploy_stun,
                                )
                                combat_events.add("status:stun")
                        combat_events.add("token:deploy-effect")
                    existing_count += 1

        def gain_sp_on_damage(operator: _OperatorState) -> None:
            operator.take_damage_ready = True
            if _skill_is_active(operator, time_s):
                return
            gain = operator.sp_gain_on_damage
            skill = operator.skill
            if skill is not None and skill.sp_type == "INCREASE_WHEN_TAKEN_DAMAGE":
                gain += 1.0
            _gain_sp(operator, gain, time_s)

        def damage_operator(
            source: _EnemyState | None,
            target: _OperatorState,
            amount: float,
            damage_type: str,
            time_s: float,
        ) -> float:
            if target not in operators or target.hp <= 0:
                return 0.0
            damage = _damage(
                amount,
                _operator_defense(target, time_s),
                _operator_res(target, time_s),
                damage_type,
                target.spec.element_res,
                def_ignore_flat=(_attacker_penetration(source)[0] if source is not None else 0.0),
                def_ignore_pct=(_attacker_penetration(source)[1] if source is not None else 0.0),
                res_ignore_flat=(_attacker_penetration(source)[2] if source is not None else 0.0),
                res_ignore_pct=(_attacker_penetration(source)[3] if source is not None else 0.0),
            )
            damage *= _operator_damage_taken_mult(target)
            damage *= max(0.0, 1.0 - target.bond_doc_res)
            damage *= _elemental_scale(target, damage_type)
            damage_event = bus.emit(
                "before_damage",
                source=source,
                target=target,
                amount=damage,
                damage_type=damage_type,
            )
            damage = 0.0 if damage_event.cancelled else float(damage_event.get("amount", damage))
            hp_damage, _absorbed = _incoming_injury(
                target,
                damage,
                damage_type,
                time_s,
                rng,
                combat_events,
            )
            target.hp -= hp_damage
            record_operator_damage_taken(target, hp_damage)
            if source is not None:
                record_enemy_damage(source, hp_damage)
            bus.emit(
                "damaged",
                source=source,
                target=target,
                amount=hp_damage,
                damage_type=damage_type,
            )
            if hp_damage > 0:
                gain_sp_on_damage(target)
            if target.hp <= 1e-9:
                handle_lethal(target, source, time_s)
            return hp_damage

        def element_gauge_max(target: _OperatorState | _EnemyState) -> float:
            if isinstance(target, _EnemyState) and target.spec.rank.upper() in {
                "BOSS",
                "LEADER",
            }:
                return 2000.0
            return 1000.0

        def element_burst(
            target: _OperatorState | _EnemyState,
            element: str,
            time_s: float,
            source: _OperatorState | _EnemyState | None = None,
        ) -> None:
            durations = {
                "burn": 10.0,
                "neural": 10.0,
                "apoptosis": 15.0,
                "erosion": 10.0 if isinstance(target, _OperatorState) else 8.0,
                "necrosis": 12.0,
            }
            duration = durations.get(element, 10.0)
            recover_speed = getattr(target, "element_burst_recover_speed", 0.0)
            if isinstance(source, _OperatorState):
                recover_speed += source.element_burst_recover_speed
                skill = source.skill
                if skill is not None and _skill_is_active(source, time_s):
                    recover_speed += skill.element_burst_recover_speed
                    if skill.element_burst_duration > 0:
                        duration = skill.element_burst_duration
            elif isinstance(source, _EnemyState):
                recover_speed += source.element_burst_recover_speed
            duration /= max(0.1, 1.0 + max(0.0, recover_speed))
            target.element_burst_until = time_s + duration
            target.element_burst_element = element
            combat_events.add(f"element:burst:{element}")
            if isinstance(target, _OperatorState):
                if element == "burn":
                    _apply_status_record(target, "burn_res_down", 10.0, time_s, value=20.0)
                    damage_operator(None, target, 1200.0, "arts", time_s)
                elif element == "neural":
                    _apply_status_record(target, "stun", duration, time_s)
                    damage_operator(None, target, 1000.0, "true", time_s)
                elif element == "apoptosis":
                    _apply_status_record(target, "silence", duration, time_s)
                    element_dots.append(
                        _ElementDot(
                            target=target,
                            element=element,
                            amount=100.0,
                            damage_type="arts",
                            until=time_s + duration,
                            next_tick=time_s + 1.0,
                            interval=1.0,
                        )
                    )
                elif element == "erosion":
                    target.defense = max(0.0, target.defense - 100.0)
                    damage_operator(None, target, 800.0, "phys", time_s)
                elif element == "necrosis":
                    _apply_status_record(target, "weaken", duration, time_s, value=0.8)
                    element_dots.append(
                        _ElementDot(
                            target=target,
                            element=element,
                            amount=100.0,
                            damage_type="true",
                            until=time_s + duration,
                            next_tick=time_s + 1.0,
                            interval=1.0,
                        )
                    )
                return
            if element == "burn":
                _apply_status_record(target, "burn_res_down", 10.0, time_s, value=20.0)
                damage_enemy(
                    None,
                    target,
                    _damage(7000.0, 0.0, 0.0, "elemental", target.spec.element_res),
                    "elemental",
                    time_s,
                )
            elif element == "neural":
                _apply_status_record(
                    target,
                    "palsy",
                    15.0,
                    time_s,
                    value=3.0,
                    stacks=3,
                    max_stacks=3,
                )
                damage_enemy(
                    None,
                    target,
                    _damage(6000.0, 0.0, 0.0, "elemental", target.spec.element_res),
                    "elemental",
                    time_s,
                )
            elif element == "apoptosis":
                _apply_status_record(target, "weaken", duration, time_s, value=0.5)
                element_dots.append(
                    _ElementDot(
                        target=target,
                        element=element,
                        amount=800.0,
                        damage_type="elemental",
                        until=time_s + duration,
                        next_tick=time_s + 1.0,
                        interval=1.0,
                    )
                )
            elif element == "erosion":
                target.defense = max(0.0, target.defense - 120.0)
                damage_enemy(
                    None,
                    target,
                    _damage(5000.0, 0.0, 0.0, "elemental", target.spec.element_res),
                    "elemental",
                    time_s,
                )
            elif element == "necrosis":
                _apply_status_record(target, "weaken", duration, time_s, value=0.8)
                element_dots.append(
                    _ElementDot(
                        target=target,
                        element=element,
                        amount=100.0,
                        damage_type="true",
                        until=time_s + duration,
                        next_tick=time_s + 1.0,
                        interval=1.0,
                    )
                )

        def apply_element_gauge(
            target: _OperatorState | _EnemyState,
            element: str,
            amount: float,
            time_s: float,
            source: _OperatorState | _EnemyState | None = None,
            *,
            heal: bool = False,
        ) -> float:
            element = element.lower()
            if element not in {"burn", "neural", "apoptosis", "erosion", "necrosis"}:
                return 0.0
            if time_s + 1e-9 < target.element_burst_until:
                return 0.0
            if heal:
                before = target.element_gauges.get(element, 0.0)
                after = max(0.0, before - max(0.0, amount))
                target.element_gauges[element] = after
                if before > after:
                    combat_events.add(f"element:heal:{element}")
                return before - after
            resist = (
                target.spec.element_gauge_resist
                + getattr(target, "element_gauge_resist", 0.0)
                + getattr(target, "aura_element_gauge_resist", 0.0)
            )
            resist = max(0.0, min(100.0, resist))
            damage_mult = getattr(source, "element_damage_mult", 1.0) if source else 1.0
            gain = (
                max(0.0, amount)
                * target.spec.element_taken_mult
                * max(0.0, damage_mult)
                * max(0.05, 1.0 - resist / 100.0)
            )
            if gain <= 0:
                return 0.0
            current = target.element_gauges.get(element, 0.0)
            maximum = element_gauge_max(target)
            target.element_gauges[element] = min(maximum, current + gain)
            combat_events.add(f"element:{element}")
            if target.element_gauges[element] >= maximum - 1e-9:
                element_burst(target, element, time_s, source)
            return gain

        def _enemy_is_seed(enemy: _EnemyState) -> bool:
            """枯朽之种: a flying token that dives into the nearest operator."""

            return enemy.spec.enemy_id == "enemy_1269_nhfly"

        def advance_seed(enemy: _EnemyState, time_s: float, dt: float) -> None:
            target = enemy.seed_target
            if target is not None and target.hp > 0 and target in operators:
                enemy.seed_row = float(target.spec.position.row)
                enemy.seed_col = float(target.spec.position.col)
            delta_row = enemy.seed_row - enemy.row
            delta_col = enemy.seed_col - enemy.col
            distance = math.hypot(delta_row, delta_col)
            step = 10.0 * dt
            if distance > step + 1e-9:
                enemy.row += delta_row / distance * step
                enemy.col += delta_col / distance * step
                return
            if target is not None and target.hp > 0 and target in operators:
                damage_operator(enemy, target, enemy.seed_atk, "phys", time_s)
            combat_events.add("enemy-skill:SeedDive:hit")
            kill(enemy)

        def start_seed_dive(enemy: _EnemyState, time_s: float) -> bool:
            if enemy.seed_target is not None:
                return False
            reach = max(0.1, enemy.spec.range_radius or 2.0)
            candidates = [
                ally
                for ally in operators
                if ally.hp > 0
                and math.hypot(
                    ally.spec.position.row - enemy.row,
                    ally.spec.position.col - enemy.col,
                )
                <= reach + 1e-9
            ]
            if not candidates:
                return False
            target = min(
                candidates,
                key=lambda ally: math.hypot(
                    ally.spec.position.row - enemy.row,
                    ally.spec.position.col - enemy.col,
                ),
            )
            enemy.seed_target = target
            enemy.seed_atk = _enemy_attack_power(enemy, time_s)
            enemy.seed_row = float(target.spec.position.row)
            enemy.seed_col = float(target.spec.position.col)
            enemy.hold_until = float("inf")
            enemy.invulnerable_until = float("inf")
            enemy.unblockable_until = float("inf")
            enemy.hidden_until = float("inf")
            combat_events.add("enemy-skill:SeedDive")
            return True

        def _enemy_bombd(enemy: _EnemyState) -> bool:
            return any(skill.prefab_key == "boomb" for skill in enemy.spec.skills)

        def schedule_bomb(enemy: _EnemyState, time_s: float) -> None:
            if not _enemy_bombd(enemy):
                return
            if enemy.bomb_release_at >= 0 or enemy.bomb_land_at >= 0 or enemy.bomb_done_at >= 0:
                return
            for index, skill in enumerate(enemy.spec.skills):
                if skill.prefab_key != "boomb":
                    continue
                if time_s + 1e-9 < enemy.skill_next[index]:
                    return
                reach = max(0.1, enemy.spec.range_radius or 2.0)
                candidates = [
                    ally
                    for ally in operators
                    if ally.hp > 0
                    and math.hypot(
                        ally.spec.position.row - enemy.row,
                        ally.spec.position.col - enemy.col,
                    )
                    <= reach + 1e-9
                ]
                if not candidates:
                    return
                target = min(
                    candidates,
                    key=lambda ally: math.hypot(
                        ally.spec.position.row - enemy.row,
                        ally.spec.position.col - enemy.col,
                    ),
                )
                enemy.bomb_release_at = time_s + 8.0 / 30.0
                enemy.bomb_target = target
                enemy.bomb_atk = _enemy_attack_power(enemy, time_s) * max(0.0, skill.atk_scale)
                enemy.bomb_skill_index = index
                enemy.hold_until = max(enemy.hold_until, time_s + 2.0)
                enemy.disarm_until = max(enemy.disarm_until, time_s + 2.0)
                enemy.skill_next[index] = float("inf")  # the bomb is one-shot
                combat_events.add("enemy-skill:boomb:cast")
                return

        def release_bomb(enemy: _EnemyState, time_s: float) -> None:
            enemy.bomb_release_at = -1.0
            target = enemy.bomb_target
            if target is None or target.hp <= 0 or target not in operators:
                enemy.bomb_target = None
                enemy.hold_until = time_s
                return
            tile = target.spec.position
            enemy.bomb_row = tile.row
            enemy.bomb_col = tile.col
            distance = math.hypot(tile.row - enemy.row, tile.col - enemy.col)
            enemy.bomb_land_at = time_s + max(0.0, distance) / 5.0
            combat_events.add("enemy-skill:boomb:release")

        def land_bomb(enemy: _EnemyState, time_s: float) -> None:
            enemy.bomb_land_at = -1.0
            target = enemy.bomb_target
            enemy.bomb_target = None
            if target is not None and target.hp > 0:
                damage_operator(enemy, target, enemy.bomb_atk, "phys", time_s)
            for ally in list(operators):
                if ally is target or ally.hp <= 0:
                    continue
                distance = max(
                    abs(ally.spec.position.row - enemy.bomb_row),
                    abs(ally.spec.position.col - enemy.bomb_col),
                )
                if distance <= 1:
                    damage_operator(enemy, ally, enemy.bomb_atk, "phys", time_s)
                    combat_events.add("enemy-skill:boomb:splash")
            enemy.bomb_done_at = time_s + 0.667
            combat_events.add("enemy-skill:boomb:land")

        def finish_bomb(enemy: _EnemyState, time_s: float) -> None:
            enemy.bomb_done_at = -1.0
            enemy.hold_until = time_s
            enemy.speed *= 2.0
            combat_events.add("enemy-skill:boomb:finish")

        def cancel_bomb(enemy: _EnemyState, time_s: float) -> None:
            enemy.bomb_release_at = -1.0
            enemy.bomb_target = None
            enemy.hold_until = time_s
            if enemy.bomb_skill_index >= 0:
                enemy.skill_next[enemy.bomb_skill_index] = time_s + 1.0
                enemy.bomb_skill_index = -1
            combat_events.add("enemy-skill:boomb:cancel")

        def cross_aligned(
            enemy: _EnemyState,
            dir_row: int = 0,
            dir_col: int = 0,
        ) -> list[tuple[float, _OperatorState]]:
            """Allies in the same row/column within the 6-tile cross reach."""

            out: list[tuple[float, _OperatorState]] = []
            for ally in operators:
                if ally.hp <= 0:
                    continue
                delta_row = ally.spec.position.row - enemy.row
                delta_col = ally.spec.position.col - enemy.col
                if abs(delta_row) >= 0.5 and abs(delta_col) >= 0.5:
                    continue
                distance = math.hypot(delta_row, delta_col)
                if distance > 6.0 + 1e-9:
                    continue
                actual_row = 0 if abs(delta_row) < 0.5 else (1 if delta_row > 0 else -1)
                actual_col = 0 if abs(delta_col) < 0.5 else (1 if delta_col > 0 else -1)
                if dir_row and actual_row != dir_row:
                    continue
                if dir_col and actual_col != dir_col:
                    continue
                out.append((distance, ally))
            out.sort(key=lambda item: item[0])
            return out

        def schedule_cross(enemy: _EnemyState, time_s: float) -> bool:
            if time_s + 1e-6 < enemy.next_attack:
                return False
            for index, skill in enumerate(enemy.spec.skills):
                if skill.prefab_key != "CrossAttack":
                    continue
                if time_s + 1e-9 < enemy.skill_next[index]:
                    continue
                candidates = cross_aligned(enemy)
                if not candidates:
                    continue
                target = candidates[0][1]
                delta_row = target.spec.position.row - enemy.row
                delta_col = target.spec.position.col - enemy.col
                enemy.cross_shot_at = time_s + 1.4
                enemy.cross_dir_row = 0 if abs(delta_row) < 0.5 else (1 if delta_row > 0 else -1)
                enemy.cross_dir_col = 0 if abs(delta_col) < 0.5 else (1 if delta_col > 0 else -1)
                enemy.cross_atk_scale = max(0.0, skill.atk_scale)
                enemy.cross_stun = max(0.0, skill.stun)
                enemy.hold_until = time_s + 2.5
                enemy.disarm_until = max(enemy.disarm_until, time_s + 2.5)
                cooldown = frame_seconds(max(0.0, skill.cooldown))
                enemy.skill_next[index] = time_s + 2.5 + cooldown
                # The crossbow cast is this attack turn: the next normal attack
                # waits for the 2.5 s cast and the skill's cooldown.
                enemy.next_attack = max(enemy.next_attack, time_s + 2.5 + cooldown)
                combat_events.add("enemy-skill:CrossAttack:aim")
                return True
            return False

        def resolve_cross(enemy: _EnemyState, time_s: float) -> None:
            enemy.cross_shot_at = -1.0
            if enemy.hp <= 0 or _enemy_hard_disabled(enemy, time_s):
                return
            candidates = cross_aligned(enemy, enemy.cross_dir_row, enemy.cross_dir_col)
            if not candidates:
                return
            target = candidates[0][1]
            raw = _enemy_attack_power(enemy, time_s) * enemy.cross_atk_scale
            damage_operator(enemy, target, raw, "arts", time_s)
            if target.hp > 0 and enemy.cross_stun > 0:
                target.stun_until = max(target.stun_until, time_s + enemy.cross_stun)
                combat_events.add("status:stun")
            combat_events.add("enemy-skill:CrossAttack:shot")

        def schedule_blast(
            enemy: _EnemyState,
            *,
            at: float,
            row: float,
            col: float,
            radius: float,
            atk: float,
            damage_type: str,
            prefab: str,
            cross: bool = False,
        ) -> None:
            enemy.skill_blasts.append(
                _EnemyBlast(
                    at=at,
                    row=row,
                    col=col,
                    radius=max(0.0, radius),
                    atk=max(0.0, atk),
                    damage_type=damage_type,
                    prefab=prefab,
                    cross=cross,
                )
            )

        def resolve_skill_blast(enemy: _EnemyState, blast: _EnemyBlast, time_s: float) -> bool:
            hit = False
            for ally in list(operators):
                if ally.hp <= 0:
                    continue
                delta_row = abs(ally.spec.position.row - blast.row)
                delta_col = abs(ally.spec.position.col - blast.col)
                if blast.cross:
                    inside = delta_row + delta_col <= blast.radius + 1e-9
                else:
                    inside = math.hypot(delta_row, delta_col) <= blast.radius + 1e-9
                if not inside:
                    continue
                damage_operator(enemy, ally, blast.atk, blast.damage_type, time_s)
                hit = True
            combat_events.add(f"enemy-skill:{blast.prefab}:hit")
            if not hit:
                combat_events.add(f"enemy-skill:{blast.prefab}:miss")
            return hit

        def advance_skill_blasts(enemy: _EnemyState, time_s: float) -> bool:
            """Resolve every due one-shot blast; a pending blast pauses nothing."""

            if not enemy.skill_blasts:
                return False
            due = [blast for blast in enemy.skill_blasts if blast.at <= time_s + 1e-9]
            if not due:
                return False
            enemy.skill_blasts = [blast for blast in enemy.skill_blasts if blast.at > time_s + 1e-9]
            for blast in due:
                resolve_skill_blast(enemy, blast, time_s)
            return True

        def aligned_bomb_target(
            enemy: _EnemyState,
            reach: float,
        ) -> _OperatorState | None:
            """Nearest living operator in the enemy's row or column."""

            candidates: list[tuple[float, _OperatorState]] = []
            for ally in operators:
                if ally.hp <= 0 or ally.spec.untargetable:
                    continue
                delta_row = abs(ally.spec.position.row - enemy.row)
                delta_col = abs(ally.spec.position.col - enemy.col)
                if delta_row >= 0.5 and delta_col >= 0.5:
                    continue
                distance = math.hypot(delta_row, delta_col)
                if distance > reach + 1e-9:
                    continue
                candidates.append((distance, ally))
            if not candidates:
                return None
            candidates.sort(key=lambda item: (item[0], item[1].spec.aggro_seq))
            return candidates[0][1]

        def schedule_drift_sand(enemy: _EnemyState, time_s: float) -> bool:
            """DriftSand: 800 physical to the highest-max-HP operator + plus-cross."""

            if time_s + 1e-9 < enemy.silence_until:
                return False
            for index, skill in enumerate(enemy.spec.skills):
                if skill.prefab_key != "DriftSand":
                    continue
                if time_s + 1e-9 < enemy.skill_next[index]:
                    continue
                candidates = [
                    ally for ally in operators if ally.hp > 0 and not ally.spec.untargetable
                ]
                if not candidates:
                    return False
                target = max(
                    candidates,
                    key=lambda ally: (ally.max_hp, -ally.spec.aggro_seq),
                )
                schedule_blast(
                    enemy,
                    at=time_s,
                    row=target.spec.position.row,
                    col=target.spec.position.col,
                    radius=1.0,
                    atk=max(0.0, skill.damage),
                    damage_type="phys",
                    prefab="DriftSand",
                    cross=True,
                )
                enemy.skill_next[index] = time_s + frame_seconds(max(0.0, skill.cooldown))
                combat_events.add("enemy-skill:DriftSand:cast")
                return True
            return False

        def schedule_c4(enemy: _EnemyState, time_s: float) -> bool:
            """C4: 1.8x ATK physical blast after a 1 s fuse.

            ``bb.range_radius`` is the target-selection radius, not the blast
            size; the blast radius is 1.0.  W's sub-50% double-charge branch is
            intentionally not modeled.
            """

            if time_s + 1e-9 < enemy.silence_until:
                return False
            for index, skill in enumerate(enemy.spec.skills):
                if skill.prefab_key != "C4":
                    continue
                if time_s + 1e-9 < enemy.skill_next[index]:
                    continue
                reach = max(
                    0.1,
                    float(skill.bb.get("range_radius") or enemy.spec.range_radius or 2.5),
                )
                candidates = [
                    ally
                    for ally in operators
                    if ally.hp > 0
                    and not ally.spec.untargetable
                    and math.hypot(
                        ally.spec.position.row - enemy.row,
                        ally.spec.position.col - enemy.col,
                    )
                    <= reach + 1e-9
                ]
                if not candidates:
                    enemy.skill_next[index] = time_s + frame_seconds(0.5)
                    return False
                target = min(
                    candidates,
                    key=lambda ally: (
                        math.hypot(
                            ally.spec.position.row - enemy.row,
                            ally.spec.position.col - enemy.col,
                        ),
                        ally.spec.aggro_seq,
                    ),
                )
                fuse = max(0.0, float(skill.bb.get("fuse_time") or 1.0))
                schedule_blast(
                    enemy,
                    at=time_s + fuse,
                    row=target.spec.position.row,
                    col=target.spec.position.col,
                    radius=max(0.0, float(skill.bb.get("blast_radius") or 1.0)),
                    atk=_enemy_attack_power(enemy, time_s) * max(0.0, skill.atk_scale),
                    damage_type="phys",
                    prefab="C4",
                )
                enemy.skill_next[index] = time_s + frame_seconds(max(0.0, skill.cooldown))
                combat_events.add("enemy-skill:C4:cast")
                return True
            return False

        def schedule_cross_bomb(enemy: _EnemyState, time_s: float) -> bool:
            """CrossBomb: two 0.5x ATK physical shots 0.3 s apart on one line."""

            if time_s + 1e-9 < enemy.silence_until:
                return False
            for index, skill in enumerate(enemy.spec.skills):
                if skill.prefab_key != "CrossBomb":
                    continue
                if time_s + 1e-9 < enemy.skill_next[index]:
                    continue
                reach = max(0.0, float(skill.bb.get("projectile_range") or 1.1))
                target = aligned_bomb_target(enemy, reach)
                if target is None:
                    return False
                shots = max(1, int(skill.bb.get("times") or 1))
                interval = 0.3
                atk = _enemy_attack_power(enemy, time_s) * max(0.0, skill.atk_scale)
                for shot in range(shots):
                    schedule_blast(
                        enemy,
                        at=time_s + shot * interval,
                        row=target.spec.position.row,
                        col=target.spec.position.col,
                        radius=0.0,
                        atk=atk,
                        damage_type="phys",
                        prefab="CrossBomb",
                    )
                enemy.skill_next[index] = (
                    time_s + (shots - 1) * interval + frame_seconds(max(0.0, skill.cooldown))
                )
                combat_events.add("enemy-skill:CrossBomb:cast")
                return True
            return False

        def trigger_bomb_volley(enemy: _EnemyState, time_s: float) -> None:
            """Bomb: first damage while unblocked fires four cardinal 2x bombs.

            Partial approximation: the projectile is treated as landing on the
            adjacent cardinal tile after ``projectile_range / speed`` seconds;
            the post-trigger movement-speed/mass change is not modeled.
            """

            if enemy.bomb_volley_used:
                return
            for skill in enemy.spec.skills:
                if skill.prefab_key != "Bomb":
                    continue
                enemy.bomb_volley_used = True
                reach = max(0.0, float(skill.bb.get("projectile_range") or 1.1))
                travel = reach / max(1e-6, ENEMY_PROJECTILE_SPEED)
                atk = _enemy_attack_power(enemy, time_s) * max(0.0, skill.atk_scale)
                row = round(enemy.row)
                col = round(enemy.col)
                for delta_row, delta_col in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    schedule_blast(
                        enemy,
                        at=time_s + travel,
                        row=row + delta_row,
                        col=col + delta_col,
                        radius=0.5,
                        atk=atk,
                        damage_type="phys",
                        prefab="Bomb",
                    )
                combat_events.add("enemy-skill:Bomb:trigger")
                return

        def note_enemy_first_damage(enemy: _EnemyState, time_s: float) -> None:
            """Reactive hooks shared by every operator damage path.

            * ``Bomb`` — first damage while unblocked fires the cardinal volley.
            * ``M0SpeedUp.*`` (吉兆飞鳞) — the first damage taken grants the
              ``M0SpeedUp.move_speed`` multiplier for ``M0SpeedUp.duration`` s.
              Upstream never applies it in 晕眩模式; the stun mode itself is not
              modelled, so the buff is granted directly.
            * ``M1SpeedUp.*`` is the 搬运模式 layer (carrying a 寻险水手) and
              stays unsupported: the carrying checkpoint/mode is absent.
            """

            if not enemy.first_damage_speed_up_used:
                values = _enemy_talent_values(enemy)
                duration = max(
                    0.0,
                    values.get("M0SpeedUp.duration", values.get("M1SpeedUp.duration", 0.0)),
                )
                multiplier = max(
                    1.0,
                    values.get(
                        "M0SpeedUp.move_speed",
                        values.get("M1SpeedUp.move_speed", 1.0),
                    ),
                )
                if duration > 0 and multiplier > 1.0:
                    enemy.first_damage_speed_up_used = True
                    enemy.speed_up_until = time_s + frame_seconds(duration)
                    enemy.speed_up_mult = multiplier
                    mode = "M0" if "M0SpeedUp.duration" in values else "M1"
                    combat_events.add(f"enemy:speed-up:{mode}")
            if enemy.blocked_by is None and _enemy_has_prefab(enemy, "Bomb"):
                trigger_bomb_volley(enemy, time_s)

        def schedule_delayed(
            enemy: _EnemyState,
            time_s: float,
            *,
            delay: float,
            atk: float,
            damage_type: str,
            cancel_on_stun: bool,
        ) -> None:
            enemy.delayed_at = time_s + delay
            enemy.delayed_atk = atk
            enemy.delayed_damage_type = damage_type
            enemy.delayed_cancel_on_stun = cancel_on_stun
            enemy.hold_until = max(enemy.hold_until, time_s + delay)
            enemy.disarm_until = max(enemy.disarm_until, time_s + delay)

        def resolve_delayed(enemy: _EnemyState, time_s: float) -> None:
            enemy.delayed_at = -1.0
            if enemy.delayed_cancel_on_stun and _enemy_disabled(enemy, time_s):
                enemy.delayed_targets = []
                enemy.hold_until = time_s
                combat_events.add("enemy-skill:delayed:cancel")
                return
            targets = list(enemy.delayed_targets)
            enemy.delayed_targets = []
            enemy.hold_until = time_s
            for target, row, col in targets:
                for ally in list(operators):
                    if ally.hp <= 0:
                        continue
                    distance = abs(ally.spec.position.row - row) + abs(ally.spec.position.col - col)
                    if ally is target or distance <= 1:
                        damage_operator(
                            enemy,
                            ally,
                            enemy.delayed_atk,
                            enemy.delayed_damage_type,
                            time_s,
                        )
            combat_events.add("enemy-skill:delayed:hit")

        def advance_chimera(enemy: _EnemyState, time_s: float) -> None:
            if not enemy.chimera_active:
                if enemy.hp + 1e-9 < enemy.max_hp and _enemy_has_prefab(enemy, "triggerAnim"):
                    enemy.chimera_active = True
                    enemy.chimera_next = time_s
                    combat_events.add("boss:chimera:activate")
                else:
                    return
            if time_s + 1e-9 < enemy.chimera_next:
                return
            enemy.chimera_next += 0.5
            for ally in list(operators):
                if ally.hp <= 0:
                    continue
                if (
                    math.hypot(
                        ally.spec.position.row - enemy.row,
                        ally.spec.position.col - enemy.col,
                    )
                    <= 1.2 + 1e-9
                ):
                    damage_operator(enemy, ally, 50.0, "true", time_s)
                    combat_events.add("boss:chimera:aura")

        def schedule_shield_burst(enemy: _EnemyState, time_s: float) -> bool:
            if enemy.shield_burst_at >= 0 or time_s + 1e-6 < enemy.next_attack:
                return False
            for index, skill in enumerate(enemy.spec.skills):
                if skill.prefab_key not in {"ShieldBurst", "ShieldBurstReborn"}:
                    continue
                if time_s + 1e-9 < enemy.skill_next[index]:
                    return False
                duration = max(0.0, float(skill.bb.get("duration") or 0.0))
                radius = max(0.0, float(skill.bb.get("range_radius") or 0.0))
                dynamic = max(0.0, float(skill.bb.get("dynamic") or 0.0))
                _grant_shield(
                    enemy,
                    dynamic,
                    duration=frame_seconds(duration),
                    time_s=time_s,
                )
                enemy.shield_burst_at = time_s + duration
                enemy.shield_burst_atk = _enemy_attack_power(enemy, time_s) * max(
                    0.0, skill.atk_scale
                )
                enemy.shield_burst_radius = radius
                cooldown = frame_seconds(max(0.0, skill.cooldown))
                enemy.skill_next[index] = time_s + duration + cooldown
                enemy.next_attack = max(enemy.next_attack, time_s + duration + cooldown)
                combat_events.add("enemy-skill:ShieldBurst")
                return True
            return False

        def advance_shield_burst(enemy: _EnemyState, time_s: float) -> bool:
            if enemy.shield_burst_at < 0:
                return False
            if time_s + 1e-9 < enemy.shield_burst_at:
                return True
            enemy.shield_burst_at = -1.0
            if enemy.hp > 0:
                for ally in list(operators):
                    if ally.hp <= 0:
                        continue
                    if (
                        math.hypot(
                            ally.spec.position.row - enemy.row,
                            ally.spec.position.col - enemy.col,
                        )
                        <= enemy.shield_burst_radius + 1e-9
                    ):
                        damage_operator(
                            enemy,
                            ally,
                            enemy.shield_burst_atk,
                            "arts",
                            time_s,
                        )
                combat_events.add("enemy-skill:ShieldBurst:burst")
            return True

        def schedule_rush(enemy: _EnemyState, time_s: float) -> bool:
            if enemy.blocked_by is not None:
                return False
            for index, skill in enumerate(enemy.spec.skills):
                if skill.prefab_key != "Rush":
                    continue
                if time_s + 1e-9 < enemy.skill_next[index]:
                    return False
                reach = max(0.1, float(skill.bb.get("range_radius") or 1.5))
                if not any(
                    ally.hp > 0
                    and not ally.spec.flying
                    and math.hypot(
                        ally.spec.position.row - enemy.row,
                        ally.spec.position.col - enemy.col,
                    )
                    <= reach + 1e-9
                    for ally in operators
                ):
                    return False
                duration = max(0.0, float(skill.bb.get("duration") or 0.0))
                enemy.rush_until = time_s + duration
                enemy.rush_mult = 1.0 + max(0.0, float(skill.bb.get("move_speed") or 0.0))
                enemy.skill_next[index] = (
                    time_s + duration + frame_seconds(max(0.0, skill.cooldown))
                )
                combat_events.add("enemy-skill:Rush")
                return True
            return False

        def schedule_blink(enemy: _EnemyState, time_s: float) -> bool:
            if enemy.blocked_by is None:
                return False
            for index, skill in enumerate(enemy.spec.skills):
                if skill.prefab_key not in {"blink", "Blink"}:
                    continue
                if time_s + 1e-9 < enemy.skill_next[index]:
                    return False
                distance = max(0.0, float(skill.bb.get("dist") or 1.5))
                release(enemy)
                enemy.progress = min(
                    float(len(enemy.spec.path) - 1),
                    enemy.progress + distance,
                )
                enemy.off_path = False
                enemy.repath.clear()
                enemy.repath_index = 0
                tile = enemy.spec.path[int(enemy.progress)]
                enemy.row = float(tile.row)
                enemy.col = float(tile.col)
                enemy.invulnerable_until = max(enemy.invulnerable_until, time_s + 1.0)
                enemy.unblockable_until = max(enemy.unblockable_until, time_s + 1.0)
                enemy.skill_next[index] = time_s + frame_seconds(max(0.0, skill.cooldown))
                combat_events.add("enemy-skill:blink")
                return True
            return False

        def schedule_triple(enemy: _EnemyState, time_s: float) -> bool:
            if enemy.delayed_at >= 0 or time_s + 1e-6 < enemy.next_attack:
                return False
            for index, skill in enumerate(enemy.spec.skills):
                if skill.prefab_key != "TripleAttack":
                    continue
                if time_s + 1e-9 < enemy.skill_next[index]:
                    return False
                reach = max(0.1, enemy.spec.range_radius or 2.5)
                candidates = [
                    ally
                    for ally in operators
                    if ally.hp > 0
                    and math.hypot(
                        ally.spec.position.row - enemy.row,
                        ally.spec.position.col - enemy.col,
                    )
                    <= reach + 1e-9
                ]
                if not candidates:
                    return False
                candidates.sort(key=lambda ally: (ally.taunt, ally.spec.aggro_seq), reverse=True)
                selected = candidates[:3]
                enemy.delayed_targets = [
                    (ally, ally.spec.position.row, ally.spec.position.col) for ally in selected
                ]
                delay = max(0.0, float(skill.bb.get("dekght_2[aoe].interval") or 0.0))
                atk = _enemy_attack_power(enemy, time_s) * max(
                    0.0, float(skill.bb.get("dekght_2[aoe].atk_scale") or skill.atk_scale)
                )
                schedule_delayed(
                    enemy,
                    time_s,
                    delay=delay,
                    atk=atk,
                    damage_type="arts",
                    cancel_on_stun=False,
                )
                cooldown = frame_seconds(max(0.0, skill.cooldown))
                enemy.skill_next[index] = time_s + delay + cooldown
                enemy.next_attack = max(enemy.next_attack, time_s + delay + cooldown)
                combat_events.add("enemy-skill:TripleAttack:cast")
                return True
            return False

        def schedule_charge(enemy: _EnemyState, time_s: float) -> bool:
            if enemy.delayed_at >= 0 or time_s + 1e-6 < enemy.next_attack:
                return False
            if enemy.blocked_by is None:
                return False
            for index, skill in enumerate(enemy.spec.skills):
                if skill.prefab_key != "ChargeAttack":
                    continue
                if time_s + 1e-9 < enemy.skill_next[index]:
                    return False
                target = enemy.blocked_by
                enemy.delayed_targets = [
                    (target, target.spec.position.row, target.spec.position.col)
                ]
                delay = max(0.0, float(skill.bb.get("duration") or 4.0))
                atk = _enemy_attack_power(enemy, time_s) * max(
                    0.0,
                    float(skill.bb.get("dekght[aoe].atk_scale") or skill.atk_scale),
                )
                schedule_delayed(
                    enemy,
                    time_s,
                    delay=delay,
                    atk=atk,
                    damage_type="phys",
                    cancel_on_stun=True,
                )
                cooldown = frame_seconds(max(0.0, skill.cooldown))
                enemy.skill_next[index] = time_s + delay + cooldown
                enemy.next_attack = max(enemy.next_attack, time_s + delay + cooldown)
                combat_events.add("enemy-skill:ChargeAttack:cast")
                return True
            return False

        def schedule_deatheye(enemy: _EnemyState, time_s: float) -> bool:
            if enemy.deatheye_target is not None:
                return False
            if time_s + 1e-6 < enemy.next_attack:
                return False
            for index, skill in enumerate(enemy.spec.skills):
                if skill.prefab_key != "DeathEye":
                    continue
                if time_s + 1e-9 < enemy.skill_next[index]:
                    return False
                reach = max(0.1, enemy.spec.range_radius or 2.5)
                candidates = [
                    ally
                    for ally in operators
                    if ally.hp > 0
                    and math.hypot(
                        ally.spec.position.row - enemy.row,
                        ally.spec.position.col - enemy.col,
                    )
                    <= reach + 1e-9
                ]
                if not candidates:
                    return False
                target = max(candidates, key=lambda ally: (ally.taunt, ally.spec.aggro_seq))
                duration = max(0.0, float(skill.bb.get("hit_duration") or 0.0))
                enemy.deatheye_target = target
                enemy.deatheye_until = time_s + duration
                enemy.deatheye_next = time_s + 1.0
                enemy.deatheye_skill_index = index
                enemy.hold_until = max(enemy.hold_until, time_s + duration)
                enemy.disarm_until = max(enemy.disarm_until, time_s + duration)
                cooldown = frame_seconds(max(0.0, skill.cooldown))
                enemy.skill_next[index] = time_s + duration + cooldown
                enemy.next_attack = max(enemy.next_attack, time_s + duration + cooldown)
                combat_events.add("enemy-skill:DeathEye:cast")
                return True
            return False

        def advance_deatheye(enemy: _EnemyState, time_s: float) -> bool:
            target = enemy.deatheye_target
            if target is None:
                return False
            index = enemy.deatheye_skill_index
            skill = enemy.spec.skills[index] if 0 <= index < len(enemy.spec.skills) else None
            if (
                skill is None
                or target not in operators
                or target.hp <= 0
                or _enemy_disabled(enemy, time_s)
            ):
                enemy.deatheye_target = None
                enemy.hold_until = time_s
                combat_events.add("enemy-skill:DeathEye:cancel")
                return True
            if time_s + 1e-9 >= enemy.deatheye_next:
                enemy.deatheye_next += 1.0
                damage_operator(
                    enemy,
                    target,
                    _enemy_attack_power(enemy, time_s) * max(0.0, skill.atk_scale),
                    "arts",
                    time_s,
                )
                if time_s + 1e-9 >= enemy.deatheye_until:
                    burst = _enemy_attack_power(enemy, time_s) * max(
                        0.0, float(skill.bb.get("ep_damage_ratio") or 0.0)
                    )
                    for ally in list(operators):
                        if ally.hp <= 0:
                            continue
                        distance = max(
                            abs(ally.spec.position.row - target.spec.position.row),
                            abs(ally.spec.position.col - target.spec.position.col),
                        )
                        if ally is target or distance <= 1:
                            apply_element_gauge(ally, "apoptosis", burst, time_s)
                    enemy.deatheye_target = None
                    enemy.hold_until = time_s
                    combat_events.add("enemy-skill:DeathEye:burst")
            return True

        def schedule_cannon(enemy: _EnemyState, time_s: float) -> bool:
            if enemy.cannon_until >= 0:
                return False
            if time_s + 1e-6 < enemy.next_attack:
                return False
            for index, skill in enumerate(enemy.spec.skills):
                if skill.prefab_key != "Cannon":
                    continue
                if time_s + 1e-9 < enemy.skill_next[index]:
                    return False
                reach = max(0.1, enemy.spec.range_radius or 3.0)
                candidates = [
                    ally
                    for ally in operators
                    if ally.hp > 0
                    and math.hypot(
                        ally.spec.position.row - enemy.row,
                        ally.spec.position.col - enemy.col,
                    )
                    <= reach + 0.25
                ]
                if not candidates:
                    return False
                lock = max(candidates, key=lambda ally: ally.max_hp)
                enemy.cannon_until = time_s + 5.0
                enemy.cannon_next = time_s + 0.5
                enemy.cannon_shots = 10
                enemy.cannon_row = lock.spec.position.row
                enemy.cannon_col = lock.spec.position.col
                enemy.cannon_atk = _enemy_attack_power(enemy, time_s) * max(0.0, skill.atk_scale)
                enemy.cannon_skill_index = index
                enemy.hold_until = max(enemy.hold_until, time_s + 5.0)
                enemy.disarm_until = max(enemy.disarm_until, time_s + 5.0)
                cooldown = frame_seconds(max(0.0, skill.cooldown))
                enemy.skill_next[index] = time_s + 5.0 + cooldown
                enemy.next_attack = max(enemy.next_attack, time_s + 5.0 + cooldown)
                combat_events.add("enemy-skill:Cannon:cast")
                return True
            return False

        def advance_cannon(enemy: _EnemyState, time_s: float) -> bool:
            if enemy.cannon_until < 0:
                return False
            if time_s + 1e-9 >= enemy.cannon_until:
                enemy.cannon_until = -1.0
                enemy.hold_until = time_s
                combat_events.add("enemy-skill:Cannon:end")
                return True
            if time_s + 1e-9 >= enemy.cannon_next:
                enemy.cannon_next += 0.5
                enemy.cannon_shots -= 1
                candidates = [
                    ally
                    for ally in operators
                    if ally.hp > 0
                    and max(
                        abs(ally.spec.position.row - enemy.cannon_row),
                        abs(ally.spec.position.col - enemy.cannon_col),
                    )
                    <= 1
                ]
                if candidates:
                    target = max(candidates, key=lambda ally: ally.hp / max(1.0, ally.max_hp))
                    damage_operator(enemy, target, enemy.cannon_atk, "arts", time_s)
                    combat_events.add("enemy-skill:Cannon:shot")
                if enemy.cannon_shots <= 0:
                    enemy.cannon_until = -1.0
                    enemy.hold_until = time_s
                    combat_events.add("enemy-skill:Cannon:end")
            return True

        def advance_pollution(enemy: _EnemyState, time_s: float) -> bool:
            if enemy.pollute_until < 0:
                return False
            if time_s + 1e-9 >= enemy.pollute_until:
                enemy.pollute_until = -1.0
                return False
            if time_s + 1e-9 >= enemy.pollute_next:
                enemy.pollute_next += 1.0
                for ally in list(operators):
                    if ally.hp <= 0:
                        continue
                    distance = math.hypot(
                        ally.spec.position.row - enemy.pollute_row,
                        ally.spec.position.col - enemy.pollute_col,
                    )
                    if distance <= 1.7 + 1e-9:
                        damage_operator(
                            enemy,
                            ally,
                            enemy.pollute_high
                            if ally.spec.position_type == "RANGED"
                            else enemy.pollute_low,
                            "true",
                            time_s,
                        )
                        combat_events.add("enemy-skill:PollutedRangedAtk:tick")
            return True

        def advance_orbit_fragments(enemy: _EnemyState, time_s: float, dt: float) -> None:
            """Orbit ``summonFireball`` fragments and settle their collisions."""

            if not enemy.orbit_fragments:
                return
            next_fragments: list[tuple[float, float]] = []
            for angle, scale in enemy.orbit_fragments:
                angle += ORBIT_FRAGMENT_ANGULAR_SPEED * dt
                row = enemy.row + math.sin(angle) * ORBIT_FRAGMENT_RADIUS
                col = enemy.col + math.cos(angle) * ORBIT_FRAGMENT_RADIUS
                victim = next(
                    (
                        ally
                        for ally in operators
                        if ally.hp > 0
                        and math.hypot(
                            ally.spec.position.row - row,
                            ally.spec.position.col - col,
                        )
                        <= ORBIT_FRAGMENT_HIT_RADIUS + 1e-9
                    ),
                    None,
                )
                if victim is None:
                    next_fragments.append((angle, scale))
                    continue
                damage_operator(
                    enemy,
                    victim,
                    _enemy_attack_power(enemy, time_s) * scale,
                    "arts",
                    time_s,
                )
                combat_events.add("enemy-skill:summonFireball:hit")
            enemy.orbit_fragments = next_fragments

        def schedule_summon_fireball(enemy: _EnemyState, time_s: float) -> bool:
            """``summonFireball``: add an orbiting fragment up to ``max_projectile_count``."""

            for index, skill in enumerate(enemy.spec.skills):
                if skill.prefab_key != "summonFireball" or skill.cooldown <= 0:
                    continue
                if time_s + 1e-9 < enemy.skill_next[index]:
                    continue
                limit = max(0, int(float(skill.bb.get("max_projectile_count") or 0.0)))
                if limit <= 0:
                    limit = 3
                if len(enemy.orbit_fragments) >= limit:
                    # The blackboard caps how many fragments may be alive; the
                    # cast is skipped (upstream ``kitLrmzrd`` returns).
                    enemy.skill_next[index] = time_s + frame_seconds(skill.cooldown)
                    combat_events.add("enemy-skill:summonFireball:cap")
                    continue
                enemy.orbit_fragments.append(
                    (
                        len(enemy.orbit_fragments) * ORBIT_FRAGMENT_ARC,
                        max(0.0, skill.atk_scale),
                    )
                )
                enemy.skill_next[index] = time_s + frame_seconds(skill.cooldown)
                combat_events.add("enemy-skill:summonFireball:spawn")
                return True
            return False

        def schedule_lasso(enemy: _EnemyState, time_s: float) -> bool:
            """``Lasso``: stun and arts-per-second for ``projectile_life_time``.

            Upstream ``kitDeer`` (``server/sim/content/bosses.js``) applies the
            stun and a 1 s ``atk_scale`` rider for the blackboard's
            ``projectile_life_time``; the number of victims is ``max_target``.
            """

            for index, skill in enumerate(enemy.spec.skills):
                if skill.prefab_key != "Lasso":
                    continue
                if time_s + 1e-9 < enemy.skill_next[index]:
                    continue
                duration = max(0.0, float(skill.bb.get("projectile_life_time") or 0.0))
                if duration <= 0:
                    continue
                candidates = sorted(
                    (ally for ally in operators if ally.hp > 0),
                    key=lambda ally: math.hypot(
                        ally.spec.position.row - enemy.row,
                        ally.spec.position.col - enemy.col,
                    ),
                )
                if not candidates:
                    return False
                atk = _enemy_attack_power(enemy, time_s) * max(0.0, skill.atk_scale)
                for target in candidates[: skill.max_targets]:
                    if _apply_status_record(
                        target,
                        "stun",
                        duration,
                        time_s,
                        source=enemy,
                    ):
                        combat_events.add("status:stun")
                    target.dot_damage = max(target.dot_damage, atk)
                    target.dot_damage_type = "arts"
                    target.dot_until = max(target.dot_until, time_s + duration)
                    target.dot_interval = 1.0
                    target.dot_next = time_s + 1.0
                    target.dot_source = enemy
                enemy.skill_next[index] = time_s + frame_seconds(
                    duration + max(0.0, skill.cooldown)
                )
                combat_events.add("enemy-skill:Lasso")
                return True
            return False

        def _living_operators() -> list[_OperatorState]:
            return [operator for operator in operators if operator.hp > 0]

        def _weaken_operator_atk(
            target: _OperatorState,
            pct: float,
            until: float,
            time_s: float,
        ) -> None:
            multiplier = max(0.0, 1.0 + pct)
            if time_s + 1e-9 < target.atk_debuff_until:
                target.atk_debuff_mult = min(target.atk_debuff_mult, multiplier)
            else:
                target.atk_debuff_mult = multiplier
            target.atk_debuff_until = max(target.atk_debuff_until, until)
            combat_events.add("enemy-skill:operator-atk-weaken")

        def _weaken_operator_aspd(
            target: _OperatorState,
            amount: float,
            until: float,
        ) -> None:
            if amount <= 0:
                return
            target.aspd_debuff = max(target.aspd_debuff, amount)
            target.aspd_debuff_until = max(target.aspd_debuff_until, until)
            combat_events.add("enemy-skill:operator-aspd-debuff")

        def apply_operator_debuff_skill(
            enemy: _EnemyState,
            skill: SimEnemySkill,
            time_s: float,
        ) -> bool:
            """Resolve a hostile operator debuff skill (never a self-buff)."""

            prefab = skill.prefab_key
            candidates = _living_operators()
            if prefab == "Bound":
                # Needs the launched-armor state; report without applying.
                combat_events.add("enemy-skill:Bound:unsupported")
                return True
            if prefab == "AtkDesWeaken":
                if not candidates:
                    return False
                target = max(candidates, key=lambda operator: operator.atk)
                until = time_s + frame_seconds(max(0.0, skill.duration))
                _weaken_operator_atk(
                    target,
                    skill.atk_pct if skill.atk_pct < 0 else -0.5,
                    until,
                    time_s,
                )
                combat_events.add("enemy-skill:AtkDesWeaken")
                return True
            if prefab == "Roar":
                if not candidates:
                    return False
                until = time_s + frame_seconds(max(0.0, skill.duration))
                amount = (
                    -skill.attack_speed if skill.attack_speed < 0 else skill.attack_speed or 30.0
                )
                for operator in candidates:
                    _weaken_operator_aspd(operator, amount, until)
                combat_events.add("enemy-skill:Roar")
                return True
            if prefab == "SandStorm":
                if not candidates:
                    return False
                target = min(candidates, key=lambda operator: operator.max_hp)
                until = time_s + frame_seconds(max(0.0, skill.duration))
                row = target.spec.position.row
                col = target.spec.position.col
                for operator in candidates:
                    distance = max(
                        abs(operator.spec.position.row - row),
                        abs(operator.spec.position.col - col),
                    )
                    if operator is not target and distance > 1.0 + 1e-9:
                        continue
                    _weaken_operator_atk(
                        operator,
                        skill.atk_pct if skill.atk_pct < 0 else -0.7,
                        until,
                        time_s,
                    )
                    if skill.damage > 0:
                        operator.dot_damage = max(operator.dot_damage, skill.damage)
                        operator.dot_damage_type = "arts"
                        operator.dot_until = max(operator.dot_until, until)
                        operator.dot_interval = 1.0
                        operator.dot_source = enemy
                        combat_events.add("status:bleeding")
                combat_events.add("enemy-skill:SandStorm")
                return True
            if prefab == "FearCage":
                if not candidates:
                    return False
                duration = skill.duration
                if duration <= 0:
                    duration = max(0.0, float(skill.bb.get("duration_s") or 0.0))
                until = time_s + frame_seconds(duration or 5.0)
                amount = -skill.attack_speed if skill.attack_speed < 0 else 70.0
                count = max(1, min(len(candidates), skill.max_targets or 3))
                for operator in rng.sample(candidates, count):
                    _weaken_operator_aspd(operator, amount, until)
                # The enemy is not healed; full cage/bleed remains unimplemented.
                combat_events.add("enemy-skill:FearCage:partial")
                return True
            return False

        def spawn_skill_zone(
            enemy: _EnemyState,
            skill: SimEnemySkill,
            time_s: float,
        ) -> bool:
            zone = skill.zone
            if zone is None:
                return False
            death_zones.append(
                (
                    enemy,
                    enemy.row,
                    enemy.col,
                    time_s + frame_seconds(max(0.0, zone.duration)),
                    time_s,
                    zone,
                )
            )
            combat_events.add(f"enemy-skill:{skill.prefab_key or skill.skill_id}:zone")
            return True

        def schedule_operator_debuff(
            enemy: _EnemyState,
            time_s: float,
        ) -> bool:
            """Tick hostile debuff/zone skills that never need a normal strike."""

            if _enemy_hard_disabled(enemy, time_s):
                return False
            for index, skill in enumerate(enemy.spec.skills):
                prefab = skill.prefab_key
                is_trap = prefab.startswith("SummonTentac") and bool(skill.summon_positions)
                if (
                    not is_trap
                    and prefab not in OPERATOR_DEBUFF_SKILLS
                    and prefab not in ENEMY_ZONE_SKILLS
                ):
                    continue
                if time_s + 1e-9 < enemy.skill_next[index]:
                    continue
                if skill.sp_cost > 0 and enemy.skill_sp[index] <= skill.sp_cost:
                    continue
                if is_trap:
                    applied = False
                    for position in skill.summon_positions:
                        for operator in list(operators):
                            if operator.hp <= 0:
                                continue
                            if math.hypot(
                                operator.spec.position.row - position.row,
                                operator.spec.position.col - position.col,
                            ) <= skill.summon_radius + 1e-9 and _apply_status_record(
                                operator,
                                "stun",
                                skill.summon_stun,
                                time_s,
                                source=enemy,
                            ):
                                applied = True
                                combat_events.add("status:stun")
                    if applied:
                        combat_events.add(f"enemy-skill:{prefab}:stun")
                elif prefab in ENEMY_ZONE_SKILLS:
                    applied = spawn_skill_zone(enemy, skill, time_s)
                else:
                    applied = apply_operator_debuff_skill(enemy, skill, time_s)
                if not applied:
                    # No valid target yet: retry soon instead of consuming the cooldown.
                    enemy.skill_next[index] = time_s + frame_seconds(0.5)
                    continue
                zone_duration = skill.zone.duration if skill.zone is not None else 0.0
                enemy.skill_next[index] = (
                    time_s
                    + frame_seconds(max(skill.duration, zone_duration))
                    + frame_seconds(max(0.0, skill.cooldown))
                )
                return True
            return False

        def choose_enemy_skill(
            enemy: _EnemyState,
            time_s: float,
        ) -> tuple[int, SimEnemySkill] | None:
            best: tuple[tuple[int, int], int, SimEnemySkill] | None = None
            for index, skill in enumerate(enemy.spec.skills):
                if skill.prefab_key.startswith("SummonTentac"):
                    # Wave-branch trap; scheduled by ``schedule_operator_debuff``.
                    continue
                if skill.prefab_key in {
                    "CrossAttack",
                    "boomb",
                    "DeathEye",
                    "Cannon",
                    "stuncombat",
                    "TripleAttack",
                    "ChargeAttack",
                    "Rush",
                    "blink",
                    "Blink",
                    "InvisibleCombat",
                    "ShieldBurst",
                    "ShieldBurstReborn",
                    # One-shot AoE / projectile prefabs resolved by their own
                    # schedulers, so the generic single-target hit never stacks.
                    "DriftSand",
                    "C4",
                    "CrossBomb",
                    "Bomb",
                    "Lasso",
                    "summonFireball",
                    *OPERATOR_DEBUFF_SKILLS,
                    *ENEMY_ZONE_SKILLS,
                }:
                    # Scheduled from the tick loop so they can fire at their own
                    # range, not only when a normal melee attack is about to happen.
                    continue
                if time_s + 1e-9 < enemy.skill_next[index]:
                    continue
                # Upstream content triggers an Nth attack at spCost + 1
                # (helpers.js: nthOf(s) = s.sp > 0 ? s.sp + 1 : NTH_ATTACK).
                if skill.sp_cost > 0 and enemy.skill_sp[index] <= skill.sp_cost:
                    continue
                attack_capable = (
                    skill.atk_scale != 1.0
                    or skill.stun > 0
                    or skill.freeze > 0
                    or skill.sleep > 0
                    or skill.fear > 0
                    or skill.damage > 0
                    or skill.hit_times > 1
                    or skill.max_targets > 1
                    or skill.summon_key is not None
                    or skill.prefab_key == "PollutedRangedAtk"
                )
                buff_capable = (
                    skill.atk_pct > 0
                    or skill.def_pct > 0
                    or skill.max_hp_pct > 0
                    or skill.attack_speed > 0
                    or skill.move_speed > 1.0
                    or skill.damage_resistance > 0
                    or skill.heal_ratio > 0
                    or skill.shield_ratio > 0
                    or skill.prefab_key == "InvisibleShield"
                )
                if not (attack_capable or buff_capable):
                    continue
                key = (skill.priority, -index)
                if best is None or key > best[0]:
                    best = (key, index, skill)
            return None if best is None else (best[1], best[2])

        def enemy_skill_attack(
            enemy: _EnemyState,
            target: _OperatorState,
            time_s: float,
        ) -> bool:
            if time_s + 1e-9 < enemy.silence_until:
                return False
            for index, _skill in enumerate(enemy.spec.skills):
                enemy.skill_sp[index] += 1.0
            chosen = choose_enemy_skill(enemy, time_s)
            if chosen is None:
                return False
            index, skill = chosen
            enemy.skill_sp[index] = 0.0
            delay = frame_seconds(max(0.0, skill.cast_delay))
            if delay > 0:
                enemy.pending_skill_index = index
                enemy.pending_skill_target = target
                enemy.pending_skill_at = time_s + delay
                enemy.skill_next[index] = (
                    time_s
                    + delay
                    + frame_seconds(skill.duration)
                    + frame_seconds(max(0.0, skill.cooldown))
                )
                enemy.hold_until = max(enemy.hold_until, time_s + delay)
                combat_events.add("enemy-skill:cast-delay")
                return True
            return resolve_enemy_skill(enemy, index, skill, target, time_s)

        def resolve_enemy_skill(
            enemy: _EnemyState,
            index: int,
            skill: SimEnemySkill,
            target: _OperatorState,
            time_s: float,
        ) -> bool:
            if skill.prefab_key == "InvisibleShield":
                duration = max(
                    0.0,
                    float(skill.bb.get("duration") or skill.bb.get("dur") or 3.0),
                )
                radius = max(0.1, enemy.spec.range_radius or 2.0)
                for other in enemies:
                    if other is enemy or other.hp <= 0:
                        continue
                    if math.hypot(other.row - enemy.row, other.col - enemy.col) <= (radius + 1e-9):
                        other.hidden_until = max(other.hidden_until, time_s + duration)
                combat_events.add("enemy-skill:InvisibleShield")
                return True
            if skill.prefab_key == "PollutedRangedAtk":
                enemy.pollute_row = target.spec.position.row
                enemy.pollute_col = target.spec.position.col
                enemy.pollute_until = time_s + max(
                    0.0, float(skill.bb.get("projectile_life_time") or 10.0)
                )
                enemy.pollute_next = time_s + 1.0
                enemy.pollute_low = max(0.0, float(skill.bb.get("polluted_damage_low") or 0.0))
                enemy.pollute_high = max(0.0, float(skill.bb.get("polluted_damage_high") or 0.0))
                combat_events.add("enemy-skill:PollutedRangedAtk")
            enemy.skill_next[index] = (
                time_s + frame_seconds(skill.duration) + frame_seconds(max(0.0, skill.cooldown))
            )
            combat_events.add(f"enemy-skill:{skill.name or skill.prefab_key or skill.skill_id}")
            buffed = _apply_enemy_buff(enemy, skill, time_s)
            if skill.shield_ratio > 0:
                _grant_shield(
                    enemy,
                    enemy.max_hp * skill.shield_ratio,
                    duration=frame_seconds(skill.duration),
                    time_s=time_s,
                )
                buffed = True
                combat_events.add("enemy-skill:shield")
            if skill.heal_ratio > 0:
                enemy.hp = min(enemy.max_hp, enemy.hp + enemy.max_hp * skill.heal_ratio)
            summoned = False
            summon_only_prefabs = {"Net", "SummonToken", "SommonSquad", "Spawn"}
            if skill.summon_key:
                summon_spec = next(
                    (
                        spec
                        for spec in [*scenario.enemies, *scenario.spawn_catalog]
                        if spec.enemy_id == skill.summon_key
                    ),
                    None,
                )
                if summon_spec is not None:
                    if skill.prefab_key == "Net":
                        # Net drops one web on each selected operator tile; the
                        # web is an existing enemy entity, not a new map object.
                        limit = max(1, skill.max_targets)
                        if skill.batch_max_target > 0:
                            limit = min(limit, skill.batch_max_target)
                        picked = sorted(
                            (
                                ally
                                for ally in operators
                                if ally.hp > 0 and not ally.spec.untargetable
                            ),
                            key=lambda ally: (-ally.hp, ally.spec.aggro_seq),
                        )[:limit]
                        for ally in picked:
                            child = _make_enemy_state(summon_spec, time_s)
                            if skill.summon_hp_ratio != 1.0:
                                child.max_hp = max(1.0, child.max_hp * skill.summon_hp_ratio)
                                child.hp = child.max_hp
                                child.base_max_hp = child.max_hp
                            child.progress = enemy.progress
                            child.row = float(ally.spec.position.row)
                            child.col = float(ally.spec.position.col)
                            child.off_path = True
                            enemies.append(child)
                            combat_events.add(
                                f"enemy-summon:{skill.summon_key}:"
                                f"{ally.spec.position.row},{ally.spec.position.col}"
                            )
                        summoned = bool(picked)
                    else:
                        bound = skill.summon_offset_bound
                        offsets = (
                            (0.0, 0.0),
                            (bound, 0.0),
                            (-bound, 0.0),
                            (0.0, bound),
                            (0.0, -bound),
                        )
                        for index in range(skill.summon_count):
                            d_row, d_col = (
                                offsets[index % len(offsets)] if bound > 0 else (0.0, 0.0)
                            )
                            child = _make_enemy_state(summon_spec, time_s)
                            if skill.summon_hp_ratio != 1.0:
                                child.max_hp = max(1.0, child.max_hp * skill.summon_hp_ratio)
                                child.hp = child.max_hp
                                child.base_max_hp = child.max_hp
                            child.progress = enemy.progress
                            child.row = enemy.row + d_row
                            child.col = enemy.col + d_col
                            child.off_path = enemy.off_path
                            enemies.append(child)
                            combat_events.add(
                                f"enemy-summon:{skill.summon_key}:{child.row:g},{child.col:g}"
                            )
                        summoned = True
                        combat_events.add(f"enemy-summon:{skill.summon_key}")
            attack_capable = skill.prefab_key not in summon_only_prefabs and (
                skill.atk_scale != 1.0
                or skill.stun > 0
                or skill.freeze > 0
                or skill.sleep > 0
                or skill.fear > 0
                or skill.damage > 0
                or skill.hit_times > 1
                or skill.max_targets > 1
            )
            if not attack_capable:
                return buffed or summoned
            damage_type = skill.damage_type or enemy.spec.damage_type
            skill_targets = _enemy_skill_targets(enemy, target, skill, operators)
            if len(skill_targets) > 1:
                combat_events.add("enemy-skill:multi-target")
            for skill_target in skill_targets:
                took_damage = False
                for _ in range(skill.hit_times):
                    if skill_target.hp <= 0:
                        break
                    if skill_target.spec.dodge > 0 and rng.random() < min(
                        1.0, skill_target.spec.dodge
                    ):
                        combat_events.add("dodge:all")
                        continue
                    raw = _enemy_attack_power(enemy, time_s) * skill.atk_scale + skill.damage
                    pen = _attacker_penetration(enemy)
                    damage = _damage(
                        raw,
                        _operator_defense(skill_target, time_s),
                        _operator_res(skill_target, time_s),
                        damage_type,
                        skill_target.spec.element_res,
                        def_ignore_flat=pen[0],
                        def_ignore_pct=pen[1],
                        res_ignore_flat=pen[2],
                        res_ignore_pct=pen[3],
                    )
                    damage *= _operator_damage_taken_mult(skill_target)
                    damage *= _elemental_scale(skill_target, damage_type)
                    had_shield = skill_target.shield > 0
                    hp_damage, absorbed = _incoming_injury(
                        skill_target,
                        damage,
                        damage_type,
                        time_s,
                        rng,
                        combat_events,
                        ignore_dodge=True,
                    )
                    skill_target.hp -= hp_damage
                    record_operator_damage_taken(skill_target, hp_damage)
                    record_enemy_damage(enemy, hp_damage)
                    took_damage = took_damage or hp_damage > 0 or absorbed > 0
                    element_ratio = float(skill.bb.get("ep_damage_ratio") or 0.0)
                    if skill.element and element_ratio > 0:
                        apply_element_gauge(
                            skill_target,
                            skill.element,
                            _enemy_attack_power(enemy, time_s) * element_ratio,
                            time_s,
                        )
                    if skill.aoe_radius > 0:
                        for ally in operators:
                            if ally is skill_target or ally.hp <= 0:
                                continue
                            distance = math.hypot(
                                ally.spec.position.row - skill_target.spec.position.row,
                                ally.spec.position.col - skill_target.spec.position.col,
                            )
                            if distance <= skill.aoe_radius + 1e-9:
                                damage_operator(
                                    enemy,
                                    ally,
                                    raw * skill.aoe_ratio,
                                    damage_type,
                                    time_s,
                                )
                                combat_events.add("enemy-skill:aoe")
                    reflect = skill_target.kit.talent if skill_target.kit is not None else None
                    if (
                        hp_damage > 0
                        and reflect is not None
                        and reflect.damage_reflect_scale > 0
                        and (not reflect.damage_reflect_requires_shield or had_shield)
                    ):
                        damage_enemy(
                            skill_target,
                            enemy,
                            skill_target.atk
                            * reflect.damage_reflect_scale
                            * _operator_atk_mult(skill_target, time_s),
                            reflect.damage_reflect_type,
                            time_s,
                        )
                        combat_events.add("talent:damage-reflect")
                    active_kit = _active_kit(skill_target, time_s)
                    if (
                        active_kit is not None
                        and active_kit.min_hp > 0
                        and skill_target.hp < active_kit.min_hp
                    ):
                        skill_target.hp = active_kit.min_hp
                        combat_events.add("skill:min-hp")
                kit = skill_target.kit
                talent = kit.talent if kit else None
                if took_damage and talent is not None and talent.on_damaged_debuff is not None:
                    _apply_enemy_debuff(
                        enemy,
                        talent.on_damaged_debuff,
                        time_s,
                        rng,
                        combat_events,
                    )
                active_kit = _active_kit(skill_target, time_s)
                if (
                    took_damage
                    and active_kit is not None
                    and active_kit.counter_on_damaged_scale > 0
                ):
                    counter = skill_target.defense * active_kit.counter_on_damaged_scale
                    counter = _damage(
                        counter,
                        _enemy_defense(enemy, time_s),
                        enemy.res,
                        "phys",
                        enemy.spec.element_res,
                    )
                    counter *= _enemy_damage_taken_mult(enemy, "phys")
                    damage_enemy(skill_target, enemy, counter, "phys", time_s)
                    combat_events.add("kit:counter")
                if skill.stun > 0 and rng.random() < skill.stun_prob:
                    skill_target.stun_until = max(skill_target.stun_until, time_s + skill.stun)
                    combat_events.add("status:stun")
                if skill.freeze > 0 and rng.random() < skill.stun_prob:
                    skill_target.freeze_until = max(
                        skill_target.freeze_until, time_s + skill.freeze
                    )
                    combat_events.add("status:freeze")
                if skill.sleep > 0 and rng.random() < skill.stun_prob:
                    skill_target.sleep_until = max(skill_target.sleep_until, time_s + skill.sleep)
                    combat_events.add("status:sleep")
                if skill.fear > 0 and rng.random() < skill.stun_prob:
                    skill_target.fear_until = max(skill_target.fear_until, time_s + skill.fear)
                    combat_events.add("status:fear")
                if skill.slow > 0 and rng.random() < skill.stun_prob:
                    _apply_slow(skill_target, time_s, skill.slow, skill.slow_mult)
                    combat_events.add("status:slow")
                if skill.cold > 0 and rng.random() < skill.stun_prob:
                    if time_s + 1e-9 < skill_target.cold_until:
                        skill_target.freeze_until = max(
                            skill_target.freeze_until, time_s + skill.cold
                        )
                        combat_events.add("status:freeze")
                    else:
                        skill_target.cold_until = max(skill_target.cold_until, time_s + skill.cold)
                        combat_events.add("status:cold")
                if skill.levitate > 0 and rng.random() < skill.stun_prob:
                    skill_target.levitate_until = max(
                        skill_target.levitate_until, time_s + skill.levitate
                    )
                    combat_events.add("status:levitate")
                if skill_target.hp <= 1e-9:
                    handle_lethal(skill_target, enemy, time_s)
            return True

        def advance_pending_skill(enemy: _EnemyState, time_s: float) -> bool:
            """Resolve a skill whose ``bb.delay`` cast wind-up has elapsed."""

            if enemy.pending_skill_at < 0:
                return False
            if time_s + 1e-9 < enemy.pending_skill_at:
                return True
            index = enemy.pending_skill_index
            skill = enemy.spec.skills[index] if 0 <= index < len(enemy.spec.skills) else None
            target = enemy.pending_skill_target
            enemy.pending_skill_at = -1.0
            enemy.pending_skill_index = -1
            enemy.pending_skill_target = None
            if enemy.hp <= 0 or _enemy_hard_disabled(enemy, time_s):
                combat_events.add("enemy-skill:cast-delay:cancel")
                return True
            if skill is None or target is None or target not in operators or target.hp <= 0:
                combat_events.add("enemy-skill:cast-delay:cancel")
                return True
            resolve_enemy_skill(enemy, index, skill, target, time_s)
            return True

        def on_damage_output(
            source: _OperatorState,
            damage: float,
            time_s: float,
        ) -> None:
            amount = source.spec.self_heal_flat
            if amount > 0 and source.hp > 0 and source.hp < source.max_hp:
                source.hp = min(source.max_hp, source.hp + amount)
                combat_events.add("trait:self-heal")
            ratio = source.spec.heal_on_damage_ratio
            if ratio <= 0 or damage <= 0:
                return
            keys = {tile.key() for tile in _operator_range(source, time_s)}
            candidates = [
                ally
                for ally in operators
                if ally.hp > 0
                and ally.hp + 1e-9 < ally.max_hp
                and not ally.spec.no_heal
                and ally.spec.position.key() in keys
            ]
            if not candidates:
                return
            ally = min(candidates, key=lambda item: item.hp / max(1.0, item.max_hp))
            ally.hp = min(ally.max_hp, ally.hp + damage * ratio)
            record_token_healing(ally, damage * ratio)
            combat_events.add("trait:incantation-heal")

        ursus_temp_layers = 0.0

        def ursus_temp_on_kill(source: _OperatorState) -> None:
            nonlocal ursus_temp_layers
            spec = scenario.ursus_bond
            if spec is None:
                return
            owner_id = (
                source.spec.owner_operator_id if source.spec.is_token else source.spec.operator_id
            )
            if owner_id not in spec.member_ids:
                return
            gain = spec.power_temp_layers if spec.power else spec.temp_layers
            if gain <= 0:
                return
            current = spec.layers + ursus_temp_layers
            updated = current + gain
            atk_den = 1.0 + spec.atk_base + spec.atk_per_stack * current
            atk_num = 1.0 + spec.atk_base + spec.atk_per_stack * updated
            hp_den = 1.0 + spec.hp_base + spec.hp_per_stack * current
            hp_num = 1.0 + spec.hp_base + spec.hp_per_stack * updated
            if atk_den <= 0 or hp_den <= 0:
                return
            for member in operators:
                if member.spec.is_token or member.hp <= 0:
                    continue
                if member.spec.operator_id not in spec.member_ids:
                    continue
                member.atk *= atk_num / atk_den
                member.max_hp *= hp_num / hp_den
                member.hp = min(member.max_hp, member.hp * hp_num / hp_den)
            ursus_temp_layers = updated - spec.layers
            combat_events.add("bond:ursus:temp")

        def after_kill(source: _OperatorState, target: _EnemyState, time_s: float) -> None:
            if source.hp <= 0:
                return
            ursus_temp_on_kill(source)
            kit = source.kit
            if kit is None:
                return
            talent = kit.talent
            if talent.stack_aspd_on_kill > 0 and source.kill_stack_count < talent.stack_kills_max:
                source.kill_stack_count += 1
                source.stack_aspd += talent.stack_aspd_on_kill
                combat_events.add("talent:kill-aspd")
            if talent.on_kill_atk_pct > 0 and source.on_kill_atk_count < talent.on_kill_atk_max:
                source.on_kill_atk_count += 1
                source.damage_mult *= 1.0 + talent.on_kill_atk_pct
                combat_events.add("talent:kill-atk")
            if talent.on_kill_heal_ratio <= 0:
                return
            tile = _current_tile(target)
            distance = max(
                abs(tile.row - source.spec.position.row),
                abs(tile.col - source.spec.position.col),
            )
            if distance > talent.on_kill_heal_radius + 1e-9:
                return
            amount = source.max_hp * talent.on_kill_heal_ratio
            source.hp = min(source.max_hp, source.hp + amount)
            combat_events.add("talent:on-kill-heal")

        def apply_first_damage_tremble(
            source: _OperatorState | None,
            target: _EnemyState,
            time_s: float,
        ) -> None:
            if source is None:
                return
            talent = _kit_talent(source)
            if talent is None or talent.first_hit_tremble <= 0:
                return
            key = id(target)
            if key in source.first_damage_targets:
                return
            source.first_damage_targets.add(key)
            target.tremble_until = max(
                target.tremble_until,
                time_s + frame_seconds(talent.first_hit_tremble),
            )
            combat_events.add("status:tremble")

        def apply_crit_tremble(
            source: _OperatorState | None,
            targets: list[_EnemyState],
            time_s: float,
        ) -> None:
            if source is None:
                return
            talent = _kit_talent(source)
            if talent is None or talent.crit_tremble <= 0:
                return
            for target in targets:
                if target not in enemies or target.hp <= 1e-9:
                    continue
                target.tremble_until = max(
                    target.tremble_until,
                    time_s + frame_seconds(talent.crit_tremble),
                )
                combat_events.add("status:tremble")

        def apply_taken_aspd_debuff(
            source: _OperatorState | None,
            target: _EnemyState,
            applied: float,
            time_s: float,
            damage_type: str = "",
        ) -> None:
            """On-taken ASPD cuts on the damage source.

            * ``Summon.attack_speed`` / ``Summon.duration`` (kitSpnshd) applies
              to any damage instance, unique refresh-keep.
            * ``refracting.attack_speed`` / ``refracting.duration`` (镜眼) only
              reacts to arts damage and is switched off while silenced.
            """

            if applied <= 0 or source is None:
                return
            if target.taken_aspd_debuff > 0 and target.taken_aspd_debuff_duration > 0:
                source.aspd_debuff = max(source.aspd_debuff, target.taken_aspd_debuff)
                source.aspd_debuff_until = max(
                    source.aspd_debuff_until,
                    time_s + frame_seconds(target.taken_aspd_debuff_duration),
                )
                combat_events.add("enemy-talent:spnshd-aspd")
            if (
                damage_type == "arts"
                and target.spec.refracting_aspd_debuff > 0
                and target.spec.refracting_debuff_duration > 0
                and time_s + 1e-9 >= target.silence_until
            ):
                source.aspd_debuff = max(
                    source.aspd_debuff,
                    target.spec.refracting_aspd_debuff,
                )
                source.aspd_debuff_until = max(
                    source.aspd_debuff_until,
                    time_s + frame_seconds(target.spec.refracting_debuff_duration),
                )
                combat_events.add("enemy-talent:refracting-aspd")

        def damage_enemy(
            source: _OperatorState | None,
            target: _EnemyState,
            amount: float,
            damage_type: str,
            time_s: float,
            *,
            trigger_effects: bool = True,
        ) -> float:
            event = bus.emit(
                "before_damage",
                source=source,
                target=target,
                amount=amount,
                damage_type=damage_type,
            )
            amount = 0.0 if event.cancelled else float(event.get("amount", amount))
            amount *= _enemy_arts_fragile_scale(target, damage_type, time_s)
            amount *= _enemy_damage_scale(target, time_s)
            amount *= _elemental_scale(target, damage_type)
            amount = cap_damage(target, amount)
            hp_damage, _absorbed = _incoming_injury(
                target,
                amount,
                damage_type,
                time_s,
                rng,
                combat_events,
            )
            applied = min(hp_damage, max(0.0, target.hp))
            if source is not None and (hp_damage > 0 or _absorbed > 0):
                _record_enemy_mode_hit(target, damage_type, time_s, combat_events)
            target.hp -= applied
            if applied > 0:
                apply_first_damage_tremble(source, target, time_s)
                note_enemy_first_damage(target, time_s)
            if applied > 0 and source is not None and trigger_effects:
                _apply_post_damage_effects(
                    source,
                    target,
                    applied,
                    time_s,
                    rng,
                    combat_events,
                )
            apply_taken_aspd_debuff(source, target, applied, time_s, damage_type)
            if (
                applied > 0
                and not target.chimera_active
                and _enemy_has_prefab(target, "triggerAnim")
            ):
                target.chimera_active = True
                target.chimera_next = time_s + 0.5
                combat_events.add("boss:chimera:activate")
            damage_by_type[damage_type] = damage_by_type.get(damage_type, 0.0) + applied
            record_enemy_damage_taken(target, applied)
            if applied > 0 and shared_damage_sink is not None:
                if target.spec.shared_pool_id:
                    shared_damage_sink(
                        target.spec.shared_pool_id,
                        applied,
                        target.spec.owner_player_id or scenario.owner_player_id,
                    )
                if target.spec.part_of:
                    shared_damage_sink(
                        target.spec.part_of,
                        applied * target.spec.damage_transfer_ratio,
                        target.spec.owner_player_id or scenario.owner_player_id,
                    )
                    leader = next(
                        (
                            enemy
                            for enemy in enemies
                            if enemy.spec.enemy_id == target.spec.part_of and enemy.hp > 0
                        ),
                        None,
                    )
                    if leader is not None:
                        leader.hp = max(
                            0.0,
                            leader.hp - applied * target.spec.damage_transfer_ratio,
                        )
            combat_events.add(f"damage:{damage_type}")
            if source is not None:
                record_token_damage(source, applied)
                if applied > 0:
                    on_damage_output(source, applied, time_s)
            bus.emit(
                "damaged",
                source=source,
                target=target,
                amount=applied,
                damage_type=damage_type,
            )
            if target.hp <= 1e-9 and target in enemies and kill(target):
                bus.emit("kill", source=source, target=target)
                if source is not None:
                    record_token_kill(source)
                    after_kill(source, target, time_s)
            return applied

        sargon_next_slow = 0.0
        sargon_next_magic = (
            scenario.sargon_bond.magic_interval if scenario.sargon_bond is not None else -1.0
        )
        sargon_next_magic2 = 0.0

        def sargon_tick(time_s: float) -> None:
            nonlocal sargon_next_slow, sargon_next_magic, sargon_next_magic2
            spec = scenario.sargon_bond
            if spec is None:
                return
            members = [
                state
                for state in operators
                if not state.spec.is_token
                and state.hp > 0
                and state.spec.operator_id in spec.member_ids
            ]
            if not members:
                return
            range_keys = {
                tile.key() for member in members for tile in _operator_range(member, time_s)
            }
            covered = [
                enemy
                for enemy in enemies
                if enemy.hp > 0
                and enemy.spawn_at <= time_s + 1e-9
                and _current_tile(enemy).key() in range_keys
            ]
            skill_on = any(_skill_is_active(member, time_s) for member in members)
            if time_s + 1e-9 >= sargon_next_slow:
                sargon_next_slow = time_s + 1.0
                slow = spec.slow_base + spec.slow_per_stack * spec.layers
                if spec.slow_max > 0:
                    slow = min(spec.slow_max, slow)
                if skill_on:
                    slow = slow * 2.0
                    if spec.slow_max > 0:
                        slow = min(spec.slow_max, slow)
                if slow > 0:
                    for enemy in covered:
                        _apply_slow(
                            enemy,
                            time_s,
                            spec.slow_duration,
                            max(0.01, 1.0 - slow),
                        )
                    combat_events.add("bond:sargon:slow")
            if spec.magic_interval > 0 and time_s + 1e-9 >= sargon_next_magic:
                sargon_next_magic = time_s + spec.magic_interval
                amount = spec.magic_base + spec.magic_per_stack * spec.layers
                if spec.magic_max > 0:
                    amount = min(spec.magic_max, amount)
                if amount > 0:
                    for enemy in list(covered):
                        if enemy not in enemies:
                            continue
                        damage_enemy(
                            None,
                            enemy,
                            _damage(
                                amount,
                                _enemy_defense(enemy, time_s),
                                enemy.res,
                                spec.damage_type,
                                enemy.spec.element_res,
                            ),
                            spec.damage_type,
                            time_s,
                        )
                        if spec.bind_duration > 0 and enemy in enemies and enemy.hp > 0:
                            _apply_status_record(
                                enemy,
                                "bind",
                                spec.bind_duration,
                                time_s,
                            )
                    combat_events.add("bond:sargon:magic")
            if time_s + 1e-9 >= sargon_next_magic2:
                sargon_next_magic2 = time_s + 1.0
                if skill_on:
                    amount2 = spec.magic2_base + spec.magic2_per_stack * spec.layers
                    if spec.magic2_max > 0:
                        amount2 = min(spec.magic2_max, amount2)
                    if amount2 > 0:
                        for enemy in list(covered):
                            if enemy not in enemies:
                                continue
                            damage_enemy(
                                None,
                                enemy,
                                _damage(
                                    amount2,
                                    _enemy_defense(enemy, time_s),
                                    enemy.res,
                                    spec.damage_type,
                                    enemy.spec.element_res,
                                ),
                                spec.damage_type,
                                time_s,
                            )
                        combat_events.add("bond:sargon:magic2")

        doc_next_tick = 0.0

        def doc_tick(time_s: float) -> None:
            nonlocal doc_next_tick
            spec = scenario.doc_bond
            if spec is None or time_s + 1e-9 < doc_next_tick:
                return
            doc_next_tick = time_s + 1.0
            members = [
                state
                for state in operators
                if not state.spec.is_token
                and state.hp > 0
                and state.spec.operator_id in spec.member_ids
            ]
            if not members:
                return
            heal_ratio = spec.heal_base + spec.heal_per_stack * spec.layers
            ep_ratio = spec.ep_heal_base + spec.ep_heal_per_stack * spec.layers
            res = spec.res_base + spec.res_per_stack * spec.layers if spec.power else 0.0
            elements = ("burn", "neural", "apoptosis", "erosion", "necrosis")
            for member in members:
                keys = {tile.key() for tile in _operator_range(member, time_s)}
                for ally in operators:
                    if ally.hp <= 0 or ally.spec.is_token:
                        continue
                    if ally.spec.position.key() not in keys:
                        continue
                    if heal_ratio > 0 and ally.hp < ally.max_hp:
                        amount = heal_ratio * member.atk
                        ally.hp = min(ally.max_hp, ally.hp + amount)
                        record_unit_healing(ally, amount)
                        combat_events.add("bond:doc:heal")
                    if ep_ratio > 0:
                        amount = ep_ratio * member.atk
                        for element in elements:
                            apply_element_gauge(
                                ally,
                                element,
                                amount,
                                time_s,
                                heal=True,
                            )
                    if res > 0:
                        ally.bond_doc_res = max(
                            ally.bond_doc_res,
                            min(1.0, res),
                        )
                        combat_events.add("bond:doc:res")

        def settle_operator_projectile(
            projectile: _OperatorProjectile,
            time_s: float,
        ) -> None:
            target = projectile.target
            source = projectile.source
            if target is None or target not in enemies or target.hp <= 0:
                return
            pen = _attacker_penetration(source)
            damage = _damage(
                projectile.attack * projectile.atk_scale,
                _enemy_defense(target, time_s),
                target.res,
                projectile.damage_type,
                target.spec.element_res,
                def_ignore_flat=pen[0],
                def_ignore_pct=pen[1],
                res_ignore_flat=pen[2],
                res_ignore_pct=pen[3],
            )
            damage *= _enemy_damage_taken_mult(target, projectile.damage_type)
            damage *= _enemy_arts_fragile_scale(target, projectile.damage_type, time_s)
            damage *= _enemy_damage_scale(target, time_s)
            damage *= _elemental_scale(target, projectile.damage_type)
            damage = cap_damage(target, damage)
            damage_event = bus.emit(
                "before_damage",
                source=source,
                target=target,
                amount=damage,
                damage_type=projectile.damage_type,
            )
            damage = 0.0 if damage_event.cancelled else float(damage_event.get("amount", damage))
            hp_damage, _absorbed = _incoming_injury(
                target,
                damage,
                projectile.damage_type,
                time_s,
                rng,
                combat_events,
            )
            applied = min(hp_damage, max(0.0, target.hp))
            if source is not None and (hp_damage > 0 or _absorbed > 0):
                _record_enemy_mode_hit(target, projectile.damage_type, time_s, combat_events)
            target.hp -= applied
            if applied > 0 and source is not None:
                apply_first_damage_tremble(source, target, time_s)
            if applied > 0:
                note_enemy_first_damage(target, time_s)
                _apply_post_damage_effects(
                    source,
                    target,
                    applied,
                    time_s,
                    rng,
                    combat_events,
                )
            apply_taken_aspd_debuff(source, target, applied, time_s, projectile.damage_type)
            damage_by_type[projectile.damage_type] = (
                damage_by_type.get(projectile.damage_type, 0.0) + applied
            )
            record_enemy_damage_taken(target, applied)
            if applied > 0 and shared_damage_sink is not None:
                if target.spec.shared_pool_id:
                    shared_damage_sink(
                        target.spec.shared_pool_id,
                        applied,
                        target.spec.owner_player_id or scenario.owner_player_id,
                    )
                if target.spec.part_of:
                    shared_damage_sink(
                        target.spec.part_of,
                        applied * target.spec.damage_transfer_ratio,
                        target.spec.owner_player_id or scenario.owner_player_id,
                    )
            record_token_damage(source, applied)
            combat_events.add(f"damage:{projectile.damage_type}")
            bus.emit(
                "damaged",
                source=source,
                target=target,
                amount=applied,
                damage_type=projectile.damage_type,
            )
            if applied > 0 and projectile.active:
                projectile_skill = source.skill if source is not None else None
                if (
                    projectile_skill is not None
                    and (
                        projectile_skill.element_gauge_ratio > 0
                        or projectile_skill.element_gauge_ratio_boss > 0
                    )
                    and projectile_skill.element
                ):
                    gauge_ratio = projectile_skill.element_gauge_ratio
                    if (
                        projectile_skill.element_gauge_ratio_boss > 0
                        and target.spec.rank.upper() in {"BOSS", "LEADER"}
                    ):
                        gauge_ratio = projectile_skill.element_gauge_ratio_boss
                    gauge = (
                        applied * gauge_ratio
                        if projectile_skill.element_of_damage
                        else source.atk * gauge_ratio
                    )
                    apply_element_gauge(
                        target,
                        projectile_skill.element,
                        gauge,
                        time_s,
                        source,
                    )
            if target.hp <= 1e-9:
                if kill(target):
                    bus.emit("kill", source=source, target=target)
                    record_token_kill(source)
                    after_kill(source, target, time_s)
            else:
                if projectile.active and projectile.skill_kit is not None:
                    for status in projectile.skill_kit.on_hit:
                        _apply_status(
                            target,
                            status,
                            time_s,
                            rng,
                            combat_events,
                            source,
                        )
                if projectile.talent is not None:
                    for status in projectile.talent.on_hit:
                        _apply_status(
                            target,
                            status,
                            time_s,
                            rng,
                            combat_events,
                            source,
                        )

        def counter_attack(
            source: _OperatorState,
            attacker: _EnemyState,
            time_s: float,
        ) -> None:
            kit = source.kit
            skill_kit = source.skill_kit
            if (
                kit is None
                or skill_kit is None
                or skill_kit.counter_scale <= 0
                or not _skill_is_active(source, time_s)
            ):
                return
            if time_s + 1e-9 < source.counter_ready_at:
                return
            attack_range = _operator_range(source, time_s)
            keys = {tile.key() for tile in attack_range}
            target: _EnemyState | None
            if attacker in enemies and (
                attacker.blocked_by is source or _current_tile(attacker).key() in keys
            ):
                target = attacker
            else:
                candidates = [enemy for enemy in enemies if enemy.spawn_at <= time_s + 1e-9]
                target = min(
                    candidates,
                    key=lambda enemy: (
                        max(
                            abs(_current_tile(enemy).row - source.spec.position.row),
                            abs(_current_tile(enemy).col - source.spec.position.col),
                        ),
                        -enemy.progress,
                    ),
                    default=None,
                )
            if target is None:
                return
            source.counter_ready_at = time_s + max(
                0.05,
                _current_interval(source, time_s) * skill_kit.counter_interval_ratio,
            )
            amount = (
                source.atk
                * skill_kit.counter_scale
                * source.damage_mult
                * _operator_atk_mult(source, time_s)
            )
            amount = _damage(
                amount,
                _enemy_defense(target, time_s),
                target.res,
                source.spec.damage_type,
                target.spec.element_res,
            )
            amount *= _enemy_damage_taken_mult(target, source.spec.damage_type)
            damage_enemy(source, target, amount, source.spec.damage_type, time_s)
            combat_events.add("kit:counter")

        def cast_burst(
            source: _OperatorState,
            skill: SimSkill,
            skill_kit: SkillKit,
            time_s: float,
        ) -> None:
            burst = skill_kit.burst
            if burst is None:
                return
            attack_range = _operator_range(source, time_s)
            keys = {tile.key() for tile in attack_range}
            candidates = [
                enemy
                for enemy in enemies
                if enemy.spawn_at <= time_s + 1e-9
                and (source.spec.can_hit_fly is not False or not enemy.spec.flying)
                and _current_tile(enemy).key() in keys
            ]
            if not candidates:
                return
            blocked = [enemy for enemy in candidates if enemy.blocked_by is source]
            primary = max(
                blocked or candidates,
                key=lambda enemy: (enemy.blocked_by is source, enemy.progress),
            )
            tile = _current_tile(primary)
            if burst.radius > 0:
                victims = [
                    enemy
                    for enemy in candidates
                    if math.hypot(
                        _current_tile(enemy).row - tile.row,
                        _current_tile(enemy).col - tile.col,
                    )
                    <= burst.radius + 1e-9
                ]
            else:
                victims = candidates
            crit = 1.0
            talent = source.kit.talent if source.kit else None
            if talent is not None and talent.crit_prob > 0 and rng.random() < talent.crit_prob:
                crit = 1.0 + talent.crit_atk_pct
                combat_events.add("talent:crit")
                apply_crit_tremble(source, victims, time_s)
            damage_type = burst.damage_type or skill.damage_type or source.spec.damage_type
            for victim in list(victims):
                if victim not in enemies:
                    continue
                amount = (
                    source.atk
                    * burst.atk_scale
                    * source.damage_mult
                    * crit
                    * _operator_atk_mult(source, time_s)
                )
                amount = _damage(
                    amount,
                    _enemy_defense(victim, time_s),
                    victim.res,
                    damage_type,
                    victim.spec.element_res,
                )
                amount *= _enemy_damage_taken_mult(victim, damage_type)
                damage_enemy(source, victim, amount, damage_type, time_s)
                apply_rupture(source, victim, skill_kit, time_s)
                if skill_kit.push_force is not None:
                    pushed = push_enemy(
                        source,
                        victim,
                        skill_kit.push_force,
                        skill_kit.push_mode,
                    )
                    deal_displacement_damage(
                        source,
                        victim,
                        pushed,
                        skill_kit.push_damage_scale,
                        skill_kit.displacement_damage_type,
                        time_s,
                    )
                if skill_kit.pull_force is not None:
                    pulled = pull_enemy(
                        source,
                        victim,
                        skill_kit.pull_force,
                        skill_kit.pull_mode,
                    )
                    deal_displacement_damage(
                        source,
                        victim,
                        pulled,
                        skill_kit.pull_damage_scale,
                        skill_kit.displacement_damage_type,
                        time_s,
                    )
            if burst.def_flat < 0 and burst.def_duration > 0:
                for victim in victims:
                    if victim in enemies:
                        _apply_enemy_debuff(
                            victim,
                            OnHitDebuff(
                                def_flat=burst.def_flat,
                                duration=burst.def_duration,
                            ),
                            time_s,
                            rng,
                            combat_events,
                        )
            combat_events.add(f"skill-burst:{skill.skill_id}")

        def on_skill_start(
            source: _OperatorState,
            skill: SimSkill,
            skill_kit: SkillKit | None,
        ) -> None:
            spawn_tokens(
                source,
                "skill_start",
                skill.skill_id,
                time_s_state[0],
            )
            talent = _kit_talent(source)
            if talent is not None and talent.on_skill_start_heal_ratio > 0:
                source.hp = min(
                    source.max_hp,
                    source.hp + source.max_hp * talent.on_skill_start_heal_ratio,
                )
                combat_events.add("talent:skill-start-heal")
            if talent is not None and (
                talent.skill_start_statuses or talent.skill_start_damage_scale > 0
            ):
                candidates = [
                    enemy
                    for enemy in enemies
                    if enemy.spawn_at <= time_s_state[0] + 1e-9 and enemy.hp > 0
                ]
                if candidates:
                    target = max(candidates, key=lambda enemy: enemy.progress)
                    for status in talent.skill_start_statuses:
                        _apply_status(
                            target,
                            status,
                            time_s_state[0],
                            rng,
                            combat_events,
                            source,
                        )
                    if talent.skill_start_damage_scale > 0:
                        damage_enemy(
                            source,
                            target,
                            source.atk * talent.skill_start_damage_scale,
                            "phys",
                            time_s_state[0],
                        )
            if skill.tremble_duration > 0:
                range_keys = {tile.key() for tile in _operator_range(source, time_s_state[0])}
                for enemy in enemies:
                    if (
                        enemy.spawn_at > time_s_state[0] + 1e-9
                        or enemy.hp <= 0
                        or enemy.spec.flying
                    ):
                        continue
                    tile = _current_tile(enemy)
                    if tile.key() in range_keys or enemy.blocked_by is source:
                        enemy.tremble_until = max(
                            enemy.tremble_until,
                            time_s_state[0] + frame_seconds(skill.tremble_duration),
                        )
                        combat_events.add("status:tremble")
            if source.equip_attract_duration > 0:
                radius = max(0.0, source.equip_attract_radius or 1.5)
                for enemy in enemies:
                    if enemy.spawn_at > time_s_state[0] + 1e-9 or enemy.hp <= 0:
                        continue
                    distance = math.hypot(
                        enemy.row - source.spec.position.row,
                        enemy.col - source.spec.position.col,
                    )
                    if distance > radius + 1e-9:
                        continue
                    _apply_status(
                        enemy,
                        OnHitStatus(
                            key="attract",
                            duration=source.equip_attract_duration,
                        ),
                        time_s_state[0],
                        rng,
                        combat_events,
                        source,
                    )
                combat_events.add("equipment:attract")
            if skill_kit is not None and skill_kit.immediate and skill_kit.burst is not None:
                cast_burst(source, skill, skill_kit, time_s_state[0])
            generic_zone_duration = 0.0
            if skill is not None:
                generic_zone_duration = max(
                    0.0,
                    float(skill.bb.get("projectile_delay_time") or 0.0),
                )
                if generic_zone_duration > 0 and source.spec.talents:
                    has_nearby_ally = any(
                        ally is not source
                        and ally.hp > 0
                        and math.hypot(
                            ally.spec.position.row - source.spec.position.row,
                            ally.spec.position.col - source.spec.position.col,
                        )
                        <= 1.5 + 1e-9
                        for ally in operators
                    )
                    if has_nearby_ally:
                        talent_extend = max(
                            (
                                float(effect.bb.get("projectile_extend") or 0.0)
                                for effect in source.spec.talents
                            ),
                            default=0.0,
                        )
                        talent_cap = min(
                            (
                                float(effect.bb.get("projectile_extend_max") or 0.0)
                                for effect in source.spec.talents
                                if float(effect.bb.get("projectile_extend_max") or 0.0) > 0
                            ),
                            default=talent_extend,
                        )
                        generic_zone_duration += min(talent_extend, talent_cap)
            zone_duration = max(
                skill_kit.zone_duration if skill_kit is not None else 0.0,
                generic_zone_duration,
            )
            if (
                skill_kit is not None
                and zone_duration > 0
                and (
                    skill_kit.zone_scale > 0
                    or skill_kit.zone_ally_regen_ratio > 0
                    or skill_kit.zone_statuses
                )
            ):
                in_range = [
                    enemy
                    for enemy in enemies
                    if enemy.spawn_at <= time_s_state[0] + 1e-9
                    and enemy.hp > 0
                    and _current_tile(enemy).key()
                    in {tile.key() for tile in _operator_range(source, time_s_state[0])}
                ]
                if in_range:
                    tile = _current_tile(max(in_range, key=lambda enemy: enemy.progress))
                else:
                    d_row, d_col = turn_offset(0, 1, source.spec.direction)
                    tile = GridPosition(
                        row=source.spec.position.row + d_row,
                        col=source.spec.position.col + d_col,
                    )
                zones.append(
                    _ZoneState(
                        source=source,
                        row=tile.row,
                        col=tile.col,
                        radius=skill_kit.zone_radius,
                        until=time_s_state[0] + frame_seconds(zone_duration),
                        next_pulse=time_s_state[0],
                        interval=max(0.05, skill_kit.zone_interval),
                        scale=skill_kit.zone_scale,
                        damage_type=skill_kit.zone_damage_type,
                        statuses=skill_kit.zone_statuses,
                        regen_ratio=skill_kit.zone_ally_regen_ratio,
                    )
                )
                combat_events.add("kit:zone")

        def apply_token_steal(token: _OperatorState, target: _EnemyState) -> None:
            if not token.spec.is_token or token.token_steal_atk <= 0:
                return
            gain_atk = min(
                token.token_steal_atk,
                max(0.0, token.token_steal_atk_max - token.token_stolen_atk),
            )
            gain_def = min(
                token.token_steal_def,
                max(0.0, token.token_steal_def_max - token.token_stolen_def),
            )
            if gain_atk <= 0 and gain_def <= 0:
                return
            token.token_stolen_atk += gain_atk
            token.token_stolen_def += gain_def
            token.atk += gain_atk
            token.defense += gain_def
            target.atk = max(0.0, target.atk - gain_atk)
            target.defense = max(0.0, target.defense - gain_def)
            combat_events.add("token:steal")

        def spawn_token_clone(token: _OperatorState, time_s: float) -> None:
            owner = next(
                (
                    state
                    for state in operators
                    if not state.spec.is_token
                    and state.spec.operator_id == token.spec.owner_operator_id
                ),
                None,
            )
            if owner is None:
                return
            clone = SimTokenSpawn(
                token_id=token.spec.token_id,
                name=token.spec.name,
                trigger="clone",
                duration=token.token_split_duration,
                spawn_mode="adjacent",
                hp=token.max_hp,
                atk=token.atk,
                defense=token.defense,
                res=token.res,
                block=token.block,
                attack_interval=token.spec.attack_interval,
                range_offsets=token.spec.range_offsets,
                can_hit_fly=bool(token.spec.can_hit_fly),
                damage_type=token.spec.damage_type,
                deploy_limit=0,
                placeable=False,
                remove_with_owner=True,
                token_role="water_copy",
                copy_stat_scale=1.0,
                is_clone=True,
                no_attack=token.spec.no_attack,
                untargetable=token.spec.untargetable,
            )
            spawn_tokens(owner, "clone", "", time_s, spawns=[clone])
            combat_events.add("token:split")

        time_s_state = [0.0]
        projectiles: list[_Projectile] = []
        operator_projectiles: list[_OperatorProjectile] = []
        # ``Attack.attack@*`` delayed shells / multi-stone volleys.  Entries are
        # (impact time, source, row, col, atk scale, damage type, radius,
        #  follow primary, primary target).
        pending_enemy_stones: list[
            tuple[
                float,
                _EnemyState,
                float,
                float,
                float,
                str,
                float,
                bool,
                _OperatorState | None,
            ]
        ] = []

        def cancel_enemy_windup(enemy: _EnemyState) -> None:
            enemy.pending_target = None
            enemy.pending_strike_at = 0.0

        def strike_enemy(enemy: _EnemyState, target: _OperatorState, time_s: float) -> None:
            if enemy.spec.apply_way != "MELEE" and enemy.spec.range_radius > 0:
                values = _enemy_talent_values(enemy)
                delay = max(
                    0.0,
                    values.get(
                        "attack@projectile_delay_time",
                        values.get("projectile_delay_time", 0.0),
                    ),
                )
                speed = max(1e-6, values.get("projectile_move_speed", ENEMY_PROJECTILE_SPEED))
                life_time = max(0.0, values.get("projectile_life_time", 0.0))
                projectiles.append(
                    _Projectile(
                        source=enemy,
                        target=target,
                        row=enemy.row,
                        col=enemy.col,
                        speed=speed,
                        delay=delay,
                        life_time=life_time,
                    )
                )
                combat_events.add("projectile:enemy")
                bus.emit("projectile_fire", source=enemy, target=target)
                return
            resolve_enemy_strike(enemy, target, time_s)

        def normal_attack_extra_targets(
            enemy: _EnemyState,
            primary: _OperatorState,
        ) -> list[_OperatorState]:
            """Extra operators hit by one multi-target normal attack.

            ``normal_targets`` comes from ``Passive.attack@max_target`` and is
            already capped by the single-lane batch cap.  PRTS says 茧 hits the
            highest-HP units "on each field", so a ranged attacker with no
            explicit range radius volleys across the whole field; melee
            attackers still only reach their blocker.
            """

            limit = enemy.spec.normal_targets
            if enemy.spec.normal_batch_max_target > 0:
                limit = min(limit, enemy.spec.normal_batch_max_target)
            if limit <= 1:
                return []

            def in_reach(ally: _OperatorState) -> bool:
                if _enemy_target_in_range(enemy, ally):
                    return True
                return enemy.spec.apply_way != "MELEE" and enemy.spec.range_radius <= 0

            candidates = [
                ally
                for ally in operators
                if ally is not primary
                and ally.hp > 0
                and not ally.spec.untargetable
                and in_reach(ally)
            ]
            candidates.sort(key=lambda ally: (-ally.hp, ally.spec.aggro_seq))
            return candidates[: limit - 1]

        def schedule_enemy_stone(
            enemy: _EnemyState,
            target: _OperatorState | None,
            *,
            at: float,
            row: float,
            col: float,
            radius: float,
            damage_type: str,
            follow_primary: bool = False,
        ) -> None:
            pending_enemy_stones.append(
                (
                    at,
                    enemy,
                    row,
                    col,
                    1.0,
                    damage_type,
                    max(0.0, radius),
                    follow_primary,
                    target,
                )
            )

        def advance_enemy_stones(time_s: float) -> None:
            """Land delayed normal-attack shells / catapult stones."""

            for entry in list(pending_enemy_stones):
                at, source, row, col, _, damage_type, radius, follow, primary = entry
                if time_s + 1e-9 < at:
                    continue
                pending_enemy_stones.remove(entry)
                if follow and primary is not None and primary.hp > 0:
                    row = float(primary.spec.position.row)
                    col = float(primary.spec.position.col)
                amount = _enemy_attack_power(source, time_s)
                hit: set[int] = set()
                for ally in list(operators):
                    if ally.hp <= 0:
                        continue
                    distance = math.hypot(
                        ally.spec.position.row - row,
                        ally.spec.position.col - col,
                    )
                    if distance <= radius + 1e-9:
                        damage_operator(source, ally, amount, damage_type, time_s)
                        hit.add(id(ally))
                # Catapult stones force the locked target even if it stepped
                # just outside the splash radius.
                if follow and primary is not None and primary.hp > 0 and id(primary) not in hit:
                    damage_operator(source, primary, amount, damage_type, time_s)
                combat_events.add("enemy:normal-stone")

        def apply_normal_attack_cold(
            enemy: _EnemyState,
            target: _OperatorState,
            time_s: float,
        ) -> None:
            if enemy.normal_cold <= 0:
                return
            if time_s + 1e-9 < target.cold_until:
                target.freeze_until = max(target.freeze_until, time_s + enemy.normal_cold)
                combat_events.add("status:freeze")
            else:
                target.cold_until = max(target.cold_until, time_s + enemy.normal_cold)
                combat_events.add("status:cold")

        def normal_attack_chain_targets(
            enemy: _EnemyState,
            target: _OperatorState,
        ) -> list[_OperatorState]:
            """Jump targets for ``Attack.attack@chain`` / ``Summon.attack``."""

            if enemy.normal_chain_jumps > 0:
                jumps = enemy.normal_chain_jumps
            elif enemy.normal_chain_targets > 1:
                jumps = enemy.normal_chain_targets - 1
            else:
                return []
            radius = enemy.normal_chain_radius or 2.5
            seen = {id(target)}
            previous = target
            result: list[_OperatorState] = []
            for _ in range(min(8, jumps)):
                candidates = [
                    ally
                    for ally in operators
                    if ally.hp > 0
                    and id(ally) not in seen
                    and math.hypot(
                        ally.spec.position.row - previous.spec.position.row,
                        ally.spec.position.col - previous.spec.position.col,
                    )
                    <= radius + 1e-9
                ]
                if not candidates:
                    break
                candidates.sort(
                    key=lambda ally: (
                        math.hypot(
                            ally.spec.position.row - previous.spec.position.row,
                            ally.spec.position.col - previous.spec.position.col,
                        ),
                        ally.spec.aggro_seq,
                    )
                )
                previous = candidates[0]
                seen.add(id(previous))
                result.append(previous)
            return result

        def apply_epdamage_chain(
            enemy: _EnemyState,
            target: _OperatorState,
            time_s: float,
        ) -> None:
            """``epdamage.attack@*`` chain (责罚者 ``kitDkmage``).

            After a normal attack lands, up to ``max_target - 1`` nearest other
            operators within ``projectile_range`` of the previous victim take
            ``chain.atk_scale``-decaying arts damage (and apoptosis gauge when
            ``ep_damage_ratio`` is present).  The talent blackboard is read from
            ``spec.talents``; skill-dealt damage does not trigger the chain yet.
            """

            values = _enemy_talent_values(enemy)
            radius = max(0.0, values.get("epdamage.attack@projectile_range", 0.0))
            jumps = max(0, int(values.get("epdamage.attack@max_target", 0.0)) - 1)
            scale = max(0.0, values.get("epdamage.attack@chain.atk_scale", 0.0))
            ratio = max(0.0, values.get("epdamage.attack@ep_damage_ratio", 0.0))
            if radius <= 0 or jumps <= 0 or scale <= 0:
                return
            base = _enemy_attack_power(enemy, time_s)
            seen = {id(target)}
            previous = target
            multiplier = scale
            for _ in range(min(8, jumps)):
                candidates = [
                    ally
                    for ally in operators
                    if ally.hp > 0
                    and id(ally) not in seen
                    and math.hypot(
                        ally.spec.position.row - previous.spec.position.row,
                        ally.spec.position.col - previous.spec.position.col,
                    )
                    <= radius + 1e-9
                ]
                if not candidates:
                    break
                previous = min(
                    candidates,
                    key=lambda ally: (
                        math.hypot(
                            ally.spec.position.row - previous.spec.position.row,
                            ally.spec.position.col - previous.spec.position.col,
                        ),
                        ally.spec.aggro_seq,
                    ),
                )
                seen.add(id(previous))
                damage_operator(
                    enemy,
                    previous,
                    base * multiplier,
                    "arts",
                    time_s,
                )
                if ratio > 0 and previous.hp > 0:
                    apply_element_gauge(
                        previous,
                        "apoptosis",
                        base * ratio * multiplier,
                        time_s,
                        enemy,
                    )
                multiplier *= scale
            combat_events.add("enemy:epdamage-chain")

        def resolve_enemy_strike(
            enemy: _EnemyState,
            target: _OperatorState,
            time_s: float,
        ) -> None:
            record_enemy_attack(enemy)
            if enemy_skill_attack(enemy, target, time_s):
                enemy.hold_until = max(
                    enemy.hold_until, time_s + frame_seconds(enemy.spec.attack_rest)
                )
                return
            if enemy.normal_shell_delay >= 0:
                # 萨卡兹子裔轰击者: the shell lands on the target's tile and
                # explodes after ``projectile_delay_time`` seconds for 100% ATK
                # physical damage in ``projectile_radius``.
                row = float(target.spec.position.row)
                col = float(target.spec.position.col)
                bound = enemy.normal_shell_offset_bound
                if bound > 0:
                    row += bound
                schedule_enemy_stone(
                    enemy,
                    target,
                    at=time_s + frame_seconds(enemy.normal_shell_delay),
                    row=row,
                    col=col,
                    radius=enemy.normal_shell_radius,
                    damage_type="phys",
                )
                combat_events.add("enemy:shell-fired")
                return
            if enemy.normal_volley_times > 1:
                # 自制投石机: ``times`` stones ``hit_interval`` apart, each
                # splashing around the target's current position.
                for index in range(enemy.normal_volley_times):
                    schedule_enemy_stone(
                        enemy,
                        target,
                        at=time_s + frame_seconds(enemy.normal_volley_interval * index),
                        row=float(target.spec.position.row),
                        col=float(target.spec.position.col),
                        radius=enemy.normal_volley_radius,
                        damage_type="phys",
                        follow_primary=True,
                    )
                combat_events.add("enemy:normal-volley")
                return
            if enemy.stuncombat_every > 0:
                enemy.stuncombat_count += 1
                if enemy.stuncombat_count % enemy.stuncombat_every == 0:
                    target.stun_until = max(target.stun_until, time_s + enemy.stuncombat_duration)
                    combat_events.add("enemy-skill:stuncombat")
                    combat_events.add("status:stun")
            if target.spec.dodge > 0 and rng.random() < min(1.0, target.spec.dodge):
                combat_events.add("dodge:all")
                counter_attack(target, enemy, time_s)
                return
            kit = target.kit
            talent = kit.talent if kit else None
            dodge = talent.physical_dodge if talent else 0.0
            skill_kit = target.skill_kit
            if skill_kit is not None and _skill_is_active(target, time_s):
                dodge += skill_kit.dodge_phys
            if enemy.spec.damage_type == "phys" and dodge > 0 and rng.random() < min(1.0, dodge):
                combat_events.add("dodge:phys")
                if talent is not None and talent.dodge_aspd > 0:
                    target.aspd_bonus = talent.dodge_aspd
                    target.aspd_bonus_until = time_s + frame_seconds(talent.dodge_aspd_duration)
                    combat_events.add("talent:dodge-aspd")
                counter_attack(target, enemy, time_s)
                return
            raw_attack = _enemy_attack_power(enemy, time_s) * max(1, enemy.spec.normal_hits)
            headshot_triggered = False
            if not enemy.first_attack_used:
                raw_attack *= enemy.first_attack_scale
                enemy.first_attack_used = True
            elif not enemy.headshot_used:
                raw_attack *= enemy.headshot_scale
                enemy.headshot_used = True
                headshot_triggered = True
            if _enemy_has_prefab(enemy, "PollutedRangedAtk") and enemy.blocked_by is target:
                raw_attack *= 2.0
            if _enemy_has_prefab(enemy, "InvisibleCombat") and enemy.blocked_by is target:
                for skill in enemy.spec.skills:
                    if skill.prefab_key == "InvisibleCombat":
                        raw_attack *= max(1.0, skill.atk_scale)
                        break
            damage = _damage(
                raw_attack,
                _operator_defense(target, time_s),
                _operator_res(target, time_s),
                enemy.spec.damage_type,
                target.spec.element_res,
                def_ignore_flat=_attacker_penetration(enemy)[0],
                def_ignore_pct=_attacker_penetration(enemy)[1],
                res_ignore_flat=_attacker_penetration(enemy)[2],
                res_ignore_pct=_attacker_penetration(enemy)[3],
            )
            damage *= _operator_damage_taken_mult(target)
            damage *= max(0.0, 1.0 - target.bond_doc_res)
            damage *= _elemental_scale(target, enemy.spec.damage_type)
            damage_event = bus.emit(
                "before_damage",
                source=enemy,
                target=target,
                amount=damage,
                damage_type=enemy.spec.damage_type,
            )
            damage = 0.0 if damage_event.cancelled else float(damage_event.get("amount", damage))
            if talent is not None and talent.on_damaged_debuff is not None:
                _apply_enemy_debuff(
                    enemy,
                    talent.on_damaged_debuff,
                    time_s,
                    rng,
                    combat_events,
                )
            had_shield = target.shield > 0
            hp_damage, _absorbed = _incoming_injury(
                target,
                damage,
                enemy.spec.damage_type,
                time_s,
                rng,
                combat_events,
                ignore_dodge=True,
            )
            target.hp -= hp_damage
            record_operator_damage_taken(target, hp_damage)
            record_enemy_damage(enemy, hp_damage)
            if hp_damage > 0:
                apply_epdamage_chain(enemy, target, time_s)
            extra_targets = normal_attack_extra_targets(enemy, target)
            for ally in extra_targets:
                damage_operator(
                    enemy,
                    ally,
                    raw_attack,
                    enemy.spec.damage_type,
                    time_s,
                )
            if extra_targets:
                combat_events.add("enemy:multi-target")
            apply_normal_attack_cold(enemy, target, time_s)
            chain_targets = normal_attack_chain_targets(enemy, target)
            if chain_targets:
                chain_scale = 1.0
                for ally in chain_targets:
                    chain_scale *= enemy.normal_chain_scale
                    damage_operator(
                        enemy,
                        ally,
                        raw_attack * chain_scale,
                        enemy.spec.damage_type,
                        time_s,
                    )
                    apply_normal_attack_cold(enemy, ally, time_s)
                combat_events.add("enemy:normal-chain")
            charge = enemy.spec.charge
            if charge is not None:
                max_jumps = charge.chain_targets + charge.targets_per_stack * enemy.charge_stacks
                if max_jumps > 0:
                    chain_candidates = [
                        ally
                        for ally in operators
                        if ally is not target
                        and ally.hp > 0
                        and math.hypot(
                            ally.spec.position.row - target.spec.position.row,
                            ally.spec.position.col - target.spec.position.col,
                        )
                        <= charge.chain_radius + 1e-9
                    ]
                    chain_candidates.sort(
                        key=lambda ally: math.hypot(
                            ally.spec.position.row - target.spec.position.row,
                            ally.spec.position.col - target.spec.position.col,
                        )
                    )
                    chain_scale = 1.0
                    for ally in chain_candidates[:max_jumps]:
                        chain_scale *= charge.chain_scale
                        damage_operator(
                            enemy,
                            ally,
                            raw_attack * chain_scale,
                            enemy.spec.damage_type,
                            time_s,
                        )
                    if chain_candidates:
                        combat_events.add("enemy:charge-chain")
            zone = enemy.spec.projectile_boom_zone
            if zone is not None and zone.duration > 0:
                death_zones.append(
                    (
                        enemy,
                        target.spec.position.row,
                        target.spec.position.col,
                        time_s + frame_seconds(zone.duration),
                        time_s,
                        zone,
                    )
                )
                combat_events.add("enemy:projectile-boom-zone")
            if headshot_triggered:
                if enemy.headshot_disarm > 0:
                    target.disarm_until = max(
                        target.disarm_until,
                        time_s + enemy.headshot_disarm,
                    )
                    combat_events.add("status:disarm")
                if enemy.headshot_sp != 0:
                    _gain_sp(target, enemy.headshot_sp, time_s)
            # ``Bleeding.attack@*`` (逐腐兽): arts DoT applied on every hit.
            # The flat blackboard damage and an optional max-HP ratio share the
            # generic ``dot_damage`` / ``dot_interval`` tick path.
            bleed_tick = enemy.bleeding_damage
            if enemy.bleeding_max_hp_ratio > 0:
                bleed_tick += enemy.bleeding_max_hp_ratio * target.max_hp
            if hp_damage > 0 and bleed_tick > 0 and enemy.bleeding_duration > 0:
                target.dot_damage = max(target.dot_damage, bleed_tick)
                target.dot_damage_type = "arts"
                target.dot_until = max(
                    target.dot_until,
                    time_s + frame_seconds(enemy.bleeding_duration),
                )
                target.dot_next = min(
                    target.dot_next if target.dot_next > 0 else time_s + enemy.bleeding_interval,
                    time_s + enemy.bleeding_interval,
                )
                target.dot_interval = enemy.bleeding_interval
                target.dot_source = enemy
                combat_events.add("status:bleeding")
            if enemy.spec.attack_element and enemy.spec.attack_element_ratio > 0:
                apply_element_gauge(
                    target,
                    enemy.spec.attack_element,
                    _enemy_attack_power(enemy, time_s) * enemy.spec.attack_element_ratio,
                    time_s,
                    enemy,
                )
            if (
                hp_damage > 0
                and talent is not None
                and talent.damage_reflect_scale > 0
                and (not talent.damage_reflect_requires_shield or had_shield)
            ):
                damage_enemy(
                    target,
                    enemy,
                    target.atk * talent.damage_reflect_scale * _operator_atk_mult(target, time_s),
                    talent.damage_reflect_type,
                    time_s,
                )
                combat_events.add("talent:damage-reflect")
            bus.emit(
                "damaged",
                source=enemy,
                target=target,
                amount=hp_damage,
                damage_type=enemy.spec.damage_type,
            )
            if hp_damage > 0:
                gain_sp_on_damage(target)
            active_kit = _active_kit(target, time_s)
            if active_kit is not None and active_kit.counter_on_damaged_scale > 0:
                counter = target.defense * active_kit.counter_on_damaged_scale
                counter = _damage(
                    counter,
                    _enemy_defense(enemy, time_s),
                    enemy.res,
                    "phys",
                    enemy.spec.element_res,
                )
                counter *= _enemy_damage_taken_mult(enemy, "phys")
                damage_enemy(target, enemy, counter, "phys", time_s)
                combat_events.add("kit:counter")
            if (
                target.skill is not None
                and _skill_is_active(target, time_s)
                and target.skill.counter_scale > 0
            ):
                counter = target.atk * target.skill.counter_scale
                counter = _damage(
                    counter,
                    _enemy_defense(enemy, time_s),
                    enemy.res,
                    target.skill.counter_damage_type,
                    enemy.spec.element_res,
                )
                counter *= _enemy_damage_taken_mult(enemy, target.skill.counter_damage_type)
                damage_enemy(
                    target,
                    enemy,
                    counter,
                    target.skill.counter_damage_type,
                    time_s,
                )
                combat_events.add("skill:counter")
            if active_kit is not None and active_kit.min_hp > 0 and target.hp < active_kit.min_hp:
                target.hp = active_kit.min_hp
                combat_events.add("skill:min-hp")
            if target.hp <= 1e-9:
                handle_lethal(target, enemy, time_s)

        time_s = 0.0
        dt = scenario.tick_s
        while time_s <= scenario.max_time_s + 1e-9:
            time_s_state[0] = time_s
            # Tick order (SIM.md §1):
            # scheduled callbacks -> spawns -> DP -> buffs -> enemies (attack,
            # move, block) -> enemy tile index -> allies (skill tick, attack)
            # -> rates -> projectiles -> auto-redeploys -> boss pool sync
            # -> tick hook -> release hooks -> time += TICK -> end checks.
            #
            # Scheduled timers, token expiry and spawns.
            for token in list(operators):
                if (
                    token.spec.is_token
                    and token.spec.expire_at >= 0
                    and time_s + 1e-9 >= token.spec.expire_at
                ):
                    remove_operator(token)
            for enemy in enemies:
                if not enemy.spawn_announced and enemy.spawn_at <= time_s + 1e-9:
                    enemy.spawn_announced = True
                    bus.emit("spawn", side="enemy", unit=enemy)
                    combat_events.add("spawn:enemy")
            for item in list(pending_enemy_spawns):
                spawn_at, spec, row, col, progress, off_path = item
                if time_s + 1e-9 < spawn_at:
                    continue
                pending_enemy_spawns.remove(item)
                child_spec = spec.model_copy(update={"path": spec.path})
                child = _make_enemy_state(child_spec, time_s)
                child.row = row
                child.col = col
                child.progress = progress
                child.off_path = off_path
                child.spawn_announced = True
                enemies.append(child)
                bus.emit("spawn", side="enemy", unit=child)
                combat_events.add(f"enemy:death-spawn:{spec.enemy_id}")
            sargon_tick(time_s)
            doc_tick(time_s)
            if scenario.economy_enabled:
                for index, retreat_action in enumerate(scenario.retreat_actions):
                    if index in retreat_applied or time_s + 1e-9 < retreat_action.at_s:
                        continue
                    retreat_applied.add(index)
                    retreat_operator(retreat_action.operator_id, time_s)
                for index, redeploy_action in enumerate(scenario.redeploy_actions):
                    if index in redeploy_applied or time_s + 1e-9 < redeploy_action.at_s:
                        continue
                    redeploy_applied.add(index)
                    redeploy_operator(
                        redeploy_action.operator_id,
                        redeploy_action.position,
                        time_s,
                    )
            for enemy in list(enemies):
                if enemy.teleport_index >= len(enemy.spec.teleports):
                    continue
                teleport = enemy.spec.teleports[enemy.teleport_index]
                if time_s + 1e-9 < teleport.at_s:
                    continue
                release(enemy)
                enemy.row = float(teleport.to.row)
                enemy.col = float(teleport.to.col)
                enemy.progress = float(nearest_path_index(enemy))
                enemy.off_path = True
                enemy.repath.clear()
                enemy.repath_index = 0
                enemy.repath_failed = False
                enemy.hidden_until = time_s + frame_seconds(teleport.wait_s)
                enemy.teleport_index += 1
                combat_events.add(f"enemy:teleport:{enemy.spec.enemy_id}")
                bus.emit("enemy_teleport", enemy=enemy)
            for operator in list(operators):
                if operator.spec.is_token or operator.summon_ready_done:
                    continue
                operator.summon_ready_done = True
                for spawn in operator.spec.start_tokens:
                    summon_ready.append((operator.spec.operator_id, spawn))
                    combat_events.add(f"summon:ready:{spawn.token_id}")
            for index, placement in enumerate(scenario.summon_placements):
                if index in summon_placements_applied or time_s + 1e-9 < placement.at_s:
                    continue
                owner = next(
                    (
                        state
                        for state in operators
                        if not state.spec.is_token
                        and state.spec.operator_id == placement.owner_operator_id
                    ),
                    None,
                )
                if owner is None:
                    continue
                match = next(
                    (
                        spawn
                        for owner_id, spawn in summon_ready
                        if owner_id == placement.owner_operator_id
                        and spawn.token_id == placement.token_id
                    ),
                    None,
                )
                if match is None:
                    continue
                spawn_tokens(
                    owner,
                    "placement",
                    "",
                    time_s,
                    spawns=[match],
                    position_override=placement.position,
                )
                summon_ready.remove((placement.owner_operator_id, match))
                summon_placements_applied.add(index)
                combat_events.add(f"summon:deploy:{placement.token_id}")
            if scenario.auto_deploy_summons:
                for owner_id, spawn in list(summon_ready):
                    owner = next(
                        (
                            state
                            for state in operators
                            if not state.spec.is_token and state.spec.operator_id == owner_id
                        ),
                        None,
                    )
                    if owner is not None:
                        spawn_tokens(
                            owner,
                            "auto",
                            "",
                            time_s,
                            spawns=[spawn],
                        )
                    summon_ready.remove((owner_id, spawn))
            for token in list(operators):
                if not token.spec.is_token or token.spec.trap_radius <= 0:
                    continue
                tile = token.spec.position
                triggered = any(
                    enemy.spawn_at <= time_s + 1e-9
                    and math.hypot(
                        _current_tile(enemy).row - tile.row,
                        _current_tile(enemy).col - tile.col,
                    )
                    <= token.spec.trap_radius + 1e-9
                    for enemy in enemies
                )
                if not triggered:
                    continue
                owner = next(
                    (
                        state
                        for state in operators
                        if not state.spec.is_token
                        and state.spec.operator_id == token.spec.owner_operator_id
                    ),
                    None,
                )
                base_atk = owner.atk if owner is not None else token.atk
                victims = [
                    enemy
                    for enemy in enemies
                    if enemy.spawn_at <= time_s + 1e-9
                    and math.hypot(
                        _current_tile(enemy).row - tile.row,
                        _current_tile(enemy).col - tile.col,
                    )
                    <= token.spec.trap_explode_radius + 1e-9
                ]
                for enemy in victims:
                    amount = base_atk * token.spec.trap_damage_scale
                    amount = _damage(
                        amount,
                        _enemy_defense(enemy, time_s),
                        enemy.res,
                        token.spec.damage_type,
                        enemy.spec.element_res,
                    )
                    amount *= _enemy_damage_taken_mult(enemy, token.spec.damage_type)
                    damage_enemy(
                        token,
                        enemy,
                        amount,
                        token.spec.damage_type,
                        time_s,
                    )
                    if enemy in enemies and token.spec.trap_stun > 0:
                        enemy.stun_until = max(
                            enemy.stun_until,
                            time_s + token.spec.trap_stun,
                        )
                        combat_events.add("status:stun")
                combat_events.add(f"token:trap:{token.spec.token_id}")
                remove_operator(token)
            # DP: accrues every frame until the wave cap.
            dp = min(scenario.dp_max, dp + scenario.dp_per_sec * dt)
            # Buffs: enemy status expiry, DoT, friendly auras, HP regen and fixed zones.
            for enemy in list(enemies):
                _expire_enemy_buff(enemy, time_s)
                _expire_enemy_debuffs(enemy, time_s)
                if _sync_enemy_refraction(enemy, time_s):
                    combat_events.add("enemy:refraction-hp-lost")
                if (
                    enemy.dot_damage > 0
                    and enemy.dot_source is not None
                    and time_s + 1e-6 >= enemy.dot_next
                    and time_s <= enemy.dot_until + 1e-9
                ):
                    damage_enemy(
                        enemy.dot_source,
                        enemy,
                        enemy.dot_damage,
                        enemy.dot_damage_type,
                        time_s,
                        trigger_effects=False,
                    )
                    enemy.dot_next = round(enemy.dot_next + enemy.dot_interval, 10)
                    combat_events.add("dot:tick")
                if enemy.dot_until >= 0 and time_s > enemy.dot_until + 1e-9:
                    enemy.dot_damage = 0.0
                    enemy.dot_until = -1.0
                    enemy.dot_source = None
                    enemy.bond_dot_stacks = 0
                # ``Bleeding.hp_ratio`` without a duration (莱塔尼亚 summon
                # records 9025/9026): the unit loses its own max-HP ratio on
                # the ``Bleeding.interval`` period.  Upstream reads these keys
                # in ``regulation.js`` when the bond builds the token.
                if (
                    enemy.bleeding_self_next >= 0
                    and enemy.hp > 0
                    and time_s + 1e-9 >= enemy.bleeding_self_next
                ):
                    guard = 0
                    while guard < 16 and enemy.hp > 0 and time_s + 1e-9 >= enemy.bleeding_self_next:
                        guard += 1
                        enemy.bleeding_self_next = round(
                            enemy.bleeding_self_next + enemy.bleeding_interval,
                            10,
                        )
                        enemy.hp = max(
                            0.0,
                            enemy.hp - enemy.bleeding_max_hp_ratio * enemy.max_hp,
                        )
                        combat_events.add("enemy:bleeding-self")
                    if enemy.hp <= 1e-9:
                        kill(enemy)
                        continue
                if enemy.hp_regen > 0 and enemy.hp > 0:
                    enemy.hp = min(enemy.max_hp, enemy.hp + enemy.hp_regen * dt)
                if enemy.downed and time_s + 1e-9 >= enemy.revive_until:
                    enemy.downed = False
                    enemy.revive_until = -1.0
                    enemy.hp = enemy.max_hp
                    combat_events.add("enemy:revive")
                expire_stone(enemy, time_s)
                stack = enemy.spec.stack
                if stack is not None and enemy.stack_count < stack.max_stacks:
                    guard = 0
                    while (
                        enemy.stack_next >= 0
                        and time_s + 1e-9 >= enemy.stack_next
                        and enemy.stack_count < stack.max_stacks
                        and guard < 8
                    ):
                        guard += 1
                        enemy.stack_count += 1
                        enemy.stack_atk_pct += stack.atk_add
                        enemy.speed += stack.speed_add
                        enemy.stack_next = round(enemy.stack_next + stack.interval, 10)
                    if guard:
                        combat_events.add("enemy:stack")
                passive = enemy.spec.passive
                if passive is not None and enemy.hp > 0:
                    if passive.self_damage_ratio > 0 or passive.self_damage_flat > 0:
                        loss = (
                            passive.self_damage_ratio * enemy.max_hp + passive.self_damage_flat
                        ) * dt
                        if loss > 0:
                            enemy.hp = max(0.0, enemy.hp - loss)
                            combat_events.add("enemy:passive-self-damage")
                            if enemy.hp <= 1e-9:
                                kill(enemy)
                                continue
                    if (
                        passive.speed_interval > 0
                        and enemy.speed_ramp_next >= 0
                        and time_s + 1e-9 >= enemy.speed_ramp_next
                        and (
                            passive.speed_max_time <= 0
                            or time_s <= enemy.spawn_at + passive.speed_max_time + 1e-9
                        )
                    ):
                        guard = 0
                        while (
                            enemy.speed_ramp_next >= 0
                            and time_s + 1e-9 >= enemy.speed_ramp_next
                            and (
                                passive.speed_max_time <= 0
                                or enemy.speed_ramp_next
                                <= enemy.spawn_at + passive.speed_max_time + 1e-9
                            )
                            and guard < 64
                        ):
                            guard += 1
                            enemy.speed += passive.speed_add
                            enemy.speed_ramp_next = round(
                                enemy.speed_ramp_next + passive.speed_interval, 10
                            )
                        combat_events.add("enemy:passive-speed")
                    if (
                        passive.unblocked_interval > 0
                        and enemy.blocked_by is None
                        and enemy.passive_next >= 0
                        and time_s + 1e-9 >= enemy.passive_next
                    ):
                        guard = 0
                        while time_s + 1e-9 >= enemy.passive_next and guard < 16:
                            guard += 1
                            enemy.passive_next = round(
                                enemy.passive_next + passive.unblocked_interval, 10
                            )
                            for operator in list(operators):
                                if operator.hp <= 0:
                                    continue
                                if (
                                    math.hypot(
                                        operator.spec.position.row - enemy.row,
                                        operator.spec.position.col - enemy.col,
                                    )
                                    <= passive.unblocked_radius + 1e-9
                                ):
                                    damage_operator(
                                        enemy,
                                        operator,
                                        enemy.atk * passive.unblocked_atk_scale,
                                        passive.unblocked_damage_type,
                                        time_s,
                                    )
                        combat_events.add("enemy:passive-pulse")
            for enemy in list(enemies):
                enemy_aura = enemy.spec.aura
                if enemy_aura is None or enemy.hp <= 0:
                    continue
                guard = 0
                while time_s + 1e-9 >= enemy.aura_next and guard < 16:
                    guard += 1
                    enemy.aura_next = round(enemy.aura_next + enemy_aura.interval, 10)
                    for operator in list(operators):
                        if operator.spec.flying and not enemy_aura.affects_flying:
                            continue
                        if operator.spec.stealth and not enemy_aura.affects_stealth:
                            continue
                        if (
                            math.hypot(
                                operator.spec.position.row - enemy.row,
                                operator.spec.position.col - enemy.col,
                            )
                            <= enemy_aura.radius + 1e-9
                        ):
                            damage_operator(
                                enemy,
                                operator,
                                enemy_aura.damage_per_sec * enemy_aura.interval,
                                enemy_aura.damage_type,
                                time_s,
                            )
                    combat_events.add("enemy:aura")
            for ally in operators:
                ally.aura_atk_pct = 0.0
                ally.aura_def_pct = 0.0
                ally.aura_aspd = 0.0
                ally.aura_res_flat = 0.0
                ally.aura_dr = 0.0
                ally.aura_regen_ratio = 0.0
                ally.aura_element_gauge_resist = 0.0
                ally.block_penalty = 0
                ally.device_atk_pct = 0.0
                ally.terrain_aspd = 0.0
            for enemy in enemies:
                enemy.aura_atk_mult = 1.0
                enemy.aura_def_flat = 0.0
                enemy.device_speed_mult = 1.0
                enemy.terrain_aspd = 0.0
                enemy.terrain_move_mult = 1.0
            living_tokens = [enemy for enemy in enemies if enemy.hp > 0 and enemy.spec.token_only]
            ally_atk_sources = [
                enemy
                for enemy in enemies
                if enemy.hp > 0 and enemy.spec.aura is not None and enemy.spec.aura.ally_atk_pct > 0
            ]
            for source in enemies:
                enemy_aura = source.spec.aura
                if enemy_aura is None or source.hp <= 0:
                    continue
                if enemy_aura.self_atk_per_token > 0:
                    stacks = len(living_tokens)
                    if enemy_aura.self_atk_max_tokens > 0:
                        stacks = min(stacks, enemy_aura.self_atk_max_tokens)
                    source.aura_atk_mult = max(
                        source.aura_atk_mult,
                        1.0 + enemy_aura.self_atk_per_token * stacks,
                    )
                if enemy_aura.block_penalty > 0:
                    for ally in operators:
                        if (
                            math.hypot(
                                ally.spec.position.row - source.row,
                                ally.spec.position.col - source.col,
                            )
                            <= enemy_aura.radius + 1e-9
                        ):
                            ally.block_penalty = max(
                                ally.block_penalty,
                                enemy_aura.block_penalty,
                            )
                if enemy_aura.operator_aspd > 0:
                    for ally in operators:
                        ally.aura_aspd += enemy_aura.operator_aspd
                if enemy_aura.operator_aspd_debuff > 0:
                    for ally in operators:
                        if (
                            math.hypot(
                                ally.spec.position.row - source.row,
                                ally.spec.position.col - source.col,
                            )
                            <= enemy_aura.radius + 1e-9
                        ):
                            ally.aura_aspd -= enemy_aura.operator_aspd_debuff
                if enemy_aura.enemy_def_flat > 0:
                    for ally in enemies:
                        if ally.hp <= 0:
                            continue
                        if (
                            math.hypot(ally.row - source.row, ally.col - source.col)
                            <= enemy_aura.radius + 1e-9
                        ):
                            ally.aura_def_flat += enemy_aura.enemy_def_flat
                if enemy_aura.shield_def_flat > 0 and any(
                    not layer.expired(time_s) and (layer.amount > 1e-9 or layer.hits > 0)
                    for layer in source.shields
                ):
                    source.aura_def_flat += enemy_aura.shield_def_flat
                if enemy_aura.blocker_aspd_debuff > 0 and source.blocked_by is not None:
                    blocker = source.blocked_by
                    if blocker.hp > 0:
                        blocker.aspd_debuff = max(
                            blocker.aspd_debuff,
                            enemy_aura.blocker_aspd_debuff,
                        )
                        blocker.aspd_debuff_until = max(
                            blocker.aspd_debuff_until,
                            time_s + 0.6,
                        )
                        combat_events.add("status:aspd-down")
            for source in enemies:
                trait = source.spec.trait
                if trait is None or source.hp <= 0:
                    continue
                partner_near = False
                if trait.partner_trait_key:
                    for other in enemies:
                        if other is source or other.hp <= 0:
                            continue
                        other_trait = other.spec.trait
                        if other_trait is None or trait.partner_trait_key not in other_trait.keys:
                            continue
                        if (
                            math.hypot(other.row - source.row, other.col - source.col)
                            <= trait.radius + 1e-9
                        ):
                            partner_near = True
                            break
                else:
                    partner_near = True
                if partner_near and trait.operator_aspd_debuff > 0:
                    for ally in operators:
                        if (
                            math.hypot(
                                ally.spec.position.row - source.row,
                                ally.spec.position.col - source.col,
                            )
                            <= trait.radius + 1e-9
                        ):
                            ally.aura_aspd -= trait.operator_aspd_debuff
                desired = trait.self_interval_reduction if partner_near else 0.0
                delta = desired - source.partner_interval_applied
                if delta:
                    source.interval = max(0.1, source.interval - delta)
                    source.partner_interval_applied = desired
                    combat_events.add("enemy:trait-pair")
            for device in devices:
                if not device.alive or device.spec.role != "blower":
                    continue
                if not device.spec.range_tiles:
                    continue
                tiles = {tile.key() for tile in device.spec.range_tiles}
                flow_row, flow_col = turn_offset(0, 1, device.spec.direction)
                bb = device.spec.bb
                char_equal = float(bb.get("blower_s_character[equal].atk") or 0.0)
                char_opposite = float(bb.get("blower_s_character[opposite].atk") or 0.0)
                enemy_equal = float(bb.get("blower_s_enemy[equal].move_speed") or 0.0)
                enemy_opposite = float(bb.get("blower_s_enemy[opposite].move_speed") or 0.0)
                for ally in operators:
                    if ally.hp <= 0 or ally.spec.position.key() not in tiles:
                        continue
                    face_row, face_col = turn_offset(0, 1, ally.spec.direction)
                    dot = face_row * flow_row + face_col * flow_col
                    if dot > 0:
                        ally.device_atk_pct += char_equal
                    elif dot < 0:
                        ally.device_atk_pct += char_opposite
                for enemy in enemies:
                    if enemy.hp <= 0 or enemy.spawn_at > time_s + 1e-9:
                        continue
                    if _current_tile(enemy).key() not in tiles:
                        continue
                    head_row, head_col = _enemy_heading(enemy)
                    dot = head_row * flow_row + head_col * flow_col
                    if dot > 0:
                        enemy.device_speed_mult *= max(0.0, 1.0 + enemy_equal)
                    elif dot < 0:
                        enemy.device_speed_mult *= max(0.0, 1.0 + enemy_opposite)
                combat_events.add("device:blower")
            # Terrain controllers: mire / deep sea.  Layers are recomputed from
            # the current tile every frame, so leaving clears them.
            mire_device = next(
                (d for d in devices if d.alive and d.spec.role == "mireController"),
                None,
            )
            mire_interval = 1.0
            mire_aspd_per = -5.0
            mire_move_per = -0.05
            mire_max = 10
            mire_heavy = 3.0
            if mire_device is not None:
                mire_bb = mire_device.spec.bb
                raw_aspd = float(mire_bb.get("attack_speed") or -0.05)
                mire_aspd_per = raw_aspd * 100.0 if abs(raw_aspd) < 1.0 else raw_aspd
                mire_move_per = float(mire_bb.get("move_speed") or -0.05)
                mire_max = max(1, int(float(mire_bb.get("max_stack_cnt") or 10)))
                mire_heavy = float(mire_bb.get("value") or 3.0)
            deepsea_device = next(
                (d for d in devices if d.alive and d.spec.role == "tideController"),
                None,
            )
            deepsea_damage = 40.0
            deepsea_aspd = -60.0
            deepsea_move = 0.6
            deepsea_interval = 1.0
            if deepsea_device is not None:
                deepsea_bb = deepsea_device.spec.bb
                deepsea_damage = float(deepsea_bb.get("sea_drown[enemy].damage") or 40.0)
                raw_aspd = float(deepsea_bb.get("sea_drown[enemy].attack_speed") or -0.6)
                deepsea_aspd = raw_aspd * 100.0 if abs(raw_aspd) < 1.0 else raw_aspd
                deepsea_move = float(deepsea_bb.get("sea_drown[enemy].move_speed") or 0.6)
                deepsea_interval = max(
                    0.05,
                    float(deepsea_bb.get("skill_max_trigger_time") or 1.0),
                )
            deepsea_interval = frame_seconds(deepsea_interval)
            for ally in operators:
                if ally.hp <= 0:
                    continue
                special = scenario.tile_specials.get(ally.spec.position.key(), "")
                if mire_device is not None and special == "mire" and not ally.spec.flying:
                    if not ally.mire_active:
                        ally.mire_active = True
                        ally.mire_stacks = 0
                        ally.mire_next = time_s
                    guard = 0
                    while (
                        time_s + 1e-9 >= ally.mire_next
                        and ally.mire_stacks < mire_max
                        and guard < 32
                    ):
                        guard += 1
                        ally.mire_stacks = min(mire_max, ally.mire_stacks + 1)
                        ally.mire_next = round(ally.mire_next + mire_interval, 10)
                    ally.terrain_aspd = mire_aspd_per * ally.mire_stacks
                else:
                    ally.mire_active = False
                    ally.mire_stacks = 0
                    ally.mire_next = -1.0
            for enemy in enemies:
                if enemy.hp <= 0 or enemy.spawn_at > time_s + 1e-9:
                    continue
                special = scenario.tile_specials.get(_current_tile(enemy).key(), "")
                if mire_device is not None and special == "mire" and not enemy.spec.flying:
                    if not enemy.mire_active:
                        enemy.mire_active = True
                        enemy.mire_stacks = 0
                        enemy.mire_next = time_s
                    per_trigger = 2 if enemy.spec.weight >= mire_heavy else 1
                    guard = 0
                    while (
                        time_s + 1e-9 >= enemy.mire_next
                        and enemy.mire_stacks < mire_max
                        and guard < 32
                    ):
                        guard += 1
                        enemy.mire_stacks = min(mire_max, enemy.mire_stacks + per_trigger)
                        enemy.mire_next = round(enemy.mire_next + mire_interval, 10)
                    enemy.terrain_aspd += mire_aspd_per * enemy.mire_stacks
                    enemy.terrain_move_mult *= max(0.0, 1.0 + mire_move_per * enemy.mire_stacks)
                else:
                    enemy.mire_active = False
                    enemy.mire_stacks = 0
                    enemy.mire_next = -1.0
                if deepsea_device is not None and special == "deepsea" and not enemy.spec.flying:
                    if not enemy.deepsea_active:
                        enemy.deepsea_active = True
                        enemy.deepsea_next = time_s
                    enemy.terrain_aspd += deepsea_aspd
                    enemy.terrain_move_mult *= max(0.0, deepsea_move)
                    guard = 0
                    while time_s + 1e-9 >= enemy.deepsea_next and enemy in enemies and guard < 16:
                        guard += 1
                        enemy.deepsea_next = round(enemy.deepsea_next + deepsea_interval, 10)
                        if deepsea_damage > 0:
                            damage_enemy(
                                None,
                                enemy,
                                deepsea_damage,
                                "true",
                                time_s,
                                trigger_effects=False,
                            )
                        combat_events.add("device:deepsea")
                        if enemy.hp <= 0:
                            break
                else:
                    enemy.deepsea_active = False
                    enemy.deepsea_next = -1.0
            # ``coldWind``: an active device with interval/duration gusts every
            # enemy on the field.  A second gust while cold freezes.
            for device in devices:
                if not device.alive or device.spec.role != "coldWind":
                    continue
                cold_bb = device.spec.bb
                interval = float(cold_bb.get("interval") or 0.0)
                duration = float(cold_bb.get("duration") or 0.0)
                if interval <= 0 or duration <= 0:
                    continue
                interval = frame_seconds(interval)
                duration = frame_seconds(duration)
                if device.cold_wind_next < 0:
                    device.cold_wind_next = time_s + interval
                guard = 0
                while time_s + 1e-9 >= device.cold_wind_next and guard < 8:
                    guard += 1
                    device.cold_wind_next = round(device.cold_wind_next + interval, 10)
                    for enemy in enemies:
                        if enemy.hp <= 0 or enemy.spawn_at > time_s + 1e-9:
                            continue
                        if enemy.cold_until > time_s + 1e-9:
                            enemy.freeze_until = max(enemy.freeze_until, time_s + duration)
                        enemy.cold_until = max(enemy.cold_until, time_s + duration)
                    combat_events.add("device:cold-wind")
            # ``sandstorm``: global hazard.  [ASSUMED] the periodic damage and
            # ATK reduction hit operators while the enemy move_speed key slows
            # enemies; the data does not name a region and the device sits off
            # the field, so the effect is global.
            for device in devices:
                if not device.alive or device.spec.role != "sandstorm":
                    continue
                storm_bb = device.spec.bb
                duration = float(storm_bb.get("duration") or 0.0)
                interval = max(0.05, float(storm_bb.get("interval") or 2.0))
                interval = frame_seconds(interval)
                if device.sandstorm_until < 0:
                    device.sandstorm_until = (
                        time_s + frame_seconds(duration) if duration > 0 else float("inf")
                    )
                    device.sandstorm_next = time_s + interval
                    combat_events.add("device:sandstorm-start")
                if time_s > device.sandstorm_until + 1e-9:
                    continue
                storm_atk = float(storm_bb.get("atk") or 0.0)
                storm_move = float(storm_bb.get("sand_storm[enemy].move_speed") or 0.0)
                if storm_atk < 0:
                    weaken = max(0.0, 1.0 + storm_atk)
                    for ally in operators:
                        if ally.hp <= 0:
                            continue
                        ally.atk_debuff_mult = min(ally.atk_debuff_mult, weaken)
                        ally.atk_debuff_until = max(
                            ally.atk_debuff_until,
                            device.sandstorm_until,
                        )
                if storm_move != 0:
                    for enemy in enemies:
                        if enemy.hp > 0:
                            enemy.device_speed_mult *= max(0.0, 1.0 + storm_move)
                storm_damage = float(storm_bb.get("damage") or 0.0)
                guard = 0
                while time_s + 1e-9 >= device.sandstorm_next and guard < 8:
                    guard += 1
                    device.sandstorm_next = round(device.sandstorm_next + interval, 10)
                    if storm_damage > 0:
                        for ally in list(operators):
                            if ally.hp > 0:
                                damage_operator(None, ally, storm_damage, "true", time_s)
                    combat_events.add("device:sandstorm")
            # ``turret``: active allied arts device.  ASPD scales with the
            # highest bond layer count; hits apply fragile.
            top_layers = max(scenario.bond_layers.values(), default=0.0)
            for device in devices:
                if not device.alive or device.spec.role != "turret":
                    continue
                if not device.spec.range_tiles:
                    continue
                turret_bb = device.spec.bb
                aspd_per = float(turret_bb.get("attack_speed_per_stack") or 0.0)
                aspd_max = float(turret_bb.get("max_attack_speed") or 0.0)
                frag_per = float(turret_bb.get("damage_scale_per_stack") or 0.0)
                frag_max = float(turret_bb.get("max_damage_scale") or 0.0)
                frag_duration = float(turret_bb.get("fragile_duration") or 0.0)
                aspd = device.spec.attack_speed + top_layers * aspd_per
                if aspd_max > 0:
                    aspd = min(aspd, aspd_max)
                interval = device.spec.base_attack_time * 100.0 / max(1.0, aspd)
                if time_s + 1e-9 < device.turret_next:
                    continue
                range_keys = {tile.key() for tile in device.spec.range_tiles}
                candidates = [
                    enemy
                    for enemy in enemies
                    if enemy.hp > 0
                    and enemy.spawn_at <= time_s + 1e-9
                    and _current_tile(enemy).key() in range_keys
                ]
                if not candidates:
                    device.turret_next = time_s
                    continue
                target = max(candidates, key=lambda enemy: (enemy.progress, enemy.hp))
                amount = _damage(
                    device.spec.atk,
                    _enemy_defense(target, time_s),
                    target.res,
                    "arts",
                    target.spec.element_res,
                )
                damage_enemy(None, target, amount, "arts", time_s)
                fragile = top_layers * frag_per
                if frag_max > 0:
                    # ``max_damage_scale`` bounds the *total* fragile scale
                    # (1.3), so the bonus itself is capped at ``max - 1``.
                    fragile = max(0.0, min(1.0 + fragile, frag_max) - 1.0)
                if target in enemies and target.hp > 0 and fragile > 0 and frag_duration > 0:
                    _apply_status_record(
                        target,
                        "fragile",
                        frame_seconds(frag_duration),
                        time_s,
                        value=fragile,
                    )
                device.turret_next = time_s + frame_seconds(max(0.05, interval))
                combat_events.add("device:turret")
            if ally_atk_sources:
                aura = ally_atk_sources[0].spec.aura
                if aura is not None:
                    stacks = len(ally_atk_sources)
                    if aura.ally_atk_max_stacks > 0:
                        stacks = min(stacks, aura.ally_atk_max_stacks)
                    bonus = aura.ally_atk_pct * stacks
                    for token in living_tokens:
                        token.aura_atk_mult *= 1.0 + bonus
            for token in operators:
                if not token.spec.is_token:
                    continue
                for ally in operators:
                    if ally is token:
                        continue
                    distance = math.hypot(
                        ally.spec.position.row - token.spec.position.row,
                        ally.spec.position.col - token.spec.position.col,
                    )
                    if distance > token.spec.aura_radius + 1e-9:
                        continue
                    ally.aura_atk_pct += token.spec.aura_atk_pct
                    ally.aura_def_pct += token.spec.aura_def_pct
                    ally.aura_dr = max(ally.aura_dr, token.spec.aura_damage_reduction)
                    if token.spec.aura_sp_recovery > 0:
                        _gain_sp(ally, token.spec.aura_sp_recovery * dt, time_s)
            for source in operators:
                if source.hp <= 0 or source.spec.is_token or source.kit is None:
                    continue
                aura = source.kit.talent
                if (
                    aura.aura_atk_pct == 0
                    and aura.aura_def_pct == 0
                    and aura.aura_aspd == 0
                    and aura.aura_res_flat == 0
                    and aura.aura_sp_recovery == 0
                    and aura.aura_dr == 0
                    and aura.aura_regen_ratio == 0
                    and source.aura_element_gauge_resist == 0
                ):
                    continue
                for ally in operators:
                    if ally is source and not aura.aura_include_self:
                        continue
                    if ally.hp <= 0:
                        continue
                    if (
                        aura.aura_min_hp_ratio > 0
                        and ally.hp / max(1.0, ally.max_hp) < aura.aura_min_hp_ratio
                    ):
                        continue
                    if (
                        aura.aura_professions
                        and ally.spec.sub_profession not in aura.aura_professions
                    ):
                        continue
                    if aura.aura_char_ids and ally.spec.char_id not in aura.aura_char_ids:
                        continue
                    distance = math.hypot(
                        ally.spec.position.row - source.spec.position.row,
                        ally.spec.position.col - source.spec.position.col,
                    )
                    if distance > aura.aura_radius + 1e-9:
                        continue
                    ally.aura_atk_pct += aura.aura_atk_pct
                    ally.aura_def_pct += aura.aura_def_pct
                    ally.aura_aspd += aura.aura_aspd
                    ally.aura_res_flat += aura.aura_res_flat
                    ally.aura_dr = max(ally.aura_dr, aura.aura_dr)
                    ally.aura_regen_ratio += aura.aura_regen_ratio
                    ally.aura_element_gauge_resist = min(
                        100.0,
                        ally.aura_element_gauge_resist + source.aura_element_gauge_resist,
                    )
                    if aura.aura_sp_recovery > 0:
                        _gain_sp(ally, aura.aura_sp_recovery * dt, time_s)

            # Enemy death/skill zones tick on allies before regeneration.
            for entry in list(death_zones):
                source, row, col, until, next_tick, zone = entry
                if time_s > until + 1e-9:
                    death_zones.remove(entry)
                    continue
                if zone.follow_source and source in enemies and source.hp > 0:
                    row = source.row
                    col = source.col
                guard = 0
                while time_s + 1e-9 >= next_tick and guard < 8:
                    guard += 1
                    next_tick += zone.interval
                    for operator in list(operators):
                        if operator.hp <= 0:
                            continue
                        distance = math.hypot(
                            operator.spec.position.row - row,
                            operator.spec.position.col - col,
                        )
                        if not zone.global_scope and distance > zone.radius + 1e-9:
                            continue
                        amount = zone.damage_high if operator.spec.flying else zone.damage_low
                        if amount > 0:
                            damage_operator(
                                source,
                                operator,
                                amount,
                                zone.damage_type,
                                time_s,
                            )
                        if zone.attack_speed_debuff > 0:
                            operator.aspd_debuff = max(
                                operator.aspd_debuff, zone.attack_speed_debuff
                            )
                            operator.aspd_debuff_until = max(operator.aspd_debuff_until, until)
                            combat_events.add("enemy:zone:aspd-debuff")
                        if zone.atk_pct < 0:
                            weaken = max(0.0, 1.0 + zone.atk_pct)
                            if time_s + 1e-9 < operator.atk_debuff_until:
                                operator.atk_debuff_mult = min(operator.atk_debuff_mult, weaken)
                            else:
                                operator.atk_debuff_mult = weaken
                            operator.atk_debuff_until = max(operator.atk_debuff_until, until)
                            combat_events.add("enemy:zone:atk-weaken")
                        if zone.element and zone.element_amount > 0:
                            apply_element_gauge(
                                operator,
                                zone.element,
                                zone.element_amount,
                                time_s,
                                source,
                            )
                    combat_events.add("enemy:death-zone-tick")
                death_zones[death_zones.index(entry)] = (
                    source,
                    row,
                    col,
                    until,
                    next_tick,
                    zone,
                )

            # Enemy-applied DoTs (bleeding and similar) tick before regeneration.
            for operator in list(operators):
                if operator.hp <= 0 or operator.dot_damage <= 0:
                    continue
                if time_s + 1e-6 >= operator.dot_next and time_s <= operator.dot_until + 1e-6:
                    damage_operator(
                        operator.dot_source,
                        operator,
                        operator.dot_damage,
                        operator.dot_damage_type,
                        time_s,
                    )
                    operator.dot_next = round(operator.dot_next + operator.dot_interval, 10)
                    combat_events.add("dot:operator")
                if time_s > operator.dot_until + 1e-9:
                    operator.dot_damage = 0.0
                    operator.dot_until = -1.0
                    operator.dot_source = None

            # HP regeneration belongs to the buff phase and settles before enemies act.
            for operator in list(operators):
                if operator.hp <= 0:
                    continue
                regen = (
                    operator.hp_regen
                    + operator.hp_regen_ratio * operator.max_hp
                    + operator.aura_regen_ratio * operator.max_hp
                )
                active_regen = _skill_is_active(operator, time_s)
                if active_regen and operator.skill is not None:
                    regen += operator.skill.hp_regen
                    regen += operator.skill.hp_regen_ratio * operator.max_hp
                    if operator.skill_kit is not None:
                        regen += operator.skill_kit.hp_regen
                        regen += operator.skill_kit.hp_regen_ratio * operator.max_hp
                if regen > 0:
                    operator.hp = min(operator.max_hp, operator.hp + regen * dt)
                    record_unit_healing(operator, regen * dt)

            # Range-based healing auras are part of the same buff phase.
            for operator in list(operators):
                if operator.hp <= 0 or operator.spec.aura_regen_ratio <= 0:
                    continue
                amount = operator.atk * operator.spec.aura_regen_ratio * dt
                if amount <= 0:
                    continue
                keys = {tile.key() for tile in _operator_range(operator, time_s)}
                for ally in operators:
                    if (
                        ally.hp > 0
                        and not (ally.spec.isolated and ally is not operator)
                        and ally.spec.position.key() in keys
                        and ally.hp < ally.max_hp
                    ):
                        ally.hp = min(ally.max_hp, ally.hp + amount)
                        record_token_healing(ally, amount)
                        record_unit_healing(operator, amount)
                        combat_events.add("trait:aura-regen")

            # Element-gauge healing auras (e.g. 纯烬艾雅法拉 S1) use the same
            # range grid as the operator and tick once per second.
            for operator in list(operators):
                skill = operator.skill
                if (
                    operator.hp <= 0
                    or skill is None
                    or skill.element_heal_ratio <= 0
                    or not _skill_is_active(operator, time_s)
                ):
                    continue
                amount = operator.atk * skill.element_heal_ratio * skill.element_heal_scale * dt
                if amount <= 0:
                    continue
                keys = {tile.key() for tile in _operator_range(operator, time_s)}
                for ally in operators:
                    if (
                        ally.hp > 0
                        and not (ally.spec.isolated and ally is not operator)
                        and ally.spec.position.key() in keys
                    ):
                        for element in (
                            "burn",
                            "neural",
                            "apoptosis",
                            "erosion",
                            "necrosis",
                        ):
                            apply_element_gauge(
                                ally,
                                element,
                                amount,
                                time_s,
                                operator,
                                heal=True,
                            )
                        combat_events.add("skill:element-aura-heal")

            for operator in operators:
                if operator.hp <= 0 or operator.spec.is_token:
                    continue
                talent = _kit_talent(operator)
                if talent is None:
                    continue
                if (
                    talent.stack_aspd > 0
                    and talent.stack_interval > 0
                    and operator.stack_count < talent.stack_max
                ):
                    operator.stack_timer += dt
                    while (
                        operator.stack_timer + 1e-9 >= talent.stack_interval
                        and operator.stack_count < talent.stack_max
                    ):
                        operator.stack_timer -= talent.stack_interval
                        operator.stack_count += 1
                        operator.stack_aspd += talent.stack_aspd
                        combat_events.add("talent:aspd-stack")
                if talent.arts_fragile_blocked > 0:
                    for enemy in operator.blocked:
                        if enemy.hp > 0:
                            enemy.arts_fragile_value = max(
                                enemy.arts_fragile_value,
                                talent.arts_fragile_blocked,
                            )
                            enemy.arts_fragile_until = max(
                                enemy.arts_fragile_until,
                                time_s + 0.4,
                            )
            for operator in operators:
                if (
                    operator.spec.is_token
                    and operator.token_stack_max > 1
                    and operator.token_stack_interval > 0
                    and operator.token_stacks < operator.token_stack_max
                    and operator.hp > 0
                ):
                    operator.token_stack_timer += dt
                    while (
                        operator.token_stack_timer + 1e-9 >= operator.token_stack_interval
                        and operator.token_stacks < operator.token_stack_max
                    ):
                        operator.token_stack_timer -= operator.token_stack_interval
                        operator.token_stacks += 1
                        if operator.token_stack_block > 0:
                            operator.block = operator.token_stacks * operator.token_stack_block
                            _release_excess_blocked(operator)
                        combat_events.add("token:stack")
            for zone in list(zones):
                if time_s + 1e-9 >= zone.until:
                    zones.remove(zone)
                    continue
                guard = 0
                while time_s + 1e-9 >= zone.next_pulse and guard < 16:
                    guard += 1
                    zone.next_pulse += zone.interval
                    for enemy in list(enemies):
                        if enemy.spawn_at > time_s + 1e-9 or enemy.hp <= 0:
                            continue
                        tile = _current_tile(enemy)
                        if (
                            math.hypot(tile.row - zone.row, tile.col - zone.col)
                            > zone.radius + 1e-9
                        ):
                            continue
                        if zone.scale > 0:
                            damage_enemy(
                                zone.source,
                                enemy,
                                zone.source.atk
                                * zone.scale
                                * _operator_atk_mult(zone.source, time_s),
                                zone.damage_type,
                                time_s,
                            )
                        for status in zone.statuses:
                            _apply_status(
                                enemy,
                                status,
                                time_s,
                                rng,
                                combat_events,
                                zone.source,
                            )
                    if zone.regen_ratio > 0:
                        for ally in operators:
                            if ally.hp <= 0:
                                continue
                            if ally.spec.isolated and ally is not zone.source:
                                continue
                            distance = math.hypot(
                                ally.spec.position.row - zone.row,
                                ally.spec.position.col - zone.col,
                            )
                            if distance <= zone.radius + 1e-9:
                                amount = zone.source.atk * zone.regen_ratio
                                ally.hp = min(ally.max_hp, ally.hp + amount)
                                record_token_healing(ally, amount)
                                record_unit_healing(zone.source, amount)
                                combat_events.add("kit:zone-heal")
                    combat_events.add("kit:zone-pulse")
            advance_enemy_stones(time_s)
            # Enemies: attack, then move along the route, then acquire blocks.
            for enemy in list(enemies):
                if enemy.spawn_at > time_s + 1e-9:
                    continue
                if _enemy_is_seed(enemy):
                    if enemy.seed_target is not None:
                        advance_seed(enemy, time_s, dt)
                    elif not _enemy_disabled(enemy, time_s):
                        start_seed_dive(enemy, time_s)
                    continue
                if _enemy_disabled(enemy, time_s):
                    cancel_enemy_windup(enemy)
                    if enemy.pending_skill_at >= 0:
                        enemy.pending_skill_at = -1.0
                        enemy.pending_skill_index = -1
                        enemy.pending_skill_target = None
                        combat_events.add("enemy-skill:cast-delay:cancel")
                    if enemy.cross_shot_at >= 0:
                        enemy.cross_shot_at = -1.0
                        combat_events.add("enemy-skill:CrossAttack:cancel")
                    continue
                if enemy.portal_until >= 0 and time_s + 1e-9 >= enemy.portal_until:
                    enemy.row = enemy.portal_row
                    enemy.col = enemy.portal_col
                    enemy.progress = float(nearest_path_index(enemy))
                    enemy.off_path = False
                    enemy.repath.clear()
                    enemy.repath_index = 0
                    enemy.portal_until = -1.0
                    combat_events.add("device:portal-appear")
                if enemy.blocked_device is not None:
                    crate = enemy.blocked_device
                    if (
                        not isinstance(crate, _DeviceState)
                        or not crate.alive
                        or crate.spec.role != "crate"
                    ):
                        enemy.blocked_device = None
                    else:
                        if time_s + 1e-6 >= enemy.next_attack:
                            crate.hp -= max(1.0, enemy.atk)
                            enemy.next_attack = time_s + frame_seconds(_enemy_interval(enemy))
                            combat_events.add("device:crate-hit")
                            if crate.hp <= 1e-9:
                                crate.alive = False
                                for other in enemies:
                                    if other.blocked_device is crate:
                                        other.blocked_device = None
                                combat_events.add("device:crate-break")
                        continue
                for device in devices:
                    if not device.alive or device.spec.role != "portal":
                        continue
                    tile = _current_tile(enemy)
                    if tile.row != device.spec.position.row or tile.col != device.spec.position.col:
                        continue
                    destination = device.spec.destination
                    if destination is None and device.spec.link_id:
                        partner = next(
                            (
                                other.spec.destination
                                for other in devices
                                if other is not device
                                and other.spec.link_id == device.spec.link_id
                                and other.spec.destination is not None
                            ),
                            None,
                        )
                        destination = partner
                    if destination is None:
                        continue
                    wait = max(0.0, device.spec.wait_s)
                    enemy.portal_until = time_s + wait
                    enemy.portal_row = float(destination.row)
                    enemy.portal_col = float(destination.col)
                    enemy.hidden_until = max(
                        enemy.hidden_until,
                        time_s + wait + max(0.0, device.spec.hidden_duration),
                    )
                    combat_events.add("device:portal-disappear")
                    break
                if time_s + 1e-9 < enemy.palsy_until or (
                    time_s + 1e-9 < enemy.tremble_until and enemy.blocked_by is not None
                ):
                    cancel_enemy_windup(enemy)
                    enemy.next_attack = time_s
                    continue
                if advance_skill_blasts(enemy, time_s):
                    continue
                advance_pollution(enemy, time_s)
                advance_orbit_fragments(enemy, time_s, dt)
                schedule_summon_fireball(enemy, time_s)
                advance_chimera(enemy, time_s)
                if schedule_operator_debuff(enemy, time_s):
                    continue
                if advance_pending_skill(enemy, time_s):
                    continue
                if advance_shield_burst(enemy, time_s):
                    continue
                if schedule_shield_burst(enemy, time_s):
                    continue
                if enemy.delayed_at >= 0:
                    if time_s + 1e-9 >= enemy.delayed_at:
                        resolve_delayed(enemy, time_s)
                    continue
                if schedule_rush(enemy, time_s):
                    continue
                if schedule_blink(enemy, time_s):
                    continue
                if schedule_triple(enemy, time_s):
                    continue
                if schedule_charge(enemy, time_s):
                    continue
                if advance_deatheye(enemy, time_s):
                    continue
                if advance_cannon(enemy, time_s):
                    continue
                if schedule_deatheye(enemy, time_s):
                    continue
                if schedule_cannon(enemy, time_s):
                    continue
                if enemy.bomb_release_at >= 0 or enemy.bomb_land_at >= 0 or enemy.bomb_done_at >= 0:
                    if enemy.bomb_release_at >= 0:
                        if _enemy_disabled(enemy, time_s):
                            cancel_bomb(enemy, time_s)
                        elif time_s + 1e-9 >= enemy.bomb_release_at:
                            release_bomb(enemy, time_s)
                    elif enemy.bomb_land_at >= 0:
                        if time_s + 1e-9 >= enemy.bomb_land_at:
                            land_bomb(enemy, time_s)
                    elif time_s + 1e-9 >= enemy.bomb_done_at:
                        finish_bomb(enemy, time_s)
                    continue
                schedule_bomb(enemy, time_s)
                if enemy.bomb_release_at >= 0:
                    continue
                if _enemy_bombd(enemy):
                    continue
                if enemy.cross_shot_at < 0:
                    schedule_cross(enemy, time_s)
                if enemy.cross_shot_at >= 0:
                    if time_s + 1e-9 >= enemy.cross_shot_at:
                        resolve_cross(enemy, time_s)
                    continue
                if schedule_drift_sand(enemy, time_s):
                    continue
                if schedule_c4(enemy, time_s):
                    continue
                if schedule_cross_bomb(enemy, time_s):
                    continue
                if schedule_lasso(enemy, time_s):
                    continue
                if time_s + 1e-9 < enemy.disarm_until:
                    cancel_enemy_windup(enemy)
                    enemy.next_attack = time_s
                    continue
                enemy_target = enemy.pending_target
                if enemy_target is not None:
                    if (
                        enemy_target not in operators
                        or enemy_target.hp <= 0
                        or not _enemy_target_in_range(enemy, enemy_target)
                    ):
                        cancel_enemy_windup(enemy)
                        continue
                    if time_s + 1e-6 < enemy.pending_strike_at:
                        continue
                    strike_enemy(enemy, enemy_target, time_s)
                    cancel_enemy_windup(enemy)
                    enemy.hold_until = max(
                        enemy.hold_until, time_s + frame_seconds(enemy.spec.attack_rest)
                    )
                    enemy.next_attack = time_s + frame_seconds(_enemy_interval(enemy))
                    continue
                if time_s + 1e-6 < enemy.next_attack:
                    continue
                enemy_target = _enemy_target(enemy, operators)
                if enemy_target is None:
                    continue
                if enemy.spec.attack_windup > 0:
                    enemy.pending_target = enemy_target
                    enemy.pending_strike_at = time_s + frame_seconds(enemy.spec.attack_windup)
                    enemy.hold_until = max(
                        enemy.hold_until, time_s + frame_seconds(enemy.spec.attack_windup)
                    )
                    continue
                strike_enemy(enemy, enemy_target, time_s)
                enemy.hold_until = max(
                    enemy.hold_until, time_s + frame_seconds(enemy.spec.attack_rest)
                )
                enemy.next_attack = time_s + frame_seconds(_enemy_interval(enemy))

            for enemy in list(enemies):
                if enemy.spawn_at > time_s + 1e-9:
                    continue
                if _enemy_hard_disabled(enemy, time_s) or enemy.stone_active:
                    continue
                if time_s + 1e-9 < enemy.hold_until:
                    continue
                step = enemy.speed * ENEMY_MOVE_SCALE * _enemy_move_multiplier(enemy, time_s) * dt
                if time_s + 1e-9 < enemy.fear_until:
                    if not enemy.off_path:
                        enemy.off_path = True
                        enemy.progress = float(nearest_path_index(enemy))
                        enemy.repath.clear()
                        enemy.repath_index = 0
                    if time_s + 1e-9 >= enemy.fear_next_decision:
                        base_row = round(enemy.row)
                        base_col = round(enemy.col)
                        fear_candidates: list[tuple[int, int]] = []
                        for d_row, d_col in ((1, 0), (0, 1), (-1, 0), (0, -1)):
                            row = base_row + d_row
                            col = base_col + d_col
                            if terrain_passable(row, col, enemy.spec.flying):
                                fear_candidates.append((row, col))
                        if fear_candidates:
                            if enemy.fear_source_row >= 0:
                                fear_candidates.sort(
                                    key=lambda point: (
                                        -math.hypot(
                                            point[0] - enemy.fear_source_row,
                                            point[1] - enemy.fear_source_col,
                                        )
                                    )
                                )
                                fear_target = fear_candidates[0]
                            else:
                                fear_target = rng.choice(fear_candidates)
                            enemy.fear_target_row = float(fear_target[0])
                            enemy.fear_target_col = float(fear_target[1])
                        enemy.fear_next_decision = time_s + 0.2
                    if enemy.fear_target_row >= 0 and enemy.fear_target_col >= 0:
                        delta_row = enemy.fear_target_row - enemy.row
                        delta_col = enemy.fear_target_col - enemy.col
                        distance = math.hypot(delta_row, delta_col)
                        if distance <= max(step, 1e-6):
                            enemy.row = enemy.fear_target_row
                            enemy.col = enemy.fear_target_col
                            enemy.fear_target_row = -1.0
                            enemy.fear_target_col = -1.0
                        else:
                            enemy.row += delta_row / distance * step
                            enemy.col += delta_col / distance * step
                    combat_events.add("enemy:fear-move")
                    continue
                if time_s + 1e-9 < enemy.attract_until:
                    if not enemy.off_path:
                        enemy.off_path = True
                        enemy.progress = float(nearest_path_index(enemy))
                        enemy.repath.clear()
                        enemy.repath_index = 0
                    delta_row = enemy.attract_row - enemy.row
                    delta_col = enemy.attract_col - enemy.col
                    distance = math.hypot(delta_row, delta_col)
                    if distance > 1e-6:
                        if distance <= max(step, 1e-6):
                            enemy.row = enemy.attract_row
                            enemy.col = enemy.attract_col
                        else:
                            enemy.row += delta_row / distance * step
                            enemy.col += delta_col / distance * step
                    combat_events.add("enemy:attract-move")
                    continue
                if enemy.blocked_by is not None or enemy.pending_target is not None:
                    continue
                if time_s + 1e-9 < enemy.bind_until:
                    continue
                if time_s + 1e-9 < enemy.channel_until:
                    continue
                if (
                    enemy.spec.apply_way != "MELEE"
                    and enemy.spec.range_radius > 0
                    and _enemy_target(enemy, operators) is not None
                ):
                    continue
                path_end = len(enemy.spec.path) - 1
                if enemy.off_path:
                    target_index = min(int(enemy.progress) + 1, path_end)
                    path_target = enemy.spec.path[target_index]
                    if not enemy.repath and not enemy.repath_failed:
                        enemy.repath = find_terrain_path(
                            round(enemy.row),
                            round(enemy.col),
                            path_target.row,
                            path_target.col,
                            scenario.terrain,
                            enemy.spec.flying,
                        )
                        enemy.repath_index = 1 if len(enemy.repath) > 1 else 0
                        if not enemy.repath and scenario.terrain:
                            enemy.repath_failed = True
                            combat_events.add("displace:repath-blocked")
                    if enemy.repath and enemy.repath_index < len(enemy.repath):
                        waypoint = enemy.repath[enemy.repath_index]
                        delta_row = waypoint.row - enemy.row
                        delta_col = waypoint.col - enemy.col
                        distance = math.hypot(delta_row, delta_col)
                        if distance <= max(step, 1e-6):
                            enemy.row = float(waypoint.row)
                            enemy.col = float(waypoint.col)
                            enemy.repath_index += 1
                        else:
                            enemy.row += delta_row / distance * step
                            enemy.col += delta_col / distance * step
                    if (
                        enemy.repath
                        and enemy.repath_index >= len(enemy.repath)
                        and math.hypot(
                            enemy.row - path_target.row,
                            enemy.col - path_target.col,
                        )
                        <= 1e-6
                    ):
                        enemy.row = float(path_target.row)
                        enemy.col = float(path_target.col)
                        enemy.progress = float(target_index)
                        enemy.off_path = False
                        enemy.repath.clear()
                        enemy.repath_index = 0
                        enemy.repath_failed = False
                        combat_events.add("displace:repath-complete")
                else:
                    next_index = min(int(enemy.progress) + 1, path_end)
                    next_tile = enemy.spec.path[next_index]
                    crate_device = next(
                        (
                            device
                            for device in devices
                            if device.alive
                            and device.spec.role == "crate"
                            and device.spec.position.key() == next_tile.key()
                        ),
                        None,
                    )
                    if crate_device is not None and not enemy.spec.flying:
                        enemy.blocked_device = crate_device
                        enemy.next_attack = time_s
                        combat_events.add("device:crate-block")
                        continue
                    enemy.progress += step
                    sync_body_from_progress(enemy)
                if not enemy.off_path and enemy.progress >= path_end - 1e-9:
                    enemies.remove(enemy)
                    count, damage_sum = leaks.get(enemy.spec.enemy_id, (0, 0))
                    leaks[enemy.spec.enemy_id] = (
                        count + 1,
                        damage_sum + enemy.spec.leak_damage,
                    )
                    life_applied = min(
                        enemy.spec.leak_damage,
                        max(0, MAX_ROUND_LIFE_LOSS - round_life_lost),
                    )
                    round_life_lost += life_applied
                    life = max(0, life - life_applied)
                    if life_applied < enemy.spec.leak_damage:
                        combat_events.add("life:cap")
                    bus.emit(
                        "leak",
                        enemy=enemy,
                        life_lost=life_applied,
                        nominal_life_lost=enemy.spec.leak_damage,
                    )

            for enemy in list(enemies):
                if enemy.spawn_at > time_s + 1e-9:
                    continue
                if enemy.blocked_by is not None or enemy.pending_target is not None:
                    continue
                if not _enemy_keeps_block(enemy, time_s):
                    continue
                for operator in operators:
                    if operator.hp <= 0 or _effective_block(operator) <= 0:
                        continue
                    if enemy.spec.flying and not operator.spec.block_fly:
                        continue
                    tile = _current_tile(enemy)
                    radius = block_radius(
                        enemy.spec.flying,
                        operator.spec.block_radius_scale,
                    )
                    if (
                        math.hypot(
                            tile.row - operator.spec.position.row,
                            tile.col - operator.spec.position.col,
                        )
                        > radius
                    ):
                        continue
                    used = sum(max(1, held.spec.block_weight) for held in operator.blocked)
                    if used + max(1, enemy.spec.block_weight) > _effective_block(operator):
                        continue
                    enemy.blocked_by = operator
                    operator.blocked.append(enemy)
                    _sync_cell_stats(operator)
                    _maybe_switch_enemy_mode(enemy, time_s, combat_events)
                    break

            for operator in operators:
                for held in list(operator.blocked):
                    if not _enemy_keeps_block(held, time_s):
                        release(held)
                if not _operator_can_block(operator, time_s):
                    for held in list(operator.blocked):
                        release(held)

            # Enemy tile index: _current_tile resolves positions on demand.
            for index, action in enumerate(scenario.skill_actions):
                if index in skill_actions_applied or time_s + 1e-9 < action.at_s:
                    continue
                skill_actions_applied.add(index)
                operator_state = next(
                    (
                        state
                        for state in operators
                        if not state.spec.is_token and state.spec.operator_id == action.operator_id
                    ),
                    None,
                )
                if operator_state is None or operator_state.skill is None:
                    continue
                active = _skill_is_active(operator_state, time_s)
                if action.action == "toggle" and not active:
                    operator_state.sp = max(
                        operator_state.sp,
                        _operator_skill_cost(operator_state),
                    )
                    operator_state.cast_ready_at = 0.0
                    continue
                if active:
                    operator_state.skill_until = time_s - 1e-9
                    operator_state.skill_unlimited = False
                    operator_state.ammo_remaining = 0
                    operator_state.burst_pending = False
                    combat_events.add(f"skill_end:manual:{action.operator_id}")
            for index, status_action in enumerate(scenario.status_actions):
                if index in status_actions_applied or time_s + 1e-9 < status_action.at_s:
                    continue
                status_actions_applied.add(index)
                side, _, ref = status_action.target.partition(":")
                if side == "operator":
                    target_state: _OperatorState | _EnemyState | None = next(
                        (
                            state
                            for state in operators
                            if state.spec.operator_id == ref or state.spec.token_id == ref
                        ),
                        None,
                    )
                else:
                    target_state = next(
                        (enemy for enemy in enemies if enemy.spec.enemy_id == ref and enemy.hp > 0),
                        None,
                    )
                if target_state is None:
                    continue
                if status_action.chance < 1.0 and rng.random() >= status_action.chance:
                    continue
                if _apply_status_record(
                    target_state,
                    status_action.status,
                    status_action.duration,
                    time_s,
                    value=status_action.value,
                    refresh=status_action.refresh,
                    stacks=status_action.stacks,
                    max_stacks=status_action.max_stacks,
                ):
                    combat_events.add(f"status:{status_action.status}")
            for index, element_action in enumerate(scenario.element_actions):
                if index in element_actions_applied or time_s + 1e-9 < element_action.at_s:
                    continue
                element_actions_applied.add(index)
                side, _, ref = element_action.target.partition(":")
                if side == "operator":
                    element_target: _OperatorState | _EnemyState | None = next(
                        (
                            state
                            for state in operators
                            if state.spec.operator_id == ref or state.spec.token_id == ref
                        ),
                        None,
                    )
                else:
                    element_target = next(
                        (enemy for enemy in enemies if enemy.spec.enemy_id == ref and enemy.hp > 0),
                        None,
                    )
                if element_target is not None:
                    apply_element_gauge(
                        element_target,
                        element_action.element,
                        element_action.amount,
                        time_s,
                        heal=element_action.heal,
                    )
            for dot in list(element_dots):
                if time_s + 1e-9 >= dot.until:
                    element_dots.remove(dot)
                    continue
                if time_s + 1e-9 < dot.next_tick:
                    continue
                dot.next_tick = time_s + dot.interval
                if isinstance(dot.target, _OperatorState):
                    damage_operator(None, dot.target, dot.amount, dot.damage_type, time_s)
                elif isinstance(dot.target, _EnemyState):
                    amount = _damage(
                        dot.amount,
                        0.0,
                        0.0,
                        dot.damage_type,
                        dot.target.spec.element_res,
                    )
                    damage_enemy(None, dot.target, amount, dot.damage_type, time_s)
            all_units: list[_OperatorState | _EnemyState] = [*operators, *enemies]
            for unit_state in all_units:
                _expire_statuses(unit_state, time_s)
                if (
                    unit_state.element_burst_until >= 0
                    and time_s + 1e-9 >= unit_state.element_burst_until
                ):
                    unit_state.element_burst_until = -1.0
                    unit_state.element_burst_element = ""
                    for gauge_key in list(unit_state.element_gauges):
                        unit_state.element_gauges[gauge_key] = 0.0
                    combat_events.add("element:reset")
            # Allies: skill tick (activation, expiry, drain) then attacks.
            for operator in list(operators):
                if operator.hp <= 0:
                    continue
                _try_activate_skill(
                    operator,
                    time_s,
                    auto=scenario.auto_cast_skills,
                    enemies=enemies,
                    operators=operators,
                    bus=bus,
                    on_start=on_skill_start,
                )
                active_now = _skill_is_active(operator, time_s)
                if operator.skill_was_active and not active_now:
                    bus.emit("skill_end", source=operator, skill=operator.skill, time=time_s)
                    if operator.skill is not None:
                        spawn_tokens(
                            operator,
                            "skill_end",
                            operator.skill.skill_id,
                            time_s,
                        )
                    kit = operator.kit
                    if operator.skill_kit is not None and operator.skill_kit.self_stun > 0:
                        operator.stun_until = max(
                            operator.stun_until,
                            time_s + frame_seconds(operator.skill_kit.self_stun),
                        )
                        combat_events.add("status:self-stun")
                    if (
                        kit is not None
                        and kit.talent.on_skill_end_heal_ratio > 0
                        and operator.hp > 0
                    ):
                        amount = operator.max_hp * kit.talent.on_skill_end_heal_ratio
                        operator.hp = min(operator.max_hp, operator.hp + amount)
                        record_unit_healing(operator, amount)
                        combat_events.add("talent:skill-end-heal")
                    if (
                        operator.skill_end_sp_chance > 0
                        and operator.skill_end_sp_amount > 0
                        and rng.random() < operator.skill_end_sp_chance
                    ):
                        _gain_sp(operator, operator.skill_end_sp_amount, time_s)
                        combat_events.add("bond:skill-end-sp")
                    if (
                        operator.skill_end_sp_power_chance > 0
                        and operator.skill_end_sp_power_amount > 0
                        and rng.random() < operator.skill_end_sp_power_chance
                    ):
                        _gain_sp(operator, operator.skill_end_sp_power_amount, time_s)
                        combat_events.add("bond:skill-end-power-sp")
                    _revert_skill_stats(operator)
                    if operator.skill is not None and operator.skill.skill_type.upper() == "MANUAL":
                        operator.cast_ready_at = time_s + 3.0
                    operator.ammo_remaining = 0
                    operator.skill_unlimited = False
                    operator.burst_pending = False
                    operator.skill_kit = None
                    if operator.spec.ramp_max > 0:
                        operator.block = 0
                        operator.ramp_atk_pct = 0.0
                        operator.ramp_accum = 0.0
                        _release_excess_blocked(operator)
                operator.skill_was_active = active_now
                skill = operator.skill
                if (
                    skill is not None
                    and skill.sp_type == "INCREASE_WITH_TIME"
                    and not _skill_is_active(operator, time_s)
                ):
                    _gain_sp(operator, operator.sp_recovery * dt, time_s)
                if (
                    active_now
                    and operator.hp > 0
                    and operator.skill_kit is not None
                    and operator.skill_kit.hp_drain_ratio > 0
                ):
                    drain_ratio = operator.skill_kit.hp_drain_ratio
                    if operator.skill_kit.hp_drain_ramp_time > 0:
                        drain_ratio *= min(
                            1.0,
                            max(
                                0.0,
                                (time_s - operator.skill_started_at)
                                / operator.skill_kit.hp_drain_ramp_time,
                            ),
                        )
                    operator.hp -= operator.max_hp * drain_ratio * dt
                    if operator.hp <= 1e-9:
                        handle_lethal(operator, operator, time_s)
                        continue
                if operator.spec.hp_drain_ratio > 0 and operator.hp > 0:
                    operator.hp -= operator.max_hp * operator.spec.hp_drain_ratio * dt
                    if operator.hp <= 1e-9:
                        remove_operator(operator)
                        continue
                if operator.shields:
                    for layer in list(operator.shields):
                        if layer.expired(time_s):
                            operator.shields.remove(layer)
                        elif layer.duration > 0 and layer.until >= 0:
                            remaining = max(
                                0.0,
                                (layer.until - time_s) / layer.duration,
                            )
                            layer.amount = min(layer.amount, layer.initial * remaining)
                    _sync_legacy_shield(operator)
                if operator.spec.ramp_max > 0 and operator.spec.ramp_time > 0 and not active_now:
                    operator.ramp_accum += dt
                    if operator.ramp_accum >= 1.0:
                        steps = int(operator.ramp_accum)
                        operator.ramp_accum -= steps
                        operator.ramp_atk_pct = min(
                            operator.spec.ramp_max,
                            operator.ramp_atk_pct
                            + operator.spec.ramp_max / operator.spec.ramp_time * steps,
                        )
                        combat_events.add("trait:librator-ramp")
                if (
                    operator.spec.ammo_max > 0
                    and operator.ammo < operator.spec.ammo_max
                    and time_s - operator.last_attack_at >= 1.0
                ):
                    operator.reload_accum += dt
                    if operator.reload_accum >= 1.0:
                        operator.reload_accum -= 1.0
                        operator.ammo += 1
                        combat_events.add("trait:ammo-reload")
                if operator.doll_active and time_s + 1e-9 >= operator.doll_until:
                    operator.doll_active = False
                    operator.hp = operator.max_hp
                    operator.block = max(0, operator.spec.block)
                    combat_events.add("trait:doll-return")

            # Ally attacks are settled after enemy actions in the same frame.
            for operator in list(operators):
                if operator.hp <= 0:
                    continue
                if _operator_disabled(operator, time_s):
                    continue
                if time_s + 1e-9 < operator.disarm_until:
                    operator.next_attack = time_s
                    continue
                if time_s + 1e-6 < operator.next_attack:
                    continue
                active = _skill_is_active(operator, time_s)
                skill = operator.skill
                skill_kit = operator.skill_kit if active else None
                if operator.spec.no_attack or (operator.spec.no_attack_unless_skill and not active):
                    operator.next_attack = time_s
                    continue
                if operator.doll_active and operator.spec.doll_no_attack:
                    operator.next_attack = time_s
                    continue
                if (skill_kit is not None and skill_kit.no_attack) or (
                    active and skill is not None and skill.no_attack
                ):
                    operator.next_attack = time_s
                    continue
                if operator.spec.ammo_max > 0 and operator.ammo <= 0:
                    operator.next_attack = time_s
                    continue
                attack_range = _operator_range(operator, time_s)
                if operator.spec.heal_mode:
                    keys = {tile.key() for tile in attack_range}
                    candidates = [
                        ally
                        for ally in operators
                        if ally.hp > 0
                        and ally.hp + 1e-9 < ally.max_hp
                        and not ally.spec.no_heal
                        and not (ally.spec.isolated and ally is not operator)
                        and ally.spec.position.key() in keys
                    ]
                    candidates.sort(key=lambda ally: ally.hp / max(1.0, ally.max_hp))
                    count = 1
                    if operator.spec.heal_mode in {"multi", "chain"}:
                        count = max(1, operator.spec.heal_count)
                    base = (operator.base_atk + operator.static_atk_flat) * (
                        1.0
                        + operator.static_atk_pct
                        + operator.device_atk_pct
                        + (skill.atk_pct if active and skill is not None else 0.0)
                    )
                    for index, ally in enumerate(candidates[:count]):
                        amount = base
                        if active and skill is not None and skill.heal_scale > 0:
                            amount *= skill.heal_scale
                        if operator.spec.heal_mode == "chain" and index > 0:
                            amount *= operator.spec.heal_falloff**index
                        ally.hp = min(ally.max_hp, ally.hp + amount)
                        record_token_healing(ally, amount)
                        record_unit_healing(operator, amount)
                        if operator.element_heal_ratio > 0:
                            element_heal = (
                                operator.atk
                                * operator.element_heal_ratio
                                * operator.element_heal_scale
                            )
                            for element in (
                                "burn",
                                "neural",
                                "apoptosis",
                                "erosion",
                                "necrosis",
                            ):
                                apply_element_gauge(
                                    ally,
                                    element,
                                    element_heal,
                                    time_s,
                                    operator,
                                    heal=True,
                                )
                        talent = _kit_talent(operator)
                        if talent is not None and talent.heal_shield_ratio > 0:
                            shield = operator.atk * talent.heal_shield_ratio
                            _grant_shield(
                                ally,
                                shield,
                                duration=frame_seconds(talent.heal_shield_duration),
                                time_s=time_s,
                            )
                            combat_events.add("talent:heal-shield")
                        bus.emit(
                            "heal",
                            source=operator,
                            target=ally,
                            amount=amount,
                            time=time_s,
                        )
                        combat_events.add("heal")
                    operator.next_attack = time_s
                    continue
                targets = [
                    enemy
                    for enemy in enemies
                    if enemy.spawn_at <= time_s + 1e-9
                    and not (operator.spec.ground_only and enemy.spec.flying)
                    and (operator.spec.can_hit_fly is not False or not enemy.spec.flying)
                    and not _enemy_hidden_from_targeting(
                        enemy,
                        operator,
                        time_s,
                        aoe=operator.spec.range_aoe,
                    )
                    and any(tile.key() == _current_tile(enemy).key() for tile in attack_range)
                ]
                if not targets:
                    if operator.spec.store_max > 0:
                        if operator.stored_energy < operator.spec.store_max:
                            operator.stored_energy += 1
                            combat_events.add("trait:mystic-store")
                            operator.next_attack = time_s + frame_seconds(
                                _current_interval(operator, time_s)
                            )
                        else:
                            operator.next_attack = time_s
                    else:
                        operator.next_attack = time_s
                    continue

                kit = operator.kit
                talent = kit.talent if kit else None
                max_targets = skill.max_targets if active and skill else 1
                if skill_kit is not None and skill_kit.max_targets > 0:
                    max_targets = skill_kit.max_targets
                if operator.spec.is_token:
                    max_targets = max(max_targets, operator.spec.token_skill_max_targets)
                atk_pct = (
                    (skill.atk_pct if active and skill else 0.0)
                    + (skill_kit.atk_pct if skill_kit else 0.0)
                    + operator.ramp_atk_pct
                    + operator.aura_atk_pct
                    + operator.device_atk_pct
                )
                atk_flat = skill.atk_flat if active and skill else 0.0
                attack = (operator.base_atk + operator.static_atk_flat + atk_flat) * (
                    1.0 + operator.static_atk_pct + atk_pct
                )
                attack *= _operator_atk_mult(operator, time_s)
                if (
                    operator.arcane_max > 0
                    and operator.arcane_step_interval > 0
                    and operator.spec.damage_type == "arts"
                ):
                    idle_for = max(0.0, time_s - operator.last_attack_at)
                    if idle_for >= operator.arcane_idle_delay:
                        steps = int(
                            (idle_for - operator.arcane_idle_delay) / operator.arcane_step_interval
                        )
                        attack *= 1.0 + min(
                            operator.arcane_max,
                            operator.arcane_step * steps,
                        )
                operator.last_attack_at = time_s
                if operator.spec.ammo_max > 0:
                    attack *= operator.spec.ammo_scale
                atk_scale = skill.atk_scale if active and skill else 1.0
                if skill_kit is not None and skill_kit.atk_scale is not None:
                    atk_scale = skill_kit.atk_scale
                if operator.spec.is_token:
                    atk_scale *= operator.spec.token_skill_atk_scale
                hit_times = skill.hit_times if active and skill else max(1, operator.spec.hit_times)
                if skill_kit is not None and skill_kit.hits > 0:
                    hit_times = skill_kit.hits
                if operator.spec.is_token and operator.token_stacks > 1:
                    hit_times = max(hit_times, operator.token_stacks)
                hit_damage_mult = talent.hit_damage_mult if talent is not None else 1.0
                if talent is not None and talent.hits > 1:
                    hit_times = max(hit_times, talent.hits)
                if operator.spec.store_max > 0 and operator.stored_energy > 0:
                    hit_times += operator.stored_energy
                    operator.stored_energy = 0
                    combat_events.add("trait:mystic-release")
                if (
                    talent is not None
                    and talent.double_attack_prob > 0
                    and rng.random() < talent.double_attack_prob
                ):
                    hit_times += 1
                    combat_events.add("talent:double-attack")
                crit_hit = False
                if talent is not None and talent.crit_prob > 0 and rng.random() < talent.crit_prob:
                    atk_scale *= 1.0 + talent.crit_atk_pct
                    crit_hit = True
                    combat_events.add("talent:crit")
                damage_type = (
                    skill.damage_type
                    if active and skill and skill.damage_type
                    else operator.spec.damage_type
                )
                if active and skill_kit is not None and skill_kit.damage_type is not None:
                    damage_type = skill_kit.damage_type
                # ``attack@chain.max_target`` + ``attack@projectile_range`` on
                # the selected skill (溯光星源 S1): the skill turns the normal
                # attack into a chain jump even when the profession has none.
                # Upstream treats ``chain.max_target`` as the number of jumps
                # ("可跳跃3次"), so total victims = jumps + 1.
                chain_count = operator.spec.chain_count
                chain_radius = operator.spec.chain_radius
                chain_falloff = operator.spec.chain_falloff
                skill_chain_jumps = 0
                if active and skill is not None:
                    raw_chain = skill.bb.get("attack@chain.max_target")
                    if raw_chain is not None and int(raw_chain) > 0:
                        skill_chain_jumps = int(raw_chain)
                        chain_count = skill_chain_jumps + 1
                        raw_radius = skill.bb.get("attack@projectile_range")
                        if raw_radius is not None and float(raw_radius) > 0:
                            chain_radius = float(raw_radius)
                        raw_chain_scale = skill.bb.get("attack@chain.atk_scale")
                        chain_falloff = (
                            max(0.0, min(1.0, 1.0 - float(raw_chain_scale)))
                            if raw_chain_scale is not None
                            else 0.0
                        )
                splash_radius = operator.spec.splash_radius
                if active and skill is not None and skill.splash_radius > 0:
                    splash_radius = skill.splash_radius
                elif active and skill is not None and skill_chain_jumps <= 0:
                    # A skill's ``attack@projectile_range`` is its splash radius
                    # when no explicit ``attack@range_radius`` was parsed and
                    # the attack is not a chain/volley.  Kept conservative for
                    # operators whose trait already supplies a larger splash.
                    raw_projectile_range = skill.bb.get("attack@projectile_range")
                    if (
                        raw_projectile_range is not None
                        and float(raw_projectile_range) > splash_radius
                    ):
                        splash_radius = float(raw_projectile_range)
                    # Plain ``projectile_range`` is the splash radius of a
                    # one-shot skill (see ``_skill_plain_projectile_splash``).
                    plain_projectile_range = _skill_plain_projectile_splash(skill)
                    if plain_projectile_range > splash_radius:
                        splash_radius = plain_projectile_range
                if skill_kit is not None and skill_kit.splash_radius is not None:
                    splash_radius = skill_kit.splash_radius
                blocked_targets = [enemy for enemy in targets if enemy.blocked_by is operator]
                others = [enemy for enemy in targets if enemy not in blocked_targets]
                if operator.spec.target_priority == "fly":
                    others.sort(key=lambda enemy: (not enemy.spec.flying, -enemy.progress))
                elif operator.spec.target_priority == "ground":
                    others.sort(key=lambda enemy: (enemy.spec.flying, -enemy.progress))
                elif operator.spec.target_priority == "low_def":
                    others.sort(key=lambda enemy: (_enemy_defense(enemy, time_s), -enemy.progress))
                elif operator.spec.target_priority == "heaviest":
                    others.sort(key=lambda enemy: (-enemy.spec.weight, -enemy.progress))
                elif operator.spec.target_priority == "elite":
                    others.sort(
                        key=lambda enemy: (
                            enemy.spec.rank.upper() not in {"ELITE", "BOSS"},
                            -enemy.progress,
                        )
                    )
                else:
                    others.sort(key=lambda enemy: enemy.progress, reverse=True)
                if operator.spec.hit_all_blocked or (
                    skill_kit is not None and skill_kit.hit_all_blocked
                ):
                    max_targets = max(max_targets, _effective_block(operator))
                if operator.spec.range_aoe:
                    selected = list(targets)
                else:
                    selected = (blocked_targets + others)[:max_targets]
                if selected:
                    record_unit_attack(operator)
                if operator.spec.funnel_max > 0 and selected:
                    funnel_key = id(selected[0])
                    if operator.funnel_target_key == funnel_key:
                        operator.funnel_scale = min(
                            operator.spec.funnel_max,
                            operator.funnel_scale + operator.spec.funnel_delta,
                        )
                    else:
                        operator.funnel_target_key = funnel_key
                        operator.funnel_scale = operator.spec.funnel_init
                    attack *= operator.funnel_scale
                    combat_events.add("trait:funnel")
                attack_event = bus.emit(
                    "before_attack",
                    source=operator,
                    targets=selected,
                    attack=attack,
                    atk_scale=atk_scale,
                    hit_times=hit_times,
                    damage_type=damage_type,
                    active=active,
                )
                if not attack_event.cancelled:
                    selected = list(attack_event.get("targets", selected))
                    attack = float(attack_event.get("attack", attack))
                    atk_scale = float(attack_event.get("atk_scale", atk_scale))
                    hit_times = max(1, int(attack_event.get("hit_times", hit_times)))
                    damage_type = str(attack_event.get("damage_type", damage_type))
                    if crit_hit:
                        apply_crit_tremble(operator, selected, time_s)
                    if operator.spec.ammo_max > 0:
                        operator.ammo = max(0, operator.ammo - 1)
                        operator.last_attack_at = time_s
                        combat_events.add("trait:ammo")
                    projectile_kind = operator.spec.projectile.lower()
                    extrabomb_scale = (
                        max(0.0, float(skill.bb.get("attack@extrabomb.atk_scale") or 0.0))
                        if active and skill is not None
                        else 0.0
                    )
                    extrabomb_radius = (
                        max(
                            0.0,
                            float(skill.bb.get("attack@extrabomb.projectile_range") or 0.0),
                        )
                        if active and skill is not None
                        else 0.0
                    )
                    extrabomb_stun = (
                        max(0.0, float(skill.bb.get("attack@extrabomb.stun") or 0.0))
                        if active and skill is not None
                        else 0.0
                    )
                    if (
                        projectile_kind in OPERATOR_PROJECTILE_SPEEDS
                        and len(selected) == 1
                        and max_targets == 1
                        and splash_radius <= 0
                        and not operator.spec.range_aoe
                        and chain_count <= 1
                        and hit_times == 1
                        and extrabomb_scale <= 0
                    ):
                        target = selected[0]
                        operator_projectiles.append(
                            _OperatorProjectile(
                                source=operator,
                                target=target,
                                row=operator.spec.position.row,
                                col=operator.spec.position.col,
                                speed=(
                                    skill.projectile_speed
                                    if active and skill is not None and skill.projectile_speed > 0
                                    else OPERATOR_PROJECTILE_SPEEDS[projectile_kind]
                                ),
                                attack=attack,
                                atk_scale=atk_scale,
                                damage_type=damage_type,
                                active=active,
                                skill_kit=skill_kit,
                                talent=talent,
                                visual=projectile_kind,
                                turn_speed=(
                                    skill.projectile_turn_speed
                                    if active and skill is not None
                                    else 0.0
                                ),
                                dir_row=float(target.row - operator.spec.position.row),
                                dir_col=float(target.col - operator.spec.position.col),
                                life_time=(
                                    skill.projectile_life_time
                                    if active and skill is not None
                                    else 0.0
                                ),
                                return_delay=(
                                    max(
                                        0.0,
                                        float(skill.bb.get("attack@projectile_delay_time") or 0.0),
                                    )
                                    if active
                                    and skill is not None
                                    and projectile_kind == "boomerang"
                                    else 0.0
                                ),
                            )
                        )
                        combat_events.add(f"projectile:operator:{projectile_kind}")
                        bus.emit(
                            "projectile_fire",
                            source=operator,
                            target=target,
                            visual=projectile_kind,
                        )
                        if (
                            not active
                            and skill is not None
                            and skill.sp_type == "INCREASE_WHEN_ATTACK"
                        ):
                            _gain_sp(operator, 1.0, time_s)
                        if active and operator.ammo_remaining > 0:
                            operator.ammo_remaining -= 1
                        if operator.burst_pending:
                            operator.burst_pending = False
                        operator.next_attack = max(operator.next_attack, time_s) + frame_seconds(
                            _current_interval(operator, time_s)
                        )
                        continue
                    for target in selected:
                        for _ in range(hit_times):
                            if target not in enemies:
                                break
                            if (
                                skill_kit is not None
                                and skill_kit.atk_scale_stationary != 1.0
                                and _stationary_target(target, time_s)
                            ):
                                atk_scale_here = atk_scale * skill_kit.atk_scale_stationary
                            else:
                                atk_scale_here = atk_scale
                            if operator.spec.crit_chance > 0 and rng.random() < min(
                                1.0, operator.spec.crit_chance
                            ):
                                atk_scale_here *= max(1.0, operator.spec.crit_mult)
                                combat_events.add("crit")
                            hit_damage_type = damage_type
                            if (
                                active
                                and skill_kit is not None
                                and skill_kit.true_damage_vs_blocked
                                and target.blocked_by is operator
                            ):
                                hit_damage_type = "true"
                            target_defense = _enemy_defense(target, time_s)
                            target_res = target.res
                            pen = _attacker_penetration(
                                operator,
                                skill_kit=skill_kit if active else None,
                                talent=talent,
                                active=active,
                            )
                            damage = _damage(
                                attack
                                * atk_scale_here
                                * hit_damage_mult
                                * _target_damage_scale(operator, target, time_s)
                                * _splash_cluster_scale(talent, target, enemies, time_s)
                                * operator.damage_mult,
                                target_defense,
                                target_res,
                                hit_damage_type,
                                target.spec.element_res,
                                def_ignore_flat=pen[0],
                                def_ignore_pct=pen[1],
                                res_ignore_flat=pen[2],
                                res_ignore_pct=pen[3],
                            )
                            damage *= _enemy_damage_taken_mult(target, hit_damage_type)
                            damage *= _enemy_arts_fragile_scale(target, hit_damage_type, time_s)
                            damage *= _enemy_damage_scale(target, time_s)
                            damage_event = bus.emit(
                                "before_damage",
                                source=operator,
                                target=target,
                                amount=damage,
                                damage_type=hit_damage_type,
                            )
                            if damage_event.cancelled:
                                damage = 0.0
                            else:
                                damage = float(damage_event.get("amount", damage))
                            damage = cap_damage(target, damage)
                            hp_damage, _absorbed = _incoming_injury(
                                target,
                                damage,
                                hit_damage_type,
                                time_s,
                                rng,
                                combat_events,
                            )
                            applied = min(hp_damage, max(0.0, target.hp))
                            if operator is not None and (hp_damage > 0 or _absorbed > 0):
                                _record_enemy_mode_hit(
                                    target,
                                    hit_damage_type,
                                    time_s,
                                    combat_events,
                                )
                            target.hp -= applied
                            if applied > 0:
                                apply_first_damage_tremble(operator, target, time_s)
                                note_enemy_first_damage(target, time_s)
                                _apply_post_damage_effects(
                                    operator,
                                    target,
                                    applied,
                                    time_s,
                                    rng,
                                    combat_events,
                                )
                            apply_taken_aspd_debuff(
                                operator,
                                target,
                                applied,
                                time_s,
                                hit_damage_type,
                            )
                            damage_by_type[hit_damage_type] = (
                                damage_by_type.get(hit_damage_type, 0.0) + applied
                            )
                            record_enemy_damage_taken(target, applied)
                            if applied > 0 and shared_damage_sink is not None:
                                if target.spec.shared_pool_id:
                                    shared_damage_sink(
                                        target.spec.shared_pool_id,
                                        applied,
                                        target.spec.owner_player_id or scenario.owner_player_id,
                                    )
                                if target.spec.part_of:
                                    shared_damage_sink(
                                        target.spec.part_of,
                                        applied * target.spec.damage_transfer_ratio,
                                        target.spec.owner_player_id or scenario.owner_player_id,
                                    )
                                    leader = next(
                                        (
                                            enemy
                                            for enemy in enemies
                                            if enemy.spec.enemy_id == target.spec.part_of
                                            and enemy.hp > 0
                                        ),
                                        None,
                                    )
                                    if leader is not None:
                                        leader.hp = max(
                                            0.0,
                                            leader.hp - applied * target.spec.damage_transfer_ratio,
                                        )
                            record_token_damage(operator, applied)
                            apply_token_steal(operator, target)
                            combat_events.add(f"damage:{hit_damage_type}")
                            if applied > 0:
                                on_damage_output(operator, applied, time_s)
                            bus.emit(
                                "damaged",
                                source=operator,
                                target=target,
                                amount=applied,
                                damage_type=hit_damage_type,
                            )
                            if (
                                active
                                and skill is not None
                                and skill.extra_hit_scale > 0
                                and target in enemies
                                and target.hp > 0
                            ):
                                damage_enemy(
                                    operator,
                                    target,
                                    attack * skill.extra_hit_scale,
                                    skill.extra_hit_damage_type,
                                    time_s,
                                )
                                combat_events.add("skill:extra-hit")
                            if (
                                active
                                and skill is not None
                                and skill.extra_element_damage_scale > 0
                                and target in enemies
                                and target.hp > 0
                                and time_s + 1e-9 < target.element_burst_until
                            ):
                                damage_enemy(
                                    operator,
                                    target,
                                    operator.atk
                                    * skill.extra_element_damage_scale
                                    * operator.element_damage_mult,
                                    "elemental",
                                    time_s,
                                )
                                combat_events.add("skill:extra-element-damage")
                            if active and skill is not None and skill.ally_heal_scale > 0:
                                heal_keys = {tile.key() for tile in attack_range}
                                others_only = "其他友方" in skill.description
                                heal_targets = [
                                    ally
                                    for ally in operators
                                    if ally.hp > 0
                                    and ally.hp + 1e-9 < ally.max_hp
                                    and not ally.spec.no_heal
                                    and (ally is not operator or not others_only)
                                    and ally.spec.position.key() in heal_keys
                                ]
                                if heal_targets:
                                    heal_target = min(
                                        heal_targets,
                                        key=lambda ally: ally.hp / max(1.0, ally.max_hp),
                                    )
                                    heal_amount = operator.atk * skill.ally_heal_scale
                                    heal_target.hp = min(
                                        heal_target.max_hp,
                                        heal_target.hp + heal_amount,
                                    )
                                    record_unit_healing(operator, heal_amount)
                                    combat_events.add("skill:ally-heal")
                                    bus.emit(
                                        "heal",
                                        source=operator,
                                        target=heal_target,
                                        amount=heal_amount,
                                        time=time_s,
                                    )
                            if (
                                applied > 0
                                and active
                                and skill is not None
                                and (
                                    skill.element_gauge_ratio > 0
                                    or skill.element_gauge_ratio_boss > 0
                                )
                                and skill.element
                            ):
                                gauge_ratio = skill.element_gauge_ratio
                                if (
                                    skill.element_gauge_ratio_boss > 0
                                    and target.spec.rank.upper() in {"BOSS", "LEADER"}
                                ):
                                    gauge_ratio = skill.element_gauge_ratio_boss
                                gauge = (
                                    applied * gauge_ratio
                                    if skill.element_of_damage
                                    else operator.atk * gauge_ratio
                                )
                                apply_element_gauge(
                                    target,
                                    skill.element,
                                    gauge,
                                    time_s,
                                    operator,
                                )
                            if target.hp <= 1e-9:
                                if kill(target):
                                    bus.emit("kill", source=operator, target=target)
                                    record_token_kill(operator)
                                    after_kill(operator, target, time_s)
                            elif active and skill is not None:
                                if (
                                    (skill.stun_duration > 0 or skill.stun_main_duration > 0)
                                    and not (skill_kit is not None and skill_kit.suppress_stun)
                                    and rng.random() < skill.stun_prob
                                ):
                                    stun_duration = skill.stun_duration
                                    if (
                                        skill.stun_main_duration > 0
                                        and selected
                                        and target is selected[0]
                                    ):
                                        stun_duration += skill.stun_main_duration
                                    target.stun_until = max(
                                        target.stun_until,
                                        time_s + stun_duration,
                                    )
                                    combat_events.add("status:stun")
                                if skill.freeze_duration > 0 and rng.random() < skill.stun_prob:
                                    target.freeze_until = max(
                                        target.freeze_until,
                                        time_s + skill.freeze_duration,
                                    )
                                    combat_events.add("status:freeze")
                                if skill.sleep_duration > 0 and rng.random() < skill.stun_prob:
                                    target.sleep_until = max(
                                        target.sleep_until,
                                        time_s + skill.sleep_duration,
                                    )
                                    combat_events.add("status:sleep")
                                if skill.fear_duration > 0 and rng.random() < skill.stun_prob:
                                    target.fear_until = max(
                                        target.fear_until,
                                        time_s + skill.fear_duration,
                                    )
                                    target.fear_source_row = operator.spec.position.row
                                    target.fear_source_col = operator.spec.position.col
                                    target.fear_next_decision = time_s
                                    combat_events.add("status:fear")
                                if skill.silence_duration > 0 and rng.random() < skill.stun_prob:
                                    target.silence_until = max(
                                        target.silence_until,
                                        time_s + skill.silence_duration,
                                    )
                                    combat_events.add("status:silence")
                                if skill.bind_duration > 0 and rng.random() < skill.stun_prob:
                                    target.bind_until = max(
                                        target.bind_until,
                                        time_s + skill.bind_duration,
                                    )
                                    combat_events.add("status:bind")
                                if skill.slow_duration > 0 and rng.random() < skill.stun_prob:
                                    _apply_slow(
                                        target,
                                        time_s,
                                        skill.slow_duration,
                                        skill.slow_mult,
                                    )
                                    combat_events.add("status:slow")
                                if skill.cold_duration > 0 and rng.random() < skill.stun_prob:
                                    if time_s + 1e-9 < target.cold_until:
                                        target.freeze_until = max(
                                            target.freeze_until,
                                            time_s + skill.cold_duration,
                                        )
                                        combat_events.add("status:freeze")
                                    else:
                                        target.cold_until = max(
                                            target.cold_until,
                                            time_s + skill.cold_duration,
                                        )
                                        combat_events.add("status:cold")
                                if skill.levitate_duration > 0 and rng.random() < skill.stun_prob:
                                    target.levitate_until = max(
                                        target.levitate_until,
                                        time_s + skill.levitate_duration,
                                    )
                                    combat_events.add("status:levitate")
                    for target in selected:
                        if target not in enemies:
                            continue
                        if operator.spec.is_token:
                            if operator.spec.token_skill_stun > 0:
                                target.stun_until = max(
                                    target.stun_until,
                                    time_s + operator.spec.token_skill_stun,
                                )
                                combat_events.add("status:stun")
                            if operator.spec.token_def_debuff_flat < 0:
                                _apply_enemy_debuff(
                                    target,
                                    OnHitDebuff(
                                        def_flat=operator.spec.token_def_debuff_flat,
                                        duration=operator.spec.token_def_debuff_duration,
                                    ),
                                    time_s,
                                    rng,
                                    combat_events,
                                )
                        if skill_kit is not None:
                            for status in skill_kit.on_hit:
                                _apply_status(target, status, time_s, rng, combat_events, operator)
                            if skill_kit.debuff is not None:
                                _apply_enemy_debuff(
                                    target,
                                    skill_kit.debuff,
                                    time_s,
                                    rng,
                                    combat_events,
                                )
                        if talent is not None:
                            for status in talent.on_hit:
                                _apply_status(target, status, time_s, rng, combat_events, operator)
                            if talent.on_hit_dot is not None:
                                _apply_dot(target, talent.on_hit_dot, operator, time_s)
                                combat_events.add("dot:applied")
                        if operator.spec.on_hit_status and operator.spec.on_hit_duration > 0:
                            if operator.spec.on_hit_status == "weaken":
                                _apply_enemy_debuff(
                                    target,
                                    OnHitDebuff(
                                        atk_pct=-operator.spec.on_hit_value,
                                        duration=operator.spec.on_hit_duration,
                                    ),
                                    time_s,
                                    rng,
                                    combat_events,
                                )
                            elif operator.spec.on_hit_status == "slow":
                                _apply_slow(
                                    target,
                                    time_s,
                                    operator.spec.on_hit_duration,
                                    max(0.05, 1.0 - operator.spec.on_hit_value),
                                )
                                combat_events.add("status:slow")
                        if operator.spec.slow_duration > 0:
                            _apply_slow(
                                target,
                                time_s,
                                operator.spec.slow_duration,
                                operator.spec.slow_mult,
                            )
                            combat_events.add("status:slow")
                        if (
                            talent is not None
                            and talent.extra_arts_on_hit_scale > 0
                            and target in enemies
                            and target.hp > 0
                        ):
                            damage_enemy(
                                operator,
                                target,
                                operator.atk
                                * talent.extra_arts_on_hit_scale
                                * _operator_atk_mult(operator, time_s),
                                "arts",
                                time_s,
                            )
                            combat_events.add("talent:extra-arts-hit")
                        if active and skill_kit is not None:
                            apply_rupture(operator, target, skill_kit, time_s)
                            if skill_kit.push_force is not None:
                                pushed = push_enemy(
                                    operator,
                                    target,
                                    skill_kit.push_force,
                                    skill_kit.push_mode,
                                )
                                deal_displacement_damage(
                                    operator,
                                    target,
                                    pushed,
                                    skill_kit.push_damage_scale,
                                    skill_kit.displacement_damage_type,
                                    time_s,
                                )
                            if skill_kit.pull_force is not None:
                                pulled = pull_enemy(
                                    operator,
                                    target,
                                    skill_kit.pull_force,
                                    skill_kit.pull_mode,
                                )
                                deal_displacement_damage(
                                    operator,
                                    target,
                                    pulled,
                                    skill_kit.pull_damage_scale,
                                    skill_kit.displacement_damage_type,
                                    time_s,
                                )
                        if active and skill is not None and target in enemies:
                            if skill.push_force is not None and (
                                skill_kit is None or skill_kit.push_force is None
                            ):
                                push_enemy(
                                    operator,
                                    target,
                                    skill.push_force,
                                    skill.push_mode,
                                )
                                combat_events.add("skill:push")
                            if skill.pull_force is not None and (
                                skill_kit is None or skill_kit.pull_force is None
                            ):
                                pull_enemy(
                                    operator,
                                    target,
                                    skill.pull_force,
                                    skill.pull_mode,
                                )
                                combat_events.add("skill:pull")
                        if (
                            skill_kit is not None
                            and skill_kit.drone_scale > 0
                            and target in enemies
                            and target.hp > 0
                        ):
                            drone_scale = max(0.2, operator.funnel_scale)
                            damage_enemy(
                                operator,
                                target,
                                attack * skill_kit.drone_scale * drone_scale,
                                "arts",
                                time_s,
                            )
                            combat_events.add("kit:drone")
                        if splash_radius <= 0:
                            continue
                        tile = _current_tile(target)
                        for other in list(enemies):
                            if other is target or other not in enemies or other.hp <= 0:
                                continue
                            if operator.spec.ground_only and other.spec.flying:
                                continue
                            if operator.spec.can_hit_fly is False and other.spec.flying:
                                continue
                            other_tile = _current_tile(other)
                            distance = math.hypot(
                                other_tile.row - tile.row,
                                other_tile.col - tile.col,
                            )
                            if distance > splash_radius + 1e-9:
                                continue
                            splash = _damage(
                                attack
                                * atk_scale
                                * hit_damage_mult
                                * _target_damage_scale(operator, other, time_s)
                                * _splash_cluster_scale(talent, target, enemies, time_s)
                                * operator.damage_mult
                                * (
                                    skill.splash_ratio
                                    if active and skill is not None
                                    else operator.spec.splash_ratio
                                ),
                                _enemy_defense(other, time_s),
                                other.res,
                                damage_type,
                                other.spec.element_res,
                            )
                            splash *= _enemy_damage_taken_mult(other, damage_type)
                            splash *= _enemy_damage_scale(other, time_s)
                            splash_event = bus.emit(
                                "before_damage",
                                source=operator,
                                target=other,
                                amount=splash,
                                damage_type=damage_type,
                            )
                            splash = (
                                0.0
                                if splash_event.cancelled
                                else float(splash_event.get("amount", splash))
                            )
                            splash = cap_damage(other, splash)
                            applied = min(splash, max(0.0, other.hp))
                            other.hp -= applied
                            if applied > 0:
                                note_enemy_first_damage(other, time_s)
                                _apply_post_damage_effects(
                                    operator,
                                    other,
                                    applied,
                                    time_s,
                                    rng,
                                    combat_events,
                                )
                            apply_taken_aspd_debuff(
                                operator,
                                other,
                                applied,
                                time_s,
                                damage_type,
                            )
                            damage_by_type[damage_type] = (
                                damage_by_type.get(damage_type, 0.0) + applied
                            )
                            record_enemy_damage_taken(other, applied)
                            record_token_damage(operator, applied)
                            combat_events.add(f"damage:{damage_type}")
                            if applied > 0:
                                on_damage_output(operator, applied, time_s)
                            bus.emit(
                                "damaged",
                                source=operator,
                                target=other,
                                amount=applied,
                                damage_type=damage_type,
                            )
                            if other.hp <= 1e-9 and kill(other):
                                bus.emit("kill", source=operator, target=other)
                                record_token_kill(operator)
                                after_kill(operator, other, time_s)
                    if skill_kit is not None and skill_kit.self_heal_ratio > 0 and operator.hp > 0:
                        amount = operator.max_hp * skill_kit.self_heal_ratio
                        before = operator.hp
                        operator.hp = min(operator.max_hp, operator.hp + amount)
                        record_unit_healing(operator, amount)
                        overflow = amount - (operator.hp - before)
                        if overflow > 1e-9:
                            _grant_shield(
                                operator,
                                min(operator.max_hp, overflow),
                                time_s=time_s,
                            )
                        combat_events.add("kit:attack-self-heal")
                    if chain_count > 1 and selected:
                        chained = {id(enemy) for enemy in selected}
                        current: _EnemyState = selected[0]
                        for jump in range(1, chain_count):
                            # Upstream keeps chaining from the previous victim's last
                            # position even when that victim died from this hit.
                            # Upstream chains by continuous body distance, not by tile:
                            # an enemy that is still out of the caster's range can be
                            # reached when it is within CHAIN_RADIUS of the previous hit.
                            chain_candidates: list[_EnemyState] = [
                                enemy
                                for enemy in enemies
                                if id(enemy) not in chained
                                and enemy.spawn_at <= time_s + 1e-9
                                and math.hypot(
                                    enemy.row - current.row,
                                    enemy.col - current.col,
                                )
                                <= chain_radius + 1e-9
                            ]
                            if not chain_candidates:
                                break
                            current = min(
                                chain_candidates,
                                key=lambda enemy: (
                                    math.hypot(
                                        enemy.row - current.row,
                                        enemy.col - current.col,
                                    ),
                                    -enemy.progress,
                                ),
                            )
                            chain_scale = (1.0 - chain_falloff) ** jump
                            chain_damage = _damage(
                                attack
                                * atk_scale
                                * hit_damage_mult
                                * chain_scale
                                * _target_damage_scale(operator, current, time_s)
                                * operator.damage_mult,
                                _enemy_defense(current, time_s),
                                current.res,
                                damage_type,
                                current.spec.element_res,
                            )
                            chain_damage *= _enemy_damage_taken_mult(current, damage_type)
                            damage_enemy(
                                operator,
                                current,
                                chain_damage,
                                damage_type,
                                time_s,
                            )
                            if current in enemies and operator.spec.chain_slow > 0:
                                _apply_slow(
                                    current,
                                    time_s,
                                    operator.spec.chain_slow,
                                    0.2,
                                )
                                combat_events.add("status:slow")
                            chained.add(id(current))
                        primary = selected[0]
                        if primary in enemies and operator.spec.chain_slow > 0:
                            # Upstream applies sluggish to the main target too, so a
                            # slowed chain victim keeps its distance from it.
                            _apply_slow(
                                primary,
                                time_s,
                                operator.spec.chain_slow,
                                0.2,
                            )
                            combat_events.add("status:slow")
                        combat_events.add("trait:chain")
                        if skill_chain_jumps > 0:
                            combat_events.add("skill:projectile-chain")
                    if active and skill is not None and selected:
                        # 灰毫 S3 (``attack@extrabomb.*``): every normal attack
                        # fires an extra bomb at the main target.  The travel
                        # delay is not modelled; the blast lands immediately for
                        # ``atk_scale`` x ATK physical damage in
                        # ``projectile_range`` and stuns for ``stun`` seconds.
                        bomb_primary = selected[0] if selected[0] in enemies else None
                        if (
                            extrabomb_scale > 0
                            and extrabomb_radius > 0
                            and bomb_primary is not None
                        ):
                            bomb_tile = _current_tile(bomb_primary)
                            bomb_amount = attack * extrabomb_scale
                            for other in list(enemies):
                                if other.hp <= 0:
                                    continue
                                if operator.spec.ground_only and other.spec.flying:
                                    continue
                                if operator.spec.can_hit_fly is False and other.spec.flying:
                                    continue
                                other_tile = _current_tile(other)
                                if (
                                    math.hypot(
                                        other_tile.row - bomb_tile.row,
                                        other_tile.col - bomb_tile.col,
                                    )
                                    > extrabomb_radius + 1e-9
                                ):
                                    continue
                                bomb_damage = _damage(
                                    bomb_amount
                                    * _target_damage_scale(operator, other, time_s)
                                    * operator.damage_mult,
                                    _enemy_defense(other, time_s),
                                    other.res,
                                    "phys",
                                    other.spec.element_res,
                                )
                                bomb_damage *= _enemy_damage_taken_mult(other, "phys")
                                damage_enemy(operator, other, bomb_damage, "phys", time_s)
                                if other.hp > 0 and extrabomb_stun > 0:
                                    other.stun_until = max(
                                        other.stun_until,
                                        time_s + frame_seconds(extrabomb_stun),
                                    )
                                    combat_events.add("status:stun")
                            combat_events.add("skill:extrabomb")
                    bus.emit(
                        "after_attack",
                        source=operator,
                        targets=selected,
                        damage_type=damage_type,
                        time=time_s,
                    )
                    if active and skill is not None and selected:
                        spawn_tokens(
                            operator,
                            "attack",
                            skill.skill_id,
                            time_s,
                            selected[0] if selected[0] in enemies else None,
                        )

                if not active and skill is not None and skill.sp_type == "INCREASE_WHEN_ATTACK":
                    _gain_sp(operator, 1.0, time_s)
                if active and operator.ammo_remaining > 0:
                    operator.ammo_remaining -= 1
                if operator.burst_pending:
                    operator.burst_pending = False
                if (
                    operator.spec.is_token
                    and operator.token_split_every > 0
                    and not operator.token_is_clone
                ):
                    operator.token_attack_count += 1
                    if operator.token_attack_count % operator.token_split_every == 0:
                        spawn_token_clone(operator, time_s)
                # If the unit was stunned (or otherwise idle) past its scheduled
                # attack, fire once and restart the interval from now — never a
                # burst of catch-up attacks.
                operator.next_attack = max(operator.next_attack, time_s) + frame_seconds(
                    _current_interval(operator, time_s)
                )

            for operator in list(operators):
                if operator.hp <= 0:
                    continue
                if operator.self_damage_per_sec > 0:
                    operator.hp -= operator.self_damage_per_sec * dt
                    if operator.hp <= 1e-9:
                        handle_lethal(operator, operator, time_s)

            for enemy in list(enemies):
                tick_rupture(enemy, time_s)

            # Rates are display-only in the upstream loop; no state to settle here.
            # Projectiles: homing enemy shots move after allies act and settle on arrival.
            for operator_projectile in list(operator_projectiles):
                operator_projectile.age += dt
                if (
                    operator_projectile.life_time > 0
                    and operator_projectile.age > operator_projectile.life_time + 1e-9
                ):
                    operator_projectiles.remove(operator_projectile)
                    combat_events.add("projectile:expire")
                    continue
                if operator_projectile.returning:
                    if operator_projectile.age < 0:
                        # ``attack@projectile_delay_time`` still holds the
                        # boomerang at the impact point.
                        continue
                    return_to = operator_projectile.return_to
                    if return_to is None or return_to not in operators:
                        operator_projectiles.remove(operator_projectile)
                        continue
                    delta_row = return_to.spec.position.row - operator_projectile.row
                    delta_col = return_to.spec.position.col - operator_projectile.col
                    distance = math.hypot(delta_row, delta_col)
                    step = operator_projectile.speed * dt
                    if distance <= step:
                        operator_projectiles.remove(operator_projectile)
                        combat_events.add("projectile:return")
                    else:
                        operator_projectile.row += delta_row / distance * step
                        operator_projectile.col += delta_col / distance * step
                    continue
                projectile_target = operator_projectile.target
                if (
                    projectile_target is None
                    or projectile_target not in enemies
                    or projectile_target.hp <= 0
                ):
                    operator_projectiles.remove(operator_projectile)
                    combat_events.add("projectile:fizzle")
                    if operator_projectile.visual == "boomerang":
                        operator_projectiles.append(
                            _OperatorProjectile(
                                source=operator_projectile.source,
                                target=None,
                                row=operator_projectile.row,
                                col=operator_projectile.col,
                                speed=BOOMERANG_RETURN_SPEED,
                                returning=True,
                                return_to=operator_projectile.source,
                                visual="boomerang",
                            )
                        )
                    continue
                tile = _current_tile(projectile_target)
                delta_row = tile.row - operator_projectile.row
                delta_col = tile.col - operator_projectile.col
                distance = math.hypot(delta_row, delta_col)
                step = operator_projectile.speed * dt
                if operator_projectile.turn_speed > 0 and (
                    operator_projectile.dir_row or operator_projectile.dir_col
                ):
                    dir_row, dir_col = _turn_toward(
                        operator_projectile.dir_row,
                        operator_projectile.dir_col,
                        delta_row,
                        delta_col,
                        operator_projectile.turn_speed * dt,
                    )
                    operator_projectile.dir_row = dir_row
                    operator_projectile.dir_col = dir_col
                else:
                    operator_projectile.dir_row = delta_row / distance if distance > 0 else 0.0
                    operator_projectile.dir_col = delta_col / distance if distance > 0 else 0.0
                if distance <= step:
                    operator_projectiles.remove(operator_projectile)
                    combat_events.add(f"projectile:impact:{operator_projectile.visual}")
                    bus.emit(
                        "projectile_hit",
                        source=operator_projectile.source,
                        target=projectile_target,
                    )
                    settle_operator_projectile(operator_projectile, time_s)
                    if operator_projectile.visual == "boomerang":
                        operator_projectiles.append(
                            _OperatorProjectile(
                                source=operator_projectile.source,
                                target=None,
                                row=operator_projectile.row,
                                col=operator_projectile.col,
                                speed=BOOMERANG_RETURN_SPEED,
                                returning=True,
                                return_to=operator_projectile.source,
                                return_delay=operator_projectile.return_delay,
                                age=-operator_projectile.return_delay,
                                visual="boomerang",
                            )
                        )
                else:
                    operator_projectile.row += operator_projectile.dir_row * step
                    operator_projectile.col += operator_projectile.dir_col * step
            for projectile in list(projectiles):
                shot_target: _OperatorState = projectile.target
                if shot_target not in operators or shot_target.hp <= 0:
                    projectiles.remove(projectile)
                    continue
                delta_row = shot_target.spec.position.row - projectile.row
                delta_col = shot_target.spec.position.col - projectile.col
                distance = math.hypot(delta_row, delta_col)
                projectile.age += dt
                if projectile.age + 1e-9 < projectile.delay:
                    continue
                if (
                    projectile.life_time > 0
                    and projectile.age > projectile.delay + projectile.life_time + 1e-9
                ):
                    projectiles.remove(projectile)
                    combat_events.add("projectile:expire")
                    continue
                projectile_scale = 1.0
                for state in operators:
                    if state.hp > 0 and state.skill is not None and _skill_is_active(state, time_s):
                        projectile_scale = min(
                            projectile_scale,
                            state.skill.enemy_projectile_scale,
                        )
                step = projectile.speed * projectile_scale * dt
                if distance <= step:
                    projectiles.remove(projectile)
                    combat_events.add("projectile:impact")
                    bus.emit("projectile_hit", source=projectile.source, target=shot_target)
                    resolve_enemy_strike(projectile.source, shot_target, time_s)
                else:
                    projectile.row += delta_row / distance * step
                    projectile.col += delta_col / distance * step

            # Auto-redeploys run after projectiles; token respawns are settled here.
            for respawn_at, owner_id, spawn in list(token_respawns):
                if time_s + 1e-9 < respawn_at:
                    continue
                token_respawns.remove((respawn_at, owner_id, spawn))
                owner = next(
                    (
                        state
                        for state in operators
                        if not state.spec.is_token and state.spec.operator_id == owner_id
                    ),
                    None,
                )
                if owner is not None:
                    spawn_tokens(
                        owner,
                        "respawn",
                        "",
                        time_s,
                        spawns=[spawn],
                    )

            # Boss pool sync is a no-op until boss phases are modeled.
            # The tick hook observes the fully settled frame, then end checks run.
            bus.emit("tick", time=time_s, operators=operators, enemies=enemies)
            for side, unit in removed_this_tick:
                bus.emit("release", side=side, unit=unit)
            removed_this_tick.clear()

            pending = any(enemy.spawn_at > time_s + 1e-9 for enemy in enemies)
            if not enemies and not pending:
                break
            time_s = round(time_s + dt, 10)

        kill_events = [
            KillEvent(enemy_id=enemy_id, count=count) for enemy_id, count in sorted(kills.items())
        ]
        leak_events = [
            LeakEvent(enemy_id=enemy_id, count=count, hp_lost=damage_sum)
            for enemy_id, (count, damage_sum) in sorted(leaks.items())
        ]
        total_leaks = sum(count for count, _ in leaks.values())
        hp_lost = scenario.life - life
        outcome = (
            SimulationOutcome.WIN
            if total_leaks == 0 and not enemies and life > 0
            else SimulationOutcome.FAIL
            if life <= 0
            else SimulationOutcome.PARTIAL
        )
        applied_effects = sorted(
            {name for operator in all_states for name in operator.applied} | combat_events
        )
        return SimulationResult(
            simulator_version=self.version,
            fidelity=self.fidelity,
            outcome=outcome,
            seed=seed,
            kills=kill_events,
            leaks=leak_events,
            hp_lost=hp_lost,
            dp_final=round(dp, 6),
            dp_spent=round(dp_spent, 6),
            dp_refunded=round(dp_refunded, 6),
            surviving_enemies=len(enemies),
            damage_by_type={key: round(value, 6) for key, value in sorted(damage_by_type.items())},
            token_stats=sorted(token_stats.values(), key=lambda stats: stats.token_id),
            unit_stats=sorted(unit_stats.values(), key=lambda stats: stats.unit_id),
            events=list(combat_events.log),
            boss_damage=round(boss_damage, 6),
            applied_effects=applied_effects,
            warnings=warnings,
        )
