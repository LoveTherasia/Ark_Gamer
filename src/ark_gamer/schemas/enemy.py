"""Enemy definitions and the dynamic scaling contract.

The project intentionally does not bake one static HP number into a state
frame. Every simulation must have the context (difficulty, mode, player count,
custom multiplier) needed to compute effective stats.
"""

from __future__ import annotations

import math
from typing import Self

from pydantic import Field, model_validator

from ..version import SCHEMA_VERSION
from .base import SchemaModel


class StatMultipliers(SchemaModel):
    """Per-stat multiplier set; the product of all applicable sets is used."""

    hp: float = Field(default=1.0, ge=0)
    atk: float = Field(default=1.0, ge=0)
    defense: float = Field(default=1.0, ge=0)
    res: float = Field(default=1.0, ge=0)
    attack_interval: float = Field(default=1.0, ge=0)
    move_speed: float = Field(default=1.0, ge=0)

    def combined(self, *others: StatMultipliers) -> StatMultipliers:
        factors = (self, *others)
        return StatMultipliers(
            hp=math.prod(item.hp for item in factors),
            atk=math.prod(item.atk for item in factors),
            defense=math.prod(item.defense for item in factors),
            res=math.prod(item.res for item in factors),
            attack_interval=math.prod(item.attack_interval for item in factors),
            move_speed=math.prod(item.move_speed for item in factors),
        )

    def apply_custom_scalar(self, scalar: float) -> StatMultipliers:
        """Apply the user-facing custom multiplier to combat stats only."""

        if scalar < 0:
            raise ValueError("custom multiplier must be non-negative")
        return StatMultipliers(
            hp=self.hp * scalar,
            atk=self.atk * scalar,
            defense=self.defense * scalar,
            res=self.res * scalar,
            attack_interval=self.attack_interval,
            move_speed=self.move_speed,
        )


class StatOverrides(SchemaModel):
    """Absolute overrides for one enemy, applied after multipliers."""

    hp: float | None = Field(default=None, gt=0)
    atk: float | None = Field(default=None, ge=0)
    defense: float | None = Field(default=None, ge=0)
    res: float | None = Field(default=None, ge=0, le=100)
    attack_interval: float | None = Field(default=None, gt=0)
    move_speed: float | None = Field(default=None, ge=0)


class EnemyBaseStats(SchemaModel):
    hp: float = Field(gt=0)
    atk: float = Field(default=0, ge=0)
    defense: float = Field(default=0, ge=0)
    res: float = Field(default=0, ge=0, le=100)
    attack_interval: float = Field(default=1.0, gt=0)
    move_speed: float = Field(default=1.0, ge=0)
    block: int = Field(default=1, ge=0)
    weight: int = Field(default=0, ge=0)
    tags: list[str] = Field(default_factory=list)


class EnemyDefinition(SchemaModel):
    enemy_id: str = Field(min_length=1)
    name: str = ""
    base: EnemyBaseStats
    tags: list[str] = Field(default_factory=list)
    notes: str = ""


class ScalingProfile(SchemaModel):
    """Named multiplier tables plus per-enemy absolute overrides."""

    profile_id: str = Field(min_length=1)
    data_version: str = "unknown"
    difficulty: dict[str, StatMultipliers] = Field(
        default_factory=lambda: {"normal": StatMultipliers()}
    )
    mode: dict[str, StatMultipliers] = Field(
        default_factory=lambda: {"standard": StatMultipliers()}
    )
    players: dict[int, StatMultipliers] = Field(default_factory=lambda: {1: StatMultipliers()})
    rounds: dict[int, StatMultipliers] = Field(default_factory=dict)
    custom: StatMultipliers = Field(default_factory=StatMultipliers)
    overrides: dict[str, StatOverrides] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_player_keys(self) -> Self:
        if any(players < 1 for players in self.players):
            raise ValueError("player-count scaling keys must be >= 1")
        if any(round_number < 1 for round_number in self.rounds):
            raise ValueError("round scaling keys must be >= 1")
        return self


class EnemyContext(SchemaModel):
    difficulty: str = "normal"
    mode: str = "standard"
    players: int = Field(default=1, ge=1)
    round: int | None = Field(default=None, ge=1)
    custom_multiplier: float = Field(default=1.0, ge=0)


class EffectiveEnemyStats(SchemaModel):
    enemy_id: str
    name: str = ""
    hp: float
    atk: float
    defense: float
    res: float
    attack_interval: float
    move_speed: float
    block: int
    weight: int
    tags: list[str] = Field(default_factory=list)
    multipliers: StatMultipliers
    overrides_applied: list[str] = Field(default_factory=list)
    context: EnemyContext
    profile_id: str
    data_version: str = "unknown"
    notes: list[str] = Field(default_factory=list)


class EnemyCatalog(SchemaModel):
    schema_version: str = SCHEMA_VERSION
    data_version: str = "unknown"
    profile: ScalingProfile
    enemies: list[EnemyDefinition] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_enemy_ids(self) -> Self:
        ids = [enemy.enemy_id for enemy in self.enemies]
        if len(ids) != len(set(ids)):
            raise ValueError("enemy ids must be unique within a catalog")
        return self

    def get_enemy(self, enemy_id: str) -> EnemyDefinition:
        for enemy in self.enemies:
            if enemy.enemy_id == enemy_id:
                return enemy
        known = ", ".join(enemy.enemy_id for enemy in self.enemies)
        raise KeyError(f"unknown enemy {enemy_id!r}; known: {known}")
