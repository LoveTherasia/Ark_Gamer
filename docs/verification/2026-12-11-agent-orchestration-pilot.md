# 子智能体 / WP / worktree / 文件锁试点（2026-12-11）

## 1. 编排层

新增：

```text
scripts/plan_workpackages.py    # 727 个剩余 key → 15 WP / 80 批次（试点后拆细）
scripts/agent_worktree.py       # worktree + ark_lock 租约 + 子智能体提示词
docs/agent-orchestration.md     # 并发/锁/合并/验收协议
```

首次生成结果：

```text
727 keys / 2308 entries
partial 369, unsupported 358
15 WPs, 80 batches, 每批最多 10 keys（试点时为 46 / 20）
```

`opencode.json` 的子智能体最大深度改为 **4**。

`ark_lock.py` 现在通过 `git rev-parse --git-common-dir` 定位公共 `.git`，
linked worktree 内也能创建 `.registry` 并正常 acquire/release。

## 2. 首批 worktree

两个文件集不重叠的 WP 并发执行：

| WP | worktree | 文件锁 |
|---|---|---|
| `WP15_caledo_kit` | `.worktrees/wp15_caledo_kit-...` | `kits.py`, `tests/test_operator_kits.py` |
| `WP04_death_explosion_zone` | `.worktrees/wp04_death_explosion_zone-...` | `effects.py`, `effect_coverage.py`, 两个测试文件 |

worktree 内挂接父仓库 `.venv` / `.external`，子智能体可以跑真实数据测试。
两者都成功 acquire；完成后都成功 release。

## 3. WP15：镜匠 kit

提交 `b607441`，已合并。

- 注册 `char_4169_caledo`，kit 数 141 → 142。
- S1/S2 设置 `hit_all_blocked`，一次攻击命中所有阻挡敌人。
- `hp_ratio_1` / `hp_ratio_2` 从天赋读取并记录；元素爆发回血仍缺引擎钩子。
- `slow_down_duration` / `talent_range_flag` 不属于镜匠：前者是截云 S2，
  后者是诗怀雅 S1；已从 WP15 移回 WP13。
- 新增 51 个 operator-kit 测试（含真实 V3_1_1 smoke）。

覆盖率变化：`hp_ratio_1` / `hp_ratio_2` 由 unsupported 降为 partial。

## 4. WP04：DeadBoom.interval

提交 `3dc7b69`，已合并。

- 确认真实 V3_1_1 只有烹泉/沏虹使用 `DeadBoom.interval`（interval=3，
  attack_speed_add=0）。
- `DeadBoom.attack_speed_add` 只在存在 tick 周期时折叠进单槽位初始层。
- 增加真实数据、15s 单层到期、重复爆炸取更强层并刷新持续时间的测试。
- 仍为 partial：周期 tick 调度和独立层生命周期需要改 `deterministic.py`。

## 5. 合并与验收

```text
WP15 merge
WP04 merge
scripts/check.ps1: 643 passed / 236 files formatted
```

合并后覆盖率基线：

```text
keys            1307
entries         5516
supported        556 keys / 3153 entries
partial          369 keys / 1637 entries
unsupported      358 keys /  671 entries
not_applicable    24 keys /   55 entries
```

## 6. 发现并修复

1. **队列误分**：`slow_down_duration` / `talent_range_flag` 被错误放进
   WP15；已改为 WP13，并加测试锁定。
2. **worktree 锁目录**：`ark_lock.py` 原来把 `<worktree>/.git` 当目录，
   在 linked worktree 中失败；已改为公共 git dir 解析。
3. **覆盖率分类**：镜匠 hp_ratio 已读取但未执行，标 partial 而非 supported。
4. **junction 清理事故**：第一次 cleanup 时 `git worktree remove` 跟随
   worktree 内的 `.venv` / `.external` junction，删除了父仓库的虚拟环境
   和 `.external` 数据。已恢复完整 0.4.2 包、V3_1_1 数据、PRTS skill table
   和 `.venv`；`agent_worktree.py` 现在先 `rmdir` junction，且
   `_unlink_dir` 拒绝删除非 junction 路径。恢复后全量检查 643 passed。

## 7. 剩余工作

队列现在为 15 WP / 80 批次，727 keys 全部分配。建议下一批：

1. 小包：WP06（1 key）、WP07（4）、WP08（4）、WP09（2）；
2. 新版本 key：WP15 剩余 2 个 partial（元素爆发回血）；
3. 大包：WP13（358 keys）和 WP14（249 keys）按批次继续拆。

队列文件：`docs/backlog/data01-work-queue.json` / `.md`。
