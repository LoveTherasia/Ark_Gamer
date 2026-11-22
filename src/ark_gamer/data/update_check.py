"""Check local Stronghold data against the current official version.

The official ``activity_table.json`` is the source of truth for which season
and sub-version is live.  It has two historical shapes:

- ``activity.AUTOCHESS_SEASON.<season>`` (盟约, act1/act2)
- ``activity.AUTOCHESS.<season>.<version>`` (规程, act3+)

``autoChessData.versionInfoDict`` carries the start/end times and is preferred
when present.  The checker never edits data; it only reports whether the local
generated directory is current and whether its record counts still match the
official section.
"""

from __future__ import annotations

import json
import time
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..errors import DataValidationError
from .versions import (
    GameVersion,
    detect_version,
    find_version_candidates,
    normalize_sub_version,
    required_data_files,
    resolve_data_dir,
    version_sort_key,
)

PRTS_ACTIVITY_TABLE_URL = "https://torappu.prts.wiki/gamedata/latest/excel/activity_table.json"

# Official activity-table dict -> the count name used by StrongholdData.
_COUNT_FIELDS = {
    "charChessDataDict": "chess",
    "trapChessDataDict": "items",
    "bandDataListDict": "bands",
    "bondInfoDict": "bonds",
    "effectInfoDataDict": "effects",
    "bossInfoDict": "bosses",
    "specialEnemyInfoDict": "factions",
    # garrisonDataDict is not compared: garrisons.json intentionally contains
    # only garrisons referenced by chess/blackboards, not every official row.
}

# ``stages.json`` intentionally includes escaped levels while the official
# stage table does not, so it is not a safe count comparison.
_LOCAL_FILES = {
    "chess": "chess.json",
    "items": "items.json",
    "bands": "bands.json",
    "bonds": "bonds.json",
    "effects": "effects.json",
    "bosses": "bosses.json",
    "garrisons": "garrisons.json",
    "factions": "factions.json",
}


@dataclass(frozen=True)
class OfficialVersion:
    version_id: str
    season: str
    sub_version: str | None
    label: str
    start_time: int | None
    end_time: int | None
    period_type: str
    counts: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class UpdateFinding:
    check: str
    status: str
    summary: str
    local: str | int | None = None
    upstream: str | int | None = None


@dataclass(frozen=True)
class UpdateReport:
    status: str
    local: dict[str, Any]
    upstream: dict[str, Any]
    findings: tuple[UpdateFinding, ...]
    source: str
    checked_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "source": self.source,
            "checked_at": self.checked_at,
            "local": self.local,
            "upstream": self.upstream,
            "findings": [asdict(finding) for finding in self.findings],
        }

    def to_markdown(self) -> str:
        lines = [
            "# Stronghold data update check",
            "",
            f"- 结论：**{self.status}**",
            f"- 检查时间：{self.checked_at}",
            f"- 官方来源：`{self.source}`",
            (
                f"- 本地版本：`{self.local.get('version_id')}`"
                f"（{self.local.get('season')}，{self.local.get('data_dir')}）"
            ),
            (f"- 官方版本：`{self.upstream.get('version_id')}`（{self.upstream.get('season')}）"),
            "",
            "| 检查 | 状态 | 本地 | 官方 | 说明 |",
            "|---|---|---|---|---|",
        ]
        for finding in self.findings:
            lines.append(
                f"| {finding.check} | {finding.status} | {finding.local or ''} | "
                f"{finding.upstream or ''} | {finding.summary} |"
            )
        return "\n".join(lines) + "\n"


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DataValidationError(f"missing JSON file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise DataValidationError(f"invalid JSON in {path}: {exc}") from exc


def _int_or_none(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _section_for(
    activities: dict[str, Any],
    season: str,
    sub_version: str | None,
) -> dict[str, Any] | None:
    modern = activities.get("AUTOCHESS")
    if isinstance(modern, dict):
        versions = modern.get(season)
        if isinstance(versions, dict):
            if sub_version and isinstance(versions.get(sub_version), dict):
                return versions[sub_version]
            if len(versions) == 1:
                only = next(iter(versions.values()))
                if isinstance(only, dict):
                    return only
    legacy = activities.get("AUTOCHESS_SEASON")
    if isinstance(legacy, dict) and isinstance(legacy.get(season), dict):
        return legacy[season]
    return None


def _counts_from_section(section: dict[str, Any] | None) -> dict[str, int]:
    if not section:
        return {}
    counts: dict[str, int] = {}
    for field_name, count_name in _COUNT_FIELDS.items():
        value = section.get(field_name)
        if isinstance(value, (dict, list)):
            counts[count_name] = len(value)
    return counts


def _label_for(season: str, sub_version: str | None, season_name: Any) -> str:
    if isinstance(season_name, str) and season_name.strip():
        return f"{season_name.strip()} {sub_version or ''}".strip()
    return f"{season} {sub_version or ''}".strip()


def parse_activity_table(
    payload: dict[str, Any],
    *,
    source: str = "activity_table.json",
) -> list[OfficialVersion]:
    """Parse both the 盟约 and 规程 activity-table shapes."""

    if not isinstance(payload, dict):
        raise DataValidationError(f"{source} must be a JSON object")
    activities = payload.get("activity")
    if not isinstance(activities, dict):
        raise DataValidationError(f"{source} has no activity object")
    auto = payload.get("autoChessData")
    version_info = auto.get("versionInfoDict") if isinstance(auto, dict) else {}
    if not isinstance(version_info, dict):
        version_info = {}

    versions: dict[str, OfficialVersion] = {}

    def add(
        season: str,
        sub_version: str | None,
        *,
        label: Any = None,
        start_time: Any = None,
        end_time: Any = None,
        period_type: Any = "SEASON",
        section: dict[str, Any] | None = None,
    ) -> None:
        if not season:
            return
        sub = normalize_sub_version(sub_version)
        version_id = f"{season}@{sub}" if sub else season
        counts = _counts_from_section(section)
        existing = versions.get(version_id)
        if existing is not None and existing.counts and not counts:
            return
        versions[version_id] = OfficialVersion(
            version_id=version_id,
            season=season,
            sub_version=sub,
            label=_label_for(season, sub, label),
            start_time=_int_or_none(start_time),
            end_time=_int_or_none(end_time),
            period_type=str(period_type or "SEASON").upper(),
            counts=counts,
        )

    for key, info in version_info.items():
        if not isinstance(info, dict):
            continue
        season = info.get("activityId") or info.get("season")
        if not isinstance(season, str) or not season:
            continue
        sub = info.get("versionId") or key
        section = _section_for(activities, season, normalize_sub_version(str(sub)))
        add(
            season,
            str(sub) if sub else None,
            label=info.get("seasonName"),
            start_time=info.get("startTime"),
            end_time=info.get("endTime"),
            period_type=info.get("periodType") or "SEASON",
            section=section,
        )

    if not versions:
        legacy = activities.get("AUTOCHESS_SEASON")
        if isinstance(legacy, dict):
            for season, section in legacy.items():
                if not isinstance(season, str) or not isinstance(section, dict):
                    continue
                sub = section.get("version") or section.get("versionId")
                add(str(season), str(sub) if sub else None, section=section)
        modern = activities.get("AUTOCHESS")
        if isinstance(modern, dict):
            for season, sub_versions in modern.items():
                if not isinstance(season, str) or not isinstance(sub_versions, dict):
                    continue
                for sub, section in sub_versions.items():
                    if isinstance(section, dict):
                        add(str(season), str(sub), section=section)

    ordered = sorted(
        versions.values(),
        key=lambda item: (item.start_time or 0, version_sort_key(item.version_id)),
    )
    return ordered


def select_current_version(
    versions: list[OfficialVersion],
    *,
    now: datetime | None = None,
) -> OfficialVersion:
    """Select the active season/sub-version, else the newest known one."""

    if not versions:
        raise DataValidationError("official activity table has no autochess seasons")
    now_ts = int(now.timestamp()) if now is not None else int(time.time())
    active = [
        item
        for item in versions
        if item.period_type == "SEASON"
        and (item.start_time is None or item.start_time <= now_ts)
        and (item.end_time is None or now_ts < item.end_time)
    ]
    pool = active or versions
    return max(pool, key=lambda item: (item.start_time or 0, version_sort_key(item.version_id)))


def _local_snapshot(data_dir: Path) -> dict[str, Any]:
    config = _read_json(data_dir / "config.json")
    if not isinstance(config, dict):
        raise DataValidationError(f"{data_dir / 'config.json'} must be a JSON object")
    version = detect_version(data_dir, config=config)
    missing = [
        f"{name}.json"
        for name in required_data_files()
        if not (data_dir / f"{name}.json").is_file()
    ]
    counts: dict[str, int] = {}
    for count_name, file_name in _LOCAL_FILES.items():
        path = data_dir / file_name
        if not path.is_file():
            continue
        value = _read_json(path)
        if not isinstance(value, dict):
            continue
        if count_name == "factions" and isinstance(value.get("entries"), dict):
            counts[count_name] = len(value["entries"])
        else:
            counts[count_name] = len(value)
    return {
        "version_id": version.version_id,
        "season": version.season,
        "sub_version": version.sub_version,
        "family": version.family,
        "label": version.label,
        "default_mode_id": version.default_mode_id,
        "data_dir": str(data_dir),
        "counts": counts,
        "missing_files": missing,
    }


def resolve_activity_table(
    path: str | Path | None = None,
    *,
    fetch: bool = False,
    root: str | Path | None = None,
) -> Path:
    """Find or download the official activity table."""

    if path is not None:
        candidate = Path(path)
        if not candidate.is_file():
            raise DataValidationError(f"activity table does not exist: {candidate}")
        return candidate

    if root is None:
        from ..config import get_settings

        configured = get_settings().activity_table
        if configured is not None and Path(configured).is_file():
            return Path(configured)

    base = Path(root) if root is not None else Path(__file__).resolve().parents[3]
    if root is None and not (base / "pyproject.toml").is_file():
        base = Path.cwd()
    if fetch:
        destination = base / ".external" / "prts-snapshots" / "activity_table.json"
        destination.parent.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(
            PRTS_ACTIVITY_TABLE_URL,
            headers={"User-Agent": "ark-gamer-data-update/0.4.0"},
        )
        with urllib.request.urlopen(request, timeout=120) as response:
            payload = response.read()
        temporary = destination.with_suffix(".json.tmp")
        temporary.write_bytes(payload)
        temporary.replace(destination)
        return destination

    candidates = [
        base / ".external" / "prts-snapshots" / "activity_table.json",
        base / ".external" / "prts-activity-table.json",
        base / "excel" / "activity_table.json",
        base / "data" / "raw" / "activity_table.json",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise DataValidationError(
        "no activity_table.json found; pass --activity-table or run with --fetch "
        f"(expected cache: {base / '.external' / 'prts-snapshots' / 'activity_table.json'})"
    )


def _compare_versions(local: GameVersion, upstream: OfficialVersion) -> str:
    local_key = version_sort_key(local.version_id)
    upstream_key = version_sort_key(upstream.version_id)
    if local_key < upstream_key:
        return "outdated"
    if local_key > upstream_key:
        return "ahead"
    return "current"


def _local_candidate_for(
    upstream: OfficialVersion,
    *,
    root: str | Path | None = None,
) -> Path | None:
    for candidate in find_version_candidates(root):
        if candidate.version.version_id == upstream.version_id:
            return candidate.data_dir
    return None


def check_for_updates(
    data_dir: str | Path | None = None,
    activity_table: str | Path | None = None,
    *,
    now: datetime | None = None,
    fetch: bool = False,
    root: str | Path | None = None,
) -> UpdateReport:
    """Compare a local generated data directory with the official season."""

    local_dir = resolve_data_dir(data_dir, root=root)
    local = _local_snapshot(local_dir)
    local_version = detect_version(local_dir, config=_read_json(local_dir / "config.json"))
    source = resolve_activity_table(activity_table, fetch=fetch, root=root)
    payload = _read_json(source)
    official_versions = parse_activity_table(payload, source=str(source))
    upstream = select_current_version(official_versions, now=now)

    findings: list[UpdateFinding] = [
        UpdateFinding(
            check="local.version",
            status="info",
            summary=f"检测到本地数据版本 {local_version.version_id}",
            local=local_version.version_id,
        ),
        UpdateFinding(
            check="upstream.version",
            status="info",
            summary=f"官方当前赛季为 {upstream.version_id}",
            upstream=upstream.version_id,
        ),
    ]
    if local["missing_files"]:
        findings.append(
            UpdateFinding(
                check="local.files",
                status="fail",
                summary="缺少核心数据文件：" + ", ".join(local["missing_files"]),
                local=len(local["missing_files"]),
            )
        )
    else:
        findings.append(
            UpdateFinding(
                check="local.files",
                status="pass",
                summary="核心数据文件齐全",
            )
        )

    version_status = _compare_versions(local_version, upstream)
    findings.append(
        UpdateFinding(
            check="version.compare",
            status=(
                "pass"
                if version_status == "current"
                else "fail"
                if version_status in {"outdated", "ahead"}
                else "warn"
            ),
            summary=(
                "本地与官方版本一致"
                if version_status == "current"
                else f"本地版本 {local_version.version_id}，官方 {upstream.version_id}"
            ),
            local=local_version.version_id,
            upstream=upstream.version_id,
        )
    )

    count_mismatch = False
    for count_name, expected in sorted(upstream.counts.items()):
        actual = local["counts"].get(count_name)
        if actual is None:
            findings.append(
                UpdateFinding(
                    check=f"count.{count_name}",
                    status="warn",
                    summary="本地没有该记录集，无法比较",
                    upstream=expected,
                )
            )
            continue
        if actual == expected:
            findings.append(
                UpdateFinding(
                    check=f"count.{count_name}",
                    status="pass",
                    summary="数量一致",
                    local=actual,
                    upstream=expected,
                )
            )
        else:
            count_mismatch = True
            findings.append(
                UpdateFinding(
                    check=f"count.{count_name}",
                    status="fail",
                    summary="本地记录数与官方表不一致，数据可能需要重新生成",
                    local=actual,
                    upstream=expected,
                )
            )

    available = _local_candidate_for(upstream, root=root)
    findings.append(
        UpdateFinding(
            check="local.upstream_data",
            status="pass" if available else "warn",
            summary=(
                f"本地已有该版本生成数据：{available}"
                if available
                else "本地没有该版本生成数据；需要从 Stronghold-Protocol 生成或放入 data/versions/"
            ),
            local=str(available) if available else None,
        )
    )

    if local["missing_files"]:
        status = "error"
    elif version_status in {"outdated", "ahead"}:
        status = version_status
    elif count_mismatch:
        status = "data-mismatch"
    elif version_status == "current":
        status = "current"
    else:
        status = "unknown"

    return UpdateReport(
        status=status,
        local=local,
        upstream=upstream.to_dict(),
        findings=tuple(findings),
        source=str(source),
        checked_at=datetime.now(UTC).isoformat(),
    )
