"""Screen-capture boundary for the PC adapter."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from ..errors import CaptureUnavailableError
from .geometry import ClientGeometry


@dataclass(frozen=True)
class CapturedFrame:
    width: int
    height: int
    bgra: bytes
    captured_at: datetime
    backend: str


class CaptureBackend(Protocol):
    def capture_client(self) -> CapturedFrame: ...


class NullCaptureBackend:
    def capture_client(self) -> CapturedFrame:
        raise CaptureUnavailableError("截图后端未实现；阶段 3 将接入 PrintWindow / DXGI / mss。")


class MssCaptureBackend:
    """Basic mss capture of the client rectangle.

    This captures whatever is visible on screen at that rectangle. It is useful
    for early ROI experiments, but it cannot capture an occluded window the way
    PrintWindow can.
    """

    def __init__(self, geometry: ClientGeometry) -> None:
        self.geometry = geometry

    def capture_client(self) -> CapturedFrame:
        try:
            import mss
        except ImportError as exc:
            raise CaptureUnavailableError(
                'mss 未安装；执行 `pip install -e ".[vision]"` 后重试'
            ) from exc

        monitor = {
            "left": self.geometry.client_left,
            "top": self.geometry.client_top,
            "width": self.geometry.width,
            "height": self.geometry.height,
        }
        with mss.mss() as screen:
            shot = screen.grab(monitor)
        return CapturedFrame(
            width=int(shot.width),
            height=int(shot.height),
            bgra=bytes(shot.bgra),
            captured_at=datetime.now(UTC),
            backend="mss",
        )


class PrintWindowCaptureBackend:
    """Reserved for a PrintWindow/DXGI implementation in phase 3."""

    def capture_client(self) -> CapturedFrame:
        raise CaptureUnavailableError("PrintWindow 截图后端尚未实现（阶段 3）")
