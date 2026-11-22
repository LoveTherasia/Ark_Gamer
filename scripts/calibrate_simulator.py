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
DEFAULT_OUT = ROOT / "data" / "processed" / "sim_eval" / "calibration.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observation", type=Path, default=DEFAULT_OBS)
    parser.add_argument("--battle", type=Path, default=DEFAULT_BATTLE)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    scenario = build_scenario_from_files(args.observation, args.data_dir)
    predicted = DeterministicBattleSimulator().simulate_scenario(scenario, seed=1)
    battle = json.loads(args.battle.read_text(encoding="utf-8"))
    real = battle.get("lastResult") or {}
    predicted_kills = sum(event.count for event in predicted.kills)
    predicted_leaks = sum(event.count for event in predicted.leaks)
    report = {
        "scenario": scenario.model_dump(mode="json"),
        "predicted": predicted.model_dump(mode="json"),
        "real": real,
        "deltas": {
            "kills": predicted_kills - int(real.get("killed") or 0),
            "leaks": predicted_leaks
            - max(0, int(real.get("total") or 0) - int(real.get("killed") or 0)),
            "hp_lost": predicted.hp_lost,
        },
        "notes": [
            "phase-1 core only: skills/talents/bonds/equipment/enemy abilities not modeled",
            "real result comes from the same paired observation",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        "predicted:",
        f"kills={predicted_kills}",
        f"leaks={predicted_leaks}",
        f"hp_lost={predicted.hp_lost}",
    )
    print(
        "real:     ",
        f"kills={real.get('killed')}",
        f"total={real.get('total')}",
        f"reason={real.get('reason')}",
    )
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
