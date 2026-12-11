from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUEUE = ROOT / "docs" / "backlog" / "data01-work-queue.json"
EFFECT_KEYS = ROOT / "docs" / "backlog" / "effect-keys-act3.csv"


def _queue() -> dict:
    return json.loads(QUEUE.read_text(encoding="utf-8"))


def test_queue_assigns_every_remaining_key_once() -> None:
    queue = _queue()
    assigned: list[str] = []
    for package in queue["work_packages"]:
        assert package["keys"] == len(package["key_list"])
        assert package["batches"]
        batch_keys = [key for batch in package["batches"] for key in batch["keys"]]
        assert batch_keys == package["key_list"]
        assigned.extend(package["key_list"])

    with EFFECT_KEYS.open(encoding="utf-8-sig", newline="") as handle:
        expected = {row["key"] for row in csv.DictReader(handle)}

    assert len(assigned) == len(set(assigned))
    assert set(assigned) == expected
    assert queue["summary"]["keys"] == len(expected)


def test_queue_protocol_and_paths_are_consistent() -> None:
    queue = _queue()
    assert queue["protocol"]["max_subagent_depth"] == 4
    assert queue["protocol"]["worktree_root"] == ".worktrees"
    for package in queue["work_packages"]:
        assert package["lock_files"]
        for path in package["lock_files"]:
            assert (ROOT / path).exists(), f"{package['id']}: missing {path}"
