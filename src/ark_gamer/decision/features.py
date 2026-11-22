"""Decision-time features extracted from the unified state frame."""

from __future__ import annotations

from pydantic import Field

from ..schemas.base import SchemaModel
from ..schemas.common import Phase
from ..schemas.state import GameState


class DecisionFeatures(SchemaModel):
    phase: Phase
    round: int
    gold: int
    level: int
    life: int | None = None
    shop_offer_count: int = 0
    affordable_offer_count: int = 0
    hand_count: int = 0
    board_count: int = 0
    deploy_count: int | None = None
    deploy_limit: int | None = None
    can_ready: bool | None = None
    hand_free: int | None = None
    open_tiles: int | None = None
    active_bond_ids: list[str] = Field(default_factory=list)
    bond_layers: dict[str, int] = Field(default_factory=dict)
    equipment_count: int = 0
    next_wave_enemy_count: int = 0
    next_wave_total_hp: float | None = None
    next_wave_max_atk: float | None = None
    next_wave_has_boss: bool = False
    known_board: bool = False


def extract_features(state: GameState) -> DecisionFeatures:
    empty_tiles: int | None = None
    deployable_tiles = state.deployable.all_tiles()
    if deployable_tiles:
        empty_tiles = sum(1 for tile in deployable_tiles if tile.key() not in state.occupied_tiles)
    elif state.board.is_known:
        empty_tiles = len(state.board.cells()) - len(state.board_pieces)

    next_wave = state.next_wave
    next_enemy_count = sum(enemy.count for enemy in next_wave.enemies) if next_wave else 0
    wave_enemies = next_wave.enemies if next_wave else []
    wave_hp_values = [
        enemy.effective_hp * enemy.count for enemy in wave_enemies if enemy.effective_hp is not None
    ]
    wave_atk_values = [
        enemy.effective_atk for enemy in wave_enemies if enemy.effective_atk is not None
    ]

    return DecisionFeatures(
        phase=state.phase,
        round=state.round,
        gold=state.gold,
        level=state.level,
        life=state.life,
        shop_offer_count=len(state.shop),
        affordable_offer_count=sum(
            1 for offer in state.shop if offer.available and offer.cost <= state.gold
        ),
        hand_count=len(state.hand),
        board_count=len(state.board_pieces),
        deploy_count=state.deploy_count,
        deploy_limit=state.deploy_limit,
        can_ready=state.can_ready,
        hand_free=state.hand_free,
        open_tiles=empty_tiles,
        active_bond_ids=[bond.bond_id for bond in state.active_bonds],
        bond_layers={bond.bond_id: bond.layers for bond in state.bonds},
        equipment_count=len(state.equipment),
        next_wave_enemy_count=next_enemy_count,
        next_wave_total_hp=sum(wave_hp_values) if wave_hp_values else None,
        next_wave_max_atk=max(wave_atk_values) if wave_atk_values else None,
        next_wave_has_boss=bool(next_wave and any(enemy.is_boss for enemy in next_wave.enemies)),
        known_board=state.board.is_known,
    )
