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

from dataclasses import dataclass, field

from ..schemas.simulation import (
    Fidelity,
    KillEvent,
    LeakEvent,
    SimulationOutcome,
    SimulationResult,
)
from .scenario import SimEffect, SimEnemy, SimOperator, SimScenario, SimSkill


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
    skill: SimSkill | None
    next_attack: float = 0.0
    skill_until: float = -1.0
    burst_pending: bool = False
    self_damage_per_sec: float = 0.0
    sp_recovery: float = 0.0
    sp_gain_on_damage: float = 0.0
    bonus_initial_sp: float = 0.0
    damage_mult: float = 1.0
    applied: list[str] = field(default_factory=list)
    blocked: list[_EnemyState] = field(default_factory=list)


@dataclass
class _EnemyState:
    spec: SimEnemy
    spawn_at: float
    hp: float
    progress: float = 0.0
    next_attack: float = 0.0
    blocked_by: _OperatorState | None = None


def _damage(attack: float, defense: float, res: float, damage_type: str) -> float:
    if attack <= 0:
        return 0.0
    if damage_type == "true":
        return attack
    if damage_type == "arts":
        return max(attack * (1.0 - res / 100.0), attack * 0.05)
    return max(attack - defense, attack * 0.05)


def _current_tile(enemy: _EnemyState):
    index = min(int(enemy.progress), len(enemy.spec.path) - 1)
    return enemy.spec.path[index]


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
    self_damage = 0.0
    sp_recovery = 0.0
    sp_gain = 0.0
    initial_sp = 0.0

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
    state.self_damage_per_sec += self_damage
    state.sp_recovery += sp_recovery
    state.sp_gain_on_damage += sp_gain
    state.bonus_initial_sp += initial_sp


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
        state.sp = min(state.sp, state.skill.sp_cost)
    state.hp = min(state.hp, state.max_hp)
    return state


def _skill_is_active(state: _OperatorState, time_s: float) -> bool:
    return state.skill is not None and (time_s + 1e-9 < state.skill_until or state.burst_pending)


def _try_activate_skill(state: _OperatorState, time_s: float, *, auto: bool) -> None:
    skill = state.skill
    if skill is None or not auto:
        return
    if _skill_is_active(state, time_s):
        return
    if skill.sp_cost <= 0 and skill.duration > 0 and time_s <= 1e-9:
        state.skill_until = time_s + skill.duration
        state.sp = 0.0
        state.applied.append(f"skill:{skill.name or skill.skill_id}")
        return
    if state.sp + 1e-9 < skill.sp_cost:
        return
    state.sp = 0.0
    if skill.duration > 0:
        state.skill_until = time_s + skill.duration
    else:
        state.burst_pending = True
    state.applied.append(f"skill:{skill.name or skill.skill_id}")


class DeterministicBattleSimulator:
    version = "0.2.0-effects"
    fidelity = Fidelity.BASELINE

    def simulate_scenario(
        self,
        scenario: SimScenario,
        *,
        seed: int = 0,
    ) -> SimulationResult:
        all_states = [_make_operator_state(spec) for spec in scenario.operators]
        operators = list(all_states)
        enemies: list[_EnemyState] = []
        for enemy_spec in scenario.enemies:
            for index in range(enemy_spec.count):
                enemies.append(
                    _EnemyState(
                        spec=enemy_spec,
                        spawn_at=enemy_spec.spawn_at_s + index * enemy_spec.spawn_interval_s,
                        hp=enemy_spec.hp,
                    )
                )

        kills: dict[str, int] = {}
        leaks: dict[str, tuple[int, int]] = {}
        damage_by_type: dict[str, float] = {}
        life = scenario.life
        warnings = [
            "phase-1 core: numeric talents/equipment/bonds and one selected skill "
            "are modeled; enemy abilities, stuns, map devices and animation timing "
            "are not"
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
            operator.sp += gain

        time_s = 0.0
        dt = scenario.tick_s
        while time_s <= scenario.max_time_s + 1e-9:
            for operator in list(operators):
                if operator.hp <= 0:
                    continue
                _try_activate_skill(
                    operator,
                    time_s,
                    auto=scenario.auto_cast_skills,
                )
                skill = operator.skill
                if (
                    skill is not None
                    and skill.sp_type == "INCREASE_WITH_TIME"
                    and not _skill_is_active(operator, time_s)
                ):
                    operator.sp += operator.sp_recovery * dt

            for enemy in list(enemies):
                if enemy.spawn_at > time_s + 1e-9:
                    continue
                if enemy.blocked_by is not None:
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
                if time_s + 1e-9 < operator.next_attack:
                    continue
                targets = [
                    enemy
                    for enemy in enemies
                    if enemy.spawn_at <= time_s + 1e-9
                    and any(
                        tile.key() == _current_tile(enemy).key()
                        for tile in operator.spec.range_tiles
                    )
                ]
                if not targets:
                    operator.next_attack += operator.interval
                    continue

                skill = operator.skill
                active = _skill_is_active(operator, time_s)
                max_targets = skill.max_targets if active and skill else 1
                attack = operator.atk * (1.0 + (skill.atk_pct if active and skill else 0.0))
                atk_scale = skill.atk_scale if active and skill else 1.0
                hit_times = skill.hit_times if active and skill else 1
                damage_type = (
                    skill.damage_type
                    if active and skill and skill.damage_type
                    else operator.spec.damage_type
                )
                selected = sorted(targets, key=lambda enemy: enemy.progress, reverse=True)[
                    :max_targets
                ]
                for target in selected:
                    for _ in range(hit_times):
                        if target not in enemies:
                            break
                        damage = _damage(
                            attack * atk_scale * operator.damage_mult,
                            target.spec.defense,
                            target.spec.res,
                            damage_type,
                        )
                        target.hp -= damage
                        damage_by_type[damage_type] = damage_by_type.get(damage_type, 0.0) + damage
                        if target.hp <= 1e-9:
                            kill(target)

                if not active and skill is not None and skill.sp_type == "INCREASE_WHEN_ATTACK":
                    operator.sp += 1.0
                if operator.burst_pending:
                    operator.burst_pending = False
                interval = operator.interval
                if active and skill is not None:
                    interval *= skill.attack_interval_mult
                operator.next_attack += max(0.05, interval)

            for enemy in list(enemies):
                if enemy.blocked_by is None:
                    continue
                blocker = enemy.blocked_by
                if time_s + 1e-9 < enemy.next_attack:
                    continue
                damage = _damage(
                    enemy.spec.atk,
                    blocker.defense,
                    blocker.res,
                    enemy.spec.damage_type,
                )
                blocker.hp -= damage
                enemy.next_attack += enemy.spec.attack_interval
                if damage > 0:
                    gain_sp_on_damage(blocker)
                if blocker.hp <= 1e-9:
                    remove_operator(blocker)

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
                if enemy.blocked_by is not None:
                    continue
                enemy.progress += enemy.spec.speed * dt
                path_end = len(enemy.spec.path) - 1
                if enemy.progress >= path_end - 1e-9:
                    enemies.remove(enemy)
                    count, damage_sum = leaks.get(enemy.spec.enemy_id, (0, 0))
                    leaks[enemy.spec.enemy_id] = (
                        count + 1,
                        damage_sum + enemy.spec.leak_damage,
                    )
                    life = max(0, life - enemy.spec.leak_damage)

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
        applied_effects = sorted({name for operator in all_states for name in operator.applied})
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
