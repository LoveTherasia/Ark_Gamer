# 伤害结构与模拟战斗校准（2026-12-02）

## 1. 目标

在缺少真实服务器逐秒日志的情况下，用上游 `Stronghold-Protocol` 的 JS 模拟器
作为参照，建立可复现的**基础战斗伤害矩阵**，找出 Python 核心在伤害公式、
移动、攻击节奏和目标选择上的结构性差异，并把结果固化成测试。

参照方式：

```text
上游 Stronghold-Protocol v0.4.0
  makeBattle({ content: 'none', seed: 7, timeLimit: 40 })
  flat stage，路线 row 9 / col 10 → 2
  单干员 + 1~2 个敌人

Python
  SimScenario(max_time_s=40) + 同一路线 + apply_effects=False
  seed=7
```

`content: 'none'` / `apply_effects=False` 关闭技能、天赋、装备、盟约与敌人技能，
只比较基础攻击、DEF/RES、移动和阻挡。

## 2. 场景矩阵

5 名干员 × 5 类敌人 × 1–2 个敌人，共 18 个场景：

- 干员：隐现（速射狙）、惊蛰（链术师）、深靛（秘术师）、艾丝黛尔（群卫）、角峰（重装）
- 敌人：源石虫（0 防 0 抗）、幽灵（350 防 35 抗）、重甲（300 防 0 抗）、
  磐蟹（150 防 10 抗）、法术大师（200 防 25 抗）

## 3. 发现并修复的结构性问题

### 3.1 敌人移动速度少乘 0.5

上游 `server/sim/constants.js`：

```js
export const MOVE_SCALE = 0.5; // tilesPerSecond = moveSpeed × MOVE_SCALE
```

Python 原来直接使用 `moveSpeed` 作为格/秒，所有敌人接触、攻击、漏怪时间整体
提前约一半。修复后 18 个场景总伤害误差从 **2229.7** 降到 **1101.3**。

### 3.2 链术师按格子距离弹射

上游按连续坐标 `hypot(e.x - prev.x, e.y - prev.y)` 判定 `CHAIN_RADIUS = 1.7`；
Python 按路径格子距离，导致两个敌人实际相距 1.45 格时被当成 2 格而断链。
改为连续坐标距离。

### 3.3 链术师只减速弹射目标

上游对**主目标与每个弹射目标**都施加 `sluggish`（移动速度 ×0.2，0.5 秒）；
Python 只减速弹射目标，主目标保持原速，二者间距被拉大，后续弹射更容易断链。
修复后链术师场景误差从 **1013.6** 降到 **337.9**。

### 3.4 主目标死亡后提前断链

上游从上一个受击目标**最后的位置**继续弹射，即使该目标已被这一击击杀；
Python 在 `current not in enemies` 时直接 `break`。改为继续从死亡目标的位置弹射。

## 4. 校准结果

```text
18/18 场景在容差内
15/18 场景伤害完全一致（误差 0.0）
总绝对伤害误差：2229.7 → 1101.3 → 425.5
```

| 场景 | JS 伤害 | Python 伤害 | 误差 | 攻击 PY/JS | 状态 |
|---|---:|---:|---:|---:|---|
| sniper_slime_1 | 550.0 | 550.0 | +0.0 | 2/2 | PASS |
| sniper_slime_2 | 1100.0 | 1100.0 | +0.0 | 4/4 | PASS |
| caster_slime_1 | 550.0 | 550.0 | +0.0 | 2/2 | PASS |
| caster_slime_2 | 1100.0 | 1100.0 | +0.0 | 2/2 | PASS |
| mystic_slime_1 | 550.0 | 550.0 | +0.0 | 1/1 | PASS |
| guard_slime_1 | 550.0 | 550.0 | +0.0 | 2/2 | PASS |
| tank_slime_1 | 550.0 | 550.0 | +0.0 | 2/2 | PASS |
| sniper_aghost_1 | 2520.0 | 2448.0 | -72.0 | 34/35 | PASS |
| caster_aghost_1 | 3800.0 | 3800.0 | +0.0 | 12/12 | PASS |
| mystic_aghost_1 | 3800.0 | 3800.0 | +0.0 | 4/5 | PASS |
| sniper_duphlx_1 | 2928.0 | 2928.0 | +0.0 | 24/24 | PASS |
| caster_duphlx_1 | 4000.0 | 4000.0 | +0.0 | 8/8 | PASS |
| mystic_duphlx_1 | 4000.0 | 4000.0 | +0.0 | 2/2 | PASS |
| guard_duphlx_1 | 4000.0 | 4000.0 | +0.0 | 19/19 | PASS |
| tank_duphlx_1 | 359.9 | 344.3 | -15.7 | 22/23 | PASS |
| sniper_mpcar_2 | 2000.0 | 2000.0 | +0.0 | 10/10 | PASS |
| caster_mpcar_2 | 3351.5 | 3013.6 | -337.9 | 6/6 | PASS |
| guard_mpcar_2 | 4000.0 | 4000.0 | +0.0 | 9/9 | PASS |

### 剩余差异

| 场景 | 差异 | 解释 |
|---|---|---|
| `sniper_aghost_1` | 少 1 次攻击（72 伤害） | 40 秒边界上少一帧；双方都未击杀，结果一致 |
| `tank_duphlx_1` | 少 1 次攻击（15.7 伤害） | 同上；敌人仍在场，上游在超时把存活计为漏怪 |
| `caster_mpcar_2` | 少 1 次链弹射（337.9 伤害） | 第二个敌人在 Python 中早约 0.5 秒漏怪，少一次在射程内的链跳 |
| `mystic_aghost_1` | 攻击计数 4 vs 5 | 伤害完全一致；上游把击杀那一下计入攻击，Python 未计 |

这些差异不改变击杀/漏怪结果，已作为“计时边界”在 fixture 中单独标注容差。

## 5. 固化的回归资产

```text
tests/fixtures/upstream_damage_matrix.json      基础攻击 JS 参照 + 场景参数
tests/test_upstream_damage_matrix.py             18 个基础伤害参数化回归
scripts/calibrate_damage_matrix.py               重新生成基础伤害报告

tests/fixtures/upstream_effects_matrix.json      技能/天赋 JS 参照 + 木桩参数
tests/test_upstream_effects_matrix.py            5 个技能/天赋参数化回归
scripts/calibrate_effects_matrix.py              重新生成技能/天赋报告

tests/fixtures/upstream_loadout_matrix.json      装备/盟约 JS 参照 + 场景参数
tests/test_upstream_loadout_matrix.py            7 个装备/盟约参数化回归
scripts/calibrate_loadout_matrix.py              重新生成装备/盟约报告

tests/test_skill_autocast.py                     自动施法规则单元测试
tests/test_block_zero.py                         block_cnt:0 释放阻挡回归
tests/test_enemy_special_skills.py               BornBugs 召唤与敌人特殊技能回归
```

运行：

```powershell
# 需要 .external/Stronghold-Protocol/data
.\.venv\Scripts\python.exe scripts\calibrate_damage_matrix.py
.\.venv\Scripts\python.exe scripts\calibrate_effects_matrix.py
.\.venv\Scripts\python.exe scripts\calibrate_loadout_matrix.py
.\.venv\Scripts\python.exe -m pytest tests\test_upstream_damage_matrix.py -q
.\.venv\Scripts\python.exe -m pytest tests\test_upstream_effects_matrix.py -q
.\.venv\Scripts\python.exe -m pytest tests\test_upstream_loadout_matrix.py -q
```

报告写入 `data/processed/calibration/`（已 gitignore）。

## 6. 技能与天赋矩阵（自动施法）

### 6.1 自动施法规则

按「技能释放范围出现敌人，或受到攻击时尝试释放」实现：

| trigger | 条件 |
|---|---|
| `DEFAULT` / `SEARCH` / `ACTIVE_RANGE` | 攻击范围内有可选敌人（治疗技能看受伤友军） |
| `SKILL_RANGE` / `CUSTOM_RANGE` | 技能 `rangeGrid` 内有可选敌人；无自定义范围时回退攻击范围 |
| `TAKE_DAMAGE` | 受到伤害后尝试；**需要目标的技能**（伤害覆盖、额外目标、on-hit 状态、元素）还必须有可选敌人 |
| `SP_FULL` | 技力满即可释放，不要求敌人 |
| `GDGLOW_SKILL_2` | 全场有可选敌人 |

纯自我增益（攻击力/防御/阻挡等）在受击后没有敌人也能释放；带 `attack@...`
或伤害类型的技能没有目标时不会释放。规则由 `tests/test_skill_autocast.py`
覆盖。

### 6.2 木桩对照

用上游 `makeBattle(content:'generic')`（只装通用技能/天赋，不装敌人特殊模块）
对同一组干员跑 60 秒木桩（100000 HP；静止或低速接触后攻击），双方都使用自动施法：

| 场景 | JS 伤害 | Python 伤害 | 误差 | casts PY/JS | atk PY/JS | 状态 |
|---|---:|---:|---:|---:|---:|---|
| auto_inside（隐现 S2） | 37473.6 | 38570.8 | +1097.2 | 2/2 | 69/68 | PASS |
| auto_leizi（惊蛰 S2） | 18550.0 | 18550.0 | +0.0 | 1/1 | 27/27 | PASS |
| auto_indigo（深靛 S2） | 16578.0 | 16578.0 | +0.0 | 1/1 | 18/18 | PASS |
| auto_liskam（雷蛇 S2） | 18012.7 | 18029.5 | +16.8 | 1/1 | 43/44 | PASS |
| auto_excu（送葬人 S2） | 27585.0 | 27585.0 | +0.0 | 1/1 | 30/30 | PASS |

```text
5/5 场景在容差内
3/5 伤害完全一致
总绝对伤害误差：1114.0
```

- 5 个场景都实际释放了技能；`auto_liskam` 的 `TAKE_DAMAGE` 需要先接触并受击。
- `auto_inside` 差约 1 次攻击，`auto_liskam` 差 1 次攻击与 16.8 伤害，
  属于 60 秒边界/最后一击计数。
- 艾丝黛尔 `舍身突击` 未收入技能矩阵：其 `block_cnt 0` 会释放被阻挡敌人，
  Python 按数据执行后敌人漏出，而上游 generic 未应用该阻挡归零，两者后续
  攻击次数不可比。阻挡归零行为单独核实，见 §8。

## 7. 装备与盟约矩阵

上游 `makeBattle(content:'full')`（装备/盟约模块启用）并用 `kits` 把干员覆盖成
generic kit，木桩 100000 HP。Python 侧用 `equipment_effect` / `bond_effect` 附加
同一份真实数据：

| 场景 | 内容 | JS 伤害 | Python 伤害 | 误差 | 状态 |
|---|---|---:|---:|---:|---|
| load_control | 无 | 37473.6 | 38570.8 | +1097.2 | PASS |
| item_atk | 维式重锤 ATK+15% | 41778.0 | 42938.5 | +1160.5 | PASS |
| item_atk_aspd | 加速维式重锤 ATK+25% ASPD+30 | 52560.1 | 53762.8 | +1202.7 | PASS |
| bond_solo | 独行 ×1 | 37654.4 | 37654.4 | +0.0 | PASS |
| bond_preci | 精准 ×2 | 35862.9 | 35862.9 | +0.0 | PASS |
| bond_yan | 炎 ×3 | 22227.7 | 22227.7 | +0.0 | PASS |
| item_bond | 维式重锤 + 精准 ×2 | 40380.9 | 40380.9 | +0.0 | PASS |

```text
7/7 场景在容差内
4/7 伤害完全一致
总绝对伤害误差：3460.4
```

- 装备场景的无木桩/装备对照差约 1 次攻击；三个纯盟约场景与装备+盟约组合伤害
  完全一致。
- 这轮对照发现并修复了一个真实结构问题：Python 原来把天赋/装备/技能的攻击力
  百分比**逐项相乘**，官方与上游是**相加**（`(base + flat) × (1 + Σpct)`）。
  修正后 `bond_solo` / `bond_preci` / `bond_yan` / `item_bond` 全部对齐。
- `bond_solo` 总伤害一致，但 Python 把技能「剑雨」的一部分归为 arts、上游
  generic 归为 phys；属于 generic 技能分类差异，已按总伤害容差记录。

## 8. 阻挡归零（`block_cnt: 0`）核实

艾丝黛尔 S2「舍身突击」的 `bb` 含 `block_cnt: 0`。核实结论：

- 游戏数据语义明确：技能持续期间阻挡数变为 0，已阻挡敌人会被释放。
- Python `skill_from_record` 把它解析为 `block_set = 0`，`_apply_skill_stats`
  设置 `state.block = 0` 并调用 `_release_excess_blocked`，技能结束后恢复。
- 上游 `content/generic.js` 的 `set()` 明确忽略 0 值
  (`if (v !== undefined && Number.isFinite(v) && v !== 0)`)，因此 generic kit
  没有应用这条 mod；这不是 Python 的过度实现。
- `tests/test_block_zero.py` 锁定了「block 1 → 0 → 释放敌人 → 技能结束恢复 1」
  的行为。

## 9. 敌人特殊技能（首轮）

用高血量、0 攻击的合成干员贴身承受，排除干员击杀与远程 AI 干扰，
对比上游 `content:'full'`：

| 敌人 | 技能 | JS 承伤 | Python 承伤 | 结论 |
|---|---|---:|---:|---|
| 粉碎攻坚手 | `stuncombat` | 3000 | 13000 | 眩晕时序/覆盖率仍有差异 |
| 重弩突袭者 | `CrossAttack` | 2400 | 6800 | 蓄力/对齐/眩晕已实现；攻击序列仍有差距 |
| 无胄盟清扫小队 | `PowerAttack` | 11050 | 7700 | 远程停步/侵蚀已接入，攻击序列仍不同 |
| 暴鸰 | `boomb` | 800 | 800 | 投弹流程已实现，承伤一致 |
| 枯朽萃聚使徒 | `BornBugs` | 3000 | 5500 | 召唤 + 枯朽之种自爆已接入，整体节奏仍不同 |

本轮补充：

- `BornBugs` 召唤：`enemy_skills` 现在把它映射为 `enemy_1269_nhfly` ×3，
  由现有 enemy-summon 流程生成；`tests/test_enemy_special_skills.py` 覆盖。
- 敌人技能攻击计数：按上游 `helpers.js nthOf(spCost) = spCost + 1`，
  `spCost` 为 N 的技能在第 N+1 次攻击触发，而不是第 N 次。
- 修复眩晕结束后的「补攻击爆发」：干员的 `next_attack` 若已过期，现在只攻击
  一次并从当前时间重新计时；此前会在 0.2 秒内连发 6 次（粉碎攻坚手场景从
  54 次攻击降到 35 次）。`tests/test_enemy_special_skills.py` 锁定该行为。
- `CrossAttack`：按上游实现对齐目标（同行/列、6 格内）、1.4 秒蓄力、施法期间
  停步/缴械、法术伤害与 5 秒眩晕；被打断时取消射击。`tests/test_enemy_special_skills.py`
  覆盖 aim/shot 与 stun。
- `boomb`：暴鸰不进行普通攻击；目标进入 2 格后 0.267 秒投弹，炸弹以 5 格/秒
  飞行；落地对主目标与周围 8 格造成 100% ATK 物理伤害，0.667 秒后施法结束并
  永久获得 200% 移速；投弹前被眩晕会取消并重新蓄力。回归覆盖
  cast/release/land/finish 与移速提升。
- 枯朽之种：不进行普通攻击；2 格内出现干员时进入不可选中/无敌/不可阻挡状态，
  以 10 格/秒扑向最近目标，命中造成 100% ATK 物理伤害并自毁；目标提前死亡时
  只飞到最后一个位置后消失。`tests/test_enemy_special_skills.py` 覆盖
  SeedDive / hit 与自毁。
- 远程停步：敌人攻击前摇与后摇按 `attackAnim.hit/dur` 占用移动时间
  （无 clip 时后摇 0.35 秒），期间 `hold_until` 阻止移动，与上游 `attackStand`
  对齐。
- 敌人元素附着：按上游手写映射为 `enemy_1183_mlasrt` 等补充 element
  （侵蚀/神经），技能命中时累积元素 gauge。
- `stuncombat`：按上游 `nthAttackStatus` 语义，改为**每第 N 次普通攻击**
  附带眩晕（`N = spCost + 1`），不再额外触发一次技能攻击；粉碎攻坚手为每 3 次
  攻击眩晕 7 秒。`tests/test_enemy_special_skills.py` 锁定该计数。
- 攻击回合节奏：`CrossAttack` / `DeathEye` / `Cannon` 现在只在 `next_attack`
  就绪时起手，技能持续 + 冷却写回 `next_attack`，视为占用该次攻击回合；
  避免技能与普通攻击并行、产生额外攻击次数。
- `DeathEye`：普通攻击附带 25% ATK 的凋亡损伤；技能锁定范围内优先级最高目标，
  持续 8 秒、每秒 40% ATK 法术伤害，结束时对目标及周围 1 格附加 200% ATK
  凋亡损伤；眩晕/沉默/目标死亡会中断。
- `Cannon`：锁定范围内生命上限最高的干员，以其为中心生成 9 格炮击区，
  5 秒内每 0.5 秒对区内生命比例最高者造成 55% ATK 法术伤害；炮击期间免疫
  眩晕/冻结/寒冷/浮空/睡眠。
- `Rush`：复仇者在未被阻挡且目标进入 1.5 格时获得 4.5 秒 ×3 移速。
- `blink` / `Blink`：被阻挡时沿路径前移 1.5 格、释放阻挡并短暂无敌/不可阻挡。
- `InvisibleCombat`：被阻挡时普通攻击按 `atk_scale`（2×）结算。
- `Flame` 技能在当前上游 `kitHolyGuard` 中未被使用；Boss 脚本首轮已接入
  奇美拉：受伤后激活，0.5 秒脉冲对 1.2 格内干员造成 50 真实伤害；`Doom`
  等其余 Boss 脚本仍待逐 Boss 移植。
- Boss 流程：`BossEncounter` 现在按 `bosses.json` 的 `templates[mode].template`
  选择 Boss 波，而不是让生成波次覆盖模板。`scripts/verify_boss_flow.py`
  端到端输出共享血池、字段伤害、漏怪、LP 扣减与生命剩余；本地 act2 数据
  `boss_4` 实测 Boss 承伤 **1488.6**、池 707261/708750。
- Boss 技能：`Tidewater` / `Rockfall` 通过通用技能流程执行；`ShieldBurst` /
  `ShieldBurstReborn` 已实现护盾（2500/3000，15 秒）与到期半径 3 的
  6×/8× 法术爆发。`SummonTentac` 的 `branch_id` 没有对应敌人数据，`Doom`
  的 `value` 也没有可解析效果，二者属于数据缺口；多阶段 Boss 脚本仍未移植。
- `TripleAttack`：凋零骑士选择最多 3 个目标，2.5 秒后对每个目标及其十字 1 格
  造成 160% ATK 法术伤害；占用攻击回合。
- `ChargeAttack`：腐败骑士对阻挡者蓄力 4 秒，结束时对阻挡者及其十字 1 格
  造成 300% ATK 物理伤害；蓄力期间缴械，被眩晕会取消。
- `AOEAttack`：悖谬暴虐兵长的 150% 攻击附带 1 格溅射；`StunAttack` 按
  `atk_scale 0.7 + stun 25s` 解析并由通用技能流程执行；`InvisibleShield` 改为
  给范围内其他敌人施加隐匿（而非护盾），持续 3 秒。
- `PollutedRangedAtk`：初始技力满，首次攻击与之后每 3 次攻击触发秽蚀轰击；
  只选择地面目标；阻挡时普通攻击造成 200% 伤害；在目标位置留下 10 秒污染
  区域，每秒对范围内单位造成 50/25 真实伤害。
- 已有的通用技能仍可用：`PowerAttack` 的 `atk_scale`、`stuncombat` /
  `CrossAttack` 的眩晕、`boomb` 的移速字段、死亡爆炸/分裂数据。

仍属手写敌人 kit 的部分（未在通用引擎复刻）：

- 敌人技能的逐次攻击序列、攻击间隔占用与对齐目标（`CrossAttack`）；
- `boomb` 的投弹 AoE 与「不进行普通攻击」；
- 枯朽之种的追踪/自爆弹道；
- 远程敌人的停步距离与目标重选。

这些差距不能靠 `enemies.json` 的数值 blackboard 自动推导，需要逐敌人移植
上游 `server/sim/content/enemies/*` 的 kit。

## 10. 测试基线

```text
pytest: 423 passed
ruff check: All checks passed
ruff format --check: 204 files already formatted
```

## 11. 限制与下一步

- 基础矩阵覆盖基础攻击；技能/天赋矩阵覆盖 5 名干员；装备/盟约矩阵覆盖
  3 件装备类效果与 3 个盟约。敌人特殊技能与手写干员 kit 仍不在矩阵内。
- 参照数据是上游 v0.4.0 的 act2 根数据，不是官方当前 `act3autochess@V3_1_1`。
- 真实服务器配对日志（`.external/round-verification/`）不在本地，无法复跑
  2026-11-22 的 `phys 5544 / arts 3354` 校准。
- 下一步：用逐秒/逐单位真实日志校准技能开启时机与目标选择；把移动/阻挡/
  弹道时间线纳入同一矩阵；在 `V3_1_1` 数据可用后重跑本报告。
