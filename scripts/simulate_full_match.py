#!/usr/bin/env python3
"""Run a deterministic 14-round battle chain through real wave data.

This is an offline full-match smoke test, not a real shop/room replay: it
chains the 14 normal-mode wave templates, places a fixed operator roster on
each route, and carries life/kills/leaks between rounds.

python scripts/simulate_full_match.py
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ark_gamer.data import load_stronghold_data
from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.wave_scenario import build_wave_scenario

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / ".external" / "Stronghold-Protocol-033" / "data"
DEFAULT_OUT = ROOT / "data" / "processed" / "sim_eval" / "full-match.json"

OPERATORS = [
    "chess_char_6_01_a",
    "chess_char_6_02_a",
    "chess_char_6_03_a",
    "chess_char_6_04_a",
    "chess_char_6_06_a",
    "chess_char_6_07_a",
    "chess_char_6_12_a",
    "chess_char_6_15_a",
]


def _placements(data, wave: dict) -> list[tuple[str, GridPosition, str]]:
    routes = [r for r in wave.get("routes") or [] if isinstance(r, dict)]
    points: list[GridPosition] = []
    for route in routes:
        start = route.get("start")
        end = route.get("end")
        if not isinstance(start, list) or not isinstance(end, list):
            continue
        for fraction in (0.2, 0.35, 0.5, 0.65, 0.8):
            row = round(int(start[0]) + (int(end[0]) - int(start[0])) * fraction)
            col = round(int(start[1]) + (int(end[1]) - int(start[1])) * fraction)
            tile = GridPosition(row=row, col=col)
            if tile.key() not in {point.key() for point in points}:
                points.append(tile)
    if not points:
        points = [GridPosition(row=9, col=5)]
    result = []
    for index, operator_id in enumerate(OPERATORS):
        tile = points[index % len(points)]
        # Place at most one operator on a tile; rotate to the next free path tile.
        attempts = 0
        while tile.key() in {item[1].key() for item in result} and attempts < 8:
            tile = GridPosition(row=tile.row, col=max(0, tile.col - 1))
            attempts += 1
        result.append((operator_id, tile, "RIGHT"))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--mode", default="mode_single_normal")
    parser.add_argument("--rounds", type=int, default=14)
    parser.add_argument("--life", type=int, default=28)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    data = load_stronghold_data(args.data_dir)
    mode = (data.config.get("modes") or {}).get(args.mode) or {}
    rounds = mode.get("rounds") or {}
    simulator = DeterministicBattleSimulator()
    life = args.life
    history = []
    for round_number in range(1, args.rounds + 1):
        row = rounds.get(str(round_number)) or {}
        wave_id = str(row.get("template") or "")
        wave = data.waves.get(wave_id)
        if not isinstance(wave, dict):
            history.append({"round": round_number, "wave": wave_id, "error": "missing wave"})
            break
        scenario = build_wave_scenario(
            args.data_dir,
            wave_id,
            _placements(data, wave),
            mode_id=args.mode,
            round_number=round_number,
            life=max(1, life),
            apply_effects=True,
        )
        result = simulator.simulate_scenario(scenario, seed=1000 + round_number)
        kills = sum(event.count for event in result.kills)
        leaks = sum(event.count for event in result.leaks)
        life = max(0, life - result.hp_lost)
        history.append(
            {
                "round": round_number,
                "wave": wave_id,
                "kills": kills,
                "leaks": leaks,
                "hp_lost": result.hp_lost,
                "surviving": result.surviving_enemies,
                "life": life,
                "applied_effects": result.applied_effects,
                "outcome": result.outcome.value,
            }
        )
        if life <= 0:
            break

    report = {
        "mode": args.mode,
        "rounds_requested": args.rounds,
        "rounds_played": len(history),
        "life_remaining": life,
        "history": history,
        "notes": [
            "offline battle-chain smoke, not a real shop/room replay",
            "fixed operator roster; no purchases, merges or equipment economy",
            "waves come from config.modes[mode].rounds[].template",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for item in history:
        print(
            f"round {item.get('round')}: wave={item.get('wave')} "
            f"kills={item.get('kills')} leaks={item.get('leaks')} "
            f"hp_lost={item.get('hp_lost')} surviving={item.get('surviving')} "
            f"life={item.get('life')} effects={item.get('applied_effects')}"
        )
    print(f"rounds_played={len(history)} life_remaining={life}")
    print(f"wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
