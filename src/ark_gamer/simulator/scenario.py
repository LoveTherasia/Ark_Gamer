"""Deterministic battle scenario models.

This is the phase-1 core: lanes, spawns, blocking, targeting, basic attacks,
HP, and leaks. Operator skills, bonds, equipment, and enemy abilities are not
modeled yet and must be listed as limitations on every result.
"""

from __future__ import annotations

from pydantic import Field, model_validator

from ..schemas.base import SchemaModel
from ..schemas.common import GridPosition


def turn_offset(d_row: int, d_col: int, direction: str) -> tuple[int, int]:
    direction = direction.upper()
    if direction == "UP":
        return d_col, -d_row
    if direction == "LEFT":
        return -d_row, -d_col
    if direction == "DOWN":
        return -d_col, d_row
    return d_row, d_col


def unturn_offset(d_row: int, d_col: int, direction: str) -> tuple[int, int]:
    direction = direction.upper()
    if direction == "UP":
        return -d_col, d_row
    if direction == "LEFT":
        return -d_col, -d_row
    if direction == "DOWN":
        return d_col, -d_row
    return d_row, d_col


class SimOperator(SchemaModel):
    uid: int | None = Field(default=None, ge=0)
    operator_id: str = Field(min_length=1)
    name: str = ""
    hp: float = Field(gt=0)
    atk: float = Field(ge=0)
    defense: float = Field(default=0, ge=0)
    res: float = Field(default=0, ge=0, le=100)
    block: int = Field(default=0, ge=0)
    attack_interval: float = Field(default=1.0, gt=0)
    damage_type: str = "phys"
    position: GridPosition
    range_tiles: list[GridPosition] = Field(default_factory=list)
    range_offsets: list[tuple[int, int]] = Field(default_factory=list)
    direction: str = "RIGHT"

    @model_validator(mode="after")
    def _range_consistent(self) -> SimOperator:
        if self.range_offsets:
            object.__setattr__(
                self,
                "range_tiles",
                [
                    GridPosition(
                        row=self.position.row + turn_offset(d_row, d_col, self.direction)[0],
                        col=self.position.col + turn_offset(d_row, d_col, self.direction)[1],
                    )
                    for d_row, d_col in self.range_offsets
                ],
            )
        elif self.range_tiles:
            object.__setattr__(
                self,
                "range_offsets",
                [
                    unturn_offset(
                        tile.row - self.position.row,
                        tile.col - self.position.col,
                        self.direction,
                    )
                    for tile in self.range_tiles
                ],
            )
        else:
            object.__setattr__(self, "range_offsets", [(0, 0)])
            object.__setattr__(self, "range_tiles", [self.position])
        return self


class SimEnemy(SchemaModel):
    enemy_id: str = Field(min_length=1)
    name: str = ""
    hp: float = Field(gt=0)
    atk: float = Field(default=0, ge=0)
    defense: float = Field(default=0, ge=0)
    res: float = Field(default=0, ge=0, le=100)
    speed: float = Field(default=1.0, ge=0)
    attack_interval: float = Field(default=1.5, gt=0)
    damage_type: str = "phys"
    flying: bool = False
    spawn_at_s: float = Field(default=0, ge=0)
    spawn_interval_s: float = Field(default=0.5, ge=0)
    count: int = Field(default=1, ge=1)
    leak_damage: int = Field(default=1, ge=0)
    path: list[GridPosition] = Field(min_length=2)

    @model_validator(mode="after")
    def _path_is_contiguous(self) -> SimEnemy:
        for previous, current in zip(self.path, self.path[1:], strict=False):
            if abs(previous.row - current.row) + abs(previous.col - current.col) != 1:
                raise ValueError("enemy path tiles must be orthogonally contiguous")
        return self


class SimScenario(SchemaModel):
    scenario_id: str = Field(min_length=1)
    life: int = Field(default=1, ge=1)
    max_time_s: float = Field(default=60.0, gt=0)
    tick_s: float = Field(default=0.1, gt=0)
    operators: list[SimOperator] = Field(default_factory=list)
    enemies: list[SimEnemy] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_operator_tiles(self) -> SimScenario:
        tiles = [operator.position.key() for operator in self.operators]
        if len(tiles) != len(set(tiles)):
            raise ValueError("operators cannot share a tile")
        return self
