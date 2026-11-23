# 帧顺序与重新寻路（2026-11-23）

## 1. 目标与边界

本轮补齐两件事：

1. 主循环按上游 `SIM.md §1` 的 tick 顺序执行模型内阶段；
2. 敌人被推/拉离开路径后，按当前身体位置和静态地形重新寻路。

明确不考虑障碍变化（箱子被破坏、装置出现/消失、传送），也不实现
恐惧/诱导的自主移动；这些仍由 SIM-05 / SIM-29 跟踪。

上游依据：

- `.external/Stronghold-Protocol/docs/SIM.md` §1 Tick order；
- `.external/Stronghold-Protocol/server/sim/ai.js`（敌人攻击、移动、阻挡）；
- `.external/Stronghold-Protocol/server/sim/grid.js`（4 方向路线）。

## 2. 帧顺序

上游顺序：

```text
定时回调 → spawn → DP → buff（含 HP 回复）→ 敌人（攻击、移动、阻挡）
→ 敌人所在格索引 → 干员（技能 tick、攻击）→ 攻速 rate（仅显示）
→ 弹道 → 自动再部署 → Boss 池同步 → tick hook
→ 清理本 tick 移除单位的 hook/定时器 → time += TICK → 结束判定
```

Python 模拟器当前执行的顺序：

```text
定时器 / Token 过期 / 生成 / 召唤物部署
→ 敌人 buff 过期、DoT、友方光环、HP 回复、固定 zone
→ 敌人攻击 → 敌人移动 → 阻挡获取/释放
→ 干员技能 tick（启动、结束、流失）→ 干员攻击
→ 自伤 / 移动创伤
→ tick hook
→ 结束判定 → time += 1/30
```

关键对齐点：

- 敌人在干员之前行动；同一帧内敌人先攻击，干员即使本帧被打死也不会
  再出手；
- HP 回复属于 buff 阶段，发生在敌人攻击之前；
- `tick` hook 在战斗结算后触发，看到的是本帧最终状态；
- 攻击间隔统一用 `frame_seconds()` 对齐到 30Hz；1.25s = 38 tick；
- 敌人 `attackWindup` 到期才结算，前摇期间不移动；
- 眩晕/冻结/失衡不会释放阻挡，睡眠/恐惧/浮空/`unblockable` 会释放。

尚未接入的阶段：DP、弹道飞行、自动再部署、Boss 池同步、定时回调总线。
它们保持为独立 backlog（SIM-30 / SIM-31 / SIM-32 等），不阻塞当前顺序。

## 3. 重新寻路

数据结构：

```text
_EnemyState.row / col        连续身体位置
off_path                     是否离开路径
repath / repath_index        BFS 回路径路线和当前路点
repath_failed                静态地形下确认无路可走
```

流程：

1. 推/拉实际移动后置 `off_path = True`，用最近路径点更新 `progress`；
2. 目标路径点取 `progress + 1`；
3. 从 `round(row), round(col)` 在 `SimScenario.terrain` 上做 4 方向 BFS；
4. 起点落在 `#` 时吸附到最近可通行格；
5. 每帧沿路点移动；到达目标路径点后写回 `progress`、清空 `off_path`；
6. 无路线时记录 `displace:repath-blocked` 并停在原地，不穿墙。

事件：

```text
displace:repath
displace:repath-path:<n>
displace:repath-complete
displace:repath-blocked
```

`SimScenario.terrain` 由真实 `BattleGrid.groundPassable` 生成；没有 terrain
的测试场景按边界内全可通行处理。路线仅基于静态地形，不考虑箱子/装置变化。

## 4. 验证

```text
pytest: 222 passed
ruff check: All checks passed
ruff format --check: 137 files already formatted
mypy simulator/data: Success
```

全流程 `scripts/simulate_full_match.py`（seed=1）：

```text
真实生命 28：rounds_played=12 life_remaining=0
压力生命 999：rounds_played=14 life_remaining=922
```

相比上一版压力生命 919，帧顺序、回复阶段和阻挡保持规则的变化使结果
移动了 3 点生命；这是机制修正后的新基线。更早的验证文档保留当时的
213 passed / 919 记录，不回写。

新增/更新的测试：

- `tests/test_timing.py`
  - 敌人伤害先于干员攻击、`tick` 最后；
  - 敌人 0.2s 前摇准确落在第 6 帧；
  - 技能持续时间按帧结束；
- `tests/test_deterministic_simulator.py`
  - 静态墙绕行；
  - 起点贴墙吸附；
  - 目标被墙隔断返回空路线；
  - 眩晕/冻结/失衡保持阻挡，睡眠/恐惧/浮空/不可阻挡释放；
- `tests/test_operator_kits.py`
  - 位移后下一帧在新身体位置被阻挡；
  - 位移后回路径完成。

## 5. 仍缺

- 弹道飞行与命中延迟（SIM-31）；
- DP / 自动再部署 / 定时回调（SIM-30 / SIM-32）；
- 恐惧/诱导移动后的重新寻路（SIM-29）；
- 障碍变化后的重寻路（SIM-05，本轮明确不处理）；
- 官方路线 Bresenham 平滑与多地图 golden fixture（SIM-03 剩余项）。
