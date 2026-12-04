# WP13-T / WP14-T / K / G / B 接线证据表

只读 triage 结论：这五批不能整体登记 `supported`。键级 coverage 只要有一条记录没有
消费路径就只能是 `partial`。

## A 类：已有消费点、只缺登记（17 键 / 29 条）

| key | 消费函数 | 数据样例 |
|---|---|---|
| `attack@range_radius` | `skill_from_record` → `splash_radius` | 荒芜拉普兰德 0.9 |
| `Summon.duration` | `_enemy_summon_config` → `taken_debuff_duration` | 骸骨卫士长 5 |
| `duspfr_flame[cd].cooldown` / `.duration` | `_prefixed_cd_field` → `enemy_skills` | 10 / 7 |
| `enemy_cnvsax[cd].cooldown` / `.duration` | 同上 | 10 / 10.6 |
| `def_reduce.def` / `.magic_resistance` / `.max_stack_cnt` | `enemy_conditional_stats` | 弧光镜卫 -4000/-160/80 |
| `atkup.hp_ratio` | 同上 | 碎骨 0.5 |
| `Attack.attack@times` / `hit_interval` / `chain.max_target` / `chain.atk_scale` / `freeze` / `projectile_delay_time` / `projectile_radius` | `_enemy_attack_config` | 投石机 3/0.3；陷落雪祀 3/0.85 |
| `Summon.attack@hit_times` | `normal_attack_chain_jumps` | 假想敌：械 2 |
| `deathrattle.cnt` / `.offset_bound` | `enemy_death_effects` | 变异沙地兽 2/0.2 |

注意：`Attack.*` 目前被 `effect_coverage.py` 的 `Attack.` 强制 partial 挡住，
需要改为 exact 集合。

## B 类：低风险补 reader（约 9 键）

```text
hit_interval（fire zone）
enemy_cnvsax[cd].interval
cooldown（enemy skill bb.cooldown fallback）
delay（enemy skill 已有；operator 仍 partial）
hit_duration（enemy 通用）
Aura.range_radius
atkup.atk（record-aware）
attack@duration
projectile_range
```

## C 类：只登记 partial（不追 supported）

```text
SelfFear.speed_duration
unbalanced_bleed.interval
max_valid_stack_cnt
damage_value_per_stack
Evade.prob
```

## 不能 supported 的根因

- operator 的 skill 时长来自 `raw.duration` / kit，不读 `bb.duration`；`bb.duration` 只在
  护盾 fallback 和少数 kit 里被读。
- enemy.skill 读 `bb.duration` / `[cd].cooldown`，enemy.talent 只有少数族被消费。
- operator 没有 `bb.cooldown` / `bb.delay` / `fly_duration` / `fly_end_duration` 路径。
- `max_stack_cnt` 只在 `def_reduce`、`enhance`、`Charge`、`SkillTrigger`、`aura`、
  `buff_to_blocker` 等特定族进入计算；`attack@max_stack_cnt`、`limited_stack_cnt`、
  `damage_value_per_stack` 未进入叠层计算。
- 概率只有通用 `prob` 进入 `stun_prob` 掷骰；`prob1/prob2/Evade.prob/big_prob_*` 没有判定。
- 数字前缀 `1./2./3.` 已被 `_key_names` 剥离；这些半径键的问题是命名空间没有 reader，
  不是分类问题。

## 下一批建议

先做 A 类 17 键（+29 条），再做 B 类 9 键（+8~12 条）。C 类只补注释与 triage，
不改变 supported 数字。60 键以上如果不新增 operator duration/interval/cooldown 通用
runtime，只会增加 partial，不会线性增加 supported。
