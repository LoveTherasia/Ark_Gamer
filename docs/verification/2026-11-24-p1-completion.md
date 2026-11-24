# P1 收尾：伤害链、元素、装置、悬赏与 Match（2026-11-24）

## 1. 完成范围

本批次完成 P1 剩余 10 项，P1 达到 24/24：

```text
SIM-05  地图装置
SIM-10  DEF/RES 穿透、暴击、闪避、格挡
SIM-11  护盾、屏障与伤判链
SIM-14  状态叠加、刷新、免疫与抵抗
SIM-15  元素 gauge、爆发与元素治疗
GEN-05  悬赏敌人插入与 timing
META-01 Match 状态机与计时器
META-02 策略 BAND_DRAFT 与 74 条指令 row
META-03 机变 SP_DRAFT
META-04 悬赏决策/机密商店/战术决策
```

## 2. 战斗机制

### 2.1 SIM-10 伤害公式

- `defIgnoreFlat` 先于 `defIgnorePct`：
  `effDef = max(0, DEF - flat) * (1 - clamp01(pct))`。
- `resIgnoreFlat` 先于 `resIgnorePct`：
  `effRes = max(0, RES - flat) * (1 - clamp01(pct))`。
- 暴击：`crit_chance` / `crit_mult`，普通攻击与部分技能路径生效。
- 闪避：物理/法术分类型，敌人与干员都支持。
- 格挡：`block_chance` 与 `block_uncancellable`。
- 公式级测试覆盖 flat→pct、暴击 2×、100% 闪避/格挡。

### 2.2 SIM-11 护盾与伤判链

- `SimShield`：任意/指定伤害类型、`hits`、`keep_empty`、期限、创建顺序。
- `SimDamageReduction`：按 `group` 取最高，不同组叠加，`priority` 排序。
- 伤判顺序：减伤 → 闪避 → 格挡 → 最旧护盾。
- 全吸收取消伤害；部分吸收只扣护盾；空盾/过期盾清理。
- 任何来源的普通伤害/技能/投射物均经过该链。

### 2.3 SIM-14 状态

- `replace`、`extend`、`stack`、`independent`、`keep`、`strongest`。
- strongest：高值先生效，低值等待并在高值结束后恢复。
- `status_resist` 缩短时长，`status_immunities` 拒绝施加。
- `SimStatusAction` 可对指定干员/敌人施加状态，便于测试和外部决策注入。

### 2.4 SIM-15 元素

- 五类 gauge：`burn`、`neural`、`apoptosis`、`erosion`、`necrosis`。
- 上限 1000；敌方领袖 2000。
- 元素损伤抵抗、`element_taken_mult`、元素脆弱乘区。
- 爆发按官方分侧效果执行：
  - 干员：灼燃 1200 法伤 + RES -20；神经眩晕 + 1000 真伤；凋亡阻回/静默 + 持续法伤；侵蚀永久 DEF -100；坏死持续真伤 + 减攻。
  - 敌人：灼燃 7000 元素 + RES -20；神经 3 麻痹 + 6000 元素；凋亡虚弱 + 800 元素/s；侵蚀 5000 元素 + 永久 DEF -120；坏死持续真伤。
- 爆发冷却锁定全部 gauge，结束后清零；元素治疗按类型降低。

### 2.5 SIM-05 地图装置

- `SimDevice`：`crate`、`platform`、`mound`、`portal`、`blower`、`mire`、`coldWind` 等。
- 箱子：阻挡敌人，敌人按攻击间隔破坏，破坏后恢复移动。
- 传送门：disappear → wait → appear，并保持隐藏时间。
- 平台/土堆：写入 `tile_specials` 与高台可部署列表。
- 真实 `stage.devices` 自动进入 `build_wave_scenario`。
- 全流程第 12 回合已出现 `device:crate-block` / `device:crate-break`。

## 3. GEN-05 悬赏

- `Bounty` 与 `with_bounties`。
- 悬赏单位插入模板首个 `lrsldr` / `yokai` action。
- 按 `floor((i+1) * len / (n+1))` 插入宿主单位序列，并重排整段 action 时间窗。
- spawn 携带 `bounty_id`、`bounty_coin`、`bounty_owner`。
- `build_wave_scenario(..., bounties=...)` 可直接把悬赏带进战斗。
- 多轮悬赏按 2 场处理。

## 4. META

### 4.1 META-01

`ark_gamer.meta.MatchSimulator`：

```text
INFO_CHECK → BAND_DRAFT → BATTLE_CHECK → ROUND_START
→ [SP_DRAFT] → PREP → COMBAT → SETTLE
→ ROUND_START ... → RESULT
```

- 支持 `FINAL_ASSAULT` / `HIDDEN_CORE`。
- `timer_scale`、`pause`、单人/单人类无限时。
- 超时自动确认/选策略/随机选卡/准备/结算。
- 每回合 LP 损失 `min(10, leaks)`，LP 0 淘汰。
- `to_public()` 对齐常用 `m.public` 字段。

### 4.2 META-02

- 策略 draft：随机顺序、每回合单选、队友已选拒绝、每人一次 skip、超时 focus/default。
- 读取 74 条 skill row。
- 解锁链：round / shop level / coin / bond count。
- 费用、`ROUND_RESET`、`ALL_LIMIT`、`COOLDOWN`、使用次数与冷却。
- 目标校验：`NO_TARGET`、`COMMON_CHESS`、`SHOP_SLOT`、`MAP_TILE`。
- 费用增长/重置 buff 已执行；具体指令的战斗效果仍按数据记录为长尾。

### 4.3 META-03

- `choices.schedule` 加权 family。
- 协作 6 张，单人 3 张。
- 驰援/盟誓卡片只在 bond live 时出现。
- 支持随机顺序、逐人选择、超时随机。
- 卡片效果：金币、装备、bond 层数、驰援干员、免费刷新、金色次数、地图 alias、队伍共享。

### 4.4 META-04

- 悬赏决策按 R3 `initial` / R9 `boss` / R11 `hunter` 官方 groups 抽卡。
- 单人有放回 3 张，协作 6 张。
- 多轮悬赏持续 2 场。
- 机密商店 6 格有放回，允许重复。
- 战术决策按官方 weights/kinds 独立有放回；R11 仅 ally 卡。
- 教鞭个人三选一、悬赏归属与 team 卡均执行。

## 5. 验证

```text
pytest: 303 passed
ruff check: All checks passed
ruff format --check: 156 files already formatted
mypy (simulator/data/meta): Success
```

全流程（seed=1）：

```text
真实生命 28：rounds_played=12 life_remaining=0
压力生命 999：rounds_played=14 life_remaining=948
```

压力生命基线由 951 变为 948，原因是穿透/暴击/护盾/元素等机制现在真实参与伤害与治疗。

## 6. 仍为长尾

- blower/mire/coldWind 持续地形效果与 turret 攻击。
- 特殊策略指令的实际战斗效果（费用/次数/冷却/目标校验已完成）。
- DATA-01 blackboard 长尾与 DATA-02 特殊敌人技能记录。
- 精确攻击动画/前摇/弹道视觉时序。
