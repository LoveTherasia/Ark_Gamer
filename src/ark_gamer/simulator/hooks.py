"""A small synchronous hook bus for the deterministic battle core.

Content in the upstream engine plugs in through events (beforeAttack,
onDamaged, kill, tick, ...).  This module provides the Python counterpart:
callbacks receive one mutable ``HookEvent``; they may read/write its payload
or cancel the action.

The bus is deliberately independent of battle state.  The engine decides which
events to emit and which payload fields are authoritative.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

HookCallback = Callable[["HookEvent"], None]


@dataclass
class HookEvent:
    name: str
    payload: dict[str, Any] = field(default_factory=dict)
    cancelled: bool = False

    def cancel(self) -> None:
        self.cancelled = True

    def __getitem__(self, key: str) -> Any:
        return self.payload[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.payload[key] = value

    def get(self, key: str, default: Any = None) -> Any:
        return self.payload.get(key, default)


@dataclass(frozen=True)
class _Registration:
    order: int
    priority: int
    callback: HookCallback
    owner: object | None


class HookBus:
    """Priority-ordered hooks with explicit unsubscribe and owner cleanup."""

    def __init__(self) -> None:
        self._hooks: dict[str, list[_Registration]] = {}
        self._sequence = 0

    def on(
        self,
        name: str,
        callback: HookCallback,
        *,
        priority: int = 0,
        owner: object | None = None,
    ) -> Callable[[], None]:
        self._sequence += 1
        registration = _Registration(
            order=self._sequence,
            priority=priority,
            callback=callback,
            owner=owner,
        )
        self._hooks.setdefault(name, []).append(registration)
        self._hooks[name].sort(key=lambda item: (-item.priority, item.order))

        def unsubscribe() -> None:
            entries = self._hooks.get(name)
            if entries and registration in entries:
                entries.remove(registration)

        return unsubscribe

    def off_owner(self, owner: object) -> None:
        for name, entries in list(self._hooks.items()):
            self._hooks[name] = [entry for entry in entries if entry.owner is not owner]

    def clear(self) -> None:
        self._hooks.clear()

    def emit(self, name: str, **payload: Any) -> HookEvent:
        event = HookEvent(name=name, payload=payload)
        # Copy so a callback can unsubscribe/register without invalidating this
        # dispatch.  Priority order is already maintained on registration.
        for registration in list(self._hooks.get(name, ())):
            registration.callback(event)
            if event.cancelled:
                break
        return event
