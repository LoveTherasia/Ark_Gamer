# DATA-01 收敛推进方案

> 目标不是把每个 blackboard key 都硬翻译成独立分支，而是优先覆盖会改变战斗结果的通用语义，并用真实场景回归证明效果。

## 当前基线

当前版本为 `act3autochess@V3_1_1`：

- 1307 keys / 5516 entries
- supported：574 keys / 3178 entries
- partial：371 keys / 1641 entries
- unsupported：338 keys / 642 entries

本轮将已经存在运行时消费者的 P0 字段从 partial/unsupported 提升为 supported：

- `batch_max_target`：敌人技能解析器与确定性跨路线目标选择；
- `Summon.cnt`：死亡召唤数量；
- `Attack.attack@times` / `hit_interval`：普通攻击多段攻击；
- `Attack.attack@chain.*` / `freeze`：普通攻击跳跃目标与控制；
- `Attack.attack@projectile_*`：延迟投射物；
- `Summon.attack@hit_times`：召唤物额外连锁命中。

这些字段之前不是缺少模拟器实现，而是覆盖分类没有登记对应的运行时路径。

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

## 下一步

1. 优先扫描已有解析器与覆盖分类不一致的 P0 字段；
2. 再处理高频通用字段族；
3. 暂停 WP13/WP14 的机械式逐 key 派发；
4. 每轮只合并能通过场景验收的切片，并重新生成覆盖报告。
