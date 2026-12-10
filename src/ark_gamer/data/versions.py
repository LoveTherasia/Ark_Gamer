"""Version detection, mode resolution and data-directory discovery.

The project consumes generated Stronghold-Protocol data directories.  Each
directory carries a ``config.json`` with a ``season`` field, but older builds
do not carry the official sub-version (``V2_2``, ``V3_1``, ``V3_1_1``).  This module makes
that implicit information explicit so callers can say "use the current
official version" without hard-coding one directory or one mode id.

The registry below is intentionally small: it documents the versions this
repository has been tested against.  Unknown seasons still load (their family
is ``unknown`` and their mode resolution is config-driven), which is what lets
the update checker notice a future ``act4autochess`` without a code change.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..errors import DataValidationError

_REPO_ROOT = Path(__file__).resolve().parents[3]
if not (_REPO_ROOT / "pyproject.toml").is_file():
    _REPO_ROOT = Path.cwd()
_VERSION_RE = re.compile(r"(?i)(?:^|[-_/])v(\d+)[-_](\d+)(?:[-_](\d+))?(?:$|[-_/])")
_SUBVERSION_RE = re.compile(r"(?i)^v?(\d+)[_-](\d+)(?:[_-](\d+))?$")
_SEASON_RE = re.compile(r"(?i)(act\d+autochess)")

_FAMILIES = {
    "act1autochess": "covenant",
    "act2autochess": "covenant",
    "act3autochess": "regulation",
}

_LABELS = {
    "act1autochess@V1_1": "盟约·上半 V1_1",
    "act1autochess@V1_2": "盟约·上半 V1_2",
    "act2autochess@V2_1": "盟约·下半 V2_1",
    "act2autochess@V2_2": "盟约·下半 V2_2",
    "act3autochess@V3_1": "规程·序列Ⅰ",
    "act3autochess@V3_1_1": "规程·序列Ⅰ 调整1",
}

_FINAL_SUBVERSIONS = {
    "act1autochess": "V1_2",
    "act2autochess": "V2_2",
    "act3autochess": "V3_1_1",
}

_REQUIRED_FILES = (
    "config",
    "chess",
    "enemies",
    "items",
    "bonds",
    "bosses",
    "waves",
    "stages",
    "garrisons",
    "bands",
)

_DEFAULT_MODE_CANDIDATES = (
    "mode_single_normal",
    "mode_single_5",
    "mode_single_1",
)


@dataclass(frozen=True)
class GameVersion:
    """A detected official data version."""

    version_id: str
    season: str
    sub_version: str | None
    family: str
    label: str
    default_mode_id: str | None = None

    @property
    def is_known(self) -> bool:
        return self.version_id in _LABELS

    @property
    def sort_key(self) -> tuple[int, int, int, int]:
        return version_sort_key(self.version_id)


@dataclass(frozen=True)
class VersionCandidate:
    """One locally available data directory."""

    version: GameVersion
    data_dir: Path
    source: str


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DataValidationError(f"missing Stronghold data file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise DataValidationError(f"invalid JSON in {path}: {exc}") from exc


def season_family(season: str) -> str:
    """Return ``covenant`` / ``regulation`` / ``unknown`` for a season id."""

    return _FAMILIES.get(season, "unknown")


def normalize_sub_version(value: str | None) -> str | None:
    """Normalize ``3_1`` / ``V3_1`` / ``v3-1-1`` to ``V3_1`` / ``V3_1_1``."""

    if not value:
        return None
    match = _SUBVERSION_RE.match(str(value).strip())
    if not match:
        return str(value).strip()
    parts = [int(group) for group in match.groups() if group is not None]
    return "V" + "_".join(str(part) for part in parts)


def version_sort_key(version_id: str) -> tuple[int, int, int, int]:
    """A natural sort key for ids such as ``act3autochess@V3_1_1``.

    The fourth component distinguishes patch releases such as ``V3_1_1`` from
    their base version.  Unknown shapes sort before known ones; callers use
    this only for deciding which local directory is newest, never for
    correctness.
    """

    season_match = re.search(r"act(\d+)autochess", version_id, re.IGNORECASE)
    season = int(season_match.group(1)) if season_match else 0
    sub_match = re.search(r"@v?(\d+)[_-](\d+)(?:[_-](\d+))?", version_id, re.IGNORECASE)
    major = int(sub_match.group(1)) if sub_match else 0
    minor = int(sub_match.group(2)) if sub_match else 0
    patch = int(sub_match.group(3)) if sub_match and sub_match.group(3) else 0
    return season, major, minor, patch


def _sub_version_from_path(path: Path) -> str | None:
    for part in (path.name, path.parent.name):
        match = _VERSION_RE.search(part)
        if match:
            parts = [match.group(1), match.group(2)]
            if match.group(3) is not None:
                parts.append(match.group(3))
            return f"V{'_'.join(str(int(part)) for part in parts)}"
    return None


def _season_from_path(path: Path) -> str | None:
    for part in (path.name, path.parent.name):
        match = _SEASON_RE.search(part)
        if match:
            return match.group(1).lower()
    return None


def _default_mode_id(config: dict[str, Any]) -> str | None:
    modes = config.get("modes")
    if not isinstance(modes, dict) or not modes:
        return None
    for candidate in _DEFAULT_MODE_CANDIDATES:
        if candidate in modes:
            return candidate
    normal = [
        (str(mode_id), mode)
        for mode_id, mode in modes.items()
        if isinstance(mode, dict)
        and str(mode.get("type") or "").upper() == "SINGLE"
        and str(mode.get("difficulty") or "").upper() == "NORMAL"
    ]
    if normal:
        return min(normal, key=lambda item: (int(item[1].get("sortId") or 0), item[0]))[0]
    singles = [
        (str(mode_id), mode)
        for mode_id, mode in modes.items()
        if isinstance(mode, dict) and str(mode.get("type") or "").upper() == "SINGLE"
    ]
    if singles:
        return min(singles, key=lambda item: (int(item[1].get("sortId") or 0), item[0]))[0]
    return str(next(iter(modes)))


def detect_version(
    data_dir: str | Path,
    *,
    config: dict[str, Any] | None = None,
    version_id: str | None = None,
) -> GameVersion:
    """Detect the official version of one generated data directory.

    ``version_id`` is an optional override (for example
    ``act3autochess@V3_1_1``); when given it must agree with ``config.season``.
    Older builds lack a sub-version, so the known final sub-version is used as
    the fallback, and the directory name (``...-v3_1_1``) is checked first.
    """

    root = Path(data_dir)
    payload = config if config is not None else _read_json(root / "config.json")
    if not isinstance(payload, dict):
        raise DataValidationError(f"{root / 'config.json'} must contain a JSON object")

    explicit_season: str | None = None
    explicit_sub: str | None = None
    if version_id:
        raw_id = str(version_id).strip()
        if "@" in raw_id:
            explicit_season, explicit_sub = raw_id.split("@", 1)
        elif _SUBVERSION_RE.match(raw_id):
            explicit_sub = raw_id
        else:
            explicit_season = raw_id or None

    config_season = payload.get("season")
    season = str(config_season).strip() if isinstance(config_season, str) else ""
    if explicit_season and season and explicit_season != season:
        raise DataValidationError(
            f"requested version {version_id!r} but {root / 'config.json'} says season={season!r}"
        )
    season = season or (explicit_season or "") or (_season_from_path(root) or "")

    config_version = payload.get("version")
    if isinstance(config_version, dict):
        config_sub = config_version.get("id") or config_version.get("versionId")
    else:
        config_sub = config_version
    if isinstance(config_sub, str):
        if "@" in config_sub:
            # 0.4.0 writes the full id in config.version.id
            # ("act3autochess@V3_1"); only the suffix is the sub-version.
            config_sub = config_sub.split("@", 1)[1]
        if not _SUBVERSION_RE.match(config_sub):
            # Some builds write only the season id here ("act1autochess").
            config_sub = None
    sub_version = (
        normalize_sub_version(explicit_sub)
        or normalize_sub_version(config_sub if isinstance(config_sub, str) else None)
        or _sub_version_from_path(root)
        or _FINAL_SUBVERSIONS.get(season)
    )

    if not season:
        season = "unknown"
    canonical = f"{season}@{sub_version}" if sub_version else season
    family = season_family(season)
    label = _LABELS.get(canonical, season)
    return GameVersion(
        version_id=canonical,
        season=season,
        sub_version=sub_version,
        family=family,
        label=label,
        default_mode_id=_default_mode_id(payload),
    )


def resolve_mode_id(
    config: dict[str, Any],
    mode_id: str | None = None,
    *,
    difficulty: str | None = None,
    players: int = 1,
    version: GameVersion | None = None,
) -> str:
    """Resolve a mode id for a data set.

    - an explicit id that exists wins;
    - the legacy alias ``mode_single_normal`` maps to the version default when
      the data set has no such mode (0.4.0's 规程 ladder);
    - otherwise a difficulty (and player count) selects the first matching
      official mode, then the version default is used.
    """

    modes = config.get("modes")
    if not isinstance(modes, dict) or not modes:
        raise DataValidationError(f"unknown mode {mode_id!r}; config.json has no modes")
    known = ", ".join(sorted(str(key) for key in modes))
    if mode_id:
        if mode_id in modes:
            return mode_id
        if mode_id == "mode_single_normal":
            fallback = version.default_mode_id if version else _default_mode_id(config)
            if fallback and fallback in modes:
                return fallback
        raise DataValidationError(f"unknown mode {mode_id!r}; available: {known}")

    if difficulty:
        wanted_type = "MULTI" if players > 1 else "SINGLE"
        candidates = [
            (str(key), value)
            for key, value in modes.items()
            if isinstance(value, dict)
            and str(value.get("type") or "").upper() == wanted_type
            and str(value.get("difficulty") or "").upper() == difficulty.upper()
        ]
        if candidates:
            return min(
                candidates,
                key=lambda item: (int(item[1].get("sortId") or 0), item[0]),
            )[0]
        same_type = [
            (str(key), value)
            for key, value in modes.items()
            if isinstance(value, dict) and str(value.get("type") or "").upper() == wanted_type
        ]
        if same_type:
            return min(
                same_type,
                key=lambda item: (int(item[1].get("sortId") or 0), item[0]),
            )[0]

    if version and version.default_mode_id and version.default_mode_id in modes:
        return version.default_mode_id
    fallback = _default_mode_id(config)
    if fallback and fallback in modes:
        return fallback
    raise DataValidationError(f"cannot resolve a mode; available: {known}")


def _candidate_roots(root: Path | None = None) -> list[tuple[Path, str]]:
    base = Path(root) if root is not None else _REPO_ROOT
    roots = [
        (base / "data" / "versions", "local"),
        (base / ".external" / "Stronghold-Protocol" / "data" / "versions", "external-stronghold"),
        (base / ".external" / "Stronghold-Protocol" / "data", "external-stronghold"),
        (base / ".external" / "Stronghold-Protocol-033" / "data", "external-0.3.3"),
    ]
    if root is None:
        from ..config import get_settings

        configured = get_settings().stronghold_versions_dir
        if configured not in {item[0] for item in roots}:
            roots.insert(0, (configured, "configured"))
    return roots


def find_version_candidates(root: str | Path | None = None) -> list[VersionCandidate]:
    """Scan the conventional local/external locations for generated data."""

    base = Path(root) if root is not None else _REPO_ROOT
    found: list[VersionCandidate] = []
    seen: set[Path] = set()
    for directory, source in _candidate_roots(base):
        if not directory.is_dir():
            continue
        candidates = [directory] if (directory / "config.json").is_file() else []
        if not candidates:
            try:
                children = list(directory.iterdir())
            except OSError:
                continue
            candidates = sorted(
                (child for child in children if (child / "config.json").is_file()),
                key=lambda path: path.name,
            )
        for candidate in candidates:
            resolved = candidate.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            try:
                version = detect_version(candidate)
            except DataValidationError:
                continue
            found.append(VersionCandidate(version=version, data_dir=candidate, source=source))
    found.sort(key=lambda item: (item.version.sort_key, item.source == "local"), reverse=True)
    # Keep one directory per version (local/0.4.0 wins over the legacy copy).
    unique: list[VersionCandidate] = []
    seen_versions: set[str] = set()
    for item in found:
        if item.version.version_id in seen_versions:
            continue
        seen_versions.add(item.version.version_id)
        unique.append(item)
    return unique


def resolve_data_dir(
    data_dir: str | Path | None = None,
    *,
    version_id: str | None = None,
    root: str | Path | None = None,
) -> Path:
    """Resolve a data directory, preferring an explicit path and newest data.

    Explicit ``data_dir`` always wins.  When ``version_id`` is given, the
    matching local candidate is selected; otherwise the newest detected
    version is used (``act3autochess@V3_1_1`` over ``act2autochess@V2_2``).
    """

    if data_dir is not None:
        path = Path(data_dir)
        if not (path / "config.json").is_file():
            raise DataValidationError(f"not a Stronghold data directory: {path}")
        if version_id:
            detect_version(path, version_id=version_id)
        return path

    if root is None:
        from ..config import get_settings

        settings = get_settings()
        if settings.stronghold_data_dir is not None:
            configured = Path(settings.stronghold_data_dir)
            if not (configured / "config.json").is_file():
                raise DataValidationError(
                    f"ARK_GAMER_STRONGHOLD_DATA_DIR is not a data directory: {configured}"
                )
            if version_id:
                detect_version(configured, version_id=version_id)
            return configured
        version_id = version_id or settings.stronghold_version

    candidates = find_version_candidates(root)
    if version_id:
        matching = [
            item
            for item in candidates
            if item.version.version_id == version_id
            or item.version.season == version_id
            or item.version.sub_version == normalize_sub_version(version_id)
            or item.version.version_id.startswith(f"{version_id}@")
        ]
        if not matching:
            available = ", ".join(item.version.version_id for item in candidates) or "none"
            raise DataValidationError(
                f"no local data for version {version_id!r}; available: {available}"
            )
        return matching[0].data_dir

    if not candidates:
        raise DataValidationError(
            "no Stronghold data directory found; set ARK_GAMER_STRONGHOLD_DATA_DIR, "
            "pass --data-dir, or place generated data under data/versions/ "
            "(expected 0.4.2: .external/Stronghold-Protocol/data/versions/"
            "act3autochess-v3_1_1)"
        )
    return candidates[0].data_dir


def required_data_files() -> tuple[str, ...]:
    """The core files every generated Stronghold data directory must carry."""

    return _REQUIRED_FILES
