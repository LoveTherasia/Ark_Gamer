# 回合生命上限、完整帧顺序与多地图寻路（2026-11-24）

## 1. 本轮规则修正

卫戍协议每回合因漏怪损失的生命值上限为 **10 点**，与漏怪数量无关。

实现：

```text
本回合已扣生命 = round_life_lost
本次实际扣除 = min(enemy.leak_damage, 10 - round_life_lost)
```

- `SimulationResult.hp_lost` 是实际扣除值，最大 10；
- `LeakEvent.hp_lost` 保留每个敌人的名义 `lifePointReduce`，用于统计；
- 触发上限时记录 `life:cap`；
- `leak` hook 同时给出 `life_lost`（实际）和 `nominal_life_lost`（名义）。

单只 Boss 漏怪名义扣 15 点时，本回合也只扣 10 点。

## 2. 完整帧顺序

主循环现在按 `SIM.md §1` 执行：

```text
scheduled callbacks / timers
→ spawns（敌人 spawn hook 按真实 spawn 帧触发）
→ DP（init + perSec × dt，封顶 max）
→ buffs（状态过期、DoT、光环、HP 回复、zone）
→ enemies（attack → move → block）
→ enemy tile index（_current_tile 按需解析）
→ allies（skill tick → attack）
→ rates（仅显示，无状态）
→ projectiles（敌方 homing 投射物）
→ auto-redeploys（token respawn）
→ boss pool sync（Boss 阶段未接入，占位）
→ tick hook
→ release hook（本帧移除的单位）
→ time += TICK
→ end checks
```

本轮补齐：

- 敌人 `spawn` hook 不再在 t=0 为未来敌人提前触发，而是在实际 spawn 帧触发；
- DP 状态与 `dp_final` 结果；
- 敌方远程普通攻击生成投射物，速度 10 格/秒，在 projectile 阶段命中；
- 投射物目标死亡/离场时消散；
- token 再部署移到 auto-redeploy 阶段；
- 本帧移除单位在 tick hook 后触发 `release` hook；
- `tick` hook 仍然看到整帧最终状态。

仍未接入：干员投射物、弹种速度差异、AOE/链式/回环、Boss 共享血池、干员自动再部署。
这些分别在 SIM-31 / SIM-30 / SIM-32 跟踪。

## 3. 多地图寻路

按“只需多地图”的范围完成：

- `BattleGrid` 优先使用官方 `groundPaths` / `groundPathsWithDevices`；
- 官方路线保留斜向平滑点，`_orthogonal_path` 展开为 4 方向移动；
- fallback 为 4 方向路径，只经过 `groundPassable` 格；
- 位移后仍按当前身体位置在静态 `terrain` 上回路径；
- 障碍变化、官方路线平滑重算、恐惧/诱导回路径不在本轮范围（SIM-05 / SIM-29）。

新增测试：

- m01–m05 五张地图的官方 `groundPaths` 全量锁定，包含端点、相邻性、可通行性；
- m01–m03 的 fallback 路径锁定为 4 方向、端点正确、只走可通行格。

## 4. 验证

```text
pytest: 251 passed
ruff check: All checks passed
ruff format --check: 140 files already formatted
mypy simulator/data: Success
```

全流程 `scripts/simulate_full_match.py`（seed=1）：

```text
真实生命 28：rounds_played=12 life_remaining=0
压力生命 999：rounds_played=14 life_remaining=951
```

压力生命从 922 变为 951，原因是每回合漏怪损失封顶 10 点，以及敌方远程弹道延迟。

新增/更新测试：

- 12 只漏怪只扣 10 点生命；
- 单只 15 点 Boss 漏怪只扣 10 点；
- DP 按帧累积；
- 敌人 spawn hook 在 spawn 帧触发；
- 敌方投射物 fire/impact 顺序；
- 前摇 + 弹道命中帧；
- 击杀后的 `release` hook 顺序；
- 5 张地图官方路径 + 3 张地图 fallback。
