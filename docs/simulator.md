# Python 确定性模拟器（阶段 1 核心 + 数据驱动效果）

## 1. 边界

本版本实现规划稿阶段 1 的核心战斗循环，并开始执行真实数据中已记录的数值效果：

- 网格路径与多波次生成；
- 地面/空中阻挡：0.7071 / 0.8944 碰撞半径、真实 blockWeight 扣减、unblockable 与状态释放；
- 目标选择（范围内进度最靠后的敌人优先；攻城手按真实重量等级优先最重）；
- 真实敌人重量 `massLevel` / `staticBody`，以及按 `力度 − 重量` 的推拉位移、地形碰撞、失衡、撞墙/撞人眩晕和位移后路径重算；
- 物理 / 法术 / 真伤基础伤害；
- 敌人移动按上游 `moveSpeed × 0.5` 格/秒（`MOVE_SCALE`）；
- 链术师按连续坐标 1.7 格弹射，并对主目标与弹射目标同步施加 `sluggish`；
- 干员 HP、敌人 HP、攻击间隔；
- 漏怪与目标生命扣除；
- 固定时间步；概率效果（眩晕/复活等）使用 `seed` 驱动的确定性 PRNG，同 seed 可复现；
- 天赋 / 装备 / 盟约 / 策略的数值 blackboard；
- 干员当前选中技能：SP 回复、持续时间、攻击力/攻击间隔、多目标、法术伤害覆盖；
- 装备自伤（如源石溶剂）；
- 敌人天赋数值与敌人技能：按 `spCost`/`cooldown` 触发攻击/倍率/连击；
- 眩晕、冻结、睡眠、恐惧、寒冷、减速、沉默、浮空与状态叠加/免疫/抵抗；
- 护盾/屏障、护盾 hits、类型过滤、减伤组与伤判链；
- DEF/RES 固定/百分比穿透、暴击、闪避、格挡；
- 元素损伤五类 gauge、爆发、爆发冷却与元素治疗；
- 敌人召唤物、转阶段、首领血池、死亡爆炸/分裂、地图装置（箱子/传送门/平台/土堆）与悬赏插入；
- 再部署、费用、商店经济、合成；
- Match 状态机、策略 draft/指令、机变/悬赏/商店/战术决策。
- 结果记录 `damage_by_type` 与 `applied_effects`，便于和真实结算核对。

**仍为长尾**（因此仍不能称为完整游戏复刻）：

- blower/mire/coldWind 持续地形与 turret 攻击；
- 部分特殊策略指令的实际战斗效果（费用/次数/冷却/目标校验已执行）；
- 精确动画/前摇/弹道视觉时序与 DATA-01/02 特殊记录。

键级覆盖记录见 [`verification/2026-11-22-effect-coverage.md`](verification/2026-11-22-effect-coverage.md)。

### 版本化数据

`load_stronghold_data()` / `build_wave_scenario()` / `build_scenario_from_observation()`
默认自动选择最新本地版本：当前为 `act3autochess@V3_1`（规程，默认模式
`mode_single_5`）；`act2autochess@V2_2`（0.3.3，`mode_single_normal`）保留为历史基线。
旧代码里的 `mode_id="mode_single_normal"` 在规程数据上会映射到 `mode_single_5`，
但新代码应优先传 `mode_id=None` 让版本决定。

### 出怪生成器

`build_wave_scenario(..., match_seed=<seed>)` 使用官方 RandomEnemyGenerater：

```text
match seed
  → deriveSeed(seed, "setup")
  → 关卡/类型/Boss
  → deriveSeed(setupRng.state(), "waves:schedule")
  → 15 回合类型表
  → 每回合 pick
  → 占位符替换 / 数量 / 时间窗
```

`simulate_full_match.py --match-seed 1` 默认使用它；`--raw-waves` 回到旧的
`waves.json` 直接模板链。对拍记录见
[`verification/2026-11-23-enemy-generator.md`](verification/2026-11-23-enemy-generator.md)。

## 2. 代码

| 文件 | 作用 |
|---|---|
| `simulator/scenario.py` | `SimScenario` / `SimOperator` / `SimEnemy` / `SimSkill` / `SimEffect` |
| `simulator/effects.py` | 从 `chess/items/bonds/bands` 的 `bb` 提取引擎可执行效果 |
| `simulator/deterministic.py` | 帧步进引擎：基础战斗 + 静态效果 + 技能状态 |
| `simulator/kits.py` | 干员 Kit 注册表（按 charId）：天赋/技能/攻击 proc |
| `simulator/timing.py` | 30Hz 帧工具：`ticks_for_seconds` / `frame_seconds` |
| `simulator/stronghold_scenario.py` | 真实 observation → 场景，并装入技能/天赋/装备/盟约/策略 |
| `simulator/enemy_generator.py` | 官方出怪生成器：seed → setup → schedule → picks → 占位符替换 |
| `simulator/battle_grid.py` | 地形格、可部署/可通行、官方 groundPaths、SPFA fallback |
| `simulator/hooks.py` | Hook Bus：优先级、取消、payload、owner 清理 |
| `simulator/wave_scenario.py` | 真实 wave → 多路径场景；默认技能/天赋/盟约可开关；支持 match seed |
| `simulator/evaluation.py` | 候选部署的反事实模拟与策略对比 |
| `ark-gamer simulate` | 从真实 observation 运行 Python core |
| `scripts/evaluate_deployment_policy.py` | 30/50 个固定种子 episode 评估；`--no-effects` 可跑基线 |
| `scripts/calibrate_simulator.py` | 与真实 `battle.lastResult` 对比，输出 baseline/effects 两套结果 |
| `scripts/calibrate_damage_profile.py` | 扫描手动技能开启时间，拟合真实伤害类型；输出诊断报告，不改游戏数据 |
| `scripts/report_enemy_effects.py` | 逐敌人列出技能/状态/天赋解析与可执行性 |
| `scripts/simulate_full_match.py` | 真实 14 个 wave 串行战斗链；默认 seed 生成器，`--raw-waves` 旧模板 |

## 3. 使用

```powershell
# 单个真实观察场景（默认执行数值效果；数据目录自动选择当前版本）
ark-gamer simulate `
  --observation .external/round-verification/precombat.observation.json

# 当前规程 14 回合离线链（压力生命 999 可步进全部 wave）
.\.venv\Scripts\python.exe scripts\simulate_full_match.py --life 999

# 30 个固定种子、每个 84 个候选部署（执行效果）
.\.venv\Scripts\python.exe scripts\evaluate_deployment_policy.py --seeds 30

# 同一评估的基线（关闭存储效果）
.\.venv\Scripts\python.exe scripts\evaluate_deployment_policy.py `
  --seeds 30 --no-effects `
  --output data/processed/sim_eval/deployment_policy-baseline.json

# 与同回合真实战斗结果对比（baseline + effects）
.\.venv\Scripts\python.exe scripts\calibrate_simulator.py
```

输出：

- `data/processed/sim_eval/calibration-effects.json`
- `data/processed/sim_eval/deployment_policy-effects.json`
- `data/processed/sim_eval/wave_scenarios-effects.json`

## 4. 多干员 / 多路径 / 不同 gate

`simulator/wave_scenario.py` 从真实 `waves.json` 构建多路线场景：

- `routes` / `checkpoints` 展开为正交路径；
- `spawns` 的 `routeIndex` 对应不同路线；
- `motion=FLY` / `isFlyEnemy` 标记飞行，飞行敌人不会被地面阻挡；
- `config.modes[mode].enemyScale[round]` 计算本回合 HP/ATK/speed；
- `chess.json` 的 `rangeGrid` / `stats` 构建干员；
- 默认装入干员默认技能、天赋；按场上干员数激活盟约基础层；
- `apply_effects=False` 可关闭全部效果做基线。

用 `scripts/evaluate_wave_scenarios.py` 跑同一波次的 gate 布局，输出 baseline 与 effects 两栏：

| 场景 | 干员 | 敌人 | 基线击杀/漏怪/存活 | 效果击杀/漏怪/存活 |
|---|---:|---:|---:|---:|
| wave1 单路线 | 2 | 6 | 6 / 0 / 0 | 6 / 0 / 0 |
| wave5 lower gate | 2 | 32 | 9 / 10 / 13 | 9 / 10 / 13 |
| wave5 upper gate | 2 | 32 | 13 / 11 / 8 | 14 / 11 / 7 |
| wave5 split | 2 | 32 | 13 / 8 / 11 | 14 / 7 / 11 |
| wave5 多路线 | 4 | 32 | 15 / 7 / 10 | 16 / 6 / 10 |

结论：

- 数值效果在 upper / split / 4 干员场景各带来 1 个击杀提升，说明数据确实进入了引擎；
- lower 场景效果没有改变结果，说明当前技能触发时机/索敌/阻挡仍是主要瓶颈；
- wave5 仍有大量敌人存活（32 个中 8–13 个），当前 core 仍不能当作真实通关结论；
- 4 干员现在优于 2 干员，但仍不足以证明多干员策略稳定。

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

注意：知识库“可读取、可检索”与引擎“已执行”是两件事。当前只执行数值 blackboard 和选中技能的基础状态，敌人技能/异常/非数值效果仍未实现。

PRTS 核对见 [`data-sources.md`](data-sources.md) 与 [`verification/2026-11-22-prts-audit.md`](verification/2026-11-22-prts-audit.md)：0.3.3 数据完整，638 条技能数值 0 差异，仅有描述/质量等级 2 处待确认。

## 6. 校准结果（真实 0.3.3）

使用同一回合的 `precombat.observation.json` 与 `battle.raw.json`：

| 指标 | 基线（效果关闭） | 自动施法 | 手动 35s | 真实服务器 |
|---|---:|---:|---:|---:|
| 击杀 | 4 | **5** | **5** | **5** |
| 漏怪 | 0 | 0 | 0 | 0 |
| 扣血 | 0 | 0 | 0 | 0 |
| 物理伤害 | 6325 | 2059 | 4429 | 5544 |
| 法术伤害 | 0 | 5319.5 | 2901.6 | 3354 |

应用到的效果：

```text
skill:反击电弧
talent:战术防御
status:stun
```

结论：

- 技能/天赋进入引擎后，击杀、漏怪、扣血与真实结算完全一致；
- 自动施法下伤害结构仍不一致：预测法术占比过高、物理占比过低；扫描手动开启时间后，35s 最优（phys 4429 / arts 2901.6），误差从 5450 降到 1567，但仍是诊断拟合而非官方规则；
- 这次校准还暴露并修复了一个旧 bug：敌人在 `spawn_at` 之前就开始移动，导致提前漏怪。修复后基线从 2/5 提升到 4/5，效果开启后达到 5/5。

因此当前 core 可以作为“有数据依据的反事实评估器”，但仍不能替代上游 JS sim 作为训练奖励的唯一来源。

单场真实战斗只提供汇总伤害类型，无法唯一确定技能开启时刻。`scripts/calibrate_damage_profile.py` 会扫描 `cast_at_s` 并报告最接近真实 `phys/arts` 的手动开启时间；这是诊断参数，不回写 `chess.json` 的 `spCost`/`duration`，也不代表官方规则。

### 6.1 基础伤害矩阵（2026-12-02）

没有真实逐秒日志时，用上游 JS `makeBattle(content:'none')` 做跨实现参照：
18 个场景（5 干员 × 5 敌人 × 1–2 个敌人），固定 flat stage、seed=7、40 秒。

校准后：

```text
18/18 场景在容差内
15/18 场景伤害完全一致
总绝对伤害误差：2229.7 → 1101.3 → 425.5
```

修复的结构性问题：

- 敌人移动漏乘上游 `MOVE_SCALE = 0.5`；
- 链术师弹射按格子距离而非连续坐标；
- 链术师只减速弹射目标，未同步减速主目标；
- 主目标死亡后提前断链。

剩余差异仅为 40 秒边界上的 1 次攻击/1 次链跳，以及击杀那一击的攻击计数口径，
均不改变击杀/漏怪结果。

技能/天赋另用木桩矩阵验证（上游 `content:'generic'`，双方自动施法）：
5/5 在容差内，3/5 伤害完全一致，总绝对伤害误差 1114.0。艾丝黛尔 S2 的
`block_cnt 0` 上游 generic 未执行，未收入矩阵。

装备/盟约矩阵（上游 `content:'full'` + generic kit，木桩）：
7/7 在容差内，4/7 伤害完全一致，总绝对伤害误差 3460.4。此轮同时修正了
攻击力百分比叠加：天赋/装备/盟约/技能的 ATK% 现在按官方规则**相加**，
公式为 `(base + flat) × (1 + Σpct)`。

敌人特殊技能首轮：`BornBugs` 映射为召唤 3 个 `enemy_1269_nhfly`；敌人技能
按 `spCost + 1` 次攻击触发；眩晕结束不再补攻击爆发；`CrossAttack` 已实现
对齐/蓄力/法术/眩晕；`boomb` 已实现不普攻、投弹、8 格溅射与 200% 移速；
枯朽之种已实现接近自爆/自毁；远程攻击按 `attackAnim` 停步；`PowerAttack`
等技能补充元素附着；`stuncombat` 改为每第 N 次普攻附带眩晕；
`DeathEye`、`Cannon`、`PollutedRangedAtk` 已接入，含普攻凋亡、炮击控制免疫、
地面限定与阻挡近战 ×2；`AOEAttack`、`StunAttack`、`InvisibleShield`、
`TripleAttack`、`ChargeAttack`、`Rush`、`blink`、`InvisibleCombat` 已接入；
攻击型技能按 `next_attack` 占用攻击回合；Boss 首轮接入奇美拉激活/污染光环，
`BossEncounter` 按 `bosses.json.templates` 选波，`scripts/verify_boss_flow.py`
可跑出真实 Boss 承伤；`ShieldBurst`/`ShieldBurstReborn` 已实现护盾与到期爆发。
控制对照见验证记录。

自动施法规则：

- `DEFAULT` / `SEARCH` / `ACTIVE_RANGE`：攻击范围内有敌人；
- `SKILL_RANGE` / `CUSTOM_RANGE`：技能范围内有敌人（无自定义范围时回退攻击范围）；
- `TAKE_DAMAGE`：受击后尝试；需要目标的技能仍必须有敌人；
- `SP_FULL`：技力满即可；`GDGLOW_SKILL_2`：全场有可选敌人。

参照数据、参数化回归与报告脚本：

```text
tests/fixtures/upstream_damage_matrix.json
tests/test_upstream_damage_matrix.py
scripts/calibrate_damage_matrix.py

tests/fixtures/upstream_effects_matrix.json
tests/test_upstream_effects_matrix.py
scripts/calibrate_effects_matrix.py

tests/test_skill_autocast.py
```

详见 [`verification/2026-12-02-damage-calibration.md`](verification/2026-12-02-damage-calibration.md)。

## 7. 30 个固定种子 episode

`scripts/evaluate_deployment_policy.py --seeds 30` 使用真实 wave 与真实可部署格，对每个种子：

- 用 `random.Random(seed)` 抖动敌人 spawn 时间；
- 评估 84 个候选部署（21 格 × 4 朝向）；
- `rule` 使用真实 observation 中的位置/朝向；
- `planner` 用 Python 模拟器对每个候选做反事实评估，取 reward 最高者。

效果开启：

```text
episodes: 30
candidates/episode: 84
rule_mean_reward: 5.00
rule_std_reward: 0.00
planner_mean_reward: 5.00
planner_std_reward: 0.00
planner_improved_rate: 0.00
rule_mean_leaks: 0
planner_mean_leaks: 0
```

基线（`--no-effects`）：

```text
rule_mean_reward: 4.00
planner_mean_reward: 5.00
planner_improved_rate: 1.00
rule_mean_leaks: 0
planner_mean_leaks: 0
```

解释：

- 基线中 rule 位置会留下 1 个敌人未击杀（reward 4），planner 能找到全清位置（reward 5）；
- 效果开启后，所有 84 个候选都能清场，场景失去区分度，planner 无法再体现优势；
- 这说明“效果已生效”，但也说明当前 wave1 场景太简单，不适合评估策略质量；
- 下一阶段应使用更高难度、多路径、多干员场景重新做信用分配。

## 8. 完整对局尝试

真实服务器：`sandbox_train.py --rounds 14` 第一次连续跑到第 5 回合，第 5 回合
后的 `SP_DRAFT` 已补 `g.choice`；完整 14 回合仍受房间/请求超时影响。

离线战斗链：`scripts/simulate_full_match.py` 用真实 wave 模板和固定 8 名
6 阶干员串行模拟。当前规程 `act3autochess@V3_1` / `mode_single_5`：

- 真实生命 28（seed=1）：第 12 回合归零；
- 压力生命 999（seed=1）：14/14 个 wave 全部步进完成（第 14 回合为
  `act3autochess_h07_03_s` Boss），剩余生命 951，但后期漏怪仍很大；
- 每回合漏怪损失封顶 10 点；
- 说明引擎能连续步进当前版本，但固定阵容的阻挡/索敌/漏怪控制不足以完成
  合法 28 生命通关。

历史盟约 0.3.3 / `mode_single_normal`：真实生命 28 第 9 回合归零，压力生命
999 可完成 14 个 wave。

详见 [`verification/2026-11-22-full-match.md`](verification/2026-11-22-full-match.md)
与 [`verification/2026-11-22-versioning.md`](verification/2026-11-22-versioning.md)。

## 9. 测试

```text
454 passed
```

覆盖：基本阻挡/击杀、block 容量导致漏怪、每回合生命损失封顶 10、无干员全漏、确定性重复结果、路径连续性、spawn 帧、帧顺序（spawn → DP → buff → enemy → ally → projectile → tick/release）、前摇帧对齐与中断、敌人索敌顺序（阻挡→taunt→最后部署）、敌方投射物命中、位移后静态地形回路径与下一帧阻挡、多地图官方/ fallback 路径、技能多目标/法术伤害/SP 充能、天赋/装备/盟约层数、装备自伤、真实 observation → 场景构建、真实数据回合倍率、DEF/RES 穿透/暴击/闪避/格挡、护盾与减伤、状态叠加/免疫/抵抗、元素 gauge/爆发/治疗、地图箱子/传送门、悬赏插入、Match 阶段/策略 draft/机变/悬赏/商店/战术决策、基础伤害矩阵（含链术师与移动换算）、技能/天赋木桩矩阵与自动施法规则、装备/盟约矩阵、阻挡归零释放、BornBugs 召唤与敌人技能攻击计数。

## 10. 下一步

1. 用真实战斗的逐秒/逐单位数据校准技能开启时机与目标选择，把技能/天赋/装备纳入伤害矩阵。
2. 逐个敌人校准技能/天赋（当前是通用数值模型，不是每个敌人的完整 AI）。
3. 补齐 blower/mire/coldWind 持续地形、turret 攻击、DATA-01/02 长尾与部分特殊策略指令效果。
4. 在 wave5 多路径/多干员场景上做 20–50 episode 稳定性评估。
5. 误差达到门槛后，才把 Python core 接入训练奖励；之前继续用上游 JS sim。
