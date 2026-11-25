"""stronghold-mcp protocol capabilities and 0.4.0 room payloads.

The bundled stronghold-mcp documents room.create fields ``mode``, ``difficulty``,
``test`` and ``train`` only; no ``version`` field.  The 0.4.0 server accepts it,
so the payload helper carries it through.  The bridge also needs two actions a
plain lobby flow never sends: ``room.contentReady`` (0.4.0 version rooms wait
for the version's content checksum before ready) and ``g.diyBring`` (the
CUSTOM_CHECK / 选择自编 step).  They are declared here so a bridge can expose
them.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

ROOM_CREATE_FIELDS = (
    "mode",
    "difficulty",
    "test",
    "train",
    "version",
    "modeId",
    "soloUnlimited",
)

#: Actions a complete 0.4.0 solo room flow needs, in order.
ROOM_FLOW_ACTIONS = (
    "room.create",
    "room.contentReady",
    "room.ready",
    "room.start",
    "g.infoReady",
    "g.band",
    "g.diyBring",
    "g.ready",
)


def room_create_payload(
    *,
    mode: str = "solo",
    difficulty: str = "NORMAL",
    version: str | None = None,
    mode_id: str | None = None,
    solo_unlimited: bool = False,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"mode": mode, "difficulty": difficulty}
    if version:
        payload["version"] = version
    if mode_id:
        payload["modeId"] = mode_id
    if solo_unlimited:
        payload["soloUnlimited"] = True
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


def version_content_cs(welcome: dict[str, Any], version_id: str) -> str | None:
    """The content checksum a version room waits for in ``room.contentReady``."""

    for row in welcome.get("versions") or []:
        if isinstance(row, dict) and row.get("id") == version_id:
            cs = row.get("cs")
            return str(cs) if isinstance(cs, str) and cs else None
    return None


def content_ready_payload(cs: str, *, ok: bool = True) -> dict[str, Any]:
    return {"cs": cs, "ok": ok}


def diy_bring_payload(slots: Iterable[str] = ()) -> dict[str, Any]:
    """CUSTOM_CHECK confirmation; an empty list is 禁用自选."""

    return {"slots": [str(slot) for slot in slots]}


def missing_actions(available: Iterable[str]) -> list[str]:
    """Flow actions a bridge must declare; useful for a clear diagnostics message."""

    known = set(available)
    return [action for action in ROOM_FLOW_ACTIONS if action not in known]
