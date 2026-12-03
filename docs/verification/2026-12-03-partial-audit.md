# 剩余 partial 审计（2026-12-03）

## 1. 总量

```text
partial: 413 键 / 1638 条
```

按域：

| 域 | 键 | 条目 | 主要性质 |
|---|---:|---:|---|
| `damage` | 228 | 471 | 角色/敌人专属倍率、条件分支 |
| `other` | 116 | 907 | `prob` / `interval` / `duration` / `cnt` / `hp_ratio` / `sp` 等混合来源参数 |
| `element` | 24 | 93 | Token、敌人光环、阶段条件元素比例 |
| `enemy-ai` | 16 | 24 | 敌人手写 kit 的触发/爆炸/召唤细节 |
| `terrain` | 10 | 76 | 弹道飞行、区域时间、地形触发 |
| `animation` | 10 | 21 | 动画/触发时序，部分为表现层 |
| `band` | 4 | 39 | 商店/回合元数据 |

## 2. 本轮已移植

- 灵知：`damage_scale_cold` / `damage_scale_freeze`，寒冷/冻结目标增伤。
- 佩佩：`attack@stun_main`，主目标额外眩晕时长。
- 引星棘刺/圣聆初雪等高阶角色仍主要是专属 zone/tile/形态机制，未在本轮强行近似。

## 3. 为什么没有直接清零

`partial` 的当前含义是“有执行路径或已登记解释，但条件/分支不完整”。剩余键主要分三类：

1. **角色专属分支**
   - `talent_scale`、`atk_scale_2`、`max_atk_scale`、`damage_resistance_normal`
   - Token 专属比例：`ep_damage_ratio_token`
   - 逐角色技能形态：`atk_scale_s1/s2/s3`、`attack@...` 变体

2. **敌人手写 kit**
   - `FirstAttack`、`Bleeding`、`shotbuff`、`buff_to_blocker`
   - `deathrattle.*`、`Boom.*`、`PollutedDie.*`、`Summon.*`
   - 这些需要按敌人逐个移植，不能用通用规则安全推断元素类型或触发条件。

3. **元数据/表现层**
   - `round`、`coin`、`price`、`refresh_count`
   - `*_display`、动画触发字段
   - 部分已经在经济/表现层使用，但不应计入战斗数值支持。

## 4. 当前安全边界

- 不把未实现的角色/敌人机制直接标成 `supported`。
- 不把战斗机制标成 `not_applicable` 来“清零”指标。
- `damage`、`element` 已无 `unsupported`，但仍有部分 `partial` 被明确登记。
- 新键仍会显示为 `unsupported`，不会被静默吸收。

## 5. 后续建议

1. 按角色/敌人逐个把 `effect_triage.py` 中的 partial 键移出，并补回归测试。
2. 优先处理 `element` 的 Token/光环与 `enemy-ai` 的死亡触发，因为它们影响真实战斗。
3. `other` 域可先按“参数键”和“机制键”拆分，避免把 `prob`/`interval` 等通用参数算成未实现机制。
4. `band`/`animation` 可做一次显式 `not_applicable` 审计，但需要逐键确认。

## 6. 验证

```text
pytest: 435 passed
ruff check: All checks passed
ruff format --check: 207 files already formatted
```
