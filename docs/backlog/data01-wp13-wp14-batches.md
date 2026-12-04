# WP13 / WP14 分批派发计划

由只读 triage 生成，用于把两个最大的工作包拆成可独立实现、可验证的批次。

## 基线

```text
WP13 角色 kit     346 键 / 945 条
  chess.skill 247, chess.talent 102, chess.trait 17, enemy.skill 8, bond 5
  specific_operator 218, implementable_generic 127, context_specific 1

WP14 通用长尾     207 键 / 275 条
  enemy.talent 148, bond 34, enemy.skill 25
  implementable_generic 127, specific_enemy 80
```

判断依据：`simulator/effect_coverage.py` 已有 supported/partial 白名单，
`effects.py` 有通用 `_lookup` / `skill_from_record`，`kits.py` 有按角色 id 的注册表。

## WP13 批次（8 批）

| 批次 | 键/条 | 代表性 key | 共用 runtime |
|---|---:|---|---|
| V 数值缩放 | 102 / 276 | `talent_scale`, `atk_scale_2`, `attack@hp_ratio`, `max_hp_ratio`, `min_hp_ratio` | 是，扩白名单/别名 |
| T 时间轴 | 54 / 143 | `attack@interval`, `delay`, `hit_duration`, `attack@duration`, `cooldown` | 是，duration/interval 管线 |
| S 状态/减速/位移 | 23 / 131 | `sluggish`, `attack@sluggish`, `attack@cnt`, `not_combat`, `dist` | 半共用 |
| M 每角色状态机 | 73 / 146 | `value2`, `atk_addition`, `bonus_atk_dec_per_sec`, `damage_resistance_seamonster`, `hitrate` | 否，bespoke |
| P `[token_*]` | 47 / 95 | `weak[limit]`, `amiya3_s_2[debuff].duration`, `blkkgt_s_2[blocked].trig_cnt` | 半共用 |
| R 资源/费用/弹药 | 13 / 81 | `cost`, `cost_period`, `token_cost_modify`, `ammo_recover`, `bonus_sp` | 半共用，`cost` 属 context_specific |
| A `attack@` proc | 26 / 53 | `attack@chain.extra_value`, `attack@atk_share`, `attack@damage`, `attack@prob_knockback` | 是，on-hit/proc 分发 |
| K 叠层计数 | 8 / 20 | `attack@max_stack_cnt`, `attack@limited_stack_cnt`, `buff_stack_cnt` | 是，stack 计数 |

校验：102+54+23+73+47+13+26+8 = 346；276+143+131+146+95+81+53+20 = 945。

## WP14 批次（7 批）

| 批次 | 键/条 | 代表性 key | 共用 runtime |
|---|---:|---|---|
| T 时间/间隔 | 54 / 72 | `1.interval`, `1.regenerate_duration`, `SelfFear.speed_duration`, `hit_interval` | 是 |
| V 数值/属性 | 65 / 88 | `1.hp_ratio`, `Driver.sp`, `atkup.atk`, `atkup.atk_scale`, `def_reduce.def` | 是 |
| O 计数/动态/多目标 | 35 / 42 | `batch_max_target`, `1.dynamic`, `0.cnt`, `max_hit_cnt`, `hit_times_to_switch` | 否，需新子系统 |
| K 叠层 | 22 / 30 | `2.max_stack_cnt`, `2.max_valid_stack_cnt`, `damage_value_per_stack` | 是 |
| G 范围/半径 | 13 / 15 | `1.range_radius`, `BmbcarBuff.range_radius`, `ClearSp.range_radius` | 是 |
| B 概率 | 9 / 14 | `0.prob1`, `0.prob2`, `1.prob`, `Evade.prob` | 是 |
| P 专属敌人天赋 | 9 / 14 | `1.acduml_t_1[high_hp].interval`, `Expose.weak[limit]`, `duspfr_flame[cd].cooldown` | 半共用 |

校验：54+65+35+22+13+9+9 = 207；72+88+42+30+15+14+14 = 275。

## 子系统判定

### 必须实现新子系统

- WP13-S：`dynamic` / `mode` / `chain_times` / `dist` / `fly_height` / `height_offset` / `arcane_*`
- WP13-M：hit-rate、`first_snow`、`value2` 类角色状态机
- WP14-O：`batch_max_target` 多目标批调度、`hit_times_to_switch` / `block_damage_max_times` 命中计数切换

### 只补解析/接线（低风险，优先）

WP13-V、WP13-T、WP13-K、WP13-A、WP14-T、WP14-V、WP14-K、WP14-G、WP14-B。

### 应保持 partial/unsupported

- WP13-R 的 `cost`（context_specific，54 条）
- WP13-P / WP13-M 与 WP14-P 中未登记的角色/敌人 bespoke 键
- WP13-S 的 `mode` 等无明确 runtime 的键

## 建议派发顺序

1. WP13-V（276 条，白名单接线）
2. WP13-T（143 条，时间管线）
3. WP14-T → WP14-V（160 条）
4. WP13-K + WP13-A（73 条）
5. WP14-K + WP14-G + WP14-B（59 条）
6. WP13-S（131 条，状态接线为主）
7. WP13-R（81 条，先 partial）
8. WP13-P + WP13-M（241 条，kit 注册表扩展）
9. WP14-O + WP14-P（56 条，新子系统，最后）

先做高条数、已存在 runtime、可一次白名单收益最大的批次；bespoke 与新子系统批次集中靠后，避免阻塞通用接线。
