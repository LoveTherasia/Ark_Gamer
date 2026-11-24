# 战斗结果统计（2026-11-24）

## 1. 完成项

SIM-33：每单位统计、事件流、Boss 伤害。

`SimulationResult` 新增：

```text
unit_stats   每单位伤害/击杀/治疗/承伤/攻击次数
events       首次出现顺序的事件流
boss_damage  对 BOSS 单位造成的伤害
coins        金币（当前 0，经济未接入）
layers       层数（当前 0，盟约层数未接入）
dp_final     DP 结算值
```

`UnitStats`：

```text
unit_id      operator:<id> / token:<id> / enemy:<id>
name
side         operator / token / enemy
damage
kills
healing
damage_taken
attacks
```

## 2. 实现

- `combat_events` 改为有序去重集合 `_EventSet`，`events` 保留首次出现顺序，
  `applied_effects` 仍为排序集合。
- 干员/Token 伤害、击杀、治疗、承伤、攻击次数统一写入 `unit_stats`。
- 敌人写入伤害、承伤、攻击次数。
- 死亡爆炸、光环、敌方技能、普通攻击均计入对应单位统计。
- BOSS 承伤累加到 `boss_damage`。
- 漏怪事件保留 `enemy_id` 来源。

## 3. 验证

```text
pytest: 262 passed
ruff check: All checks passed
ruff format --check: 144 files already formatted
mypy simulator/data: Success
```

全流程：

```text
真实生命 28：rounds_played=12 life_remaining=0
压力生命 999：rounds_played=14 life_remaining=953
```

测试覆盖：

- 干员攻击次数/伤害；
- 敌人承伤；
- BOSS 伤害；
- 有序事件流；
- 治疗输出；
- 干员承伤。

## 4. 仍缺

- coins / layers 需要经济与盟约层数系统接入；
- 快照尚未序列化为 wire format；
- “与真实 battle.lastResult 全字段对齐”仍需逐字段核对。
