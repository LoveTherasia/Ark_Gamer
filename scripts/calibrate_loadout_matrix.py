#!/usr/bin/env python3
"""Compare equipment/bond effects with a saved upstream JS reference matrix.

The reference lives in ``tests/fixtures/upstream_loadout_matrix.json`` and was
produced with Stronghold-Protocol's ``makeBattle(content:'full')`` with the
generic operator kit injected, against a stationary training dummy. This script
is diagnostic: it never rewrites game data.

python scripts/calibrate_loadout_matrix.py
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ark_gamer.data import load_stronghold_data
from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.effects import bond_effect, equipment_effect
from ark_gamer.simulator.hooks import HookBus
from ark_gamer.simulator.scenario import SimEnemy, SimScenario
from ark_gamer.simulator.wave_scenario import make_operator

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIXTURE = ROOT / "tests" / "fixtures" / "upstream_loadout_matrix.json"
DEFAULT_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data"
DEFAULT_OUT = ROOT / "data" / "processed" / "calibration" / "loadout-matrix.json"


def _route() -> list[GridPosition]:
    return [GridPosition(row=9, col=col) for col in range(10, 1, -1)]


def run_case(data, payload: dict, case: dict) -> dict:
    dummy = payload["dummy"]
    operator = make_operator(
        data,
        case["op"],
        GridPosition(row=int(case["row"]), col=int(case["col"])),
        case["dir"],
        apply_effects=True,
    )
    for item_id in case.get("items") or []:
        effect = equipment_effect(data.items[item_id])
        if effect is not None:
            operator.equipment.append(effect)
    if case.get("bond"):
        effect = bond_effect(
            data.bonds[case["bond"]],
            layers=float(case.get("bond_layers", 1)),
            active=True,
            count=int(case.get("bond_count", 1)),
        )
        if effect is not None:
            operator.bonds.append(effect)

    enemy = SimEnemy(
        enemy_id="dummy",
        hp=float(dummy["hp"]),
        atk=float(case.get("dummy_atk", dummy["atk"])),
        defense=float(dummy["def"]),
        res=float(dummy["res"]),
        speed=float(case.get("dummy_speed", dummy["speed"])),
        attack_interval=float(dummy["bat"]),
        count=1,
        spawn_interval_s=0.0,
        path=_route(),
    )
    scenario = SimScenario(
        scenario_id=case["name"],
        life=28,
        max_time_s=float(payload["time_limit"]),
        auto_cast_skills=True,
        operators=[operator],
        enemies=[enemy],
    )
    bus = HookBus()
    casts = 0

    def on_skill_start(event) -> None:
        nonlocal casts
        casts += 1

    bus.on("skill_start", on_skill_start)
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7, hooks=bus)
    expected = case["expected"]
    expected_damage = {str(k): float(v) for k, v in expected["damage_by_type"].items()}
    damage_by_type = {str(k): float(v) for k, v in result.damage_by_type.items()}
    total = sum(damage_by_type.values())
    error = total - float(expected["damage"])
    type_error = sum(
        abs(damage_by_type.get(key, 0.0) - value) for key, value in expected_damage.items()
    ) + sum(abs(value) for key, value in damage_by_type.items() if key not in expected_damage)
    attacks = next(
        (stats.attacks for stats in result.unit_stats if stats.side == "operator"),
        0,
    )
    leaks = sum(event.count for event in result.leaks) + result.surviving_enemies
    tolerance = 1.0 if case.get("strict") else float(case["damage_tolerance"])
    strict_ok = not case.get("strict") or (
        type_error <= 1.0 and attacks == expected["attacks"] and casts == expected["casts"]
    )
    return {
        "name": case["name"],
        "expected": expected,
        "predicted": {
            "damage": round(total, 3),
            "damage_by_type": damage_by_type,
            "attacks": attacks,
            "casts": casts,
            "leaks_plus_survivors": leaks,
        },
        "damage_error": round(error, 3),
        "type_error": round(type_error, 3),
        "strict": bool(case.get("strict")),
        "ok": (
            abs(error) <= tolerance
            and strict_ok
            and leaks == expected["leaks"]
            and (casts >= 1 if expected["casts"] > 0 else casts == 0)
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
    rows = [run_case(data, payload, case) for case in payload["cases"]]

    print(
        f"{'case':22} {'dmgJS':>9} {'dmgPY':>9} {'err':>8} "
        f"{'casts PY/JS':>12} {'atk PY/JS':>11} {'ok':>4}"
    )
    for row in rows:
        expected = row["expected"]
        predicted = row["predicted"]
        print(
            f"{row['name']:22} {expected['damage']:>9.1f} {predicted['damage']:>9.1f} "
            f"{row['damage_error']:>8.1f} "
            f"{predicted['casts']:>5}/{expected['casts']:<5} "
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
            "reference: Stronghold-Protocol makeBattle(content:'full') with generic kits",
            "items and player.bonds are real data records; a stationary dummy isolates them",
            "strict cases require equal per-type damage, attack count and cast count",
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
