# WP13-V / WP14-V 数值缩放族证据表

只读 triage 结论。用于避免把“只出现在 triage 里”的键误标为 supported。

## P0 已执行但被前缀门控挡住的 key（可一次改 coverage 登记）

以下 key 已被 `effects.enemy_conditional_stats` 读取，但被 `_ENEMY_GATED_PREFIXES` 挡在门外：

```text
atkup.atk
Atkup.atk
AtkUp.atk
atkup.hp_ratio
def_reduce.def
def_reduce.magic_resistance
def_reduce.max_stack_cnt
attack@aoe_atk_scale
```

`attack@aoe_atk_scale` 由 `skill_from_record` 读作 `splash_ratio`，可直接加入
`SUPPORTED_OPERATOR_KEYS`。

## P1 bond 层登记

```text
atk_base -> SUPPORTED_BOND_LAYER_KEYS
```

`deterministic._bb_with_layers` 已把 `atk_base` 当作 `base_atk` 消费，但只限 bond 源；
`chess.skill` 中的同名键没有读取路径，因此整体仍应保持 partial。

## P2 仅 fallback 执行（保持 partial）

```text
atk_scale_1 / atk_scale_2 / atk_scale_s1 / atk_scale_m / atk_scale_e
atk_scale_ep / atk_scale_up / default_atk_scale
```

`effects._unique_scale_fallback` 只在“唯一候选值”时作为主倍率，条件执行，不能标 supported。

## P3 条件/kit 执行（保持 partial）

```text
attack@hp_ratio
min_hp_ratio
scale
attack@scale
```

分别依赖文本门控自愈/自伤、HP 阈值 ASPD、咒愈师 subprofession、莎草 kit。

## P4 无执行路径（保持 partial 或降 unsupported）

```text
talent_scale / talent_scale_multiplier / talent_magic_scale / trait_scale
atk_scale_base / atk_scale_per_interval / atk_scale_extra / atk_scale_link / atk_scale_s2_extra
atk_addition / atk_step / atk_per_interval / bonus_atk_dec_per_sec / bonus_init_atk
max_atk / s1_atk / s1_def / e_atk / e_force
max_hp_ratio
atkup1.atk / atkup2.atk / atkup.atk_scale / atkup.attack_speed / atkup.max_stack_cnt
def_reduce.change1_stack_cnt / def_reduce.change2_stack_cnt
Driver.sp / Empty.sp
1.hp_ratio / 0.hp_ratio / 3.hp_ratio / Evade.hp_ratio
ColdShield.def / shield.max_hp
```

原因：没有通用 reader、依赖未建模的形态/阶段/区域/资源系统，或真实数据全为 0。
不得为了压低 unsupported 数字而标记 supported。

## 真实数据抽样

```text
talent_scale        深靛“光影迷宫” 2 / 2.5
atk_scale_2         雪猎“风雪连弩” 1.85 / 2.1
attack@hp_ratio     摆渡人 0.06
max_hp_ratio        乌有 0.2
min_hp_ratio        宴 0.4
atk_base            怒潮凛冬 0.65；乌萨斯 bond 0.35
atk_addition        逻各斯 165
attack@aoe_atk_scale 克莱门莎 2.2
atkup.atk           寻仇者 1.0
atkup.hp_ratio      碎骨 0.5
def_reduce.def      弧光镜卫 -4000
Driver.sp           Dor-1号失败品 50
1.hp_ratio          假想敌：胄 0.2
Evade.hp_ratio      假想敌：茧 0.25
ColdShield.def      访问团持盾者 0.1
shield.max_hp       泥岩 0.5
atkup1.atk          昆图斯 0.4
atkup2.atk          昆图斯 0.7
```
