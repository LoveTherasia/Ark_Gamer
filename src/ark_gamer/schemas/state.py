"""Unified state frame shared by the sandbox, simulator, and PC adapter."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import Field, model_validator

from ..version import SCHEMA_VERSION
from .base import SchemaModel
from .common import (
    BoardSpec,
    DeployableTiles,
    Direction,
    GridPosition,
    Phase,
    PlayerState,
    SourceKind,
    StrategyState,
)


class PieceState(SchemaModel):
    """An owned operator, either in hand or deployed on the board."""

    uid: int | None = Field(default=None, ge=0)
    slot: int | None = Field(default=None, ge=0)
    kind: str = "chess"
    operator_id: str = Field(min_length=1)
    name: str = ""
    cost: int = Field(default=0, ge=0)
    rarity: int | None = Field(default=None, ge=0, le=6)
    elite: int = Field(default=0, ge=0, le=2)
    golden: bool = False
    position_type: str | None = None
    tags: list[str] = Field(default_factory=list)
    equipment_ids: list[str] = Field(default_factory=list)

    position: GridPosition | None = None
    direction: Direction | None = None

    @property
    def is_deployed(self) -> bool:
        return self.position is not None


class ShopOffer(SchemaModel):
    slot: int = Field(ge=0)
    kind: str = "chess"
    operator_id: str = Field(min_length=1)
    name: str = ""
    cost: int = Field(ge=0)
    rarity: int | None = Field(default=None, ge=0, le=6)
    tags: list[str] = Field(default_factory=list)
    available: bool = True


class BondState(SchemaModel):
    bond_id: str = Field(min_length=1)
    name: str = ""
    layers: int = Field(default=0, ge=0)
    count: int | None = Field(default=None, ge=0)
    active: bool | None = None
    thresholds: list[int] = Field(default_factory=list)
    disabled: bool = False
    tags: list[str] = Field(default_factory=list)


class EquipmentState(SchemaModel):
    item_uid: int | None = Field(default=None, ge=0)
    equipment_id: str = Field(min_length=1)
    name: str = ""
    holder_uid: int | None = Field(default=None, ge=0)
    holder_operator_id: str | None = None
    tags: list[str] = Field(default_factory=list)
    description: str = ""


class WaveEnemy(SchemaModel):
    enemy_id: str = Field(min_length=1)
    name: str = ""
    count: int = Field(default=1, ge=1)
    spawn_at_s: float | None = Field(default=None, ge=0)
    elite: bool = False
    flying: bool = False
    is_boss: bool = False
    bounty: bool = False
    path_id: str | None = None

    base_hp: float | None = Field(default=None, ge=0)
    base_atk: float | None = Field(default=None, ge=0)
    effective_hp: float | None = Field(default=None, ge=0)
    effective_atk: float | None = Field(default=None, ge=0)
    defense: float | None = Field(default=None, ge=0)
    res: float | None = Field(default=None, ge=0, le=100)
    motion: str | None = None
    block: int | None = Field(default=None, ge=0)
    boss_lp: int | None = Field(default=None, ge=0)
    gate: str | None = None


class WaveSpec(SchemaModel):
    wave: int = Field(default=0, ge=0)
    enemies: list[WaveEnemy] = Field(default_factory=list)
    notes: str = ""


class GameState(SchemaModel):
    """One decision-time view of a match.

    The frame deliberately carries both absolute values (gold, shop, bonds) and
    enough provenance (source, version, missing fields, confidence) to tell a
    complete sandbox frame from a degraded PC frame.
    """

    schema_version: str = SCHEMA_VERSION
    data_version: str = "unknown"
    room_id: str = ""
    room_version: str = ""
    mode_id: str = ""
    battle_id: str = ""
    match_seed: int | None = Field(default=None, ge=0)
    source: SourceKind = SourceKind.MANUAL

    phase: Phase = Phase.PREPARATION
    round: int = Field(default=0, ge=0)
    seconds_left: float | None = Field(default=None, ge=0)

    gold: int = Field(default=0, ge=0)
    level: int = Field(default=1, ge=1)
    life: int | None = Field(default=None, ge=0)
    max_life: int | None = Field(default=None, ge=0)
    deploy_count: int | None = Field(default=None, ge=0)
    deploy_limit: int | None = Field(default=None, ge=0)
    refresh_cost: int | None = Field(default=None, ge=0)
    level_up_cost: int | None = Field(default=None, ge=0)
    max_level: int | None = Field(default=None, ge=1)
    free_refreshes: int | None = Field(default=None, ge=0)
    can_ready: bool | None = None
    hand_free: int | None = Field(default=None, ge=0)

    board: BoardSpec = Field(default_factory=BoardSpec)
    deployable: DeployableTiles = Field(default_factory=DeployableTiles)
    shop: list[ShopOffer] = Field(default_factory=list)
    hand: list[PieceState] = Field(default_factory=list)
    board_pieces: list[PieceState] = Field(default_factory=list)
    bonds: list[BondState] = Field(default_factory=list)
    equipment: list[EquipmentState] = Field(default_factory=list)
    strategy: StrategyState | None = None
    players: list[PlayerState] = Field(default_factory=list)

    waves: list[WaveSpec] = Field(default_factory=list)
    current_wave: int = Field(default=0, ge=0)

    observed_at: datetime | None = None
    revision: int | None = Field(default=None, ge=0)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    missing_fields: list[str] = Field(default_factory=list)

    # Kept for debugging adapters. Raw frames may contain credentials or other
    # sensitive data, so adapters must opt in before populating this field.
    raw: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_consistency(self) -> GameState:
        if self.life is not None and self.max_life is not None and self.life > self.max_life:
            raise ValueError("life cannot exceed max_life")

        board_tiles: set[str] = set()
        for piece in self.board_pieces:
            if piece.position is None or piece.direction is None:
                raise ValueError(
                    f"board piece {piece.operator_id!r} needs both position and direction"
                )
            tile = piece.position.key()
            if tile in board_tiles:
                raise ValueError(f"multiple board pieces occupy tile {tile}")
            if not self.board.contains(piece.position):
                raise ValueError(
                    f"board piece {piece.operator_id!r} is outside board bounds: {tile}"
                )
            board_tiles.add(tile)

        for piece in self.hand:
            if piece.position is not None or piece.direction is not None:
                raise ValueError(
                    f"hand piece {piece.operator_id!r} must not carry a board position"
                )

        for tile in self.deployable.all_tiles():
            if not self.board.contains(tile):
                raise ValueError(f"deployable tile {tile.key()} is outside board bounds")

        uids = [piece.uid for piece in self.all_pieces if piece.uid is not None]
        if len(uids) != len(set(uids)):
            raise ValueError("piece uids must be unique across hand and board")

        shop_slots = [offer.slot for offer in self.shop if offer.available]
        if len(shop_slots) != len(set(shop_slots)):
            raise ValueError("shop slots must be unique")
        return self

    @property
    def all_pieces(self) -> list[PieceState]:
        return [*self.hand, *self.board_pieces]

    @property
    def active_bonds(self) -> list[BondState]:
        return [
            bond
            for bond in self.bonds
            if not bond.disabled and (bond.active if bond.active is not None else bond.layers > 0)
        ]

    @property
    def occupied_tiles(self) -> set[str]:
        return {piece.position.key() for piece in self.board_pieces if piece.position is not None}

    @property
    def has_known_board(self) -> bool:
        return self.board.is_known

    @property
    def next_wave(self) -> WaveSpec | None:
        if not self.waves:
            return None
        if 0 <= self.current_wave < len(self.waves):
            return self.waves[self.current_wave]
        return self.waves[0]

    def find_pieces(self, operator_id: str, uid: int | None = None) -> list[PieceState]:
        """Find pieces by uid when present, otherwise by operator id."""

        candidates = self.all_pieces
        if uid is not None:
            return [piece for piece in candidates if piece.uid == uid]
        return [piece for piece in candidates if piece.operator_id == operator_id]

    def find_shop_offers(self, operator_id: str) -> list[ShopOffer]:
        return [offer for offer in self.shop if offer.operator_id == operator_id]
