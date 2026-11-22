"""Download the PRTS snapshots used by the data audit.

The raw snapshots are large and third-party content, so they are kept under
``.external/`` and never committed.  This script records the URL and SHA-256 of
each download in ``manifest.json`` so an audit report can be reproduced.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

SOURCES = {
    "alliance_2nd_p2.json": (
        "https://static.prts.wiki/app/spdatabase/archive/alliance_2nd_p2.json"
    ),
    "character_table.json": (
        "https://torappu.prts.wiki/gamedata/latest/excel/character_table.json"
    ),
    "skill_table.json": "https://torappu.prts.wiki/gamedata/latest/excel/skill_table.json",
    "enemy_database.json": (
        "https://torappu.prts.wiki/gamedata/latest/levels/enemydata/enemy_database.json"
    ),
    # Current regulation data: used by `data check-update`; generated data is
    # never merged into a different version automatically.
    "activity_table.json": ("https://torappu.prts.wiki/gamedata/latest/excel/activity_table.json"),
}

MANIFEST = "manifest.json"


def _download(url: str, destination: Path) -> None:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "ark-gamer-data-audit/0.3.0"},
    )
    with urllib.request.urlopen(request, timeout=180) as response:
        destination.write_bytes(response.read())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(".external/prts-snapshots"),
        help="Directory for the downloaded snapshots (default: .external/prts-snapshots).",
    )
    parser.add_argument("--force", action="store_true", help="Re-download existing files.")
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    previous: dict[str, dict[str, object]] = {}
    manifest_path = args.out_dir / MANIFEST
    if manifest_path.exists():
        previous = json.loads(manifest_path.read_text(encoding="utf-8"))

    manifest: dict[str, dict[str, object]] = {}
    for name, url in SOURCES.items():
        destination = args.out_dir / name
        if args.force or not destination.exists():
            print(f"download {name} <- {url}", file=sys.stderr)
            _download(url, destination)
        payload = destination.read_bytes()
        digest = hashlib.sha256(payload).hexdigest()
        manifest[name] = {
            "url": url,
            "bytes": len(payload),
            "sha256": digest,
            "fetched_at": previous.get(name, {}).get("fetched_at") or datetime.now(UTC).isoformat(),
        }
        print(f"{name:26} {len(payload):>10} bytes  sha256={digest}")

    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"manifest: {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
