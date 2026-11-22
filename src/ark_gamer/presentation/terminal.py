"""Terminal presentation for state, enemy stats, and decisions."""

from __future__ import annotations

from typing import Any

from rich.console import Console
from rich.table import Table
from rich.text import Text

from ..decision.pipeline import DecisionResult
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
from ..schemas.common import Direction, Phase
from ..schemas.enemy import EffectiveEnemyStats, EnemyDefinition
from ..schemas.simulation import SimulationResult
from ..schemas.state import GameState
from ..simulator.enemy_stats import effective_stats_as_rows

_PHASE_LABELS = {
    Phase.PREPARATION: "休整期",
    Phase.COMBAT: "作战期",
    Phase.SETTLEMENT: "结算",
    Phase.UNKNOWN: "未知",
}

_DIRECTION_LABELS = {
    Direction.UP: "上",
    Direction.RIGHT: "右",
    Direction.DOWN: "下",
    Direction.LEFT: "左",
    Direction.UNKNOWN: "未知",
}


def action_label(action: Action) -> str:
    name = action.operator_id or (
        f"uid={action.piece_uid}" if getattr(action, "piece_uid", None) is not None else "?"
    )
    if isinstance(action, BuyAction):
        return f"购买 槽位{action.slot} {action.operator_id or ''}".strip()
    if isinstance(action, SellAction):
        return f"出售 {name}"
    if isinstance(action, RefreshAction):
        return "刷新商店"
    if isinstance(action, LevelUpAction):
        return "升级"
    if isinstance(action, EquipAction):
        return f"装备 {action.equipment_id or action.item_uid} -> {name}"
    if isinstance(action, DeployAction):
        return (
            f"部署 {name} -> ({action.position.row},{action.position.col}) "
            f"朝{_DIRECTION_LABELS.get(action.direction, action.direction.value)}"
        )
    if isinstance(action, MoveAction):
        return (
            f"移动 {name} -> ({action.position.row},{action.position.col}) "
            f"朝{_DIRECTION_LABELS.get(action.direction, action.direction.value)}"
        )
    if isinstance(action, RetreatAction):
        return f"撤退 {name}"
    if isinstance(action, EndPreparationAction):
        return "结束休整期 / 就绪"
    return action.kind


def render_state(state: GameState, console: Console | None = None) -> None:
    console = console or Console()
    title = f"局面 · 第 {state.round} 回合 · {_PHASE_LABELS[state.phase]} · {state.source.value}"
    table = Table(title=title, show_header=False, box=None)
    table.add_column("项目", style="cyan", no_wrap=True)
    table.add_column("值")

    life = "?" if state.life is None else str(state.life)
    if state.max_life is not None:
        life += f"/{state.max_life}"
    deploy = "?"
    if state.deploy_count is not None:
        deploy = str(state.deploy_count)
        if state.deploy_limit is not None:
            deploy += f"/{state.deploy_limit}"

    table.add_row("资金", str(state.gold))
    table.add_row("等级", str(state.level))
    table.add_row("生命", life)
    table.add_row("部署", deploy)
    if state.refresh_cost is not None:
        table.add_row("刷新费用", str(state.refresh_cost))
    if state.level_up_cost is not None:
        table.add_row("升级费用", str(state.level_up_cost))
    if state.deployable.all_tiles():
        table.add_row("可部署格", str(len(state.deployable.all_tiles())))
    table.add_row("手牌", str(len(state.hand)))
    table.add_row("场上", str(len(state.board_pieces)))
    if state.strategy:
        table.add_row("策略", Text(state.strategy.name or state.strategy.strategy_id))
    if state.bonds:
        bond_text = "、".join(f"{bond.name or bond.bond_id}×{bond.layers}" for bond in state.bonds)
        table.add_row("盟约", Text(bond_text))
    if state.shop:
        shop_text = "；".join(
            f"[{offer.slot}] {offer.name or offer.operator_id} {offer.cost}金"
            for offer in state.shop
            if offer.available
        )
        table.add_row("商店", Text(shop_text))
    if state.next_wave and state.next_wave.enemies:
        wave_text = "、".join(
            f"{enemy.name or enemy.enemy_id}×{enemy.count}" for enemy in state.next_wave.enemies
        )
        table.add_row("下一波", Text(wave_text))
    table.add_row("置信度", f"{state.confidence:.2f}")
    if state.missing_fields:
        table.add_row("缺失字段", Text("、".join(state.missing_fields), style="yellow"))
    console.print(table)


def render_decision(result: DecisionResult, console: Console | None = None) -> None:
    console = console or Console()
    features = Table(title="决策特征", show_header=False, box=None)
    features.add_column("项目", style="cyan", no_wrap=True)
    features.add_column("值")
    features.add_row("资金", str(result.features.gold))
    features.add_row("等级", str(result.features.level))
    features.add_row("可购买槽位", str(result.features.affordable_offer_count))
    features.add_row("手牌 / 场上", f"{result.features.hand_count} / {result.features.board_count}")
    features.add_row(
        "空余格", "?" if result.features.open_tiles is None else str(result.features.open_tiles)
    )
    features.add_row("激活盟约", "、".join(result.features.active_bond_ids) or "无")
    features.add_row("下一波敌人", str(result.features.next_wave_enemy_count))
    if result.features.next_wave_total_hp is not None:
        features.add_row("下一波总 HP", f"{result.features.next_wave_total_hp:.0f}")
    if result.features.next_wave_max_atk is not None:
        features.add_row("最高敌 ATK", f"{result.features.next_wave_max_atk:.0f}")
    console.print(features)

    table = Table(title="候选建议", show_lines=True)
    table.add_column("#", justify="right", style="bold")
    table.add_column("分数", justify="right")
    table.add_column("动作", style="green")
    table.add_column("理由")
    for index, candidate in enumerate(result.recommendations, start=1):
        reasons = "\n".join([*candidate.reasons, *(f"警告：{item}" for item in candidate.warnings)])
        table.add_row(
            str(index),
            f"{candidate.score:.2f}",
            Text(action_label(candidate.action)),
            Text(reasons),
        )
    console.print(table)
    if result.notes:
        console.print(Text("说明：" + "；".join(result.notes), style="dim"))


def render_enemy_stats(
    enemy: EnemyDefinition,
    stats: EffectiveEnemyStats,
    console: Console | None = None,
) -> None:
    console = console or Console()
    context = stats.context
    console.print(
        Text(
            f"{enemy.name or enemy.enemy_id} ({enemy.enemy_id}) · "
            f"difficulty={context.difficulty} mode={context.mode} "
            f"players={context.players} round={context.round} "
            f"custom={context.custom_multiplier:g} "
            f"· profile={stats.profile_id} data={stats.data_version}",
            style="bold",
        )
    )
    table = Table(show_header=True)
    table.add_column("属性")
    table.add_column("基础值", justify="right")
    table.add_column("综合倍率", justify="right")
    table.add_column("生效值", justify="right", style="bold")
    table.add_column("绝对覆盖", justify="right")
    for row in effective_stats_as_rows(enemy, stats):
        override = "" if row["override"] is None else f"{row['override']:.3f}"
        table.add_row(
            row["stat"],
            f"{row['base']:.3f}",
            f"{row['multiplier']:.3f}",
            f"{row['effective']:.3f}",
            override,
        )
    console.print(table)
    if stats.overrides_applied:
        console.print(Text("覆盖字段：" + "、".join(stats.overrides_applied), style="yellow"))
    if stats.notes:
        console.print(Text("；".join(stats.notes), style="dim"))


def render_simulation(result: SimulationResult, console: Console | None = None) -> None:
    console = console or Console()
    kills = sum(event.count for event in result.kills)
    leaks = sum(event.count for event in result.leaks)
    table = Table(title=f"确定性模拟 · {result.simulator_version}")
    table.add_column("项目", style="cyan")
    table.add_column("值", justify="right")
    table.add_row("结果", result.outcome.value)
    table.add_row("击杀", str(kills))
    table.add_row("漏怪", str(leaks))
    table.add_row("扣血", str(result.hp_lost))
    table.add_row("存活敌人", str(result.surviving_enemies))
    if result.damage_by_type:
        table.add_row(
            "伤害",
            ", ".join(f"{key}={value:g}" for key, value in result.damage_by_type.items()),
        )
    if result.applied_effects:
        table.add_row("已执行效果", ", ".join(result.applied_effects))
    console.print(table)
    if result.warnings:
        console.print(Text("；".join(result.warnings), style="yellow"))


def render_rows(title: str, rows: list[tuple[str, str]], console: Console | None = None) -> None:
    console = console or Console()
    table = Table(title=title, show_header=False, box=None)
    table.add_column("键", style="cyan", no_wrap=True)
    table.add_column("值")
    for key, value in rows:
        table.add_row(key, Text(str(value)))
    console.print(table)


def render_any(title: str, value: Any, console: Console | None = None) -> None:
    console = console or Console()
    console.print(Text(title, style="bold"))
    console.print(value)
