from __future__ import annotations

from ark_gamer.sandbox.mcp_protocol import room_create_payload, validate_room_create


def test_room_create_payload_carries_version() -> None:
    payload = room_create_payload(
        mode="solo",
        difficulty="NORMAL",
        version="act3autochess@V3_1",
    )
    assert payload["version"] == "act3autochess@V3_1"
    assert validate_room_create(payload) == []


def test_room_create_payload_rejects_unknown_fields() -> None:
    assert validate_room_create({"mode": "solo", "difficulty": "NORMAL", "modeId": "x"})
