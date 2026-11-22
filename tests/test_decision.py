from __future__ import annotations

from collections import Counter

from ark_gamer.decision.pipeline import DecisionPipeline
from ark_gamer.decision.rules import DecisionRules, validate_action
from ark_gamer.schemas.action import (
    BuyAction,
    DeployAction,
    LevelUpAction,
    RefreshAction,
)
from ark_gamer.schemas.common import BoardSpec, Direction, GridPosition, Phase
from ark_gamer.schemas.state import GameState


def test_pipeline_returns_legal_diverse_candidates(sandbox_state: GameState) -> None:
    result = DecisionPipeline().run(sandbox_state, limit=5)
    assert len(result.recommendations) == 5
    assert result.generated_count > 5
    assert result.features.next_wave_total_hp == 2250
    assert result.features.next_wave_max_atk == 70
    assert any("下一波 3 只" in note for note in result.notes)
    for candidate in result.recommendations:
        assert validate_action(sandbox_state, candidate.action) == []

    deploy_counts = Counter(
        candidate.action.operator_id
        for candidate in result.recommendations
        if isinstance(candidate.action, DeployAction)
    )
    assert all(count <= 2 for count in deploy_counts.values())


def test_deploy_candidates_use_game_deployable_tiles(sandbox_state: GameState) -> None:
    result = DecisionPipeline().run(sandbox_state, limit=50)
    deploys = [
        candidate.action
        for candidate in result.recommendations
        if isinstance(candidate.action, DeployAction)
    ]
    assert deploys
    pieces = {piece.uid: piece for piece in sandbox_state.all_pieces}
    for action in deploys:
        piece = pieces[action.piece_uid]
        allowed = {tile.key() for tile in sandbox_state.deployable.allowed_for(piece.position_type)}
        assert action.position.key() in allowed


def test_melee_cannot_deploy_on_ranged_only_tile(sandbox_state: GameState) -> None:
    action = DeployAction(
        operator_id="chess.example.guard",
        piece_uid=201,
        position=GridPosition(row=10, col=8),
        direction=Direction.RIGHT,
    )
    errors = validate_action(sandbox_state, action)
    assert any("可部署格" in error for error in errors)


def test_no_buy_or_refresh_without_gold(sandbox_state: GameState) -> None:
    state = sandbox_state.model_copy(deep=True)
    state.gold = 0
    result = DecisionPipeline().run(state)
    assert not any(isinstance(item.action, BuyAction) for item in result.recommendations)
    assert not any(isinstance(item.action, RefreshAction) for item in result.recommendations)


def test_buy_candidate_respects_shop_price(sandbox_state: GameState) -> None:
    state = sandbox_state.model_copy(deep=True)
    state.gold = 4
    result = DecisionPipeline().run(state, limit=20)
    buys = [item.action for item in result.recommendations if isinstance(item.action, BuyAction)]
    assert all(action.slot in {0, 1} for action in buys)
    assert any(action.slot == 1 for action in buys)


def test_occupied_tile_is_rejected(sandbox_state: GameState) -> None:
    action = DeployAction(
        operator_id="chess.example.guard",
        piece_uid=201,
        position=GridPosition(row=10, col=6),
        direction=Direction.RIGHT,
    )
    errors = validate_action(sandbox_state, action)
    assert any("占用" in error for error in errors)


def test_combat_phase_generates_nothing(sandbox_state: GameState) -> None:
    state = sandbox_state.model_copy(deep=True)
    state.phase = Phase.COMBAT
    result = DecisionPipeline().run(state)
    assert result.generated_count == 0
    assert result.recommendations == []


def test_unknown_board_skips_deploy(sandbox_state: GameState) -> None:
    state = sandbox_state.model_copy(deep=True)
    state.board = BoardSpec()
    result = DecisionPipeline().run(state)
    assert not any(isinstance(item.action, DeployAction) for item in result.recommendations)
    assert any("棋盘边界未知" in note for note in result.notes)


def test_level_up_requires_configured_cost(sandbox_state: GameState) -> None:
    state = sandbox_state.model_copy(deep=True)
    state.gold = 20
    state.level_up_cost = None
    default_result = DecisionPipeline().run(state, limit=20)
    assert not any(
        isinstance(item.action, LevelUpAction) for item in default_result.recommendations
    )

    state.level_up_cost = 8
    state_result = DecisionPipeline().run(state, limit=20)
    assert any(isinstance(item.action, LevelUpAction) for item in state_result.recommendations)

    state.level_up_cost = None
    configured = DecisionPipeline(DecisionRules(level_up_costs={5: 4})).run(state, limit=20)
    assert any(isinstance(item.action, LevelUpAction) for item in configured.recommendations)
