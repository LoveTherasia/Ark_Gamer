"""Reproducible version-data manifest: hashes, counts and source pin."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DATA_FILES = (
    "config.json",
    "chess.json",
    "enemies.json",
    "items.json",
    "bonds.json",
    "bosses.json",
    "waves.json",
    "stages.json",
    "garrisons.json",
    "bands.json",
    "effects.json",
    "tokens.json",
    "factions.json",
    "choices.json",
    "backups.json",
    "tuning.json",
)


@dataclass(frozen=True)
class ManifestMismatch:
    file: str
    reason: str


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _count_rows(filename: str, value: Any) -> int:
    if isinstance(value, dict):
        return len(value)
    if isinstance(value, list):
        return len(value)
    return 0


def build_manifest(
    data_dir: str | Path,
    *,
    version_id: str | None = None,
    commit: str | None = None,
) -> dict[str, Any]:
    root = Path(data_dir)
    config = json.loads((root / "config.json").read_text(encoding="utf-8"))
    version = (
        version_id or (config.get("version") or {}).get("id") or config.get("season") or "unknown"
    )
    files: dict[str, dict[str, Any]] = {}
    for name in DATA_FILES:
        path = root / name
        if not path.is_file():
            files[name] = {"present": False}
            continue
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            files[name] = {"present": True, "valid_json": False, "sha256": _sha256(path)}
            continue
        files[name] = {
            "present": True,
            "valid_json": True,
            "sha256": _sha256(path),
            "bytes": path.stat().st_size,
            "rows": _count_rows(name, value),
        }
    return {
        "version": str(version),
        "data_dir": str(root),
        "commit": commit or "",
        "files": files,
    }


def verify_manifest(
    data_dir: str | Path,
    manifest: dict[str, Any],
) -> list[ManifestMismatch]:
    root = Path(data_dir)
    expected_files = manifest.get("files") or {}
    mismatches: list[ManifestMismatch] = []
    for name in DATA_FILES:
        path = root / name
        expected = expected_files.get(name) or {}
        if not path.is_file():
            if expected.get("present", True):
                mismatches.append(ManifestMismatch(name, "missing"))
            continue
        if not expected.get("present"):
            mismatches.append(ManifestMismatch(name, "unexpected"))
            continue
        hash_value = _sha256(path)
        if hash_value != expected.get("sha256"):
            mismatches.append(ManifestMismatch(name, "sha256"))
    return mismatches


def load_manifest(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))
