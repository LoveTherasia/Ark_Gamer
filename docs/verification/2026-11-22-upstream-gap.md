# 与 Stronghold-Protocol 0.4.0 的机制差距（2026-11-22）

> 可逐项实现的任务清单见 [`../backlog/missing-mechanics.md`](../backlog/missing-mechanics.md)，
> 事实来源是 [`../backlog/missing-mechanics.json`](../backlog/missing-mechanics.json)。

## 1. 对比口径

上游参考：

```text
Stronghold-Protocol 0.4.0
  data/versions/act3autochess-v3_1/
  docs/SIM.md
  docs/META.md
  docs/design/engine.md
  docs/design/match.md
  docs/design/geometry-time.md
  server/sim/
  server/sim/content/kits/README.md
```

本项目实现：

```text
src/ark_gamer/simulator/deterministic.py
src/ark_gamer/simulator/effects.py
src/ark_gamer/simulator/scenario.py
src/ark_gamer/simulator/wave_scenario.py
src/ark_gamer/simulator/stronghold_scenario.py
src/ark_gamer/sandbox/stronghold.py
```

状态定义：

| 状态 | 含义 |
|---|---|
| ✅ | Python 内有对应执行路径，且已用真实数据跑过 |
| 🟡 | 读取/映射/部分执行，但语义不完整 |
| ⛔ | 未实现，或只由真实服务器执行 |

重要前提：下文的“未实现”指 **Python 引擎内部没有建模**。真实服务器路径
（stronghold-mcp + 上游 JS sim）仍然会执行这些机制；本项目只是没有在 Python
侧复刻它们。

---

## 2. 规模对比

当前规程数据：

| 项目 | 数量 |
|---|---:|
| 干员记录 | 310 |
| 敌人 | 343 |
| 敌人技能记录 | 189 |
| 盟约 | 26 |
| 装备 | 116 |
| 策略 | 61 |
| 效果 | 465 |
| 特训 entry | 93 |

上游代码规模：

| 项目 | 数量 |
|---|---:|
| `server/sim/*.js` 核心文件 | 22 |
| 干员 kit 文件 | 270 |
| 敌人内容模块 | 12 |
| 策略 skill 行 | 74 |

本项目：

| 项目 | 数量 |
|---|---:|
| Python simulator 文件 | 11 |
| 显式战斗引擎 | 1（`deterministic.py`） |
| 干员 kit / 分支职业行为 | 0 |
| 敌人专属 AI 模块 | 0 |

结论：当前 Python 侧不是“少几个字段”，而是**只实现了上游战斗引擎的一个数值子集**。

---

## 3. 战斗引擎差距

### 3.1 时间步与执行顺序

上游：

- 固定 `1 TICK = 1/30` 游戏秒；
- 每 tick 顺序：scheduled callbacks → spawns → DP → buffs/HP regen →
  enemies（attack/move/block）→ enemy tile index → allies（skill tick/attack）→
  rates → projectiles → auto-redeploys → boss pool → `tick` hook → 移除单位释放 →
  `time += TICK` → end checks；
- 有统一的 hook bus、`battle.after` / `battle.every`、事件优先级和重入规则。

我们：

- `SimScenario.tick_s` 默认 `0.1` 秒；
- 每帧顺序是手写的简化顺序；
- 没有 hook bus、事件优先级、定时器、重入规则；
- 没有 30Hz 帧对齐，也没有攻击间隔取整/帧边界处理。

影响：即使数值相同，攻击次数、技能时机、状态持续时间都可能与真实战斗不同。

### 3.2 路径、地形、地图装置

上游：

- 4 方向 SPFA flow field，箱子代价 1000，Bresenham 视线平滑；
- 箱子、围栏、深水区、感染地块、烟雾、沼泽、传送门、平台/土堆；
- 敌人会因障碍变化重寻路；
- 传送门 `disappear → wait → appear`；
- 巨型单位占据 5×3 受击区；
- 地图装置（箱子、平台、传送门、源石流发生装置等）。

我们：

- 直接读取 `waves.json` 的 `routes.start/end/checkpoints`，按直线展开；
- 没有障碍、地形、装置、传送、重寻路；
- `route` 只是静态折线，敌人沿折线进度前进；
- 没有地图格属性参与移动、阻挡或部署合法性。

状态：⛔

### 3.3 阻挡与碰撞

上游：

- 使用碰撞半径/中心距离判定，不是格子相等；
- 地面阻挡半径 0.7071，空中 0.8944 × 倍率；
- 阻挡重量、空中阻挡、不可阻挡、睡眠释放、恐惧释放；
- 阻挡者可被抢走/接管，敌人可穿过去；
- 干员被眩晕时释放阻挡；
- 巨型单位、围墙/围栏、高台/低地。

我们：

- `operator.position.key() == enemy.current_tile.key()` 才阻挡；
- 只检查 `block` 数量；
- 没有重量、空中阻挡、不可阻挡、释放、接管、碰撞半径；
- 没有地形高度、围栏、高台。

状态：🟡（只有“格子相遇 + 阻挡数”）

### 3.4 索敌与目标选择

上游：

- 阻挡者优先、taunt/仇恨、最后部署顺序、特殊优先级；
- 地面/空中限制、隐匿/迷彩、沉睡/无敌、不可选中；
- 范围用碰撞箱和格子判定两套；
- 敌方远程攻击、AOE、光环、区域选择；
- 敌人有 `rangeRadius`、`applyWay`、`blockFree` 等 profile 差异。

我们：

- 干员在 `range_tiles` 内按 `enemy.progress` 最大值选目标；
- 敌人只会攻击阻挡自己的干员；
- 没有 taunt、仇恨、部署顺序、空中限制、隐匿、迷彩、AOE、远程敌人。

状态：🟡（单一索敌规则）

### 3.5 伤害、治疗、护盾

上游：

- `phys / arts / true / elemental` 四类；
- DEF/RES 固定/百分比穿透；
- 暴击/闪避/格挡、护盾/屏障、伤害减免、受伤倍率；
- `injury` / `observeInjury` 伤判链；
- 治疗多种模式（普通/再生/恢复）、禁疗、孤立、治疗转移；
- 无来源伤害、生命流失、限伤；
- 元素伤害与元素损伤分开。

我们：

- 只有 `phys / arts / true`；
- `_damage` 是最简单的 `attack - defense` / `res` 减免；
- 没有穿透、暴击、闪避、格挡、护盾、伤判链；
- 没有治疗、禁疗、孤立；
- 没有元素伤害/元素损伤。

状态：🟡（基础三类伤害）

### 3.6 状态、Buff、元素

上游状态表包括：

```text
stun freeze cold sleep slow sluggish bind fragile
artsFragile physFragile elemFragile silence fear tremble
palsy disarm stealth reveal camou invulnerable levitate
groundbind attract resist taunt weaken aspdDown defDown resDown
```

以及元素：

```text
burn neural apoptosis erosion necrosis
元素 gauge、爆发、爆发冷却、损伤抵抗、元素抗性、元素治疗
```

我们：

- 只有 `stun / freeze / sleep / fear`；
- 只实现“停止行动”简化语义；
- 没有 cold、slow、bind、silence、disarm、stealth、camouflage、
  invulnerable、levitate、groundbind、attract、resist、taunt、weaken、
  fragile、palsy、tremble；
- 没有元素 gauge/爆发；
- 没有“同名效果取最高/刷新/叠加/独立”规则；
- 没有状态免疫/抵抗/浮空重量规则。

状态：⛔（除四种控制状态外）

### 3.7 技能系统

上游：

- SP 类型：time / attack / hurt；
- 技能种类：duration / ammo / instant / charges / passive / toggle；
- 触发规则：DEFAULT、SKILL_RANGE、ACTIVE_RANGE、TAKE_DAMAGE、
  SP_FULL、CUSTOM_RANGE、SEARCH、GDGLOW_SKILL_2、NEVER 等；
- 充能、弹药、手动关闭、技能结束回调、技能范围；
- 自动操作 3 秒冷却、初始部署冷却；
- 技能期间阻回、SP 锁、攻击回复不计；
- 治疗技能、DP 技能、召唤技能、范围 AOE、弹道。

我们：

- 只取一个选中技能；
- 支持 `INCREASE_WITH_TIME`、`INCREASE_WHEN_ATTACK`、
  `INCREASE_WHEN_TAKEN_DAMAGE` 的部分语义；
- 自动施法或固定 `cast_at_s`；
- 支持倍率、攻击间隔、多目标、伤害类型、四种状态；
- 没有充能/弹药/passive/toggle、触发规则、技能范围、结束回调、
  阻回、自动操作冷却、召唤、治疗、DP。

状态：🟡（单技能数值子集）

### 3.8 职业与分支

上游 `server/sim/professions.js` 为每个子职业定义行为，例如：

- 速射手优先空中、攻城手优先最重、领主对空/近战倍率；
- 扩散术师/炮手/轰击术师/投掷手不同 AOE；
- 链术师、回环射手、秘术师、阵法术师；
- 医师/群愈师/链愈师/行医/咒愈师；
- 吟游者、工匠、要塞、武者/收割者、强攻手/粉碎者/推击手；
- 解放者、战术家、钩索师、傀儡师、陷阱师、怪杰、商人等。

我们：

- 没有子职业行为表；
- 只有基础 `dmgType`、范围、阻挡、攻击间隔；
- 所有干员走同一套攻击/索敌逻辑。

状态：⛔

### 3.9 敌人 AI

上游：

- 攻击前摇/攻击 clip、远程攻击、弹道、持续施法；
- 技能占用攻击间隔、技能优先级、随机选择；
- 转阶段、重生、复活、分裂、死亡爆炸、死亡召唤；
- 光环、伤害区域、污染、毒雾；
- 隐匿/暴露、不可阻挡、自缚、浮空/缚地；
- Boss 部件、领袖伤害转移、共享血池；
- 巨型单位碰撞箱。

我们：

- 敌人只会攻击阻挡者；
- 敌人技能按 `spCost`/`cooldown` 触发，支持倍率/连击/治疗/
  四种状态/简单召唤；
- 没有远程攻击、前摇、弹道、转阶段、重生、死亡分裂、
  光环、区域、隐匿、Boss 部件。

状态：🟡（通用技能子集）/ ⛔（专属 AI）

### 3.10 召唤物与地图角色

上游：

- 干员 token 召唤（召唤师、战术家、工匠、陷阱师等）；
- token 有独立属性、技能、天赋、部署限制、回收规则；
- 地图角色、装置、Boss 部件；
- 召唤物与本体共享/独立属性和技能。

我们：

- 只有敌人技能 `enemy_key` 的简单子敌人召唤；
- 没有干员 token、token 技能/天赋、部署限制、回收；
- 没有地图角色/装置。

状态：⛔（干员召唤）/ 🟡（敌人简单召唤）

### 3.11 战斗结果

上游 `BattleResult` 包含：

- 每单位伤害/击杀/治疗/承伤/攻击次数；
- 漏怪明细、来源玩家、Boss 伤害；
- 层数变化、金币、完美击杀；
- 事件流和快照。

我们：

- 只有击杀/漏怪/伤害类型/存活数/`applied_effects`；
- 没有每单位统计、Boss 伤害、层数、金币、事件流。

状态：🟡

---

## 4. Match / 经济 / 整备期差距

上游 `Match` 流程：

```text
LOBBY → INFO_CHECK → BAND_DRAFT → BATTLE_CHECK
→ ROUND_START → [SP_DRAFT] → PREP → COMBAT → UNITE → SETTLE
→ ... → FINAL_ASSAULT / HIDDEN_CORE → RESULT
```

我们：

- `sandbox/stronghold.py` 只做 observation → `GameState` 和动作翻译；
- `sandbox_train.py` 通过真实服务器走房间/准备/作战；
- Python 内没有 Match 状态机、没有本地经济/商店/抽卡/合成/结算。

### 4.1 未实现的经济与整备

- 金币、收入、利息、临时金币；
- 商店刷新/冻结/升级/等级上限/价格；
- 共享卡池、复制、合成、精锐化、售出；
- 手牌/备战席/装备区/溢出区；
- 干员持有、潜能、练度、自选编队；
- 装备穿戴/卸下/退回/消耗；
- 盟约层数/激活/灰禁/分组；
- 策略选择、策略指令、技能解锁；
- 机变卡、悬赏决策、机密商店、战术决策；
- 奖励、评分、奖杯、结算。

状态：⛔（Python 内部）；真实服务器路径由 MCP 代执行。

### 4.2 多人 / 联防 / Boss

- 多人房间、座位、准备、掉线、AI 托管；
- 联防规划、helper、漏怪分配；
- Final Assault 配对、共享 Boss 血池、加时；
- Hidden Core 条件；
- 观战、回放、重连。

状态：⛔

---

## 5. 出怪生成器差距

上游：

```text
match seed
  → deriveSeed(seed, "setup")
  → 关卡/类型/Boss
  → deriveSeed(setupRng.state(), "waves:schedule")
  → 15 回合类型表
  → 每回合 pickRoundEntry
  → 占位符替换 / 移动类型过滤 / countFormula
```

我们：

- `waves.json` 模板直接转 spawn；
- 没有 `setupMatchWaves`、类型表、加权 entry、`inactiveEnemyKeys`；
- 没有 `replacedCount`、移动类型过滤、数量重算；
- 没有 match seed → 敌人组合的复现。

状态：⛔

影响：当前离线 14 回合链的敌人组成仍是“模板占位敌人”，不是服务器 seed 结果。

---

## 6. 数据/效果覆盖现状

当前规程 `act3autochess@V3_1` 键级覆盖：

| 状态 | 不同键 | 数值条目 |
|---|---:|---:|
| supported | 297 | 2383 |
| partial | 156 | 853 |
| unsupported | 856 | 2281 |
| 合计 | 1309 | 5517 |

注意：`supported` 只表示“有执行路径”，不表示每个使用场景都正确。

未实现的 top 键/类别（按出现次数）：

```text
interval / attack@interval        攻击间隔字段未统一
value / cost / coin / round       经济、费用、回合逻辑
hp_recovery_per_sec*              生命回复
ct / trigger_time                 技能触发时机
taunt_level / one_minus_status_resistance
move_speed / sluggish / cold      移速/减速/寒冷
deathrattle.* / DeadSpawn.cnt     死亡分裂/召唤
respawn_time / Revive[Trigger]    复活/重生
ep_damage_* / ep_heal_ratio       元素损伤/治疗
attack@force / def_penetrate      位移/穿透
attack@cnt / attack@max_stack_cnt 连击/层数
attack@projectile_range           弹道/射程
```

敌人技能：

```text
189 条技能记录
93 条可执行
96 条仍不可执行
```

---

## 7. 建议优先级

### P0：让离线战斗“结构上可信”

1. **30Hz 固定步长 + hook bus**：重写/包裹当前 `deterministic.py` 的帧循环。
2. **种子出怪生成器**：移植 `setupMatchWaves` / `makeTypeSchedule` /
   `pickRoundEntry` / `replacedCount`。
3. **路径/阻挡/碰撞**：SPFA、障碍、地形、碰撞半径、空中/地面。
4. **敌人远程攻击 + 前摇 + 弹道**。
5. **伤害/治疗/护盾/伤判链**：至少 phys/arts/true/elemental、DEF/RES 穿透、
   护盾、伤害减免。
6. **技能运行时**：充能/弹药/passive/toggle、触发规则、技能范围、阻回。

### P1：补内容行为

7. 状态/元素：cold、slow、silence、levitate、元素 gauge/爆发。
8. 子职业行为：先做当前卡池中高频的 10–15 个分支。
9. 干员 token/召唤、地图装置。
10. 敌人转阶段/重生/死亡分裂/光环/区域。
11. 盟约/策略/装备的非数值效果。

### P2：Match / 经济 / 多人

12. 商店、金币、卡池、合成、装备区。
13. 策略 draft、机变、悬赏、奖励。
14. 联防、Final Assault、Hidden Core、结算。
15. 回放/重连/AI 托管。

### P3：适配层

16. 0.4.0 规程房间/MCP 验证。
17. `stronghold-mcp` 版本字段、规程模式、observation 字段。
18. 真实服务器 seed 捕获与复现。

---

## 8. 战略选择

有两条路：

1. **继续 Python 复刻**：控制力强，但需要补 P0–P2，工作量接近重写一个战斗
   + Match 引擎。
2. **上游 JS sim 作为 oracle**：Python 只做决策、特征、训练和解释；
   战斗/经济仍由真实服务器或上游 Node sim 执行。这样更快得到可信反馈，
   但 Python 侧不能离线自洽。

当前项目已有真实服务器 + MCP 路径，短期更稳妥的是：

- Python 继续做 observation/决策/知识库；
- 战斗训练优先使用上游 JS sim 或真实服务器；
- Python 战斗引擎只作为“可解释近似”和校准工具，逐步补 P0。

无论选哪条，**不能把当前 Python 引擎的 14 wave 结果当作真实通关结论**。

---

## 9. 复现与证据

```powershell
# 当前规程数据规模与覆盖
ark-gamer data summary
ark-gamer data effect-coverage `
  --data-dir .external/Stronghold-Protocol/data/versions/act3autochess-v3_1 `
  --json-report data/processed/effect-coverage-act3.json

# 敌人技能覆盖
.\.venv\Scripts\python.exe scripts\report_enemy_effects.py `
  --output data/processed/sim_eval/enemy-effects-act3.json

# 当前 Python 引擎
.\.venv\Scripts\python.exe scripts\simulate_full_match.py --life 999
```

上游文档位置：

```text
.external/Stronghold-Protocol/docs/SIM.md
.external/Stronghold-Protocol/docs/META.md
.external/Stronghold-Protocol/docs/design/engine.md
.external/Stronghold-Protocol/docs/design/match.md
.external/Stronghold-Protocol/server/sim/
.external/Stronghold-Protocol/server/sim/content/kits/README.md
```
