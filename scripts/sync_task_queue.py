"""Load the WP work queue into the persistent session task list."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from ark_gamer.tasklist import TaskList

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_QUEUE = ROOT / "docs" / "backlog" / "data01-work-queue.json"
DEFAULT_TASKLIST = ROOT / "data" / "processed" / "tasklist.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue", type=Path, default=DEFAULT_QUEUE)
    parser.add_argument("--file", type=Path, default=DEFAULT_TASKLIST)
    parser.add_argument("--goal", default="完成 DATA-01 全部 WP 批次")
    args = parser.parse_args()

    queue = json.loads(args.queue.read_text(encoding="utf-8"))
    titles: list[str] = []
    for package in queue["work_packages"]:
        for batch in package["batches"]:
            titles.append(
                f"{package['id']}/{batch['id']}: "
                f"{len(batch['keys'])} keys ({batch['entries']} entries)"
            )
    tasks = TaskList.create(args.goal, titles)
    tasks.save(args.file)
    print(f"loaded {len(tasks.items)} batches into {args.file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
