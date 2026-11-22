"""PC-side read-only adapter building blocks.

Nothing in this package sends input to the game. Raw Input is only observed.
"""

from __future__ import annotations

from .capture import CaptureBackend, CapturedFrame, MssCaptureBackend, NullCaptureBackend
from .geometry import ClientGeometry, Rect
from .input import (
    HitTester,
    MouseButton,
    MouseClick,
    RawInputListener,
    SemanticEvent,
    UiRegion,
    translate_click,
)
from .sync import IncrementalStateTracker, SyncStatus
from .vision import (
    NullVisionAnchorer,
    OcrEngine,
    OcrResult,
    Roi,
    RoiMode,
    TemplateMatcher,
    VisionAnchorer,
    VisionAnchorResult,
)

__all__ = [
    "CaptureBackend",
    "CapturedFrame",
    "ClientGeometry",
    "HitTester",
    "IncrementalStateTracker",
    "MouseButton",
    "MouseClick",
    "MssCaptureBackend",
    "NullCaptureBackend",
    "NullVisionAnchorer",
    "OcrEngine",
    "OcrResult",
    "RawInputListener",
    "Rect",
    "Roi",
    "RoiMode",
    "SemanticEvent",
    "SyncStatus",
    "TemplateMatcher",
    "UiRegion",
    "VisionAnchorResult",
    "VisionAnchorer",
    "translate_click",
]
