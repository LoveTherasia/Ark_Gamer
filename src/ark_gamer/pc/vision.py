"""Vision-anchor contracts for absolute state reads.

Phase 3 will fill in template matching and OCR. This module fixes the boundary
so the sync layer never depends on a particular OCR engine.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Protocol

from pydantic import Field

from ..errors import VisionUnavailableError
from ..schemas.base import SchemaModel
from .capture import CapturedFrame
from .geometry import Rect


class RoiMode(StrEnum):
    TEMPLATE = "template"
    OCR = "ocr"
    COLOR = "color"


class Roi(SchemaModel):
    roi_id: str = Field(min_length=1)
    rect: Rect
    mode: RoiMode = RoiMode.TEMPLATE
    config: dict[str, Any] = Field(default_factory=dict)


class TemplateMatch(SchemaModel):
    template_id: str
    score: float = Field(ge=0.0, le=1.0)
    rect: Rect


class OcrResult(SchemaModel):
    text: str
    confidence: float = Field(ge=0.0, le=1.0)
    rect: Rect


class VisionAnchorResult(SchemaModel):
    fields: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    unknown_rois: list[str] = Field(default_factory=list)


class TemplateMatcher(Protocol):
    def match(self, frame: CapturedFrame, template_id: str, rect: Rect) -> list[TemplateMatch]: ...


class OcrEngine(Protocol):
    def read(self, frame: CapturedFrame, rect: Rect) -> OcrResult: ...


class VisionAnchorer(Protocol):
    def anchor(self, frame: CapturedFrame) -> VisionAnchorResult: ...


class NullVisionAnchorer:
    def anchor(self, frame: CapturedFrame) -> VisionAnchorResult:
        raise VisionUnavailableError("视觉锚定尚未实现（阶段 3）；需要先完成 ROI 管理与截图校准。")
