# 缺失机制 Backlog

这里记录与上游 **Stronghold-Protocol 0.4.0 / act3autochess@V3_1** 对比后仍未实现的机制，按可执行任务拆分，方便逐项实现。

## 文件

| 文件 | 用途 |
|---|---|
| [`missing-mechanics.json`](missing-mechanics.json) | 唯一事实来源：任务、优先级、依赖、验收标准 |
| [`missing-mechanics.md`](missing-mechanics.md) | 从 JSON 生成的勾选清单，不要手改 |
| [`complex-skill-mechanics.md`](complex-skill-mechanics.md) | 复杂专属技能机制清单；等大系统完成后再逐项回填 |
| [`effect-keys-act3.csv`](effect-keys-act3.csv) | 当前规程全部 `partial` / `unsupported` blackboard 键 |
| [`enemy-skill-records-act3.csv`](enemy-skill-records-act3.csv) | 当前规程仍不可执行的敌人技能记录 |

## 常用命令

```powershell
python scripts/backlog.py validate
python scripts/backlog.py stats
python scripts/backlog.py next --priority P0
python scripts/backlog.py list --priority P0 --status missing
python scripts/backlog.py render
python scripts/report_backlog.py
```

## 逐项实现流程

1. 选任务：`python scripts/backlog.py next --priority P0`
2. 检查 `deps` 是否都已完成。
3. 写代码和测试；验收标准逐条勾掉。
4. 改 `missing-mechanics.json` 的 `status`（`missing` → `partial` → `done`）。
5. 重新生成 Markdown：`python scripts/backlog.py render`
6. 如果改了效果/敌人解析，重新生成附录：`python scripts/report_backlog.py`
7. 提交时同时带上代码、测试、backlog 状态和生成的 Markdown。

## 状态

| 状态 | 含义 |
|---|---|
| `missing` | 还没有执行路径 |
| `partial` | 有部分执行路径，但语义不完整 |
| `blocked` | 依赖未完成或外部条件未满足 |
| `done` | 已实现并有验收测试 |

不要因为“真实服务器会做”就把任务标成 `done`；本清单描述的是 **Python 引擎内部**是否实现。若决定长期委托给上游 `server/sim`，应在任务描述里改成“委托”，而不是假装已实现。

## 范围提示

这不是逐字段实现清单。`effect-keys-act3.csv` 和 `enemy-skill-records-act3.csv` 是长尾附录；机制任务（SIM/GEN/META）才是主干。一个机制任务可能覆盖几十个键，也可能只覆盖一个状态字段。
