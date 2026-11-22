"""Hard constraints for the preparation-phase action space."""

from __future__ import annotations

from pydantic import Field

from ..schemas.action import (
    Action,
    BuyAction,
    DeployAction,
    EndPreparationAction,
    EquipAction,
    LevelUpAction,
    MoveAction,
    RefreshAction,
    RetreatAction,
    SellAction,
)
from ..schemas.base import SchemaModel
from ..schemas.common import PLAYABLE_DIRECTIONS, Direction, Phase
from ..schemas.state import EquipmentState, GameState, PieceState


class DecisionRules(SchemaModel):
    """Economy and candidate-generation assumptions.

    These are explicit configuration, not hidden constants. Phase 0 uses the
    documented defaults; real values must be calibrated against the target game
    version before they drive training.
    """

    refresh_cost: int = Field(default=2, ge=0)
    # target level -> cost in gold. Empty by default because the exact price
    # curve is version-dependent and must be confirmed in phase 0.
    level_up_costs: dict[int, int] = Field(default_factory=dict)
    max_deploy_candidates: int = Field(default=24, ge=1)
    directions: list[Direction] = Field(default_factory=lambda: list(PLAYABLE_DIRECTIONS))
    allow_equip_candidates: bool = True
    include_retreat_candidates: bool = True

    def level_up_cost(self, current_level: int) -> int | None:
        return self.level_up_costs.get(current_level + 1)

    def refresh_cost_for(self, state: GameState) -> int:
        return state.refresh_cost if state.refresh_cost is not None else self.refresh_cost

    def level_up_cost_for(self, state: GameState) -> int | None:
        if state.level_up_cost is not None:
            return state.level_up_cost
        return self.level_up_cost(state.level)


def _resolve_piece(
    state: GameState,
    operator_id: str,
    uid: int | None,
    *,
    location: str,
) -> tuple[PieceState | None, str | None]:
    pieces = state.find_pieces(operator_id=operator_id, uid=uid)
    if not pieces:
        label = f"uid={uid}" if uid is not None else repr(operator_id)
        return None, f"找不到棋子 {label}"
    if len(pieces) > 1:
        return None, f"存在多个匹配 {operator_id!r} 的棋子，请提供 piece_uid"
    piece = pieces[0]
    if location == "hand" and piece.is_deployed:
        return None, f"{piece.name or piece.operator_id} 已在场上，不在手牌"
    if location == "board" and not piece.is_deployed:
        return None, f"{piece.name or piece.operator_id} 不在场上"
    return piece, None


def _resolve_equipment(
    state: GameState,
    equipment_id: str,
    item_uid: int | None,
) -> tuple[EquipmentState | None, str | None]:
    if item_uid is not None:
        matches = [item for item in state.equipment if item.item_uid == item_uid]
    else:
        matches = [item for item in state.equipment if item.equipment_id == equipment_id]
    if not matches:
        label = f"uid={item_uid}" if item_uid is not None else repr(equipment_id)
        return None, f"找不到装备 {label}"
    if len(matches) > 1:
        return None, f"存在多个匹配 {equipment_id!r} 的装备，请提供 item_uid"
    return matches[0], None


def _validate_equipment_availability(
    equipment: EquipmentState,
    target: PieceState,
) -> str | None:
    target_uid = target.uid
    target_key = target.operator_id
    if equipment.holder_uid is not None and equipment.holder_uid == target_uid:
        return None
    if equipment.holder_uid is not None and equipment.holder_uid != target_uid:
        return f"装备已由 uid={equipment.holder_uid} 持有"
    if equipment.holder_operator_id is not None and equipment.holder_operator_id != target_key:
        return f"装备已由 {equipment.holder_operator_id} 持有"
    return None


def validate_action(
    state: GameState,
    action: Action,
    rules: DecisionRules | None = None,
) -> list[str]:
    """Return hard-constraint violations; an empty list means legal."""

    resolved_rules = rules or DecisionRules()
    if state.phase is not Phase.PREPARATION:
        return [f"当前阶段 {state.phase.value} 不能执行休整期动作"]
    if isinstance(action, EndPreparationAction):
        if state.can_ready is False:
            return ["当前不可就绪：请先清空暂存区或处理个人抉择"]
        return []

    if isinstance(action, BuyAction):
        offers = [offer for offer in state.shop if offer.slot == action.slot]
        if not offers:
            return [f"商店槽位 {action.slot} 不存在"]
        offer = offers[0]
        if not offer.available:
            return [f"商店槽位 {action.slot} 当前不可购买"]
        if action.operator_id and action.operator_id != offer.operator_id:
            return [f"槽位 {action.slot} 是 {offer.operator_id!r}，与动作不一致"]
        if state.gold < offer.cost:
            return [f"资金不足：需要 {offer.cost}，当前 {state.gold}"]
        return []

    if isinstance(action, SellAction):
        piece, error = _resolve_piece(
            state, action.operator_id, action.piece_uid, location="anywhere"
        )
        return [error] if error else []

    if isinstance(action, RefreshAction):
        refresh_cost = resolved_rules.refresh_cost_for(state)
        if state.gold < refresh_cost:
            return [f"资金不足：刷新需要 {refresh_cost}，当前 {state.gold}"]
        return []

    if isinstance(action, LevelUpAction):
        if state.max_level is not None and state.level >= state.max_level:
            return [f"等级已达上限 {state.max_level}"]
        cost = resolved_rules.level_up_cost_for(state)
        if cost is None:
            return [f"未配置升级到 {state.level + 1} 级的费用"]
        if state.gold < cost:
            return [f"资金不足：升级需要 {cost}，当前 {state.gold}"]
        return []

    if isinstance(action, EquipAction):
        equipment, error = _resolve_equipment(state, action.equipment_id, action.item_uid)
        if error:
            return [error]
        assert equipment is not None
        target, error = _resolve_piece(
            state, action.operator_id, action.target_uid, location="anywhere"
        )
        if error:
            return [error]
        assert target is not None
        availability = _validate_equipment_availability(equipment, target)
        return [availability] if availability else []

    if isinstance(action, (DeployAction, MoveAction)):
        if action.direction not in PLAYABLE_DIRECTIONS:
            return [f"非法朝向 {action.direction.value}"]
        location = "hand" if isinstance(action, DeployAction) else "board"
        piece, error = _resolve_piece(
            state, action.operator_id, action.piece_uid, location=location
        )
        if error:
            return [error]
        assert piece is not None
        if not state.board.contains(action.position):
            return [
                f"位置 {action.position.key()} 超出棋盘范围 "
                f"(offset={state.board.row_offset},{state.board.col_offset})"
            ]
        if state.deployable.all_tiles():
            allowed = {tile.key() for tile in state.deployable.allowed_for(piece.position_type)}
            if action.position.key() not in allowed:
                return [
                    f"位置 {action.position.key()} 不是 "
                    f"{piece.name or piece.operator_id} 的可部署格"
                ]
        occupied_by = next(
            (
                other
                for other in state.board_pieces
                if other.position is not None
                and other.position.key() == action.position.key()
                and other.uid != piece.uid
            ),
            None,
        )
        if occupied_by is not None:
            return [f"位置 {action.position.key()} 已被 {occupied_by.name} 占用"]
        if isinstance(action, DeployAction) and (
            state.deploy_count is not None
            and state.deploy_limit is not None
            and state.deploy_count >= state.deploy_limit
        ):
            return [f"部署数已达上限 {state.deploy_limit}，请先撤退或调整阵容"]
        return []

    if isinstance(action, RetreatAction):
        _, error = _resolve_piece(state, action.operator_id, action.piece_uid, location="board")
        if error:
            return [error]
        if state.hand_free == 0:
            return ["手牌已满，无法撤退"]
        occupied_slots = {piece.slot for piece in state.hand if piece.slot is not None}
        if action.hand_index is not None and action.hand_index in occupied_slots:
            return [f"手牌槽位 {action.hand_index} 已被占用"]
        return []

    return [f"未知动作类型 {type(action).__name__}"]
