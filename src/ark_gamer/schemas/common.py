"""Shared enums and small value objects."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field, model_validator

from .base import SchemaModel


class SourceKind(StrEnum):
    SANDBOX = "sandbox"
    PC = "pc"
    REPLAY = "replay"
    MANUAL = "manual"


class Phase(StrEnum):
    PREPARATION = "preparation"
    COMBAT = "combat"
    SETTLEMENT = "settlement"
    UNKNOWN = "unknown"


class Direction(StrEnum):
    UP = "up"
    RIGHT = "right"
    DOWN = "down"
    LEFT = "left"
    # Only state read from a degraded source should use this value. Actions must
    # always carry one of the four cardinal directions.
    UNKNOWN = "unknown"


PLAYABLE_DIRECTIONS: tuple[Direction, ...] = (
    Direction.UP,
    Direction.RIGHT,
    Direction.DOWN,
    Direction.LEFT,
)


class ActionType(StrEnum):
    BUY = "buy"
    SELL = "sell"
    REFRESH = "refresh"
    LEVEL_UP = "level_up"
    EQUIP = "equip"
    DEPLOY = "deploy"
    RETREAT = "retreat"
    MOVE = "move"
    END_PREPARATION = "end_preparation"


class GridPosition(SchemaModel):
    """A board coordinate in the game's global grid coordinates."""

    row: int = Field(ge=0, le=255)
    col: int = Field(ge=0, le=255)

    def key(self) -> str:
        return f"{self.row},{self.col}"


class BoardSpec(SchemaModel):
    """Board bounds, including the global row/column offset.

    Stronghold's default field region is rows 9..12 and columns 2..10, so a
    position is not necessarily relative to ``(0, 0)``. When dimensions are
    unknown, bounds checks are skipped and cell enumeration returns no cells.
    """

    rows: int | None = Field(default=None, ge=1, le=256)
    cols: int | None = Field(default=None, ge=1, le=256)
    row_offset: int = Field(default=0, ge=0, le=255)
    col_offset: int = Field(default=0, ge=0, le=255)

    @model_validator(mode="after")
    def _dimensions_are_all_or_nothing(self) -> BoardSpec:
        if (self.rows is None) != (self.cols is None):
            raise ValueError("rows and cols must be provided together")
        if (
            self.rows is not None
            and self.cols is not None
            and (self.row_offset + self.rows > 256 or self.col_offset + self.cols > 256)
        ):
            raise ValueError("board bounds exceed the supported 0..255 coordinate range")
        return self

    @classmethod
    def from_inclusive_region(
        cls,
        row_start: int,
        row_end: int,
        col_start: int,
        col_end: int,
    ) -> BoardSpec:
        """Build bounds from the inclusive ``r0,r1,c0,c1`` region format."""

        if row_end < row_start or col_end < col_start:
            raise ValueError("region end must not be smaller than region start")
        return cls(
            rows=row_end - row_start + 1,
            cols=col_end - col_start + 1,
            row_offset=row_start,
            col_offset=col_start,
        )

    @property
    def is_known(self) -> bool:
        return self.rows is not None and self.cols is not None

    def contains(self, position: GridPosition) -> bool:
        if not self.is_known:
            return True
        assert self.rows is not None and self.cols is not None
        return (
            self.row_offset <= position.row < self.row_offset + self.rows
            and self.col_offset <= position.col < self.col_offset + self.cols
        )

    def cells(self) -> list[GridPosition]:
        if not self.is_known:
            return []
        assert self.rows is not None and self.cols is not None
        return [
            GridPosition(row=row, col=col)
            for row in range(self.row_offset, self.row_offset + self.rows)
            for col in range(self.col_offset, self.col_offset + self.cols)
        ]


class StrategyState(SchemaModel):
    strategy_id: str = Field(min_length=1)
    name: str = ""
    tags: list[str] = Field(default_factory=list)
    description: str = ""


class DeployableTiles(SchemaModel):
    """Tiles the game accepts for a deployment on this seat's half.

    Melee operators may only use ``melee``; ranged operators may use both
    ``melee`` and ``ranged_only``. An unknown operator position falls back to
    the union, with a missing-field warning at the adapter layer.
    """

    melee: list[GridPosition] = Field(default_factory=list)
    ranged_only: list[GridPosition] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_tiles(self) -> DeployableTiles:
        for name, tiles in (("melee", self.melee), ("ranged_only", self.ranged_only)):
            keys = [tile.key() for tile in tiles]
            if len(keys) != len(set(keys)):
                raise ValueError(f"duplicate tiles in deployable.{name}")
        return self

    def all_tiles(self) -> list[GridPosition]:
        seen: set[str] = set()
        result: list[GridPosition] = []
        for tile in [*self.melee, *self.ranged_only]:
            if tile.key() in seen:
                continue
            seen.add(tile.key())
            result.append(tile)
        return result

    def allowed_for(self, position_type: str | None) -> list[GridPosition]:
        normalized = (position_type or "").strip().upper()
        if normalized in {"MELEE", "近战"}:
            return list(self.melee)
        return self.all_tiles()


class PlayerState(SchemaModel):
    player_id: str = ""
    name: str = ""
    seat: int | None = Field(default=None, ge=0)
    hp: int | None = Field(default=None, ge=0)
    level: int | None = Field(default=None, ge=1)
    board_count: int | None = Field(default=None, ge=0)
    ready: bool | None = None
    is_self: bool = False
    is_bot: bool = False
    online: bool | None = None
    main_bonds: list[str] = Field(default_factory=list)
