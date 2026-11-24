# P0 收尾（2026-11-24）

## 1. 结果

P0 24 项：

```text
done     22
partial   1  DATA-01 剩余 blackboard 键
blocked   1  DATA-02 剩余敌人技能记录（依赖 SIM-26/27/28）
```

总进度：

```text
done 24 / 69
```

## 2. 本轮完成

### SIM-04 地形与部署合法性
- `BattleGrid` 的 tileKey/height/buildable/passable/groundPassable/flyPassable/special 全量读取。
- `SimScenario` 新增 `melee_deployable_tiles`、`ranged_deployable_tiles`、
  `tile_keys`、`tile_specials`。
- `require_deployable_positions=True` 时非法部署抛 `DataValidationError`。
- m04 感染格、m06 沼泽格进入场景并有测试。

### SIM-06 阻挡
- 阻挡半径公式抽为 `block_radius(flying, scale)`：地面 0.7071、空中 0.8944。
- `SimOperator.block_radius_scale` 支持倍率。
- 眩晕/冻结/失衡保持阻挡；睡眠/恐惧/浮空/不可阻挡释放。
- 阻挡边界、倍率和释放测试。

### SIM-07 索敌
- 阻挡者 → taunt → aggro_seq。
- 新增 fly / ground / low_def / heaviest / elite（ELITE/BOSS）优先级。
- 多目标优先级、精英优先和地面优先测试。

### SIM-09 伤害入口
- `apply_source_less_damage` 无来源伤害。
- `apply_hp_loss` 独立生命流失。
- `SimEnemy.damage_cap` + `cap_damage` 单次限伤。
- 四类伤害、限伤和生命流失测试。

### SIM-13 状态目录
- 新增 stealth/camou/invulnerable/groundbind/palsy/tremble/taunt/fragile/weaken。
- attract 当前按定身处理。
- `status_resist`、`status_immunities` 可配置。
- 每种状态最小行为测试；stealth 目标选择测试。

### SIM-16/17/18 SP 与技能
- SP 激活期间/沉默时不再回复；非充能 SP 封顶 cost。
- `max_charges` 充能、消耗和上限。
- duration/ammo/instant/passive/toggle 全部有激活测试。
- DEFAULT / SKILL_RANGE / TAKE_DAMAGE / SP_FULL / SEARCH 触发。
- 治疗技能按受伤友方触发。
- MANUAL 自动操作 3 秒冷却；`initial_skill_cooldown_s` 可配置。

### SIM-20 子职业
- 62 个 subProfession 全覆盖；高频分支已有行为测试；未知分支回退默认 profile。

### SIM-21 干员 Kit
- 141/143 注册；排除酒神、可露希尔。
- 每个注册 Kit 运行真实数据 smoke scenario。
- 版本按 charId 选择，未实现机制保留在 Kit.notes/backlog。

### SIM-24 攻击前摇与 channel
- 前摇中断/重新前摇已有测试。
- 新增 `SimEnemy.channel_duration` / `channel_until`；channel 期间停止行走，
  结束/中断后恢复路线，并有帧级测试。

## 3. 未完成的两项

### DATA-01
真实 act3 报告仍为：

```text
supported 297 键 / 2383 条
partial   156 键 / 853 条
unsupported 856 键 / 2281 条
```

新增 CI 阈值测试，保证所有键显式分类、无静默忽略；剩余长尾仍需按领域逐批实现，
不能在当前变更中诚实清零。

### DATA-02
189 条敌人技能记录，93 可执行，96 不可执行。剩余记录主要依赖：

- SIM-26 转阶段/形态切换；
- SIM-27 死亡分裂/爆炸/召唤；
- SIM-28 敌人光环/区域；
- 传送/装置类内容。

这些依赖仍为 partial/missing，因此 DATA-02 标记 `blocked`，不能在不实现依赖系统时
声称清零。

## 4. 验证

```text
pytest: 251 passed
ruff check: All checks passed
ruff format --check: 140 files already formatted
mypy simulator/data: Success
```

全流程（seed=1）：

```text
真实生命 28：rounds_played=12 life_remaining=0
压力生命 999：rounds_played=14 life_remaining=951
```
