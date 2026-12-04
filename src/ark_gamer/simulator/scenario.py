"""Deterministic battle scenario models.

This is the phase-1 core: lanes, spawns, blocking, targeting, basic attacks,
HP, and leaks. Operator skills, bonds, equipment, and enemy abilities are not
modeled yet and must be listed as limitations on every result.
"""

from __future__ import annotations

from typing import Any

from pydantic import Field, model_validator

from ..schemas.base import SchemaModel
from ..schemas.common import GridPosition


def turn_offset(d_row: int, d_col: int, direction: str) -> tuple[int, int]:
    direction = direction.upper()
    if direction == "UP":
        return d_col, -d_row
    if direction == "LEFT":
        return -d_row, -d_col
    if direction == "DOWN":
        return -d_col, d_row
    return d_row, d_col


def unturn_offset(d_row: int, d_col: int, direction: str) -> tuple[int, int]:
    direction = direction.upper()
    if direction == "UP":
        return -d_col, d_row
    if direction == "LEFT":
        return -d_col, -d_row
    if direction == "DOWN":
        return d_col, -d_row
    return d_row, d_col


class SimEffect(SchemaModel):
    """A numeric effect parsed from real chess/item/bond/band data."""

    source_id: str = ""
    name: str = ""
    desc: str = ""
    kind: str = "effect"
    scope: str = "members"
    layers: float = Field(default=0.0, ge=0)
    bb: dict[str, Any] = Field(default_factory=dict)


class SimSkill(SchemaModel):
    """The selected operator skill, with the engine-relevant fields parsed."""

    skill_id: str
    name: str = ""
    level: int = Field(default=1, ge=1)
    skill_type: str = "MANUAL"
    runtime_kind: str = "duration"
    duration: float = Field(default=0.0, ge=0)
    sp_cost: float = Field(default=0.0, ge=0)
    init_sp: float = Field(default=0.0, ge=0)
    max_charges: int = Field(default=1, ge=1)
    increment: float = Field(default=1.0, gt=0)
    duration_type: str = "NONE"
    ammo: int = Field(default=0, ge=0)
    prefab_id: str = ""
    description: str = ""
    range_grid: list[tuple[int, int]] | None = None
    sp_type: str = "INCREASE_WITH_TIME"
    trigger: str = "DEFAULT"
    bb: dict[str, Any] = Field(default_factory=dict)
    damage_type: str | None = None
    element: str = ""
    element_damage: float = Field(default=0.0, ge=0)
    element_gauge_ratio: float = Field(default=0.0, ge=0)
    element_gauge_ratio_boss: float = Field(default=0.0, ge=0)
    element_gauge_ratio_token: float = Field(default=0.0, ge=0)
    element_of_damage: bool = False
    ep_break_duration: float = Field(default=0.0, ge=0)
    element_burst_duration: float = Field(default=0.0, ge=0)
    extra_element_damage_scale: float = Field(default=0.0, ge=0)
    projectile_speed: float = Field(default=0.0, ge=0)
    projectile_turn_speed: float = Field(default=0.0, ge=0)
    projectile_life_time: float = Field(default=0.0, ge=0)
    ability_range_radius: float = Field(default=0.0, ge=0)
    enemy_projectile_scale: float = Field(default=1.0, ge=0)
    element_heal_ratio: float = Field(default=0.0, ge=0)
    element_heal_scale: float = Field(default=1.0, ge=0)
    element_burst_recover_speed: float = Field(default=0.0, ge=0)
    water_element_gauge: float = Field(default=0.0, ge=0)
    max_targets: int = Field(default=1, ge=1)
    atk_pct: float = 0.0
    atk_flat: float = 0.0
    hp_pct: float = 0.0
    hp_flat: float = 0.0
    def_pct: float = 0.0
    def_flat: float = 0.0
    res_mul: float = Field(default=1.0, ge=0)
    res_flat: float = 0.0
    attack_speed: float = 0.0
    bat_pct: float = 0.0
    hp_regen: float = Field(default=0.0, ge=0)
    hp_regen_ratio: float = Field(default=0.0, ge=0)
    taunt: int = 0
    block_set: int | None = Field(default=None, ge=0)
    block_delta: int = 0
    damage_resistance: float = Field(default=0.0, ge=0, le=1)
    attack_interval_mult: float = Field(default=1.0, gt=0)
    atk_scale: float = Field(default=1.0, ge=0)
    hit_times: int = Field(default=1, ge=1)
    stun_duration: float = Field(default=0.0, ge=0)
    stun_main_duration: float = Field(default=0.0, ge=0)
    freeze_duration: float = Field(default=0.0, ge=0)
    sleep_duration: float = Field(default=0.0, ge=0)
    fear_duration: float = Field(default=0.0, ge=0)
    slow_duration: float = Field(default=0.0, ge=0)
    slow_mult: float = Field(default=0.2, gt=0, le=1)
    cold_duration: float = Field(default=0.0, ge=0)
    levitate_duration: float = Field(default=0.0, ge=0)
    stun_prob: float = Field(default=1.0, ge=0, le=1)
    # Generic blackboard fields shared by every operator skill.  The values are
    # plain numbers from the data; the engine applies them only while the skill
    # is active (or once at skill start for the start-only ones).
    def_ignore_flat: float = Field(default=0.0, ge=0)
    def_ignore_pct: float = Field(default=0.0, ge=0, le=1)
    res_ignore_flat: float = Field(default=0.0, ge=0, le=100)
    status_resist: float = Field(default=0.0, ge=0, le=1)
    heal_scale: float = Field(default=0.0, ge=0)
    ally_heal_scale: float = Field(default=0.0, ge=0)
    silence_duration: float = Field(default=0.0, ge=0)
    bind_duration: float = Field(default=0.0, ge=0)
    # ``bb.not_combat`` on a skill whose text says 战栗 at skill start.
    tremble_duration: float = Field(default=0.0, ge=0)
    range_extend: int = Field(default=0, ge=0)
    splash_radius: float = Field(default=0.0, ge=0)
    splash_ratio: float = Field(default=1.0, ge=0)
    extra_hit_scale: float = Field(default=0.0, ge=0)
    extra_hit_damage_type: str = "arts"
    counter_scale: float = Field(default=0.0, ge=0)
    counter_damage_type: str = "phys"
    chain_scale: float = Field(default=1.0, ge=0)
    bounce_scale: float = Field(default=1.0, ge=0)
    push_force: int | None = Field(default=None, ge=0)
    push_mode: str = "radial"
    pull_force: int | None = Field(default=None, ge=0)
    pull_mode: str = "front"
    no_attack: bool = False
    self_heal_ratio: float = Field(default=0.0, ge=0)
    self_damage_ratio: float = Field(default=0.0, ge=0)
    shield_ratio: float = Field(default=0.0, ge=0)
    shield_duration: float = Field(default=0.0, ge=0)
    cast_at_s: float | None = Field(default=None, ge=0)
    active: bool = True


class SimEnemySkill(SchemaModel):
    """A timed enemy skill parsed from ``enemies.json``."""

    skill_id: str = ""
    prefab_key: str = ""
    name: str = ""
    cooldown: float = Field(default=0.0, ge=0)
    init_cooldown: float = Field(default=0.0, ge=0)
    # ``bb.delay``: cast wind-up before the skill itself resolves.
    cast_delay: float = Field(default=0.0, ge=0)
    priority: int = 0
    sp_cost: int = Field(default=0, ge=0)
    initial_sp: int = Field(default=0, ge=0)
    duration: float = Field(default=0.0, ge=0)
    atk_scale: float = Field(default=1.0, ge=0)
    max_targets: int = Field(default=1, ge=1)
    # ``bb.batch_max_target``: cross-lane cap for one skill resolution.
    batch_max_target: int = Field(default=0, ge=0)
    hit_times: int = Field(default=1, ge=1)
    stun: float = Field(default=0.0, ge=0)
    freeze: float = Field(default=0.0, ge=0)
    sleep: float = Field(default=0.0, ge=0)
    fear: float = Field(default=0.0, ge=0)
    slow: float = Field(default=0.0, ge=0)
    slow_mult: float = Field(default=0.2, gt=0, le=1)
    cold: float = Field(default=0.0, ge=0)
    levitate: float = Field(default=0.0, ge=0)
    stun_prob: float = Field(default=1.0, ge=0, le=1)
    damage: float = Field(default=0.0, ge=0)
    atk_pct: float = 0.0
    def_pct: float = 0.0
    max_hp_pct: float = 0.0
    attack_speed: float = 0.0
    move_speed: float = Field(default=1.0, gt=0)
    damage_resistance: float = Field(default=0.0, ge=0, le=1)
    heal_ratio: float = Field(default=0.0, ge=0)
    summon_key: str | None = None
    summon_count: int = Field(default=1, ge=1)
    # ``summon.hp_ratio``: max-HP multiplier applied to the summoned enemy.
    summon_hp_ratio: float = Field(default=1.0, gt=0, le=1)
    # ``offset_bound`` on SummonToken / SommonSquad / Spawn: spread the
    # children over the caster tile and its four cardinal neighbours.
    summon_offset_bound: float = Field(default=0.0, ge=0)
    # ``bbStr.branch_id``: a wave-level branch whose predefined devices are
    # activated by the skill (currently dslily_dstnta tentacles).
    summon_branch: str = ""
    # Concrete device positions resolved from ``waves.json`` branches/devices.
    summon_positions: list[GridPosition] = Field(default_factory=list)
    summon_radius: float = Field(default=1.0, ge=0)
    summon_stun: float = Field(default=5.0, ge=0)
    damage_type: str | None = None
    element: str = ""
    element_damage: float = Field(default=0.0, ge=0)
    aoe_radius: float = Field(default=0.0, ge=0)
    aoe_ratio: float = Field(default=1.0, ge=0, le=1)
    shield_ratio: float = Field(default=0.0, ge=0)
    # A skill can leave a lingering zone (Flame, AcidRain) instead of only
    # resolving one hit against its current target.
    zone: SimEnemyDeathZone | None = None
    # ``"operators"`` marks a hostile debuff skill; ``"enemy"`` a self-buff.
    applies_to: str = ""
    bb: dict[str, Any] = Field(default_factory=dict)


class SimTokenSpawn(SchemaModel):
    """A token/summon created by an operator skill."""

    token_id: str = Field(min_length=1)
    name: str = ""
    trigger: str = "skill_start"
    skill_id: str = ""
    deploy_cost: float = Field(default=0.0, ge=0)
    count: int = Field(default=1, ge=1)
    duration: float = Field(default=0.0, ge=0)
    spawn_mode: str = "adjacent"
    hp: float = Field(default=1, gt=0)
    atk: float = Field(default=0, ge=0)
    defense: float = Field(default=0, ge=0)
    res: float = Field(default=0, ge=0, le=100)
    block: int = Field(default=0, ge=0)
    attack_interval: float = Field(default=1.0, gt=0)
    range_offsets: list[tuple[int, int]] = Field(default_factory=list)
    can_hit_fly: bool = False
    damage_type: str = "phys"
    deploy_limit: int = Field(default=0, ge=0)
    placeable: bool = False
    owner_range: bool = False
    remove_with_owner: bool = True
    skill_atk_scale: float = Field(default=1.0, ge=0)
    skill_stun: float = Field(default=0.0, ge=0)
    skill_max_targets: int = Field(default=1, ge=1)
    on_deploy_damage: float = Field(default=0.0, ge=0)
    on_deploy_stun: float = Field(default=0.0, ge=0)
    on_deploy_radius: float = Field(default=0.0, ge=0)
    def_debuff_flat: float = 0.0
    def_debuff_duration: float = Field(default=0.0, ge=0)
    dodge: float = Field(default=0.0, ge=0, le=1)
    taunt: int = Field(default=0, ge=0)
    hp_drain_ratio: float = Field(default=0.0, ge=0)
    shield_ratio: float = Field(default=0.0, ge=0)
    shield_duration: float = Field(default=0.0, ge=0)
    respawn_time: float = Field(default=0.0, ge=0)
    auto_respawn: bool = False
    no_attack: bool = False
    trap_radius: float = Field(default=0.0, ge=0)
    trap_explode_radius: float = Field(default=0.0, ge=0)
    trap_damage_scale: float = Field(default=0.0, ge=0)
    trap_stun: float = Field(default=0.0, ge=0)
    count_from_energy: bool = False
    aura_atk_pct: float = 0.0
    aura_def_pct: float = 0.0
    aura_damage_reduction: float = Field(default=0.0, ge=0, le=1)
    aura_sp_recovery: float = Field(default=0.0, ge=0)
    aura_radius: float = Field(default=1.5, ge=0)
    ally_shield_ratio: float = Field(default=0.0, ge=0)
    # Complex token behaviour.
    token_role: str = ""
    copy_owner_stats: bool = False
    copy_stat_scale: float = Field(default=1.0, ge=0)
    split_every: int = Field(default=0, ge=0)
    split_duration: float = Field(default=0.0, ge=0)
    steal_atk: float = Field(default=0.0, ge=0)
    steal_atk_max: float = Field(default=0.0, ge=0)
    steal_def: float = Field(default=0.0, ge=0)
    steal_def_max: float = Field(default=0.0, ge=0)
    is_clone: bool = False
    stack_max: int = Field(default=1, ge=1)
    stack_interval: float = Field(default=0.0, ge=0)
    stack_block: int = Field(default=0, ge=0)
    fatal_stack_loss: bool = False
    untargetable: bool = False
    no_heal: bool = False
    death_spawns: list[SimTokenSpawn] = Field(default_factory=list)


class SimTokenPlacement(SchemaModel):
    """A player deployment of one prepared operator summon."""

    owner_operator_id: str = Field(min_length=1)
    token_id: str = Field(min_length=1)
    position: GridPosition
    at_s: float = Field(default=0.0, ge=0)


class SimSargonBond(SchemaModel):
    """萨尔贡 upper-tier sand tile: slow and periodic arts damage."""

    member_ids: list[str] = Field(default_factory=list)
    layers: float = Field(default=0.0, ge=0)
    slow_base: float = Field(default=0.0, ge=0)
    slow_per_stack: float = Field(default=0.0, ge=0)
    slow_max: float = Field(default=0.0, ge=0, le=1)
    slow_duration: float = Field(default=1.25, gt=0)
    magic_interval: float = Field(default=5.0, ge=0)
    magic_base: float = Field(default=0.0, ge=0)
    magic_per_stack: float = Field(default=0.0, ge=0)
    magic_max: float = Field(default=0.0, ge=0)
    bind_duration: float = Field(default=0.0, ge=0)
    magic2_base: float = Field(default=0.0, ge=0)
    magic2_per_stack: float = Field(default=0.0, ge=0)
    magic2_max: float = Field(default=0.0, ge=0)
    damage_type: str = "arts"


class SimUrsusBond(SchemaModel):
    """乌萨斯 temp layers gained on kills by its members."""

    member_ids: list[str] = Field(default_factory=list)
    layers: float = Field(default=0.0, ge=0)
    atk_base: float = Field(default=0.0, ge=0)
    hp_base: float = Field(default=0.0, ge=0)
    atk_per_stack: float = 0.0
    hp_per_stack: float = 0.0
    temp_layers: int = Field(default=0, ge=0)
    power_temp_layers: int = Field(default=0, ge=0)
    power: bool = False


class SimDocBond(SchemaModel):
    """医护 bond: per-second heal in range and the upper-tier damage cut."""

    member_ids: list[str] = Field(default_factory=list)
    layers: float = Field(default=0.0, ge=0)
    heal_base: float = Field(default=0.0, ge=0)
    heal_per_stack: float = Field(default=0.0, ge=0)
    ep_heal_base: float = Field(default=0.0, ge=0)
    ep_heal_per_stack: float = Field(default=0.0, ge=0)
    res_base: float = Field(default=0.0, ge=0, le=1)
    res_per_stack: float = Field(default=0.0, ge=0)
    power: bool = False


class SimRetreatAction(SchemaModel):
    at_s: float = Field(default=0.0, ge=0)
    operator_id: str = Field(min_length=1)


class SimRedeployAction(SchemaModel):
    at_s: float = Field(default=0.0, ge=0)
    operator_id: str = Field(min_length=1)
    position: GridPosition | None = None


class SimSkillAction(SchemaModel):
    at_s: float = Field(default=0.0, ge=0)
    operator_id: str = Field(min_length=1)
    action: str = "end"


class SimShield(SchemaModel):
    """One shield/barrier layer, consumed oldest first in the injury chain."""

    amount: float = Field(default=0.0, ge=0)
    damage_types: list[str] = Field(default_factory=list)
    hits: int = Field(default=0, ge=0)
    keep_empty: bool = False
    duration: float = Field(default=0.0, ge=0)
    group: str = ""


class SimDamageReduction(SchemaModel):
    """A damage-reduction entry; same `group` keeps only the strongest value."""

    value: float = Field(default=0.0, ge=0, le=1)
    damage_types: list[str] = Field(default_factory=list)
    group: str = ""
    priority: int = 0


class SimStatusAction(SchemaModel):
    """Apply a status through the official refresh/stack/immunity rules."""

    at_s: float = Field(default=0.0, ge=0)
    target: str = Field(min_length=1)
    status: str = Field(min_length=1)
    duration: float = Field(default=0.0, ge=0)
    value: float = 0.0
    refresh: str = "extend"
    stacks: int = Field(default=1, ge=1)
    max_stacks: int = Field(default=1, ge=1)
    chance: float = Field(default=1.0, ge=0, le=1)


class SimElementAction(SchemaModel):
    """Fill (or heal) one element gauge on a unit."""

    at_s: float = Field(default=0.0, ge=0)
    target: str = Field(min_length=1)
    element: str = Field(min_length=1)
    amount: float = Field(default=0.0, ge=0)
    heal: bool = False


class SimDevice(SchemaModel):
    """A stage device: crate, platform/mound, portal, blower, mire or cold wind."""

    device_id: str = Field(min_length=1)
    role: str = "crate"
    position: GridPosition
    alias: str = ""
    hp: float = Field(default=100.0, gt=0)
    active: bool = True
    block: int = Field(default=0, ge=0)
    direction: str = "UP"
    range_tiles: list[GridPosition] = Field(default_factory=list)
    destination: GridPosition | None = None
    wait_s: float = Field(default=3.0, ge=0)
    hidden_duration: float = Field(default=3.0, ge=0)
    link_id: str = ""
    # Turret combat stats (``role == "turret"``).
    atk: float = Field(default=0, ge=0)
    defense: float = Field(default=0, ge=0)
    res: float = Field(default=0, ge=0, le=100)
    attack_speed: float = Field(default=100, gt=0)
    base_attack_time: float = Field(default=1.0, gt=0)
    bb: dict[str, Any] = Field(default_factory=dict)


class SimOperator(SchemaModel):
    uid: int | None = Field(default=None, ge=0)
    operator_id: str = Field(min_length=1)
    char_id: str = ""
    name: str = ""
    is_token: bool = False
    golden: bool = False
    token_id: str = ""
    owner_operator_id: str = ""
    remove_with_owner: bool = True
    token_skill_atk_scale: float = Field(default=1.0, ge=0)
    token_skill_stun: float = Field(default=0.0, ge=0)
    token_skill_max_targets: int = Field(default=1, ge=1)
    token_on_deploy_damage: float = Field(default=0.0, ge=0)
    token_on_deploy_stun: float = Field(default=0.0, ge=0)
    token_on_deploy_radius: float = Field(default=0.0, ge=0)
    token_def_debuff_flat: float = 0.0
    token_def_debuff_duration: float = Field(default=0.0, ge=0)
    hp_drain_ratio: float = Field(default=0.0, ge=0)
    respawn_time: float = Field(default=0.0, ge=0)
    auto_respawn: bool = False
    token_spawn: SimTokenSpawn | None = None
    trap_radius: float = Field(default=0.0, ge=0)
    trap_explode_radius: float = Field(default=0.0, ge=0)
    trap_damage_scale: float = Field(default=0.0, ge=0)
    trap_stun: float = Field(default=0.0, ge=0)
    aura_atk_pct: float = 0.0
    aura_def_pct: float = 0.0
    aura_damage_reduction: float = Field(default=0.0, ge=0, le=1)
    aura_sp_recovery: float = Field(default=0.0, ge=0)
    aura_radius: float = Field(default=1.5, ge=0)
    ally_shield_ratio: float = Field(default=0.0, ge=0)
    expire_at: float = Field(default=-1.0)
    token_spawns: list[SimTokenSpawn] = Field(default_factory=list)
    start_tokens: list[SimTokenSpawn] = Field(default_factory=list)
    hp: float = Field(gt=0)
    atk: float = Field(ge=0)
    defense: float = Field(default=0, ge=0)
    res: float = Field(default=0, ge=0, le=100)
    element_res: float = Field(default=0, ge=0, le=100)
    element_gauge_resist: float = Field(default=0, ge=0, le=100)
    element_taken_mult: float = Field(default=1.0, ge=0)
    elemental_taken_mult: float = Field(default=1.0, ge=0)
    def_ignore_flat: float = Field(default=0.0, ge=0)
    def_ignore_pct: float = Field(default=0.0, ge=0, le=1)
    res_ignore_flat: float = Field(default=0.0, ge=0, le=100)
    res_ignore_pct: float = Field(default=0.0, ge=0, le=1)
    crit_chance: float = Field(default=0.0, ge=0, le=1)
    crit_mult: float = Field(default=1.5, ge=1)
    dodge_phys: float = Field(default=0.0, ge=0, le=1)
    dodge_arts: float = Field(default=0.0, ge=0, le=1)
    block_chance: float = Field(default=0.0, ge=0, le=1)
    block_uncancellable: bool = False
    status_resist: float = Field(default=0.0, ge=0, le=1)
    status_immunities: list[str] = Field(default_factory=list)
    shields: list[SimShield] = Field(default_factory=list)
    damage_reductions: list[SimDamageReduction] = Field(default_factory=list)
    block: int = Field(default=0, ge=0)
    attack_interval: float = Field(default=1.0, gt=0)
    deploy_cost: float = Field(default=0.0, ge=0)
    withdraw_refund_ratio: float = Field(default=0.0, ge=0, le=1)
    redeploy_multiplier: float = Field(default=1.0, gt=0)
    taunt: int = Field(default=0, ge=0)
    aggro_seq: int = Field(default=0, ge=0)
    sub_profession: str = ""
    target_priority: str = "progress"
    position_type: str = "MELEE"
    block_radius_scale: float = Field(default=1.0, gt=0)
    projectile: str = "none"
    flying: bool = False
    stealth: bool = False
    hit_times: int = Field(default=1, ge=1)
    splash_radius: float = Field(default=0.0, ge=0)
    splash_ratio: float = Field(default=1.0, ge=0, le=1)
    range_aoe: bool = False
    hit_all_blocked: bool = False
    ground_only: bool = False
    no_attack: bool = False
    no_attack_unless_skill: bool = False
    untargetable: bool = False
    self_heal_flat: float = Field(default=0.0, ge=0)
    dodge: float = Field(default=0.0, ge=0, le=1)
    ranged_scale: float = Field(default=1.0, ge=0)
    unblocked_scale: float = Field(default=1.0, ge=0)
    on_hit_status: str = ""
    on_hit_duration: float = Field(default=0.0, ge=0)
    on_hit_value: float = Field(default=0.0, ge=0)
    no_heal: bool = False
    isolated: bool = False
    heal_mode: str = ""
    heal_count: int = Field(default=1, ge=1)
    heal_falloff: float = Field(default=1.0, ge=0, le=1)
    aura_regen_ratio: float = Field(default=0.0, ge=0)
    heal_on_damage_ratio: float = Field(default=0.0, ge=0)
    front_scale: float = Field(default=1.0, ge=0)
    front_offsets: list[tuple[int, int]] = Field(default_factory=list)
    guard_def_pct: float = Field(default=0.0, ge=0)
    guard_res_flat: float = Field(default=0.0, ge=0)
    ramp_max: float = Field(default=0.0, ge=0)
    ramp_time: float = Field(default=0.0, ge=0)
    ramp_init: float = Field(default=0.0, ge=0)
    funnel_init: float = Field(default=0.0, ge=0)
    funnel_delta: float = Field(default=0.0, ge=0)
    funnel_max: float = Field(default=0.0, ge=0)
    chain_count: int = Field(default=0, ge=0)
    chain_radius: float = Field(default=0.0, ge=0)
    chain_falloff: float = Field(default=0.0, ge=0, le=1)
    chain_slow: float = Field(default=0.0, ge=0)
    store_max: int = Field(default=0, ge=0)
    ammo_max: int = Field(default=0, ge=0)
    ammo_scale: float = Field(default=1.0, ge=0)
    block_fly: bool = False
    doll_duration: float = Field(default=0.0, ge=0)
    doll_no_attack: bool = False
    ignore_trait_static: bool = False
    slow_duration: float = Field(default=0.0, ge=0)
    slow_mult: float = Field(default=0.2, gt=0, le=1)
    can_hit_fly: bool | None = None
    damage_type: str = "phys"
    position: GridPosition
    range_tiles: list[GridPosition] = Field(default_factory=list)
    range_offsets: list[tuple[int, int]] = Field(default_factory=list)
    direction: str = "RIGHT"
    sp_recovery: float = Field(default=1.0, ge=0)
    skills: list[SimSkill] = Field(default_factory=list)
    talents: list[SimEffect] = Field(default_factory=list)
    equipment: list[SimEffect] = Field(default_factory=list)
    bonds: list[SimEffect] = Field(default_factory=list)
    band_effects: list[SimEffect] = Field(default_factory=list)

    @model_validator(mode="after")
    def _range_consistent(self) -> SimOperator:
        if self.range_offsets:
            object.__setattr__(
                self,
                "range_tiles",
                [
                    GridPosition(
                        row=self.position.row + turn_offset(d_row, d_col, self.direction)[0],
                        col=self.position.col + turn_offset(d_row, d_col, self.direction)[1],
                    )
                    for d_row, d_col in self.range_offsets
                    if self.position.row + turn_offset(d_row, d_col, self.direction)[0] >= 0
                    and self.position.col + turn_offset(d_row, d_col, self.direction)[1] >= 0
                ],
            )
        elif self.range_tiles:
            object.__setattr__(
                self,
                "range_offsets",
                [
                    unturn_offset(
                        tile.row - self.position.row,
                        tile.col - self.position.col,
                        self.direction,
                    )
                    for tile in self.range_tiles
                ],
            )
        else:
            object.__setattr__(self, "range_offsets", [(0, 0)])
            object.__setattr__(self, "range_tiles", [self.position])
        return self


class SimEnemyRebirth(SchemaModel):
    """A form switch / rebirth triggered on lethal damage."""

    key: str = ""
    hp_ratio: float = Field(default=0.5, gt=0, le=1)
    delay: float = Field(default=0.0, ge=0)
    invulnerable: float = Field(default=0.0, ge=0)
    # ``reborn.sp``: starting skill SP on the new form.  Negative values mean
    # "no inherited SP" and are clamped to zero by the engine.
    sp: float = 0.0
    unblockable: bool = Field(default=False)
    clears_buffs: bool = True


class SimEnemyDeathExplosion(SchemaModel):
    radius: float = Field(default=1.0, gt=0)
    damage: float = Field(default=0.0, ge=0)
    heal: float = Field(default=0.0, ge=0)
    damage_type: str = "arts"
    cold: float = Field(default=0.0, ge=0)
    freeze: float = Field(default=0.0, ge=0)
    attack_speed_debuff: float = Field(default=0.0, ge=0)
    debuff_duration: float = Field(default=0.0, ge=0)


class SimEnemyDeathSpawn(SchemaModel):
    key: str
    count: int = Field(default=1, ge=1)
    delay: float = Field(default=0.0, ge=0)
    offset_bound: float = Field(default=0.0, ge=0)


class SimEnemyDeathZone(SchemaModel):
    """A pollution/element zone left where an enemy died or cast a skill."""

    radius: float = Field(default=1.0, ge=0)
    duration: float = Field(default=0.0, ge=0)
    interval: float = Field(default=1.0, gt=0)
    damage_low: float = Field(default=0.0, ge=0)
    damage_high: float = Field(default=0.0, ge=0)
    damage_type: str = "true"
    # ``attack_speed``/``atk`` blackboard values are negative for hostile
    # debuffs; the engine stores the positive ASPD magnitude and the signed
    # ATK percentage respectively.
    attack_speed_debuff: float = Field(default=0.0, ge=0)
    atk_pct: float = 0.0
    element: str = ""
    element_amount: float = Field(default=0.0, ge=0)
    # A Flame zone is centred on the enemy that created it.
    follow_source: bool = False
    # AcidRain covers every operator, independent of position.
    global_scope: bool = False


class SimEnemyRevive(SchemaModel):
    """Delayed self-revive with a temporary multi-hit downed state."""

    hits: int = Field(default=0, ge=0)
    delay: float = Field(default=0.0, ge=0)
    shield_hits: int = Field(default=0, ge=0)
    shield_radius: float = Field(default=1.8, ge=0)


class SimEnemyStack(SchemaModel):
    """Periodic self-stack (``SkillTrigger`` / ``ForeverEnhance``)."""

    interval: float = Field(default=0.0, gt=0)
    max_stacks: int = Field(default=1, ge=1)
    atk_add: float = 0.0
    speed_add: float = 0.0


class SimEnemyCharge(SchemaModel):
    """Per-attack charge stack with chained projectile jumps."""

    max_stacks: int = Field(default=0, ge=0)
    atk_per_stack: float = 0.0
    chain_scale: float = Field(default=1.0, ge=0, le=1)
    chain_targets: int = Field(default=0, ge=0)
    targets_per_stack: int = Field(default=0, ge=0)
    chain_radius: float = Field(default=1.5, ge=0)


class SimEnemyConfinement(SchemaModel):
    """Initial confinement state that flips after N attacks.

    Prisoners start confined (lower attack speed, sometimes extra defense) and
    switch to a released state before their ``attacks``-th attack.
    """

    attacks: int = Field(default=0, ge=0)
    attack_speed: float = 0.0
    defense: float = Field(default=0.0, ge=0)
    liberty_atk: float = 0.0
    liberty_res: float = Field(default=0.0, ge=0)
    liberty_hp_regen: float = Field(default=0.0, ge=0)
    liberty_def_penetrate: float = Field(default=0.0, ge=0, le=1)


class SimEnemyAura(SchemaModel):
    radius: float = Field(default=1.0, gt=0)
    damage_per_sec: float = Field(default=0.0, ge=0)
    damage_type: str = "arts"
    interval: float = Field(default=0.5, gt=0)
    affects_flying: bool = True
    affects_stealth: bool = True
    # ``Aura.block_cnt`` (negative) reduces the block capacity of operators
    # inside ``radius``; the same aura does not stack with itself.
    block_penalty: int = Field(default=0, ge=0)
    # ``Aura.base_attack_speed`` / ``Aura.attack_speed_per_stack`` grant an
    # attack-speed bonus to the owner's side.  These tokens are player-owned
    # summons, so the bonus is applied to every deployed operator.
    operator_aspd: float = 0.0
    # ``atkSpeedDown.attack_speed`` (negative, stored as a positive magnitude)
    # slows every operator inside ``radius``.  Unlike ``operator_aspd`` this is
    # a hostile debuff.
    operator_aspd_debuff: float = Field(default=0.0, ge=0)
    # ``defup.def``: flat DEF granted to every enemy (the source included)
    # inside ``radius``.
    enemy_def_flat: float = Field(default=0.0, ge=0)
    # ``defup.def`` on a shield enemy (鼠王) only applies while a shield layer
    # is alive; the radius-less record is treated as a self buff.
    shield_def_flat: float = Field(default=0.0, ge=0)
    # ``atkSpeedDown.attack_speed`` without a radius (畸变恶性瘤): the aura has
    # no area and only debuffs the operator currently blocking the source.
    blocker_aspd_debuff: float = Field(default=0.0, ge=0)
    # ``aura.atk`` / ``aura.max_valid_stack_cnt``: the source gains ATK per
    # living summon (``token_only`` enemies).
    self_atk_per_token: float = Field(default=0.0, ge=0)
    self_atk_max_tokens: int = Field(default=0, ge=0)
    # ``aura.<group>[attr_buff].atk``: summons gain ATK; the number of aura
    # sources is capped by the matching ``max_valid_stack_cnt``.
    ally_atk_pct: float = Field(default=0.0, ge=0)
    ally_atk_max_stacks: int = Field(default=0, ge=0)


class SimEnemyTrait(SchemaModel):
    """``traitAbility.*`` pairing between two partnered enemies.

    The data does not name the partner explicitly; the two halves are paired by
    their complementary ``traitAbility`` keys.  深池伙友卫队 carries the
    operator ASPD aura and needs the 影刃 (``base_attack_time``) nearby, while
    the 影刃 gets its own attack-interval bonus when the 卫队
    (``attack_speed``) is nearby.
    """

    radius: float = Field(default=1.1, gt=0)
    # Lower the ASPD of operators inside ``radius`` by this many points.
    operator_aspd_debuff: float = Field(default=0.0, ge=0)
    # Shorten the owner's attack interval by this many seconds.
    self_interval_reduction: float = Field(default=0.0, ge=0)
    # Partner must carry this ``traitAbility`` key in ``keys``.
    partner_trait_key: str = ""
    # Lower-cased ``traitAbility.*`` keys present on this record.
    keys: list[str] = Field(default_factory=list)


class SimEnemyPassive(SchemaModel):
    """Deterministic ``Passive.*`` families the engine evaluates itself."""

    # ``Passive.interval`` + ``Passive.range_radius`` + ``Passive.atk_scale``:
    # periodic splash around the source, only while it is unblocked.
    unblocked_interval: float = Field(default=0.0, ge=0)
    unblocked_radius: float = Field(default=1.0, ge=0)
    unblocked_atk_scale: float = Field(default=0.0, ge=0)
    unblocked_damage_type: str = "phys"
    # ``Passive.hp_ratio`` (per second) / ``Passive.fixed_value_damage``:
    # continuous self HP loss.
    self_damage_ratio: float = Field(default=0.0, ge=0)
    self_damage_flat: float = Field(default=0.0, ge=0)
    # ``Passive.<name>[speed].*``: stepwise movement-speed ramp.
    speed_interval: float = Field(default=0.0, ge=0)
    speed_add: float = Field(default=0.0, ge=0)
    speed_max_time: float = Field(default=0.0, ge=0)


class SimEnemyStone(SchemaModel):
    """First-knockout statue transform (``stone.*``).

    The enemy is restored to full HP, gains flat DEF/RES and cannot move or
    attack for ``duration`` seconds.  Afterwards it becomes a flying ranged
    caster that deals ``flight_damage_type`` damage at ``flight_range`` tiles.
    """

    duration: float = Field(default=0.0, gt=0)
    defense: float = Field(default=0.0, ge=0)
    res: float = Field(default=0.0, ge=0, le=100)
    flight_range: float = Field(default=0.0, ge=0)
    flight_damage_type: str = "arts"


class SimEnemyEnhance(SchemaModel):
    """Two-form enhancement (``enhance.*``).

    ``res_flat`` is applied from spawn and drops with the first rebirth (the
    rebirth reset restores the base record); the other fields are the killer
    form's permanent flat bonuses.
    """

    res_flat: float = Field(default=0.0, ge=0, le=100)
    reborn_def_flat: float = Field(default=0.0, ge=0)
    reborn_atk_flat: float = Field(default=0.0, ge=0)
    reborn_interval_delta: float = 0.0
    reborn_move_flat: float = 0.0


class SimEnemyTriggerRage(SchemaModel):
    """Partner-death enrage (``triggerrage.*``)."""

    atk_pct: float = Field(default=0.0, ge=0)
    attack_speed: float = 0.0
    move_speed_mult: float = Field(default=1.0, ge=0)
    partner_prefix: str = ""


class SimEnemyTeleport(SchemaModel):
    at_s: float = Field(default=0.0, ge=0)
    wait_s: float = Field(default=0.0, ge=0)
    to: GridPosition


class ModeStatSet(SchemaModel):
    """One enemy mode's absolute stat replacement values.

    A value of 0 means "keep the current/base stat": ``Mode_Youling_Passive``
    is all zero and must not wipe the enemy's stats.  ``move_speed`` is the only
    delta field (base movement speed + delta).
    """

    max_hp: float = Field(default=0.0, ge=0)
    atk: float = Field(default=0.0, ge=0)
    defense: float = Field(default=0.0, ge=0)
    res: float = Field(default=0.0, ge=0, le=100)
    attack_interval: float = Field(default=0.0, ge=0)
    move_speed: float = 0.0


class SimEnemyModeSet(SchemaModel):
    """Three-way boss form switch (``Mode_*_Passive`` + ``Passive.*_max_count``)."""

    physical: ModeStatSet | None = None
    arts: ModeStatSet | None = None
    blocked: ModeStatSet | None = None
    phys_hits: int = Field(default=0, ge=0)
    magic_hits: int = Field(default=0, ge=0)


class SimEnemy(SchemaModel):
    enemy_id: str = Field(min_length=1)
    name: str = ""
    owner_player_id: str = ""
    rank: str = "NORMAL"
    hp: float = Field(gt=0)
    atk: float = Field(default=0, ge=0)
    defense: float = Field(default=0, ge=0)
    res: float = Field(default=0, ge=0, le=100)
    element_res: float = Field(default=0, ge=0, le=100)
    element_gauge_resist: float = Field(default=0, ge=0, le=100)
    element_taken_mult: float = Field(default=1.0, ge=0)
    elemental_taken_mult: float = Field(default=1.0, ge=0)
    def_ignore_flat: float = Field(default=0.0, ge=0)
    def_ignore_pct: float = Field(default=0.0, ge=0, le=1)
    res_ignore_flat: float = Field(default=0.0, ge=0, le=100)
    res_ignore_pct: float = Field(default=0.0, ge=0, le=1)
    crit_chance: float = Field(default=0.0, ge=0, le=1)
    crit_mult: float = Field(default=1.5, ge=1)
    dodge_phys: float = Field(default=0.0, ge=0, le=1)
    dodge_arts: float = Field(default=0.0, ge=0, le=1)
    block_chance: float = Field(default=0.0, ge=0, le=1)
    block_uncancellable: bool = False
    shields: list[SimShield] = Field(default_factory=list)
    damage_reductions: list[SimDamageReduction] = Field(default_factory=list)
    weight: int = Field(default=0, ge=0)
    block_weight: int = Field(default=1, ge=0)
    blocker_block_bonus: int = Field(default=0, ge=0)
    blocker_block_bonus_max: int = Field(default=0, ge=0)
    token_only: bool = False
    confinement: SimEnemyConfinement | None = None
    revive: SimEnemyRevive | None = None
    stack: SimEnemyStack | None = None
    charge: SimEnemyCharge | None = None
    projectile_boom_zone: SimEnemyDeathZone | None = None
    normal_hits: int = Field(default=1, ge=1)
    # ``Passive.attack@max_target`` / ``Passive.attack@batch_max_target``:
    # a normal attack can hit this many operators.  The batch cap spans every
    # lane in the official mode; a scenario here is single-lane, so the runtime
    # cap is ``min(normal_targets, normal_batch_max_target)``; 0 means the data
    # supplied no separate batch cap.
    normal_targets: int = Field(default=1, ge=1)
    normal_batch_max_target: int = Field(default=0, ge=0)
    unblockable: bool = False
    untargetable: bool = False
    static_body: bool = False
    no_displace: bool = False
    unbalance_immune: bool = False
    speed: float = Field(default=1.0, ge=0)
    attack_interval: float = Field(default=1.5, gt=0)
    attack_windup: float = Field(default=0.0, ge=0)
    attack_rest: float = Field(default=0.35, ge=0)
    range_radius: float = Field(default=0.0, ge=0)
    apply_way: str = "MELEE"
    damage_type: str = "phys"
    attack_element: str = ""
    attack_element_ratio: float = Field(default=0.0, ge=0)
    damage_cap: float = Field(default=0.0, ge=0)
    part_of: str = ""
    damage_transfer_ratio: float = Field(default=1.0, ge=0, le=1)
    shared_pool_id: str = ""
    status_resist: float = Field(default=0.0, ge=0, le=1)
    status_immunities: list[str] = Field(default_factory=list)
    stealth_duration: float = Field(default=0.0, ge=0)
    stealth_restore: float = Field(default=3.0, ge=0)
    camou_duration: float = Field(default=0.0, ge=0)
    flying: bool = False
    channel_duration: float = Field(default=0.0, ge=0)
    spawn_at_s: float = Field(default=0, ge=0)
    spawn_interval_s: float = Field(default=0.5, ge=0)
    count: int = Field(default=1, ge=1)
    leak_damage: int = Field(default=1, ge=0)
    path: list[GridPosition] = Field(min_length=2)
    skills: list[SimEnemySkill] = Field(default_factory=list)
    talents: list[SimEffect] = Field(default_factory=list)
    # ``atkup.atk`` + ``atkup.hp_ratio``: ATK percentage while the enemy is
    # below the HP threshold (a state the engine can evaluate every attack).
    low_hp_atk_pct: float = Field(default=0.0, ge=0)
    low_hp_atk_threshold: float = Field(default=0.0, ge=0, le=1)
    # ``Madness.damage_resistance``: damage taken is reduced while HP is below
    # the half-HP threshold parsed from “萨米的意志”'s ability text.
    low_hp_dr_value: float = Field(default=0.0, ge=0, le=1)
    low_hp_dr_threshold: float = Field(default=0.0, ge=0, le=1)
    # ``def_reduce.*``: each damage instance lowers DEF/RES by one stack, up
    # to ``def_decay_max_stacks``; the data values are the totals at max stacks.
    def_decay_max_stacks: int = Field(default=0, ge=0)
    def_decay_def: float = 0.0
    def_decay_res: float = 0.0
    # ``refracting.*`` / ``Refracting.*``: the REFLECTION passive grants RES
    # while the owner is not silenced; ``Refracting.max_hp`` additionally grants
    # a max-HP fraction until the first silence (then it is lost for good).
    refraction_res: float = Field(default=0.0, ge=0, le=100)
    refraction_hp_ratio: float = Field(default=0.0, ge=0)
    # ``refracting.attack_speed`` + ``refracting.duration`` (镜眼): an arts hit
    # slows its damage source for this many seconds.
    refracting_aspd_debuff: float = Field(default=0.0, ge=0)
    refracting_debuff_duration: float = Field(default=0.0, ge=0)
    # ``refracting.range_radius`` + ``refracting.acrefd[...].magic_resistance``
    # (镜波): on a non-silenced death, the lowest-RES enemy nearby gains RES.
    death_res_bonus: float = Field(default=0.0, ge=0)
    death_res_radius: float = Field(default=0.0, ge=0)
    # ``enhance.*`` death-stack form (沸血骑士团精锐): every enemy death grants
    # one stack of ATK/ASPD up to ``enhance_death_max_stacks``.
    enhance_death_atk: float = Field(default=0.0, ge=0)
    enhance_death_aspd: float = Field(default=0.0, ge=0)
    enhance_death_max_stacks: int = Field(default=0, ge=0)
    rebirth: SimEnemyRebirth | None = None
    death_explosion: SimEnemyDeathExplosion | None = None
    death_zone: SimEnemyDeathZone | None = None
    death_spawns: list[SimEnemyDeathSpawn] = Field(default_factory=list)
    aura: SimEnemyAura | None = None
    trait: SimEnemyTrait | None = None
    passive: SimEnemyPassive | None = None
    stone: SimEnemyStone | None = None
    enhance: SimEnemyEnhance | None = None
    triggerrage: SimEnemyTriggerRage | None = None
    teleports: list[SimEnemyTeleport] = Field(default_factory=list)
    modes: SimEnemyModeSet | None = None

    @model_validator(mode="after")
    def _path_is_contiguous(self) -> SimEnemy:
        for previous, current in zip(self.path, self.path[1:], strict=False):
            if abs(previous.row - current.row) + abs(previous.col - current.col) != 1:
                raise ValueError("enemy path tiles must be orthogonally contiguous")
        return self


class SimScenario(SchemaModel):
    scenario_id: str = Field(min_length=1)
    owner_player_id: str = ""
    life: int = Field(default=1, ge=1)
    max_time_s: float = Field(default=60.0, gt=0)
    # Official battle time unit: one frame = 1/30 game second.
    tick_s: float = Field(default=1.0 / 30.0, gt=0)
    operators: list[SimOperator] = Field(default_factory=list)
    enemies: list[SimEnemy] = Field(default_factory=list)
    spawn_catalog: list[SimEnemy] = Field(default_factory=list)
    sargon_bond: SimSargonBond | None = None
    ursus_bond: SimUrsusBond | None = None
    doc_bond: SimDocBond | None = None
    # Optional ground-passability map: rows of "." (passable) / "#" (blocked).
    terrain: list[str] = Field(default_factory=list)
    melee_deployable_tiles: list[str] = Field(default_factory=list)
    ranged_deployable_tiles: list[str] = Field(default_factory=list)
    tile_keys: dict[str, str] = Field(default_factory=dict)
    tile_specials: dict[str, str] = Field(default_factory=dict)
    # Live bond layer counts keyed by bond id.  The turret device reads the
    # highest value; in-battle layer gains are not modelled yet.
    bond_layers: dict[str, float] = Field(default_factory=dict)
    require_deployable_positions: bool = False
    # Deployment points: official waves carry init/perSec/max in waves.json.
    dp_init: float = Field(default=10, ge=0)
    dp_per_sec: float = Field(default=1, ge=0)
    dp_max: float = Field(default=99, ge=0)
    economy_enabled: bool = False
    retreat_refund_ratio: float = Field(default=0.5, ge=0, le=1)
    retreat_actions: list[SimRetreatAction] = Field(default_factory=list)
    redeploy_actions: list[SimRedeployAction] = Field(default_factory=list)
    skill_actions: list[SimSkillAction] = Field(default_factory=list)
    status_actions: list[SimStatusAction] = Field(default_factory=list)
    element_actions: list[SimElementAction] = Field(default_factory=list)
    devices: list[SimDevice] = Field(default_factory=list)
    summon_placements: list[SimTokenPlacement] = Field(default_factory=list)
    auto_deploy_summons: bool = False
    notes: list[str] = Field(default_factory=list)
    auto_cast_skills: bool = True
    initial_skill_cooldown_s: float = Field(default=0.0, ge=0)

    @model_validator(mode="after")
    def _unique_operator_tiles(self) -> SimScenario:
        tiles = [operator.position.key() for operator in self.operators]
        if len(tiles) != len(set(tiles)):
            raise ValueError("operators cannot share a tile")
        return self
