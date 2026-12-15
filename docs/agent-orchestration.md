# 子智能体 / WP / worktree / 文件锁编排

本文描述 DATA-01 长尾的工作方式。目标不是让多个智能体随意改同一个仓库，而是：

```text
coverage 报告
  → WP 队列（每个 partial/unsupported key 只属于一个 WP）
  → 每个批次一个 worktree + 一个文件租约
  → 子智能体在 worktree 内实现、测试、提交
  → 父智能体合并、跑全量检查、重建覆盖率基线
```

## 1. 深度与角色

- 子智能体树最大深度：**5**（`opencode.json` 的 `experimental.subagent_depth`）。
  2026-12-12 实测链：`DEPTH1_OK → DEPTH2_OK → DEPTH3_OK → DEPTH4_OK → DEPTH5_OK`。
- 父智能体：只做编排、共享文件集成、合并与验收，不直接抢子智能体的文件。
- 子智能体：只处理一个 WP / 批次；提交后释放租约并停止。
- 共享集成文件（`effect_coverage.py`、覆盖率基线、`docs/backlog`）由父智能体串行更新，
  避免多个 WP 同时改同一张白名单。

## 2. 工作队列

生成：

```powershell
python scripts/plan_workpackages.py
```

输出：

- `docs/backlog/data01-work-queue.json`
- `docs/backlog/data01-work-queue.md`

当前结果：

```text
722 keys / 2303 entries
partial 375, unsupported 347
15 WPs, 80 batches, 每批最多 10 keys
```

每个 key 只会出现在一个 WP 的一个批次里。`tests/test_workpackages.py` 校验：

- 队列 key 集合与 `effect-keys-act3.csv` 完全一致；
- 每个 key 只分配一次；
- WP 锁文件都存在；
- 协议深度为 5。

把 80 个批次装入会话任务清单：

```powershell
python scripts/sync_task_queue.py
# loaded 80 batches into data/processed/tasklist.json
```

## 3. worktree + 文件锁

准备一个批次：

```powershell
python scripts/agent_worktree.py prepare `
  --wp WP15_caledo_kit `
  --owner child-wp15
```

脚本会：

1. 从当前 `HEAD` 创建 `.worktrees/<wp>-<batch>` 和分支 `agent/<wp>-<batch>`；
2. 通过 `scripts/ark_lock.py` 获取 package lease；
3. 把自包含提示词写到 `.worktrees/prompts/<wp>-<batch>.md`；
4. 输出 worktree、branch、lease、prompt 路径。

查看：

```powershell
python scripts/agent_worktree.py status
python scripts/ark_lock.py --json status
```

清理（合并后）：

```powershell
python scripts/agent_worktree.py cleanup `
  --wp WP15_caledo_kit `
  --owner child-wp15 `
  --release
```

### 锁的粒度

`ark_lock.py` 按文件路径做重叠检测：

- 两个 WP 的 `lock_files` 不重叠 → 可以并发；
- 重叠 → 后来的 WP 等待或失败；
- lease 有 TTL 和 heartbeat，子智能体异常退出后不会永久占锁。

### worktree 规则

- 一个 worktree 只对应一个 WP / 批次；
- 子智能体只编辑该 worktree，不修改父仓库或其他 worktree；
- 子智能体提交后必须释放 lease；
- 父智能体合并前先检查 commit、diff 和测试结果；
- worktree 内的 `.venv` / `.external` 是父仓库 junction。cleanup 必须先
  `rmdir` 掉 junction，再 `git worktree remove`；`_unlink_dir` 只允许删除
  junction，遇到真实目录会拒绝，避免再次误删父仓库数据。

## 4. 子智能体提示词要求

每个子智能体必须收到：

- worktree 绝对路径、branch、WP ID、batch ID；
- 批次 key 列表和允许修改的文件；
- 先读 worktree 的 `AGENTS.md`；
- 只实现本批 key；
- 提交前运行 `scripts/check.ps1`；
- 中文提交；
- 提交后 `ark_lock.py release`；
- 报告 commit、测试结果、未完成风险。

## 5. 合并与验收

父智能体：

1. 检查子智能体报告和 `git log`/`git diff`；
2. 合并分支；
3. 处理共享文件（`effect_coverage.py`、覆盖率基线）；
4. 运行 `scripts/check.ps1`；
5. 重新生成 `data01-work-queue.json` / `.md` 和覆盖率基线；
6. 只有测试通过后才标记 WP 完成。

### 任务清单隔离

worktree 共享父仓库的 `.venv` / `.external`，但任务清单不能共享默认文件：

- 父会话使用独立的 `data/processed/tasklist-parent-*.json`；
- 子智能体使用 `data/processed/tasklist-{owner}.json`；
- 每条 `ark-gamer task` 命令都必须显式传 `--file`；
- 不得让子智能体覆盖父仓库的 `data/processed/tasklist.json`。

否则多个并行 worktree 会互相覆盖任务状态，出现“任务清单显示完成但实际批次未完成”的假进度。

CI 的门槛仍然是最低门槛；子智能体不能以减少测试、放宽阈值或删除 key 的方式“完成” WP。

## 6. 首批结果

首批用于验证编排链路：

- `WP15_caledo_kit`：镜匠专属 kit，锁定 `kits.py` / `tests/test_operator_kits.py`；
  - 已合并 `b607441`，注册数 141 → 142，S1/S2 攻击所有阻挡敌人；
  - `hp_ratio_1` / `hp_ratio_2` 已读取并降为 partial，元素爆发回血仍未建模。
- `WP04_death_explosion_zone`：`DeadBoom.interval`，锁定 `effects.py` /
  `effect_coverage.py` / 对应测试；
  - 已合并 `3dc7b69`，补初始层语义与重复爆炸上限/刷新测试；
  - 仍为 partial，周期 tick 和独立层生命周期需要改 `deterministic.py`。

两者文件不重叠，已并发执行；合并后父智能体运行全量检查并更新覆盖率基线。

### 第二批：WP06–WP09

四个小包各一个 worktree/租约，文件集互不重叠，后台并发完成：

| WP | 子提交 | 合并 | 结果 |
|---|---|---|---|
| WP06 爆头装置伤害 | `971d105` | `ef7f725` | 解析为 partial：缺友方装置路径 |
| WP07 谢拉格风暴/ex | `e8d2c68` | `49675b0` | 参数/门槛投影为 partial |
| WP08 装备层数上限 | `b7f6254` | `a094305` | meta 层读取/封顶为 partial |
| WP09 band 金币/回合 | `bdb79f3` | `853673e` | 金币区间/回合门槛为 partial |

合并后覆盖：

```text
supported 556 / 3153
partial   377 / 1647
unsupported 350 / 661
pytest 656 passed
```

### 第三批：WP01 / WP10 / WP13 / WP09 运行时 / WP02

| WP | 子提交 | 合并 | 结果 |
|---|---|---|---|
| WP01 Boss 形态 | `6365536` | `5ffb9f6` | 1 partial + 3 unsupported + 1 partial |
| WP10 地形/弹道 | `ce61a85` | `ca345ed` | 7 项实现/部分实现 |
| WP13 kit b01 | `3fdb165` | `da75f1a` | 10 个 kit key 按 key 分别处理 |
| WP09 运行时 | `923549e` | `4a68af9` | `mingold/maxgold` 升为 supported |
| WP02 条件敌人属性 | `e2b576e` | `6d48f28` | 3 个 key 升为 supported |
| WP13 kit b02 | `d7b3f0c` | `5811566` | 10 个 `atk_scale` 变体 |

合并后：

```text
supported 561 / 3158
partial   375 / 1645
unsupported 347 / 658
pytest 685 passed
```

下一批建议：WP03（19）、WP05（10）、WP12（22）、WP14（249），
并继续 WP13 的 b03+ 批次。
