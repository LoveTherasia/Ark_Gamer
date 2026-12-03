"""Command-line entry point."""

from __future__ import annotations

import asyncio
import json
import platform
from pathlib import Path
from typing import Any, NoReturn

import typer
from pydantic import ValidationError
from rich.console import Console
from rich.table import Table
from rich.text import Text

from .config import get_settings
from .data import (
    audit_stronghold_data,
    check_for_updates,
    find_version_candidates,
    knowledge_bundle_from_stronghold,
    load_enemy_catalog_from_stronghold,
    load_stronghold_data,
)
from .decision.pipeline import DecisionPipeline
from .decision.rules import validate_action
from .errors import ArkGamerError
from .knowledge import EntityKind, KnowledgeBundle, KnowledgeStore
from .logging import configure_logging
from .presentation.terminal import (
    action_label,
    render_decision,
    render_enemy_stats,
    render_simulation,
    render_state,
)
from .sandbox import McpToolTransport, StrongholdAdapter, map_stronghold_observation
from .sandbox.stronghold import to_stronghold_action
from .schemas.action import parse_action
from .schemas.enemy import EnemyCatalog, EnemyContext
from .simulator.deterministic import DeterministicBattleSimulator
from .simulator.effect_coverage import coverage_markdown, effect_coverage
from .simulator.enemy_stats import compute_effective_stats, load_enemy_catalog
from .simulator.stronghold_scenario import build_scenario_from_files
from .tasklist import TaskList, TaskListError
from .version import SCHEMA_VERSION, __version__

DEFAULT_ENEMY_CATALOG = Path("data/examples/enemy_catalog.example.json")
DEFAULT_OBSERVATION = Path("data/examples/stronghold_observation.example.json")
DEFAULT_KNOWLEDGE_SEED = Path("data/knowledge/seed.example.json")
DEFAULT_TASKLIST = Path("data/processed/tasklist.json")

app = typer.Typer(
    no_args_is_help=True,
    add_completion=False,
    help="卫戍协议智能体助手：沙盒训练 + 只读实时建议。",
)
enemy_app = typer.Typer(no_args_is_help=True, help="敌人属性与动态倍率。")
decision_app = typer.Typer(no_args_is_help=True, help="决策候选与排序。")
knowledge_app = typer.Typer(no_args_is_help=True, help="版本化知识库。")
sandbox_app = typer.Typer(no_args_is_help=True, help="stronghold-mcp 沙盒接入。")
data_app = typer.Typer(no_args_is_help=True, help="真实 Stronghold 数据读取。")
task_app = typer.Typer(no_args_is_help=True, help="本次工作的持久化任务清单。")
app.add_typer(enemy_app, name="enemy")
app.add_typer(decision_app, name="decision")
app.add_typer(knowledge_app, name="knowledge")
app.add_typer(sandbox_app, name="sandbox")
app.add_typer(data_app, name="data")
app.add_typer(task_app, name="task")

console = Console()
error_console = Console(stderr=True)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"ark-gamer {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False,
        "--version",
        callback=_version_callback,
        is_eager=True,
        help="显示版本并退出。",
    ),
) -> None:
    configure_logging()


def _fail(message: str, *, code: int = 1) -> NoReturn:
    error_console.print(Text(message, style="red"))
    raise typer.Exit(code=code)


def _load_json(path: Path, *, label: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        _fail(f"{label}不存在：{path}")
    except json.JSONDecodeError as exc:
        _fail(f"{label}不是合法 JSON：{path}\n{exc}")


def _parse_env_pairs(pairs: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for pair in pairs:
        if "=" not in pair:
            _fail(f"--env 需要 KEY=VALUE 形式：{pair!r}")
        key, value = pair.split("=", 1)
        if not key:
            _fail("--env 的 KEY 不能为空")
        result[key] = value
    return result


def _settings_command() -> tuple[str, list[str]]:
    settings = get_settings()
    return settings.stronghold_command, settings.stronghold_args


@app.command("info")
def info_command() -> None:
    """Show package, schema, and phase status."""

    settings = get_settings()
    table = Table(title="Ark Gamer", show_header=False, box=None)
    table.add_column("项目", style="cyan", no_wrap=True)
    table.add_column("值")
    table.add_row("版本", __version__)
    table.add_row("数据契约", f"schema v{SCHEMA_VERSION}")
    table.add_row("Python", platform.python_version())
    table.add_row("数据目录", str(settings.data_dir.resolve()))
    table.add_row("知识库", str(settings.knowledge_db))
    stronghold_args = " ".join(settings.stronghold_args)
    command_line = f"{settings.stronghold_command} {stronghold_args}".strip()
    table.add_row("沙盒命令", command_line)
    table.add_row(
        "已实现",
        "state/action schema、敌人属性计算、观察映射、动作翻译、规则候选、SQLite 知识库",
    )
    table.add_row("占位", "战斗模拟器（阶段 1）、Raw Input / OCR（阶段 3）")
    table.add_row("安全边界", "PC 端只读：不注入、不修改游戏、不发送输入")
    console.print(table)


@enemy_app.command("list")
def enemy_list(
    catalog_path: Path = typer.Option(DEFAULT_ENEMY_CATALOG, "--catalog", help="敌人目录 JSON。"),
) -> None:
    """List enemies in a catalog."""

    try:
        catalog = load_enemy_catalog(catalog_path)
    except FileNotFoundError:
        _fail(f"敌人目录不存在：{catalog_path}")
    except ValidationError as exc:
        _fail(f"敌人目录不符合 schema：{exc}")

    table = Table(title=f"敌人目录 · {catalog.data_version}")
    table.add_column("ID", style="cyan")
    table.add_column("名称")
    table.add_column("基础 HP", justify="right")
    table.add_column("基础 ATK", justify="right")
    table.add_column("标签")
    for enemy in catalog.enemies:
        table.add_row(
            enemy.enemy_id,
            enemy.name or enemy.enemy_id,
            f"{enemy.base.hp:g}",
            f"{enemy.base.atk:g}",
            "、".join(enemy.tags or enemy.base.tags),
        )
    console.print(table)


@enemy_app.command("stats")
def enemy_stats(
    enemy_id: str = typer.Option(..., "--id", help="敌人 ID。"),
    catalog_path: Path = typer.Option(DEFAULT_ENEMY_CATALOG, "--catalog", help="敌人目录 JSON。"),
    difficulty: str = typer.Option("normal", "--difficulty"),
    mode: str = typer.Option("standard", "--mode"),
    players: int = typer.Option(1, "--players", min=1, max=16),
    round_number: int | None = typer.Option(None, "--round", min=1),
    custom: float = typer.Option(1.0, "--custom", min=0.0),
) -> None:
    """Compute effective stats for one enemy."""

    try:
        catalog: EnemyCatalog = load_enemy_catalog(catalog_path)
        enemy = catalog.get_enemy(enemy_id)
        stats = compute_effective_stats(
            enemy,
            catalog.profile,
            EnemyContext(
                difficulty=difficulty,
                mode=mode,
                players=players,
                round=round_number,
                custom_multiplier=custom,
            ),
        )
    except (FileNotFoundError, KeyError, ArkGamerError, ValidationError, ValueError) as exc:
        _fail(str(exc))
    render_enemy_stats(enemy, stats, console)


@enemy_app.command("real")
def enemy_real(
    data_dir: Path | None = typer.Option(
        None,
        "--data-dir",
        help="Stronghold-Protocol 的 data/ 目录；默认自动选择最新版本。",
        file_okay=False,
    ),
    enemy_id: str = typer.Option(..., "--id", help="敌人 ID，例如 enemy_1007_slime。"),
    mode: str | None = typer.Option(
        None,
        "--mode",
        help="例如 mode_single_normal（0.3.3）或 mode_single_5（规程）；默认按版本选择。",
    ),
    version: str | None = typer.Option(
        None,
        "--version",
        help="强制指定版本 ID，例如 act3autochess@V3_1。",
    ),
    round_number: int = typer.Option(1, "--round", min=1),
) -> None:
    """Compute effective stats from real Stronghold-Protocol data."""

    try:
        catalog = load_enemy_catalog_from_stronghold(
            data_dir,
            mode,
            version_id=version,
        )
        enemy = catalog.get_enemy(enemy_id)
        stats = compute_effective_stats(
            enemy,
            catalog.profile,
            EnemyContext(round=round_number),
        )
    except (ArkGamerError, KeyError, ValidationError, ValueError) as exc:
        _fail(str(exc))
    render_enemy_stats(enemy, stats, console)


@decision_app.command("demo")
def decision_demo(
    observation: Path = typer.Option(
        DEFAULT_OBSERVATION, "--observation", help="stronghold observation JSON。"
    ),
    limit: int = typer.Option(5, "--limit", min=1, max=50),
    json_output: bool = typer.Option(False, "--json", help="输出结构化 JSON。"),
) -> None:
    """Run the phase-0 decision pipeline on a recorded observation."""

    raw = _load_json(observation, label="observation ")
    try:
        state = map_stronghold_observation(raw)
        result = DecisionPipeline().run(state, limit=limit)
    except (ArkGamerError, ValidationError, ValueError) as exc:
        _fail(str(exc))

    if json_output:
        typer.echo(result.model_dump_json(indent=2))
        return
    render_state(state, console)
    render_decision(result, console)


@knowledge_app.command("init")
def knowledge_init(
    db: Path | None = typer.Option(None, "--db", help="SQLite 路径，默认读取配置。"),
) -> None:
    """Create the knowledge database schema."""

    path = db or get_settings().knowledge_db
    KnowledgeStore(path).initialize()
    console.print(Text(f"知识库已初始化：{path}", style="green"))


@knowledge_app.command("import")
def knowledge_import(
    bundle_path: Path = typer.Option(
        DEFAULT_KNOWLEDGE_SEED, "--bundle", help="versioned knowledge bundle JSON。"
    ),
    db: Path | None = typer.Option(None, "--db", help="SQLite 路径，默认读取配置。"),
) -> None:
    """Import one versioned bundle."""

    raw = _load_json(bundle_path, label="知识库 bundle ")
    try:
        bundle = KnowledgeBundle.model_validate(raw)
        stats = KnowledgeStore(db or get_settings().knowledge_db).import_bundle(bundle)
    except (ValidationError, ValueError) as exc:
        _fail(f"知识库 bundle 不符合 schema：{exc}")
    console.print(
        Text(
            f"已导入 {stats.version}：{stats.entities} 个实体，{stats.relations} 条关系",
            style="green",
        )
    )


@knowledge_app.command("search")
def knowledge_search(
    query: str = typer.Argument(..., help="名称、ID、标签或数据字段。"),
    db: Path | None = typer.Option(None, "--db", help="SQLite 路径，默认读取配置。"),
    version: str | None = typer.Option(None, "--version", help="默认使用最新版本。"),
    kind: str | None = typer.Option(
        None, "--kind", help="operator/bond/strategy/equipment/enemy/mechanic"
    ),
    limit: int = typer.Option(20, "--limit", min=1, max=100),
) -> None:
    """Search entities within one version."""

    kind_enum: EntityKind | None = None
    if kind:
        try:
            kind_enum = EntityKind(kind)
        except ValueError:
            _fail(f"未知实体类型：{kind}")
    store = KnowledgeStore(db or get_settings().knowledge_db)
    entities = store.search(query, version=version, kind=kind_enum, limit=limit)
    if not entities:
        console.print(Text("没有匹配结果。先执行 `ark-gamer knowledge import`。", style="yellow"))
        return

    table = Table(title=f"知识库检索 · {query}")
    table.add_column("ID", style="cyan")
    table.add_column("类型")
    table.add_column("名称")
    table.add_column("版本")
    table.add_column("标签")
    for entity in entities:
        table.add_row(
            entity.entity_id,
            entity.kind.value,
            entity.name,
            entity.version,
            "、".join(entity.tags),
        )
    console.print(table)


@knowledge_app.command("import-stronghold")
def knowledge_import_stronghold(
    data_dir: Path | None = typer.Option(
        None,
        "--data-dir",
        help="Stronghold-Protocol 的 data/ 目录；默认自动选择最新版本。",
        file_okay=False,
    ),
    db: Path | None = typer.Option(None, "--db", help="SQLite 路径，默认读取配置。"),
    version: str | None = typer.Option(
        None,
        "--version",
        help="知识库版本标签；默认使用检测到的数据版本（如 act3autochess@V3_1）。",
    ),
    version_id: str | None = typer.Option(
        None,
        "--version-id",
        help="强制数据版本 ID（与 --data-dir 一起用于核验）。",
    ),
) -> None:
    """Import all real chess/bond/equipment/enemy/wave/stage records."""

    try:
        bundle = knowledge_bundle_from_stronghold(
            data_dir,
            version=version,
            version_id=version_id,
        )
        stats = KnowledgeStore(db or get_settings().knowledge_db).import_bundle(bundle)
    except (ArkGamerError, ValidationError, ValueError) as exc:
        _fail(str(exc))
    console.print(
        Text(
            f"已导入真实数据 {stats.version}：{stats.entities} 个实体，{stats.relations} 条关系",
            style="green",
        )
    )


@knowledge_app.command("graph")
def knowledge_graph(
    entity_id: str = typer.Argument(..., help="起点实体 ID。"),
    db: Path | None = typer.Option(None, "--db", help="SQLite 路径，默认读取配置。"),
    version: str | None = typer.Option(None, "--version", help="默认使用最新版本。"),
    depth: int = typer.Option(1, "--depth", min=1, max=4),
) -> None:
    """Show the relation subgraph around one entity."""

    graph = KnowledgeStore(db or get_settings().knowledge_db).neighbors(
        entity_id, version=version, depth=depth
    )
    if not graph.nodes:
        console.print(Text("没有找到实体或关系。", style="yellow"))
        return

    console.print(Text(f"关系子图 · {graph.version} · depth={depth}", style="bold"))
    for node in graph.nodes:
        console.print(f"  [cyan]{node.entity_id}[/cyan]  {node.name} ({node.kind.value})")
    for edge in graph.edges:
        console.print(
            f"  {edge.source_id} --[{edge.kind}]--> {edge.target_id}",
            style="dim",
        )


async def _probe_async(
    command: str,
    args: list[str],
    env: dict[str, str],
    timeout_s: float,
) -> list[str]:
    async with McpToolTransport(command, args, env=env, timeout_s=timeout_s) as transport:
        return await transport.list_tools()


@data_app.command("summary")
def data_summary(
    data_dir: Path | None = typer.Option(
        None,
        "--data-dir",
        help="Stronghold-Protocol 的 data/ 目录；默认自动选择最新版本。",
        file_okay=False,
    ),
    version_id: str | None = typer.Option(
        None,
        "--version-id",
        help="强制指定版本 ID，例如 act3autochess@V3_1。",
    ),
) -> None:
    """Show record counts from the real Stronghold data files."""

    try:
        data = load_stronghold_data(data_dir, version_id=version_id)
    except ArkGamerError as exc:
        _fail(str(exc))
    console.print(
        Text(
            f"版本：{data.version.version_id}（{data.version.label}）  "
            f"默认模式：{data.version.default_mode_id or 'unknown'}",
            style="bold",
        )
    )
    console.print(Text(f"目录：{data.root}", style="dim"))
    table = Table(title="Stronghold data")
    table.add_column("文件", style="cyan")
    table.add_column("记录数", justify="right")
    for name, count in data.summary().items():
        table.add_row(f"{name}.json", str(count))
    console.print(table)


@data_app.command("versions")
def data_versions(
    json_output: bool = typer.Option(False, "--json", help="输出机器可读 JSON。"),
) -> None:
    """List locally available generated data versions."""

    candidates = find_version_candidates()
    if json_output:
        payload = [
            {
                "version_id": item.version.version_id,
                "season": item.version.season,
                "family": item.version.family,
                "label": item.version.label,
                "default_mode_id": item.version.default_mode_id,
                "data_dir": str(item.data_dir),
                "source": item.source,
            }
            for item in candidates
        ]
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    if not candidates:
        console.print(
            Text(
                "没有找到本地数据。设置 ARK_GAMER_STRONGHOLD_DATA_DIR，"
                "或把生成数据放到 data/versions/。",
                style="yellow",
            )
        )
        return
    table = Table(title="Stronghold data versions")
    table.add_column("版本", style="cyan", no_wrap=True)
    table.add_column("赛季")
    table.add_column("类型")
    table.add_column("默认模式")
    table.add_column("目录")
    for item in candidates:
        table.add_row(
            item.version.version_id,
            item.version.season,
            item.version.family,
            item.version.default_mode_id or "",
            str(item.data_dir),
        )
    console.print(table)


@data_app.command("check-update")
def data_check_update(
    data_dir: Path | None = typer.Option(
        None,
        "--data-dir",
        help="本地 Stronghold-Protocol data/ 目录；默认自动选择最新版本。",
        file_okay=False,
    ),
    activity_table: Path | None = typer.Option(
        None,
        "--activity-table",
        help="官方 activity_table.json；默认查找 .external/prts-activity-table.json。",
        exists=True,
        dir_okay=False,
    ),
    fetch: bool = typer.Option(
        False,
        "--fetch",
        help="从 PRTS 下载最新 activity_table.json 到 .external/prts-snapshots/。",
    ),
    now: str | None = typer.Option(
        None,
        "--now",
        help="用于可复现检查的 ISO-8601 时间，例如 2026-11-22T00:00:00Z。",
    ),
    json_output: bool = typer.Option(False, "--json", help="输出机器可读 JSON。"),
    report_path: Path | None = typer.Option(
        None,
        "--report",
        help="把 Markdown 更新报告写入该路径。",
        dir_okay=False,
    ),
    json_report_path: Path | None = typer.Option(
        None,
        "--json-report",
        help="把 JSON 更新报告写入该路径（UTF-8）。",
        dir_okay=False,
    ),
    fail_on_outdated: bool = typer.Option(
        False,
        "--fail-on-outdated",
        help="版本不是 current 时以退出码 1 结束（适合 CI）。",
    ),
) -> None:
    """Check the local data version against the current official season."""

    from datetime import datetime

    parsed_now = None
    if now is not None:
        try:
            parsed_now = datetime.fromisoformat(now.replace("Z", "+00:00"))
        except ValueError:
            _fail(f"无法解析 --now：{now}")

    try:
        report = check_for_updates(
            data_dir,
            activity_table,
            now=parsed_now,
            fetch=fetch,
        )
    except (ArkGamerError, OSError, ValueError) as exc:
        _fail(str(exc))

    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report.to_markdown(), encoding="utf-8")
    if json_report_path is not None:
        json_report_path.parent.mkdir(parents=True, exist_ok=True)
        json_report_path.write_text(
            json.dumps(report.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    if json_output:
        typer.echo(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        table = Table(title=f"Stronghold update check · {report.status}")
        table.add_column("检查", style="cyan")
        table.add_column("状态")
        table.add_column("本地", justify="right")
        table.add_column("官方", justify="right")
        table.add_column("说明")
        for finding in report.findings:
            table.add_row(
                finding.check,
                finding.status,
                "" if finding.local is None else str(finding.local),
                "" if finding.upstream is None else str(finding.upstream),
                finding.summary,
            )
        console.print(table)
        console.print(f"结论：{report.status}")
        if report_path is not None:
            console.print(f"报告：{report_path}")

    if fail_on_outdated and report.status != "current":
        raise typer.Exit(code=1)


@data_app.command("audit-prts")
def data_audit_prts(
    data_dir: Path = typer.Option(
        ..., "--data-dir", help="Stronghold-Protocol 的 data/ 目录。", file_okay=False
    ),
    prts_archive: Path = typer.Option(
        ...,
        "--prts-archive",
        help="PRTS alliance_2nd_p2.json（act2autochess V2_2）。",
        exists=True,
        dir_okay=False,
    ),
    skill_table: Path | None = typer.Option(
        None,
        "--skill-table",
        help="可选：PRTS excel/skill_table.json。",
        exists=True,
        dir_okay=False,
    ),
    enemy_database: Path | None = typer.Option(
        None,
        "--enemy-database",
        help="可选：PRTS levels/enemydata/enemy_database.json。",
        exists=True,
        dir_okay=False,
    ),
    json_output: bool = typer.Option(False, "--json", help="输出机器可读 JSON。"),
    report_path: Path | None = typer.Option(
        None,
        "--report",
        help="把 Markdown 核对报告写入该路径。",
        dir_okay=False,
    ),
    json_report_path: Path | None = typer.Option(
        None,
        "--json-report",
        help="把 JSON 核对报告写入该路径（UTF-8）。",
        dir_okay=False,
    ),
) -> None:
    """Cross-check local 0.3.3 data against PRTS and print a report."""

    try:
        report = audit_stronghold_data(
            data_dir,
            prts_archive,
            skill_table=skill_table,
            enemy_database=enemy_database,
        )
    except (ArkGamerError, ValueError) as exc:
        _fail(str(exc))

    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report.to_markdown(), encoding="utf-8")
    if json_report_path is not None:
        json_report_path.parent.mkdir(parents=True, exist_ok=True)
        json_report_path.write_text(
            json.dumps(report.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    if json_output:
        typer.echo(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        table = Table(title="PRTS vs Stronghold 0.3.3")
        table.add_column("检查", style="cyan")
        table.add_column("状态")
        table.add_column("上游", justify="right")
        table.add_column("参考", justify="right")
        table.add_column("说明")
        for finding in report.findings:
            table.add_row(
                finding.check,
                finding.status,
                "" if finding.upstream is None else str(finding.upstream),
                "" if finding.reference is None else str(finding.reference),
                finding.summary,
            )
        console.print(table)
        console.print(f"结论：{report.status}")
        if report_path is not None:
            console.print(f"报告：{report_path}")

    if report.status == "fail":
        raise typer.Exit(code=1)


@data_app.command("effect-coverage")
def data_effect_coverage(
    data_dir: Path | None = typer.Option(
        None,
        "--data-dir",
        help="Stronghold-Protocol 的 data/ 目录；默认自动选择最新版本。",
        file_okay=False,
    ),
    json_output: bool = typer.Option(False, "--json", help="输出机器可读 JSON。"),
    report_path: Path | None = typer.Option(
        None,
        "--report",
        help="把 Markdown 覆盖报告写入该路径。",
        dir_okay=False,
    ),
    json_report_path: Path | None = typer.Option(
        None,
        "--json-report",
        help="把 JSON 覆盖报告写入该路径（UTF-8）。",
        dir_okay=False,
    ),
) -> None:
    """Report which stored blackboard effects the Python engine executes."""

    try:
        report = effect_coverage(data_dir)
    except (ArkGamerError, ValueError) as exc:
        _fail(str(exc))

    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(coverage_markdown(report), encoding="utf-8")
    if json_report_path is not None:
        json_report_path.parent.mkdir(parents=True, exist_ok=True)
        json_report_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    if json_output:
        typer.echo(json.dumps(report, ensure_ascii=False, indent=2))
        return

    summary = report["summary"]
    table = Table(title="Python effect coverage")
    table.add_column("状态")
    table.add_column("键", justify="right")
    table.add_column("条目", justify="right")
    for status in ("supported", "partial", "unsupported", "not_applicable"):
        table.add_row(
            status,
            str(summary[f"{status}_keys"]),
            str(summary[f"{status}_entries"]),
        )
    table.add_row("total", str(summary["keys"]), str(summary["entries"]))
    console.print(table)
    for row in report["keys"][:12]:
        console.print(
            f"{row['status']:11} {row['key']:40} {row['count']:4}  {', '.join(row['sources'])}"
        )
    if report_path is not None:
        console.print(f"报告：{report_path}")


@sandbox_app.command("probe")
def sandbox_probe(
    command: str | None = typer.Option(None, "--command", help="默认读取配置。"),
    arg: list[str] = typer.Option([], "--arg", help="可重复，传给 MCP 进程。"),
    env_pair: list[str] = typer.Option([], "--env", help="可重复，KEY=VALUE。"),
    timeout: float = typer.Option(30.0, "--timeout", min=1.0),
) -> None:
    """Start stronghold-mcp over stdio and list its tools."""

    default_command, default_args = _settings_command()
    resolved_command = command or default_command
    resolved_args = arg or default_args
    try:
        tools = asyncio.run(
            _probe_async(
                resolved_command,
                resolved_args,
                _parse_env_pairs(env_pair),
                timeout,
            )
        )
    except ArkGamerError as exc:
        _fail(str(exc))

    table = Table(title=f"stronghold-mcp tools · {len(tools)}")
    table.add_column("#", justify="right")
    table.add_column("工具")
    for index, name in enumerate(tools, start=1):
        table.add_row(str(index), name)
    console.print(table)


async def _observe_async(
    command: str,
    args: list[str],
    env: dict[str, str],
    timeout_s: float,
    *,
    connect: bool,
    name: str | None,
    include_raw: bool,
):
    async with McpToolTransport(command, args, env=env, timeout_s=timeout_s) as transport:
        adapter = StrongholdAdapter(transport, include_raw=include_raw)
        if connect:
            await adapter.connect(name)
        return await adapter.observe()


@sandbox_app.command("observe")
def sandbox_observe(
    command: str | None = typer.Option(None, "--command", help="默认读取配置。"),
    arg: list[str] = typer.Option([], "--arg", help="可重复，传给 MCP 进程。"),
    env_pair: list[str] = typer.Option([], "--env", help="可重复，KEY=VALUE。"),
    timeout: float = typer.Option(30.0, "--timeout", min=1.0),
    connect: bool = typer.Option(True, "--connect/--no-connect"),
    name: str | None = typer.Option(None, "--name", help="MCP 玩家名。"),
    include_raw: bool = typer.Option(False, "--include-raw", help="保留原始观察用于调试。"),
    json_output: bool = typer.Option(False, "--json", help="输出统一状态帧 JSON。"),
) -> None:
    """Read one full stronghold observation and map it to GameState."""

    default_command, default_args = _settings_command()
    try:
        state = asyncio.run(
            _observe_async(
                command or default_command,
                arg or default_args,
                _parse_env_pairs(env_pair),
                timeout,
                connect=connect,
                name=name,
                include_raw=include_raw,
            )
        )
    except (ArkGamerError, ValidationError) as exc:
        _fail(str(exc))

    if json_output:
        typer.echo(state.model_dump_json(indent=2))
        return
    render_state(state, console)
    if state.missing_fields:
        console.print(Text("提示：缺失字段会影响建议；阶段 0 不做猜测填充。", style="yellow"))


async def _act_async(
    command: str,
    args: list[str],
    env: dict[str, str],
    timeout_s: float,
    *,
    action_json: str,
    connect: bool,
    name: str | None,
    send: bool,
):
    try:
        action_payload = json.loads(action_json)
    except json.JSONDecodeError as exc:
        raise ArkGamerError(f"--action 不是合法 JSON：{exc}") from exc
    action = parse_action(action_payload)
    wire = to_stronghold_action(action)

    async with McpToolTransport(command, args, env=env, timeout_s=timeout_s) as transport:
        adapter = StrongholdAdapter(transport)
        if connect:
            await adapter.connect(name)
        state = await adapter.observe()
        violations = validate_action(state, action)
        if violations:
            raise ArkGamerError("动作被硬约束拒绝：" + "；".join(violations))
        response = await adapter.act(action) if send else None
        return action, wire, state, response


@sandbox_app.command("act")
def sandbox_act(
    action_json: str = typer.Option(..., "--action", help="统一动作 JSON。"),
    command: str | None = typer.Option(None, "--command", help="默认读取配置。"),
    arg: list[str] = typer.Option([], "--arg", help="可重复，传给 MCP 进程。"),
    env_pair: list[str] = typer.Option([], "--env", help="可重复，KEY=VALUE。"),
    timeout: float = typer.Option(30.0, "--timeout", min=1.0),
    connect: bool = typer.Option(True, "--connect/--no-connect"),
    name: str | None = typer.Option(None, "--name", help="MCP 玩家名。"),
    send: bool = typer.Option(False, "--send/--dry-run", help="默认只验证，不发送。"),
) -> None:
    """Validate an action against a live observation, optionally send it."""

    default_command, default_args = _settings_command()
    try:
        action, wire, state, response = asyncio.run(
            _act_async(
                command or default_command,
                arg or default_args,
                _parse_env_pairs(env_pair),
                timeout,
                action_json=action_json,
                connect=connect,
                name=name,
                send=send,
            )
        )
    except (ArkGamerError, ValidationError) as exc:
        _fail(str(exc))

    console.print(Text(f"动作：{action_label(action)}", style="bold"))
    console.print(Text(f"wire：{wire.type} {json.dumps(wire.fields, ensure_ascii=False)}"))
    console.print(Text(f"资金：{state.gold} · 部署：{state.deploy_count}/{state.deploy_limit}"))
    if response is not None:
        console.print(Text("游戏回执：", style="green"))
        console.print(json.dumps(response, ensure_ascii=False, indent=2, default=str))
    else:
        console.print(Text("dry-run：动作合法，未发送。加 --send 才真正发给游戏。", style="yellow"))


@app.command("simulate")
def simulate_command(
    observation: Path = typer.Option(
        DEFAULT_OBSERVATION, "--observation", help="stronghold observation JSON。"
    ),
    data_dir: Path | None = typer.Option(
        None, "--data-dir", help="Stronghold-Protocol 的 data/ 目录。", file_okay=False
    ),
    json_output: bool = typer.Option(False, "--json", help="输出结构化结果。"),
) -> None:
    """Run the deterministic phase-1 battle core on an observation."""

    try:
        scenario = build_scenario_from_files(observation, data_dir)
        result = DeterministicBattleSimulator().simulate_scenario(scenario)
    except (ArkGamerError, ValidationError, ValueError) as exc:
        _fail(str(exc))
    if json_output:
        typer.echo(result.model_dump_json(indent=2))
        return
    render_simulation(result, console)


# ---------------------------------------------------------------------------
# Task lists


def _load_tasklist(path: Path) -> TaskList:
    try:
        return TaskList.load(path)
    except TaskListError as exc:
        _fail(str(exc))


def _save_tasklist(tasks: TaskList, path: Path) -> None:
    try:
        tasks.save(path)
    except OSError as exc:
        _fail(f"无法写入任务清单：{path}: {exc}")


def _render_tasklist(tasks: TaskList, path: Path) -> None:
    table = Table(title=f"Task list: {tasks.goal}")
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("状态", no_wrap=True)
    table.add_column("任务")
    table.add_column("备注")
    for item in tasks.items:
        table.add_row(item.id, item.status, item.title, item.note)
    console.print(table)
    console.print(f"{tasks.summary()}  ({path})")


@task_app.command("init")
def task_init(
    goal: str = typer.Option(..., "--goal", "-g", help="本次工作的目标。"),
    titles: list[str] = typer.Option([], "--task", "-t", help="任务标题，可重复。"),
    file: Path = typer.Option(DEFAULT_TASKLIST, "--file", help="任务清单 JSON 路径。"),
    force: bool = typer.Option(False, "--force", help="覆盖已有清单。"),
) -> None:
    """Create a new task list."""

    if file.exists() and not force:
        _fail(f"任务清单已存在：{file}（使用 --force 覆盖）")
    try:
        tasks = TaskList.create(goal, list(titles))
    except TaskListError as exc:
        _fail(str(exc))
    _save_tasklist(tasks, file)
    _render_tasklist(tasks, file)


@task_app.command("list")
def task_list(
    file: Path = typer.Option(DEFAULT_TASKLIST, "--file", help="任务清单 JSON 路径。"),
    json_output: bool = typer.Option(False, "--json", help="输出 JSON。"),
) -> None:
    """Show the current task list."""

    tasks = _load_tasklist(file)
    if json_output:
        typer.echo(json.dumps(tasks.to_dict(), ensure_ascii=False, indent=2))
        return
    _render_tasklist(tasks, file)


@task_app.command("next")
def task_next(
    file: Path = typer.Option(DEFAULT_TASKLIST, "--file", help="任务清单 JSON 路径。"),
    json_output: bool = typer.Option(False, "--json", help="输出 JSON。"),
) -> None:
    """Mark and print the next task to execute."""

    tasks = _load_tasklist(file)
    try:
        item = tasks.next()
    except TaskListError as exc:
        if "all tasks" in str(exc):
            console.print("[green]所有任务已完成或阻塞。[/green]")
            if json_output:
                typer.echo(json.dumps(tasks.to_dict(), ensure_ascii=False, indent=2))
            return
        _fail(str(exc))
    _save_tasklist(tasks, file)
    if json_output:
        typer.echo(json.dumps(item.to_dict(), ensure_ascii=False, indent=2))
        return
    console.print(f"[bold cyan]{item.id}[/bold cyan] {item.title}")
    console.print(tasks.summary())


@task_app.command("start")
def task_start(
    task_id: str = typer.Argument(..., help="任务 ID，例如 T1。"),
    file: Path = typer.Option(DEFAULT_TASKLIST, "--file", help="任务清单 JSON 路径。"),
) -> None:
    """Mark a task as in progress."""

    tasks = _load_tasklist(file)
    try:
        item = tasks.start(task_id)
    except TaskListError as exc:
        _fail(str(exc))
    _save_tasklist(tasks, file)
    console.print(f"[cyan]{item.id}[/cyan] in_progress: {item.title}")


@task_app.command("done")
def task_done(
    task_id: str = typer.Argument(..., help="任务 ID，例如 T1。"),
    note: str = typer.Option("", "--note", help="完成备注。"),
    file: Path = typer.Option(DEFAULT_TASKLIST, "--file", help="任务清单 JSON 路径。"),
) -> None:
    """Mark a task as done."""

    tasks = _load_tasklist(file)
    try:
        item = tasks.done(task_id, note=note)
    except TaskListError as exc:
        _fail(str(exc))
    _save_tasklist(tasks, file)
    console.print(f"[green]{item.id}[/green] done: {item.title}")
    console.print(tasks.summary())


@task_app.command("block")
def task_block(
    task_id: str = typer.Argument(..., help="任务 ID，例如 T1。"),
    reason: str = typer.Option("", "--reason", help="阻塞原因。"),
    file: Path = typer.Option(DEFAULT_TASKLIST, "--file", help="任务清单 JSON 路径。"),
) -> None:
    """Mark a task as blocked."""

    tasks = _load_tasklist(file)
    try:
        item = tasks.block(task_id, reason=reason)
    except TaskListError as exc:
        _fail(str(exc))
    _save_tasklist(tasks, file)
    console.print(f"[yellow]{item.id}[/yellow] blocked: {item.title}")


@task_app.command("unblock")
def task_unblock(
    task_id: str = typer.Argument(..., help="任务 ID，例如 T1。"),
    file: Path = typer.Option(DEFAULT_TASKLIST, "--file", help="任务清单 JSON 路径。"),
) -> None:
    """Return a blocked task to pending."""

    tasks = _load_tasklist(file)
    try:
        item = tasks.unblock(task_id)
    except TaskListError as exc:
        _fail(str(exc))
    _save_tasklist(tasks, file)
    console.print(f"[cyan]{item.id}[/cyan] pending: {item.title}")


@task_app.command("add")
def task_add(
    titles: list[str] = typer.Option([], "--task", "-t", help="新增任务标题，可重复。"),
    file: Path = typer.Option(DEFAULT_TASKLIST, "--file", help="任务清单 JSON 路径。"),
) -> None:
    """Append tasks to the current list."""

    tasks = _load_tasklist(file)
    try:
        added = tasks.add(list(titles))
    except TaskListError as exc:
        _fail(str(exc))
    _save_tasklist(tasks, file)
    for item in added:
        console.print(f"[cyan]{item.id}[/cyan] {item.title}")
    console.print(tasks.summary())


@task_app.command("status")
def task_status(
    file: Path = typer.Option(DEFAULT_TASKLIST, "--file", help="任务清单 JSON 路径。"),
    json_output: bool = typer.Option(False, "--json", help="输出 JSON。"),
    require_complete: bool = typer.Option(
        False,
        "--require-complete",
        help="未全部完成时以退出码 1 结束。",
    ),
) -> None:
    """Show task progress and optionally enforce completion."""

    tasks = _load_tasklist(file)
    if json_output:
        payload = {**tasks.to_dict(), "complete": tasks.complete, "summary": tasks.summary()}
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        console.print(tasks.summary())
    if require_complete and not tasks.complete:
        raise typer.Exit(code=1)
