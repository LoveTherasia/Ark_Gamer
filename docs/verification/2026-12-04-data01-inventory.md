# DATA-01 blackboard 长尾盘点（2026-12-04）

## 1. 当前基线

```text
supported      482 键 / 2976 条
partial        402 键 / 1661 条
unsupported    419 键 / 866 条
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
