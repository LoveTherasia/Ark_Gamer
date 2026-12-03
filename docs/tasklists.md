# 工作会话任务清单

`ark-gamer task` 是一个持久化的短期任务清单，用于一次连续工作会话。
它和 `docs/backlog/missing-mechanics.json` 不同：

- backlog：项目长期路线图，跨会话存在；
- task list：本次会话的待办清单，完成后归档或删除。

默认文件：`data/processed/tasklist.json`（已被 `.gitignore` 忽略）。

## 1. 典型流程

```powershell
# 1. 开始前列出本次任务
ark-gamer task init --goal "修复模拟器漏怪" `
  --task "补齐阻挡判定" `
  --task "补回归测试" `
  --task "跑全量检查"

# 2. 逐项执行
ark-gamer task next
ark-gamer task done T1 --note "已补齐阻挡判定并验证"

# 3. 查看进度；未全部完成时退出码为 1
ark-gamer task status --require-complete
```

## 2. 命令

| 命令 | 说明 |
|---|---|
| `task init -g GOAL -t TASK...` | 创建清单；`--force` 覆盖已有文件 |
| `task list` | 表格展示清单 |
| `task next` | 把下一项标为 `in_progress` 并打印 |
| `task start T1` | 指定任务开始 |
| `task done T1 --note ...` | 标记完成并记录验证说明 |
| `task block T1 --reason ...` | 标记阻塞 |
| `task unblock T1` | 恢复为待办 |
| `task add -t TASK...` | 追加任务 |
| `task status --require-complete` | 未全部完成时退出 1，适合循环/CI |
| `task status --json` | 输出机器可读状态 |

## 3. 文件格式

```json
{
  "goal": "本次目标",
  "items": [
    {"id": "T1", "title": "第一项", "status": "done", "note": "验证结果"},
    {"id": "T2", "title": "第二项", "status": "pending", "note": ""}
  ]
}
```

状态：`pending` / `in_progress` / `done` / `blocked`。

## 4. 与 Agent 工作流的关系

`AGENTS.md` 要求多步骤工作先创建任务清单，并在每轮执行后更新状态。
完成标准是：

```text
ark-gamer task status --require-complete
```

退出码为 0，而不是某一条命令成功。
