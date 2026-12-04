# DATA-01 blackboard 长尾盘点（2026-12-04）

## 1. 当前基线

```text
supported      484 键 / 3000 条
partial        419 键 / 1740 条
unsupported    397 键 / 750 条
not_applicable   6 键 / 14 条
```

## 2. 剩余 unsupported 的主要簇

| 簇 | 条目 | 说明 | 处置计划 |
|---|---:|---|---|
| `value` | 57 | 上下文相关：持续时间、次数、系数、距离等共用键 | 不强行通用化，按具体技能/天赋保留 |
| `cost` | 54 | 部署费用、技能费用、Token 费用等上下文相关 | 只实现 `runtime_cost` / `extra_cost` / 撤退返还 |
| `attack@interval` | 8 | 技能期间的攻击间隔修正 | 通用技能修正 |
| `attack@move_speed` | 8 | 技能命中/范围的移速修正 | 通用减速路径 |
| `max_hp_ratio` | 8 | 护盾/屏障、生命比例条件等上下文相关 | 按技能/天赋分流 |
| `min_hp_ratio` | 8 | 生命阈值条件 | 通用阈值条件 |
| `not_combat` | 8 | Token/装置非战斗标记 | 场景标记，非战斗机制 |
| `ability_range_radius` | 6 | 技能范围半径 | 通用技能范围 |
| `attack@ability_range_radius` | 4 | 特性攻击范围半径 | 通用特性范围 |
| `runtime_cost` | 5 | 部署费用运行时修正 | 经济层 |
| `Revive[Trigger].*` | 4+4 | 敌人延迟复活 | 敌人复活状态机 |
| `Passive.*` / `Charge.*` / `2.*` | 7 | 敌人自身叠层 | 通用敌人叠层 |
| `ProjectileBoomRange.*` | 1+1+1 | 弹道落点范围爆炸 | 敌人弹道 AoE |
| `withdraw_cost_recover_ratio` | 3 | 撤退费用返还 | 经济层 |

## 3. 剩余 partial 的主要簇

`partial` 的高频键是跨来源复用的参数：

```text
prob 94 / interval 93 / duration 89 / cnt 86 / hp_ratio 77
count 55 / max_stack_cnt 51 / ep_damage_ratio 41 / sp 37
range_radius 36 / sluggish 29 / projectile_* 26+
```

这些键不是“全部没实现”，而是同一键在不同技能里既有已执行路径、也有未覆盖分支。继续按 key 聚合会长期保持 `partial`；更合理的口径是：

1. 已由通用 runtime 执行的来源保持 `supported`；
2. 条件/多段/专属组合保留 `partial`；
3. 纯展示/非战斗键登记 `not_applicable`。

## 4. 本轮具体实现顺序

1. 费用：`runtime_cost` / `extra_cost` / `withdraw_cost_recover_ratio`
2. 敌人复活：`Revive[Trigger].prop_max_hp` / `interval`
3. 技能范围：`ability_range_radius` / `attack@ability_range_radius`
4. 技能属性：`attack@interval` / `attack@move_speed`
5. 阈值：`min_hp_ratio` / 可判定的 `max_hp_ratio`
6. 敌人叠层：`Passive.*` / `Charge.*` / `2.*`
7. 弹道落点 AoE：`ProjectileBoomRange.*`

## 5. 不承诺项

以下键在当前数据中缺少稳定通用语义，不能为了清零 `unsupported` 而伪造实现：

- 上下文相关的 `value` / `cost`
- 角色专属多段倍率 `atk_step` / `atk_scale_*` 变体
- 依赖具体 token/装置/地形的专属 zone
- 未建模的中立矿工、喷泉水池等实体

这些继续保留 `partial` / `unsupported`，并逐项记录原因。

## 6. 分类真值校正（T3）

本轮只校正 `effect_coverage` / `effect_triage` 的键级口径，不改变引擎行为，也不重新生成
`docs/backlog/coverage-*.json` / CSV。父任务合并后再统一重跑。

### 6.1 已执行但此前误标

| 键 | 处置 | 依据 |
|---|---|---|
| `periodic_damage.damage`（物品） | supported（`self_damage_per_sec`） | `effects.equipment_effect` 会先重命名为 `self_damage_per_sec` |
| `hp_per_stack` | supported | `ursus_bond_spec` 读取 `hp_base` / `hp_per_stack` |
| `heal_base` / `heal_per_stack` | supported | `doc_bond_spec` 读取并进入 `SimDocBond` |
| `damage_res_base` / `damage_res_per_stack` | supported | `doc_bond_spec` 读取，运行时按层数结算 |
| `ex_damage_scale_per_stack` | supported | `_bb_with_layers` 与 `base_ex_damage_scale` 合并为 `damage_scale` |

### 6.2 未进入物品静态路径，不得提升

| 键 | 处置 | 说明 |
|---|---|---|
| `magic_resist_penetrate` | partial | 只有敌人运行时读取百分比法抗穿透；当前数据只出现在物品，物品 `_apply_static_effects` 未读取该键 |
| `hp` | unsupported | 物品黑板用 `hp` 表示生命百分比，但物品静态路径只读 `max_hp`；保留别名解释，不做 supported 映射 |

`_KEY_ALIASES` 只保留物品 `periodic_damage` 的重命名语义；`hp` 已从别名表中移除，
避免敌人/通用支持跨来源泄漏到物品。

### 6.3 明确记录为 not_applicable

- `at_root`：动态物品能力的内部锚点，实际行为由命名 handler 执行（保留原处置）。
- `probk`：数据注释明确写明“没有已知含义”，且被 `baseprob` / `prob` 覆盖。
- `filter_autochess_golden`：只用于限定同 buff 只作用于金色自走棋单位，本身无数值战斗效果。
- band 的裸 `value`：仅在重复同 buff 的 `count` / `respawn_time` 时登记为
  `not_applicable`；`value` / `cost` 仍按上下文保留 `partial`，没有全局提升为 supported。

### 6.4 前缀键假阳性

新增 `_ENEMY_GATED_PREFIXES`：`M0Shield.*`、`ColdShield.*`、`MeltShield.*`、
`ShieldGen.*`、`ShieldBurst.*`、`shield.*`、`periodic_damage.*`、`refracting.*`、
`stone.*`、`def_reduce.*`、`atkup.*` / `atkup1.*` / `atkup2.*`、`enhance.*`、
`triggerrage.*`。这些条件/阶段属性仍会被 `_enemy_stat_bb` 按尾部扁平化，但键级
覆盖不再因为尾部是 `atk` / `def` / `magic_resistance` 就继承 supported，统一降为
`partial`。生成时护盾（`M0Shield.init_shield_hp_ratio`、`Shield.block_damage_cnt`
等）保留 supported。

### 6.5 本轮核对结果（未重生成产物）

```text
supported      483 键 / 2999 条
partial        419 键 / 1740 条
unsupported    398 键 / 751 条
not_applicable   9 键 / 27 条
```

验证命令：

```text
ruff format / ruff check：通过
pytest tests/test_effect_coverage.py -q：通过
```
