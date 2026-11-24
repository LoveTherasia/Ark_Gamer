"""Match snapshots, event drain and replay bundles."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .results import ReplayRecorder


@dataclass
class EventStream:
    events: list[dict[str, Any]] = field(default_factory=list)
    cursor: int = 0

    def emit(self, kind: str, **payload: Any) -> None:
        self.events.append({"seq": len(self.events), "kind": kind, **payload})

    def drain(self, since: int | None = None) -> list[dict[str, Any]]:
        start = self.cursor if since is None else max(0, since)
        self.cursor = len(self.events)
        return self.events[start:]


@dataclass
class ReplayBundle:
    replay_id: str
    seed: int
    version: str
    frames: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "replayId": self.replay_id,
            "seed": self.seed,
            "version": self.version,
            "frames": self.frames,
            "events": self.events,
        }


class MatchRecorder:
    def __init__(self, *, seed: int, version: str, every: int = 3) -> None:
        self.snapshots = ReplayRecorder(every=every)
        self.events = EventStream()
        self.seed = seed
        self.version = version

    def tick(self, match: Any) -> None:
        self.snapshots.record(match)

    def emit(self, kind: str, **payload: Any) -> None:
        self.events.emit(kind, **payload)

    def bundle(self, match: Any, replay_id: str | None = None) -> ReplayBundle:
        return ReplayBundle(
            replay_id=replay_id or f"replay-{self.seed}-{match.round}",
            seed=self.seed,
            version=self.version,
            frames=list(self.snapshots.frames),
            events=list(self.events.events),
        )
