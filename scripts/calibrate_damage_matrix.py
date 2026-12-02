#!/usr/bin/env python3
"""Compare the Python damage core with a saved upstream JS reference matrix.

The reference lives in ``tests/fixtures/upstream_damage_matrix.json`` and was
produced with Stronghold-Protocol's ``makeBattle(content:'none')`` on the flat
stage (route row 9, cols 10 → 2). This script is diagnostic: it never rewrites
game data. Use it after touching the attack timing / mitigation code.

python scripts/calibrate_damage_matrix.py
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ark_gamer.data import load_stronghold_data
from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.scenario import SimEnemy, SimScenario
from ark_gamer.simulator.wave_scenario import make_operator

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIXTURE = ROOT / "tests" / "fixtures" / "upstream_damage_matrix.json"
DEFAULT_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data"
DEFAULT_OUT = ROOT / "data" / "processed" / "calibration" / "damage-matrix.json"


def _route(spec: dict) -> list[GridPosition]:
    row = int(spec["row"])
    return [
        GridPosition(row=row, col=col)
        for col in range(int(spec["start_col"]), int(spec["end_col"]) - 1, -1)
    ]


def run_case(data, route, case: dict) -> dict:
    stats = data.enemies[case["enemy"]]["stats"]
    operator = make_operator(
        data,
        case["op"],
        GridPosition(row=int(case["row"]), col=int(case["col"])),
        case["dir"],
        apply_effects=False,
    )
    enemy = SimEnemy(
        enemy_id=case["enemy"],
        hp=float(stats["maxHp"]),
        atk=float(stats["atk"]),
        defense=float(stats["def"]),
        res=float(stats["res"]),
        speed=float(stats["moveSpeed"]),
        attack_interval=float(stats["bat"]),
        count=int(case["count"]),
        spawn_interval_s=float(case["interval"]),
        path=route,
    )
    scenario = SimScenario(
        scenario_id=case["name"],
        life=28,
        max_time_s=40,
        operators=[operator],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    expected = case["expected"]
    expected_damage = {str(k): float(v) for k, v in expected["damage_by_type"].items()}
    damage_by_type = {str(k): float(v) for k, v in result.damage_by_type.items()}
    total = sum(damage_by_type.values())
    error = total - float(expected["damage"])
    type_error = sum(
        abs(damage_by_type.get(key, 0.0) - value) for key, value in expected_damage.items()
    ) + sum(abs(value) for key, value in damage_by_type.items() if key not in expected_damage)
    return {
        "name": case["name"],
        "expected": expected,
        "predicted": {
            "kills": sum(event.count for event in result.kills),
            "leaks_plus_survivors": sum(event.count for event in result.leaks)
            + result.surviving_enemies,
            "damage": round(total, 3),
            "damage_by_type": damage_by_type,
            "attacks": next(
                (stats.attacks for stats in result.unit_stats if stats.side == "operator"),
                0,
            ),
        },
        "damage_error": round(error, 3),
        "type_error": round(type_error, 3),
        "strict": bool(case.get("strict")),
        "ok": (
            sum(event.count for event in result.kills) == expected["kills"]
            and sum(event.count for event in result.leaks) + result.surviving_enemies
            == expected["leaks"]
            and abs(error) <= (1.0 if case.get("strict") else float(case["damage_tolerance"]))
            and (
                not case.get("strict")
                or (
                    type_error <= 1.0
                    and next(
                        (stats.attacks for stats in result.unit_stats if stats.side == "operator"),
                        0,
                    )
                    == expected["attacks"]
                )
            )
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    if not args.fixture.exists():
        raise SystemExit(f"missing fixture: {args.fixture}")
    if not args.data_dir.exists():
        raise SystemExit(
            f"missing Stronghold data: {args.data_dir} "
            "(install upstream data under .external/ or pass --data-dir)"
        )
    payload = json.loads(args.fixture.read_text(encoding="utf-8"))
    data = load_stronghold_data(args.data_dir)
    route = _route(payload["route"])
    rows = [run_case(data, route, case) for case in payload["cases"]]

    header = (
        f"{'case':22} {'kills':>9} {'dmgJS':>9} {'dmgPY':>9} {'err':>8} {'atk PY/JS':>10} {'ok':>4}"
    )
    print(header)
    for row in rows:
        expected = row["expected"]
        predicted = row["predicted"]
        print(
            f"{row['name']:22} "
            f"{predicted['kills']:>2}/{expected['kills']:<2}   "
            f"{expected['damage']:>9.1f} {predicted['damage']:>9.1f} "
            f"{row['damage_error']:>8.1f} "
            f"{predicted['attacks']:>4}/{expected['attacks']:<4} "
            f"{'PASS' if row['ok'] else 'DIFF':>4}"
        )
    exact = sum(1 for row in rows if row["ok"])
    print(f"\n{exact}/{len(rows)} cases within tolerance")
    print(f"total absolute damage error: {sum(abs(row['damage_error']) for row in rows):.1f}")

    report = {
        "fixture": str(args.fixture),
        "data_dir": str(args.data_dir),
        "summary": {
            "cases": len(rows),
            "within_tolerance": exact,
            "total_abs_damage_error": round(sum(abs(row["damage_error"]) for row in rows), 3),
        },
        "cases": rows,
        "notes": [
            "reference: Stronghold-Protocol makeBattle(content:'none'), flat stage row 9",
            "strict cases require equal kills/leaks/per-type damage/attack count",
            "timing-edge cases allow one hit of damage drift but must keep the outcome",
            "upstream counts a surviving enemy as leaked at the time limit; "
            "Python reports it as surviving_enemies",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {args.output}")
    return 0 if exact == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
