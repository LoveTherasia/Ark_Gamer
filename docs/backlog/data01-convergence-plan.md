# DATA-01 收敛推进方案

> 目标不是把每个 blackboard key 都硬翻译成独立分支，而是优先覆盖会改变战斗结果的通用语义，并用真实场景回归证明效果。

## 当前基线

当前版本为 `act3autochess@V3_1_1`：

- 1307 keys / 5516 entries
- supported：582 keys / 3189 entries
- partial：368 keys / 1642 entries
- unsupported：334 keys / 635 entries
- 来源级实际执行：3515 supported / 778 partial / 1222 unsupported entries
- 父级审计：38 个 mixed incomplete keys，442 个有源码引用的候选，
  其中 51 个命中高影响筛选；这些候选仍需逐记录消费者验证，不能仅凭字符串引用提升。

本轮将已经存在运行时消费者的 P0 字段从 partial/unsupported 提升为 supported：

- `batch_max_target`：敌人技能解析器与确定性跨路线目标选择；
- `Summon.cnt`：死亡召唤数量；
- `Attack.attack@times` / `hit_interval`：普通攻击多段攻击；
- `Attack.attack@chain.*` / `freeze`：普通攻击跳跃目标与控制；
- `Attack.attack@projectile_*`：延迟投射物；
- `Summon.attack@hit_times`：召唤物额外连锁命中。

这些字段之前不是缺少模拟器实现，而是覆盖分类没有登记对应的运行时路径。

本轮继续批量收口了：

- 死亡云的 `1.projectile_range` / `1.projectile_life_time`；
- `Summon.duration` 的受击减速持续时间；
- 技能专属 `[cd].cooldown` / `[cd].duration`；
- `Flame` 持续区域的 `hit_interval`。

这些字段均按具体记录或技能 prefab 判断，未把同名字段全局强行标记为 supported。

本轮又批量确认了干员技能记录中的通用 `prob`、`hp_ratio` /
`attack@hp_ratio`、`duration`：只有在 `skill_from_record` 生成了对应的
控制概率、自伤/自疗或护盾/战栗持续时间时才计为 supported。来源级执行条目因此增加
22 条，key 聚合数不变是因为这些名称在其他来源仍然是 partial。

随后补齐同一解析器直接消费的范围、溅射倍率和投射物运动参数：
`attack@range_radius`、`attack@aoe_atk_scale`、`attack@splash_atk_scale`、
`attack@projectile_move_speed`、`attack@projectile_turn_speed`、
`projectile_life_time`。这些字段按 `SimSkill` 解析结果逐条确认。

## 优先级

### P0：先做

- 影响漏怪、生命扣除和最终伤害的字段；
- 多目标、攻击次数、控制、SP、召唤和死亡触发；
- 已有运行时路径但覆盖分类遗漏的字段。

### P1：随后做

- 多个实体共用的通用字段族，如 `prob`、`interval`、`duration`、`cnt`、`hp_ratio`、`value`；
- 每次以一个通用解析器或一个明确状态机解决一组字段，不按干员名称重复编写。

### P2：暂缓

- 动画、音效、UI 展示字段；
- 只有单个干员或单个敌人使用、且没有可验证运行时语义的 bespoke 字段；
- 不能从现有本地数据和上游执行路径证明的字段。

P2 保留为 `unsupported` 或 `not_applicable`，不为了提高数字而猜测语义。

## 批次验收

一个批次必须同时满足：

1. 至少一个真实数据场景可以触发；
2. 结果字段（伤害、目标数、控制、漏怪或结算）发生可解释变化；
3. 有回归测试；
4. 覆盖报告中的 entries 有实际提升，或明确把字段归入 `not_applicable`。

未满足这些条件的 key 不继续扩展实现，转入长尾记录。

## 每轮工作量控制

每轮不以单个 key 为工作单位。一次审计至少覆盖一个完整语义家族，目标是：

- 同时检查解析器、场景模型、确定性消费者和覆盖分类；
- 批量处理同一运行时路径上的所有字段；
- 一次只保留一个全量测试和报告收口点。

平台当前能够运行完整测试和多次脚本调用；此前进度慢的主要原因是工作拆分过细和过早停止，不是工具执行时长限制。

## 效率指标

key 级状态是保守聚合：同一个 key 在一个来源中已执行、在另一个来源中未执行时，整体仍显示
`partial`。因此后续同时记录：

- key 级完成数：用于确认语义是否完全覆盖；
- entry 级完成数：用于确认实际数据影响面；
- 来源级执行数：用于衡量本轮是否真的扩大了运行时覆盖。

如果一轮只改变覆盖分类、没有增加来源级执行数或代表性场景，不视为有效推进。

父级审计命令：

```powershell
python scripts/audit_coverage.py
```

输出写入 [`coverage-audit.json`](coverage-audit.json)，作为子任务合并后的
唯一 coverage 提升入口。

## 下一步

1. 优先扫描已有解析器与覆盖分类不一致的 P0 字段；
2. 再处理高频通用字段族；
3. 暂停 WP13/WP14 的机械式逐 key 派发；
4. 每轮只合并能通过场景验收的切片，并重新生成覆盖报告。
