from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from ark_gamer.cli import app

runner = CliRunner()


def test_info_and_version() -> None:
    result = runner.invoke(app, ["info"])
    assert result.exit_code == 0, result.output
    assert "0.3.1" in result.output

    version_result = runner.invoke(app, ["--version"])
    assert version_result.exit_code == 0
    assert "0.3.1" in version_result.output


def test_enemy_stats_cli() -> None:
    result = runner.invoke(
        app,
        [
            "enemy",
            "stats",
            "--id",
            "enemy.example.husk",
            "--difficulty",
            "hard",
            "--mode",
            "challenge",
            "--players",
            "2",
            "--custom",
            "1.1",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "2475" in result.output


def test_enemy_stats_unknown_enemy_fails() -> None:
    result = runner.invoke(app, ["enemy", "stats", "--id", "missing"])
    assert result.exit_code == 1


def test_decision_demo_json() -> None:
    result = runner.invoke(app, ["decision", "demo", "--json", "--limit", "3"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert len(payload["recommendations"]) == 3
    assert payload["features"]["gold"] == 7


def test_knowledge_cli_round_trip(tmp_path: Path) -> None:
    db = tmp_path / "knowledge.db"
    import_result = runner.invoke(app, ["knowledge", "import", "--db", str(db)])
    assert import_result.exit_code == 0, import_result.output

    search_result = runner.invoke(app, ["knowledge", "search", "先锋", "--db", str(db)])
    assert search_result.exit_code == 0, search_result.output
    assert "example-2026-11" in search_result.output

    graph_result = runner.invoke(
        app,
        ["knowledge", "graph", "operator.example.vanguard", "--db", str(db), "--depth", "2"],
    )
    assert graph_result.exit_code == 0, graph_result.output
    assert "bond.example.assault" in graph_result.output


def test_simulate_fails_without_a_data_directory(tmp_path: Path) -> None:
    result = runner.invoke(app, ["simulate", "--data-dir", str(tmp_path)])
    assert result.exit_code == 1
    assert "not a Stronghold data directory" in result.output


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def test_data_versions_json_is_a_list() -> None:
    result = runner.invoke(app, ["data", "versions", "--json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert isinstance(payload, list)


def test_data_check_update_cli(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    _write_json(
        data_dir / "config.json",
        {
            "season": "act3autochess",
            "modes": {"mode_single_5": {"type": "SINGLE", "difficulty": "NORMAL"}},
            "version": {"id": "act3autochess@V3_1"},
        },
    )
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
        _write_json(data_dir / f"{name}.json", {})
    _write_json(data_dir / "factions.json", {"entries": {}})
    section = {
        "charChessDataDict": {},
        "trapChessDataDict": {},
        "bandDataListDict": {},
        "bondInfoDict": {},
        "effectInfoDataDict": {},
        "bossInfoDict": {},
        "specialEnemyInfoDict": {},
    }
    activity = tmp_path / "activity.json"
    _write_json(
        activity,
        {
            "autoChessData": {
                "versionInfoDict": {
                    "V3_1": {
                        "versionId": "V3_1",
                        "activityId": "act3autochess",
                        "startTime": 100,
                        "periodType": "SEASON",
                    }
                }
            },
            "activity": {"AUTOCHESS": {"act3autochess": {"V3_1": section}}},
        },
    )
    result = runner.invoke(
        app,
        [
            "data",
            "check-update",
            "--data-dir",
            str(data_dir),
            "--activity-table",
            str(activity),
            "--json",
        ],
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["status"] == "current"
    assert payload["local"]["version_id"] == "act3autochess@V3_1"
