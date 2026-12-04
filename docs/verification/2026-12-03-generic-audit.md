# 通用机制审计与收口（2026-12-03）

## 1. 分类口径

按 key 形态做启发式分类：

- **通用**：`prob` / `interval` / `duration` / `cnt` / `hp_ratio` / `sp` /
  `range_radius` / `max_stack_cnt` / `projectile_*` / `aura.*` /
  `deathrattle.*` / `Boom.*` / `FirstAttack.*` / `Bleeding.*` 等可由通用
  runtime 或族级规则承接的键。
- **专属**：角色名/技能名命名空间、`talent_scale`、`atk_scale_*` 变体、
  专属 zone/tile/形态键等。

这是一个近似口径，用于判断“还剩多少值得做通用引擎”，不是最终覆盖率。

## 2. 当前分布

```text
unsupported: 355 键 / 672 条
  ├─ 通用约 137 键 / 253 条
  └─ 专属约 224 键 / 427 条

partial: 372 键 / 1643 条
  ├─ 通用约 227 键 / 1207 条
  └─ 专属约 187 键 / 509 条
```

因此剩余内容中：

- **通用族约 364 键 / 1460 条**
- **专属族约 411 键 / 936 条**

`partial` 里通用参数占比很高，主要是 `prob` / `interval` / `duration` /
`cnt` / `hp_ratio` / `sp` / `range_radius` / `max_stack_cnt` 等被多个来源
共用，按 key 聚合时天然成为 `partial`。

## 3. 本轮完成的通用机制

- **死亡替换 / deathrattle**
  - `deathrattle.enemy_key`
  - `deathrattle.delay`
  - `deathrattle.cnt`
  - `Attack.enemy_key` / `Attack.delay`
- **死亡爆炸/治疗**
  - `boom.atk_scale` / `boom.cold` / `boom.freeze`
  - `Boom.heal_scale` / `Boom.projectile_range`
- **死亡生成偏移**
  - deathrattle.offset_bound
- **死亡污染区域**
  - PollutedDie.projectile_range
  - PollutedDie.projectile_life_time
  - PollutedDie.polluted_damage_low/high
- **阻挡交互**
  - `BlockMcreep.block_mcreep_cnt`
  - `buff_to_blocker.block_cnt` / `max_valid_stack_cnt`
- **敌方光环**
  - `Aura.block_cnt`
  - `Aura.base_attack_speed` / `Aura.attack_speed_per_stack`
  - `aura.atk` / `aura.max_valid_stack_cnt`
  - `aura.*[attr_buff].atk` / `max_valid_stack_cnt`
- **囚犯禁锢/解放**
  - `confinement.times` / `confinement.attack_speed` / `confinement.def`
  - `liberty.atk` / `liberty.magic_resistance` / `liberty.hp_recovery_per_sec`
  - `liberty.def_penetrate`
- **周期普攻**
  - `Boom.attack@times` / `@cooldown` / `@attack_cd`
- **弹道生命周期**
  - `attack@projectile_turn_speed` / `projectile_life_time`
- **费用修正**
  - `cost` / `runtime_cost` / `extra_cost`
  - `withdraw_cost_recover_ratio`
- **敌人复活**
  - `Revive[Trigger].prop_max_hp` / `interval`
- **弹道落点区域**
  - `ProjectileBoomRange.attack@projectile_range/life_time/value`
- **技能范围/减速**
  - `ability_range_radius` / `attack@ability_range_radius`
  - `attack@move_speed`
- **复活护盾**
  - `Aura.max_damage_block_cnt`
- **充能连锁**
  - `Charge.max_stack_cnt` / `Charge.atk`
  - `Charge.attack@chain.atk_scale` / `max_target`
  - `Charge.attack@selector.stack_per_extra`
- **敌人周期叠层**
  - `SkillTrigger.interval` / `max_stack_cnt`
  - `ForeverEnhance.atk_add` / `move_speed_add`
- **敌人一次性 AoE/投射物**
  - `DriftSand` / `C4` / `CrossBomb` / `Bomb`
- **覆盖率口径校正**
  - 条件前缀 `refracting.*` / `stone.*` / `def_reduce.*` / `atkup.*` 降为 partial
  - `probk` / `filter_autochess_golden` / band 裸 `value` -> not_applicable
- **第三批经济钩子**
  - `equip_destory_gain_coin` / `equip_use_main_bond` / `use_equip_reward_same_tier`
  - `buy_bond_char_cnt_gain_equip` / `skill_sell_char_bond_layer`
- **敌人技能多目标**
  - `max_targets` / `batch_max_target` fan-out
- **元素 token 推断**
  - `<$ba.dt.*>` → burn/neural/apoptosis/erosion
- **敌人技能 zone**
  - `Flame` / `AcidRain` / 前缀 duration/cooldown
- **操作员减益方向**
  - `AtkDesWeaken` / `Roar` / `SandStorm` / `FearCage` / `AcidRain`
- **复活/护盾适配器**
  - `Reborn.*` / `reborn.*`
  - `M0Shield.init_shield_hp_ratio` / `Shield.block_damage_cnt` / `shield.dynamic`
- **DeathRattle 大小写**
  - `DeathRattle.enemy_key` 归一化
- **敌人多目标普攻**
  - `Passive.attack@max_target` / `batch_max_target`
- **敌人技能起手延迟**
  - `delay`
- **角色坚忍**
  - `min_attack_speed` / `min_hp_ratio`
- **战栗**
  - `not_combat`
- **装备/盟约经济钩子**
  - `prep_start_random_equip_in_round` / `prep_start_gain_chess_from_pool_in_round`
  - `n_round_refresh_cnt_gain_coin` / `gain_bond_cnt_shop_up_discount`
  - `use_equip_next_gold` / `use_equip_take_shop`
  - `equip_destory_first_bond_char` / `gain_coin_when_round_start`
  - `prep_end_act_bond`
- **敌人首次攻击/爆头**
  - `FirstAttack.attack@first_atk_scale`
  - `shotbuff.attack@headshot_atk_scale`
  - `headshot_disarmed_duration`
  - `headshot_sp`
- 之前的通用内容：元素治疗/抗性、通用技能倍率、穿透、护盾、推拉、
  再部署、死亡分裂/爆炸等。

## 4. 仍属于通用但尚未完成的族

优先级较高：

1. `max_stack_cnt` / `atk_step` / `*_per_interval` 的剩余 ramp
2. `aura.enemy_talent_disabled` / `Aura.max_damage_block_cnt`
3. `ProjectileBoomRange.*` 的落点范围爆炸
4. `Passive.*` / `Charge.*` 的剩余堆叠语义
5. 角色/敌人专属 zone、形态与多段倍率

这些可以继续用通用层完成，不必逐角色硬编码。

## 5. 验证

```text
pytest: 612 passed
ruff check: All checks passed
ruff format --check: 210 files already formatted
```
