"""Minimal Win32 helpers for client-area geometry.

These functions deliberately use ctypes rather than a global pywin32 import so
the rest of the package remains importable on non-Windows machines.
"""

from __future__ import annotations

import ctypes
import sys
from contextlib import suppress
from ctypes import wintypes

from ..errors import PcPlatformError
from .geometry import ClientGeometry


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class _POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


def _require_windows() -> None:
    if sys.platform != "win32":
        raise PcPlatformError("client geometry capture is only available on Windows")


def enable_per_monitor_dpi_awareness() -> None:
    """Best-effort DPI awareness setup for consistent physical coordinates."""

    _require_windows()
    try:
        # PROCESS_PER_MONITOR_DPI_AWARE
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        with suppress(AttributeError, OSError):
            ctypes.windll.user32.SetProcessDPIAware()


def get_client_geometry(hwnd: int, *, dpi_scale: float = 1.0) -> ClientGeometry:
    """Return the client area position and size for a window handle."""

    _require_windows()
    if not hwnd:
        raise PcPlatformError("a non-zero window handle is required")

    user32 = ctypes.windll.user32
    rect = _RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        raise OSError("GetClientRect failed")

    origin = _POINT(0, 0)
    if not user32.ClientToScreen(hwnd, ctypes.byref(origin)):
        raise OSError("ClientToScreen failed")

    return ClientGeometry(
        client_left=origin.x,
        client_top=origin.y,
        width=max(1, rect.right - rect.left),
        height=max(1, rect.bottom - rect.top),
        dpi_scale=dpi_scale,
    )
