"""Incremental state synchronization boundary for the PC adapter.

Phase 3 will add event reducers (buy/sell/deploy/...) that apply a semantic
click to the anchored state. Until those reducers are calibrated, every
unexplained click moves the tracker to ``STALE`` and demands a fresh visual
anchor. This is safer than silently drifting away from the real game state.
"""

from __future__ import annotations

from enum import StrEnum

from ..schemas.state import GameState
from .input import SemanticEvent


class SyncStatus(StrEnum):
    ANCHORED = "anchored"
    TRACKING = "tracking"
    STALE = "stale"


class IncrementalStateTracker:
    def __init__(self, state: GameState, *, max_unexplained_events: int = 1) -> None:
        if max_unexplained_events < 1:
            raise ValueError("max_unexplained_events must be >= 1")
        self._state = state
        self._max_unexplained = max_unexplained_events
        self._unexplained = 0
        self._status = SyncStatus.ANCHORED

    @property
    def state(self) -> GameState:
        return self._state

    @property
    def status(self) -> SyncStatus:
        return self._status

    @property
    def unexplained_events(self) -> int:
        return self._unexplained

    @property
    def requires_reanchor(self) -> bool:
        return self._status is SyncStatus.STALE

    def reanchor(self, state: GameState) -> None:
        self._state = state
        self._unexplained = 0
        self._status = SyncStatus.ANCHORED

    def note_event(self, event: SemanticEvent | None, *, explained: bool = False) -> None:
        if explained:
            self._status = SyncStatus.TRACKING
            return
        self._unexplained += 1
        if self._unexplained >= self._max_unexplained:
            self._status = SyncStatus.STALE

    def mark_stale(self) -> None:
        self._status = SyncStatus.STALE

    def reset_counter(self) -> None:
        self._unexplained = 0
        if self._status is SyncStatus.STALE:
            self._status = SyncStatus.TRACKING
