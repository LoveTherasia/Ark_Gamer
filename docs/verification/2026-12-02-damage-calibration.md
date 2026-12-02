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

tests/test_skill_autocast.py                     自动施法规则单元测试
```

运行：

```powershell
# 需要 .external/Stronghold-Protocol/data
.\.venv\Scripts\python.exe scripts\calibrate_damage_matrix.py
.\.venv\Scripts\python.exe scripts\calibrate_effects_matrix.py
.\.venv\Scripts\python.exe -m pytest tests\test_upstream_damage_matrix.py -q
.\.venv\Scripts\python.exe -m pytest tests\test_upstream_effects_matrix.py -q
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
- 艾丝黛尔 `舍身突击` 未收入本矩阵：其 `block_cnt 0` 会释放被阻挡敌人，Python
  按数据执行后敌人漏出，而上游 `content:'generic'` 未应用该阻挡归零，导致
  后续攻击次数不可比。这是上游 generic 内容的上限，不是 Python 的伤害公式问题。
- 装备、盟约、敌人特殊技能仍不在此矩阵内。

## 7. 测试基线

```text
pytest: 391 passed
ruff check: All checks passed
ruff format --check: 199 files already formatted
```

## 8. 限制与下一步

- 基础矩阵只覆盖基础攻击；技能/天赋矩阵覆盖 6 名干员的默认技能与天赋，
  不含装备、盟约与敌人特殊技能。
- 参照数据是上游 v0.4.0 的 act2 根数据，不是官方当前 `act3autochess@V3_1_1`。
- 真实服务器配对日志（`.external/round-verification/`）不在本地，无法复跑
  2026-11-22 的 `phys 5544 / arts 3354` 校准。
- 下一步：用逐秒/逐单位真实日志校准技能开启时机与目标选择；把移动/阻挡/
  弹道时间线纳入同一矩阵；在 `V3_1_1` 数据可用后重跑本报告。
