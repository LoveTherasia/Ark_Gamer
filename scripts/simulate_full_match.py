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
from ark_gamer.simulator.enemy_generator import build_generated_wave, setup_match_waves
from ark_gamer.simulator.wave_scenario import build_wave_scenario

ROOT = Path(__file__).resolve().parents[1]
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


def _expand_route(route: dict) -> list[GridPosition]:
    start = route.get("start")
    end = route.get("end")
    if not isinstance(start, list) or not isinstance(end, list):
        return []
    points = [start, *(route.get("checkpoints") or []), end]
    path: list[GridPosition] = []
    for index in range(len(points) - 1):
        row, col = int(points[index][0]), int(points[index][1])
        next_row, next_col = int(points[index + 1][0]), int(points[index + 1][1])
        if not path:
            path.append(GridPosition(row=row, col=col))
        while row != next_row:
            row += 1 if next_row > row else -1
            path.append(GridPosition(row=row, col=col))
        while col != next_col:
            col += 1 if next_col > col else -1
            path.append(GridPosition(row=row, col=col))
    return path


def _roster(data) -> list[str]:
    available = [operator for operator in OPERATORS if operator in data.chess]
    if available:
        return available
    return sorted(
        chess_id
        for chess_id, raw in data.chess.items()
        if isinstance(raw, dict) and str(raw.get("rarity") or "").upper() in {"6", "TIER_6"}
    )[: len(OPERATORS)]


def _placements(data, wave: dict) -> list[tuple[str, GridPosition, str]]:
    routes = [r for r in wave.get("routes") or [] if isinstance(r, dict)]
    paths = [path for path in (_expand_route(route) for route in routes) if len(path) >= 2]
    if not paths:
        paths = [[GridPosition(row=9, col=10), GridPosition(row=9, col=2)]]

    counts: dict[str, int] = {}
    positions: dict[str, GridPosition] = {}
    directions: dict[str, str] = {}
    fractions: dict[str, float] = {}
    for path in paths:
        for index in range(1, len(path) - 1):
            tile = path[index]
            next_tile = path[index + 1]
            if tile.row < 0 or tile.col < 0:
                continue
            key = tile.key()
            counts[key] = counts.get(key, 0) + 1
            positions[key] = tile
            fractions[key] = max(fractions.get(key, 0.0), index / max(1, len(path) - 1))
            d_row = next_tile.row - tile.row
            d_col = next_tile.col - tile.col
            directions[key] = (
                "DOWN" if d_row > 0 else "UP" if d_row < 0 else "RIGHT" if d_col > 0 else "LEFT"
            )

    ranked = sorted(
        counts,
        key=lambda key: (counts[key], fractions.get(key, 0.0)),
        reverse=True,
    )
    roster = _roster(data)
    candidates = [
        (positions[key], directions[key])
        for key in ranked
        if 2 <= positions[key].row <= 18 and 2 <= positions[key].col <= 18
    ][: len(roster)]
    if not candidates:
        candidates = [(GridPosition(row=9, col=5), "RIGHT")]
    result = []
    for index, operator_id in enumerate(roster):
        tile, direction = candidates[index % len(candidates)]
        result.append((operator_id, tile, direction))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="生成数据目录；默认自动选择最新版本（当前为 act3autochess@V3_1）。",
    )
    parser.add_argument(
        "--mode",
        default=None,
        help=(
            "模式 ID；默认使用数据版本的默认单人模式"
            "（0.3.3: mode_single_normal，规程: mode_single_5）。"
        ),
    )
    parser.add_argument("--rounds", type=int, default=None)
    parser.add_argument("--life", type=int, default=28)
    parser.add_argument(
        "--match-seed",
        type=int,
        default=1,
        help="Match seed for the official enemy generator (default: 1).",
    )
    parser.add_argument(
        "--raw-waves",
        action="store_true",
        help="Use raw wave-template spawns instead of the seed generator.",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    data = load_stronghold_data(args.data_dir)
    mode_id = args.mode or data.version.default_mode_id
    if not mode_id:
        raise SystemExit("无法确定默认模式，请传 --mode")
    mode = (data.config.get("modes") or {}).get(mode_id) or {}
    rounds = mode.get("rounds") or {}
    total_rounds = args.rounds or int(mode.get("lastRound") or len(rounds) or 14)
    solo = str(mode.get("type") or "").upper() == "SINGLE"
    simulator = DeterministicBattleSimulator()
    setup = (
        None
        if args.raw_waves
        else setup_match_waves(data, args.match_seed, mode_id=mode_id, solo=solo)
    )
    life = args.life
    history = []
    for round_number in range(1, total_rounds + 1):
        row = rounds.get(str(round_number)) or {}
        if setup is not None:
            generated = build_generated_wave(data, setup, round_number)
            wave_id = generated.template_id or ""
        else:
            wave_id = str(row.get("template") or "")
            if not wave_id:
                boss_templates = row.get("bossTemplates") or {}
                if isinstance(boss_templates, dict) and boss_templates:
                    wave_id = str(next(iter(boss_templates.values())))
        wave = data.waves.get(wave_id)
        if not isinstance(wave, dict):
            history.append({"round": round_number, "wave": wave_id, "error": "missing wave"})
            break
        placements = _placements(data, wave)
        scenario = build_wave_scenario(
            args.data_dir,
            wave_id,
            placements,
            mode_id=mode_id,
            round_number=round_number,
            life=max(1, life),
            apply_effects=True,
            match_seed=None if args.raw_waves else args.match_seed,
            solo=solo,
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
        "version": data.version.version_id,
        "mode": mode_id,
        "match_seed": None if args.raw_waves else args.match_seed,
        "generator": "raw-waves" if args.raw_waves else "official-random-enemy-generater",
        "rounds_requested": total_rounds,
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
