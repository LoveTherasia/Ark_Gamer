"""Build or verify a version-data manifest.

python scripts/check_data_manifest.py --write
python scripts/check_data_manifest.py
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

from ark_gamer.data.manifest import build_manifest, load_manifest, verify_manifest
from ark_gamer.data.versions import resolve_data_dir

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "docs" / "backlog" / "data-manifest.json"


def _commit_pin(data_dir: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(data_dir), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    data_dir = resolve_data_dir(args.data_dir)
    manifest = build_manifest(data_dir, commit=_commit_pin(data_dir))
    if args.write:
        args.manifest.parent.mkdir(parents=True, exist_ok=True)
        args.manifest.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"wrote {args.manifest}")
        return 0
    if not args.manifest.is_file():
        print(f"missing manifest: {args.manifest}")
        return 1
    expected = load_manifest(args.manifest)
    mismatches = verify_manifest(data_dir, expected)
    if mismatches:
        for mismatch in mismatches:
            print(f"{mismatch.file}: {mismatch.reason}")
        return 1
    print(f"ok: {len(expected.get('files') or {})} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
