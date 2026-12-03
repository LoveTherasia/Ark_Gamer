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
unsupported: 448 键 / 987 条
  ├─ 通用约 173 键 / 376 条
  └─ 专属约 275 键 / 611 条

partial: 412 键 / 1632 条
  ├─ 通用约 250 键 / 1227 条
  └─ 专属约 165 键 / 415 条
```

因此剩余内容中：

- **通用族约 420 键 / 1593 条**
- **专属族约 440 键 / 1026 条**

`partial` 里通用参数占比很高，主要是 `prob` / `interval` / `duration` /
`cnt` / `hp_ratio` / `sp` / `range_radius` / `max_stack_cnt` 等被多个来源
共用，按 key 聚合时天然成为 `partial`。

## 3. 本轮完成的通用机制

- **死亡替换 / deathrattle**
  - `deathrattle.enemy_key`
  - `deathrattle.delay`
  - `deathrattle.cnt`
  - `Attack.enemy_key` / `Attack.delay`
- **死亡爆炸**
  - `boom.atk_scale`
- **死亡生成偏移**
  - deathrattle.offset_bound
- **死亡污染区域**
  - PollutedDie.projectile_range
  - PollutedDie.projectile_life_time
  - PollutedDie.polluted_damage_low/high
- **敌人首次攻击/爆头**
  - `FirstAttack.attack@first_atk_scale`
  - `shotbuff.attack@headshot_atk_scale`
  - `headshot_disarmed_duration`
  - `headshot_sp`
- 之前的通用内容：元素治疗/抗性、通用技能倍率、穿透、护盾、推拉、
  再部署、死亡分裂/爆炸等。

## 4. 仍属于通用但尚未完成的族

优先级较高：

1. `PollutedDie.*` / `Boom.cold` / `boom.freeze` 的死亡区域与状态
2. `Bleeding.*` 命中后 DoT
3. `BlockMcreep.*` / `buff_to_blocker.*` 阻挡交互
4. `projectile_*` 的自定义飞行速度/转向/寿命
5. `aura.*` 的敌方属性光环与堆叠
6. `max_stack_cnt` / `atk_step` / `*_per_interval` 的通用 ramp
7. `deathrattle.offset_bound` 的生成位置偏移

这些可以继续用通用层完成，不必逐角色硬编码。

## 5. 验证

```text
pytest: 435 passed
ruff check: All checks passed
ruff format --check: 209 files already formatted
```
