# Agent task-list workflow

This repository ships a small persistent task list for multi-step work. It is
separate from `docs/backlog/missing-mechanics.json`: the backlog is the
long-lived roadmap, while `ark-gamer task` tracks one work session.

## Required loop

Before starting a multi-step task, create a list:

```powershell
ark-gamer task init --goal "..." --task "..." --task "..." --task "..."
```

Then repeat until the list is complete:

```powershell
ark-gamer task next
# do the work for the printed task
ark-gamer task done T1 --note "what was verified"
ark-gamer task status --require-complete
```

If a task cannot proceed:

```powershell
ark-gamer task block T2 --reason "waiting for upstream data"
```

and unblock it when possible:

```powershell
ark-gamer task unblock T2
```

If new work is discovered, append it instead of silently expanding the current
task:

```powershell
ark-gamer task add --task "new follow-up"
```

## Completion rule

Do not stop at the first successful command. Stop only when:

```powershell
ark-gamer task status --require-complete
```

exits with code 0. A task marked `done` must have a note saying what was
implemented and what was verified.

The default file is `data/processed/tasklist.json` (ignored by git). Use
`--file` to keep a separate list for another worktree or experiment.

## Commit and push language

Commit messages and push summaries must be written in Chinese. Each commit
should explain what changed and what was verified, for example:

```text
feat: 新增敌人多目标普攻与技能起手延迟

- 敌人技能支持 max_targets / batch_max_target
- 技能 delay 进入 pending-skill 蓄力
- 验证：pytest 510 passed
```

Do not use English-only commit messages for this repository. When merging
worktree commits, rewrite or squash them into Chinese messages before pushing.

## Subagent lifecycle

Implementation subagents must stop after they commit, release their work-package
lease, and report. They must not start long post-commit searches, audits, or
extra research; those belong in a separate `explore` subagent. The parent marks
a work package done only after the child session reports `completed`, not merely
after a commit appears.

## Pre-commit and pre-push gate

Before every commit, run the repository check explicitly:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check.ps1
```

This must cover `ruff check .`, `ruff format --check .`, and the full test suite.
A commit is not ready if any of these fail. Before pushing, verify the latest CI
run if the network is available. If CI fails after a push, treat it as a
blocking bug: inspect the failing job, fix it, run `scripts/check.ps1` again, and
push the fix before starting new feature work.

