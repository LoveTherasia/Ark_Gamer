# DATA-01 工作队列

> 由 `scripts/plan_workpackages.py` 从 data/processed/effect-coverage-act3.json 生成；请勿手改。

- 数据版本：`act3autochess@V3_1_1`
- 生成日期：2026-12-11
- 待实现：727 keys / 2308 entries (partial 377，unsupported 350)
- 工作包：15 个，批次 80 个，每批最多 10 keys

## 工作包

| 工作包 | 标题 | keys | entries | partial | unsupported | 批次 | 锁定文件 |
|---|---|---:|---:|---:|---:|---:|---|
| `WP01_boss_phase_machines` | Boss 阶段/形态状态机 | 5 | 5 | 2 | 3 | 1 | `src/ark_gamer/simulator/effects.py`<br>`src/ark_gamer/simulator/effect_coverage.py`<br>`tests/test_enemy_state_machines.py` |
| `WP02_conditional_enemy_stats` | 条件敌人属性 | 10 | 16 | 5 | 5 | 1 | `src/ark_gamer/simulator/effects.py`<br>`src/ark_gamer/simulator/effect_coverage.py`<br>`tests/test_enemy_special_skills.py` |
| `WP03_summon_death_branch` | 召唤/死亡分支 | 19 | 26 | 11 | 8 | 2 | `src/ark_gamer/simulator/effects.py`<br>`src/ark_gamer/simulator/effect_coverage.py`<br>`tests/test_enemy_special_skills.py`<br>`tests/test_tokens.py` |
| `WP04_death_explosion_zone` | 死亡爆炸/持续区域 | 1 | 2 | 1 | 0 | 1 | `src/ark_gamer/simulator/effects.py`<br>`src/ark_gamer/simulator/effect_coverage.py`<br>`tests/test_effects_engine.py`<br>`tests/test_enemy_special_skills.py` |
| `WP05_aura_element` | 光环/元素 | 10 | 63 | 6 | 4 | 1 | `src/ark_gamer/simulator/effects.py`<br>`src/ark_gamer/simulator/effect_coverage.py`<br>`tests/test_effects_engine.py` |
| `WP06_enemy_on_hit` | 敌人命中/爆头 | 1 | 2 | 1 | 0 | 1 | `src/ark_gamer/simulator/effects.py`<br>`src/ark_gamer/simulator/effect_coverage.py`<br>`tests/test_enemy_special_skills.py` |
| `WP07_bond_layers` | 盟约层数/上阶效果 | 4 | 4 | 4 | 0 | 1 | `src/ark_gamer/meta/bonds.py`<br>`src/ark_gamer/meta/bond_hooks.py`<br>`tests/test_bond_hooks.py` |
| `WP08_item_mechanics` | 装备机制 | 2 | 4 | 2 | 0 | 1 | `src/ark_gamer/meta/items.py`<br>`tests/test_meta_items.py` |
| `WP09_band_mechanics` | 策略（band）机制 | 4 | 37 | 4 | 0 | 1 | `src/ark_gamer/meta/band_hooks.py`<br>`src/ark_gamer/meta/match.py`<br>`src/ark_gamer/meta/bands.py`<br>`src/ark_gamer/data/band_keys.py`<br>`tests/test_band_hooks.py`<br>`tests/test_meta_match.py` |
| `WP10_terrain_devices` | 地形/装置/弹道 | 19 | 95 | 9 | 10 | 2 | `src/ark_gamer/simulator/battle_grid.py`<br>`src/ark_gamer/simulator/deterministic.py`<br>`tests/test_battle_grid.py` |
| `WP11_animation_display` | 动画/表现型长尾 | 21 | 34 | 5 | 16 | 3 | `src/ark_gamer/simulator/effect_coverage.py` |
| `WP12_enemy_ai_long_tail` | 敌人 AI 长尾 | 22 | 26 | 7 | 15 | 3 | `src/ark_gamer/simulator/effects.py`<br>`src/ark_gamer/simulator/effect_coverage.py`<br>`tests/test_enemy_state_machines.py` |
| `WP13_operator_kits` | 干员专属 kit | 358 | 1577 | 173 | 185 | 36 | `src/ark_gamer/simulator/kits.py`<br>`tests/test_operator_kits.py` |
| `WP14_generic_long_tail` | 通用长尾 | 249 | 413 | 145 | 104 | 25 | `src/ark_gamer/simulator/effects.py`<br>`src/ark_gamer/simulator/effect_coverage.py`<br>`tests/test_effects_engine.py` |
| `WP15_caledo_kit` | 镜匠 (char_4169_caledo) 专属 kit | 2 | 4 | 2 | 0 | 1 | `src/ark_gamer/simulator/kits.py`<br>`tests/test_operator_kits.py` |

## 批次

| 批次 | WP | keys | entries | 示例 |
|---|---|---:|---:|---|
| `WP01_boss_phase_machines-b01` | `WP01_boss_phase_machines` | 5 | 5 | `Mode_Fuchou_Anger.atk`, `Mode_Fuchou_Passive.mass_level`, `Mode_Shushi_Passive.mass_level` |
| `WP02_conditional_enemy_stats-b01` | `WP02_conditional_enemy_stats` | 10 | 16 | `Passive.atk`, `Passive.attack@atk_scale`, `Passive.attack@projectile_range` |
| `WP03_summon_death_branch-b01` | `WP03_summon_death_branch` | 10 | 13 | `Attack.attack@chain.atk_scale`, `Attack.attack@chain.max_target`, `Attack.attack@freeze` |
| `WP03_summon_death_branch-b02` | `WP03_summon_death_branch` | 9 | 13 | `Summon.cnt`, `Summon.duration`, `offset_bound` |
| `WP04_death_explosion_zone-b01` | `WP04_death_explosion_zone` | 1 | 2 | `DeadBoom.interval` |
| `WP05_aura_element-b01` | `WP05_aura_element` | 10 | 63 | `Aura.range_radius`, `Aura.stackStep`, `AuraAttributeUp.range_radius` |
| `WP06_enemy_on_hit-b01` | `WP06_enemy_on_hit` | 1 | 2 | `shotbuff.attack@headshot_trapdamage` |
| `WP07_bond_layers-b01` | `WP07_bond_layers` | 4 | 4 | `bond_eff_kjerag[storm].base_time`, `bond_eff_kjerag[storm].interval`, `bond_eff_kjerag[storm].time_per_stack` |
| `WP08_item_mechanics-b01` | `WP08_item_mechanics` | 2 | 4 | `atk_speed_layer_max`, `max_layer` |
| `WP09_band_mechanics-b01` | `WP09_band_mechanics` | 4 | 37 | `coin`, `maxgold`, `mingold` |
| `WP10_terrain_devices-b01` | `WP10_terrain_devices` | 10 | 23 | `1.projectile_life_time`, `1.projectile_range`, `M0SpeedUp.duration` |
| `WP10_terrain_devices-b02` | `WP10_terrain_devices` | 9 | 72 | `max_projectile_count`, `projectile_delay_time`, `projectile_extend` |
| `WP11_animation_display-b01` | `WP11_animation_display` | 10 | 11 | `AtkUp.enemy_blkswb_t_1[reborn].atk`, `RopeTriggerAbility.aoe_scale`, `RopeTriggerAbility.stun_cd` |
| `WP11_animation_display-b02` | `WP11_animation_display` | 10 | 21 | `base_max_atk_when_born`, `born_hp_ratio`, `interval_projectile_trigger` |
| `WP11_animation_display-b03` | `WP11_animation_display` | 1 | 2 | `trigger_damage_count` |
| `WP12_enemy_ai_long_tail-b01` | `WP12_enemy_ai_long_tail` | 10 | 10 | `AtkUp.enemy_blkswb_t_1.atk`, `BlockEnemy.attack@ability_range_radius`, `BlockEnemy.block_cnt` |
| `WP12_enemy_ai_long_tail-b02` | `WP12_enemy_ai_long_tail` | 10 | 13 | `act3autochess_bond_eff_lethania[enemy].summon_prob_base`, `act3autochess_bond_eff_lethania[enemy].summon_prob_max`, `act3autochess_bond_eff_lethania[enemy].summon_prob_per_stack` |
| `WP12_enemy_ai_long_tail-b03` | `WP12_enemy_ai_long_tail` | 2 | 3 | `enemy_dyjsww_blink_buff[enemy].duration`, `yu_t_1[enemy].interval` |
| `WP13_operator_kits-b01` | `WP13_operator_kits` | 10 | 25 | `add_count`, `add_times`, `amiya3_s_2[debuff].duration` |
| `WP13_operator_kits-b02` | `WP13_operator_kits` | 10 | 31 | `atk_scale_1`, `atk_scale_2`, `atk_scale_base` |
| `WP13_operator_kits-b03` | `WP13_operator_kits` | 10 | 24 | `atk_scale_up`, `atk_step`, `attack@aim_duration` |
| `WP13_operator_kits-b04` | `WP13_operator_kits` | 10 | 32 | `attack@atk_scale_twice`, `attack@atk_share`, `attack@base_atk_scale` |
| `WP13_operator_kits-b05` | `WP13_operator_kits` | 10 | 24 | `attack@cold`, `attack@cooldown`, `attack@cut_duration` |
| `WP13_operator_kits-b06` | `WP13_operator_kits` | 10 | 23 | `attack@demetr_s3[target_timer].interval`, `attack@demetr_s3[target_timer].time_stack`, `attack@dist_1` |
| `WP13_operator_kits-b07` | `WP13_operator_kits` | 10 | 42 | `attack@finish_listener_duration`, `attack@fly_duration`, `attack@fly_end_duration` |
| `WP13_operator_kits-b08` | `WP13_operator_kits` | 10 | 22 | `attack@kill_atk_scale`, `attack@kill_damage`, `attack@limited_hit_time` |
| `WP13_operator_kits-b09` | `WP13_operator_kits` | 10 | 26 | `attack@max_stack_cnt`, `attack@max_target_heal`, `attack@max_target_heal_add` |
| `WP13_operator_kits-b10` | `WP13_operator_kits` | 10 | 20 | `attack@proj_atk_scale_1`, `attack@proj_atk_scale_2`, `attack@range_radius` |
| `WP13_operator_kits-b11` | `WP13_operator_kits` | 10 | 36 | `attack@slow_down_time`, `attack@sluggish`, `attack@splash_atk_scale` |
| `WP13_operator_kits-b12` | `WP13_operator_kits` | 10 | 22 | `attack@t2_buff_duration`, `attack@t2_magic_atk_scale`, `attack@tokenduration` |
| `WP13_operator_kits-b13` | `WP13_operator_kits` | 10 | 22 | `attack_speed_ally_extra`, `attack_speed_extra`, `attract_time` |
| `WP13_operator_kits-b14` | `WP13_operator_kits` | 10 | 24 | `buff_duration`, `buff_stack_cnt`, `buff_time` |
| `WP13_operator_kits-b15` | `WP13_operator_kits` | 10 | 168 | `charge_atk_speed_on_evade.duration`, `closur_s_2[add_cost_period].cost`, `closur_s_2[add_cost_period].interval` |
| `WP13_operator_kits-b16` | `WP13_operator_kits` | 10 | 27 | `cost_add_max`, `cost_attack_add`, `cost_per_add` |
| `WP13_operator_kits-b17` | `WP13_operator_kits` | 10 | 22 | `damage[ranged]`, `damage_remaining_scale`, `damage_resistance_normal` |
| `WP13_operator_kits-b18` | `WP13_operator_kits` | 10 | 123 | `def_per_interval`, `default_atk_scale`, `delay` |
| `WP13_operator_kits-b19` | `WP13_operator_kits` | 10 | 21 | `dynamic_dec_per_sec`, `dynamic_spd`, `e_atk` |
| `WP13_operator_kits-b20` | `WP13_operator_kits` | 10 | 19 | `ex_add_count`, `extra_add`, `extra_atk_scale` |
| `WP13_operator_kits-b21` | `WP13_operator_kits` | 10 | 20 | `field_interval`, `first_snow`, `fk` |
| `WP13_operator_kits-b22` | `WP13_operator_kits` | 10 | 100 | `halo2_t_1[weak].interval`, `heal_ratio`, `heatwave_atk_scale` |
| `WP13_operator_kits-b23` | `WP13_operator_kits` | 10 | 109 | `hp_recovery_per_sec_ratio_chr`, `indigo_s_2[damage].interval`, `init_prob` |
| `WP13_operator_kits-b24` | `WP13_operator_kits` | 10 | 22 | `magic_resistance_per_interval`, `magic_value`, `max_add_on_scale` |
| `WP13_operator_kits-b25` | `WP13_operator_kits` | 10 | 73 | `max_hp_ratio`, `max_magic_resistance`, `max_sp` |
| `WP13_operator_kits-b26` | `WP13_operator_kits` | 10 | 25 | `max_valid_stack_cnt`, `merge_cnt`, `merge_hit_cnt` |
| `WP13_operator_kits-b27` | `WP13_operator_kits` | 10 | 23 | `mitm_s_2[to_token].hp`, `mlyss_s_1[cost].cost`, `mlyss_s_1[cost].interval` |
| `WP13_operator_kits-b28` | `WP13_operator_kits` | 10 | 26 | `not_combat`, `outside_radius`, `overload_half_width` |
| `WP13_operator_kits-b29` | `WP13_operator_kits` | 10 | 144 | `peak_performance.hp_ratio`, `per_active`, `per_kill_reduce` |
| `WP13_operator_kits-b30` | `WP13_operator_kits` | 10 | 22 | `resistance_scale`, `robrta_s_2[recharge].cnt`, `s1_atk` |
| `WP13_operator_kits-b31` | `WP13_operator_kits` | 10 | 46 | `shield_atk_scale`, `shield_cnt`, `shield_scale` |
| `WP13_operator_kits-b32` | `WP13_operator_kits` | 10 | 53 | `sp`, `sp_max`, `sp_min` |
| `WP13_operator_kits-b33` | `WP13_operator_kits` | 10 | 20 | `super_scale`, `surtr_t_2[withdraw].interval`, `svash2_s_1[deck].cost` |
| `WP13_operator_kits-b34` | `WP13_operator_kits` | 10 | 42 | `t1_atk_scale`, `talent@cold`, `talent@range_radius` |
| `WP13_operator_kits-b35` | `WP13_operator_kits` | 10 | 26 | `thorns_s_3[b].duration`, `times_2`, `token_cost_modify` |
| `WP13_operator_kits-b36` | `WP13_operator_kits` | 8 | 73 | `value`, `value1`, `value2` |
| `WP14_generic_long_tail-b01` | `WP14_generic_long_tail` | 10 | 18 | `0.cnt`, `0.hp_ratio`, `0.interval` |
| `WP14_generic_long_tail-b02` | `WP14_generic_long_tail` | 10 | 22 | `1.block_damage_max_times`, `1.damage_atk_scale`, `1.disarmed_duration` |
| `WP14_generic_long_tail-b03` | `WP14_generic_long_tail` | 10 | 12 | `1.scale_attribute`, `1.shield_ratio`, `2.hit_times_to_switch` |
| `WP14_generic_long_tail-b04` | `WP14_generic_long_tail` | 10 | 13 | `2.vtwand.disarmed_duration`, `2.vtwand.dynamic`, `2.work_time` |
| `WP14_generic_long_tail-b05` | `WP14_generic_long_tail` | 10 | 10 | `BmbcarBuff.range_radius`, `Bundling.duration`, `Bundling.hp_ratio` |
| `WP14_generic_long_tail-b06` | `WP14_generic_long_tail` | 10 | 13 | `ColdShield.magic_resistance`, `ColdShield.max_stack_cnt`, `CriticalHit.duration` |
| `WP14_generic_long_tail-b07` | `WP14_generic_long_tail` | 10 | 15 | `Empty.sp`, `EndRotate.rotate_duration`, `Evade.duration` |
| `WP14_generic_long_tail-b08` | `WP14_generic_long_tail` | 10 | 11 | `Init.move_step`, `InitEat.cnt`, `InvisibleShield.duration` |
| `WP14_generic_long_tail-b09` | `WP14_generic_long_tail` | 10 | 12 | `Passive2.invincible_time`, `Poison.attack@duration`, `ProtectionTime.protection_duration` |
| `WP14_generic_long_tail-b10` | `WP14_generic_long_tail` | 10 | 10 | `Shield.max_stack_cnt`, `Shield.min_stack_cnt`, `StateController.cnt` |
| `WP14_generic_long_tail-b11` | `WP14_generic_long_tail` | 10 | 13 | `advance.hp_ratio`, `atk_1`, `atk_2` |
| `WP14_generic_long_tail-b12` | `WP14_generic_long_tail` | 10 | 14 | `atkboostCore.max_stack_count`, `atkup.atk`, `atkup.atk_scale` |
| `WP14_generic_long_tail-b13` | `WP14_generic_long_tail` | 10 | 13 | `base_ex_damage_scale`, `base_time`, `batch_max_target` |
| `WP14_generic_long_tail-b14` | `WP14_generic_long_tail` | 10 | 18 | `bus.max_cnt`, `can_double`, `cd_duration` |
| `WP14_generic_long_tail-b15` | `WP14_generic_long_tail` | 10 | 67 | `char_613_acmedc#4_multi_only`, `check_block.hit`, `check_hp_ratio` |
| `WP14_generic_long_tail-b16` | `WP14_generic_long_tail` | 10 | 16 | `damage_value`, `damage_value_per_stack`, `def_reduce.change1_stack_cnt` |
| `WP14_generic_long_tail-b17` | `WP14_generic_long_tail` | 10 | 14 | `double_damage`, `duration_bleed`, `duration_per_stack` |
| `WP14_generic_long_tail-b18` | `WP14_generic_long_tail` | 10 | 16 | `ex_atk_scale_base`, `ex_atk_scale_max`, `ex_atk_scale_per_stack` |
| `WP14_generic_long_tail-b19` | `WP14_generic_long_tail` | 10 | 14 | `growup1.interval`, `growup2.hp_ratio`, `growup2.interval` |
| `WP14_generic_long_tail-b20` | `WP14_generic_long_tail` | 10 | 13 | `init_max_hp`, `inside.ability_range_forward_extend`, `inside.atk_scale_crhro` |
| `WP14_generic_long_tail-b21` | `WP14_generic_long_tail` | 10 | 19 | `magic_res_max_min`, `magic_res_max_per_stack`, `magic_resist_penetrate` |
| `WP14_generic_long_tail-b22` | `WP14_generic_long_tail` | 10 | 18 | `max_hp_3`, `max_hp_per_cnt`, `max_respawn_cnt` |
| `WP14_generic_long_tail-b23` | `WP14_generic_long_tail` | 10 | 14 | `pow.add_max_atk`, `pow.time`, `prob_base` |
| `WP14_generic_long_tail-b24` | `WP14_generic_long_tail` | 10 | 15 | `shield.attack_speed`, `shield.max_hp`, `skill_target_chess` |
| `WP14_generic_long_tail-b25` | `WP14_generic_long_tail` | 9 | 13 | `time_per_stack`, `unbalanced_bleed.interval`, `undeadable_duration` |
| `WP15_caledo_kit-b01` | `WP15_caledo_kit` | 2 | 4 | `hp_ratio_1`, `hp_ratio_2` |

## 协议

- 子智能体树最大深度：4
- worktree 根目录：`.worktrees`
- 文件锁：`scripts/ark_lock.py`，lease package = WP id
- 每个 worktree 只处理一个 WP / 批次；合入前必须在该 worktree 跑针对性测试。
- 共享集成文件（`effect_coverage.py`、覆盖率基线）由父智能体串行更新。
