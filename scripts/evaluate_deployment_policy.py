#!/usr/bin/env python3
"""Evaluate deployment policies with the deterministic simulator.

python scripts/evaluate_deployment_policy.py --seeds 30
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ark_gamer.simulator.evaluation import evaluate_deployment_policy
from ark_gamer.simulator.stronghold_scenario import (
    build_scenario_from_files,
    melee_tiles_from_observation,
)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OBS = ROOT / ".external" / "round-verification" / "precombat.observation.json"
DEFAULT_DATA = ROOT / ".external" / "Stronghold-Protocol-033" / "data"
DEFAULT_OUT = ROOT / "data" / "processed" / "sim_eval" / "deployment_policy-effects.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observation", type=Path, default=DEFAULT_OBS)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--seeds", type=int, default=30)
    parser.add_argument(
        "--no-effects",
        action="store_true",
        help="Disable stored talents/skills/bonds/equipment for a baseline run.",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    if args.seeds < 1:
        parser.error("--seeds must be >= 1")

    raw = json.loads(args.observation.read_text(encoding="utf-8"))
    scenario = build_scenario_from_files(
        args.observation,
        args.data_dir,
        scenario_id="deployment-eval",
        apply_effects=not args.no_effects,
    )
    tiles = melee_tiles_from_observation(raw)
    result = evaluate_deployment_policy(
        scenario,
        tiles,
        seeds=range(1, args.seeds + 1),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    summary = result["summary"]
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
