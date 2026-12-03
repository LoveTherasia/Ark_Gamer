# damage 域黑盒长尾收口（2026-12-03）

## 1. 结果

`damage` 域不再有 `unsupported` 键：

| 状态 | 键 | 条目 |
|---|---:|---:|
| supported | 236 | 1782 |
| partial | 231 | 477 |
| not_applicable | 4 | 8 |
| unsupported | **0** | **0** |

本轮之前 `damage` 域为：

```text
unsupported 237 键 / 505 条
partial      16 键 /  94 条
```

## 2. 实际接入的机制

- 技能唯一倍率变体回退：`atk_scale_1/2/s1/s2/s3/m/e/ep/up`、`default_atk_scale`、
  `aoe_scale`、`aoe_damage_scale`；当没有 plain `atk_scale` 且候选值唯一时使用。
- 额外命中：`append_atk_scale` / `attack@append_atk_scale`。
- 溅射倍率：`aoe_scale` / `aoe_damage_scale` / `attack@aoe_atk_scale` /
  `attack@splash_atk_scale`。
- 受击反击：`retaliate_atk_scale`。
- 再部署倍率：`respawn_time` 进入干员/Token 的再部署倍率。
- 基础减伤：`damage_resistance_base`。
- 敌人穿透/抵抗沿用上一批的运行时字段。
- `not_applicable` 状态：用于纯展示字段，例如 `damage_scale_display`、
  `block_cnt_display`。

## 3. 剩余 partial 的处理

剩余 201 个 damage 键来自角色/敌人专属条件，无法用通用引擎无损执行，
已逐键登记在 `src/ark_gamer/simulator/effect_triage.py`（另有 10 个登记键在本轮
新增通用规则后已转为 supported）：

- 角色技能/天赋：`talent_scale`、`max_atk_scale`、`atk_scale_2` 分支、
  `damage_resistance_normal`、各类 `*_atk_scale` 专用倍率；
- 敌人手写 kit：`FirstAttack`、`Bleeding`、`shotbuff`、`buff_to_blocker`、
  `atkboostCore` 等；
- 召唤/装备/盟约专属：`double_damage`、`atk_buff_cnt`、`ex_atk_scale_*`、
  `damage_one_minus_*`、`dot_atk_scale_*` 等。

它们不再被静默忽略，也不会冒充 fully supported；覆盖报告明确显示为 `partial`。
后续逐个角色/敌人移植时，从 `_PARTIAL` 移除对应键即可，分类器会自动重新评估。

## 4. 验证

```text
pytest: 428 passed
ruff check: All checks passed
ruff format --check: 207 files already formatted
```

新增测试覆盖：

- 唯一倍率变体回退与分裂倍率不误用；
- 额外命中；
- 受击反击；
- `damage` 域无 unsupported（覆盖率域测试）。

## 5. 说明

这不是说 211 个专属条件都已经精确执行。`partial` 的含义仍是“有执行路径/近似，
但条件或分支不完整”。本轮完成的是把 `damage` 域从不可解释的 unsupported 长尾
变成可审计的 partial 清单，并补齐通用倍率/额外命中/溅射/反击等主路径。
