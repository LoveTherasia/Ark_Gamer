#!/usr/bin/env python3
"""Compare the Python core simulator with a real stronghold battle result.

python scripts/calibrate_simulator.py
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
DEFAULT_OUT = ROOT / "data" / "processed" / "sim_eval" / "calibration-effects.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observation", type=Path, default=DEFAULT_OBS)
    parser.add_argument("--battle", type=Path, default=DEFAULT_BATTLE)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    parser.add_argument(
        "--manual-cast-at",
        type=float,
        default=None,
        help="Force all selected manual skills to cast at this battle second (diagnostic).",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    simulator = DeterministicBattleSimulator()
    baseline_scenario = build_scenario_from_files(
        args.observation,
        args.data_dir,
        apply_effects=False,
    )
    effects_scenario = build_scenario_from_files(
        args.observation,
        args.data_dir,
        apply_effects=True,
    )
    if args.manual_cast_at is not None:
        effects_scenario.auto_cast_skills = False
        for operator in effects_scenario.operators:
            for skill in operator.skills:
                skill.cast_at_s = args.manual_cast_at
    baseline = simulator.simulate_scenario(baseline_scenario, seed=1)
    effects = simulator.simulate_scenario(effects_scenario, seed=1)
    battle = json.loads(args.battle.read_text(encoding="utf-8"))
    real = battle.get("lastResult") or {}

    def summary(result):
        return {
            "kills": sum(event.count for event in result.kills),
            "leaks": sum(event.count for event in result.leaks),
            "hp_lost": result.hp_lost,
            "damage_by_type": result.damage_by_type,
            "applied_effects": result.applied_effects,
            "result": result.model_dump(mode="json"),
        }

    baseline_summary = summary(baseline)
    effects_summary = summary(effects)
    real_kills = int(real.get("killed") or 0)
    real_total = int(real.get("total") or 0)
    real_leaks = max(0, real_total - real_kills)
    report = {
        "scenario": effects_scenario.model_dump(mode="json"),
        "predicted_baseline": baseline_summary,
        "predicted_effects": effects_summary,
        "real": real,
        "real_report": battle.get("report"),
        "deltas": {
            "baseline_kills": baseline_summary["kills"] - real_kills,
            "effects_kills": effects_summary["kills"] - real_kills,
            "baseline_leaks": baseline_summary["leaks"] - real_leaks,
            "effects_leaks": effects_summary["leaks"] - real_leaks,
            "baseline_hp_lost": baseline_summary["hp_lost"],
            "effects_hp_lost": effects_summary["hp_lost"],
        },
        "notes": [
            "baseline: stored talents/skills/bonds/equipment intentionally disabled",
            "effects: numeric talents/equipment/bonds/band and selected skill from real data",
            "enemy abilities/stuns/projectiles/map devices are still not modeled",
            "real result comes from the same paired observation",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        "baseline:",
        f"kills={baseline_summary['kills']}",
        f"leaks={baseline_summary['leaks']}",
        f"hp_lost={baseline_summary['hp_lost']}",
    )
    print(
        "effects: ",
        f"kills={effects_summary['kills']}",
        f"leaks={effects_summary['leaks']}",
        f"hp_lost={effects_summary['hp_lost']}",
        f"damage={effects_summary['damage_by_type']}",
        f"applied={effects_summary['applied_effects']}",
    )
    print(
        "real:    ",
        f"kills={real_kills}",
        f"total={real_total}",
        f"reason={real.get('reason')}",
        f"damage={(battle.get('report') or {}).get('damage_types')}",
    )
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
