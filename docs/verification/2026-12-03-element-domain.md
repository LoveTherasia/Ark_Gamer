# element 域黑盒长尾收口（2026-12-03）

## 1. 结果

`element` 域不再有 `unsupported` 键：

| 状态 | 键 | 条目 |
|---|---:|---:|
| supported | 23 | 70 |
| partial | 24 | 93 |
| unsupported | **0** | **0** |

本轮之前 `element` 域为：

```text
unsupported 20 键 / 42 条
partial     16 键 / 109 条
```

## 2. 实际接入的机制

- 元素治疗：`ep_heal_ratio`、`ep_heal_scale`，治疗干员在治疗 HP 时同步回复
  燃烧/神经/凋亡/侵蚀/坏死 gauge。
- 范围元素治疗：`agoat2_s_1[aura].ep_heal_ratio`，技能期间按范围每秒回复元素。
- 元素损伤抗性：`ep_damage_resistance` 进入 `element_gauge_resist`，
  并支持“攻击范围内友方”的光环形式。
- 额外元素伤害：`attack@extra_ep_damage_scale`，目标处于元素爆发时追加
  一次元素伤害。
- Boss 元素比例：`ep_damage_ratio_boss`，对 BOSS/LEADER 使用独立 gauge 比例。
- 元素爆发恢复：`talent@ep_break_recover_speed` 缩短爆发锁定时间。
- 元素爆发时长：`ep_break_duration` / `attack@ep_break_duration`。
- 元素伤害倍率：`ep_damage_scale`、`element_atk_scale`、`element_damage_scale`、
  `element_multiplier`。
- 敌人元素附着：补齐海嗣/萨卡兹/灼热源石虫/骨海等常规攻击的元素类型与比例。
- 奥术增伤：`arcane_idle_delay` / `arcane_step_interval` / `arcane_step` /
  `arcane_max` 在停止攻击后按间隔逐层提升，攻击后重置。
- 文档 bond：`ep_heal_base`、`ep_heal_per_stack` 与炎 bond 的
  `ep_break_recover_speed_*` 进入运行时/覆盖统计。
- 水蚀：`attack@water_element` 解析为侵蚀 gauge 字段。

## 3. 剩余 partial

剩余 24 个 element 键（93 条）主要是：

- 角色/敌人专属条件比例：`ep_damage_ratio_m`；
- Token 专属元素比例：`ep_damage_ratio_token`；
- 敌人阶段/光环条件：`aura.ep_damage_ratio`、`4.ep_damage_ratio_*`；
- 奥术/水蚀的复合区域效果：`arcane_step_interval`、`attack@water_element`；
- 敌人天赋中尚未映射到具体元素类型的别名比例。

这些已保留在覆盖报告中，不会被静默忽略；后续按角色/敌人移植时再逐个转为 supported。

## 4. 验证

```text
pytest: 430 passed
ruff check: All checks passed
ruff format --check: 207 files already formatted
```

新增测试：

- `test_skill_parser_reads_element_variants`
- `test_make_operator_state_applies_element_talents`
