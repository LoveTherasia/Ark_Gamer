#!/usr/bin/env python3
"""Run multi-operator / multi-route / gate scenarios on the Python core."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.wave_scenario import build_wave_scenario

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / ".external" / "Stronghold-Protocol-033" / "data"
DEFAULT_OUT = ROOT / "data" / "processed" / "sim_eval" / "wave_scenarios-effects.json"

LOWER = [
    ("chess_char_1_20_a", GridPosition(row=9, col=3), "RIGHT"),
    ("chess_char_1_09_a", GridPosition(row=10, col=4), "RIGHT"),
]
UPPER = [
    ("chess_char_1_20_a", GridPosition(row=12, col=7), "UP"),
    ("chess_char_1_09_a", GridPosition(row=11, col=7), "UP"),
]
SPLIT = [
    ("chess_char_1_20_a", GridPosition(row=9, col=3), "RIGHT"),
    ("chess_char_1_09_a", GridPosition(row=12, col=7), "UP"),
]
BOTH_LANES = [
    *LOWER,
    ("chess_char_1_12_a", GridPosition(row=9, col=8), "LEFT"),
    ("chess_char_1_01_a", GridPosition(row=12, col=7), "UP"),
]


def run_case(
    data_dir: Path,
    name: str,
    wave_id: str,
    round_number: int,
    placements,
    *,
    apply_effects: bool,
):
    scenario = build_wave_scenario(
        data_dir,
        wave_id,
        placements,
        mode_id="mode_single_normal",
        round_number=round_number,
        apply_effects=apply_effects,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=1)
    routes = sorted({enemy.path[0].key() for enemy in scenario.enemies})
    return {
        "name": name,
        "wave": wave_id,
        "round": round_number,
        "operators": len(scenario.operators),
        "enemies": sum(enemy.count for enemy in scenario.enemies),
        "routes": routes,
        "effects_enabled": apply_effects,
        "result": result.model_dump(mode="json"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    definitions = [
        ("wave1-single-lane-2ops", "act1autochess_01", 1, LOWER),
        ("wave5-lower-gate-2ops", "act1autochess_05", 5, LOWER),
        ("wave5-upper-gate-2ops", "act1autochess_05", 5, UPPER),
        ("wave5-split-gate-2ops", "act1autochess_05", 5, SPLIT),
        ("wave5-multi-route-4ops", "act1autochess_05", 5, BOTH_LANES),
    ]
    cases = []
    for name, wave_id, round_number, placements in definitions:
        baseline = run_case(
            args.data_dir,
            name,
            wave_id,
            round_number,
            placements,
            apply_effects=False,
        )
        effects = run_case(
            args.data_dir,
            name,
            wave_id,
            round_number,
            placements,
            apply_effects=True,
        )
        cases.append(
            {
                "name": name,
                "wave": wave_id,
                "round": round_number,
                "operators": baseline["operators"],
                "enemies": baseline["enemies"],
                "routes": baseline["routes"],
                "baseline": baseline["result"],
                "effects": effects["result"],
            }
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(cases, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    for case in cases:
        for label in ("baseline", "effects"):
            result = case[label]
            kills = sum(event["count"] for event in result["kills"])
            leaks = sum(event["count"] for event in result["leaks"])
            print(
                f"{case['name']} [{label}]: ops={case['operators']} enemies={case['enemies']} "
                f"routes={case['routes']} kills={kills} leaks={leaks} "
                f"surv={result['surviving_enemies']} hp_lost={result['hp_lost']} "
                f"effects={result['applied_effects']}"
            )
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
