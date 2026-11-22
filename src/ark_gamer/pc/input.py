"""Raw Input click tracking and coordinate-aware UI hit testing."""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum
from typing import Any, Protocol

from pydantic import Field

from ..schemas.base import SchemaModel
from .geometry import ClientGeometry, Rect


class UiRegion(SchemaModel):
    region_id: str = Field(min_length=1)
    rect: Rect
    semantic: str = Field(min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)


class HitTester:
    """Topmost-last hit testing over cached UI rectangles."""

    def __init__(self, regions: list[UiRegion] | None = None) -> None:
        self.regions = list(regions or [])

    def add(self, region: UiRegion) -> None:
        self.regions.append(region)

    def hit(self, client_x: float, client_y: float) -> UiRegion | None:
        for region in reversed(self.regions):
            if region.rect.contains(client_x, client_y):
                return region
        return None


class MouseButton(StrEnum):
    LEFT = "left"
    RIGHT = "right"
    MIDDLE = "middle"


class MouseClick(SchemaModel):
    screen_x: float
    screen_y: float
    button: MouseButton = MouseButton.LEFT
    timestamp_ms: int = 0


class SemanticEvent(SchemaModel):
    kind: str
    region_id: str
    client_x: float
    client_y: float
    payload: dict[str, Any] = Field(default_factory=dict)
    timestamp_ms: int = 0


def translate_click(
    click: MouseClick,
    geometry: ClientGeometry,
    hit_tester: HitTester,
) -> SemanticEvent | None:
    """Translate one physical screen click into a semantic UI event.

    A click outside the client area or over an uncached rectangle returns
    ``None``; the caller should treat that as an unexplained event and
    re-anchor visually.
    """

    if click.button is not MouseButton.LEFT:
        return None
    if not geometry.contains_screen_point(click.screen_x, click.screen_y):
        return None
    client_x, client_y = geometry.screen_to_client(click.screen_x, click.screen_y)
    region = hit_tester.hit(client_x, client_y)
    if region is None:
        return None
    return SemanticEvent(
        kind=region.semantic,
        region_id=region.region_id,
        client_x=client_x,
        client_y=client_y,
        payload=dict(region.payload),
        timestamp_ms=click.timestamp_ms,
    )


class RawInputListener(Protocol):
    def start(self, callback: Callable[[MouseClick], None]) -> None: ...

    def stop(self) -> None: ...


class WindowsRawInputListener:
    """Reserved for the phase-3 Raw Input implementation."""

    def start(self, callback: Callable[[MouseClick], None]) -> None:
        raise NotImplementedError("Raw Input 监听属于阶段 3；当前只提供坐标转换与命中测试。")

    def stop(self) -> None:
        return None
