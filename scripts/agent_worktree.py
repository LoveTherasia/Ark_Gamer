"""Prepare a worktree and a file lease for one work-package batch.

This is the orchestration helper for the DATA-01 work queue.  It creates a
git worktree, acquires a lease in ``.git/ark-locks`` through ``ark_lock.py``,
and writes a self-contained prompt for the child subagent.

Examples::

    python scripts/agent_worktree.py prepare --wp WP15_caledo_kit --owner child-wp15
    python scripts/agent_worktree.py status
    python scripts/agent_worktree.py cleanup --wp WP15_caledo_kit --owner child-wp15
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
QUEUE = ROOT / "docs" / "backlog" / "data01-work-queue.json"
WORKTREE_ROOT = ROOT / ".worktrees"
LOCK_SCRIPT = ROOT / "scripts" / "ark_lock.py"
PARENT_VENV = ROOT / ".venv"
PARENT_EXTERNAL = ROOT / ".external"
DEFAULT_TTL = 3600

WP_NOTES = {
    "WP15_caledo_kit": (
        "镜匠的官方 0.4.2 kit 在 "
        "`.external/Stronghold-Protocol-042/server/sim/content/kits/ops/ver-caledo.js`。"
        "把可表达的部分移植到 `src/ark_gamer/simulator/kits.py`，并补测试。"
        "不要编辑 `effect_coverage.py`；覆盖率由父智能体合并后统一更新。"
    ),
    "WP04_death_explosion_zone": (
        "`DeadBoom.interval` 目前 partial：`DeadBoom.attack_speed_add` 的额外 ASPD "
        "减益 tick 周期已读取，但重复施加上限/重新应用未建模。先读 "
        "`effects.py` 的 `_death_talent` 与 `deterministic.py` 的死亡爆炸循环，"
        "补最小语义和回归测试；如确实完整支持，再更新 `effect_coverage.py`。"
    ),
}


def _run(command: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=str(cwd or ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9._-]+", "-", value.lower()).strip("-")


def _link_dir(link: Path, target: Path) -> None:
    """Create a directory junction without copying the target."""

    if os.path.lexists(link) or not target.exists():
        return
    result = _run(["cmd", "/c", "mklink", "/J", str(link), str(target)])
    if result.returncode != 0:
        raise SystemExit(result.stderr or result.stdout)


def _unlink_dir(path: Path) -> None:
    """Remove a junction itself; never recurse into its target."""

    if not os.path.lexists(path):
        return
    is_junction = getattr(path, "is_junction", lambda: False)
    if not is_junction():
        raise SystemExit(f"refusing to remove non-junction path: {path}")
    _run(["cmd", "/c", "rmdir", str(path)])


def _load_queue() -> dict[str, Any]:
    return json.loads(QUEUE.read_text(encoding="utf-8"))


def _package(queue: dict[str, Any], wp_id: str) -> dict[str, Any]:
    for package in queue["work_packages"]:
        if package["id"] == wp_id:
            return package
    available = ", ".join(item["id"] for item in queue["work_packages"])
    raise SystemExit(f"unknown work package {wp_id!r}; available: {available}")


def _batch(package: dict[str, Any], batch_id: str | None) -> dict[str, Any]:
    if not batch_id:
        return package["batches"][0]
    for batch in package["batches"]:
        if batch["id"] == batch_id:
            return batch
    available = ", ".join(item["id"] for item in package["batches"])
    raise SystemExit(f"unknown batch {batch_id!r}; available: {available}")


def _prompt(
    *,
    package: dict[str, Any],
    batch: dict[str, Any],
    worktree: Path,
    branch: str,
    owner: str,
) -> str:
    keys = "\n".join(f"- `{key}`" for key in batch["keys"])
    files = "\n".join(f"- `{path}`" for path in package["lock_files"])
    note = WP_NOTES.get(package["id"], "")
    note_block = f"\n## 本批特别说明\n\n{note}\n" if note else ""
    return f"""# 子智能体任务：{package["id"]} / {batch["id"]}

## 工作目录

- 仓库 worktree：`{worktree}`
- 分支：`{branch}`
- 父仓库：`{ROOT}`
- 文件锁 package：`{package["id"]}`
- 文件锁 owner：`{owner}`
- 已挂接：`.venv`、`.external`（指向父仓库，供测试读取真实数据和依赖）
- 独立任务清单：`data/processed/tasklist-{owner}.json`

所有 shell 命令请在 worktree 目录下执行；所有 edit/read 使用 worktree 内的绝对路径。
不要修改父仓库或其他 worktree。

## 工作包

- 标题：{package["title"]}
- 批次：{batch["id"]}
- keys：{len(batch["keys"])}，entries：{batch["entries"]}

{keys}

## 允许修改的文件

{files}

不要修改此列表以外的文件。共享集成文件（`effect_coverage.py`、覆盖率基线、
`docs/backlog`）由父智能体串行更新；如果本 WP 没有锁定它们，就不要改动。

## 要求

1. 先读 worktree 根的 `AGENTS.md`，按仓库的任务清单/检查/提交规范工作。
2. 任务清单必须使用独立文件，命令统一追加：
   `--file data/processed/tasklist-{owner}.json`
   不得写父仓库默认的 `data/processed/tasklist.json`。
3. 只实现本批 key；不要顺手处理其他 WP。
4. 每个实现点都要有回归测试；优先复用现有测试文件。
5. 提交前运行：
   `powershell -NoProfile -ExecutionPolicy Bypass -File .\\scripts\\check.ps1`
6. 用中文提交，说明实现了哪些 key、验证了什么。
7. 提交后释放租约：
   `python scripts/ark_lock.py release --package {package["id"]} --owner {owner}`
8. 停止后续搜索/审计，直接报告：commit hash、改动文件、测试结果、未完成风险。
{note_block}"""


def prepare(args: argparse.Namespace) -> int:
    queue = _load_queue()
    package = _package(queue, args.wp)
    batch = _batch(package, args.batch)
    name = _slug(f"{package['id']}-{batch['id']}")
    worktree = WORKTREE_ROOT / name
    branch = f"agent/{name}"
    if worktree.exists():
        raise SystemExit(f"worktree already exists: {worktree}")

    WORKTREE_ROOT.mkdir(parents=True, exist_ok=True)
    result = _run(["git", "worktree", "add", "-b", branch, str(worktree), "HEAD"])
    if result.returncode != 0:
        raise SystemExit(result.stderr or result.stdout)
    _link_dir(worktree / ".venv", PARENT_VENV)
    _link_dir(worktree / ".external", PARENT_EXTERNAL)

    lease = _run(
        [
            sys.executable,
            str(LOCK_SCRIPT),
            "--json",
            "acquire",
            "--package",
            package["id"],
            "--owner",
            args.owner,
            "--files",
            *package["lock_files"],
            "--ttl",
            str(args.ttl),
        ]
    )
    if lease.returncode != 0:
        _unlink_dir(worktree / ".venv")
        _unlink_dir(worktree / ".external")
        _run(["git", "worktree", "remove", "--force", str(worktree)])
        raise SystemExit(lease.stderr or lease.stdout)

    prompt = _prompt(
        package=package,
        batch=batch,
        worktree=worktree,
        branch=branch,
        owner=args.owner,
    )
    prompts = WORKTREE_ROOT / "prompts"
    prompts.mkdir(parents=True, exist_ok=True)
    prompt_path = prompts / f"{name}.md"
    prompt_path.write_text(prompt, encoding="utf-8")
    payload = {
        "worktree": str(worktree),
        "branch": branch,
        "wp": package["id"],
        "batch": batch["id"],
        "keys": batch["keys"],
        "owner": args.owner,
        "lease": json.loads(lease.stdout) if lease.stdout.strip() else None,
        "prompt": str(prompt_path),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def status(_: argparse.Namespace) -> int:
    worktrees = _run(["git", "worktree", "list", "--porcelain"])
    leases = _run([sys.executable, str(LOCK_SCRIPT), "--json", "status"])
    print("## worktrees")
    print(worktrees.stdout.strip() or "(none)")
    print("## leases")
    print(leases.stdout.strip() or "(none)")
    return 0


def cleanup(args: argparse.Namespace) -> int:
    queue = _load_queue()
    package = _package(queue, args.wp)
    name = _slug(f"{package['id']}-{args.batch or package['batches'][0]['id']}")
    worktree = WORKTREE_ROOT / name
    if args.release:
        _run(
            [
                sys.executable,
                str(LOCK_SCRIPT),
                "release",
                "--package",
                package["id"],
                "--owner",
                args.owner,
            ]
        )
    if worktree.exists():
        # Junctions must be removed themselves first: ``git worktree remove``
        # would otherwise recurse into the parent .venv / .external targets.
        _unlink_dir(worktree / ".venv")
        _unlink_dir(worktree / ".external")
        result = _run(["git", "worktree", "remove", "--force", str(worktree)])
        if result.returncode != 0:
            raise SystemExit(result.stderr or result.stdout)
    print(json.dumps({"removed": str(worktree), "released": package["id"]}))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    prepare_parser = sub.add_parser("prepare")
    prepare_parser.add_argument("--wp", required=True)
    prepare_parser.add_argument("--batch", default=None)
    prepare_parser.add_argument("--owner", required=True)
    prepare_parser.add_argument("--ttl", type=int, default=DEFAULT_TTL)

    sub.add_parser("status")

    cleanup_parser = sub.add_parser("cleanup")
    cleanup_parser.add_argument("--wp", required=True)
    cleanup_parser.add_argument("--batch", default=None)
    cleanup_parser.add_argument("--owner", required=True)
    cleanup_parser.add_argument("--release", action="store_true")

    args = parser.parse_args()
    if args.command == "prepare":
        return prepare(args)
    if args.command == "cleanup":
        return cleanup(args)
    return status(args)


if __name__ == "__main__":
    raise SystemExit(main())
