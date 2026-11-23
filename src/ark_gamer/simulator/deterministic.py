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
from dataclasses import dataclass, field

from ..schemas.common import GridPosition
from ..schemas.simulation import (
    Fidelity,
    KillEvent,
    LeakEvent,
    SimulationOutcome,
    SimulationResult,
)
from .hooks import HookBus
from .scenario import (
    SimEffect,
    SimEnemy,
    SimEnemySkill,
    SimOperator,
    SimScenario,
    SimSkill,
    turn_offset,
)
from .timing import frame_seconds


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
    charges: int = 0
    skill: SimSkill | None = None
    next_attack: float = 0.0
    skill_until: float = -1.0
    burst_pending: bool = False
    cast_used: bool = False
    self_damage_per_sec: float = 0.0
    sp_recovery: float = 0.0
    sp_gain_on_damage: float = 0.0
    bonus_initial_sp: float = 0.0
    damage_mult: float = 1.0
    damage_taken_mult: float = 1.0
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
    applied: list[str] = field(default_factory=list)
    blocked: list[_EnemyState] = field(default_factory=list)
    skill_was_active: bool = False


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
    progress: float = 0.0
    next_attack: float = 0.0
    damage_taken_mult: float = 1.0
    stun_until: float = -1.0
    freeze_until: float = -1.0
    sleep_until: float = -1.0
    fear_until: float = -1.0
    slow_until: float = -1.0
    slow_mult: float = 1.0
    cold_until: float = -1.0
    bind_until: float = -1.0
    levitate_until: float = -1.0
    base_atk: float = 0.0
    base_defense: float = 0.0
    base_res: float = 0.0
    base_speed: float = 0.0
    base_interval: float = 1.0
    base_max_hp: float = 0.0
    base_damage_taken_mult: float = 1.0
    buff_until: float = -1.0
    buff_atk_pct: float = 0.0
    buff_def_pct: float = 0.0
    buff_attack_speed: float = 0.0
    buff_move_speed: float = 1.0
    buff_damage_resistance: float = 0.0
    skill_sp: list[float] = field(default_factory=list)
    skill_next: list[float] = field(default_factory=list)
    blocked_by: _OperatorState | None = None
    pending_target: _OperatorState | None = None
    pending_strike_at: float = 0.0


def _damage(
    attack: float,
    defense: float,
    res: float,
    damage_type: str,
    element_res: float = 0.0,
) -> float:
    if attack <= 0:
        return 0.0
    if damage_type == "true":
        return attack
    if damage_type == "elemental":
        return max(attack * (1.0 - element_res / 100.0), attack * 0.05)
    if damage_type == "arts":
        return max(attack * (1.0 - res / 100.0), attack * 0.05)
    return max(attack - defense, attack * 0.05)


def _current_tile(enemy: _EnemyState):
    index = min(int(enemy.progress), len(enemy.spec.path) - 1)
    return enemy.spec.path[index]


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
    if enemy.blocked_by is not None and enemy.blocked_by in operators:
        return enemy.blocked_by
    if enemy.spec.apply_way == "MELEE" or enemy.spec.range_radius <= 0:
        return None
    candidates = [
        operator
        for operator in operators
        if operator.hp > 0 and _enemy_target_in_range(enemy, operator)
    ]
    if not candidates:
        return None
    tile = _current_tile(enemy)
    return max(
        candidates,
        key=lambda operator: (
            operator.spec.taunt,
            operator.spec.aggro_seq,
            -math.hypot(
                operator.spec.position.row - tile.row,
                operator.spec.position.col - tile.col,
            ),
        ),
    )


def _bb_with_layers(effect: SimEffect) -> dict[str, float]:
    """Expand layer-scaled bond fields into engine-friendly keys."""

    bb = dict(effect.bb)
    layers = max(0.0, float(effect.layers))
    for base_key, stack_key, target_key in (
        ("base_atk", "atk_per_stack", "atk"),
        ("base_max_hp", "max_hp_per_stack", "max_hp"),
        ("base_def", "def_per_stack", "def"),
        ("base_attack_speed", "attack_speed_per_stack", "attack_speed"),
        ("base_damage_scale", "damage_scale_per_stack", "damage_scale"),
        ("base_ex_damage_scale", "ex_damage_scale_per_stack", "damage_scale"),
    ):
        if base_key in bb:
            bb[target_key] = float(bb[base_key]) + float(bb.get(stack_key, 0.0)) * layers
    return bb


def _apply_static_effects(state: _OperatorState, effects: list[SimEffect]) -> None:
    """Apply all stat-like numeric blackboard entries before combat starts."""

    atk_mult = 1.0
    hp_mult = 1.0
    def_mult = 1.0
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

    for effect in effects:
        bb = _bb_with_layers(effect)
        applied = False
        for key, value in bb.items():
            if key == "atk":
                atk_mult *= 1.0 + value
                applied = True
            elif key == "max_hp":
                hp_mult *= 1.0 + value
                applied = True
            elif key == "def":
                def_mult *= 1.0 + value
                applied = True
            elif key == "magic_resistance":
                res_flat += value
                applied = True
            elif key == "attack_speed":
                aspd += value
                applied = True
            elif key == "base_attack_time":
                interval_pct += value
                applied = True
            elif key in {"block_cnt", "block"}:
                block_add += int(value)
                applied = True
            elif key == "damage_scale":
                if value > 0:
                    damage_mult *= value
                    applied = True
            elif key == "damage_resistance":
                damage_taken_mult *= max(0.0, 1.0 - value)
                applied = True
            elif key == "base_prob" and effect.kind == "bond":
                revive_chance = value + float(bb.get("prob_per_stack", 0.0)) * effect.layers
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

    state.atk *= atk_mult
    state.max_hp *= hp_mult
    state.hp *= hp_mult
    state.defense *= def_mult
    state.res = min(100.0, state.res + res_flat)
    state.interval *= max(0.05, 1.0 + interval_pct)
    if aspd:
        state.interval /= max(0.1, 1.0 + aspd / 100.0)
    state.block = max(0, state.block + block_add)
    state.damage_mult *= damage_mult
    state.damage_taken_mult *= max(0.0, damage_taken_mult)
    state.self_damage_per_sec += self_damage
    state.sp_recovery += sp_recovery
    state.sp_gain_on_damage += sp_gain
    state.bonus_initial_sp += initial_sp
    state.revive_chance = max(state.revive_chance, revive_chance)


def _make_operator_state(spec: SimOperator) -> _OperatorState:
    skill = next((item for item in spec.skills if item.active), None)
    state = _OperatorState(
        spec=spec,
        hp=spec.hp,
        max_hp=spec.hp,
        atk=spec.atk,
        defense=spec.defense,
        res=spec.res,
        interval=spec.attack_interval,
        block=spec.block,
        sp=(skill.init_sp if skill else 0.0),
        skill=skill,
        sp_recovery=spec.sp_recovery,
    )
    _apply_static_effects(
        state,
        [*spec.talents, *spec.equipment, *spec.bonds, *spec.band_effects],
    )
    state.sp += state.bonus_initial_sp
    if state.skill is not None:
        skill = state.skill
        if skill.max_charges > 1 and skill.sp_cost > 0:
            while state.sp + 1e-9 >= skill.sp_cost and state.charges < skill.max_charges:
                state.sp -= skill.sp_cost
                state.charges += 1
        state.sp = min(state.sp, skill.sp_cost)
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
    interval = spec.attack_interval
    if aspd:
        interval /= max(0.1, 1.0 + aspd / 100.0)
    max_hp = spec.hp * hp_mult
    return _EnemyState(
        spec=spec,
        spawn_at=spawn_at,
        hp=max_hp,
        max_hp=max_hp,
        atk=spec.atk * atk_mult,
        defense=spec.defense * def_mult,
        res=min(100.0, spec.res + res_flat),
        speed=spec.speed * speed_mult,
        interval=max(0.05, interval),
        damage_taken_mult=max(0.0, damage_taken_mult),
        base_atk=spec.atk * atk_mult,
        base_defense=spec.defense * def_mult,
        base_res=min(100.0, spec.res + res_flat),
        base_speed=spec.speed * speed_mult,
        base_interval=max(0.05, interval),
        base_max_hp=max_hp,
        base_damage_taken_mult=max(0.0, damage_taken_mult),
        skill_sp=[0.0 for _ in spec.skills],
        skill_next=[spawn_at + skill.init_cooldown for skill in spec.skills],
    )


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
    has_buff = (
        skill.atk_pct != 0
        or skill.def_pct != 0
        or skill.max_hp_pct != 0
        or skill.attack_speed != 0
        or skill.move_speed != 1.0
        or skill.damage_resistance != 0
    )
    if not has_buff:
        return False
    if state.buff_until >= 0:
        _expire_enemy_buff(state, time_s)
    state.buff_until = time_s + frame_seconds(max(0.05, skill.duration or 0.05))
    state.buff_atk_pct = skill.atk_pct
    state.buff_def_pct = skill.def_pct
    state.buff_attack_speed = skill.attack_speed
    state.buff_move_speed = skill.move_speed
    state.buff_damage_resistance = skill.damage_resistance
    state.atk = state.base_atk * (1.0 + skill.atk_pct)
    state.defense = state.base_defense * (1.0 + skill.def_pct)
    state.max_hp = state.base_max_hp * (1.0 + skill.max_hp_pct)
    state.hp = min(state.hp, state.max_hp)
    state.speed = state.base_speed * skill.move_speed
    state.interval = state.base_interval / max(0.1, 1.0 + skill.attack_speed / 100.0)
    state.damage_taken_mult = state.base_damage_taken_mult * max(0.0, 1.0 - skill.damage_resistance)
    return True


def _operator_disabled(state: _OperatorState, time_s: float) -> bool:
    return (
        time_s + 1e-9 < state.stun_until
        or time_s + 1e-9 < state.freeze_until
        or time_s + 1e-9 < state.sleep_until
        or time_s + 1e-9 < state.fear_until
        or time_s + 1e-9 < state.levitate_until
    )


def _enemy_disabled(state: _EnemyState, time_s: float) -> bool:
    return (
        time_s + 1e-9 < state.stun_until
        or time_s + 1e-9 < state.freeze_until
        or time_s + 1e-9 < state.sleep_until
        or time_s + 1e-9 < state.fear_until
        or time_s + 1e-9 < state.levitate_until
    )


def _enemy_move_multiplier(state: _EnemyState, time_s: float) -> float:
    if time_s + 1e-9 < state.slow_until:
        return max(0.0, state.slow_mult)
    return 1.0


def _skill_is_active(state: _OperatorState, time_s: float) -> bool:
    return state.skill is not None and (time_s + 1e-9 < state.skill_until or state.burst_pending)


def _gain_sp(state: _OperatorState, amount: float) -> None:
    skill = state.skill
    if skill is None or skill.max_charges <= 1:
        state.sp += amount
        return
    cost = max(1e-9, skill.sp_cost)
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
    if skill.max_charges <= 1:
        state.sp = 0.0
        return
    state.charges = max(0, state.charges - 1)
    if state.charges < skill.max_charges:
        state.sp = 0.0
    else:
        state.sp = skill.sp_cost


def _try_activate_skill(
    state: _OperatorState,
    time_s: float,
    *,
    auto: bool,
    bus: HookBus | None = None,
) -> None:
    skill = state.skill
    if skill is None:
        return
    if time_s + 1e-9 < state.silence_until:
        return
    if skill.sp_type == "ON_DEPLOY":
        if state.cast_used or time_s > 1e-9:
            return
        state.cast_used = True
        _consume_skill(state)
        if skill.duration > 0:
            state.skill_until = time_s + frame_seconds(skill.duration)
        else:
            state.burst_pending = True
        state.applied.append(f"skill:{skill.name or skill.skill_id}")
        if bus is not None:
            bus.emit("skill_start", source=state, skill=skill, time=time_s)
        return
    if skill.max_charges > 1 and state.charges <= 0:
        return
    if (
        skill.cast_at_s is not None
        and not state.cast_used
        and time_s + 1e-9 >= skill.cast_at_s
        and not _skill_is_active(state, time_s)
    ):
        state.cast_used = True
        _consume_skill(state)
        if skill.duration > 0:
            state.skill_until = time_s + frame_seconds(skill.duration)
        else:
            state.burst_pending = True
        state.applied.append(f"skill:{skill.name or skill.skill_id}")
        if bus is not None:
            bus.emit("skill_start", source=state, skill=skill, time=time_s)
        return
    if not auto:
        return
    if _skill_is_active(state, time_s):
        return
    if skill.sp_cost <= 0 and skill.duration > 0 and time_s <= 1e-9:
        state.skill_until = time_s + frame_seconds(skill.duration)
        _consume_skill(state)
        state.applied.append(f"skill:{skill.name or skill.skill_id}")
        if bus is not None:
            bus.emit("skill_start", source=state, skill=skill, time=time_s)
        return
    if skill.max_charges <= 1 and state.sp + 1e-9 < skill.sp_cost:
        return
    _consume_skill(state)
    if skill.duration > 0:
        state.skill_until = time_s + frame_seconds(skill.duration)
    else:
        state.burst_pending = True
    state.applied.append(f"skill:{skill.name or skill.skill_id}")
    if bus is not None:
        bus.emit("skill_start", source=state, skill=skill, time=time_s)


class DeterministicBattleSimulator:
    version = "0.2.0-effects"
    fidelity = Fidelity.BASELINE

    def simulate_scenario(
        self,
        scenario: SimScenario,
        *,
        seed: int = 0,
        hooks: HookBus | None = None,
    ) -> SimulationResult:
        bus = hooks or HookBus()
        all_states = [_make_operator_state(spec) for spec in scenario.operators]
        operators = list(all_states)
        enemies: list[_EnemyState] = []
        for enemy_spec in scenario.enemies:
            for index in range(enemy_spec.count):
                enemies.append(
                    _make_enemy_state(
                        enemy_spec,
                        enemy_spec.spawn_at_s + index * enemy_spec.spawn_interval_s,
                    )
                )

        for operator in operators:
            bus.emit("spawn", side="operator", unit=operator)
            bus.emit("deploy", source=operator, time=0.0)
        for enemy in enemies:
            bus.emit("spawn", side="enemy", unit=enemy)

        rng = random.Random(seed)
        kills: dict[str, int] = {}
        leaks: dict[str, tuple[int, int]] = {}
        damage_by_type: dict[str, float] = {}
        combat_events: set[str] = set()
        life = scenario.life
        warnings = [
            "phase-1 core: numeric talents/equipment/bonds, selected skill, generic "
            "enemy skills and stun/freeze/sleep/fear are modeled; summons, elements, "
            "projectiles, map devices and animation timing are not"
        ]

        def release(enemy: _EnemyState) -> None:
            blocker = enemy.blocked_by
            if blocker is not None and enemy in blocker.blocked:
                blocker.blocked.remove(enemy)
            enemy.blocked_by = None

        def kill(enemy: _EnemyState) -> None:
            release(enemy)
            if enemy in enemies:
                enemies.remove(enemy)
            kills[enemy.spec.enemy_id] = kills.get(enemy.spec.enemy_id, 0) + 1

        def remove_operator(operator: _OperatorState) -> None:
            if operator not in operators:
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
            warnings.append(f"operator lost: {operator.spec.name or operator.spec.operator_id}")
            for held in list(operator.blocked):
                held.blocked_by = None
            operator.blocked.clear()
            operators.remove(operator)

        def gain_sp_on_damage(operator: _OperatorState) -> None:
            if _skill_is_active(operator, time_s):
                return
            gain = operator.sp_gain_on_damage
            skill = operator.skill
            if skill is not None and skill.sp_type == "INCREASE_WHEN_TAKEN_DAMAGE":
                gain += 1.0
            _gain_sp(operator, gain)

        def choose_enemy_skill(
            enemy: _EnemyState,
            time_s: float,
        ) -> tuple[int, SimEnemySkill] | None:
            for index, skill in enumerate(enemy.spec.skills):
                if time_s + 1e-9 < enemy.skill_next[index]:
                    continue
                if skill.sp_cost > 0 and enemy.skill_sp[index] < skill.sp_cost:
                    continue
                attack_capable = (
                    skill.atk_scale != 1.0
                    or skill.stun > 0
                    or skill.freeze > 0
                    or skill.sleep > 0
                    or skill.fear > 0
                    or skill.damage > 0
                    or skill.hit_times > 1
                    or skill.summon_key is not None
                )
                buff_capable = (
                    skill.atk_pct != 0
                    or skill.def_pct != 0
                    or skill.max_hp_pct != 0
                    or skill.attack_speed != 0
                    or skill.move_speed != 1.0
                    or skill.damage_resistance != 0
                    or skill.heal_ratio > 0
                )
                if attack_capable or buff_capable:
                    return index, skill
            return None

        def enemy_skill_attack(
            enemy: _EnemyState,
            target: _OperatorState,
            time_s: float,
        ) -> bool:
            for index, _skill in enumerate(enemy.spec.skills):
                enemy.skill_sp[index] += 1.0
            chosen = choose_enemy_skill(enemy, time_s)
            if chosen is None:
                return False
            index, skill = chosen
            enemy.skill_sp[index] = 0.0
            enemy.skill_next[index] = time_s + max(0.0, skill.cooldown)
            combat_events.add(f"enemy-skill:{skill.name or skill.prefab_key or skill.skill_id}")
            buffed = _apply_enemy_buff(enemy, skill, time_s)
            if skill.heal_ratio > 0:
                enemy.hp = min(enemy.max_hp, enemy.hp + enemy.max_hp * skill.heal_ratio)
            summoned = False
            if skill.summon_key:
                summon_spec = next(
                    (spec for spec in scenario.enemies if spec.enemy_id == skill.summon_key),
                    None,
                )
                if summon_spec is not None:
                    for _ in range(skill.summon_count):
                        child = _make_enemy_state(summon_spec, time_s)
                        child.progress = enemy.progress
                        enemies.append(child)
                    summoned = True
                    combat_events.add(f"enemy-summon:{skill.summon_key}")
            attack_capable = (
                skill.atk_scale != 1.0
                or skill.stun > 0
                or skill.freeze > 0
                or skill.sleep > 0
                or skill.fear > 0
                or skill.damage > 0
                or skill.hit_times > 1
            )
            if not attack_capable:
                return buffed or summoned
            damage_type = skill.damage_type or enemy.spec.damage_type
            for _ in range(skill.hit_times):
                if target.hp <= 0:
                    break
                raw = enemy.atk * skill.atk_scale + skill.damage
                damage = _damage(
                    raw,
                    target.defense,
                    target.res,
                    damage_type,
                    target.spec.element_res,
                )
                damage *= target.damage_taken_mult
                target.hp -= damage
            if skill.stun > 0 and rng.random() < skill.stun_prob:
                target.stun_until = max(target.stun_until, time_s + skill.stun)
                combat_events.add("status:stun")
            if skill.freeze > 0 and rng.random() < skill.stun_prob:
                target.freeze_until = max(target.freeze_until, time_s + skill.freeze)
                combat_events.add("status:freeze")
            if skill.sleep > 0 and rng.random() < skill.stun_prob:
                target.sleep_until = max(target.sleep_until, time_s + skill.sleep)
                combat_events.add("status:sleep")
            if skill.fear > 0 and rng.random() < skill.stun_prob:
                target.fear_until = max(target.fear_until, time_s + skill.fear)
                combat_events.add("status:fear")
            if skill.slow > 0 and rng.random() < skill.stun_prob:
                target.slow_until = max(target.slow_until, time_s + skill.slow)
                target.slow_mult = skill.slow_mult
                combat_events.add("status:slow")
            if skill.cold > 0 and rng.random() < skill.stun_prob:
                if time_s + 1e-9 < target.cold_until:
                    target.freeze_until = max(target.freeze_until, time_s + skill.cold)
                    combat_events.add("status:freeze")
                else:
                    target.cold_until = max(target.cold_until, time_s + skill.cold)
                    combat_events.add("status:cold")
            if skill.levitate > 0 and rng.random() < skill.stun_prob:
                target.levitate_until = max(target.levitate_until, time_s + skill.levitate)
                combat_events.add("status:levitate")
            if target.hp <= 1e-9:
                remove_operator(target)
            return True

        def strike_enemy(enemy: _EnemyState, target: _OperatorState, time_s: float) -> None:
            if enemy_skill_attack(enemy, target, time_s):
                return
            damage = _damage(
                enemy.atk,
                target.defense,
                target.res,
                enemy.spec.damage_type,
                target.spec.element_res,
            )
            damage *= target.damage_taken_mult
            damage_event = bus.emit(
                "before_damage",
                source=enemy,
                target=target,
                amount=damage,
                damage_type=enemy.spec.damage_type,
            )
            damage = 0.0 if damage_event.cancelled else float(damage_event.get("amount", damage))
            target.hp -= damage
            bus.emit(
                "damaged",
                source=enemy,
                target=target,
                amount=damage,
                damage_type=enemy.spec.damage_type,
            )
            if damage > 0:
                gain_sp_on_damage(target)
            if target.hp <= 1e-9:
                remove_operator(target)
                bus.emit("operator_down", source=enemy, target=target)

        time_s = 0.0
        dt = scenario.tick_s
        while time_s <= scenario.max_time_s + 1e-9:
            bus.emit("tick", time=time_s, operators=operators, enemies=enemies)
            for enemy in list(enemies):
                _expire_enemy_buff(enemy, time_s)
            for operator in list(operators):
                if operator.hp <= 0:
                    continue
                _try_activate_skill(
                    operator,
                    time_s,
                    auto=scenario.auto_cast_skills,
                    bus=bus,
                )
                active_now = _skill_is_active(operator, time_s)
                if operator.skill_was_active and not active_now:
                    bus.emit("skill_end", source=operator, skill=operator.skill, time=time_s)
                operator.skill_was_active = active_now
                skill = operator.skill
                if (
                    skill is not None
                    and skill.sp_type == "INCREASE_WITH_TIME"
                    and not _skill_is_active(operator, time_s)
                ):
                    _gain_sp(operator, operator.sp_recovery * dt)

            for enemy in list(enemies):
                if enemy.spawn_at > time_s + 1e-9:
                    continue
                if enemy.blocked_by is not None or enemy.pending_target is not None:
                    continue
                if _enemy_disabled(enemy, time_s):
                    continue
                if enemy.spec.flying:
                    continue
                tile = _current_tile(enemy)
                for operator in operators:
                    if operator.hp <= 0 or operator.block <= 0:
                        continue
                    if operator.spec.position.key() != tile.key():
                        continue
                    if len(operator.blocked) >= operator.block:
                        continue
                    enemy.blocked_by = operator
                    operator.blocked.append(enemy)
                    break

            for operator in list(operators):
                if operator.hp <= 0:
                    continue
                if _operator_disabled(operator, time_s):
                    continue
                if time_s + 1e-9 < operator.disarm_until:
                    operator.next_attack += frame_seconds(operator.interval)
                    continue
                if time_s + 1e-6 < operator.next_attack:
                    continue
                active_for_range = _skill_is_active(operator, time_s)
                attack_range = operator.spec.range_tiles
                if active_for_range and operator.skill is not None and operator.skill.range_grid:
                    attack_range = [
                        GridPosition(
                            row=operator.spec.position.row
                            + turn_offset(d_row, d_col, operator.spec.direction)[0],
                            col=operator.spec.position.col
                            + turn_offset(d_row, d_col, operator.spec.direction)[1],
                        )
                        for d_row, d_col in operator.skill.range_grid
                    ]
                targets = [
                    enemy
                    for enemy in enemies
                    if enemy.spawn_at <= time_s + 1e-9
                    and (operator.spec.can_hit_fly is not False or not enemy.spec.flying)
                    and any(tile.key() == _current_tile(enemy).key() for tile in attack_range)
                ]
                if not targets:
                    operator.next_attack += frame_seconds(operator.interval)
                    continue

                skill = operator.skill
                active = _skill_is_active(operator, time_s)
                max_targets = skill.max_targets if active and skill else 1
                attack = operator.atk * (1.0 + (skill.atk_pct if active and skill else 0.0))
                atk_scale = skill.atk_scale if active and skill else 1.0
                hit_times = skill.hit_times if active and skill else max(1, operator.spec.hit_times)
                damage_type = (
                    skill.damage_type
                    if active and skill and skill.damage_type
                    else operator.spec.damage_type
                )
                blocked_targets = [enemy for enemy in targets if enemy.blocked_by is operator]
                others = [enemy for enemy in targets if enemy not in blocked_targets]
                if operator.spec.target_priority == "fly":
                    others.sort(key=lambda enemy: (not enemy.spec.flying, -enemy.progress))
                elif operator.spec.target_priority == "low_def":
                    others.sort(key=lambda enemy: (enemy.defense, -enemy.progress))
                else:
                    others.sort(key=lambda enemy: enemy.progress, reverse=True)
                if operator.spec.hit_all_blocked:
                    max_targets = max(max_targets, operator.spec.block)
                if operator.spec.range_aoe:
                    selected = list(targets)
                else:
                    selected = (blocked_targets + others)[:max_targets]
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
                    for target in selected:
                        for _ in range(hit_times):
                            if target not in enemies:
                                break
                            damage = _damage(
                                attack * atk_scale * operator.damage_mult,
                                target.defense,
                                target.res,
                                damage_type,
                                target.spec.element_res,
                            )
                            damage *= target.damage_taken_mult
                            damage_event = bus.emit(
                                "before_damage",
                                source=operator,
                                target=target,
                                amount=damage,
                                damage_type=damage_type,
                            )
                            if damage_event.cancelled:
                                damage = 0.0
                            else:
                                damage = float(damage_event.get("amount", damage))
                            applied = min(damage, max(0.0, target.hp))
                            target.hp -= applied
                            damage_by_type[damage_type] = (
                                damage_by_type.get(damage_type, 0.0) + applied
                            )
                            bus.emit(
                                "damaged",
                                source=operator,
                                target=target,
                                amount=applied,
                                damage_type=damage_type,
                            )
                            if target.hp <= 1e-9:
                                kill(target)
                                bus.emit("kill", source=operator, target=target)
                            elif active and skill is not None:
                                if skill.stun_duration > 0 and rng.random() < skill.stun_prob:
                                    target.stun_until = max(
                                        target.stun_until,
                                        time_s + skill.stun_duration,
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
                                    combat_events.add("status:fear")
                                if skill.slow_duration > 0 and rng.random() < skill.stun_prob:
                                    target.slow_until = max(
                                        target.slow_until,
                                        time_s + skill.slow_duration,
                                    )
                                    target.slow_mult = skill.slow_mult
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
                        if operator.spec.slow_duration > 0:
                            target.slow_until = max(
                                target.slow_until,
                                time_s + operator.spec.slow_duration,
                            )
                            target.slow_mult = operator.spec.slow_mult
                            combat_events.add("status:slow")
                        if operator.spec.splash_radius <= 0:
                            continue
                        tile = _current_tile(target)
                        for other in list(enemies):
                            if other is target or other not in enemies or other.hp <= 0:
                                continue
                            if operator.spec.can_hit_fly is False and other.spec.flying:
                                continue
                            other_tile = _current_tile(other)
                            distance = math.hypot(
                                other_tile.row - tile.row,
                                other_tile.col - tile.col,
                            )
                            if distance > operator.spec.splash_radius + 1e-9:
                                continue
                            splash = _damage(
                                attack
                                * atk_scale
                                * operator.damage_mult
                                * operator.spec.splash_ratio,
                                other.defense,
                                other.res,
                                damage_type,
                                other.spec.element_res,
                            )
                            splash *= other.damage_taken_mult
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
                            applied = min(splash, max(0.0, other.hp))
                            other.hp -= applied
                            damage_by_type[damage_type] = (
                                damage_by_type.get(damage_type, 0.0) + applied
                            )
                            bus.emit(
                                "damaged",
                                source=operator,
                                target=other,
                                amount=applied,
                                damage_type=damage_type,
                            )
                            if other.hp <= 1e-9:
                                kill(other)
                                bus.emit("kill", source=operator, target=other)
                    bus.emit(
                        "after_attack",
                        source=operator,
                        targets=selected,
                        damage_type=damage_type,
                        time=time_s,
                    )

                if not active and skill is not None and skill.sp_type == "INCREASE_WHEN_ATTACK":
                    _gain_sp(operator, 1.0)
                if operator.burst_pending:
                    operator.burst_pending = False
                interval = operator.interval
                if active and skill is not None:
                    interval *= skill.attack_interval_mult
                operator.next_attack += frame_seconds(max(0.05, interval))

            for enemy in list(enemies):
                if enemy.spawn_at > time_s + 1e-9:
                    continue
                if _enemy_disabled(enemy, time_s):
                    continue
                enemy_target = enemy.pending_target
                if enemy_target is not None:
                    if (
                        enemy_target not in operators
                        or enemy_target.hp <= 0
                        or not _enemy_target_in_range(enemy, enemy_target)
                    ):
                        enemy.pending_target = None
                        continue
                    if time_s + 1e-6 < enemy.pending_strike_at:
                        continue
                    strike_enemy(enemy, enemy_target, time_s)
                    enemy.pending_target = None
                    enemy.next_attack = time_s + frame_seconds(enemy.interval)
                    continue
                if time_s + 1e-6 < enemy.next_attack:
                    continue
                enemy_target = _enemy_target(enemy, operators)
                if enemy_target is None:
                    continue
                if enemy.spec.attack_windup > 0:
                    enemy.pending_target = enemy_target
                    enemy.pending_strike_at = time_s + enemy.spec.attack_windup
                    continue
                strike_enemy(enemy, enemy_target, time_s)
                enemy.next_attack = time_s + frame_seconds(enemy.interval)

            for operator in list(operators):
                if operator.hp <= 0:
                    continue
                if operator.self_damage_per_sec > 0:
                    operator.hp -= operator.self_damage_per_sec * dt
                    if operator.hp <= 1e-9:
                        remove_operator(operator)

            for enemy in list(enemies):
                if enemy.spawn_at > time_s + 1e-9:
                    continue
                if enemy.blocked_by is not None or enemy.pending_target is not None:
                    continue
                if _enemy_disabled(enemy, time_s):
                    continue
                if time_s + 1e-9 < enemy.bind_until:
                    continue
                if (
                    enemy.spec.apply_way != "MELEE"
                    and enemy.spec.range_radius > 0
                    and _enemy_target(enemy, operators) is not None
                ):
                    continue
                enemy.progress += enemy.speed * _enemy_move_multiplier(enemy, time_s) * dt
                path_end = len(enemy.spec.path) - 1
                if enemy.progress >= path_end - 1e-9:
                    enemies.remove(enemy)
                    count, damage_sum = leaks.get(enemy.spec.enemy_id, (0, 0))
                    leaks[enemy.spec.enemy_id] = (
                        count + 1,
                        damage_sum + enemy.spec.leak_damage,
                    )
                    life = max(0, life - enemy.spec.leak_damage)
                    bus.emit("leak", enemy=enemy, life_lost=enemy.spec.leak_damage)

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
            surviving_enemies=len(enemies),
            damage_by_type={key: round(value, 6) for key, value in sorted(damage_by_type.items())},
            applied_effects=applied_effects,
            warnings=warnings,
        )
