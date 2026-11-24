"""Unite (联防): helper selection, combined field and leak attribution."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .deterministic import DeterministicBattleSimulator
from .multiplayer import FieldResult, MultiplayerRoundResult


@dataclass
class UnitePlan:
    leakers: tuple[str, ...]
    helpers: tuple[str, ...]
    max_helpers: int = 2


@dataclass
class UniteFieldResult:
    leaker: str
    helpers: tuple[str, ...]
    leaks: dict[str, int]
    lp_loss: int
    life_after: int
    result: object


@dataclass
class UniteResult:
    plan: UnitePlan
    fields: dict[str, UniteFieldResult] = field(default_factory=dict)
    losses: dict[str, int] = field(default_factory=dict)


def plan_unite(
    round_result: MultiplayerRoundResult | list[FieldResult],
    *,
    max_helpers: int = 2,
) -> UnitePlan | None:
    if hasattr(round_result, "fields"):
        result_obj: Any = round_result
        fields = list(result_obj.fields.values())
        leakers = tuple(result_obj.leakers)
        perfect = tuple(result_obj.perfect_players)
    else:
        fields = list(round_result)
        leakers = tuple(field.player_id for field in fields if sum(field.leaks.values()) > 0)
        perfect = tuple(field.player_id for field in fields if sum(field.leaks.values()) == 0)
    if not leakers or not perfect:
        return None
    ranked = sorted(
        (field for field in fields if field.player_id in perfect),
        key=lambda field: (
            float(getattr(field.result, "damage_by_type", {}).get("phys", 0.0))
            + float(getattr(field.result, "damage_by_type", {}).get("arts", 0.0))
        ),
        reverse=True,
    )
    return UnitePlan(
        leakers=tuple(leakers),
        helpers=tuple(field.player_id for field in ranked[: max(0, max_helpers)]),
        max_helpers=max_helpers,
    )


def run_unite(
    round_result: MultiplayerRoundResult,
    plan: UnitePlan,
    *,
    data_dir: str | Path | None = None,
    seed: int = 1,
) -> UniteResult:
    result = UniteResult(plan=plan)
    if not plan.leakers or not plan.helpers:
        return result
    for index, leaker_id in enumerate(plan.leakers):
        leaker = round_result.fields[leaker_id]
        scenario = leaker.scenario.model_copy(deep=True)
        scenario.scenario_id = f"unite-{leaker_id}-{index}"
        scenario.life = max(1, leaker.life_after)
        scenario.owner_player_id = leaker_id
        for helper_id in plan.helpers:
            helper = round_result.fields.get(helper_id)
            if helper is None:
                continue
            for operator in helper.scenario.operators:
                if all(
                    existing.position.key() != operator.position.key()
                    for existing in scenario.operators
                ):
                    scenario.operators.append(operator.model_copy(deep=True))
        battle = DeterministicBattleSimulator().simulate_scenario(
            scenario,
            seed=seed + index,
        )
        leaks: dict[str, int] = {}
        for event in battle.leaks:
            leaks[event.enemy_id] = leaks.get(event.enemy_id, 0) + event.count
        loss = min(10, max(0, battle.hp_lost))
        result.fields[leaker_id] = UniteFieldResult(
            leaker=leaker_id,
            helpers=plan.helpers,
            leaks=leaks,
            lp_loss=loss,
            life_after=max(0, leaker.life_after - loss),
            result=battle,
        )
        result.losses[leaker_id] = loss
    return result
