from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "backlog.py"), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def test_backlog_json_is_valid() -> None:
    result = _run("validate")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ok:" in result.stdout


def test_backlog_markdown_matches_json(tmp_path: Path) -> None:
    rendered = tmp_path / "missing-mechanics.md"
    result = _run("render", "--markdown", str(rendered))
    assert result.returncode == 0, result.stdout + result.stderr
    assert rendered.read_text(encoding="utf-8") == (
        ROOT / "docs" / "backlog" / "missing-mechanics.md"
    ).read_text(encoding="utf-8")
