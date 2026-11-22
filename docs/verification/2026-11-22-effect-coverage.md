# Python 引擎效果覆盖记录（2026-11-22）

## 0. 当前规程 `act3autochess@V3_1`

当前默认数据版本的效果覆盖：

| 状态 | 不同键 | 数值条目 |
|---|---:|---:|
| supported | 297 | 2383 |
| partial | 156 | 853 |
| unsupported | 856 | 2281 |
| 合计 | 1309 | 5517 |

```powershell
ark-gamer data effect-coverage `
  --data-dir .external/Stronghold-Protocol/data/versions/act3autochess-v3_1 `
  --report data/processed/effect-coverage-act3.md `
  --json-report data/processed/effect-coverage-act3.json
```

这仍只是“键级可执行性”统计，不代表所有规程机制已经复刻；元素、弹道、地图装置、
召唤/分裂、非数值经济效果仍是主要缺口。

以下 §1–§8 是历史 `0.3.3 / act2autochess@V2_2` 记录。

## 1. 目的

把真实 0.3.3 数据中的 blackboard 字段逐项分类，明确哪些已经进入
`DeterministicBattleSimulator`，哪些只做了部分解释，哪些仍未实现。这样
“已实现/未实现”不靠记忆，而是可重复扫描。

```powershell
ark-gamer data effect-coverage `
  --data-dir .external/Stronghold-Protocol-033/data `
  --report data/processed/effect-coverage.md `
  --json-report data/processed/effect-coverage.json
```

## 2. 总览

| 状态 | 不同键 | 数值条目 |
|---|---:|---:|
| supported | 227 | 1996 |
| partial | 117 | 761 |
| unsupported | 580 | 1665 |
| 合计 | 924 | 4422 |

数值条目按出现次数统计；同一个键可能同时出现在干员技能、天赋、装备、盟约、
策略、敌人技能/天赋中，因此来源明细的条目数会大于总数。

## 3. 来源

| 来源 | 不同键 | 条目数 |
|---|---:|---:|
| `chess.skill` | 290 | 3203 |
| `chess.talent` | 148 | 2468 |
| `chess.trait` | 58 | 2074 |
| `item` | 53 | 1886 |
| `bond` | 85 | 1061 |
| `band` | 48 | 895 |
| `enemy.talent` | 348 | 538 |
| `enemy.skill` | 65 | 1811 |

## 4. 已执行（supported）

### 干员/装备/盟约/策略

- `atk`、`max_hp`、`def`、`magic_resistance` 百分比/固定值
- `attack_speed`、`base_attack_time`
- `block_cnt`
- `damage_scale`、`damage_resistance`
- `self_damage_per_sec`（装备自伤）
- `sp`、`sp_recovery_per_sec`（初始 SP / 受击 SP / 时间回复）
- 盟约层数缩放：`base_atk`、`atk_per_stack`、`base_max_hp`、`max_hp_per_stack` 等
- 不屈盟约复活：`base_prob`、`prob_per_stack`
- 技能：`atk_scale`、`max_target`、`times`、`stun`、`freeze`、`sleep`、`fear`

### 敌人

- 敌人天赋：`atk`、`max_hp`、`def`、`magic_resistance`、`attack_speed`、
  `move_speed`、`damage_resistance`
- 敌人技能：`atk_scale`/`damage_scale`、`stun`、`freeze`、`sleep`、`fear`、
  `times`、`max_target`、`damage`
- 敌人技能按 `spCost`/`cooldown` 触发；`stun` 等状态会阻止行动
- 状态事件记录为 `status:stun` / `status:freeze` / `status:sleep` / `status:fear`

## 5. 部分执行（partial）

这些字段会被读取，但只执行了其中一层含义：

- `duration`：技能/状态持续时间已用于选中技能和敌人技能，但部分召唤/区域效果未实现
- `hp_ratio`：部分阈值/治疗/转阶段效果，未覆盖所有使用方式
- `heal_scale`：治疗类技能尚未完整模拟
- `cnt`/`count`：召唤/次数类效果只记录，不生成真实召唤物
- `range_radius`：敌人范围攻击只作用于当前阻挡者，未做完整范围选择
- `projectile_delay_time`/`projectile_range`：未模拟弹道飞行时间
- `ep_damage_ratio`/`element_atk_scale`：元素损伤未建模
- `cold`/`sluggish`：减速/寒冷未建模
- `force`、`def_penetrate_fixed`：位移/穿透未建模

## 6. 未实现（unsupported）的主要类别

### 经济/整备期

`round`、`cost`、`coin`、`shop`、`refresh_cnt`、`choice_cnt`、`layer` 等。
这些属于商店/盟约层数/奖励逻辑，不是战斗帧内效果。

### 召唤与地图机制

`cnt`、`count`、`enemy_key`、`branch_id`、`summon.*`、`trap_*`、地图装置、
传送门、架桥等。它们需要独立的实体生成/地图状态系统。

### 特殊状态与元素

`cold`、`sluggish`、`ep_damage_ratio`、`element_atk_scale`、`sleep` 的部分变体、
`fear` 的移动方向、`silence`、`levitate` 等。目前只处理了 stun/freeze/sleep/fear
的“停止行动”简化语义。

### 攻击表现

`projectile_delay_time`、`projectile_life_time`、`attack@trigger_time`、
`attack@range_radius`、前摇/后摇、弹道、命中延迟。

### 非数值效果

装备/策略/盟约的商店、经济、奖励、特殊召唤、复制、变形等。它们不是 `bb`
数值，无法仅靠 blackboard 执行。

## 7. 本次新增的实际执行项

1. 敌人天赋数值：攻击、生命、防御、抗性、攻速、移速、减伤。
2. 敌人技能：按 SP/冷却触发特殊攻击，支持倍率、连击、眩晕/冻结/睡眠/恐惧。
3. 干员技能状态：`stun`/`freeze`/`sleep`/`fear` 概率与持续时间。
4. 干员减伤：`damage_resistance`。
5. 不屈盟约复活：按概率触发一次。
6. 状态事件和敌人技能写入 `applied_effects`，可直接检查是否真的发生。

## 8. 验证

```powershell
pytest -q
# 83 passed

ruff check .
# All checks passed

.\.venv\Scripts\python.exe scripts\calibrate_simulator.py
# baseline 4/5, effects 5/5, real 5/5

.\.venv\Scripts\python.exe scripts\evaluate_wave_scenarios.py
# 输出 baseline/effects 两栏，效果事件可见
```

注意：覆盖表是“键级”分类，不等于每个使用场景都正确。例如同一个 `stun`
字段可能来自不同技能、不同目标、不同触发方式；当前只执行了统一的“停止行动”
语义。真正的逐技能校准仍需继续。
