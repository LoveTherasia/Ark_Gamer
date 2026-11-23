# 全干员特质覆盖（2026-11-23）

## 1. 范围

上游把干员的「特质」分为两层：

```text
class / subProfession 默认行为（server/sim/professions.js）
+ 当前记录 trait.bb 的数值（模块、精英阶段可能改写）
+ 干员专属 kit（server/sim/content/kits）
```

本轮补齐第二层的**子职业行为表**：act3 v3_1 的 **62 个 subProfession** 全部在
`PROFILES` 中有条目，143 个唯一 `charId` 都能解析到 profile；能由 Python
引擎执行的特质已接入，不能执行的保留在下面的“仍缺”清单。

## 2. 已执行的特质行为

| 行为 | 代表子职业 / 干员 | 引擎字段 |
|---|---|---|
| 对空 / 仅地面 | fastshot、bombarder、fortress、traper | `can_hit_fly`、`ground_only` |
| 目标优先级 | fastshot、longrange | `target_priority` |
| 溅射 / 范围 AOE | splashcaster、aoesniper、bombarder、fortress、blastcaster、reaperrange、stalker | `splash_radius`、`range_aoe` |
| 攻击所有阻挡 | centurion、crusher、pusher | `hit_all_blocked` |
| 多段攻击 | sword、swordmaster | `hit_times` |
| 法术伤害 | artsfghter、artsprotector | `damage_type` |
| 停顿 | slower | `slow_duration` |
| 削弱命中目标 | underminer（有 `trait.bb` 时） | `on_hit_status="weaken"` |
| 武者 / 收割者自愈 | musha、reaper | `self_heal_flat` |
| 物理/法术闪避 | stalker | `dodge` |
| 领主远程衰减 | lord | `ranged_scale` |
| 教官对未阻挡目标增伤 | instructor | `unblocked_scale` |
| 通常不攻击 | bard、phalanx、librator | `no_attack`、`no_attack_unless_skill` |
| 阵法术师未攻击防御/法抗 | phalanx | `guard_def_pct`、`guard_res_flat` |
| 解放者未攻击攻击力 ramp / 阻挡 0 | librator | `ramp_max`、`ramp_time`、`ramp_init` |
| 散射手前方一横排增伤 | reaperrange | `front_scale`、`front_offsets` |
| 驭械术师浮游单元 ramp | funnel | `funnel_init`、`funnel_delta`、`funnel_max` |
| 链术师弹射 | chain | `chain_count`、`chain_radius`、`chain_falloff`、`chain_slow` |
| 秘术师无目标储能 | mystic | `store_max` |
| 猎手弹药与装填 | hunter | `ammo_max`、`ammo_scale` |
| 飞行器阻挡飞行敌人 | skywalker | `block_fly` |
| 傀儡师替身 | dollkeeper | `doll_duration`、`doll_no_attack` |
| 咒愈师伤害转治疗 | incantationmedic | `heal_on_damage_ratio` |
| 治疗攻击 | physician、ringhealer、chainhealer、healer、wandermedic | `heal_mode`、`heal_count`、`heal_falloff` |
| 吟游者范围回复 | bard | `aura_regen_ratio` |
| 禁疗 | musha、reaper、unyield | `no_heal`（治疗选择时跳过） |

数值都从当前记录的 `trait.bb` 读取，例如：

- 领主 `atk_scale = 0.8` → `ranged_scale`；
- 教官 `atk_scale = 1.2` → `unblocked_scale`；
- 伏击客 `prob = 0.5` → `dodge`；
- 武者/收割者 `value = 50` → `self_heal_flat`；
- 吟游者 `attack@atk_to_hp_recovery_ratio = 0.1` → `aura_regen_ratio`。

同时修正了 `canHitFly`：优先读取记录的 `canHitFly`，不再只按近战/远程位置推断。
这修复了轰击术师、阵法术师、解放者等“远程位置但不能对空”的干员。

## 3. 验证

```text
pytest: 195 passed
ruff check: All checks passed
ruff format --check: 134 files already formatted
mypy: Success
```

新增/更新测试：

```text
tests/test_professions.py
```

覆盖：

- 62 个 act3 subProfession 都有 profile；
- 轰击术师不能对空、仅地面、0.9 溅射；
- 散射手/伏击客范围 AOE；
- 阵法术师/解放者通常不攻击，技能开启后才攻击；
- 武者自愈、禁疗；
- 伏击客 50% 闪避；
- 领主 80% 远程衰减、教官 120% 未阻挡增伤；
- 阵法术师未攻击时防御/法抗、解放者攻击力 ramp/阻挡 0；
- 散射手前方 150%、驭械术师浮游单元 ramp；
- 链术师弹射衰减、秘术师无目标储能；
- 猎手弹药消耗/装填、飞行器阻挡飞行敌人；
- 傀儡师致命伤切换替身、20 秒后返回（归溟幽灵鲨替身不攻击）；
- 咒愈师伤害转治疗；
- 吟游者不攻击 + 范围回复；
- 行医/链愈师/群愈师治疗模式；
- 削弱 debuff。

## 4. 全流程结果

```text
version=act3autochess@V3_1
mode=mode_single_5
match_seed=1
rounds_played=14
life_remaining=925
round14=act3autochess_h07_03_s
```

真实生命 28：

```text
rounds_played=12
life_remaining=0
```

## 5. 仍缺的 trait 长尾

这些子职业/机制已经有 profile 占位，但完整语义仍需要后续实现：

- 召唤物、token、地雷、装置（summoner、craftsman、traper、tactician、bard 的部分）；
- 弹道拦截、迷迭香/狙击的 projectile 规则；
- 推/拉与力度-重量（pusher、hookmaster）；
- 行医的元素损伤回复；
- 模块对 trait 的覆盖（trait override）与攻击间隔逐秒衰减；
- 剩余干员专属 kit（SIM-21）。
