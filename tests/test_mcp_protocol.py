from __future__ import annotations

from ark_gamer.sandbox.mcp_protocol import (
    content_ready_payload,
    diy_bring_payload,
    missing_actions,
    room_create_payload,
    validate_room_create,
    version_content_cs,
)


def test_room_create_payload_carries_version() -> None:
    payload = room_create_payload(
        mode="solo",
        difficulty="NORMAL",
        version="act3autochess@V3_1",
        mode_id="mode_single_5",
        solo_unlimited=True,
    )
    assert payload["version"] == "act3autochess@V3_1"
    assert payload["modeId"] == "mode_single_5"
    assert payload["soloUnlimited"] is True
    assert validate_room_create(payload) == []


def test_room_create_payload_rejects_unknown_fields() -> None:
    assert validate_room_create({"mode": "solo", "difficulty": "NORMAL", "foo": "x"})


def test_version_content_checksum_and_ready_payload() -> None:
    welcome = {
        "versions": [
            {"id": "act3autochess@V3_1", "cs": "abc"},
            {"id": "act2autochess@V1_1", "cs": "def"},
        ]
    }
    cs = version_content_cs(welcome, "act3autochess@V3_1")
    assert cs == "abc"
    assert version_content_cs(welcome, "missing") is None
    assert content_ready_payload(cs or "") == {"cs": "abc", "ok": True}


def test_diy_bring_payload_and_missing_actions() -> None:
    assert diy_bring_payload() == {"slots": []}
    assert diy_bring_payload(["slot-a"]) == {"slots": ["slot-a"]}
    assert "g.diyBring" in missing_actions(["room.create"])
    assert (
        missing_actions(
            [
                "room.create",
                "room.contentReady",
                "room.ready",
                "room.start",
                "g.infoReady",
                "g.band",
                "g.diyBring",
                "g.ready",
            ]
        )
        == []
    )
