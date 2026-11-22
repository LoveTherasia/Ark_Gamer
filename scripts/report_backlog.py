#!/usr/bin/env python3
"""Regenerate the per-key / per-enemy backlog appendices.

The mechanism backlog in docs/backlog/missing-mechanics.md is curated by hand;
these CSVs keep the long tail complete without hand-copying hundreds of keys.

python scripts/report_backlog.py
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EFFECTS = ROOT / "data" / "processed" / "effect-coverage-act3.json"
DEFAULT_ENEMIES = ROOT / "data" / "processed" / "sim_eval" / "enemy-effects-act3.json"
DEFAULT_OUT = ROOT / "docs" / "backlog"


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SystemExit(
            f"missing {path}; run the coverage/effect reports first "
            "(data effect-coverage / scripts/report_enemy_effects.py)"
        ) from exc


def write_effect_keys(source: Path, destination: Path) -> int:
    payload = _read(source)
    rows = [
        row
        for row in payload.get("keys", [])
        if isinstance(row, dict) and row.get("status") in {"partial", "unsupported"}
    ]
    order = {"unsupported": 0, "partial": 1}
    rows.sort(
        key=lambda row: (
            order.get(str(row.get("status")), 9),
            -int(row.get("count") or 0),
            str(row.get("key") or ""),
        )
    )
    with destination.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["status", "key", "count", "sources"])
        for row in rows:
            writer.writerow(
                [
                    row.get("status"),
                    row.get("key"),
                    row.get("count"),
                    ";".join(str(item) for item in row.get("sources") or []),
                ]
            )
    return len(rows)


def write_enemy_skills(source: Path, destination: Path) -> int:
    payload = _read(source)
    rows: list[dict[str, Any]] = []
    for enemy in payload.get("enemies", []):
        if not isinstance(enemy, dict):
            continue
        skills = enemy.get("unsupported_skills")
        if isinstance(skills, list) and skills:
            for skill in skills:
                if isinstance(skill, dict):
                    rows.append(
                        {
                            "enemy_id": enemy.get("enemy_id"),
                            "enemy_name": enemy.get("name"),
                            "skill_id": skill.get("skill_id"),
                            "prefab": skill.get("prefab"),
                            "skill_name": skill.get("name"),
                            "statuses": ";".join(str(item) for item in enemy.get("statuses") or []),
                        }
                    )
            continue
        for prefab in enemy.get("unsupported_prefabs") or []:
            rows.append(
                {
                    "enemy_id": enemy.get("enemy_id"),
                    "enemy_name": enemy.get("name"),
                    "skill_id": None,
                    "prefab": prefab,
                    "skill_name": None,
                    "statuses": ";".join(str(item) for item in enemy.get("statuses") or []),
                }
            )
    rows.sort(key=lambda row: (str(row.get("enemy_id")), str(row.get("prefab"))))
    with destination.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["enemy_id", "enemy_name", "skill_id", "prefab", "skill_name", "statuses"])
        for row in rows:
            writer.writerow(
                [
                    row.get("enemy_id"),
                    row.get("enemy_name"),
                    row.get("skill_id"),
                    row.get("prefab"),
                    row.get("skill_name"),
                    row.get("statuses"),
                ]
            )
    return len(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--effects", type=Path, default=DEFAULT_EFFECTS)
    parser.add_argument("--enemies", type=Path, default=DEFAULT_ENEMIES)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    effect_rows = write_effect_keys(args.effects, args.out_dir / "effect-keys-act3.csv")
    enemy_rows = write_enemy_skills(args.enemies, args.out_dir / "enemy-skill-records-act3.csv")
    print(f"effect keys: {effect_rows} -> {args.out_dir / 'effect-keys-act3.csv'}")
    print(f"enemy skills: {enemy_rows} -> {args.out_dir / 'enemy-skill-records-act3.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
