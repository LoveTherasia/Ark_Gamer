# 干员 Kit 注册表（2026-11-23）

## 1. 目标与边界

SIM-21 要求复刻上游 270 个干员的专属 kit。本轮建立可扩展的注册表并完成
两批共 14 个真实行为，其余干员继续走 generic，不宣称完整复刻。

- 注册键：`charId`，不是 `chessId`。
- 原因：官方版本会复用 `chess_char_*`。act3 v3_1 的
  `chess_char_1_01_a` 是折桠（`char_4207_branch`），0.3.3 的同一 id 是隐现
  （`char_498_inside`）。
- 数值来源：当前记录的天赋/技能 blackboard；不写死版本数值。

## 2. 新增文件

```text
src/ark_gamer/simulator/kits.py
tests/test_operator_kits.py
```

`kits.py` 定义：

```text
Kit / Talent / SkillKit
OnHitStatus / OnHitDebuff / Dot / Burst
build_kit(operator) / kit_for(operator) / kitted_char_ids()
```

`SkillKit` 支持：

- `runtime_kind`：duration / ammo / instant / passive / toggle；
- 技能属性修正：atk / hp / def / res / aspd / bat / hpRegen / taunt / block；
- 攻击修正：atkScale / hits / maxTargets / splashRadius / hitAllBlocked；
- 行为：noAttack / dodgePhys / counter / on-hit status / enemy debuff / burst；
- 护盾：shieldRatio / shieldDuration；
- 特殊：duration 覆盖、selfStun、minHp、suppressStun、受击反击。

`Talent` 支持：

- 双击/多段攻击、暴击、物理闪避、闪避后攻速；
- 命中状态（沉默/束缚/减速等）与中毒 DoT；
- 受击时给攻击者 debuff；
- 击杀治疗、技能结束治疗。

## 3. 首批干员

| charId | 干员 | 已接入 |
|---|---|---|
| `char_4207_branch` | 折桠 | 技能结束回复 50% 最大生命；S2 攻击所有阻挡目标 |
| `char_127_estell` | 艾丝黛尔 | 周围 8 格击杀回复 9% 最大生命；S2 阻挡 0 |
| `char_185_frncat` | 慕斯 | 13% 双击；S1 目标攻击力 -20%（5s） |
| `char_347_jaksel` | 杰克 | 18% 物理闪避；闪避后攻速 +6（5s）；S2 闪避 +50%、反击 135% |
| `char_325_bison` | 拜松 | S2 防御 +65%、taunt +1、停止普攻 |
| `char_219_meteo` | 陨星 | 15% 暴击 +60%；S1 溅射半径 2；S2 即时 210% AoE、减防 170（10s） |
| `char_140_whitew` | 拉普兰德 | 命中沉默 2s；S1 无限持续 +25% 物理闪避；S2 攻击力 +75% |
| `char_469_indigo` | 深靛 | 14% 命中束缚 4s |
| `char_193_frostl` | 霜叶 | S1/S2 命中减速；S2 20% 束缚 |
| `char_237_gravel` | 砾 | 普攻两段、每段 50%；部署护盾/防御窗口 |
| `char_129_bluep` | 蓝毒 | 命中中毒 40 点/秒（3.1s，法术）；S1 2 目标、S2 3 目标 |
| `char_150_snakek` | 蛇屠箱 | S2 停止攻击，保留阻挡/防御/回复 |
| `char_381_bubble` | 泡泡 | 受击降低攻击者 ATK；S2 按防御力 40% 反击 |
| `char_143_ghost` | 幽灵鲨 | S2 生命不低于 1；结束后自身晕眩 10s |

数据依据：

```text
data/versions/act3autochess-v3_1/chess.json
```

实现对照：

```text
.external/Stronghold-Protocol/server/sim/content/kits/ops/
```

## 4. 引擎改动

- `SimOperator.char_id`：由 `make_operator` / `build_scenario_from_observation`
  从真实记录写入；
- `SimSkill.runtime_kind`、`ammo`；
- 技能属性修正：`hp_pct/hp_flat/def_pct/def_flat/res_mul/res_flat/
  attack_speed/bat_pct/hp_regen/hp_regen_ratio/taunt/block_set/damage_resistance`；
- 技能 activation 时应用、结束时恢复；
- 敌方临时 debuff：`atk_debuff_mult` / `def_debuff_flat`；
- 敌方 `silence_until`：沉默期间不释放敌人技能；
- 物理闪避、反击、即时 AoE、击杀/技能结束治疗；
- 护盾吸收：`shield` / `shield_until`，按剩余时间比例衰减；
- 敌方 DoT：`dot_damage` / `dot_until` / `dot_next`；
- 受击反击、minHp、技能结束自身晕眩；
- 多段攻击共享 50% 伤害倍率。

同时修复了通用天赋解析：

- `atk/def/max_hp` 的 `abs(value) > 5` 视为固定值，否则视为百分比；
- 支持 `hp_recovery_per_sec` / `hp_recovery_per_sec_by_max_hp_ratio`；
- 陨星天赋的 `atk: 0.6` 是暴击加成，通过
  `ignored_talent_keys=("atk",)` 阻止被当成常驻攻击力。

## 5. 测试

新增 `tests/test_operator_kits.py`：

- 注册表与 charId 版本隔离（act3 折桠 / act2 隐现）；
- 折桠技能结束治疗；
- 艾丝黛尔击杀治疗；
- 慕斯双击与攻击 debuff；
- 杰克闪避、攻速、反击；
- 拜松 S2 姿态；
- 陨星暴击、即时 AoE、减防；
- 拉普兰德沉默阻止敌人技能；
- 深靛束缚、霜叶减速；
- 砾两段伤害与护盾吸收；
- 蓝毒中毒 DoT；
- 蛇屠箱 S2 停止攻击；
- 泡泡受击 debuff 与防御反击；
- 幽灵鲨 1 HP 锁定与结束晕眩。

结果：

```text
pytest: 187 passed
ruff check: All checks passed
ruff format --check: 134 files already formatted
mypy: Success
```

## 6. 全流程结果

```text
version=act3autochess@V3_1
mode=mode_single_5
match_seed=1
rounds_played=14
life_remaining=926
round14=act3autochess_h07_03_s
```

真实生命 28：

```text
rounds_played=12
life_remaining=0
```

这些结果仍受引擎限制，不是合法通关结论。

## 7. 仍缺

- 召唤物、token、部署/回收；
- 治疗、元素损伤回复、护盾衰减/叠加细节；
- 位移/击退/拖拽；
- 完整模块与技能触发规则；
- 剩余干员 kit（当前 14 个，约 270 个）。
