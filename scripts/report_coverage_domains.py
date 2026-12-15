"""Write the effect-coverage baseline and domain breakdown from real data."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ark_gamer.simulator.coverage_domains import coverage_domains
from ark_gamer.simulator.effect_coverage import effect_coverage

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DOMAINS = ROOT / "docs" / "backlog" / "coverage-domains.json"
DEFAULT_BASELINE = ROOT / "docs" / "backlog" / "coverage-baseline.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="生成数据目录；默认自动选择最新版本。",
    )
    parser.add_argument("--domains", type=Path, default=DEFAULT_DOMAINS)
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    args = parser.parse_args()

    report = effect_coverage(args.data_dir)
    summary = report["summary"]
    domains_payload = {
        "summary": summary,
        "domains": coverage_domains(report),
    }
    args.domains.write_text(
        json.dumps(domains_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    args.baseline.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"keys={summary['keys']} entries={summary['entries']} "
        f"supported={summary['supported_keys']}/{summary['supported_entries']} "
        f"partial={summary['partial_keys']}/{summary['partial_entries']} "
        f"unsupported={summary['unsupported_keys']}/{summary['unsupported_entries']}"
    )
    print(
        "source-entry "
        f"supported={summary['source_supported_entries']} "
        f"partial={summary['source_partial_entries']} "
        f"unsupported={summary['source_unsupported_entries']}"
    )
    print(f"wrote {args.domains}")
    print(f"wrote {args.baseline}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
