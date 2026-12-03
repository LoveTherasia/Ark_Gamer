"""Persistent execution task lists for agents and humans.

The task list is deliberately separate from the project backlog: the backlog is
the long-lived roadmap, while a task list is the short-lived checklist for one
work session.  The usual loop is::

    ark-gamer task init --goal "..." --task "..." --task "..."
    ark-gamer task next
    ark-gamer task done T1 --note "implemented and tested"
    ark-gamer task status --require-complete

The file is plain JSON so it can be inspected, diffed or removed safely.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

TaskStatus = Literal["pending", "in_progress", "done", "blocked"]
STATUSES: tuple[TaskStatus, ...] = ("pending", "in_progress", "done", "blocked")


class TaskListError(ValueError):
    """Invalid task-list operation or state."""


@dataclass
class TaskItem:
    id: str
    title: str
    status: TaskStatus = "pending"
    note: str = ""

    def to_dict(self) -> dict[str, str]:
        return {
            "id": self.id,
            "title": self.title,
            "status": self.status,
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> TaskItem:
        task_id = raw.get("id")
        title = raw.get("title")
        status = str(raw.get("status") or "pending")
        if not isinstance(task_id, str) or not task_id:
            raise TaskListError("task item is missing a non-empty id")
        if not isinstance(title, str) or not title:
            raise TaskListError(f"task {task_id} is missing a non-empty title")
        if status not in STATUSES:
            raise TaskListError(f"task {task_id} has invalid status {status!r}")
        return cls(
            id=task_id,
            title=title,
            status=status,  # type: ignore[arg-type]
            note=str(raw.get("note") or ""),
        )


@dataclass
class TaskList:
    goal: str
    items: list[TaskItem] = field(default_factory=list)

    @classmethod
    def create(cls, goal: str, titles: list[str]) -> TaskList:
        if not goal.strip():
            raise TaskListError("goal must not be empty")
        if not titles:
            raise TaskListError("at least one task is required")
        items = [
            TaskItem(id=f"T{index}", title=title.strip())
            for index, title in enumerate(titles, start=1)
            if title.strip()
        ]
        if not items:
            raise TaskListError("at least one non-empty task is required")
        return cls(goal=goal.strip(), items=items)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> TaskList:
        goal = raw.get("goal")
        if not isinstance(goal, str) or not goal.strip():
            raise TaskListError("task list is missing a non-empty goal")
        raw_items = raw.get("items")
        if not isinstance(raw_items, list) or not raw_items:
            raise TaskListError("task list has no items")
        items = [TaskItem.from_dict(item) for item in raw_items if isinstance(item, dict)]
        if len(items) != len(raw_items):
            raise TaskListError("task list contains non-object items")
        return cls(goal=goal.strip(), items=items)

    def to_dict(self) -> dict[str, Any]:
        return {
            "goal": self.goal,
            "items": [item.to_dict() for item in self.items],
        }

    def save(self, path: str | Path) -> Path:
        destination = Path(path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return destination

    @classmethod
    def load(cls, path: str | Path) -> TaskList:
        source = Path(path)
        try:
            raw = json.loads(source.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise TaskListError(f"task list not found: {source}") from exc
        except json.JSONDecodeError as exc:
            raise TaskListError(f"task list is not valid JSON: {source}: {exc}") from exc
        if not isinstance(raw, dict):
            raise TaskListError("task list top level must be an object")
        return cls.from_dict(raw)

    def _find(self, task_id: str) -> TaskItem:
        normalized = task_id.strip().upper()
        for item in self.items:
            if item.id.upper() == normalized:
                return item
        raise TaskListError(f"unknown task id: {task_id}")

    def add(self, titles: list[str]) -> list[TaskItem]:
        start = len(self.items) + 1
        added = [
            TaskItem(id=f"T{start + index}", title=title.strip())
            for index, title in enumerate(titles)
            if title.strip()
        ]
        if not added:
            raise TaskListError("no non-empty task titles supplied")
        self.items.extend(added)
        return added

    def start(self, task_id: str) -> TaskItem:
        item = self._find(task_id)
        if item.status == "done":
            raise TaskListError(f"task {item.id} is already done")
        item.status = "in_progress"
        return item

    def next(self) -> TaskItem:
        for item in self.items:
            if item.status in {"pending", "in_progress"}:
                item.status = "in_progress"
                return item
        raise TaskListError("all tasks are done or blocked")

    def done(self, task_id: str, *, note: str = "") -> TaskItem:
        item = self._find(task_id)
        item.status = "done"
        if note:
            item.note = note.strip()
        return item

    def block(self, task_id: str, *, reason: str = "") -> TaskItem:
        item = self._find(task_id)
        item.status = "blocked"
        if reason:
            item.note = reason.strip()
        return item

    def unblock(self, task_id: str) -> TaskItem:
        item = self._find(task_id)
        if item.status != "blocked":
            raise TaskListError(f"task {item.id} is not blocked")
        item.status = "pending"
        return item

    @property
    def complete(self) -> bool:
        return all(item.status == "done" for item in self.items)

    def counts(self) -> dict[str, int]:
        result = {status: 0 for status in STATUSES}
        for item in self.items:
            result[item.status] += 1
        return result

    def summary(self) -> str:
        counts = self.counts()
        total = len(self.items)
        done = counts["done"]
        suffix = f"{done}/{total} done"
        if self.complete:
            return f"COMPLETE {suffix}"
        return (
            f"{suffix}; pending={counts['pending']} "
            f"in_progress={counts['in_progress']} blocked={counts['blocked']}"
        )
