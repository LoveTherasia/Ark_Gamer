from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from ark_gamer.cli import app

runner = CliRunner()


def test_info_and_version() -> None:
    result = runner.invoke(app, ["info"])
    assert result.exit_code == 0, result.output
    assert "0.3.0" in result.output

    version_result = runner.invoke(app, ["--version"])
    assert version_result.exit_code == 0
    assert "0.3.0" in version_result.output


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


def test_simulate_exits_with_phase_one_code() -> None:
    result = runner.invoke(app, ["simulate"])
    assert result.exit_code == 2
