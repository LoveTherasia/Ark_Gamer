#!/usr/bin/env python3
"""Fit manual skill cast timing to a paired real battle's damage profile.

This is a diagnostic calibration, not a data overwrite. The real battle only
exposes aggregate damage types, so the fit is non-unique; the report states the
best timing and residual error.

python scripts/calibrate_damage_profile.py
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.stronghold_scenario import build_scenario_from_files

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OBS = ROOT / ".external" / "round-verification" / "precombat.observation.json"
DEFAULT_BATTLE = ROOT / ".external" / "round-verification" / "battle.raw.json"
DEFAULT_DATA = ROOT / ".external" / "Stronghold-Protocol-033" / "data"
DEFAULT_OUT = ROOT / "data" / "processed" / "sim_eval" / "damage-calibration.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observation", type=Path, default=DEFAULT_OBS)
    parser.add_argument("--battle", type=Path, default=DEFAULT_BATTLE)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--start", type=float, default=0.0)
    parser.add_argument("--end", type=float, default=50.0)
    parser.add_argument("--step", type=float, default=1.0)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    battle = json.loads(args.battle.read_text(encoding="utf-8"))
    real = battle.get("report") or {}
    real_damage = real.get("damage_types") or {}
    real_phys = float(real_damage.get("phys") or 0)
    real_arts = float(real_damage.get("arts") or 0)
    real_kills = int(real.get("killed") or 0)
    real_leaks = max(0, int(real.get("total") or 0) - real_kills)

    simulator = DeterministicBattleSimulator()
    base = build_scenario_from_files(
        args.observation,
        args.data_dir,
        apply_effects=True,
    )
    rows = []
    cast = args.start
    while cast <= args.end + 1e-9:
        scenario = base.model_copy(deep=True)
        scenario.auto_cast_skills = False
        for operator in scenario.operators:
            for skill in operator.skills:
                skill.cast_at_s = cast
        result = simulator.simulate_scenario(scenario, seed=1)
        damage = result.damage_by_type
        phys = float(damage.get("phys") or 0)
        arts = float(damage.get("arts") or 0)
        kills = sum(event.count for event in result.kills)
        leaks = sum(event.count for event in result.leaks)
        rows.append(
            {
                "cast_at_s": round(cast, 3),
                "kills": kills,
                "leaks": leaks,
                "phys": round(phys, 3),
                "arts": round(arts, 3),
                "phys_error": round(phys - real_phys, 3),
                "arts_error": round(arts - real_arts, 3),
                "abs_error": round(abs(phys - real_phys) + abs(arts - real_arts), 3),
                "valid_outcome": kills == real_kills and leaks == real_leaks,
            }
        )
        cast += args.step

    valid = [row for row in rows if row["valid_outcome"]]
    best = min(valid or rows, key=lambda row: row["abs_error"])
    report = {
        "real": {
            "kills": real_kills,
            "leaks": real_leaks,
            "phys": real_phys,
            "arts": real_arts,
        },
        "scan": rows,
        "best": best,
        "notes": [
            "manual cast timing is fitted to aggregate damage types; it is not unique",
            "the canonical skill spCost/duration are not modified",
            "use more detailed per-hit/per-second logs before treating this as a game rule",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        "real:",
        f"kills={real_kills}",
        f"leaks={real_leaks}",
        f"phys={real_phys:g}",
        f"arts={real_arts:g}",
    )
    print(
        "best:",
        f"cast_at={best['cast_at_s']}s",
        f"kills={best['kills']}",
        f"leaks={best['leaks']}",
        f"phys={best['phys']:g}",
        f"arts={best['arts']:g}",
        f"abs_error={best['abs_error']:g}",
    )
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
