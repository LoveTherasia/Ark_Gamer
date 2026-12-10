from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from ark_gamer.data.update_check import (
    check_for_updates,
    parse_activity_table,
    select_current_version,
)


def _write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _data_dir(
    tmp_path: Path,
    season: str = "act2autochess",
    sub_version: str | None = None,
) -> Path:
    data_dir = tmp_path / "data"
    modes = (
        {"mode_single_normal": {"type": "SINGLE", "difficulty": "NORMAL"}}
        if season == "act2autochess"
        else {"mode_single_5": {"type": "SINGLE", "difficulty": "NORMAL"}}
    )
    config: dict[str, object] = {"season": season, "modes": modes}
    if sub_version is None and season == "act3autochess":
        sub_version = "V3_1"
    if sub_version is not None:
        config["version"] = {"id": f"{season}@{sub_version}"}
    _write(data_dir / "config.json", config)
    for name in (
        "chess",
        "enemies",
        "items",
        "bonds",
        "bosses",
        "waves",
        "stages",
        "garrisons",
        "bands",
        "effects",
        "tokens",
    ):
        _write(data_dir / f"{name}.json", {})
    _write(data_dir / "factions.json", {"entries": {}})
    return data_dir


def _section(
    *,
    chess: int = 1,
    items: int = 1,
    bands: int = 2,
    bonds: int = 1,
    effects: int = 3,
    bosses: int = 1,
    factions: int = 1,
) -> dict[str, object]:
    return {
        "charChessDataDict": {f"c{i}": {} for i in range(chess)},
        "trapChessDataDict": {f"i{i}": {} for i in range(items)},
        "bandDataListDict": {f"b{i}": {} for i in range(bands)},
        "bondInfoDict": {f"o{i}": {} for i in range(bonds)},
        "effectInfoDataDict": {f"e{i}": {} for i in range(effects)},
        "bossInfoDict": {f"z{i}": {} for i in range(bosses)},
        "specialEnemyInfoDict": {f"s{i}": {} for i in range(factions)},
    }


def _activity(
    *seasons: tuple[str, str, int, dict[str, object]],
) -> dict[str, object]:
    version_info: dict[str, object] = {}
    modern: dict[str, object] = {}
    for season, sub, start, section in seasons:
        version_info[sub] = {
            "versionId": sub,
            "activityId": season,
            "seasonName": "规程" if season == "act3autochess" else "盟约",
            "startTime": start,
            "periodType": "SEASON",
        }
        modern.setdefault(season, {})[sub] = section
    return {
        "autoChessData": {"versionInfoDict": version_info},
        "activity": {"AUTOCHESS": modern},
    }


def test_parses_modern_and_selects_active_version(tmp_path: Path) -> None:
    payload = _activity(
        ("act2autochess", "V2_2", 100, _section()),
        ("act3autochess", "V3_1", 200, _section()),
    )
    versions = parse_activity_table(payload)
    assert [item.version_id for item in versions] == [
        "act2autochess@V2_2",
        "act3autochess@V3_1",
    ]
    current = select_current_version(
        versions,
        now=datetime.fromtimestamp(250, tz=UTC),
    )
    assert current.version_id == "act3autochess@V3_1"


def test_parses_three_part_subversion_and_selects_active_patch() -> None:
    payload = _activity(
        ("act3autochess", "V3_1", 200, _section()),
        ("act3autochess", "V3_1_1", 300, _section(chess=2)),
    )
    versions = parse_activity_table(payload)
    assert [item.version_id for item in versions] == [
        "act3autochess@V3_1",
        "act3autochess@V3_1_1",
    ]
    current = select_current_version(
        versions,
        now=datetime.fromtimestamp(400, tz=UTC),
    )
    assert current.version_id == "act3autochess@V3_1_1"
    assert current.counts["chess"] == 2


def test_parses_modern_table_without_version_info(tmp_path: Path) -> None:
    payload = {
        "activity": {
            "AUTOCHESS": {
                "act3autochess": {
                    "V3_1": _section(),
                    "V3_2": _section(chess=2),
                }
            }
        }
    }
    versions = parse_activity_table(payload)
    assert [item.version_id for item in versions] == [
        "act3autochess@V3_1",
        "act3autochess@V3_2",
    ]
    current = select_current_version(versions, now=datetime.fromtimestamp(250, tz=UTC))
    assert current.version_id == "act3autochess@V3_2"
    assert current.counts["chess"] == 2


def test_parses_legacy_season_without_version_id(tmp_path: Path) -> None:
    payload = {
        "autoChessData": {
            "versionInfoDict": {
                "V2_2": {
                    "versionId": None,
                    "activityId": "act2autochess",
                    "seasonName": "盟约",
                    "startTime": 100,
                }
            }
        },
        "activity": {"AUTOCHESS_SEASON": {"act2autochess": _section()}},
    }
    versions = parse_activity_table(payload)
    assert len(versions) == 1
    assert versions[0].version_id == "act2autochess@V2_2"
    assert versions[0].counts["chess"] == 1


def test_local_act2_is_outdated_against_act3(tmp_path: Path) -> None:
    data_dir = _data_dir(tmp_path, "act2autochess")
    activity = tmp_path / "activity.json"
    _write(
        activity,
        _activity(
            ("act2autochess", "V2_2", 100, _section()),
            ("act3autochess", "V3_1", 200, _section()),
        ),
    )
    report = check_for_updates(
        data_dir,
        activity,
        now=datetime.fromtimestamp(250, tz=UTC),
    )
    assert report.status == "outdated"
    assert report.local["version_id"] == "act2autochess@V2_2"
    assert report.upstream["version_id"] == "act3autochess@V3_1"


def test_local_act3_is_current_when_counts_match(tmp_path: Path) -> None:
    data_dir = _data_dir(tmp_path, "act3autochess")
    _write(data_dir / "chess.json", {"c0": {}})
    _write(data_dir / "items.json", {"i0": {}})
    _write(data_dir / "bands.json", {"b0": {}, "b1": {}})
    _write(data_dir / "bonds.json", {"o0": {}})
    _write(data_dir / "effects.json", {"e0": {}, "e1": {}, "e2": {}})
    _write(data_dir / "bosses.json", {"z0": {}})
    _write(data_dir / "factions.json", {"entries": {"s0": {}}})
    activity = tmp_path / "activity.json"
    _write(
        activity,
        _activity(("act3autochess", "V3_1", 200, _section())),
    )
    report = check_for_updates(
        data_dir,
        activity,
        now=datetime.fromtimestamp(250, tz=UTC),
    )
    assert report.status == "current"


def test_local_v3_1_is_outdated_against_v3_1_1(tmp_path: Path) -> None:
    data_dir = _data_dir(tmp_path, "act3autochess", "V3_1")
    activity = tmp_path / "activity.json"
    _write(
        activity,
        _activity(
            ("act3autochess", "V3_1", 200, _section()),
            ("act3autochess", "V3_1_1", 300, _section(chess=2)),
        ),
    )
    report = check_for_updates(
        data_dir,
        activity,
        now=datetime.fromtimestamp(400, tz=UTC),
    )
    assert report.status == "outdated"
    assert report.local["version_id"] == "act3autochess@V3_1"
    assert report.upstream["version_id"] == "act3autochess@V3_1_1"
    comparison = next(finding for finding in report.findings if finding.check == "version.compare")
    assert comparison.status == "fail"
    assert "V3_1_1" in comparison.summary


def test_count_mismatch_marks_data_mismatch(tmp_path: Path) -> None:
    data_dir = _data_dir(tmp_path, "act3autochess")
    _write(data_dir / "chess.json", {"c0": {}})
    activity = tmp_path / "activity.json"
    _write(
        activity,
        _activity(("act3autochess", "V3_1", 200, _section(chess=2))),
    )
    report = check_for_updates(
        data_dir,
        activity,
        now=datetime.fromtimestamp(250, tz=UTC),
    )
    assert report.status == "data-mismatch"
    assert any(
        finding.check == "count.chess" and finding.status == "fail" for finding in report.findings
    )
