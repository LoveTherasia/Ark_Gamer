#!/usr/bin/env python3
"""Maintain the mechanism backlog.

The JSON file is the source of truth; the Markdown checklist is rendered from
it.  Use this after adding/updating a task:

    python scripts/backlog.py validate
    python scripts/backlog.py render
    python scripts/backlog.py next --priority P0

The per-key and per-enemy appendices are regenerated separately by
``scripts/report_backlog.py``.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_JSON = ROOT / "docs" / "backlog" / "missing-mechanics.json"
DEFAULT_MARKDOWN = ROOT / "docs" / "backlog" / "missing-mechanics.md"
PRIORITIES = ("P0", "P1", "P2", "P3")
STATUSES = ("missing", "partial", "blocked", "done")
SIZES = ("S", "M", "L", "XL")


def _load(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise SystemExit(f"{path}: top level must be an object")
    tasks = payload.get("tasks")
    if not isinstance(tasks, list):
        raise SystemExit(f"{path}: tasks must be an array")
    return payload


def _validate(payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    tasks = payload["tasks"]
    ids: set[str] = set()
    by_id: dict[str, dict[str, Any]] = {}
    for index, task in enumerate(tasks):
        if not isinstance(task, dict):
            errors.append(f"tasks[{index}] is not an object")
            continue
        task_id = task.get("id")
        if not isinstance(task_id, str) or not task_id:
            errors.append(f"tasks[{index}]: missing id")
            continue
        if task_id in ids:
            errors.append(f"{task_id}: duplicate id")
        ids.add(task_id)
        by_id[task_id] = task
        if task.get("priority") not in PRIORITIES:
            errors.append(f"{task_id}: invalid priority {task.get('priority')!r}")
        if task.get("status") not in STATUSES:
            errors.append(f"{task_id}: invalid status {task.get('status')!r}")
        if task.get("size") not in SIZES:
            errors.append(f"{task_id}: invalid size {task.get('size')!r}")
        for key in ("area", "title", "current", "upstream"):
            if not task.get(key):
                errors.append(f"{task_id}: missing {key}")
        acceptance = task.get("acceptance")
        if not isinstance(acceptance, list) or not acceptance:
            errors.append(f"{task_id}: acceptance must be a non-empty array")
        dependencies = task.get("deps") or []
        if not isinstance(dependencies, list):
            errors.append(f"{task_id}: deps must be an array")
            continue
        for dependency in dependencies:
            if dependency == task_id:
                errors.append(f"{task_id}: depends on itself")
    for task_id, task in by_id.items():
        for dependency in task.get("deps") or []:
            if dependency not in ids:
                errors.append(f"{task_id}: unknown dependency {dependency!r}")

    # Cycle detection (DFS).
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node: str, trail: list[str]) -> None:
        if node in visited:
            return
        if node in visiting:
            errors.append("dependency cycle: " + " -> ".join([*trail, node]))
            return
        visiting.add(node)
        for dependency in by_id.get(node, {}).get("deps") or []:
            visit(dependency, [*trail, node])
        visiting.remove(node)
        visited.add(node)

    for task_id in by_id:
        visit(task_id, [])
    return errors


def _stats(payload: dict[str, Any]) -> dict[str, Counter[str]]:
    tasks = [task for task in payload["tasks"] if isinstance(task, dict)]
    return {
        "status": Counter(str(task.get("status")) for task in tasks),
        "priority": Counter(str(task.get("priority")) for task in tasks),
        "area": Counter(str(task.get("area")) for task in tasks),
        "size": Counter(str(task.get("size")) for task in tasks),
    }


def _print_stats(payload: dict[str, Any]) -> None:
    stats = _stats(payload)
    for name in ("status", "priority", "area", "size"):
        print(name)
        for key, count in sorted(stats[name].items()):
            print(f"  {key:10} {count}")
    done = stats["status"].get("done", 0)
    total = sum(stats["status"].values())
    print(f"progress: {done}/{total} done")


def _task_markdown(task: dict[str, Any]) -> list[str]:
    checked = "x" if task.get("status") == "done" else " "
    lines = [
        f"- [{checked}] **{task['id']} — {task['title']}**",
        (
            f"  - 状态：`{task['status']}` · 优先级：`{task['priority']}` · "
            f"规模：`{task['size']}` · 领域：`{task['area']}`"
        ),
    ]
    deps = task.get("deps") or []
    lines.append(f"  - 依赖：{', '.join(f'`{item}`' for item in deps) if deps else '无'}")
    lines.append(f"  - 上游依据：{task['upstream']}")
    lines.append(f"  - 当前状态：{task['current']}")
    acceptance = task.get("acceptance") or []
    lines.append("  - 验收：")
    lines.extend(f"    - [ ] {item}" for item in acceptance)
    return lines


def render(payload: dict[str, Any], destination: Path) -> None:
    stats = _stats(payload)
    tasks = [task for task in payload["tasks"] if isinstance(task, dict)]
    lines = [
        "# 未实现机制清单",
        "",
        "> 本文件由 `python scripts/backlog.py render` 从",
        "> `docs/backlog/missing-mechanics.json` 生成；请改 JSON，不要手改本文件。",
        "",
        f"- 数据版本：`{payload.get('version', 'unknown')}`",
        f"- 任务总数：{len(tasks)}",
        "- 状态：" + "，".join(f"{key} {stats['status'].get(key, 0)}" for key in STATUSES),
        "- 优先级：" + "，".join(f"{key} {stats['priority'].get(key, 0)}" for key in PRIORITIES),
        "",
        "## 使用方式",
        "",
        "```powershell",
        "python scripts/backlog.py next --priority P0",
        "python scripts/backlog.py list --priority P0 --status missing",
        "python scripts/backlog.py stats",
        "python scripts/backlog.py validate",
        "python scripts/backlog.py render",
        "```",
        "",
        "逐项实现时：先确认依赖已完成，再修改 JSON 的 `status`，补充代码/测试，",
        "最后重新 `render`。状态含义：",
        "",
        "| 状态 | 含义 |",
        "|---|---|",
        "| `missing` | 还没有执行路径 |",
        "| `partial` | 有部分执行路径，但语义不完整 |",
        "| `blocked` | 依赖未完成或外部条件未满足 |",
        "| `done` | 已实现并有验收测试 |",
        "",
        "## 全量键级附录",
        "",
        (
            "- [`effect-keys-act3.csv`](effect-keys-act3.csv)：当前规程 "
            "`partial` / `unsupported` 的全部 blackboard 键（1012 行）。"
        ),
        (
            "- [`enemy-skill-records-act3.csv`](enemy-skill-records-act3.csv)："
            "当前规程仍不可执行的敌人技能记录（96 行）。"
        ),
        "- 重新生成：`python scripts/report_backlog.py`",
        "",
        "## 已具备的能力（不在缺失清单内）",
        "",
    ]
    baseline = payload.get("baseline") or []
    lines.extend(f"- {item}" for item in baseline)
    lines.append("")
    for priority in PRIORITIES:
        chosen = [task for task in tasks if task.get("priority") == priority]
        if not chosen:
            continue
        lines.extend([f"## {priority}（{len(chosen)} 项）", ""])
        for task in chosen:
            lines.extend(_task_markdown(task))
            lines.append("")
    destination.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    print(f"wrote {destination} ({len(tasks)} tasks)")


def _filtered(
    tasks: list[dict[str, Any]],
    *,
    priority: str | None,
    status: str | None,
    area: str | None,
) -> list[dict[str, Any]]:
    result = []
    for task in tasks:
        if priority and task.get("priority") != priority:
            continue
        if status and task.get("status") != status:
            continue
        if area and task.get("area") != area:
            continue
        result.append(task)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON)
    parser.add_argument("--markdown", type=Path, default=DEFAULT_MARKDOWN)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("validate", help="Check ids, dependencies and fields.")
    sub.add_parser("stats", help="Print status/priority/area counts.")
    render_parser = sub.add_parser("render", help="Render the Markdown checklist.")
    render_parser.add_argument(
        "--markdown",
        dest="render_markdown",
        type=Path,
        help="Output path (default: docs/backlog/missing-mechanics.md).",
    )

    list_parser = sub.add_parser("list", help="List matching tasks.")
    list_parser.add_argument("--priority", choices=PRIORITIES)
    list_parser.add_argument("--status", choices=STATUSES)
    list_parser.add_argument("--area")

    next_parser = sub.add_parser("next", help="Print the next incomplete task.")
    next_parser.add_argument("--priority", choices=PRIORITIES)

    args = parser.parse_args()
    payload = _load(args.json)
    errors = _validate(payload)
    if errors:
        for error in errors:
            print(f"error: {error}", file=sys.stderr)
        return 1

    tasks = [task for task in payload["tasks"] if isinstance(task, dict)]
    if args.command == "validate":
        print(f"ok: {len(tasks)} tasks")
        return 0
    if args.command == "stats":
        _print_stats(payload)
        return 0
    if args.command == "render":
        render(payload, args.render_markdown or args.markdown)
        return 0
    if args.command == "list":
        for task in _filtered(
            tasks,
            priority=args.priority,
            status=args.status,
            area=args.area,
        ):
            print(
                f"{task['id']:10} {task['priority']} {task['status']:9} "
                f"{task['size']:2} {task['title']}"
            )
        return 0
    if args.command == "next":
        for task in tasks:
            if task.get("status") in {"done", "blocked"}:
                continue
            if args.priority and task.get("priority") != args.priority:
                continue
            print(
                f"{task['id']} [{task['priority']}/{task['size']}] {task['title']}\n"
                f"  deps: {', '.join(task.get('deps') or []) or 'none'}\n"
                f"  current: {task['current']}\n"
                f"  acceptance: {'; '.join(task.get('acceptance') or [])}"
            )
            return 0
        print("no incomplete task")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
