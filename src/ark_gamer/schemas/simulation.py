"""Simulation request/result contracts and calibration records."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from ..version import SCHEMA_VERSION
from .base import SchemaModel


class Fidelity(StrEnum):
    PLACEHOLDER = "placeholder"
    BASELINE = "baseline"
    CALIBRATED = "calibrated"
    REFERENCE = "reference"


class SimulationOutcome(StrEnum):
    WIN = "win"
    PARTIAL = "partial"
    FAIL = "fail"
    UNKNOWN = "unknown"


class KillEvent(SchemaModel):
    enemy_id: str
    count: int = Field(default=1, ge=1)
    at_second: float | None = Field(default=None, ge=0)


class LeakEvent(SchemaModel):
    enemy_id: str
    count: int = Field(default=1, ge=1)
    hp_lost: int = Field(default=0, ge=0)
    at_second: float | None = Field(default=None, ge=0)


class TokenStats(SchemaModel):
    token_id: str
    name: str = ""
    deployed: int = Field(default=0, ge=0)
    kills: int = Field(default=0, ge=0)
    damage: float = Field(default=0.0, ge=0)
    healing: float = Field(default=0.0, ge=0)


class UnitStats(SchemaModel):
    unit_id: str
    name: str = ""
    side: str = "operator"
    damage: float = Field(default=0.0, ge=0)
    kills: int = Field(default=0, ge=0)
    healing: float = Field(default=0.0, ge=0)
    damage_taken: float = Field(default=0.0, ge=0)
    attacks: int = Field(default=0, ge=0)


class SimulationResult(SchemaModel):
    schema_version: str = SCHEMA_VERSION
    simulator_version: str
    fidelity: Fidelity
    outcome: SimulationOutcome = SimulationOutcome.UNKNOWN
    seed: int = 0
    kills: list[KillEvent] = Field(default_factory=list)
    leaks: list[LeakEvent] = Field(default_factory=list)
    hp_lost: int = Field(default=0, ge=0)
    dp_final: float = Field(default=0.0, ge=0)
    dp_spent: float = Field(default=0.0, ge=0)
    dp_refunded: float = Field(default=0.0, ge=0)
    surviving_enemies: int = Field(default=0, ge=0)
    damage_by_type: dict[str, float] = Field(default_factory=dict)
    token_stats: list[TokenStats] = Field(default_factory=list)
    unit_stats: list[UnitStats] = Field(default_factory=list)
    events: list[str] = Field(default_factory=list)
    boss_damage: float = Field(default=0.0, ge=0)
    coins: int = Field(default=0, ge=0)
    layers: int = Field(default=0, ge=0)
    applied_effects: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class CalibrationRecord(SchemaModel):
    scenario_id: str = Field(min_length=1)
    simulator_version: str
    predicted: SimulationResult
    observed_hp_lost: int = Field(ge=0)
    observed_leaks: int = Field(ge=0)
    observed_kills: int = Field(default=0, ge=0)
    notes: list[str] = Field(default_factory=list)

    @property
    def hp_lost_delta(self) -> int:
        return self.predicted.hp_lost - self.observed_hp_lost

    @property
    def leak_delta(self) -> int:
        predicted = sum(event.count for event in self.predicted.leaks)
        return predicted - self.observed_leaks
