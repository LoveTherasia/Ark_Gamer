# Python 确定性模拟器（阶段 1 核心）

## 1. 边界

本版本实现规划稿阶段 1 的**核心战斗循环**：

- 网格路径与多波次生成；
- 地面阻挡（block 容量）；
- 目标选择（范围内进度最靠后的敌人优先）；
- 物理 / 法术 / 真伤基础伤害；
- 干员 HP、敌人 HP、攻击间隔；
- 漏怪与目标生命扣除；
- 固定时间步、无随机数，`seed` 只用于外部场景生成。

**尚未实现**（因此不能称为完整游戏模拟器）：

- 干员技能、天赋、精英化/潜能/练度；
- 盟约层数效果、装备、策略；
- 敌人技能、飞行路径、地图装置、传送门；
- 再部署、费用、商店经济、合成；
- 完整的索敌规则、攻击前摇/弹道、异常状态。

## 2. 代码

| 文件 | 作用 |
|---|---|
| `simulator/scenario.py` | `SimScenario` / `SimOperator` / `SimEnemy` |
| `simulator/deterministic.py` | 帧步进引擎 |
| `simulator/stronghold_scenario.py` | 真实 observation + `enemies.json`/`chess.json`/`config.json` → 场景 |
| `simulator/evaluation.py` | 候选部署的反事实模拟与策略对比 |
| `ark-gamer simulate` | 从真实 observation 运行 Python core |
| `scripts/evaluate_deployment_policy.py` | 30/50 个固定种子 episode 评估 |
| `scripts/calibrate_simulator.py` | 与真实 `battle.lastResult` 对比 |

## 3. 使用

```powershell
# 单个真实观察场景
ark-gamer simulate `
  --observation .external/round-verification/precombat.observation.json `
  --data-dir .external/Stronghold-Protocol-033/data

# 30 个固定种子、每个 84 个候选部署
.\.venv\Scripts\python.exe scripts\evaluate_deployment_policy.py --seeds 30

# 与同回合真实战斗结果对比
.\.venv\Scripts\python.exe scripts\calibrate_simulator.py
```

输出：

- `data/processed/sim_eval/calibration.json`
- `data/processed/sim_eval/deployment_policy.json`

## 4. 多干员 / 多路径 / 不同 gate

新增 `simulator/wave_scenario.py`，直接从真实 `waves.json` 构建多路线场景：

- `routes` / `checkpoints` 展开为正交路径；
- `spawns` 的 `routeIndex` 对应不同路线；
- `motion=FLY` / `isFlyEnemy` 标记飞行，飞行敌人不会被地面阻挡；
- `config.modes[mode].enemyScale[round]` 计算本回合 HP/ATK/speed；
- `chess.json` 的 `rangeGrid` / `stats` 构建干员。

用 `scripts/evaluate_wave_scenarios.py` 跑了同一波次的不同 gate 布局：

| 场景 | 干员 | 敌人 | 击杀 | 漏怪 |
|---|---:|---:|---:|---:|
| wave1 单路线 | 2 | 6 | 6 | 0 |
| wave5 lower gate | 2 | 32 | 15 | 16 |
| wave5 upper gate | 2 | 32 | 7 | 25 |
| wave5 split | 2 | 32 | 12 | 18 |
| wave5 多路线 | 4 | 32 | 15 | 17 |

结论：

- 不同 gate 的覆盖率差异很大：同一套干员守 lower 明显好于 upper；split 居中。
- 4 干员没有比 2 干员更好，说明当前 core 的阻挡/索敌/技能缺失导致结果不可信；不能据此判断“多干员一定更强”。
- 该结果可用于定位引擎缺陷，但不能作为真实游戏结论。

## 5. 真实数据完整性

`StrongholdData` 读取全部主要数据文件：

```text
chess=266  enemies=249  items=115  bonds=23  bosses=10
waves=38   stages=13   garrisons=249  bands=40
effects=361  tokens=22
```

```powershell
ark-gamer data summary --data-dir .external/Stronghold-Protocol-033/data
ark-gamer knowledge import-stronghold --data-dir .external/Stronghold-Protocol-033/data --db data/processed/knowledge-real.db
```

实测导入：**1671 个实体，2223 条关系**（干员/盟约/装备/敌人/领袖/波次/关卡/策略/技能/效果/驻防/召唤物）。

注意：这证明“信息可读取、可检索”，**不等于所有技能/盟约/装备/敌人效果都已在 Python 引擎中生效**。当前 core 仍只执行基础攻击；效果建模是下一阶段工作。

PRTS 核对见 [`data-sources.md`](data-sources.md) 与 [`verification/2026-11-22-prts-audit.md`](verification/2026-11-22-prts-audit.md)：0.3.3 数据完整，638 条技能数值 0 差异，仅有描述/质量等级 2 处待确认。

## 6. 校准结果（真实 0.3.3）

使用同一回合的 `precombat.observation.json` 与 `battle.raw.json`：

| 指标 | Python core | 真实服务器 |
|---|---|---|
| 击杀 | 2 | 5 |
| 漏怪 | 3 | 0 |
| 扣血 | 3 | 0 |

差异原因：

- 真实干员雷蛇使用了技能「反击电弧」（攻击力 +105%、最多 3 目标、法术伤害），Python core 只做普通物理攻击。
- 真实战斗还有盟约、天赋、攻击前摇/弹道等未建模内容。
- 因此当前 core **不能**直接替代真实战斗反馈，也不能作为训练奖励的唯一来源。

这是一个有意义的校准结果：核心机制可运行，但保真度不足，下一阶段必须补技能/盟约或继续使用上游 JS sim。

## 7. 30 个固定种子 episode

`scripts/evaluate_deployment_policy.py --seeds 30` 使用真实 wave 与真实可部署格，对每个种子：

- 用 `random.Random(seed)` 抖动敌人 spawn 时间；
- 评估 84 个候选部署（21 格 × 4 朝向）；
- `rule` 使用真实 observation 中的位置/朝向；
- `planner` 用 Python 模拟器对每个候选做反事实评估，取 reward 最高者。

结果：

```text
episodes: 30
candidates/episode: 84
rule_mean_reward: -2.00
rule_std_reward: 1.19
planner_mean_reward: -2.00
planner_std_reward: 1.19
planner_improved_rate: 0.00
rule_mean_leaks: 2.8
planner_mean_leaks: 2.8
```

解释：

- 该场景只有一个干员、一条主要路径；在这个简化引擎里，所有候选部署的反事实结果相同（都挡不住高血量敌人），所以 planner 没有改进。
- 这不是“策略很稳定”，而是**场景不具备区分度**；也说明缺少技能/多干员/多路径时，反事实信用分配无法体现价值。
- 训练仍应继续使用上游 JS sim 作为战斗反馈；等 Python core 补齐技能/盟约并通过误差门槛后再替换。

## 8. 测试

```text
73 passed
```

覆盖：基本阻挡/击杀、block 容量导致漏怪、无干员全漏、确定性重复结果、路径连续性、真实 observation → 场景构建、真实数据回合倍率。

## 9. 下一步

1. 增加多干员、多路径、ranged/melee 混合场景，让反事实评估有区分度。
2. 从 `chess.json` 的 `rangeGrid` 与技能数据补齐基础攻击范围/技能参数。
3. 增加盟约/装备/天赋的最小模型，或明确只用于“基本战斗”评估。
4. 用 0.3.3 真实战斗结果建立误差报告，达到可接受阈值后才接入训练奖励。
5. 将固定种子扩展到 50 episode，并记录 planner vs rule 的置信区间。
