from __future__ import annotations

import pytest
from pydantic import ValidationError

from ark_gamer.pc.geometry import ClientGeometry, Rect
from ark_gamer.pc.input import (
    HitTester,
    MouseButton,
    MouseClick,
    UiRegion,
    translate_click,
)
from ark_gamer.pc.sync import IncrementalStateTracker, SyncStatus
from ark_gamer.schemas.state import GameState


def test_rect_edges_and_validation() -> None:
    rect = Rect(left=10, top=20, width=100, height=50)
    assert rect.contains(10, 20)
    assert rect.contains(109.9, 69.9)
    assert not rect.contains(110, 20)
    assert rect.center() == (60, 45)
    with pytest.raises(ValidationError):
        Rect(left=0, top=0, width=0, height=10)


def test_screen_to_client_physical_and_logical() -> None:
    geometry = ClientGeometry(
        client_left=100,
        client_top=50,
        width=800,
        height=600,
        dpi_scale=2.0,
    )
    assert geometry.screen_to_client(150, 80) == (50, 30)
    assert geometry.screen_to_client_logical(150, 80) == (25, 15)
    assert geometry.contains_screen_point(150, 80)
    assert not geometry.contains_screen_point(99, 80)


def test_hit_tester_topmost_and_translation() -> None:
    background = UiRegion(
        region_id="bg",
        rect=Rect(left=0, top=0, width=100, height=100),
        semantic="background",
    )
    button = UiRegion(
        region_id="buy",
        rect=Rect(left=20, top=20, width=20, height=20),
        semantic="buy_operator",
        payload={"slot": 1},
    )
    tester = HitTester([background, button])
    assert tester.hit(5, 5).region_id == "bg"  # type: ignore[union-attr]
    assert tester.hit(25, 25).region_id == "buy"  # type: ignore[union-attr]

    geometry = ClientGeometry(client_left=100, client_top=50, width=800, height=600)
    click = MouseClick(screen_x=125, screen_y=75, button=MouseButton.LEFT, timestamp_ms=123)
    event = translate_click(click, geometry, tester)
    assert event is not None
    assert event.kind == "buy_operator"
    assert event.region_id == "buy"
    assert event.payload == {"slot": 1}
    assert event.timestamp_ms == 123


def test_click_outside_or_non_left_is_ignored() -> None:
    region = UiRegion(
        region_id="r",
        rect=Rect(left=0, top=0, width=10, height=10),
        semantic="x",
    )
    tester = HitTester([region])
    geometry = ClientGeometry(client_left=100, client_top=50, width=800, height=600)
    assert translate_click(MouseClick(screen_x=50, screen_y=50), geometry, tester) is None
    assert (
        translate_click(
            MouseClick(screen_x=105, screen_y=55, button=MouseButton.RIGHT),
            geometry,
            tester,
        )
        is None
    )


def test_tracker_requires_reanchor_after_unexplained_event(
    sandbox_state: GameState,
) -> None:
    tracker = IncrementalStateTracker(sandbox_state)
    assert tracker.status is SyncStatus.ANCHORED
    assert not tracker.requires_reanchor

    tracker.note_event(None)
    assert tracker.status is SyncStatus.STALE
    assert tracker.requires_reanchor

    tracker.reanchor(sandbox_state)
    assert tracker.status is SyncStatus.ANCHORED
    tracker.note_event(None, explained=True)
    assert tracker.status is SyncStatus.TRACKING
