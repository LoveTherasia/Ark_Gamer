"""Advisory work-package leases shared by all git worktrees.

Locks live in ``.git/ark-locks`` so every worktree sees the same registry.
A lease is exclusive per package and per file set: two packages may run in
parallel only when their declared files do not overlap.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def _git_common_dir() -> Path:
    """The shared .git directory, also when ROOT is a linked worktree."""

    try:
        result = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ROOT / ".git"
    if result.returncode == 0 and result.stdout.strip():
        value = Path(result.stdout.strip())
        return value if value.is_absolute() else (ROOT / value).resolve()
    return ROOT / ".git"


LOCK_DIR = _git_common_dir() / "ark-locks"
GUARD = LOCK_DIR / ".registry"
DEFAULT_TTL = 1800


def _now() -> float:
    return time.time()


def _guard(timeout: float) -> None:
    deadline = time.monotonic() + timeout
    while True:
        try:
            GUARD.mkdir(parents=True, exist_ok=False)
            return
        except FileExistsError:
            if time.monotonic() >= deadline:
                raise TimeoutError("lock registry guard is busy") from None
            time.sleep(0.05)


def _unguard() -> None:
    shutil.rmtree(GUARD, ignore_errors=True)


def _normalize_files(files: list[str]) -> list[str]:
    result: list[str] = []
    for raw in files:
        value = raw.replace("\\", "/").strip()
        if value.startswith("./"):
            value = value[2:]
        if value and value not in result:
            result.append(value)
    return result


def _lease_path(package: str) -> Path:
    safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in package)
    return LOCK_DIR / f"{safe}.json"


def _read_lease(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _active_leases() -> list[dict[str, Any]]:
    active: list[dict[str, Any]] = []
    for path in LOCK_DIR.glob("*.json"):
        lease = _read_lease(path)
        if lease is None:
            path.unlink(missing_ok=True)
            continue
        ttl = float(lease.get("ttl_seconds") or DEFAULT_TTL)
        heartbeat = float(lease.get("heartbeat_at") or 0)
        if _now() - heartbeat > ttl:
            path.unlink(missing_ok=True)
            continue
        lease["_path"] = str(path)
        active.append(lease)
    return active


def _write_lease(lease: dict[str, Any]) -> None:
    path = Path(lease.pop("_path")) if "_path" in lease else _lease_path(str(lease["package"]))
    path.write_text(json.dumps(lease, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _conflict(
    active: list[dict[str, Any]], package: str, files: list[str]
) -> dict[str, Any] | None:
    wanted = set(files)
    for lease in active:
        if lease["package"] == package:
            return lease
        overlap = wanted & set(lease.get("files") or [])
        if overlap:
            return {**lease, "_overlap": sorted(overlap)}
    return None


def acquire(package: str, owner: str, files: list[str], ttl: int, wait: int, as_json: bool) -> int:
    files = _normalize_files(files)
    if not files:
        print("error: at least one --files path is required", file=sys.stderr)
        return 3
    LOCK_DIR.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + max(0, wait)
    delay = 0.5
    while True:
        _guard(5)
        try:
            active = _active_leases()
            same = next((item for item in active if item["package"] == package), None)
            if same is not None and same.get("owner") == owner:
                same["heartbeat_at"] = _now()
                same["files"] = files
                _write_lease(same)
                if as_json:
                    print(json.dumps({"acquired": True, "refreshed": True, "package": package}))
                else:
                    print(f"acquired(refresh) {package}")
                return 0
            conflict = _conflict(active, package, files)
            if conflict is None:
                lease = {
                    "package": package,
                    "owner": owner,
                    "files": files,
                    "acquired_at": _now(),
                    "heartbeat_at": _now(),
                    "ttl_seconds": max(30, ttl),
                }
                _write_lease(dict(lease, _path=str(_lease_path(package))))
                if as_json:
                    print(json.dumps({"acquired": True, "package": package, "files": files}))
                else:
                    print(f"acquired {package} ({len(files)} files)")
                return 0
        finally:
            _unguard()

        if time.monotonic() >= deadline:
            if as_json:
                print(json.dumps({"acquired": False, "conflict": conflict}, ensure_ascii=False))
            else:
                print(
                    f"locked: {conflict['package']} owned by {conflict.get('owner')} "
                    f"overlap={conflict.get('_overlap') or conflict.get('files')}",
                    file=sys.stderr,
                )
            return 2
        time.sleep(delay)
        delay = min(8.0, delay * 2)


def heartbeat(package: str, owner: str, ttl: int, as_json: bool) -> int:
    _guard(5)
    try:
        path = _lease_path(package)
        lease = _read_lease(path)
        if lease is None or lease.get("owner") != owner:
            print(f"error: no lease for {package} owned by {owner}", file=sys.stderr)
            return 3
        lease["heartbeat_at"] = _now()
        lease["ttl_seconds"] = max(30, ttl)
        path.write_text(json.dumps(lease, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if as_json:
            print(json.dumps({"package": package, "heartbeat": True}))
        else:
            print(f"heartbeat {package}")
        return 0
    finally:
        _unguard()


def release(package: str, owner: str, as_json: bool) -> int:
    _guard(5)
    try:
        path = _lease_path(package)
        lease = _read_lease(path)
        if lease is None:
            if as_json:
                print(json.dumps({"package": package, "released": False}))
            else:
                print(f"no lease: {package}")
            return 0
        if lease.get("owner") != owner:
            print(f"error: {package} is owned by {lease.get('owner')}", file=sys.stderr)
            return 3
        path.unlink(missing_ok=True)
        if as_json:
            print(json.dumps({"package": package, "released": True}))
        else:
            print(f"released {package}")
        return 0
    finally:
        _unguard()


def status(as_json: bool) -> int:
    LOCK_DIR.mkdir(parents=True, exist_ok=True)
    _guard(5)
    try:
        active = _active_leases()
    finally:
        _unguard()
    if as_json:
        print(json.dumps(active, ensure_ascii=False, indent=2))
    elif not active:
        print("no active leases")
    else:
        for lease in active:
            print(
                f"{lease['package']} owner={lease.get('owner')} "
                f"files={len(lease.get('files') or [])} ttl={lease.get('ttl_seconds')}"
            )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    sub = parser.add_subparsers(dest="command", required=True)

    acquire_parser = sub.add_parser("acquire")
    acquire_parser.add_argument("--package", required=True)
    acquire_parser.add_argument("--owner", required=True)
    acquire_parser.add_argument("--files", nargs="+", required=True)
    acquire_parser.add_argument("--ttl", type=int, default=DEFAULT_TTL)
    acquire_parser.add_argument("--wait", type=int, default=0)

    heartbeat_parser = sub.add_parser("heartbeat")
    heartbeat_parser.add_argument("--package", required=True)
    heartbeat_parser.add_argument("--owner", required=True)
    heartbeat_parser.add_argument("--ttl", type=int, default=DEFAULT_TTL)

    release_parser = sub.add_parser("release")
    release_parser.add_argument("--package", required=True)
    release_parser.add_argument("--owner", required=True)

    sub.add_parser("status")

    args = parser.parse_args()
    if args.command == "acquire":
        return acquire(args.package, args.owner, args.files, args.ttl, args.wait, args.json)
    if args.command == "heartbeat":
        return heartbeat(args.package, args.owner, args.ttl, args.json)
    if args.command == "release":
        return release(args.package, args.owner, args.json)
    return status(args.json)


if __name__ == "__main__":
    raise SystemExit(main())
