"""Deterministic phase-1 battle engine.

Supported now: one or more lanes, timed spawns, ground blocking, target
selection, basic physical/arts/true attacks, operator HP, enemy HP, leaks and
life loss. Not modeled: operator skills/talents, bonds, equipment, enemy
abilities, flying paths, and map devices.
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
from .scenario import SimEnemy, SimOperator, SimScenario


@dataclass
class _OperatorState:
    spec: SimOperator
    hp: float
    next_attack: float = 0.0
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


class DeterministicBattleSimulator:
    version = "0.1.0-core"
    fidelity = Fidelity.BASELINE

    def simulate_scenario(
        self,
        scenario: SimScenario,
        *,
        seed: int = 0,
    ) -> SimulationResult:
        operators = [_OperatorState(spec=spec, hp=spec.hp) for spec in scenario.operators]
        enemies: list[_EnemyState] = []
        for enemy in scenario.enemies:
            for index in range(enemy.count):
                enemies.append(
                    _EnemyState(
                        spec=enemy,
                        spawn_at=enemy.spawn_at_s + index * enemy.spawn_interval_s,
                        hp=enemy.hp,
                    )
                )

        kills: dict[str, int] = {}
        leaks: dict[str, tuple[int, int]] = {}
        life = scenario.life
        warnings = [
            "phase-1 core: operator skills/talents, bonds, equipment, and enemy "
            "abilities are not modeled"
        ]

        def release(enemy: _EnemyState) -> None:
            blocker = enemy.blocked_by
            if blocker is not None and enemy in blocker.blocked:
                blocker.blocked.remove(enemy)
            enemy.blocked_by = None

        def kill(enemy: _EnemyState) -> None:
            release(enemy)
            enemies.remove(enemy)
            kills[enemy.spec.enemy_id] = kills.get(enemy.spec.enemy_id, 0) + 1

        time_s = 0.0
        dt = scenario.tick_s
        while time_s <= scenario.max_time_s + 1e-9:
            for enemy in list(enemies):
                if enemy.spawn_at > time_s + 1e-9:
                    continue
                if enemy.blocked_by is not None:
                    continue
                if enemy.spec.flying:
                    continue
                tile = _current_tile(enemy)
                for operator in operators:
                    if operator.hp <= 0 or operator.spec.block <= 0:
                        continue
                    if operator.spec.position.key() != tile.key():
                        continue
                    if len(operator.blocked) >= operator.spec.block:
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
                if targets:
                    target = max(targets, key=lambda enemy: enemy.progress)
                    damage = _damage(
                        operator.spec.atk,
                        target.spec.defense,
                        target.spec.res,
                        operator.spec.damage_type,
                    )
                    target.hp -= damage
                    if target.hp <= 1e-9:
                        kill(target)
                operator.next_attack += operator.spec.attack_interval

            for enemy in list(enemies):
                if enemy.blocked_by is None:
                    continue
                blocker = enemy.blocked_by
                if time_s + 1e-9 < enemy.next_attack:
                    continue
                damage = _damage(
                    enemy.spec.atk,
                    blocker.spec.defense,
                    blocker.spec.res,
                    enemy.spec.damage_type,
                )
                blocker.hp -= damage
                enemy.next_attack += enemy.spec.attack_interval
                if blocker.hp <= 1e-9:
                    warnings.append(
                        f"operator lost: {blocker.spec.name or blocker.spec.operator_id}"
                    )
                    for held in list(blocker.blocked):
                        held.blocked_by = None
                    blocker.blocked.clear()
                    operators.remove(blocker)

            for enemy in list(enemies):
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
        return SimulationResult(
            simulator_version=self.version,
            fidelity=self.fidelity,
            outcome=outcome,
            seed=seed,
            kills=kill_events,
            leaks=leak_events,
            hp_lost=hp_lost,
            surviving_enemies=len(enemies),
            warnings=warnings,
        )
