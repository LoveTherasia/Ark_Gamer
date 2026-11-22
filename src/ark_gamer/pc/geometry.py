"""Coordinate types shared by capture, vision, and Raw Input.

Raw Input and screenshots must stay in one coordinate space. This module makes
the physical/logical conversion explicit instead of relying on implicit DPI
assumptions.
"""

from __future__ import annotations

from pydantic import Field, model_validator

from ..schemas.base import SchemaModel


class Rect(SchemaModel):
    left: float
    top: float
    width: float = Field(gt=0)
    height: float = Field(gt=0)

    @property
    def right(self) -> float:
        return self.left + self.width

    @property
    def bottom(self) -> float:
        return self.top + self.height

    def contains(self, x: float, y: float) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom

    def center(self) -> tuple[float, float]:
        return (self.left + self.width / 2, self.top + self.height / 2)


class ClientGeometry(SchemaModel):
    """The game's client area in physical screen pixels.

    ``dpi_scale`` is only used by the explicit logical-coordinate helpers. Raw
    Input and screenshots should normally be compared in physical pixels.
    """

    client_left: int
    client_top: int
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    dpi_scale: float = Field(default=1.0, gt=0)

    @model_validator(mode="after")
    def _sane_origin(self) -> ClientGeometry:
        if self.client_left < -100_000 or self.client_top < -100_000:
            raise ValueError("client origin is implausibly far off-screen")
        return self

    @property
    def client_rect(self) -> Rect:
        return Rect(
            left=float(self.client_left),
            top=float(self.client_top),
            width=float(self.width),
            height=float(self.height),
        )

    def screen_to_client(self, screen_x: float, screen_y: float) -> tuple[float, float]:
        """Convert physical screen pixels to physical client pixels."""

        return (screen_x - self.client_left, screen_y - self.client_top)

    def client_to_screen(self, client_x: float, client_y: float) -> tuple[float, float]:
        return (client_x + self.client_left, client_y + self.client_top)

    def screen_to_client_logical(self, screen_x: float, screen_y: float) -> tuple[float, float]:
        physical_x, physical_y = self.screen_to_client(screen_x, screen_y)
        return (physical_x / self.dpi_scale, physical_y / self.dpi_scale)

    def contains_screen_point(self, screen_x: float, screen_y: float) -> bool:
        return self.client_rect.contains(screen_x, screen_y)

    def contains_client_point(self, client_x: float, client_y: float) -> bool:
        return 0 <= client_x < self.width and 0 <= client_y < self.height
