#!/usr/bin/env python3
"""Run a real boss encounter end-to-end through the Python core.

This is a smoke test for the boss flow: shared HP pool, boss wave scenario,
BossEncounter fields, and the boss script hooks (e.g. Chimera/Doom data).

python scripts/verify_boss_flow.py
"""

from __future__ import annotations

import argparse
from pathlib import Path

from ark_gamer.data import load_stronghold_data
from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.boss import BossEncounter
from ark_gamer.simulator.multiplayer import FieldSpec

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--boss-id", default="boss_4")
    parser.add_argument("--round", type=int, default=14)
    parser.add_argument("--match-seed", type=int, default=4)
    args = parser.parse_args()

    data = load_stronghold_data(args.data_dir)
    roster = [
        chess_id
        for chess_id, raw in data.chess.items()
        if isinstance(raw, dict)
        and str(raw.get("rarity") or "").upper() in {"6", "TIER_6"}
        and str(raw.get("profession") or "").upper() in {"SNIPER", "CASTER"}
    ][:4]
    # Boss fields use rows 1..6; long-range operators can hit the boss from
    # spawn instead of waiting for it to reach the melee lane.
    tiles = [
        (GridPosition(row=2, col=8), "RIGHT"),
        (GridPosition(row=2, col=9), "RIGHT"),
        (GridPosition(row=3, col=8), "RIGHT"),
        (GridPosition(row=3, col=9), "RIGHT"),
    ]
    placements = [
        (chess_id, tile, direction)
        for (tile, direction), chess_id in zip(tiles, roster, strict=False)
    ]
    field = FieldSpec(player_id="p1", placements=placements, life=28)
    encounter = BossEncounter(
        args.data_dir,
        match_seed=args.match_seed,
        round_number=args.round,
        solo=True,
        boss_id=args.boss_id,
    )
    result = encounter.run([field])
    field_result = result.fields["p1"]
    print(f"boss={encounter.boss_id}")
    print(f"pool={result.pool.hp:.0f}/{result.pool.max_hp:.0f} dead={result.pool.dead}")
    print(
        "field:",
        f"damage={field_result.damage:.1f}",
        f"leaks={field_result.leaks}",
        f"lp_loss={field_result.lp_loss}",
        f"life_after={field_result.life_after}",
    )
    print(
        "applied:",
        sorted(
            event
            for event in field_result.result.events
            if event.startswith(("boss:", "enemy-skill:", "status:"))
        )[:12],
    )
    return 0 if field_result.damage >= 0 and result.pool.max_hp > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
