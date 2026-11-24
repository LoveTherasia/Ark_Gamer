"""Write docs/backlog/coverage-domains.json from the real effect coverage."""

from __future__ import annotations

import json
from pathlib import Path

from ark_gamer.simulator.coverage_domains import coverage_domains
from ark_gamer.simulator.effect_coverage import effect_coverage

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    report = effect_coverage()
    payload = {
        "summary": report["summary"],
        "domains": coverage_domains(report),
    }
    path = ROOT / "docs" / "backlog" / "coverage-domains.json"
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
