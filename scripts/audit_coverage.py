"""Build a parent-level coverage audit for semantic-batch integration.

The normal coverage report is conservative at key level.  This audit keeps
that result, then identifies mixed-source keys and high-impact candidates that
the parent must verify against a runtime consumer before promotion.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from ark_gamer.simulator.effect_coverage import effect_coverage

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "docs" / "backlog" / "coverage-audit.json"
HIGH_IMPACT = {"damage", "element", "enemy-ai", "terrain", "band", "bond", "item"}


def _source_files() -> list[Path]:
    roots = [
        ROOT / "src" / "ark_gamer" / "simulator",
        ROOT / "src" / "ark_gamer" / "meta",
    ]
    return [path for root in roots for path in root.rglob("*.py")]


def _has_source_reference(key: str, files: list[Path]) -> bool:
    return any(key in path.read_text(encoding="utf-8") for path in files)


def build_audit(data_dir: Path | None = None) -> dict[str, Any]:
    report = effect_coverage(data_dir)
    files = _source_files()
    candidates: list[dict[str, Any]] = []
    for row in report["keys"]:
        if row["status"] not in {"partial", "unsupported"}:
            continue
        if not _has_source_reference(row["key"], files):
            continue
        candidates.append(
            {
                **row,
                "mixed_source": len(row["sources"]) > 1,
                "needs_record_consumer_check": True,
            }
        )
    candidates.sort(key=lambda row: (-row["count"], row["key"]))
    high_impact = [
        row for row in candidates if any(domain in row["key"].lower() for domain in HIGH_IMPACT)
    ]
    return {
        "schema": 1,
        "summary": report["summary"],
        "mixed_incomplete_keys": sum(
            1 for row in report["keys"] if row["status"] == "partial" and len(row["sources"]) > 1
        ),
        "source_referenced_candidates": len(candidates),
        "high_impact_candidates": len(high_impact),
        "candidates": candidates,
        "high_impact": high_impact,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    audit = build_audit(args.data_dir)
    args.output.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"mixed={audit['mixed_incomplete_keys']} "
        f"source-referenced={audit['source_referenced_candidates']} "
        f"high-impact={audit['high_impact_candidates']}"
    )
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
