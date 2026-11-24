"""stronghold-mcp protocol capabilities and 0.4.0 room payloads.

The bundled stronghold-mcp documents room.create fields ``mode``, ``difficulty``,
``test`` and ``train`` only; no ``version`` field.  The local Room model accepts
it, so a future MCP/server pair can pass it through without changing our side.
"""

from __future__ import annotations

from typing import Any

ROOM_CREATE_FIELDS = ("mode", "difficulty", "test", "train", "version")


def room_create_payload(
    *,
    mode: str = "solo",
    difficulty: str = "NORMAL",
    version: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"mode": mode, "difficulty": difficulty}
    if version:
        payload["version"] = version
    return payload


def validate_room_create(payload: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    if payload.get("mode") not in {"solo", "coop"}:
        problems.append("mode")
    if payload.get("difficulty") not in {"FUNNY", "NORMAL", "HARD", "ABYSS"}:
        problems.append("difficulty")
    for key in payload:
        if key not in ROOM_CREATE_FIELDS:
            problems.append(f"unknown:{key}")
    return problems
