"""Minimal reward-weighted policy for sandbox training.

This is deliberately a small contextual bandit over action kinds, not a deep
policy. It proves the training data loop (state -> actions -> battle reward ->
policy update) before a larger model is introduced.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path

from pydantic import Field

from ..decision.candidates import ScoredAction
from ..schemas.base import SchemaModel


class ActionTypeBandit(SchemaModel):
    weights: dict[str, float] = Field(default_factory=dict)
    baseline: float = 0.0
    learning_rate: float = Field(default=0.2, gt=0, le=1)
    decay: float = Field(default=0.8, ge=0, lt=1)

    def adjusted(self, candidate: ScoredAction) -> ScoredAction:
        bonus = self.weights.get(candidate.action.kind, 0.0)
        return candidate.model_copy(update={"score": candidate.score + bonus})

    def rerank(self, candidates: Iterable[ScoredAction]) -> list[ScoredAction]:
        adjusted = [self.adjusted(candidate) for candidate in candidates]
        adjusted.sort(key=lambda candidate: (-candidate.score, candidate.action.kind))
        return adjusted

    def update(self, action_kind: str, reward: float) -> None:
        advantage = reward - self.baseline
        self.weights[action_kind] = (
            self.weights.get(action_kind, 0.0) + self.learning_rate * advantage
        )
        self.baseline = self.decay * self.baseline + (1 - self.decay) * reward

    def save(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @classmethod
    def load(cls, path: str | Path) -> ActionTypeBandit:
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))
