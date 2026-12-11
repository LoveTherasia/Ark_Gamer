# DATA-01 工作队列

> 由 `scripts/plan_workpackages.py` 从 data/processed/effect-coverage-act3.json 生成；请勿手改。

- 数据版本：`act3autochess@V3_1_1`
- 生成日期：2026-12-11
- 待实现：727 keys / 2308 entries (partial 367，unsupported 360)
- 工作包：15 个，批次 46 个，每批最多 20 keys

## 工作包

| 工作包 | 标题 | keys | entries | partial | unsupported | 批次 | 锁定文件 |
|---|---|---:|---:|---:|---:|---:|---|
| `WP01_boss_phase_machines` | Boss 阶段/形态状态机 | 5 | 5 | 2 | 3 | 1 | `src/ark_gamer/simulator/effects.py`<br>`src/ark_gamer/simulator/effect_coverage.py`<br>`tests/test_enemy_state_machines.py` |
| `WP02_conditional_enemy_stats` | 条件敌人属性 | 10 | 16 | 5 | 5 | 1 | `src/ark_gamer/simulator/effects.py`<br>`src/ark_gamer/simulator/effect_coverage.py`<br>`tests/test_enemy_special_skills.py` |
| `WP03_summon_death_branch` | 召唤/死亡分支 | 19 | 26 | 11 | 8 | 1 | `src/ark_gamer/simulator/effects.py`<br>`src/ark_gamer/simulator/effect_coverage.py`<br>`tests/test_enemy_special_skills.py`<br>`tests/test_tokens.py` |
| `WP04_death_explosion_zone` | 死亡爆炸/持续区域 | 1 | 2 | 1 | 0 | 1 | `src/ark_gamer/simulator/effects.py`<br>`src/ark_gamer/simulator/effect_coverage.py`<br>`tests/test_effects_engine.py`<br>`tests/test_enemy_special_skills.py` |
| `WP05_aura_element` | 光环/元素 | 10 | 63 | 6 | 4 | 1 | `src/ark_gamer/simulator/effects.py`<br>`src/ark_gamer/simulator/effect_coverage.py`<br>`tests/test_effects_engine.py` |
| `WP06_enemy_on_hit` | 敌人命中/爆头 | 1 | 2 | 1 | 0 | 1 | `src/ark_gamer/simulator/effects.py`<br>`src/ark_gamer/simulator/effect_coverage.py`<br>`tests/test_enemy_special_skills.py` |
| `WP07_bond_layers` | 盟约层数/上阶效果 | 4 | 4 | 0 | 4 | 1 | `src/ark_gamer/meta/bonds.py`<br>`src/ark_gamer/meta/bond_hooks.py`<br>`tests/test_bond_hooks.py` |
| `WP08_item_mechanics` | 装备机制 | 4 | 6 | 0 | 4 | 1 | `src/ark_gamer/meta/items.py`<br>`tests/test_meta_items.py` |
| `WP09_band_mechanics` | 策略（band）机制 | 2 | 35 | 2 | 0 | 1 | `src/ark_gamer/meta/band_hooks.py`<br>`tests/test_band_hooks.py` |
| `WP10_terrain_devices` | 地形/装置/弹道 | 19 | 95 | 9 | 10 | 1 | `src/ark_gamer/simulator/battle_grid.py`<br>`src/ark_gamer/simulator/deterministic.py`<br>`tests/test_battle_grid.py` |
| `WP11_animation_display` | 动画/表现型长尾 | 21 | 34 | 5 | 16 | 2 | `src/ark_gamer/simulator/effect_coverage.py` |
| `WP12_enemy_ai_long_tail` | 敌人 AI 长尾 | 22 | 26 | 7 | 15 | 2 | `src/ark_gamer/simulator/effects.py`<br>`src/ark_gamer/simulator/effect_coverage.py`<br>`tests/test_enemy_state_machines.py` |
| `WP13_operator_kits` | 干员专属 kit | 356 | 1573 | 173 | 183 | 18 | `src/ark_gamer/simulator/kits.py`<br>`tests/test_operator_kits.py` |
| `WP14_generic_long_tail` | 通用长尾 | 249 | 413 | 145 | 104 | 13 | `src/ark_gamer/simulator/effects.py`<br>`src/ark_gamer/simulator/effect_coverage.py`<br>`tests/test_effects_engine.py` |
| `WP15_caledo_kit` | 镜匠 (char_4169_caledo) 专属 kit | 4 | 8 | 0 | 4 | 1 | `src/ark_gamer/simulator/kits.py`<br>`tests/test_operator_kits.py` |

## 批次

| 批次 | WP | keys | entries | 示例 |
|---|---|---:|---:|---|
| `WP01_boss_phase_machines-b01` | `WP01_boss_phase_machines` | 5 | 5 | `Mode_Fuchou_Anger.atk`, `Mode_Fuchou_Passive.mass_level`, `Mode_Shushi_Passive.mass_level` |
| `WP02_conditional_enemy_stats-b01` | `WP02_conditional_enemy_stats` | 10 | 16 | `Passive.atk`, `Passive.attack@atk_scale`, `Passive.attack@projectile_range` |
| `WP03_summon_death_branch-b01` | `WP03_summon_death_branch` | 19 | 26 | `Attack.attack@chain.atk_scale`, `Attack.attack@chain.max_target`, `Attack.attack@freeze` |
| `WP04_death_explosion_zone-b01` | `WP04_death_explosion_zone` | 1 | 2 | `DeadBoom.interval` |
| `WP05_aura_element-b01` | `WP05_aura_element` | 10 | 63 | `Aura.range_radius`, `Aura.stackStep`, `AuraAttributeUp.range_radius` |
| `WP06_enemy_on_hit-b01` | `WP06_enemy_on_hit` | 1 | 2 | `shotbuff.attack@headshot_trapdamage` |
| `WP07_bond_layers-b01` | `WP07_bond_layers` | 4 | 4 | `bond_eff_kjerag[storm].base_time`, `bond_eff_kjerag[storm].interval`, `bond_eff_kjerag[storm].time_per_stack` |
| `WP08_item_mechanics-b01` | `WP08_item_mechanics` | 4 | 6 | `atk_speed_layer_max`, `max_layer`, `maxgold` |
| `WP09_band_mechanics-b01` | `WP09_band_mechanics` | 2 | 35 | `coin`, `round` |
| `WP10_terrain_devices-b01` | `WP10_terrain_devices` | 19 | 95 | `1.projectile_life_time`, `1.projectile_range`, `M0SpeedUp.duration` |
| `WP11_animation_display-b01` | `WP11_animation_display` | 20 | 32 | `AtkUp.enemy_blkswb_t_1[reborn].atk`, `RopeTriggerAbility.aoe_scale`, `RopeTriggerAbility.stun_cd` |
| `WP11_animation_display-b02` | `WP11_animation_display` | 1 | 2 | `trigger_damage_count` |
| `WP12_enemy_ai_long_tail-b01` | `WP12_enemy_ai_long_tail` | 20 | 23 | `AtkUp.enemy_blkswb_t_1.atk`, `BlockEnemy.attack@ability_range_radius`, `BlockEnemy.block_cnt` |
| `WP12_enemy_ai_long_tail-b02` | `WP12_enemy_ai_long_tail` | 2 | 3 | `enemy_dyjsww_blink_buff[enemy].duration`, `yu_t_1[enemy].interval` |
| `WP13_operator_kits-b01` | `WP13_operator_kits` | 20 | 56 | `add_count`, `add_times`, `amiya3_s_2[debuff].duration` |
| `WP13_operator_kits-b02` | `WP13_operator_kits` | 20 | 56 | `atk_scale_up`, `atk_step`, `attack@aim_duration` |
| `WP13_operator_kits-b03` | `WP13_operator_kits` | 20 | 47 | `attack@cold`, `attack@cooldown`, `attack@cut_duration` |
| `WP13_operator_kits-b04` | `WP13_operator_kits` | 20 | 64 | `attack@finish_listener_duration`, `attack@fly_duration`, `attack@fly_end_duration` |
| `WP13_operator_kits-b05` | `WP13_operator_kits` | 20 | 46 | `attack@max_stack_cnt`, `attack@max_target_heal`, `attack@max_target_heal_add` |
| `WP13_operator_kits-b06` | `WP13_operator_kits` | 20 | 58 | `attack@slow_down_time`, `attack@sluggish`, `attack@splash_atk_scale` |
| `WP13_operator_kits-b07` | `WP13_operator_kits` | 20 | 46 | `attack_speed_ally_extra`, `attack_speed_extra`, `attract_time` |
| `WP13_operator_kits-b08` | `WP13_operator_kits` | 20 | 195 | `charge_atk_speed_on_evade.duration`, `closur_s_2[add_cost_period].cost`, `closur_s_2[add_cost_period].interval` |
| `WP13_operator_kits-b09` | `WP13_operator_kits` | 20 | 145 | `damage[ranged]`, `damage_remaining_scale`, `damage_resistance_normal` |
| `WP13_operator_kits-b10` | `WP13_operator_kits` | 20 | 40 | `dynamic_dec_per_sec`, `dynamic_spd`, `e_atk` |
| `WP13_operator_kits-b11` | `WP13_operator_kits` | 20 | 120 | `field_interval`, `first_snow`, `fk` |
| `WP13_operator_kits-b12` | `WP13_operator_kits` | 20 | 131 | `hp_recovery_per_sec_ratio_chr`, `indigo_s_2[damage].interval`, `init_prob` |
| `WP13_operator_kits-b13` | `WP13_operator_kits` | 20 | 98 | `max_hp_ratio`, `max_magic_resistance`, `max_sp` |
| `WP13_operator_kits-b14` | `WP13_operator_kits` | 20 | 49 | `mitm_s_2[to_token].hp`, `mlyss_s_1[cost].cost`, `mlyss_s_1[cost].interval` |
| `WP13_operator_kits-b15` | `WP13_operator_kits` | 20 | 166 | `peak_performance.hp_ratio`, `per_active`, `per_kill_reduce` |
| `WP13_operator_kits-b16` | `WP13_operator_kits` | 20 | 99 | `shield_atk_scale`, `shield_cnt`, `shield_scale` |
| `WP13_operator_kits-b17` | `WP13_operator_kits` | 20 | 62 | `surtr_t_2[withdraw].interval`, `svash2_s_1[deck].cost`, `svash2_s_1[deck].shield` |
| `WP13_operator_kits-b18` | `WP13_operator_kits` | 16 | 95 | `token_cost_modify`, `trait_scale`, `trait_up` |
| `WP14_generic_long_tail-b01` | `WP14_generic_long_tail` | 20 | 40 | `0.cnt`, `0.hp_ratio`, `0.interval` |
| `WP14_generic_long_tail-b02` | `WP14_generic_long_tail` | 20 | 25 | `1.scale_attribute`, `1.shield_ratio`, `2.hit_times_to_switch` |
| `WP14_generic_long_tail-b03` | `WP14_generic_long_tail` | 20 | 23 | `BmbcarBuff.range_radius`, `Bundling.duration`, `Bundling.hp_ratio` |
| `WP14_generic_long_tail-b04` | `WP14_generic_long_tail` | 20 | 26 | `Empty.sp`, `EndRotate.rotate_duration`, `Evade.duration` |
| `WP14_generic_long_tail-b05` | `WP14_generic_long_tail` | 20 | 22 | `Passive2.invincible_time`, `Poison.attack@duration`, `ProtectionTime.protection_duration` |
| `WP14_generic_long_tail-b06` | `WP14_generic_long_tail` | 20 | 27 | `advance.hp_ratio`, `atk_1`, `atk_2` |
| `WP14_generic_long_tail-b07` | `WP14_generic_long_tail` | 20 | 31 | `base_ex_damage_scale`, `base_time`, `batch_max_target` |
| `WP14_generic_long_tail-b08` | `WP14_generic_long_tail` | 20 | 83 | `char_613_acmedc#4_multi_only`, `check_block.hit`, `check_hp_ratio` |
| `WP14_generic_long_tail-b09` | `WP14_generic_long_tail` | 20 | 30 | `double_damage`, `duration_bleed`, `duration_per_stack` |
| `WP14_generic_long_tail-b10` | `WP14_generic_long_tail` | 20 | 27 | `growup1.interval`, `growup2.hp_ratio`, `growup2.interval` |
| `WP14_generic_long_tail-b11` | `WP14_generic_long_tail` | 20 | 37 | `magic_res_max_min`, `magic_res_max_per_stack`, `magic_resist_penetrate` |
| `WP14_generic_long_tail-b12` | `WP14_generic_long_tail` | 20 | 29 | `pow.add_max_atk`, `pow.time`, `prob_base` |
| `WP14_generic_long_tail-b13` | `WP14_generic_long_tail` | 9 | 13 | `time_per_stack`, `unbalanced_bleed.interval`, `undeadable_duration` |
| `WP15_caledo_kit-b01` | `WP15_caledo_kit` | 4 | 8 | `hp_ratio_1`, `hp_ratio_2`, `slow_down_duration` |

## 协议

- 子智能体树最大深度：4
- worktree 根目录：`.worktrees`
- 文件锁：`scripts/ark_lock.py`，lease package = WP id
- 每个 worktree 只处理一个 WP / 批次；合入前必须在该 worktree 跑针对性测试。
- 共享集成文件（`effect_coverage.py`、覆盖率基线）由父智能体串行更新。
