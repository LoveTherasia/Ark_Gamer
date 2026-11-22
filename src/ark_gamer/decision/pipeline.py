"""Decision pipeline: features -> candidates -> hard constraints -> ranking."""

from __future__ import annotations

from pydantic import Field

from ..schemas.action import DeployAction
from ..schemas.base import SchemaModel
from ..schemas.state import GameState
from .candidates import CandidateGenerator, ScoredAction, _action_sort_key
from .features import DecisionFeatures, extract_features
from .rules import DecisionRules, validate_action


class DecisionResult(SchemaModel):
    features: DecisionFeatures
    generated_count: int = 0
    rejected_count: int = 0
    recommendations: list[ScoredAction] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class DecisionPipeline:
    def __init__(self, rules: DecisionRules | None = None) -> None:
        self.rules = rules or DecisionRules()

    def run(self, state: GameState, *, limit: int = 5) -> DecisionResult:
        if limit < 1:
            raise ValueError("limit must be >= 1")

        features = extract_features(state)
        generator = CandidateGenerator(self.rules)
        candidates = generator.generate(state)
        notes = list(generator.notes)

        accepted: list[ScoredAction] = []
        rejected = 0
        for candidate in candidates:
            violations = validate_action(state, candidate.action, self.rules)
            if violations:
                rejected += 1
                continue
            accepted.append(candidate)

        accepted.sort(key=_action_sort_key)
        recommendations = _diversify(accepted, limit)
        if rejected:
            notes.append(f"{rejected} 个候选动作被硬约束过滤")
        if not recommendations:
            notes.append("没有生成合法候选动作；需要补充状态字段或调整规则配置")
        if features.next_wave_enemy_count:
            hp_text = (
                f"{features.next_wave_total_hp:.0f}"
                if features.next_wave_total_hp is not None
                else "?"
            )
            atk_text = (
                f"{features.next_wave_max_atk:.0f}"
                if features.next_wave_max_atk is not None
                else "?"
            )
            boss_text = "（含领袖）" if features.next_wave_has_boss else ""
            notes.append(
                f"下一波 {features.next_wave_enemy_count} 只{boss_text}："
                f"合计有效 HP {hp_text}，最高有效 ATK {atk_text}"
            )
        notes.append("阶段 0 使用规则启发式排序；尚未接入知识库检索、LLM 理由生成与模拟器反馈。")

        return DecisionResult(
            features=features,
            generated_count=len(candidates),
            rejected_count=rejected,
            recommendations=recommendations,
            notes=notes,
        )


def _diversify(
    candidates: list[ScoredAction],
    limit: int,
    *,
    max_deploys_per_operator: int = 2,
) -> list[ScoredAction]:
    """Keep the top list readable by capping near-identical deploy options."""

    selected: list[ScoredAction] = []
    overflow: list[ScoredAction] = []
    deploy_counts: dict[str, int] = {}
    for candidate in candidates:
        action = candidate.action
        if isinstance(action, DeployAction):
            key = action.operator_id or str(action.piece_uid)
            if deploy_counts.get(key, 0) >= max_deploys_per_operator:
                overflow.append(candidate)
                continue
            deploy_counts[key] = deploy_counts.get(key, 0) + 1
        selected.append(candidate)
        if len(selected) >= limit:
            break
    if len(selected) < limit:
        selected.extend(overflow[: limit - len(selected)])
    return selected[:limit]
