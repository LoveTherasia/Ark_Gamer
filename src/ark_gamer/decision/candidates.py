"""Rule-based candidate generation for phase 0.

This is deliberately a small, transparent generator. It proves the state/action
contract works end to end; it is not the final decision policy and does not use
the battle simulator or an LLM yet.
"""

from __future__ import annotations

import json

from pydantic import Field

from ..schemas.action import (
    Action,
    BuyAction,
    DeployAction,
    EndPreparationAction,
    EquipAction,
    LevelUpAction,
    RefreshAction,
    RetreatAction,
)
from ..schemas.base import SchemaModel
from ..schemas.common import PLAYABLE_DIRECTIONS, Phase
from ..schemas.state import GameState
from .rules import DecisionRules


class ScoredAction(SchemaModel):
    action: Action
    score: float
    reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def _action_sort_key(candidate: ScoredAction) -> tuple[float, str, str]:
    serialized = json.dumps(
        candidate.action.model_dump(mode="json"),
        sort_keys=True,
        ensure_ascii=False,
    )
    return (-candidate.score, candidate.action.kind, serialized)


class CandidateGenerator:
    def __init__(self, rules: DecisionRules | None = None) -> None:
        self.rules = rules or DecisionRules()
        self.notes: list[str] = []

    def generate(self, state: GameState) -> list[ScoredAction]:
        self.notes = []
        if state.phase is not Phase.PREPARATION:
            self.notes.append(f"当前阶段 {state.phase.value} 不是休整期，未生成准备动作")
            return []

        candidates: list[ScoredAction] = []
        candidates.extend(self._buy_candidates(state))
        candidates.extend(self._refresh_candidates(state))
        candidates.extend(self._level_up_candidates(state))
        candidates.extend(self._equip_candidates(state))
        candidates.extend(self._deploy_candidates(state))
        if self.rules.include_retreat_candidates:
            candidates.extend(self._retreat_candidates(state))

        if state.can_ready is not False:
            candidates.append(
                ScoredAction(
                    action=EndPreparationAction(),
                    score=0.05,
                    reasons=["结束休整期并进入作战"],
                    warnings=[],
                )
            )
        else:
            self.notes.append("当前不可就绪：请先清空暂存区或处理个人抉择")
        candidates.sort(key=_action_sort_key)
        return candidates

    def _buy_candidates(self, state: GameState) -> list[ScoredAction]:
        result: list[ScoredAction] = []
        for offer in state.shop:
            if not offer.available or offer.cost > state.gold:
                continue
            label = offer.name or offer.operator_id
            rarity_bonus = (offer.rarity or 0) * 0.15
            result.append(
                ScoredAction(
                    action=BuyAction(
                        slot=offer.slot,
                        operator_id=offer.operator_id,
                    ),
                    score=3.0 + rarity_bonus - offer.cost * 0.05,
                    reasons=[
                        f"商店槽位 {offer.slot}：{label}，价格 {offer.cost}，当前资金 {state.gold}"
                    ],
                )
            )
        if not result and state.shop:
            self.notes.append("商店没有当前资金可购买的槽位")
        return result

    def _refresh_candidates(self, state: GameState) -> list[ScoredAction]:
        cost = self.rules.refresh_cost_for(state)
        if state.gold < cost:
            return []
        return [
            ScoredAction(
                action=RefreshAction(),
                score=0.8,
                reasons=[f"刷新商店，花费 {cost}，当前资金 {state.gold}"],
            )
        ]

    def _level_up_candidates(self, state: GameState) -> list[ScoredAction]:
        if state.max_level is not None and state.level >= state.max_level:
            return []
        cost = self.rules.level_up_cost_for(state)
        if cost is None or state.gold < cost:
            return []
        return [
            ScoredAction(
                action=LevelUpAction(),
                score=2.0,
                reasons=[f"升级到 {state.level + 1} 级，花费 {cost}"],
            )
        ]

    def _equip_candidates(self, state: GameState) -> list[ScoredAction]:
        if not self.rules.allow_equip_candidates:
            return []
        available_items = [
            item
            for item in state.equipment
            if item.holder_uid is None and item.holder_operator_id is None
        ]
        if not available_items:
            return []
        targets = state.all_pieces
        if not targets:
            return []
        result: list[ScoredAction] = []
        for item in available_items:
            for target in targets:
                result.append(
                    ScoredAction(
                        action=EquipAction(
                            equipment_id=item.equipment_id,
                            operator_id=target.operator_id,
                            item_uid=item.item_uid,
                            target_uid=target.uid,
                        ),
                        score=2.5,
                        reasons=[
                            f"把 {item.name or item.equipment_id} 装备给 "
                            f"{target.name or target.operator_id}"
                        ],
                    )
                )
        return result

    def _deploy_candidates(self, state: GameState) -> list[ScoredAction]:
        if not state.board.is_known:
            self.notes.append("棋盘边界未知，阶段 0 不生成部署候选")
            return []
        hand_pieces = [piece for piece in state.hand if piece.kind == "chess"]
        if not hand_pieces:
            return []
        if (
            state.deploy_count is not None
            and state.deploy_limit is not None
            and state.deploy_count >= state.deploy_limit
        ):
            self.notes.append(f"部署数已达上限 {state.deploy_limit}，未生成部署候选")
            return []

        occupied = state.occupied_tiles
        deployable = state.deployable.all_tiles()
        result: list[ScoredAction] = []
        per_piece_cap = max(
            1,
            self.rules.max_deploy_candidates // max(1, len(hand_pieces)),
        )
        for piece in hand_pieces:
            allowed_tiles = (
                state.deployable.allowed_for(piece.position_type)
                if deployable
                else state.board.cells()
            )
            empty_tiles = [tile for tile in allowed_tiles if tile.key() not in occupied]
            if not empty_tiles:
                continue
            generated_for_piece = 0
            for tile in empty_tiles:
                if generated_for_piece >= per_piece_cap:
                    break
                for direction in self.rules.directions:
                    if direction not in PLAYABLE_DIRECTIONS:
                        continue
                    if generated_for_piece >= per_piece_cap:
                        break
                    label = piece.name or piece.operator_id
                    result.append(
                        ScoredAction(
                            action=DeployAction(
                                operator_id=piece.operator_id,
                                piece_uid=piece.uid,
                                position=tile,
                                direction=direction,
                            ),
                            score=4.5 + min(piece.cost, 5) * 0.05,
                            reasons=[
                                f"{label} 从手牌部署到 ({tile.row},{tile.col})，"
                                f"朝 {direction.value}"
                            ],
                        )
                    )
                    generated_for_piece += 1
            if len(result) >= self.rules.max_deploy_candidates:
                break
        if not result:
            self.notes.append("没有可部署的空余格，未生成部署候选")
        elif len(result) >= self.rules.max_deploy_candidates:
            self.notes.append(f"部署候选已截断到 {self.rules.max_deploy_candidates} 个")
        return result

    def _retreat_candidates(self, state: GameState) -> list[ScoredAction]:
        if not state.board_pieces or state.hand_free == 0:
            return []
        if len(state.board_pieces) <= 1 and not state.hand:
            self.notes.append("仅有一个场上棋子且手牌为空，不生成撤退候选")
            return []
        occupied_slots = {piece.slot for piece in state.hand if piece.slot is not None}
        free_slot = next((index for index in range(10) if index not in occupied_slots), None)
        if free_slot is None:
            self.notes.append("没有可用的手牌槽位，未生成撤退候选")
            return []
        result: list[ScoredAction] = []
        for piece in state.board_pieces:
            result.append(
                ScoredAction(
                    action=RetreatAction(
                        operator_id=piece.operator_id,
                        piece_uid=piece.uid,
                        hand_index=free_slot,
                    ),
                    score=0.3,
                    reasons=[f"撤退 {piece.name or piece.operator_id}，回到手牌槽位 {free_slot}"],
                )
            )
        return result
