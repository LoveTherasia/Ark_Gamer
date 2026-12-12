"""Build a complete work queue for the remaining effect-coverage keys.

Every ``partial`` / ``unsupported`` blackboard key is assigned to one work
package (WP01-WP15).  The queue is deterministic: re-running it on the same
coverage report produces the same assignment and batch split.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ark_gamer.data import load_stronghold_data
from ark_gamer.simulator.coverage_domains import key_domain
from ark_gamer.simulator.effect_coverage import effect_coverage

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_JSON = ROOT / "docs" / "backlog" / "data01-work-queue.json"
DEFAULT_MARKDOWN = ROOT / "docs" / "backlog" / "data01-work-queue.md"
BATCH_SIZE = 10

# Keys owned by the new V3_1_1 operator (镜匠 / char_4169_caledo).
_CALEDO_KEYS = {"hp_ratio_1", "hp_ratio_2"}

WP_DEFS: dict[str, dict[str, Any]] = {
    "WP01_boss_phase_machines": {
        "title": "Boss 阶段/形态状态机",
        "owner_paths": [
            "src/ark_gamer/simulator/effects.py",
            "src/ark_gamer/simulator/deterministic.py",
        ],
        "lock_files": [
            "src/ark_gamer/simulator/effects.py",
            "src/ark_gamer/simulator/effect_coverage.py",
            "tests/test_enemy_state_machines.py",
        ],
    },
    "WP02_conditional_enemy_stats": {
        "title": "条件敌人属性",
        "owner_paths": ["src/ark_gamer/simulator/effects.py"],
        "lock_files": [
            "src/ark_gamer/simulator/effects.py",
            "src/ark_gamer/simulator/effect_coverage.py",
            "tests/test_enemy_special_skills.py",
        ],
    },
    "WP03_summon_death_branch": {
        "title": "召唤/死亡分支",
        "owner_paths": [
            "src/ark_gamer/simulator/effects.py",
            "src/ark_gamer/simulator/token_spawns.py",
        ],
        "lock_files": [
            "src/ark_gamer/simulator/effects.py",
            "src/ark_gamer/simulator/effect_coverage.py",
            "tests/test_enemy_special_skills.py",
            "tests/test_tokens.py",
        ],
    },
    "WP04_death_explosion_zone": {
        "title": "死亡爆炸/持续区域",
        "owner_paths": [
            "src/ark_gamer/simulator/effects.py",
            "src/ark_gamer/simulator/deterministic.py",
        ],
        "lock_files": [
            "src/ark_gamer/simulator/effects.py",
            "src/ark_gamer/simulator/effect_coverage.py",
            "tests/test_effects_engine.py",
            "tests/test_enemy_special_skills.py",
        ],
    },
    "WP05_aura_element": {
        "title": "光环/元素",
        "owner_paths": [
            "src/ark_gamer/simulator/effects.py",
            "src/ark_gamer/simulator/deterministic.py",
        ],
        "lock_files": [
            "src/ark_gamer/simulator/effects.py",
            "src/ark_gamer/simulator/effect_coverage.py",
            "tests/test_effects_engine.py",
        ],
    },
    "WP06_enemy_on_hit": {
        "title": "敌人命中/爆头",
        "owner_paths": ["src/ark_gamer/simulator/effects.py"],
        "lock_files": [
            "src/ark_gamer/simulator/effects.py",
            "src/ark_gamer/simulator/effect_coverage.py",
            "tests/test_enemy_special_skills.py",
        ],
    },
    "WP07_bond_layers": {
        "title": "盟约层数/上阶效果",
        "owner_paths": ["src/ark_gamer/meta/bonds.py", "src/ark_gamer/meta/bond_hooks.py"],
        "lock_files": [
            "src/ark_gamer/meta/bonds.py",
            "src/ark_gamer/meta/bond_hooks.py",
            "tests/test_bond_hooks.py",
        ],
    },
    "WP08_item_mechanics": {
        "title": "装备机制",
        "owner_paths": ["src/ark_gamer/meta/items.py"],
        "lock_files": ["src/ark_gamer/meta/items.py", "tests/test_meta_items.py"],
    },
    "WP09_band_mechanics": {
        "title": "策略（band）机制",
        "owner_paths": [
            "src/ark_gamer/meta/band_hooks.py",
            "src/ark_gamer/meta/match.py",
            "src/ark_gamer/meta/bands.py",
        ],
        "lock_files": [
            "src/ark_gamer/meta/band_hooks.py",
            "src/ark_gamer/meta/match.py",
            "src/ark_gamer/meta/bands.py",
            "src/ark_gamer/data/band_keys.py",
            "tests/test_band_hooks.py",
            "tests/test_meta_match.py",
        ],
    },
    "WP10_terrain_devices": {
        "title": "地形/装置/弹道",
        "owner_paths": [
            "src/ark_gamer/simulator/battle_grid.py",
            "src/ark_gamer/simulator/deterministic.py",
        ],
        "lock_files": [
            "src/ark_gamer/simulator/battle_grid.py",
            "src/ark_gamer/simulator/deterministic.py",
            "tests/test_battle_grid.py",
        ],
    },
    "WP11_animation_display": {
        "title": "动画/表现型长尾",
        "owner_paths": ["src/ark_gamer/simulator/effect_coverage.py"],
        "lock_files": ["src/ark_gamer/simulator/effect_coverage.py"],
    },
    "WP12_enemy_ai_long_tail": {
        "title": "敌人 AI 长尾",
        "owner_paths": [
            "src/ark_gamer/simulator/effects.py",
            "src/ark_gamer/simulator/deterministic.py",
        ],
        "lock_files": [
            "src/ark_gamer/simulator/effects.py",
            "src/ark_gamer/simulator/effect_coverage.py",
            "tests/test_enemy_state_machines.py",
        ],
    },
    "WP13_operator_kits": {
        "title": "干员专属 kit",
        "owner_paths": ["src/ark_gamer/simulator/kits.py"],
        "lock_files": ["src/ark_gamer/simulator/kits.py", "tests/test_operator_kits.py"],
    },
    "WP14_generic_long_tail": {
        "title": "通用长尾",
        "owner_paths": ["src/ark_gamer/simulator/effects.py"],
        "lock_files": [
            "src/ark_gamer/simulator/effects.py",
            "src/ark_gamer/simulator/effect_coverage.py",
            "tests/test_effects_engine.py",
        ],
    },
    "WP15_caledo_kit": {
        "title": "镜匠 (char_4169_caledo) 专属 kit",
        "owner_paths": ["src/ark_gamer/simulator/kits.py"],
        "lock_files": ["src/ark_gamer/simulator/kits.py", "tests/test_operator_kits.py"],
    },
}


def assign_wp(key: str, sources: list[str]) -> str:
    """Deterministic WP assignment; order matters for shared prefixes."""

    lowered = key.lower()
    if key in _CALEDO_KEYS or "caledo" in lowered or "4169" in lowered:
        return "WP15_caledo_kit"
    if key.startswith(("Mode_", "SwitchMode")):
        return "WP01_boss_phase_machines"
    if key.startswith(("Passive.", "traitAbility")):
        return "WP02_conditional_enemy_stats"
    if lowered.startswith(("summon", "offset_bound")) or key.startswith(("Attack.", "DeadSpawn")):
        return "WP03_summon_death_branch"
    if key.startswith("DeadBoom."):
        return "WP04_death_explosion_zone"
    if lowered.startswith(("aura", "ep_")) or "aura" in lowered:
        return "WP05_aura_element"
    if lowered.startswith("shotbuff"):
        return "WP06_enemy_on_hit"
    # ``maxgold`` / ``mingold`` are band skill parameters
    # (``skill_gain_gold_cd_by_gold``), not equipment gold.
    if key in {"maxgold", "mingold"}:
        return "WP09_band_mechanics"
    domain = key_domain(key)
    if domain == "bond":
        return "WP07_bond_layers"
    if domain == "item":
        return "WP08_item_mechanics"
    if domain == "band":
        return "WP09_band_mechanics"
    if domain == "terrain":
        return "WP10_terrain_devices"
    if domain == "animation":
        return "WP11_animation_display"
    if domain == "enemy-ai":
        return "WP12_enemy_ai_long_tail"
    if any(source.startswith("chess") for source in sources):
        return "WP13_operator_kits"
    return "WP14_generic_long_tail"


def _batches(wp_id: str, keys: list[str], counts: dict[str, int]) -> list[dict[str, Any]]:
    batches: list[dict[str, Any]] = []
    for index in range(0, len(keys), BATCH_SIZE):
        chunk = keys[index : index + BATCH_SIZE]
        batches.append(
            {
                "id": f"{wp_id}-b{index // BATCH_SIZE + 1:02d}",
                "keys": chunk,
                "entries": sum(counts.get(key, 0) for key in chunk),
            }
        )
    return batches


def build_queue(data_dir: Path) -> dict[str, Any]:
    report = effect_coverage(data_dir)
    data = load_stronghold_data(data_dir)
    rows = [row for row in report["keys"] if row.get("status") in {"partial", "unsupported"}]
    counts = {str(row["key"]): int(row.get("count") or 0) for row in rows}
    statuses = {str(row["key"]): str(row["status"]) for row in rows}
    sources = {str(row["key"]): list(row.get("sources") or []) for row in rows}

    grouped: dict[str, list[str]] = {wp_id: [] for wp_id in WP_DEFS}
    for row in rows:
        key = str(row["key"])
        grouped[assign_wp(key, sources[key])].append(key)

    packages: list[dict[str, Any]] = []
    for wp_id, definition in WP_DEFS.items():
        keys = sorted(grouped[wp_id])
        packages.append(
            {
                "id": wp_id,
                "title": definition["title"],
                "keys": len(keys),
                "entries": sum(counts.get(key, 0) for key in keys),
                "status": dict(Counter(statuses[key] for key in keys)),
                "sources": dict(Counter(source for key in keys for source in sources[key])),
                "owner_paths": definition["owner_paths"],
                "lock_files": definition["lock_files"],
                "batches": _batches(wp_id, keys, counts),
                "key_list": keys,
            }
        )

    assigned = sum(package["keys"] for package in packages)
    if assigned != len(rows):
        raise SystemExit(f"queue assignment mismatch: {assigned} != {len(rows)}")

    return {
        "schema": 1,
        "version": data.version.version_id,
        "generated_at": datetime.now(UTC).date().isoformat(),
        "source": "data/processed/effect-coverage-act3.json",
        "summary": {
            "keys": len(rows),
            "entries": sum(counts.values()),
            "partial": sum(1 for row in rows if row["status"] == "partial"),
            "unsupported": sum(1 for row in rows if row["status"] == "unsupported"),
            "work_packages": len(packages),
            "batches": sum(len(package["batches"]) for package in packages),
            "batch_size": BATCH_SIZE,
        },
        "protocol": {
            "max_subagent_depth": 5,
            "worktree_root": ".worktrees",
            "lock_script": "scripts/ark_lock.py",
            "lease_package_field": "wp id",
            "merge_rule": "one WP per worktree; merge only after its tests pass",
            "shared_integration_files": [
                "src/ark_gamer/simulator/effect_coverage.py",
                "docs/backlog/coverage-baseline.json",
            ],
        },
        "work_packages": packages,
    }


def render_markdown(queue: dict[str, Any]) -> str:
    summary = queue["summary"]
    lines = [
        "# DATA-01 工作队列",
        "",
        f"> 由 `scripts/plan_workpackages.py` 从 {queue['source']} 生成；请勿手改。",
        "",
        f"- 数据版本：`{queue['version']}`",
        f"- 生成日期：{queue['generated_at']}",
        (
            f"- 待实现：{summary['keys']} keys / {summary['entries']} entries "
            f"(partial {summary['partial']}，unsupported {summary['unsupported']})"
        ),
        (
            f"- 工作包：{summary['work_packages']} 个，批次 {summary['batches']} 个，"
            f"每批最多 {summary['batch_size']} keys"
        ),
        "",
        "## 工作包",
        "",
        "| 工作包 | 标题 | keys | entries | partial | unsupported | 批次 | 锁定文件 |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for package in queue["work_packages"]:
        status = package["status"]
        lines.append(
            f"| `{package['id']}` | {package['title']} | {package['keys']} | "
            f"{package['entries']} | {status.get('partial', 0)} | "
            f"{status.get('unsupported', 0)} | {len(package['batches'])} | "
            f"{'<br>'.join(f'`{path}`' for path in package['lock_files'])} |"
        )
    lines.extend(
        [
            "",
            "## 批次",
            "",
            "| 批次 | WP | keys | entries | 示例 |",
            "|---|---|---:|---:|---|",
        ]
    )
    for package in queue["work_packages"]:
        for batch in package["batches"]:
            examples = ", ".join(f"`{key}`" for key in batch["keys"][:3])
            lines.append(
                f"| `{batch['id']}` | `{package['id']}` | {len(batch['keys'])} | "
                f"{batch['entries']} | {examples} |"
            )
    lines.extend(
        [
            "",
            "## 协议",
            "",
            f"- 子智能体树最大深度：{queue['protocol']['max_subagent_depth']}",
            f"- worktree 根目录：`{queue['protocol']['worktree_root']}`",
            f"- 文件锁：`{queue['protocol']['lock_script']}`，lease package = WP id",
            "- 每个 worktree 只处理一个 WP / 批次；合入前必须在该 worktree 跑针对性测试。",
            "- 共享集成文件（`effect_coverage.py`、覆盖率基线）由父智能体串行更新。",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=ROOT
        / ".external"
        / "Stronghold-Protocol"
        / "data"
        / "versions"
        / "act3autochess-v3_1_1",
    )
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON)
    parser.add_argument("--markdown", type=Path, default=DEFAULT_MARKDOWN)
    args = parser.parse_args()

    queue = build_queue(args.data_dir)
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(queue, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.markdown.write_text(render_markdown(queue), encoding="utf-8")
    print(json.dumps(queue["summary"], ensure_ascii=False))
    print(f"wrote {args.json}")
    print(f"wrote {args.markdown}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
