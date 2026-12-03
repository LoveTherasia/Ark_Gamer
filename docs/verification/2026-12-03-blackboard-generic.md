# Blackboard 长尾：通用技能与敌人天赋解析（2026-12-03）

## 1. 目标

继续 `DATA-01`：把上游 `server/sim/content/generic.js` 已经给出的通用 blackboard
规则接入 Python 引擎，而不是继续逐技能硬编码。

## 2. 本轮实现

### 2.1 通用技能字段

`skill_from_record` 现在按上游 `generic.js` 的优先级读取：

- 属性：plain → `attack@` → `skill@`
- 攻击字段：`attack@` → plain → `skill@`
- 支持 `atk` / `def` / `max_hp` / `attack_speed` / `base_attack_time` /
  `magic_resistance` / `block_cnt` / `taunt_level` / `damage_scale` /
  `damage_resistance` / `hp_recovery_per_sec(_by_max_hp_ratio)` 的别名。
- 新增 `def_penetrate(_fixed)`、`magic_resist_penetrate(_fixed)`、
  `one_minus_status_resistance`、`heal_scale`、`shield_max_hp_ratio` /
  `shield_max_duration`、`ability_range_forward_extend`、`force`、`silence`
  / `root` 语义。
- 新增技能开始效果：自身护盾、自疗、自伤、停止攻击。
- 新增命中效果：友方治疗、沉默、推/拉、技能溅射半径。
- `ct` 作为充能次数，`trigger_time` 作为弹药。

### 2.2 敌人天赋

敌人天赋中的 `def_penetrate*`、`magic_resist_penetrate*`、
`one_minus_status_resistance` 现在进入敌人运行时状态，并参与伤害穿透与
状态时长结算。

### 2.3 覆盖率

| 指标 | 修改前 | 修改后 |
|---|---:|---:|
| supported 键 | 336 | **393** |
| supported 条目 | 2340 | **2711** |
| partial 键 | 177 | 198 |
| partial 条目 | 1196 | 1228 |
| unsupported 键 | 796 | **718** |
| unsupported 条目 | 1981 | **1578** |
| 总键/条目 | 1309 / 5517 | 1309 / 5517 |

对应数据：

```text
python -m ark_gamer.cli data effect-coverage --data-dir .external/Stronghold-Protocol/data/versions/act3autochess-v3_1
```

### 2.4 测试

新增：

- `test_skill_parser_reads_generic_blackboard_aliases`
- `test_skill_parser_reads_generic_start_effects`
- `test_skill_defense_penetration_changes_damage`

```text
pytest: 426 passed
ruff check: All checks passed
ruff format --check: 205 files already formatted
```

### 2.5 端到端

```text
scripts/simulate_full_match.py --life 999 --rounds 14 --match-seed 1
rounds_played=14 life_remaining=969
```

Boss 流程无回归：

```text
boss=boss_4
pool=707261/708750
field: damage=1488.6 leaks={'enemy_1427_lrnazg': 2, 'enemy_1438_dspred': 5}
lp_loss=7 life_after=21
```

## 3. 仍未完成

`DATA-01` 仍是 partial：

- `damage` / `other` 中的专属倍率键（如 `talent_scale`、`atk_scale_2`、
  `max_atk_scale`、`delta_atk_scale`）需要按技能阶段单独建模；
- `cost` / `ct` 之外的 DP 经济、`token_cost_modify` 等仍缺少战斗内 DP；
- `enemy-ai` 的 89 个 unsupported 键主要是敌人手写 kit 的触发/爆炸/召唤细节；
- `element` 的元素治疗、元素抗性、爆发期增伤仍在长尾；
- `animation` 中剩余触发/事件字段只影响表现或客户端动画，不属于战斗数值。

这些没有被静默忽略：仍保留在 `effect-keys-act3.csv` 与覆盖报告中。
