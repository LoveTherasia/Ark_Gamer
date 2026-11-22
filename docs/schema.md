# 数据契约

所有契约定义在 `src/ark_gamer/schemas/`，使用 Pydantic v2。本文是速查；字段级实现以代码为准。

## 1. 版本字段

| 字段 | 含义 | 当前值 |
|---|---|---|
| `schema_version` | 本仓库数据契约版本 | `0.2.0` |
| `data_version` | 游戏/期次/数据包版本 | 示例 `example-2026-11` |
| `profile_id` | 敌人倍率档位 ID | 示例 `example-default` |
| `simulator_version` | 模拟器版本 | 占位 |
| `version` | 知识库 bundle 版本 | 示例 `example-2026-11` |

规则：

- 所有知识库读取必须带版本；未指定时默认最新版本。
- 训练轨迹、模拟结果、校准记录必须记录所用版本。
- 旧版本数据不得静默混入新对局建议。

## 2. `GameState`

| 字段 | 类型 | 说明 |
|---|---|---|
| `phase` | `preparation/combat/settlement/unknown` | 当前阶段 |
| `round` | int | 回合 |
| `seconds_left` | float? | 决策窗口剩余时间 |
| `gold` | int | 资金 |
| `level` | int | 商店/队伍等级 |
| `life` / `max_life` | int? | 目标生命 |
| `deploy_count` / `deploy_limit` | int? | 部署数/上限（stronghold 的 `deploy_cap`） |
| `refresh_cost` / `level_up_cost` | int? | 当前实际刷新/升级价格 |
| `max_level` / `free_refreshes` | int? | 等级上限/免费刷新 |
| `can_ready` / `hand_free` | bool? / int? | 是否可就绪、手牌空位 |
| `board` | `BoardSpec` | 行/列/全局偏移 |
| `deployable` | `DeployableTiles` | 近战格与仅远程格 |
| `shop` | `ShopOffer[]` | 可购买槽位（含 `kind`、`sold`→`available`） |
| `hand` | `PieceState[]` | 手牌（无位置） |
| `board_pieces` | `PieceState[]` | 场上（位置+朝向） |
| `bonds` | `BondState[]` | 盟约层数 |
| `equipment` | `EquipmentState[]` | 装备与持有者 |
| `strategy` | `StrategyState?` | 当前策略 |
| `players` | `PlayerState[]` | 联机座位 |
| `waves` | `WaveSpec[]` | 敌人波次（含基础/生效 HP、ATK、防御、抗性、移动方式） |
| `source` | `sandbox/pc/replay/manual` | 来源 |
| `confidence` | 0..1 | 字段可信度 |
| `missing_fields` | string[] | 明确缺失的字段 |
| `raw` | object | 调试用原始帧（默认关闭） |

`PieceState` 关键字段：`uid`、`slot`、`kind`、`operator_id`、`name`、`cost`、`rarity`、`elite`、`golden`、`position_type`、`equipment_ids`、`position`、`direction`。

`BoardSpec` 默认示例：Stronghold `r0,r1,c0,c1 = 9,12,2,10`，即 4 行 × 9 列，偏移 `(9, 2)`。

`DeployableTiles` 区分 `melee` 与 `ranged_only`：近战干员只能用 `melee`，远程干员可用两者并集。映射自 stronghold observation 的 `field.deploy_melee` / `field.deploy_ranged_only`。

`BondState.active` 来自 observation 的 `active`；若存在则优先于“层数 > 0”的推断。`disabled_this_match` / `off` 映射为 `disabled`。

`WaveEnemy.effective_hp` / `effective_atk` 来自 observation 的 `hp_now` / `atk_now`；`Defense`、`res`、`motion`、`block`、`boss_lp` 也保留。这样决策理由可以直接引用当前回合真实敌人数值。

## 3. 动作

动作是判别联合，`kind` 决定模型：

```json
{"kind": "buy", "slot": 0}
{"kind": "deploy", "operator_id": "chess.example.guard", "piece_uid": 201, "position": {"row": 9, "col": 2}, "direction": "up"}
{"kind": "equip", "equipment_id": "item.example.blade", "operator_id": "chess.example.defender", "item_uid": 301, "target_uid": 203}
{"kind": "end_preparation"}
```

硬约束：

- 仅休整期可执行准备动作；
- 购买需槽位存在、可购买、资金足够；
- 升级费用必须显式配置，否则拒绝判定；
- 部署位置必须在棋盘内且未被占用；
- 朝向必须是四方向之一；`unknown` 只允许存在于状态，不允许用于动作；
- 部署数达到上限时拒绝新部署；
- 出售/装备目标必须存在；同名多实例时必须提供 uid。

## 4. 敌人与倍率

```text
effective = override or base × difficulty × mode × players × profile_custom × request_custom
```

`StatMultipliers` 按属性分别定义：`hp/atk/defense/res/attack_interval/move_speed`。`request_custom` 只作用于 HP/ATK/DEF/RES。

`ScalingProfile.rounds` 保存真实服务器的回合倍率；`EnemyContext.round` 指定当前回合。计算顺序中的回合因子与难度/模式/人数/自定义倍率相乘。

`EnemyCatalog`：

```json
{
  "schema_version": "0.2.0",
  "data_version": "example-2026-11",
  "profile": {
    "profile_id": "example-default",
    "difficulty": {},
    "mode": {},
    "players": {},
    "rounds": { "1": { "hp": 0.75, "atk": 0.7 } },
    "overrides": {}
  },
  "enemies": [{ "enemy_id": "enemy.example.husk", "base": { "hp": 1000 } }]
}
```

示例文件：[`data/examples/enemy_catalog.example.json`](../data/examples/enemy_catalog.example.json)。示例数值不是游戏真实数值。

真实 0.3.3 数据：

```powershell
ark-gamer enemy real --data-dir .external/Stronghold-Protocol-033/data `
  --id enemy_1007_slime --mode mode_single_normal --round 1
```

`data/stronghold_data.py` 读取真实 `enemies.json` 的 `stats.maxHp/atk/def/res/bat/moveSpeed/blockCnt/massLevel`，以及 `config.json` 的 `modes[mode].enemyScale[round]`。

## 5. 模拟结果

`SimulationResult`：

- `simulator_version`、`fidelity`、`seed`；
- `outcome`：win/partial/fail/unknown；
- `kills[]`、`leaks[]`；
- `hp_lost`、`surviving_enemies`、`damage_by_type`、`applied_effects[]`、`warnings[]`。

`CalibrationRecord` 保存预测结果与实际漏怪/扣血，派生 `hp_lost_delta` 与 `leak_delta`。阶段 1 才允许填入真实数据。

## 6. 知识库

SQLite 表：

- `entities(entity_id, kind, name, version, tags_json, data_json, updated_at)`
- `relations(relation_id, source_id, target_id, kind, version, data_json, updated_at)`
- `meta(key, value)`

`kind`：operator/bond/strategy/equipment/enemy/mechanic/other。

检索：

```powershell
ark-gamer knowledge import
ark-gamer knowledge search 先锋
ark-gamer knowledge graph operator.example.vanguard --depth 2
```

## 7. 训练轨迹

`TrainingStep`（`training/trajectory.py`）：

- `episode`、`round`；
- `state`：决策时特征；
- `action_kinds` / `action_details`；
- `reward`、`life_before/after`；
- `battle`：真实 `lastResult`。

JSONL 路径：`data/processed/training/trajectory.jsonl`（不入库）。策略：`data/processed/training/policy.json`。

## 8. 模拟器场景

`SimScenario`（`simulator/scenario.py`）：

- `SimOperator`：uid、operator_id、hp/atk/def/res、block、attack_interval、damage_type、position、range_offsets/range_tiles、direction。
- `SimEnemy`：enemy_id、hp/atk/def/res、speed、attack_interval、spawn_at_s/spawn_interval_s、count、leak_damage、path。
- `SimScenario`：life、max_time_s、tick_s、operators、enemies、notes。

`range_offsets` 始终按朝右（RIGHT）保存；`range_tiles` 根据 position + direction 计算。路径必须正交连续。

当前 core 只模拟基础战斗；技能/盟约/装备/敌人技能不在 schema 中，不能假装已支持。

## 9. Schema 演进规则

1. 新增字段必须有默认值，或在同一 PR 内更新所有构造点与示例。
2. 删除/重命名字段必须提升 `schema_version`，并写迁移说明。
3. 适配器不得用 `model_construct` 绕过校验来“修复”外部数据。
4. 外部字段缺失时写 `missing_fields`，不使用猜测值。
5. 示例数据必须标注“非真实游戏数据”。
