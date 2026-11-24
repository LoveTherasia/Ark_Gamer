"""Trajectory records for sandbox training."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import Field

from ..schemas.base import SchemaModel


class TrainingStep(SchemaModel):
    episode: str
    round: int = Field(ge=0)
    state: dict[str, Any] = Field(default_factory=dict)
    action_kinds: list[str] = Field(default_factory=list)
    action_details: list[dict[str, Any]] = Field(default_factory=list)
    reward: float = 0.0
    life_before: int | None = None
    life_after: int | None = None
    battle: dict[str, Any] = Field(default_factory=dict)
    battle_id: str = ""
    match_seed: int | None = None


class TrajectoryWriter:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, step: TrainingStep) -> None:
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(step.model_dump_json() + "\n")


def read_steps(path: str | Path) -> list[TrainingStep]:
    source = Path(path)
    if not source.exists():
        return []
    steps: list[TrainingStep] = []
    for line in source.read_text(encoding="utf-8").splitlines():
        if line.strip():
            steps.append(TrainingStep.model_validate(json.loads(line)))
    return steps
