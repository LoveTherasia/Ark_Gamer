from __future__ import annotations

import pytest
from pydantic import ValidationError

from ark_gamer.decision.rules import validate_action
from ark_gamer.schemas.action import (
    BuyAction,
    DeployAction,
    EndPreparationAction,
    MoveAction,
    parse_action,
)
from ark_gamer.schemas.common import (
    BoardSpec,
    DeployableTiles,
    Direction,
    GridPosition,
    Phase,
)
from ark_gamer.schemas.state import GameState, PieceState


def test_action_discriminated_union() -> None:
    action = parse_action({"kind": "buy", "slot": 1})
    assert isinstance(action, BuyAction)
    assert action.slot == 1


def test_unknown_action_kind_rejected() -> None:
    with pytest.raises(ValidationError):
        parse_action({"kind": "teleport"})


def test_action_requires_identifier() -> None:
    with pytest.raises(ValidationError):
        DeployAction(position=GridPosition(row=9, col=2), direction=Direction.UP)


def test_board_spec_region() -> None:
    board = BoardSpec.from_inclusive_region(9, 12, 2, 10)
    assert board.rows == 4
    assert board.cols == 9
    assert board.contains(GridPosition(row=9, col=2))
    assert not board.contains(GridPosition(row=8, col=2))
    assert len(board.cells()) == 36


def test_duplicate_board_tile_rejected() -> None:
    piece = PieceState(
        uid=1,
        operator_id="op",
        position=GridPosition(row=9, col=2),
        direction=Direction.RIGHT,
    )
    with pytest.raises(ValidationError, match="occupy"):
        GameState(
            board=BoardSpec.from_inclusive_region(9, 12, 2, 10),
            board_pieces=[piece, piece.model_copy(update={"uid": 2})],
        )


def test_hand_piece_cannot_have_position() -> None:
    with pytest.raises(ValidationError, match="hand piece"):
        GameState(
            hand=[
                PieceState(
                    operator_id="op",
                    position=GridPosition(row=9, col=2),
                    direction=Direction.RIGHT,
                )
            ]
        )


def test_board_piece_needs_direction() -> None:
    with pytest.raises(ValidationError, match="position and direction"):
        GameState(
            board=BoardSpec.from_inclusive_region(9, 12, 2, 10),
            board_pieces=[
                PieceState(
                    uid=1,
                    operator_id="op",
                    position=GridPosition(row=9, col=2),
                )
            ],
        )


def test_deployable_tiles_must_be_inside_board() -> None:
    with pytest.raises(ValidationError, match="deployable tile"):
        GameState(
            board=BoardSpec.from_inclusive_region(9, 12, 2, 10),
            deployable=DeployableTiles(melee=[GridPosition(row=1, col=1)]),
        )


def test_end_preparation_only_in_preparation(sandbox_state: GameState) -> None:
    assert validate_action(sandbox_state, EndPreparationAction()) == []
    sandbox_state.phase = Phase.COMBAT
    assert validate_action(sandbox_state, EndPreparationAction())


def test_unknown_direction_is_not_playable(sandbox_state: GameState) -> None:
    action = MoveAction(
        operator_id="chess.example.defender",
        piece_uid=203,
        position=GridPosition(row=10, col=7),
        direction=Direction.UNKNOWN,
    )
    errors = validate_action(sandbox_state, action)
    assert any("朝向" in error for error in errors)
