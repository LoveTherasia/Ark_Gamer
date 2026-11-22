# 敌人技能与状态覆盖（2026-11-22）

## 0. 当前规程 `act3autochess@V3_1`

`scripts/report_enemy_effects.py` 现在默认读取最新本地版本，当前规程结果：

| 指标 | 数量 |
|---|---:|
| 敌人总数 | 343 |
| 带技能 | 122 |
| 至少一个可执行技能 | 74 |
| 带状态效果 | 14 |
| 带数值天赋 | 125 |
| 技能记录 | 189 |
| 可执行技能记录 | 93 |
| 暂未执行的技能记录 | 96 |

## 1. 数据加载（历史 0.3.3）

`StrongholdData` 读取全部 249 个敌人。每个敌人的 `skills`、`talents`、`abilities`
都保留在实体数据中；`scripts/report_enemy_effects.py` 逐敌人解析技能和状态：

```powershell
.\.venv\Scripts\python.exe scripts\report_enemy_effects.py `
  --output data/processed/sim_eval/enemy-effects.json
```

## 2. 解析结果

| 指标 | 数量 |
|---|---:|
| 敌人总数 | 249 |
| 带技能 | 83 |
| 至少一个可执行技能 | 50 |
| 带状态效果 | 11 |
| 带数值天赋 | 88 |
| 技能记录 | 126 |
| 可执行技能记录 | 65 |
| 暂未执行的技能记录 | 61 |

已解析并进入通用执行层的状态：

- `stun` 眩晕
- `freeze` 冻结
- `sleep` 睡眠
- `fear` 恐惧

已执行技能类型：

- 倍率攻击（`atk_scale` / `damage_scale`）
- 连击（`times`）
- 固定伤害（`damage`）
- 自身攻击/防御/生命/攻速/移速/减伤 buff
- 治疗
- 概率状态
- 带 `enemy_key` 的简单召唤（在施法者位置生成子敌人）

## 3. 暂未执行的技能记录

61 条技能记录主要是：

- 召唤/分裂（`Summon*`、`Born*`、`branch_id`、`enemy_key`）
- 地图/桥梁/装置（`BuildBridge`、`occupy` 等）
- 弹道/延迟/区域投射物（`PollutedRangedAtk`、`Cannon` 等）
- 特殊转阶段/动画（`BornAnim`、`triggerAnim`、`ChangeTo*`）
- 没有数值或没有可执行字段的技能

这些已经记录在 JSON 的 `unsupported_prefabs` 中，不会被静默忽略。

## 4. 与覆盖报告的关系

键级覆盖：

```text
924 个 blackboard 键 / 4422 条
supported 227 键 / 1996 条
partial   117 键 / 761 条
unsupported 580 键 / 1665 条
```

详见 [`2026-11-22-effect-coverage.md`](2026-11-22-effect-coverage.md)。
敌人技能覆盖是“记录级”视角：它回答“每个敌人的技能是否被解析、是否有通用
执行路径”，不回答“特殊 AI 是否逐帧一致”。

## 5. 结论

- 249 个敌人的技能/天赋/状态数据都已加载并逐敌人记录；
- 50 个敌人的至少一个技能可由通用引擎执行；
- 61 条特殊技能记录仍需召唤/地图/弹道/转阶段子系统；
- 状态只实现统一的“停止行动”语义，尚未做每个状态的精确移动/攻击规则。

因此可以说“每个敌人的数据已补入并记录”，但不能说“每个敌人的 AI 已完整复刻”。
