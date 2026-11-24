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
定时器 / Token 过期 / 敌人 spawn / 召唤物部署
→ DP 累积
→ 敌人 buff 过期、DoT、友方光环、HP 回复、固定 zone
→ 敌人攻击 → 敌人移动 → 阻挡获取/释放
→ 敌人格索引（按需解析）
→ 干员技能 tick（启动、结束、流失）→ 干员攻击
→ 自伤 / 移动创伤
→ rates（仅显示）
→ 敌方投射物飞行与命中
→ token 自动再部署
→ Boss 池占位
→ tick hook
→ release hook
→ 结束判定 → time += 1/30
```

关键对齐点：

- 敌人在干员之前开始攻击；远程弹道在干员行动后命中；
- HP 回复属于 buff 阶段，发生在敌人攻击之前；
- `tick` hook 在战斗、投射物和再部署结算后触发；
- 攻击间隔统一用 `frame_seconds()` 对齐到 30Hz；1.25s = 38 tick；
- 敌人 `attackWindup` 到期才发射，前摇期间不移动；
- 眩晕/冻结/失衡不会释放阻挡，睡眠/恐惧/浮空/`unblockable` 会释放；
- 本帧移除单位在 tick hook 后触发 `release`。

仍由独立 backlog 跟踪：干员投射物、弹种速度、Boss 共享血池、干员自动再部署
（SIM-30 / SIM-31 / SIM-32）。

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
pytest: 235 passed
ruff check: All checks passed
ruff format --check: 139 files already formatted
mypy simulator/data: Success
```

全流程 `scripts/simulate_full_match.py`（seed=1）：

```text
真实生命 28：rounds_played=12 life_remaining=0
压力生命 999：rounds_played=14 life_remaining=951
```

压力生命从 922 变为 951：每回合漏怪损失封顶 10 点，敌方远程攻击改为
投射物延迟命中。最新帧顺序、生命上限与多地图验证见
[`2026-11-24-life-cap-frame-order.md`](2026-11-24-life-cap-frame-order.md)。

新增/更新的测试：

- `tests/test_timing.py`
  - 敌人发射先于干员攻击，投射物命中在干员与 tick 之间；
  - 前摇 + 弹道的命中帧；
  - 眩晕取消前摇后重新前摇；
  - 敌人 spawn hook 在实际 spawn 帧触发；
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

- 干员投射物、弹种速度、AOE/链式/回环（SIM-31）；
- DP 消耗、撤退返还、干员自动再部署（SIM-32）；
- Boss 共享血池与阶段同步（SIM-30）；
- 恐惧/诱导移动后的重新寻路（SIM-29）；
- 障碍变化后的重寻路（SIM-05，本轮明确不处理）。
