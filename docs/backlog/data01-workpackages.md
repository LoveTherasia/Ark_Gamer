# DATA-01 全量工作包台账

由 `.external/coverage.json` 自动生成，覆盖当前所有 unsupported / partial 键。

## 汇总

```text
keys: 814
entries: 2471
unsupported: 371
partial: 443
work packages: 14
```

## 工作包

| 工作包 | keys | entries | 状态 | 可执行性 | 示例 |
|---|---:|---:|---|---|---|
| `WP01_boss_phase_machines` | 23 | 23 | partial=20, unsupported=3 | specific_state_machine=23 | `Mode_Fuchou_Anger.atk`, `Mode_Fuchou_Passive.atk`, `Mode_Fuchou_Passive.base_attack_time`, `Mode_Fuchou_Passive.def`, `Mode_Fuchou_Passive.magic_resistance` |
| `WP02_conditional_enemy_stats` | 38 | 70 | partial=31, unsupported=7 | specific_state_machine=20, implementable_generic=18 | `refracting.magic_resistance`, `Passive.atk`, `Passive.attack@atk_scale`, `Passive.attack@batch_max_target`, `Passive.attack@ep_damage_ratio` |
| `WP03_summon_death_branch` | 27 | 35 | unsupported=13, partial=14 | specific_enemy_kit=13, implementable_generic=14 | `offset_bound`, `0.offset_bound`, `Attack.attack@projectile_delay_time`, `Attack.attack@projectile_radius`, `Attack.attack@projectile_range` |
| `WP04_death_explosion_zone` | 2 | 4 | partial=1, unsupported=1 | implementable_generic=2 | `DeadBoom.interval`, `boom.cold` |
| `WP05_aura_element` | 31 | 107 | partial=26, unsupported=5 | implementable_generic=23, specific_enemy_kit=5, specific_operator_kit=3 | `ep_damage_ratio`, `EpDamage.attack@ep_damage_ratio`, `epdamage.attack@ep_damage_ratio`, `1.ep_damage_ratio`, `aura.ep_damage_ratio` |
| `WP06_enemy_on_hit` | 4 | 8 | partial=4 | implementable_generic=4 | `Bleeding.attack@duration`, `Bleeding.hp_ratio`, `Bleeding.interval`, `shotbuff.attack@headshot_trapdamage` |
| `WP07_bond_layers` | 7 | 7 | partial=1, unsupported=6 | implementable_generic=3, specific_enemy_kit=4 | `act3autochess_bond_eff_iberia[enemy][speed].max_stack_cnt`, `act3autochess_bond_eff_iberia[enemy][speed].speed_duration`, `act3autochess_bond_eff_lethania[enemy].atk_base`, `act3autochess_bond_eff_lethania[enemy].big_prob_base`, `act3autochess_bond_eff_lethania[enemy].big_prob_max` |
| `WP08_item_mechanics` | 44 | 685 | partial=22, unsupported=22 | implementable_generic=22, context_specific=1, specific_enemy_kit=21 | `prob`, `interval`, `duration`, `hp_ratio`, `value` |
| `WP09_band_mechanics` | 28 | 160 | partial=8, unsupported=20 | implementable_generic=3, specific_enemy_kit=23, specific_operator_kit=2 | `cnt`, `round`, `coin`, `max_count`, `add_count` |
| `WP10_terrain_devices` | 18 | 90 | partial=9, unsupported=9 | implementable_generic=11, specific_operator_kit=5, specific_enemy_kit=2 | `projectile_delay_time`, `projectile_range`, `attack@projectile_range`, `projectile_life_time`, `attack@projectile_delay_time` |
| `WP11_animation_display` | 23 | 40 | unsupported=19, partial=4 | specific_operator_kit=4, implementable_generic=10, display_not_applicable=4, specific_enemy_kit=5 | `skill_max_trigger_time`, `max_trigger_cnt`, `ShowTrigger.interval`, `attack_trigger_cnt`, `born_hp_ratio` |
| `WP12_enemy_ai_long_tail` | 16 | 22 | unsupported=10, partial=6 | specific_operator_kit=2, implementable_generic=9, specific_enemy_kit=5 | `attack_speed_enemy`, `attack_speed_enemy_extra`, `enemy_dmech_charge[sp_reduce].sp`, `polluted_damage_high`, `polluted_damage_low` |
| `WP13_operator_kits` | 346 | 945 | partial=163, unsupported=183 | context_specific=1, implementable_generic=127, specific_operator_kit=218 | `cost`, `sluggish`, `talent_scale`, `attack@sluggish`, `attack@cnt` |
| `WP14_generic_long_tail` | 207 | 275 | partial=134, unsupported=73 | implementable_generic=127, specific_enemy_kit=80 | `1.hp_ratio`, `batch_max_target`, `1.dynamic`, `1.interval`, `1.regenerate_duration` |

## 说明

- `implementable_generic`：可由通用 runtime 实现。
- `specific_operator_kit` / `specific_enemy_kit`：需要逐角色/逐敌人移植。
- `specific_state_machine`：需要形态/阶段/触发状态机。
- `context_specific`：`value` / `cost` 等跨上下文复用键，不能全局映射。
- `blocked_missing_entity`：依赖当前模拟器不存在的实体/地图脚本。
- `display_not_applicable`：展示/动画/音频键，应登记 not_applicable。

每个 key 的明细见 `data01-workpackages.json`。
