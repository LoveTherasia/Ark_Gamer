# 干员投射物、弹种与回环（2026-11-24）

## 1. 完成项

SIM-31：弹道、AOE、链式、回环、溅射。

## 2. 实现

`SimOperator.projectile` 从真实 chess 数据读取。

干员简单单体攻击在攻击时生成 homing 投射物，命中后在 projectile 阶段结算：

| 弹种 | 速度（格/秒） |
|---|---:|
| arrow | 14 |
| bolt | 11 |
| bomb | 8 |
| lob | 8 |
| orb | 10 |
| drone | 16 |
| boomerang | 15 |

行为：

- 投射物追击目标当前格；
- 目标死亡/离场时 fizzle；
- boomerang 命中后以 3.75 格/秒返回施法者；
- 投射物伤害走 `damage_by_type`、`unit_stats`、护盾和击杀统计；
- 投射物在 projectile 阶段、干员行动之后结算。

AOE/溅射/链式仍走既有即时结算路径；简单单体攻击才使用投射物，避免与技能特殊结算冲突。

## 3. 验证

```text
pytest: 268 passed
ruff check: All checks passed
ruff format --check: 146 files already formatted
mypy simulator/data: Success
```

全流程（seed=1）：

```text
真实生命 28：rounds_played=12 life_remaining=0
压力生命 999：rounds_played=14 life_remaining=951
```

测试：

- arrow 命中；
- bolt 命中；
- boomerang 命中并返回；
- 目标提前死亡时 projectile:fizzle；
- 既有 AOE/链式/溅射测试保持通过。

## 4. 仍缺

- 炸弹/无人机等弹种的 AOE 命中与特殊视觉仍未完整区分；
- 飞行中的位移/传送目标追踪仍按当前格 homing；
- 弹种与技能特殊结算的统一抽象仍可继续细化。
