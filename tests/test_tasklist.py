from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from ark_gamer.cli import app
from ark_gamer.tasklist import TaskList, TaskListError

runner = CliRunner()


def test_tasklist_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "tasks.json"
    tasks = TaskList.create("ship it", ["write", "test", "review"])
    tasks.save(path)

    loaded = TaskList.load(path)
    assert loaded.goal == "ship it"
    assert [item.id for item in loaded.items] == ["T1", "T2", "T3"]
    assert not loaded.complete

    first = loaded.next()
    assert first.id == "T1"
    assert first.status == "in_progress"
    loaded.done("T1", note="implemented")
    assert loaded.items[0].note == "implemented"
    assert not loaded.complete


def test_tasklist_block_and_unblock(tmp_path: Path) -> None:
    tasks = TaskList.create("goal", ["one", "two"])
    tasks.block("T1", reason="waiting")
    assert tasks.items[0].status == "blocked"
    assert "blocked=1" in tasks.summary()

    tasks.unblock("T1")
    assert tasks.items[0].status == "pending"
    with pytest.raises(TaskListError):
        tasks.unblock("T1")


def test_tasklist_requires_a_goal_and_tasks() -> None:
    with pytest.raises(TaskListError):
        TaskList.create("", ["one"])
    with pytest.raises(TaskListError):
        TaskList.create("goal", [""])


def test_tasklist_cli_flow(tmp_path: Path) -> None:
    path = tmp_path / "tasks.json"
    init = runner.invoke(
        app,
        [
            "task",
            "init",
            "--goal",
            "finish feature",
            "--task",
            "implement",
            "--task",
            "test",
            "--file",
            str(path),
        ],
    )
    assert init.exit_code == 0, init.output
    assert "finish feature" in init.output
    assert "T1" in init.output

    next_result = runner.invoke(app, ["task", "next", "--file", str(path), "--json"])
    assert next_result.exit_code == 0, next_result.output
    assert '"id": "T1"' in next_result.output
    assert '"status": "in_progress"' in next_result.output

    done = runner.invoke(
        app,
        ["task", "done", "T1", "--note", "ok", "--file", str(path)],
    )
    assert done.exit_code == 0, done.output
    assert "1/2 done" in done.output

    incomplete = runner.invoke(
        app,
        ["task", "status", "--file", str(path), "--require-complete"],
    )
    assert incomplete.exit_code == 1

    add = runner.invoke(
        app,
        ["task", "add", "--task", "ship", "--file", str(path)],
    )
    assert add.exit_code == 0, add.output
    assert "T3" in add.output


def test_tasklist_cli_requires_force_to_overwrite(tmp_path: Path) -> None:
    path = tmp_path / "tasks.json"
    args = [
        "task",
        "init",
        "--goal",
        "goal",
        "--task",
        "one",
        "--file",
        str(path),
    ]
    assert runner.invoke(app, args).exit_code == 0
    second = runner.invoke(app, args)
    assert second.exit_code == 1
    forced = runner.invoke(app, [*args, "--force"])
    assert forced.exit_code == 0
