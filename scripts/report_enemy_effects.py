#!/usr/bin/env python3
"""Report per-enemy skill/status parsing and engine support.

python scripts/report_enemy_effects.py
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ark_gamer.data import load_stronghold_data
from ark_gamer.simulator.effects import enemy_skills, enemy_talent_effects

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "data" / "processed" / "sim_eval" / "enemy-effects.json"


def skill_supported(skill) -> bool:
    return bool(
        skill.atk_scale != 1.0
        or skill.stun
        or skill.freeze
        or skill.sleep
        or skill.fear
        or skill.damage
        or skill.hit_times > 1
        or skill.atk_pct
        or skill.def_pct
        or skill.max_hp_pct
        or skill.attack_speed
        or skill.move_speed != 1.0
        or skill.damage_resistance
        or skill.heal_ratio
        or skill.summon_key is not None
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="生成数据目录；默认自动选择最新版本。",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    data = load_stronghold_data(args.data_dir)
    rows = []
    for enemy_id, raw in sorted(data.enemies.items()):
        if not isinstance(raw, dict):
            continue
        skills = enemy_skills(raw)
        talents = enemy_talent_effects(raw)
        statuses = sorted(
            {
                name
                for skill in skills
                for name, value in (
                    ("stun", skill.stun),
                    ("freeze", skill.freeze),
                    ("sleep", skill.sleep),
                    ("fear", skill.fear),
                )
                if value > 0
            }
        )
        supported = [skill for skill in skills if skill_supported(skill)]
        unsupported = [skill for skill in skills if not skill_supported(skill)]
        rows.append(
            {
                "enemy_id": enemy_id,
                "name": raw.get("name") or enemy_id,
                "skill_count": len(skills),
                "supported_skill_count": len(supported),
                "unsupported_skill_count": len(unsupported),
                "statuses": statuses,
                "talent_effects": len(talents),
                "unsupported_prefabs": sorted(
                    {skill.prefab_key or skill.skill_id for skill in unsupported}
                ),
                "unsupported_skills": [
                    {
                        "skill_id": skill.skill_id,
                        "prefab": skill.prefab_key,
                        "name": skill.name,
                    }
                    for skill in unsupported
                ],
            }
        )
    summary = {
        "enemies": len(rows),
        "with_skills": sum(1 for row in rows if row["skill_count"]),
        "with_supported_skills": sum(1 for row in rows if row["supported_skill_count"]),
        "with_statuses": sum(1 for row in rows if row["statuses"]),
        "with_talent_effects": sum(1 for row in rows if row["talent_effects"]),
        "skill_records": sum(row["skill_count"] for row in rows),
        "supported_skill_records": sum(row["supported_skill_count"] for row in rows),
        "unsupported_skill_records": sum(row["unsupported_skill_count"] for row in rows),
    }
    report = {
        "version": data.version.version_id,
        "mode": data.version.default_mode_id,
        "summary": summary,
        "enemies": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
