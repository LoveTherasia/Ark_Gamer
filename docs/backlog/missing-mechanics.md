# 未实现机制清单

> 本文件由 `python scripts/backlog.py render` 从
> `docs/backlog/missing-mechanics.json` 生成；请改 JSON，不要手改本文件。

- 数据版本：`act3autochess@V3_1`
- 任务总数：69
- 状态：missing 33，partial 22，blocked 1，done 13
- 优先级：P0 24，P1 24，P2 17，P3 4

## 使用方式

```powershell
python scripts/backlog.py next --priority P0
python scripts/backlog.py list --priority P0 --status missing
python scripts/backlog.py stats
python scripts/backlog.py validate
python scripts/backlog.py render
```

逐项实现时：先确认依赖已完成，再修改 JSON 的 `status`，补充代码/测试，
最后重新 `render`。状态含义：

| 状态 | 含义 |
|---|---|
| `missing` | 还没有执行路径 |
| `partial` | 有部分执行路径，但语义不完整 |
| `blocked` | 依赖未完成或外部条件未满足 |
| `done` | 已实现并有验收测试 |

## 全量键级附录

- [`effect-keys-act3.csv`](effect-keys-act3.csv)：当前规程 `partial` / `unsupported` 的全部 blackboard 键（1012 行）。
- [`enemy-skill-records-act3.csv`](enemy-skill-records-act3.csv)：当前规程仍不可执行的敌人技能记录（96 行）。
- 重新生成：`python scripts/report_backlog.py`

## 已具备的能力（不在缺失清单内）

- 真实数据版本检测与默认选择（act3autochess@V3_1，兼容 act2autochess@V2_2）
- 官方 activity_table 更新检查（data versions / data check-update）
- 敌人基础属性与回合 enemyScale 计算
- 真实 wave 模板读取、静态路线展开、基础多路径场景
- phys / arts / true 三类基础伤害与漏怪、生命扣除
- 漏怪生命损失按回合封顶 10 点
- 数值型天赋/装备/盟约/策略属性效果
- 单个选中技能的 SP、持续时间、攻击倍率、攻击间隔、多目标、伤害类型
- stun / freeze / sleep / fear 四种控制状态的简化执行
- 敌人通用技能：按 spCost/cooldown 触发倍率、连击、治疗、四种状态、简单子敌人召唤
- 真实 observation → 场景映射（不含经济/商店模拟）
- 版本化知识库导入（当前规程 2113 实体 / 2580 关系）

## P0（24 项）

- [x] **SIM-01 — 固定 30Hz 时间步与帧顺序**
  - 状态：`done` · 优先级：`P0` · 规模：`XL` · 领域：`sim`
  - 依赖：无
  - 上游依据：SIM.md §1、§4；server/sim/constants.js TICK
  - 当前状态：主循环按上游顺序执行：定时器/生成 → DP → buff/回复 → 敌人攻击/移动/阻挡 → 敌人格索引 → 干员技能/攻击 → rates → 敌方投射物 → 自动再部署 → Boss 同步 → tick hook → release hook → time += 1/30 → 结束判定。攻击间隔、前摇、投射物命中、生成、DP、token 再部署和 release 均有帧级测试。
  - 验收：
    - [ ] 默认战斗步长为 1/30 游戏秒，可配置但测试固定 30Hz
    - [ ] 攻击间隔 1.2s 得到 36 tick，1.25s 得到 38 tick，攻击不早/不晚一帧
    - [ ] 同一场景重复运行结果逐字段一致
    - [ ] 存在帧顺序测试覆盖 spawn → buff → enemy → ally → projectile → end

- [x] **SIM-02 — 通用 Hook Bus 与事件优先级**
  - 状态：`done` · 优先级：`P0` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-01`
  - 上游依据：SIM.md §5、§6；design/engine.md §5.4
  - 当前状态：HookBus 已实现优先级/owner/unsubscribe/cancel；引擎已发出 spawn/deploy/tick/before_attack/after_attack/before_damage/damaged/kill/operator_down/leak/skill_start/skill_end，并有修改伤害与取消攻击的测试。
  - 验收：
    - [ ] 支持 beforeAttack / onAttack / onDamaged / onKill / onDeploy / tick / skillStart / skillEnd 等 hook
    - [ ] hook 支持优先级、注册顺序、重入与取消/修改事件的语义
    - [ ] 存在至少一个 kit 风格的自定义 hook 测试
    - [ ] 未注册 hook 时结果与当前基线一致（除时间步变化）

- [x] **SIM-03 — SPFA 寻路、障碍与重寻路**
  - 状态：`done` · 优先级：`P0` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-04`
  - 上游依据：SIM.md §1.2；research 08 §3.4；server/sim/grid.js
  - 当前状态：BattleGrid 优先读取官方 groundPaths/groundPathsWithDevices（保留官方斜向平滑点），fallback 为 4 方向寻路；位移后在静态 terrain 上从当前身体位置回路径。已对 m01–m05 五张地图锁定官方路径，并对 m01–m03 验证 fallback 的四方向与可通行性。障碍变化、官方路线平滑重算、恐惧/诱导回路径不在本轮范围，分别由 SIM-05 / SIM-29 跟踪。
  - 验收：
    - [ ] 官方 groundPaths / groundPathsWithDevices 优先于 fallback
    - [ ] fallback 为 4 方向、只走可通行格、端点正确
    - [ ] 位移后按当前身体位置在静态地形上重寻路
    - [ ] 至少 3 张地图的官方路径与 fallback golden test

- [ ] **SIM-04 — 地形格属性、高台/低地与部署合法性**
  - 状态：`partial` · 优先级：`P0` · 规模：`L` · 领域：`sim`
  - 依赖：无
  - 上游依据：DATA.md stages.json；SIM.md §1.2、§2；geometry-time.md
  - 当前状态：已解析 stages.json 的 tile/height/buildable/passable，并提供 deployable/passable 查询；部署合法性尚未接入所有入口，地形效果未执行。
  - 验收：
    - [ ] 读取 tileKey/height/buildable/passable/groundPassable/flyPassable/special
    - [ ] 地面/飞行单位按 passable 移动，近战/远程按 buildable 部署
    - [ ] 深水区、烟雾、沼泽、感染格至少被识别并进入场景
    - [ ] 部署非法格返回明确错误，而不是静默接受

- [ ] **SIM-06 — 碰撞半径阻挡、阻挡重量、空中阻挡与释放**
  - 状态：`partial` · 优先级：`P0` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-01`, `SIM-03`
  - 上游依据：SIM.md §1.2；PRTS 阻挡半径/阻挡机制
  - 当前状态：已实现地面 0.7071 / 空中 0.8944 碰撞半径、真实 blockWeight（敌人 blockCnt）按重量扣减、空中阻挡、unblockable/睡眠/恐惧/浮空释放；眩晕/冻结/失衡不再释放阻挡，阻挡者睡眠/恐惧/浮空才放行，阻挡者死亡时释放。已解析 massLevel/staticBody，并用于攻城手索敌、推拉位移和 noDisplace/浮空位移免疫。仍缺 blockRadiusScale 倍率、碰撞边界贴合和部分特殊不可阻挡数据。
  - 验收：
    - [ ] 地面阻挡半径 0.7071，空中 0.8944 × 倍率
    - [ ] blockWeight 与 blockCnt 正确扣减
    - [ ] unblockable / sleep / fear / levitate 会释放阻挡，stun / freeze 不释放
    - [ ] 阻挡者死亡/撤退/睡眠时能接管或放行
    - [ ] 存在阻挡边界和释放测试

- [ ] **SIM-07 — 完整索敌：阻挡优先、taunt、部署顺序、特殊优先级**
  - 状态：`partial` · 优先级：`P0` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-06`
  - 上游依据：SIM.md §1.2、§3；targeting.js
  - 当前状态：已加入阻挡者优先、taunt/aggro_seq 目标排序与攻城手 heaviest（按真实 massLevel）优先级；敌人远程目标按 taunt/最近选择，仍缺完整特殊优先级和空中/隐匿规则。
  - 验收：
    - [ ] 阻挡者优先，其次 taunt / 仇恨 / 最后部署
    - [ ] 支持 fly/ground、blocked、lowDef、heaviest、elite 等优先级
    - [ ] 敌人远程攻击按碰撞半径选择目标
    - [ ] 存在多目标优先级 golden test

- [ ] **SIM-09 — 四类伤害：phys / arts / true / elemental**
  - 状态：`partial` · 优先级：`P0` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-01`
  - 上游依据：SIM.md §4；attack.js
  - 当前状态：已加入 elemental 伤害与 element_res；phys/arts/true/elemental 四类进入 damage_by_type，仍缺无来源/限伤/生命流失入口。
  - 验收：
    - [ ] elemental 伤害使用元素抗性而不是 DEF/RES
    - [ ] 四类伤害分别记录 damage_by_type
    - [ ] 无来源伤害、生命流失、限伤有独立入口
    - [ ] 伤害管线有单元测试

- [ ] **SIM-13 — 完整状态目录（cold/slow/bind/silence/disarm/stealth/levitate/...）**
  - 状态：`partial` · 优先级：`P0` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-02`
  - 上游依据：SIM.md §3 状态表
  - 当前状态：已支持 stun/freeze/sleep/fear/disarm，以及 sluggish/slow、cold、levitate、silence、bind 的基础状态；stealth/camouflage/resist/taunt/groundbind/attract/weaken/fragile/palsy/tremble 仍未完整接入。
  - 验收：
    - [ ] 支持 cold、slow、sluggish、bind、silence、disarm、stealth、camou、invulnerable、levitate、groundbind、attract、resist、taunt、weaken、fragile、palsy、tremble
    - [ ] 每种状态有最小行为测试
    - [ ] 状态事件写入 applied_effects / BattleResult
    - [ ] 状态免疫与持续时间规则可配置

- [ ] **SIM-16 — 技能 SP 运行时：time/attack/hurt、阻回、充能**
  - 状态：`partial` · 优先级：`P0` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-01`, `SIM-02`
  - 上游依据：SIM.md §7.1；skills.js
  - 当前状态：支持 time/attack/hurt SP、阻回基础、maxChargeTime 充能；ON_DEPLOY 已执行。仍缺完整充能/SP 边界与更多 SP 规则。
  - 验收：
    - [ ] 三种 SP 类型按官方规则回复
    - [ ] 技能激活期间/阻回时不获得 SP
    - [ ] 充能次数、SP 到 cost 后重启、charges 上限
    - [ ] 攻击型 SP 的 N+1 次攻击规则

- [ ] **SIM-17 — 技能种类：duration/ammo/instant/charges/passive/toggle**
  - 状态：`partial` · 优先级：`P0` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-16`
  - 上游依据：SIM.md §7.1
  - 当前状态：duration/ammo/instant/passive/toggle 已按 runtime_kind 执行；maxChargeTime 充能沿用 instant，ammo 耗尽结束技能；charges 的充能次数边界与弹药回复仍缺。
  - 验收：
    - [ ] 六种技能种类均可创建和结束
    - [ ] ammo 消耗/补充、passive 常驻、toggle 开关
    - [ ] instant 的下次攻击覆盖与充能
    - [ ] 技能结束回调在 mods 仍生效时执行

- [ ] **SIM-18 — 技能触发规则与技能范围**
  - 状态：`partial` · 优先级：`P0` · 规模：`XL` · 领域：`sim`
  - 依赖：`SIM-17`, `SIM-07`
  - 上游依据：SIM.md §7.1；data 的 trigger.rule
  - 当前状态：已读取 trigger/rangeGrid，并在技能激活时使用 skill.range_grid；DEFAULT/SKILL_RANGE/TAKE_DAMAGE/SP_FULL/SEARCH 等触发规则仍未完整执行。
  - 验收：
    - [ ] 至少实现 DEFAULT、SKILL_RANGE、TAKE_DAMAGE、SP_FULL、SEARCH
    - [ ] 技能范围 grid 与永久 rangeExtend
    - [ ] 治疗技能/友方目标触发
    - [ ] 自动操作 3 秒冷却与初始部署冷却

- [ ] **SIM-20 — 子职业行为表**
  - 状态：`partial` · 优先级：`P0` · 规模：`XL` · 领域：`sim`
  - 依赖：`SIM-07`, `SIM-09`
  - 上游依据：SIM.md §8；server/sim/professions.js
  - 当前状态：professions.py 已覆盖 act3 v3_1 全部 62 个 subProfession：对空/仅地面、目标优先级、溅射/范围 AOE、攻击所有阻挡、多段、法术伤害、停顿、削弱、武者/收割者自愈、闪避、领主远程衰减、教官未阻挡增伤、通常不攻击、阵法术师未攻击防御/法抗、解放者攻击力 ramp/阻挡 0、散射手前方增伤、驭械术师 ramp、链术师弹射、秘术师储能、猎手弹药、飞行器阻挡飞行、傀儡师替身、咒愈师伤害转治疗、治疗攻击、吟游者范围回复、禁疗判定。仍缺召唤/装置/弹道/推拉/行医元素回复/模块 override 等长尾。
  - 验收：
    - [ ] 当前卡池每个 subProfessionId 都能解析到行为
    - [ ] 先覆盖高频 15 个分支并通过 golden test
    - [ ] 未知分支有明确 fallback 和警告
    - [ ] 分支行为不依赖硬编码干员 id

- [ ] **SIM-21 — 干员 Kit 注册与 270 个专属行为**
  - 状态：`partial` · 优先级：`P0` · 规模：`XL` · 领域：`sim`
  - 依赖：`SIM-20`, `SIM-02`
  - 上游依据：content/kits/README.md；270 个 kit 文件
  - 当前状态：kits.py 以 charId 注册 act3 v3_1 的 141 / 143 个干员（明确排除酒神 char_1042_phatm2 与可露希尔 char_4228_closur）。已执行：技能结束/击杀治疗、双击/多段、暴击、物理闪避与反击、守护姿态、即时 AoE+减防、沉默/束缚/减速/寒冷/停顿、护盾、中毒 DoT、受击反击、自身晕眩、minHp；友方攻击/防御/攻速/法抗/庇护/生命回复/技力回复光环，光环按子职业/charId/最低生命过滤；生命比例换攻速、生命阈值减伤、低生命目标增伤、溅射集群增伤、定时/击杀攻速层数、阻挡敌人法术脆弱、技能开始首次目标伤害与状态、治疗附加护盾、技能伤害类型切换、攻击自愈、开启即时治疗/自损、浮游单元附伤、停滞目标额外倍率。Token/整备区、地雷/残影、Token 光环与统计仍在 SIM-22。已支持固定区域（位置、半径、脉冲伤害/治疗/状态）和完整重量/推拉位移（真实 massLevel/staticBody、攻城手最重优先、温蒂/野鬃/歌蕾蒂娅/山/圣聆初雪/寒檀；2D 身体位置、terrain 撞墙/撞人、失衡、撞墙眩晕、位移伤害、方向角修正、拉拽停止半径、位移后路径重算、温蒂 S3 移动创伤、noDisplace/浮空位移免疫）；尚未执行：传送/路径改写（明确不实现）、DP 经济、元素 gauge/爆发/治疗、移动/扩散/地块型 zone、狼群/战车/重构体/流形等复杂 Token、延迟爆炸/炮弹/回环、蓄力/二段形态、同名最强结算。每个 Kit.notes 列出该干员剩余缺口。
  - 验收：
    - [ ] 支持 baseId / 精确 chessId / charId 查找和 generic fallback
    - [ ] 先迁移当前卡池的 6 星/精锐 kit
    - [ ] 每个 kit 至少有技能/天赋 smoke test
    - [ ] 版本数据按 charId 选择 kit
    - [ ] 明确排除的干员不出现在注册表
    - [ ] 未实现的特殊机制写入 Kit.notes 与 backlog

- [x] **SIM-23 — 敌人远程攻击与 rangeRadius**
  - 状态：`done` · 优先级：`P0` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-07`, `SIM-09`
  - 上游依据：SIM.md §1.2 enemy attacks；DATA.md rangeRadius/applyWay
  - 当前状态：rangeRadius > 0 的敌人按 rangeRadius + 0.25 干员碰撞半径索敌；MELEE 敌人只攻击阻挡者；敌方目标顺序为阻挡者 → taunt → aggro_seq（最后部署）。远程停步攻击、前摇延迟和目标优先级均有测试。
  - 验收：
    - [ ] rangeRadius > 0 的敌人攻击范围内干员（碰撞半径）
    - [ ] MELEE 敌人仍只打阻挡者
    - [ ] 敌方目标顺序：阻挡 → taunt → 最后部署
    - [ ] 远程敌人有单元测试

- [ ] **SIM-24 — 敌人攻击前摇、攻击 clip、持续施法**
  - 状态：`partial` · 优先级：`P0` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-23`, `SIM-01`
  - 上游依据：SIM.md §1.2 attackWindup / attackAnim / channel
  - 当前状态：attackAnim.hit 已作为 attack_windup 在命中帧结算；眩晕/冻结/睡眠/恐惧/浮空/失衡/缴械或目标丢失会取消未命中的挥砍，状态结束后重新从前摇开始；channel 与暂停行走仍未接入。
  - 验收：
    - [ ] 按 attackAnim.hit 在攻击帧结算
    - [ ] 眩晕/冻结/睡眠/缴械/失去目标会中断未命中的挥砍
    - [ ] channel 期间不移动，结束/被打断后恢复路线
    - [ ] 前摇时序有测试

- [x] **GEN-01 — Match seed → 敌人生成 RNG**
  - 状态：`done` · 优先级：`P0` · 规模：`M` · 领域：`gen`
  - 依赖：无
  - 上游依据：Match.js；waves.js setupMatchWaves；rng.js deriveSeed/mulberry32
  - 当前状态：Python 已实现 derive_seed、mulberry32 Rng、seed_from_battle_id，并有 JS 浮点/状态对拍测试。
  - 验收：
    - [ ] Python 实现 deriveSeed 与 mulberry32
    - [ ] same seed → same setup RNG 状态序列
    - [ ] 能从 battleId 前缀恢复 seed
    - [ ] seed/stream 单元测试

- [x] **GEN-02 — 关卡、特训类型、Boss 抽取**
  - 状态：`done` · 优先级：`P0` · 规模：`M` · 领域：`gen`
  - 依赖：`GEN-01`
  - 上游依据：waves.js setupMatchWaves；factions.json generation
  - 当前状态：setup_match_waves 已实现 stage/factions/boss/hiddenBoss 加权抽取，act2/act3 与 JS 对拍一致。
  - 验收：
    - [ ] stage weight 加权
    - [ ] involveRandom 类型 shuffle 取 specialEnemyNum
    - [ ] bossWeights/hiddenBossWeights
    - [ ] 与 JS 输出对拍

- [x] **GEN-03 — 15 回合类型表与 pickRoundEntry**
  - 状态：`done` · 优先级：`P0` · 规模：`M` · 领域：`gen`
  - 依赖：`GEN-02`
  - 上游依据：waves.js makeTypeSchedule / pickRoundEntry
  - 当前状态：make_type_schedule/pick_round_entry 已实现；act2 3×3、act3 单人 2×4、8 类型与 15 回合 picks 均与 JS 一致。
  - 验收：
    - [ ] act2 3 类 ×3 槽；act3 单人 2 类 ×4 槽
    - [ ] 每回合 type 可复现
    - [ ] mode inactiveEnemyKeys 过滤
    - [ ] 与 JS 15 回合 picks 对拍

- [x] **GEN-04 — 模板占位符替换、数量与时间窗**
  - 状态：`done` · 优先级：`P0` · 规模：`L` · 领域：`gen`
  - 依赖：`GEN-03`
  - 上游依据：waves.js templateSpawns / replacedCount
  - 当前状态：template_spawns/replaced_count 已实现；占位符替换、飞行过滤、数量/时间窗与 JS 15 回合对拍一致。
  - 验收：
    - [ ] N/E/S/NF/EF/SF 替换
    - [ ] isFly 不匹配直接跳过
    - [ ] replacedCount float32/banker rounding
    - [ ] timing 重算并保持窗口

- [ ] **DATA-01 — 剩余 blackboard 键（1012 个 partial/unsupported）**
  - 状态：`partial` · 优先级：`P0` · 规模：`XL` · 领域：`data`
  - 依赖：无
  - 上游依据：effect-coverage-act3.json；DATA.md
  - 当前状态：supported 297 键/2383 条；partial 156 键/853 条；unsupported 856 键/2281 条。
  - 验收：
    - [ ] 按领域分批清零/降级为 partial
    - [ ] 每个批次更新 coverage 报告
    - [ ] 不得静默忽略 unsupported
    - [ ] CI 有覆盖率阈值

- [ ] **DATA-02 — 剩余敌人技能记录（96 条）**
  - 状态：`partial` · 优先级：`P0` · 规模：`L` · 领域：`data`
  - 依赖：`SIM-23`, `SIM-24`, `SIM-26`, `SIM-27`, `SIM-28`
  - 上游依据：enemy-effects-act3.json；content/enemies/*.js
  - 当前状态：189 条技能记录，93 可执行，96 不可执行。
  - 验收：
    - [ ] 逐条从 enemy-skill-records-act3.csv 清零
    - [ ] 每条有可执行/明确不适用标记
    - [ ] 敌人 AI 测试
    - [ ] 报告自动更新

- [x] **TEST-01 — 与上游 JS sim 的战斗 golden 对拍**
  - 状态：`done` · 优先级：`P0` · 规模：`M` · 领域：`test`
  - 依赖：`SIM-33`
  - 上游依据：test/golden/*.json；SIM.md §10
  - 当前状态：新增 tests/fixtures/upstream_battle_basic.json + test_upstream_battle_golden.py：5 个固定场景（1/2/3 敌人、无干员漏怪、单干员清场）的 killed/leaked/damage 与上游 JS makeBattle(content:'none') 逐项一致。
  - 验收：
    - [ ] 至少 5 个固定场景
    - [ ] Python/JS 击杀/漏怪/伤害逐字段对拍
    - [ ] 差异有白名单/说明
    - [ ] CI 可运行

- [x] **TEST-02 — 30Hz 确定性/帧时序测试**
  - 状态：`done` · 优先级：`P0` · 规模：`M` · 领域：`test`
  - 依赖：`SIM-01`
  - 上游依据：SIM.md §1、§4
  - 当前状态：新增 timing.py（30Hz、ceil 帧对齐）与 test_timing.py：1.2s=36 tick、1.25s=38 tick、攻击时刻/技能结束按帧对齐、同 seed 重复一致。
  - 验收：
    - [ ] 攻击间隔边界测试
    - [ ] 状态持续时间边界测试
    - [ ] 同 seed 重复运行一致
    - [ ] 帧数断言

- [x] **TEST-03 — 出怪生成器对拍测试**
  - 状态：`done` · 优先级：`P0` · 规模：`M` · 领域：`test`
  - 依赖：`GEN-04`
  - 上游依据：test/match/waves-crosscheck.test.js
  - 当前状态：tests/fixtures/upstream_act3_seed1.json 与 upstream_act2_seed42.json；Python 对拍全部 setup/picks/spawns。
  - 验收：
    - [ ] same seed same stage/factions/type schedule/picks
    - [ ] 占位符替换/数量/时间对拍
    - [ ] act2/act3 两套规则
    - [ ] 至少 20 seeds

## P1（24 项）

- [ ] **SIM-05 — 地图装置：箱子、平台、传送门、源石流装置**
  - 状态：`missing` · 优先级：`P1` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-03`, `SIM-04`
  - 上游依据：SIM.md §1.2；DATA.md stages.json devices；content/devices.js
  - 当前状态：没有装置实体；waves/stages 的 devices 未进入场景。
  - 验收：
    - [ ] 箱子可阻挡、可被破坏、破坏后重寻路
    - [ ] 平台/土堆影响部署高度与阻挡
    - [ ] 传送门处理 disappear → wait → appear / 3 秒隐藏
    - [ ] 至少一个装置地图的端到端测试

- [ ] **SIM-08 — 空中/地面、隐匿、迷彩、无敌、沉睡、不可选中**
  - 状态：`missing` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-07`, `SIM-13`
  - 上游依据：SIM.md §2、§3；targeting.js areaSelectable / canTargetEnemy
  - 当前状态：只有 SimEnemy.flying 字段，移动阶段直接跳过飞行敌人；没有隐匿/迷彩/无敌/不可选中。
  - 验收：
    - [ ] FLY / 近地悬浮 / 浮空 / 缚地正确影响可选中和阻挡
    - [ ] stealth 只在被阻挡时被该阻挡者选中；camou 只挡普通攻击
    - [ ] invulnerable / untargetable / sleep 目标不被普通选择
    - [ ] AOE 与直接选中遵守不同可选性规则

- [ ] **SIM-10 — DEF/RES 穿透、暴击、闪避、格挡**
  - 状态：`missing` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-09`, `SIM-14`
  - 上游依据：SIM.md §2、§3、§4
  - 当前状态：没有固定/百分比穿透、暴击、闪避、格挡。
  - 验收：
    - [ ] defIgnoreFlat/Pct、resIgnoreFlat/Pct 按官方顺序结算
    - [ ] dodgePhys/dodgeArts、block 概率与不可取消标志
    - [ ] 暴击/伤害倍率与目标减伤正确相乘
    - [ ] 存在公式级测试

- [ ] **SIM-11 — 护盾、屏障与伤判链**
  - 状态：`missing` · 优先级：`P1` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-09`
  - 上游依据：SIM.md §3；attack/effects.js injuryEffects
  - 当前状态：没有 shield / shieldHits / shieldType，也没有 injury/observeInjury 伤判顺序。
  - 验收：
    - [ ] 支持全类型/指定类型护盾、按最旧优先消耗
    - [ ] 支持伤害减免、dodge/block、keepEmptyShield
    - [ ] 伤判钩子按优先级与获取顺序执行
    - [ ] 护盾和伤判均有测试

- [ ] **SIM-12 — 治疗、禁疗、孤立与治疗选择**
  - 状态：`missing` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-09`
  - 上游依据：SIM.md §4；professions.js 医疗分支
  - 当前状态：没有治疗入口；干员/敌人不会治疗，也没有 noHeal / healFree / isolated。
  - 验收：
    - [ ] 支持普通/再生/恢复三类治疗入口
    - [ ] 医师/群愈师/链愈师/行医的基本选择规则
    - [ ] noHeal / healFree / isolated 生效
    - [ ] 治疗统计进入 BattleResult

- [ ] **SIM-14 — 状态叠加、刷新、免疫与抵抗**
  - 状态：`missing` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-13`
  - 上游依据：SIM.md §3；statuses 同名取最高/刷新规则
  - 当前状态：状态只是 until 时间戳，后一次覆盖前一次；没有 strongest/refresh/stack/independent。
  - 验收：
    - [ ] 支持 replace/extend/stack/independent/keep
    - [ ] 同名 strongest 效果等待强效果结束再恢复
    - [ ] 状态免疫与 resist 按官方规则结算
    - [ ] 存在叠加/恢复顺序测试

- [ ] **SIM-15 — 元素损伤 gauge、爆发与元素治疗**
  - 状态：`missing` · 优先级：`P1` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-13`, `SIM-09`
  - 上游依据：SIM.md §3 元素段；attack/element.js
  - 当前状态：没有元素 gauge；ep_damage_ratio / ep_damage_scale / ep_heal_ratio 只记录不执行。
  - 验收：
    - [ ] burn/neural/apoptosis/erosion/necrosis 五个 gauge
    - [ ] 损伤抵抗、元素抗性、元素脆弱分别生效
    - [ ] 爆发效果、爆发冷却、全 gauge 清零
    - [ ] 元素治疗 reduceElement 生效

- [ ] **SIM-19 — 技能结束/手动关闭/阻回与操作冷却**
  - 状态：`missing` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-17`
  - 上游依据：SIM.md §7.1 end()/op cooling
  - 当前状态：技能到期只是时间戳失效，没有 onEnd、手动关闭、阻回或 3 秒操作冷却。
  - 验收：
    - [ ] onEnd 在技能 mods/range 仍生效时运行
    - [ ] 手动关闭、toggle 关闭、死亡结束
    - [ ] 技能结束后的冷却与阻回
    - [ ] 存在技能结束顺序测试

- [ ] **SIM-22 — 干员 Token/召唤物系统**
  - 状态：`partial` · 优先级：`P1` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-13`, `SIM-21`
  - 上游依据：SIM.md §2、§7；DATA.md tokens.json；content/tokens.js
  - 当前状态：已支持技能生成与整备区召唤物：对应干员部署后 placeable token 进入整备区，由 SimScenario.summon_placements 表示玩家部署；未部署时不生成单位。W/温蒂的召唤物也走整备区，不随技能自动生成。真实 tokens.json 属性、攻击/阻挡/被治疗、到期移除、刷新、deploy_limit 上限、主人死亡联动移除、respawnTime 自动再部署；触发 skill_start/skill_end/attack/placement/battle_start。token 自身 atk_scale/stun/max_target、闪避、taunt、生命流失、落地护盾与落地震眩/伤害、地雷/残影爆炸、光环（攻击/防御/减伤/技力）与友方护盾已执行；SimulationResult.token_stats 记录 token 独立击杀/伤害/治疗。复杂 token：狼群层数/阻挡/额外攻击/致命掉层、流形复制最近友方 90% 属性、废品战车死亡残骸、重构体生命流失、海嗣 25 秒倒计时与不可选中、healFree 禁疗、device 不攻击；流形分裂/偷取、残骸四格铺开、DP 费用仍为长尾。黑键 S2 为技能生成；整备区示例：夜莺/白铁/浊心斯卡蒂/伺夜/缪尔赛思/涤火杰西卡/机械师/W/温蒂。酒神/可露希尔等非当前卫戍协议重点干员暂不接入；不实现手动召回/整备区 UI。干员 lost warning 保留为诊断，不参与训练。
  - 验收：
    - [ ] token 作为独立单位生成，拥有属性/技能/天赋
    - [ ] 支持部署限制、持有上限、召回/死亡/再部署
    - [ ] 召唤师/战术家/工匠/陷阱师至少各一个示例
    - [ ] token 结果计入击杀/治疗/伤害统计

- [ ] **SIM-25 — 敌人技能调度：占用攻击间隔、优先级、冷却**
  - 状态：`partial` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-24`
  - 上游依据：SIM.md §1.2 attackTurnSkill；content/enemies.js
  - 当前状态：敌人技能按 spCost/cooldown 简单触发，可能与普通攻击分离；没有攻击槽位/优先级。
  - 验收：
    - [ ] 攻击型技能占用一次攻击槽位
    - [ ] 多个就绪技能按数据优先级选择
    - [ ] 技能冷却从技能结束开始计时
    - [ ] 普通攻击与技能互斥规则有测试

- [ ] **SIM-26 — 敌人转阶段、重生、复活、形态切换**
  - 状态：`missing` · 优先级：`P1` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-13`
  - 上游依据：SIM.md §1.2 reborn/statue/husk；content/enemies/archetypes.js
  - 当前状态：敌人血量归零即死亡；没有重生、转阶段、复活、形态。
  - 验收：
    - [ ] 支持 reborn/statue/husk 三类形态切换
    - [ ] 重生清空有效 buff、重置技能冷却
    - [ ] 不死/无敌/不可阻挡窗口
    - [ ] 阶段切换事件进入 BattleResult

- [ ] **SIM-27 — 敌人死亡分裂、死亡爆炸、死亡召唤**
  - 状态：`missing` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-13`, `SIM-22`
  - 上游依据：SIM.md §1.2 deathrattle / DeadSpawn；content/enemies/archetypes.js
  - 当前状态：击杀只记录事件，不生成子敌人/爆炸/区域。
  - 验收：
    - [ ] deathrattle 按 cnt/位置/延迟生成
    - [ ] 死亡爆炸伤害和元素效果
    - [ ] 死亡召唤不进入 total，但计入击杀/漏怪规则
    - [ ] 至少 3 个敌人示例测试

- [ ] **SIM-28 — 敌人光环、伤害区域、污染/毒雾**
  - 状态：`missing` · 优先级：`P1` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-13`, `SIM-09`
  - 上游依据：SIM.md §1.2 zones/auras；content/enemies/helpers.js
  - 当前状态：没有光环或区域伤害。
  - 验收：
    - [ ] 区域每秒/每 0.5 秒 tick，去重规则正确
    - [ ] 毒雾/污染区/燃烧区可对空/对隐匿的差异
    - [ ] 区域伤害进入护盾/受击 SP/统计
    - [ ] 区域选择遵守 SIM-08

- [ ] **SIM-29 — 恐惧/诱导移动、隐匿恢复、自缚/传送**
  - 状态：`partial` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-13`, `SIM-03`
  - 上游依据：SIM.md §1.2 fear/attract/stealth restore
  - 当前状态：fear 只停止行动；没有逃跑路径/诱导移动；隐匿不存在。
  - 验收：
    - [ ] 恐惧逃离路线与可达地块选择
    - [ ] 诱导移动到目标点并可被打断
    - [ ] 隐匿在被阻挡结束后按 3 秒/自身配置恢复
    - [ ] 传送/消失/出现路线

- [ ] **SIM-31 — 弹道、AOE、链式、回环、溅射**
  - 状态：`partial` · 优先级：`P1` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-09`, `SIM-07`
  - 上游依据：SIM.md §1.2、§8 projectiles/splash/chain/boomerang
  - 当前状态：敌人远程普通攻击已生成 homing 投射物，在 projectile 阶段按 10 格/秒飞行并在命中时结算；目标死亡/离场会消散。干员投射物、弹种速度、AOE/链式/回环仍未实现。
  - 验收：
    - [ ] 箭/弹/炸弹/无人机等投射物速度
    - [ ] AOE 溅射/链式跳跃/回环返回
    - [ ] 飞行中目标死亡/位移处理
    - [ ] 至少 3 种弹道测试

- [ ] **SIM-32 — DP、部署费、撤退与再部署**
  - 状态：`partial` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-01`
  - 上游依据：META.md §1；SIM.md §1 部署
  - 当前状态：已从 waves.json 读取 dp.init/perSec/max，并在每帧 DP 阶段累积、封顶，结果输出 dp_final；仍没有部署费消耗、撤退返还与自动再部署。
  - 验收：
    - [ ] DP 初始/每秒/上限
    - [ ] 部署费、撤退返还、再部署倍率
    - [ ] 部署序列/aggroSeq
    - [ ] DP 不足时动作失败

- [ ] **SIM-33 — 战斗结果：每单位统计、事件流、Boss 伤害**
  - 状态：`partial` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-01`
  - 上游依据：SIM.md §1.3 BattleResult
  - 当前状态：只有击杀/漏怪/伤害类型/存活数/applied_effects。
  - 验收：
    - [ ] 每单位伤害/击杀/治疗/承伤/攻击次数
    - [ ] 漏怪来源、Boss 伤害、层数、金币
    - [ ] 事件流和快照
    - [ ] 与真实 battle.lastResult 字段对齐

- [ ] **GEN-05 — 悬赏敌人插入与 timing**
  - 状态：`missing` · 优先级：`P1` · 规模：`M` · 领域：`gen`
  - 依赖：`GEN-04`
  - 上游依据：waves.js bountySpawns/withBounties
  - 当前状态：没有悬赏敌人。
  - 验收：
    - [ ] bounty 插入首个 lrsldr/yokai action
    - [ ] 按 floor((i+1)*len/(n+1)) 插入
    - [ ] 整段 action 时间窗重排
    - [ ] 悬赏金币/归属

- [x] **GEN-06 — 规程版本生成差异（8 类型/单人 2×4/93 entries）**
  - 状态：`done` · 优先级：`P1` · 规模：`S` · 领域：`gen`
  - 依赖：`GEN-03`, `GEN-04`
  - 上游依据：factions.json generation act3；waves.js specialEnemyNumSingle/countSingle
  - 当前状态：act3 CRITIC/REBORN、specialEnemyNumSingle=2、countSingle=4 已通过 seed=1 全 15 回合对拍。
  - 验收：
    - [ ] CRITIC/REBORN 类型
    - [ ] specialEnemyNumSingle=2
    - [ ] countSingle=4
    - [ ] act3 93 entries 对拍

- [ ] **META-01 — Match 状态机与计时器**
  - 状态：`missing` · 优先级：`P1` · 规模：`XL` · 领域：`meta`
  - 依赖：无
  - 上游依据：META.md §1；design/match.md §6.1
  - 当前状态：Python 无 Match；只有真实服务器 adapter。
  - 验收：
    - [ ] INFO_CHECK/BAND_DRAFT/BATTLE_CHECK/ROUND_START/SP_DRAFT/PREP/COMBAT/SETTLE/RESULT
    - [ ] 计时器/暂停/单人无限时
    - [ ] 状态转换测试
    - [ ] 与真实 m.public 字段对齐

- [ ] **META-02 — 策略 BAND_DRAFT 与 61 条策略指令**
  - 状态：`missing` · 优先级：`P1` · 规模：`L` · 领域：`meta`
  - 依赖：`META-01`
  - 上游依据：META.md §1.1；bandCommands.js
  - 当前状态：Python 内没有策略 draft/指令；真实服务器可代为执行。
  - 验收：
    - [ ] 随机顺序、每回合选择、超时默认
    - [ ] 策略技能解锁/费用/次数/冷却
    - [ ] 74 条 skill row 数据读取
    - [ ] 策略指令目标校验

- [ ] **META-03 — 机变 SP_DRAFT**
  - 状态：`partial` · 优先级：`P1` · 规模：`M` · 领域：`meta`
  - 依赖：`META-01`
  - 上游依据：META.md §1.2；choices.js
  - 当前状态：sandbox_train 已补 g.choice，但 Python 没有机变卡模型/效果执行。
  - 验收：
    - [ ] families 加权、6/3 张卡
    - [ ] 驰援/盟誓仅在 bond live 时出现
    - [ ] 卡片效果执行
    - [ ] 超时随机

- [ ] **META-04 — 悬赏决策/机密商店/战术决策**
  - 状态：`missing` · 优先级：`P1` · 规模：`L` · 领域：`meta`
  - 依赖：`META-01`
  - 上游依据：META.md §1.2；choices.js
  - 当前状态：没有 draft 卡池与卡片效果。
  - 验收：
    - [ ] R3/R9/R11 官方卡表
    - [ ] 多轮悬赏 2 场
    - [ ] 机密商店重复卡
    - [ ] draft 选择/奖励

- [ ] **TEST-04 — 覆盖回归阈值与 unsupported 防增长**
  - 状态：`missing` · 优先级：`P1` · 规模：`S` · 领域：`test`
  - 依赖：`DATA-01`, `DATA-02`
  - 上游依据：effect-coverage 报告
  - 当前状态：报告可生成，但 CI 不阻止 unsupported 增长。
  - 验收：
    - [ ] CI 读取 coverage JSON
    - [ ] unsupported 键/记录数不得增加
    - [ ] 新增效果必须更新报告
    - [ ] 失败信息指出新增键

## P2（17 项）

- [ ] **SIM-30 — Boss 部件、伤害转移、共享血池、配对**
  - 状态：`missing` · 优先级：`P2` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-23`, `SIM-26`, `SIM-34`
  - 上游依据：SIM.md §1.2 leader parts；finalAssault.js
  - 当前状态：Boss 只是普通敌人；没有部件、伤害转移、共享血池或配对。
  - 验收：
    - [ ] part 伤害按比例转移给 leader
    - [ ] 共享 Boss 血池与多玩家伤害汇总
    - [ ] Final Assault/Hidden Core 配对与加时
    - [ ] Boss 伤害统计

- [ ] **SIM-34 — 多玩家场地、所有权与 LP 归属**
  - 状态：`missing` · 优先级：`P2` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-06`
  - 上游依据：SIM.md §1.2 ownership；META.md §4
  - 当前状态：单场景单场地；没有 player half、ownerPlayerId、leak attribution。
  - 验收：
    - [ ] 左右半场/配对场地
    - [ ] 敌人 ownerPlayerId 与漏怪归属
    - [ ] 多名玩家共享 composition
    - [ ] LP 归属测试

- [ ] **SIM-35 — 联防（Unite）**
  - 状态：`missing` · 优先级：`P2` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-34`, `META-01`
  - 上游依据：META.md §4；unite.js
  - 当前状态：没有联防计划、helper、漏怪分配。
  - 验收：
    - [ ] planUnite helper 选择
    - [ ] 联防波次生成
    - [ ] 漏怪/损失归属
    - [ ] 端到端双人测试

- [ ] **SIM-36 — Final Assault / Hidden Core**
  - 状态：`missing` · 优先级：`P2` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-30`, `META-01`
  - 上游依据：META.md §1；finalAssault.js
  - 当前状态：没有最终攻势/隐秘核心流程。
  - 验收：
    - [ ] Boss 配对、共享血池、加时
    - [ ] Hidden Core 条件
    - [ ] Boss 模板与单/双人分支
    - [ ] 结算奖励/评分

- [ ] **META-05 — 商店、金币、升级与刷新**
  - 状态：`missing` · 优先级：`P2` · 规模：`XL` · 领域：`meta`
  - 依赖：`META-01`
  - 上游依据：META.md §1；PlayerState.js
  - 当前状态：Python 无经济；真实服务器 MCP 可执行购买。
  - 验收：
    - [ ] 收入/利息/临时金币
    - [ ] 刷新/冻结/升级/等级上限
    - [ ] 价格与免费刷新
    - [ ] 商店槽位规则

- [ ] **META-06 — 共享卡池、复制、合成、精锐化**
  - 状态：`missing` · 优先级：`P2` · 规模：`L` · 领域：`meta`
  - 依赖：`META-05`
  - 上游依据：META.md §1；pool.js
  - 当前状态：无卡池/合成。
  - 验收：
    - [ ] SharedPool 复制计数
    - [ ] 三合一/精锐化
    - [ ] 售出回池
    - [ ] 多人共享池

- [ ] **META-07 — 手牌、备战席、装备区、溢出区**
  - 状态：`missing` · 优先级：`P2` · 规模：`L` · 领域：`meta`
  - 依赖：`META-05`
  - 上游依据：META.md §1.1；PlayerState.js
  - 当前状态：只有 observation 字段映射，没有库存模型。
  - 验收：
    - [ ] 10 手牌 + 装备区 5 格（规程）
    - [ ] 溢出/temp 截止时间
    - [ ] 装备穿戴/卸下/退回
    - [ ] 空间不足拒绝动作

- [ ] **META-08 — 盟约层数、计数、灰禁与分组**
  - 状态：`missing` · 优先级：`P2` · 规模：`L` · 领域：`meta`
  - 依赖：`META-05`
  - 上游依据：META.md §1.1；bondsMeta.js
  - 当前状态：只读取 bond active/layers 字段；没有计数/激活/灰禁逻辑。
  - 验收：
    - [ ] bondsMeta 计数模式
    - [ ] 层数/激活/阈值
    - [ ] 规程核心盟约二选一/灰 5
    - [ ] 盟约效果派发

- [ ] **META-09 — 装备效果、消耗、退回与合成**
  - 状态：`missing` · 优先级：`P2` · 规模：`M` · 领域：`meta`
  - 依赖：`META-07`
  - 上游依据：META.md §2.5；items/battle.js
  - 当前状态：只解析装备数值效果；没有穿戴/消耗/退回/合成。
  - 验收：
    - [ ] 装备槽与目标校验
    - [ ] consume_on_equip
    - [ ] 退回整备区
    - [ ] 合成/复制规则

- [ ] **META-10 — 干员持有、潜能、练度、模组、自选编队**
  - 状态：`missing` · 优先级：`P2` · 规模：`L` · 领域：`meta`
  - 依赖：`META-05`, `META-08`
  - 上游依据：META.md §1；design/match.md §16
  - 当前状态：真实 observation 有 loadout 字段，Python 没有本局持有/潜能/练度状态机。
  - 验收：
    - [ ] 技能/模组选择
    - [ ] 潜能/练度应用
    - [ ] 自选 5/6 阶名额
    - [ ] 被禁盟约过滤

- [ ] **META-11 — 奖励、评分、奖杯、标题**
  - 状态：`missing` · 优先级：`P2` · 规模：`M` · 领域：`meta`
  - 依赖：`META-01`
  - 上游依据：META.md §1；results.js
  - 当前状态：无评分/结算。
  - 验收：
    - [ ] roundsPassed/奖励
    - [ ] titleRule
    - [ ] trophies
    - [ ] 结算视图

- [ ] **META-12 — m.result 结算与 replay**
  - 状态：`missing` · 优先级：`P2` · 规模：`M` · 领域：`meta`
  - 依赖：`META-11`, `SIM-33`
  - 上游依据：META.md §1；results.js
  - 当前状态：Python 只消费真实 battle.lastResult，不构建 m.result。
  - 验收：
    - [ ] seed/version/stage/boss/players 行
    - [ ] victory/roundsPassed
    - [ ] replay 帧
    - [ ] 与服务器 m.result 字段对齐

- [ ] **META-14 — 多人房间、座位、版本切换**
  - 状态：`missing` · 优先级：`P2` · 规模：`XL` · 领域：`meta`
  - 依赖：`META-01`
  - 上游依据：META.md §1；lobby.js
  - 当前状态：sandbox adapter 可建房，但 Python 无房间模型。
  - 验收：
    - [ ] 座位/准备/开始
    - [ ] 版本投票
    - [ ] 观战
    - [ ] 房间状态

- [ ] **DATA-03 — 0.4.0 新字段/规则迁移**
  - 状态：`partial` · 优先级：`P2` · 规模：`M` · 领域：`data`
  - 依赖：`META-08`, `META-10`
  - 上游依据：DATA.md 0.4.0 字段；config.version.rules
  - 当前状态：数据已读取，但 equipHand、bondDraw、规程命令、新 effect schema 未完整执行。
  - 验收：
    - [ ] equipHand 装备区
    - [ ] bondDraw 规程分组
    - [ ] skillInfoDataDict 61 策略
    - [ ] 新效果字段覆盖

- [ ] **DATA-04 — 版本数据构建/固定 commit 与可复现**
  - 状态：`partial` · 优先级：`P2` · 规模：`M` · 领域：`data`
  - 依赖：无
  - 上游依据：tools/versions/*.mjs；DATA.md pins
  - 当前状态：Python 只消费生成数据；没有自己构建/校验版本数据，当前依赖外部 Stronghold-Protocol 生成。
  - 验收：
    - [ ] 记录每个版本的 commit pin
    - [ ] 校验 SHA/记录数
    - [ ] 更新检查报告来源
    - [ ] 缺失数据有明确提示

- [x] **DATA-05 — 当前规程知识库导入**
  - 状态：`done` · 优先级：`P2` · 规模：`S` · 领域：`data`
  - 依赖：无
  - 上游依据：knowledge import-stronghold
  - 当前状态：已导入 2113 实体/2580 关系。
  - 验收：
    - [ ] 重复导入幂等
    - [ ] 版本标签为 act3autochess@V3_1
    - [ ] 实体/关系计数可核对

- [ ] **OBS-01 — 真实服务器 match seed 捕获**
  - 状态：`missing` · 优先级：`P2` · 规模：`S` · 领域：`obs`
  - 依赖：`GEN-01`
  - 上游依据：Match.js battlePrefix；results.js seed
  - 当前状态：sandbox_train 记录 battleId，但不解析 seed。
  - 验收：
    - [ ] 从 battleId 前缀 base36 解码 seed
    - [ ] 写入 trajectory metadata
    - [ ] 结算 m.result.seed 可读取
    - [ ] 与生成器对拍

## P3（4 项）

- [ ] **META-13 — Bot、AI 托管、掉线与重连**
  - 状态：`missing` · 优先级：`P3` · 规模：`L` · 领域：`meta`
  - 依赖：`META-01`
  - 上游依据：META.md §1.3
  - 当前状态：无。
  - 验收：
    - [ ] AI 队友
    - [ ] 掉线自动 ready
    - [ ] AI 接管
    - [ ] 重连窗口

- [ ] **META-15 — 快照、事件流、回放与确定性**
  - 状态：`missing` · 优先级：`P3` · 规模：`M` · 领域：`meta`
  - 依赖：`SIM-33`, `META-01`
  - 上游依据：SIM.md §1.3、§9
  - 当前状态：无。
  - 验收：
    - [ ] 每 3 tick 快照
    - [ ] 事件 drain
    - [ ] 回放 ID/seed
    - [ ] 同输入逐帧一致

- [ ] **META-16 — 0.4.0 规程房间与 MCP 协议验证**
  - 状态：`blocked` · 优先级：`P3` · 规模：`M` · 领域：`meta`
  - 依赖：`META-14`, `OBS-02`
  - 上游依据：stronghold-mcp；shared/versions.js
  - 当前状态：stronghold-mcp 声明支持 0.3.x；0.4.0 规程房间未验证。
  - 验收：
    - [ ] room.create 传 version
    - [ ] 规程 mode_single_5 房间可进
    - [ ] observation 字段对齐
    - [ ] 完整回合跑通

- [ ] **OBS-02 — 0.4.0 规程 observation/版本字段**
  - 状态：`missing` · 优先级：`P3` · 规模：`M` · 领域：`obs`
  - 依赖：无
  - 上游依据：META.md views；stronghold-mcp
  - 当前状态：主要按 0.3.3 observation 字段校准；规程房间未验证。
  - 验收：
    - [ ] room.version 字段
    - [ ] 规程 modeId
    - [ ] 新字段映射
    - [ ] 缺失字段显式标记
