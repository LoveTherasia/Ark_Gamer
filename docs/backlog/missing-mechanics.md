# 未实现机制清单

> 本文件由 `python scripts/backlog.py render` 从
> `docs/backlog/missing-mechanics.json` 生成；请改 JSON，不要手改本文件。

- 数据版本：`act3autochess@V3_1_1`
- 任务总数：69
- 状态：missing 0，partial 1，blocked 0，done 68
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

- [`effect-keys-act3.csv`](effect-keys-act3.csv)：当前规程 `partial` / `unsupported` 的全部 blackboard 键（727 行）。
- [`enemy-skill-records-act3.csv`](enemy-skill-records-act3.csv)：当前规程仍不可执行的敌人技能记录（92 行）。
- 重新生成：`python scripts/report_backlog.py`

## 已具备的能力（不在缺失清单内）

- 真实数据版本检测与默认选择（act3autochess@V3_1_1，兼容 act2autochess@V2_2）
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
- 版本化知识库导入（当前规程 2128 实体 / 2626 关系）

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

- [x] **SIM-04 — 地形格属性、高台/低地与部署合法性**
  - 状态：`done` · 优先级：`P0` · 规模：`L` · 领域：`sim`
  - 依赖：无
  - 上游依据：DATA.md stages.json；SIM.md §1.2、§2；geometry-time.md
  - 当前状态：BattleGrid 已读取 tileKey/height/buildable/passable/groundPassable/flyPassable/special；build_wave_scenario 把 melee/ranged 可部署格、tile_keys、tile_specials 写入 SimScenario。require_deployable_positions=True 时非法部署抛出 DataValidationError；m04 感染格与 m06 沼泽格进入场景并有测试。
  - 验收：
    - [ ] 读取 tileKey/height/buildable/passable/groundPassable/flyPassable/special
    - [ ] 地面/飞行单位按 passable 移动，近战/远程按 buildable 部署
    - [ ] 深水区、烟雾、沼泽、感染格至少被识别并进入场景
    - [ ] 部署非法格返回明确错误，而不是静默接受

- [x] **SIM-06 — 碰撞半径阻挡、阻挡重量、空中阻挡与释放**
  - 状态：`done` · 优先级：`P0` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-01`, `SIM-03`
  - 上游依据：SIM.md §1.2；PRTS 阻挡半径/阻挡机制
  - 当前状态：地面 0.7071 / 空中 0.8944 碰撞半径，支持 SimOperator.block_radius_scale 倍率；真实 blockWeight / blockCnt、空中阻挡、unblockable/睡眠/恐惧/浮空释放，眩晕/冻结/失衡保持阻挡，阻挡者睡眠/恐惧/浮空放行。massLevel/staticBody 已接入索敌、推拉和 noDisplace/浮空免疫。边界、倍率和释放均有测试。
  - 验收：
    - [ ] 地面阻挡半径 0.7071，空中 0.8944 × 倍率
    - [ ] blockWeight 与 blockCnt 正确扣减
    - [ ] unblockable / sleep / fear / levitate 会释放阻挡，stun / freeze 不释放
    - [ ] 阻挡者死亡/撤退/睡眠时能接管或放行
    - [ ] 存在阻挡边界和释放测试

- [x] **SIM-07 — 完整索敌：阻挡优先、taunt、部署顺序、特殊优先级**
  - 状态：`done` · 优先级：`P0` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-06`
  - 上游依据：SIM.md §1.2、§3；targeting.js
  - 当前状态：阻挡者优先，其次 taunt、aggro_seq（最后部署）；支持 fly/ground、low_def、heaviest、elite（ELITE/BOSS）目标优先级。敌人远程按 rangeRadius + 0.25 选目标。目标优先级、精英优先和地面优先均有测试。
  - 验收：
    - [ ] 阻挡者优先，其次 taunt / 仇恨 / 最后部署
    - [ ] 支持 fly/ground、blocked、lowDef、heaviest、elite 等优先级
    - [ ] 敌人远程攻击按碰撞半径选择目标
    - [ ] 存在多目标优先级 golden test

- [x] **SIM-09 — 四类伤害：phys / arts / true / elemental**
  - 状态：`done` · 优先级：`P0` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-01`
  - 上游依据：SIM.md §4；attack.js
  - 当前状态：phys/arts/true/elemental 四类伤害进入 damage_by_type；新增无来源伤害 apply_source_less_damage、独立生命流失 apply_hp_loss、单次限伤 cap_damage / SimEnemy.damage_cap。伤害、限伤和生命流失均有单元测试。
  - 验收：
    - [ ] elemental 伤害使用元素抗性而不是 DEF/RES
    - [ ] 四类伤害分别记录 damage_by_type
    - [ ] 无来源伤害、生命流失、限伤有独立入口
    - [ ] 伤害管线有单元测试

- [x] **SIM-13 — 完整状态目录（cold/slow/bind/silence/disarm/stealth/levitate/...）**
  - 状态：`done` · 优先级：`P0` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-02`
  - 上游依据：SIM.md §3 状态表
  - 当前状态：已支持 cold/slow/sluggish/bind/silence/disarm/stun/freeze/sleep/fear/levitate，以及 stealth/camou/invulnerable/groundbind/palsy/tremble/weaken/fragile/taunt/attract（attract 当前按定身处理）。状态写入 applied_effects；status_resist 与 status_immunities 可配置并有最小行为测试。
  - 验收：
    - [ ] 支持 cold、slow、sluggish、bind、silence、disarm、stealth、camou、invulnerable、levitate、groundbind、attract、resist、taunt、weaken、fragile、palsy、tremble
    - [ ] 每种状态有最小行为测试
    - [ ] 状态事件写入 applied_effects / BattleResult
    - [ ] 状态免疫与持续时间规则可配置

- [x] **SIM-16 — 技能 SP 运行时：time/attack/hurt、阻回、充能**
  - 状态：`done` · 优先级：`P0` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-01`, `SIM-02`
  - 上游依据：SIM.md §7.1；skills.js
  - 当前状态：time/attack/hurt SP 按 30Hz 回复；技能激活期间、沉默或阻回时不获得 SP；非充能 SP 封顶 sp_cost；max_charges 充能次数、消耗和上限已测试；攻击型 SP 在 N 次攻击后于下一次攻击前开启。
  - 验收：
    - [ ] 三种 SP 类型按官方规则回复
    - [ ] 技能激活期间/阻回时不获得 SP
    - [ ] 充能次数、SP 到 cost 后重启、charges 上限
    - [ ] 攻击型 SP 的 N+1 次攻击规则

- [x] **SIM-17 — 技能种类：duration/ammo/instant/charges/passive/toggle**
  - 状态：`done` · 优先级：`P0` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-16`
  - 上游依据：SIM.md §7.1
  - 当前状态：duration/ammo/instant/passive/toggle 与 max_charges 均可创建/结束；ammo 按攻击消耗并在耗尽后结束，passive/toggle 常驻，instant 覆盖下一次攻击；技能结束回调在 mods 仍生效时执行，并有 runtime kind 测试。
  - 验收：
    - [ ] 六种技能种类均可创建和结束
    - [ ] ammo 消耗/补充、passive 常驻、toggle 开关
    - [ ] instant 的下次攻击覆盖与充能
    - [ ] 技能结束回调在 mods 仍生效时执行

- [x] **SIM-18 — 技能触发规则与技能范围**
  - 状态：`done` · 优先级：`P0` · 规模：`XL` · 领域：`sim`
  - 依赖：`SIM-17`, `SIM-07`
  - 上游依据：SIM.md §7.1；data 的 trigger.rule
  - 当前状态：实现 DEFAULT、SKILL_RANGE、TAKE_DAMAGE、SP_FULL、SEARCH 触发；技能 rangeGrid、永久 rangeExtend、治疗技能友方目标、MANUAL 自动操作 3 秒冷却和可配置 initial_skill_cooldown_s 已接入并有测试。
  - 验收：
    - [ ] 至少实现 DEFAULT、SKILL_RANGE、TAKE_DAMAGE、SP_FULL、SEARCH
    - [ ] 技能范围 grid 与永久 rangeExtend
    - [ ] 治疗技能/友方目标触发
    - [ ] 自动操作 3 秒冷却与初始部署冷却

- [x] **SIM-20 — 子职业行为表**
  - 状态：`done` · 优先级：`P0` · 规模：`XL` · 领域：`sim`
  - 依赖：`SIM-07`, `SIM-09`
  - 上游依据：SIM.md §8；server/sim/professions.js
  - 当前状态：professions.py 覆盖 act3 v3_1 全部 62 个 subProfession；高频分支（对空/地面、低防、最重、溅射、阻挡全体、多段、治疗、吟游者、武者/收割者、领主、教官、阵法术师、解放者、散射手、驭械、链术、秘术、猎手、飞行器、傀儡师、咒愈师等）均有行为测试；未知分支回退默认 profile。
  - 验收：
    - [ ] 当前卡池每个 subProfessionId 都能解析到行为
    - [ ] 先覆盖高频 15 个分支并通过 golden test
    - [ ] 未知分支有明确 fallback 和警告
    - [ ] 分支行为不依赖硬编码干员 id

- [x] **SIM-21 — 干员 Kit 注册与 270 个专属行为**
  - 状态：`done` · 优先级：`P0` · 规模：`XL` · 领域：`sim`
  - 依赖：`SIM-20`, `SIM-02`
  - 上游依据：content/kits/README.md；270 个 kit 文件
  - 当前状态：kits.py 以 charId 注册 act3 v3_1 的 141/143 名干员（排除酒神 char_1042_phatm2、可露希尔 char_4228_closur）；每个注册 kit 都有模拟 smoke test，版本数据按 charId 选择 kit，未实现机制写入 Kit.notes/backlog。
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

- [x] **SIM-24 — 敌人攻击前摇、攻击 clip、持续施法**
  - 状态：`done` · 优先级：`P0` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-23`, `SIM-01`
  - 上游依据：SIM.md §1.2 attackWindup / attackAnim / channel
  - 当前状态：attackAnim.hit 在攻击帧结算；眩晕/冻结/睡眠/恐惧/浮空/失衡/缴械/目标丢失会中断前摇，状态结束后重新前摇；新增 SimEnemy.channel_duration / channel_until，channel 期间停止行走，结束或被打断后恢复路线，并有帧级测试。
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

- [ ] **DATA-01 — 剩余 blackboard 长尾（358 unsupported / 671 条）**
  - 状态：`partial` · 优先级：`P0` · 规模：`XL` · 领域：`data`
  - 依赖：无
  - 上游依据：effect-coverage-act3.json；DATA.md
  - 当前状态：基线已切换到 act3autochess@V3_1_1：supported 556 键/3153 条；partial 369 键/1637 条；unsupported 358 键/671 条；not_applicable 24 键/55 条。WP15 已注册镜匠 char_4169_caledo 专属 kit（142 kits），hp_ratio_1/hp_ratio_2 已读取并降为 partial；WP04 已补 DeadBoom.interval 初始层语义，但仍 partial。V3_1→V3_1_1 新增 11 个 unsupported 键：谢拉格风暴 base_time/interval/time_per_stack、bond base_damage/damage_per_stack/end_duration/ex_bond_char_cnt、镜匠 hp_ratio_1/hp_ratio_2（已 partial）与 slow_down_duration/talent_range_flag（属于截云/诗怀雅）。
  - 验收：
    - [ ] 按领域分批清零/降级为 partial
    - [ ] 每个批次更新 coverage 报告
    - [ ] 不得静默忽略 unsupported
    - [ ] CI 有覆盖率阈值

- [x] **DATA-02 — 剩余敌人技能记录（96 条）**
  - 状态：`done` · 优先级：`P0` · 规模：`L` · 领域：`data`
  - 依赖：`SIM-23`, `SIM-24`, `SIM-26`, `SIM-27`, `SIM-28`
  - 上游依据：enemy-effects-act3.json；content/enemies/*.js
  - 当前状态：96 条剩余敌人技能已全部 triage：28 条 generic 映射（AOE/多目标/连击/护盾）、26 条复用既有形态/召唤/死亡/状态、42 条明确不适用（动画/地图/水果 token/移动过渡/永不触发）。新增 enemy-skill-triage.json、AOE/多目标/连击/InvisibleShield 解析与测试。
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

- [x] **SIM-05 — 地图装置：箱子、平台、传送门、源石流装置**
  - 状态：`done` · 优先级：`P1` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-03`, `SIM-04`
  - 上游依据：SIM.md §1.2；DATA.md stages.json devices；content/devices.js
  - 当前状态：新增 SimDevice：箱子阻挡敌人、按攻击间隔破坏并恢复移动；传送门支持 disappear → wait → appear 与隐藏时间；platform/mound 进入可部署高台/土堆标记；真实 stage.devices 自动进入 wave 场景（crate/portal/blower/mire/coldWind/turret 数据均读取）。全流程地图已出现 device:crate-block/break。blower/mire/coldWind 的持续地形效果与 turret 攻击仍为长尾。
  - 验收：
    - [ ] 箱子可阻挡、可被破坏、破坏后重寻路
    - [ ] 平台/土堆影响部署高度与阻挡
    - [ ] 传送门处理 disappear → wait → appear / 3 秒隐藏
    - [ ] 至少一个装置地图的端到端测试

- [x] **SIM-08 — 空中/地面、隐匿、迷彩、无敌、沉睡、不可选中**
  - 状态：`done` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-07`, `SIM-13`
  - 上游依据：SIM.md §2、§3；targeting.js areaSelectable / canTargetEnemy
  - 当前状态：普通攻击目标选择排除 untargetable / sleep / stealth / hidden；camou 只阻止普通攻击，AOE 可命中 camou；invulnerable 伤害为 0；浮空/地面目标选择沿用既有 fly/ground 过滤，并有 camou、untargetable 测试。
  - 验收：
    - [ ] FLY / 近地悬浮 / 浮空 / 缚地正确影响可选中和阻挡
    - [ ] stealth 只在被阻挡时被该阻挡者选中；camou 只挡普通攻击
    - [ ] invulnerable / untargetable / sleep 目标不被普通选择
    - [ ] AOE 与直接选中遵守不同可选性规则

- [x] **SIM-10 — DEF/RES 穿透、暴击、闪避、格挡**
  - 状态：`done` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-09`, `SIM-14`
  - 上游依据：SIM.md §2、§3、§4
  - 当前状态：伤害公式支持固定穿透先于百分比穿透：defIgnoreFlat/Pct、resIgnoreFlat/Pct；普通攻击、技能、敌人攻击与投射物均接入。支持暴击（crit_chance/crit_mult）、物理/法术闪避、格挡概率与不可取消格挡；公式级测试覆盖 flat→pct 顺序、暴击、闪避、格挡。
  - 验收：
    - [ ] defIgnoreFlat/Pct、resIgnoreFlat/Pct 按官方顺序结算
    - [ ] dodgePhys/dodgeArts、block 概率与不可取消标志
    - [ ] 暴击/伤害倍率与目标减伤正确相乘
    - [ ] 存在公式级测试

- [x] **SIM-11 — 护盾、屏障与伤判链**
  - 状态：`done` · 优先级：`P1` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-09`
  - 上游依据：SIM.md §3；attack/effects.js injuryEffects
  - 当前状态：新增 SimShield（任意/指定类型、hits、keep_empty、期限）与 SimDamageReduction（group 取最高、priority 排序）。伤判链按减伤 → 闪避 → 格挡 → 最旧护盾消耗执行；全吸收取消伤害，部分吸收只扣护盾；旧盾/空盾清理。护盾与减伤测试覆盖 oldest-first、类型匹配、keepEmpty 与 group strongest。
  - 验收：
    - [ ] 支持全类型/指定类型护盾、按最旧优先消耗
    - [ ] 支持伤害减免、dodge/block、keepEmptyShield
    - [ ] 伤判钩子按优先级与获取顺序执行
    - [ ] 护盾和伤判均有测试

- [x] **SIM-12 — 治疗、禁疗、孤立与治疗选择**
  - 状态：`done` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-09`
  - 上游依据：SIM.md §4；professions.js 医疗分支
  - 当前状态：技能治疗、光环再生、zone 治疗三类入口已统一走治疗统计；Heal 候选排除 no_heal、isolated（自身除外）；healFree token 继续走 no_heal；治疗输出与承伤进入 unit_stats。新增 isolated 治疗测试。
  - 验收：
    - [ ] 支持普通/再生/恢复三类治疗入口
    - [ ] 医师/群愈师/链愈师/行医的基本选择规则
    - [ ] noHeal / healFree / isolated 生效
    - [ ] 治疗统计进入 BattleResult

- [x] **SIM-14 — 状态叠加、刷新、免疫与抵抗**
  - 状态：`done` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-13`
  - 上游依据：SIM.md §3；statuses 同名取最高/刷新规则
  - 当前状态：新增通用状态记录与 SimStatusAction：支持 replace/extend/stack/independent/keep/strongest；strongest 的同名弱效果等待强效果结束后恢复；status_resist 缩短时长，status_immunities 拒绝施加；slow/weaken/fragile/palsy 等同步到旧字段。OnHitStatus 与状态动作统一走新规则。
  - 验收：
    - [ ] 支持 replace/extend/stack/independent/keep
    - [ ] 同名 strongest 效果等待强效果结束再恢复
    - [ ] 状态免疫与 resist 按官方规则结算
    - [ ] 存在叠加/恢复顺序测试

- [x] **SIM-15 — 元素损伤 gauge、爆发与元素治疗**
  - 状态：`done` · 优先级：`P1` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-13`, `SIM-09`
  - 上游依据：SIM.md §3 元素段；attack/element.js
  - 当前状态：新增 burn/neural/apoptosis/erosion/necrosis 五类元素 gauge、1000（领袖 2000）上限、元素损伤抵抗与 element_taken_mult；满槽触发官方分侧爆发、爆发冷却锁定全部 gauge、结束后清零；SimElementAction 支持填充与元素治疗。爆发伤害/持续伤害、眩晕/麻痹、减攻/减防/减抗、元素脆弱已接入。
  - 验收：
    - [ ] burn/neural/apoptosis/erosion/necrosis 五个 gauge
    - [ ] 损伤抵抗、元素抗性、元素脆弱分别生效
    - [ ] 爆发效果、爆发冷却、全 gauge 清零
    - [ ] 元素治疗 reduceElement 生效

- [x] **SIM-19 — 技能结束/手动关闭/阻回与操作冷却**
  - 状态：`done` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-17`
  - 上游依据：SIM.md §7.1 end()/op cooling
  - 当前状态：技能到期/手动关闭/toggle/死亡结束均会触发 skill_end；skill_end 在 _revert_skill_stats 之前触发，mods/range 仍生效；MANUAL 技能结束后重新进入 3 秒操作冷却。新增 SimSkillAction 和手动结束测试。
  - 验收：
    - [ ] onEnd 在技能 mods/range 仍生效时运行
    - [ ] 手动关闭、toggle 关闭、死亡结束
    - [ ] 技能结束后的冷却与阻回
    - [ ] 存在技能结束顺序测试

- [x] **SIM-22 — 干员 Token/召唤物系统**
  - 状态：`done` · 优先级：`P1` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-13`, `SIM-21`
  - 上游依据：SIM.md §2、§7；DATA.md tokens.json；content/tokens.js
  - 当前状态：已支持技能生成与整备区 summon：placeable token 由 SimScenario.summon_placements 部署；真实属性、攻击/阻挡/被治疗、到期移除、刷新、deploy_limit、主人死亡联动、respawnTime 自动再部署、触发 skill_start/skill_end/attack/placement/battle_start、token 独立统计。复杂 Token：狼群层数/阻断/致命掉层、流形复制最近友方 90% 属性并支持 ranged split（每 10 次攻击克隆，持续 25 秒）与 melee steal（每次 +10 ATK/DEF，上限 250）、废品战车死亡生成四格残骸、重构体生命流失、海嗣 25 秒倒计时与不可选中、healFree 禁疗、device 不攻击；token deploy_cost 支持 DP 扣费。手动召回/整备区 UI 仍按项目范围不实现。
  - 验收：
    - [ ] token 作为独立单位生成，拥有属性/技能/天赋
    - [ ] 支持部署限制、持有上限、召回/死亡/再部署
    - [ ] 召唤师/战术家/工匠/陷阱师至少各一个示例
    - [ ] token 结果计入击杀/治疗/伤害统计

- [x] **SIM-25 — 敌人技能调度：占用攻击间隔、优先级、冷却**
  - 状态：`done` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-24`
  - 上游依据：SIM.md §1.2 attackTurnSkill；content/enemies.js
  - 当前状态：敌人技能占用普通攻击槽位；多技能就绪时按 data priority 选择（同优先级按记录顺序）；冷却从技能 duration 结束后开始计时；普通攻击与技能互斥，并有优先级测试。
  - 验收：
    - [ ] 攻击型技能占用一次攻击槽位
    - [ ] 多个就绪技能按数据优先级选择
    - [ ] 技能冷却从技能结束开始计时
    - [ ] 普通攻击与技能互斥规则有测试

- [x] **SIM-26 — 敌人转阶段、重生、复活、形态切换**
  - 状态：`done` · 优先级：`P1` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-13`
  - 上游依据：SIM.md §1.2 reborn/statue/husk；content/enemies/archetypes.js
  - 当前状态：SimEnemyRebirth 支持死亡时切换到 key 指定的新形态；切换清空 buff/状态、重置技能冷却、按 hp_ratio 回血，并设置 invulnerable / unblockable 窗口。切换写入 enemy:rebirth:<key> 事件，且有形态切换测试。
  - 验收：
    - [ ] 支持 reborn/statue/husk 三类形态切换
    - [ ] 重生清空有效 buff、重置技能冷却
    - [ ] 不死/无敌/不可阻挡窗口
    - [ ] 阶段切换事件进入 BattleResult

- [x] **SIM-27 — 敌人死亡分裂、死亡爆炸、死亡召唤**
  - 状态：`done` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-13`, `SIM-22`
  - 上游依据：SIM.md §1.2 deathrattle / DeadSpawn；content/enemies/archetypes.js
  - 当前状态：SimEnemyDeathExplosion 在死亡位置按半径对干员造成伤害；SimEnemyDeathSpawn 支持 count/delay 子敌人，child 通过 SimScenario.spawn_catalog 注册，按父体位置/进度生成，不重复进入初始出怪。死亡爆炸/分裂有测试。
  - 验收：
    - [ ] deathrattle 按 cnt/位置/延迟生成
    - [ ] 死亡爆炸伤害和元素效果
    - [ ] 死亡召唤不进入 total，但计入击杀/漏怪规则
    - [ ] 至少 3 个敌人示例测试

- [x] **SIM-28 — 敌人光环、伤害区域、污染/毒雾**
  - 状态：`done` · 优先级：`P1` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-13`, `SIM-09`
  - 上游依据：SIM.md §1.2 zones/auras；content/enemies/helpers.js
  - 当前状态：SimEnemyAura 支持半径、每 0.5 秒默认 tick、每秒伤害、伤害类型，以及 affects_flying / affects_stealth；区域伤害走盾、受击 SP 和 damaged 事件。毒雾/污染/燃烧可配置对空与对隐匿差异，并有 aura tick 与过滤测试。
  - 验收：
    - [ ] 区域每秒/每 0.5 秒 tick，去重规则正确
    - [ ] 毒雾/污染区/燃烧区可对空/对隐匿的差异
    - [ ] 区域伤害进入护盾/受击 SP/统计
    - [ ] 区域选择遵守 SIM-08

- [x] **SIM-29 — 恐惧/诱导移动、隐匿恢复、自缚/传送**
  - 状态：`done` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-13`, `SIM-03`
  - 上游依据：SIM.md §1.2 fear/attract/stealth restore
  - 当前状态：fear 会按可达邻格四散移动并在结束后回路径；attract 记录施法者位置并移动到目标点，控制状态可打断；stealth 在阻挡结束后按 stealth_restore（默认 3 秒）恢复；SimEnemyTeleport 支持在指定时间传送到目标格、等待隐藏后恢复移动，并写入 enemy:teleport。真实 route steps 的自动解析仍是长尾。
  - 验收：
    - [ ] 恐惧逃离路线与可达地块选择
    - [ ] 诱导移动到目标点并可被打断
    - [ ] 隐匿在被阻挡结束后按 3 秒/自身配置恢复
    - [ ] 传送/消失/出现路线

- [x] **SIM-31 — 弹道、AOE、链式、回环、溅射**
  - 状态：`done` · 优先级：`P1` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-09`, `SIM-07`
  - 上游依据：SIM.md §1.2、§8 projectiles/splash/chain/boomerang
  - 当前状态：敌人远程 homing 投射物已实现；干员简单单体攻击按 projectile 类型生成 homing 投射物，速度覆盖 arrow 14 / bolt 11 / bomb 8 / lob 8 / orb 10 / drone 16 / boomerang 15 格每秒，命中后在 projectile 阶段结算；目标死亡会 fizzle，boomerang 命中后以 3.75 格/秒返回。AOE/溅射/链式仍走既有即时结算路径。新增 arrow/bolt/boomerang/fizzle 测试。
  - 验收：
    - [ ] 箭/弹/炸弹/无人机等投射物速度
    - [ ] AOE 溅射/链式跳跃/回环返回
    - [ ] 飞行中目标死亡/位移处理
    - [ ] 至少 3 种弹道测试

- [x] **SIM-32 — DP、部署费、撤退与再部署**
  - 状态：`done` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-01`
  - 上游依据：META.md §1；SIM.md §1 部署
  - 当前状态：DP init/perSec/max 与 dp_final/dp_spent/dp_refunded 已实现。economy_enabled 时初始部署按真实 cost 扣费，DP 不足返回 deploy:failed:<id>；SimRetreatAction / SimRedeployAction 支持脚本化撤退、返还比例、再部署倍率和 aggroSeq 递增；token respawn 使用主人 redeploy_multiplier。手动召回/整备区 UI 仍按项目范围不实现。
  - 验收：
    - [ ] DP 初始/每秒/上限
    - [ ] 部署费、撤退返还、再部署倍率
    - [ ] 部署序列/aggroSeq
    - [ ] DP 不足时动作失败

- [x] **SIM-33 — 战斗结果：每单位统计、事件流、Boss 伤害**
  - 状态：`done` · 优先级：`P1` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-01`
  - 上游依据：SIM.md §1.3 BattleResult
  - 当前状态：SimulationResult 增加 unit_stats（单位伤害/击杀/治疗/承伤/攻击次数）、events 有序事件流、boss_damage、coins、layers、dp_final；漏怪事件保留 enemy_id。伤害统计覆盖干员、token 与敌人；events 保留首次出现顺序。coins/layers 当前为 0（经济/盟约层数尚未接入）。
  - 验收：
    - [ ] 每单位伤害/击杀/治疗/承伤/攻击次数
    - [ ] 漏怪来源、Boss 伤害、层数、金币
    - [ ] 事件流和快照
    - [ ] 与真实 battle.lastResult 字段对齐

- [x] **GEN-05 — 悬赏敌人插入与 timing**
  - 状态：`done` · 优先级：`P1` · 规模：`M` · 领域：`gen`
  - 依赖：`GEN-04`
  - 上游依据：waves.js bountySpawns/withBounties
  - 当前状态：新增 Bounty 与 with_bounties：按首个 lrsldr/yokai 模板 action 插入悬赏单位，使用 floor((i+1)·len/(n+1)) 位置与整段 action 时间窗重排；悬赏 spawn 带 bounty_id/coin/owner 与 kill/perfect 归属；build_wave_scenario 接受 bounties。多轮悬赏按 2 场处理。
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

- [x] **META-01 — Match 状态机与计时器**
  - 状态：`done` · 优先级：`P1` · 规模：`XL` · 领域：`meta`
  - 依赖：无
  - 上游依据：META.md §1；design/match.md §6.1
  - 当前状态：新增 ark_gamer.meta.MatchSimulator：INFO_CHECK → BAND_DRAFT → BATTLE_CHECK → ROUND_START → SP_DRAFT → PREP → COMBAT → SETTLE → RESULT，含 FINAL_ASSAULT/HIDDEN_CORE；支持 timer_scale、pause、单人/单人类无限时、超时自动推进、LP 扣除（每回合≤10）与淘汰、public 快照。
  - 验收：
    - [ ] INFO_CHECK/BAND_DRAFT/BATTLE_CHECK/ROUND_START/SP_DRAFT/PREP/COMBAT/SETTLE/RESULT
    - [ ] 计时器/暂停/单人无限时
    - [ ] 状态转换测试
    - [ ] 与真实 m.public 字段对齐

- [x] **META-02 — 策略 BAND_DRAFT 与 61 条策略指令**
  - 状态：`done` · 优先级：`P1` · 规模：`L` · 领域：`meta`
  - 依赖：`META-01`
  - 上游依据：META.md §1.1；bandCommands.js
  - 当前状态：策略 draft 支持随机顺序、每回合单选、队友已选拒绝、每人一次 skip、超时 focus/default；BandCommandSystem 读取 74 条 skill row，支持按 round/shop level/coin/bond 解锁链、费用、ROUND_RESET/ALL_LIMIT/COOLDOWN 次数与冷却、NO_TARGET/COMMON_CHESS/SHOP_SLOT/MAP_TILE 目标校验。具体指令战斗效果仍按数据 buff 记录为长尾。
  - 验收：
    - [ ] 随机顺序、每回合选择、超时默认
    - [ ] 策略技能解锁/费用/次数/冷却
    - [ ] 74 条 skill row 数据读取
    - [ ] 策略指令目标校验

- [x] **META-03 — 机变 SP_DRAFT**
  - 状态：`done` · 优先级：`P1` · 规模：`M` · 领域：`meta`
  - 依赖：`META-01`
  - 上游依据：META.md §1.2；choices.js
  - 当前状态：机变 draft 按 choices.schedule 加权 family，协作 6 张、单人 3 张；驰援/盟誓 tactic 卡仅在 bond live 时出现；支持随机顺序、逐人选择、超时随机；悬赏/道具/商店/战术卡片效果执行（金币、装备、bond 层数、驰援干员、免费刷新、金色次数、地图 alias、队伍共享）。
  - 验收：
    - [ ] families 加权、6/3 张卡
    - [ ] 驰援/盟誓仅在 bond live 时出现
    - [ ] 卡片效果执行
    - [ ] 超时随机

- [x] **META-04 — 悬赏决策/机密商店/战术决策**
  - 状态：`done` · 优先级：`P1` · 规模：`L` · 领域：`meta`
  - 依赖：`META-01`
  - 上游依据：META.md §1.2；choices.js
  - 当前状态：悬赏决策按 R3 initial / R9 boss / R11 hunter 官方 groups 抽 6 张（单人 3）；多轮悬赏持续 2 场；机密商店 6 格有放回抽取，允许重复；战术决策按官方 weights/kinds 独立有放回抽取；教鞭个人三选一、悬赏归属、team 卡对队友生效。
  - 验收：
    - [ ] R3/R9/R11 官方卡表
    - [ ] 多轮悬赏 2 场
    - [ ] 机密商店重复卡
    - [ ] draft 选择/奖励

- [x] **TEST-04 — 覆盖回归阈值与 unsupported 防增长**
  - 状态：`done` · 优先级：`P1` · 规模：`S` · 领域：`test`
  - 依赖：`DATA-01`, `DATA-02`
  - 上游依据：effect-coverage 报告
  - 当前状态：新增 docs/backlog/coverage-baseline.json 与 CI 阈值测试：act3 unsupported keys/entries 不得高于基线，supported 不得低于基线；任何新增 unsupported 会直接失败。
  - 验收：
    - [ ] CI 读取 coverage JSON
    - [ ] unsupported 键/记录数不得增加
    - [ ] 新增效果必须更新报告
    - [ ] 失败信息指出新增键

## P2（17 项）

- [x] **SIM-30 — Boss 部件、伤害转移、共享血池、配对**
  - 状态：`done` · 优先级：`P2` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-23`, `SIM-26`, `SIM-34`
  - 上游依据：SIM.md §1.2 leader parts；finalAssault.js
  - 当前状态：SimEnemy 增加 part_of/damage_transfer_ratio/shared_pool_id；部位伤害按比例转移给 leader 并写入共享 sink。BossPool 记录共享 HP 与 per-player damage；BossEncounter 提供配对/共享池/Boss 伤害汇总。
  - 验收：
    - [ ] part 伤害按比例转移给 leader
    - [ ] 共享 Boss 血池与多玩家伤害汇总
    - [ ] Final Assault/Hidden Core 配对与加时
    - [ ] Boss 伤害统计

- [x] **SIM-34 — 多玩家场地、所有权与 LP 归属**
  - 状态：`done` · 优先级：`P2` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-06`
  - 上游依据：SIM.md §1.2 ownership；META.md §4
  - 当前状态：SimScenario/SimEnemy 增加 owner_player_id；新增 MultiplayerRound/FieldSpec：左右半场、每位玩家独立场地、同一 composition 校验、leaks/LP 归属与 perfect/leaker 列表。
  - 验收：
    - [ ] 左右半场/配对场地
    - [ ] 敌人 ownerPlayerId 与漏怪归属
    - [ ] 多名玩家共享 composition
    - [ ] LP 归属测试

- [x] **SIM-35 — 联防（Unite）**
  - 状态：`done` · 优先级：`P2` · 规模：`M` · 领域：`sim`
  - 依赖：`SIM-34`, `META-01`
  - 上游依据：META.md §4；unite.js
  - 当前状态：新增 plan_unite/run_unite：从 perfect 玩家选最多 2 名 helper、合并 helper 干员到 leaker 场地、运行联防并把损失归属 leaker；支持无 helper/无 leaker 空结果。
  - 验收：
    - [ ] planUnite helper 选择
    - [ ] 联防波次生成
    - [ ] 漏怪/损失归属
    - [ ] 端到端双人测试

- [x] **SIM-36 — Final Assault / Hidden Core**
  - 状态：`done` · 优先级：`P2` · 规模：`L` · 领域：`sim`
  - 依赖：`SIM-30`, `META-01`
  - 上游依据：META.md §1；finalAssault.js
  - 当前状态：MatchSimulator 增加 FINAL_ASSAULT/HIDDEN_CORE：boss 模板、配对、共享 Boss HP、resolve_boss_damage/共享伤害、Overtime 每秒扣血、Hidden Core 条件与胜负/结算；BossEncounter 可独立运行。
  - 验收：
    - [ ] Boss 配对、共享血池、加时
    - [ ] Hidden Core 条件
    - [ ] Boss 模板与单/双人分支
    - [ ] 结算奖励/评分

- [x] **META-05 — 商店、金币、升级与刷新**
  - 状态：`done` · 优先级：`P2` · 规模：`XL` · 领域：`meta`
  - 依赖：`META-01`
  - 上游依据：META.md §1；PlayerState.js
  - 当前状态：新增 meta.economy：官方 income 表、pending funds、商店槽位/等级、copy-weighted roll、价格、刷新、冻结、升级、购买/出售、hand_full 拒绝；MatchSimulator.start_round 自动发收入并 roll 商店。
  - 验收：
    - [ ] 收入/利息/临时金币
    - [ ] 刷新/冻结/升级/等级上限
    - [ ] 价格与免费刷新
    - [ ] 商店槽位规则

- [x] **META-06 — 共享卡池、复制、合成、精锐化**
  - 状态：`done` · 优先级：`P2` · 规模：`L` · 领域：`meta`
  - 依赖：`META-05`
  - 上游依据：META.md §1；pool.js
  - 当前状态：新增 SharedPool/SharedItemPool：按 tier 复制数、co-op 翻倍、copy-weighted roll、overdraw/debt、售出回池；Inventory 三合一自动精锐化，精锐占 3 份池。
  - 验收：
    - [ ] SharedPool 复制计数
    - [ ] 三合一/精锐化
    - [ ] 售出回池
    - [ ] 多人共享池

- [x] **META-07 — 手牌、备战席、装备区、溢出区**
  - 状态：`done` · 优先级：`P2` · 规模：`L` · 领域：`meta`
  - 依赖：`META-05`
  - 上游依据：META.md §1.1；PlayerState.js
  - 当前状态：新增 Inventory：10 格手牌、5 格装备区、8 格 board、溢出 temp 与 due 时间；支持 add/remove/find、board/hand 移动、equip/unequip、temp 到期清理和空间不足拒绝。
  - 验收：
    - [ ] 10 手牌 + 装备区 5 格（规程）
    - [ ] 溢出/temp 截止时间
    - [ ] 装备穿戴/卸下/退回
    - [ ] 空间不足拒绝动作

- [x] **META-08 — 盟约层数、计数、灰禁与分组**
  - 状态：`done` · 优先级：`P2` · 规模：`L` · 领域：`meta`
  - 依赖：`META-05`
  - 上游依据：META.md §1.1；bondsMeta.js
  - 当前状态：新增 BondSystem：BOARD/BOARD_AND_DECK/BOARD_ALL_CHESS 计数、threshold tier、deputy 变体、mani 调和 +1、layers cap、mode inactive/off、banned chess、规程 core 分组与二选一。
  - 验收：
    - [ ] bondsMeta 计数模式
    - [ ] 层数/激活/阈值
    - [ ] 规程核心盟约二选一/灰 5
    - [ ] 盟约效果派发

- [x] **META-09 — 装备效果、消耗、退回与合成**
  - 状态：`done` · 优先级：`P2` · 规模：`M` · 领域：`meta`
  - 依赖：`META-07`
  - 上游依据：META.md §2.5；items/battle.js
  - 当前状态：新增 EquipmentSystem：装备穿戴/卸下、consume_on_equip（金币/盟约层数）、退回整备区、两件同名装备合并为 golden；装备槽容量校验。
  - 验收：
    - [ ] 装备槽与目标校验
    - [ ] consume_on_equip
    - [ ] 退回整备区
    - [ ] 合成/复制规则

- [x] **META-10 — 干员持有、潜能、练度、模组、自选编队**
  - 状态：`done` · 优先级：`P2` · 规模：`L` · 领域：`meta`
  - 依赖：`META-05`, `META-08`
  - 上游依据：META.md §1；design/match.md §16
  - 当前状态：新增 Roster/OwnedOperator：技能与模组选择、等级/潜能、自选 tier 名额、被禁盟约过滤、bring_set；MatchSimulator.recruit_operator/select_* 接入。
  - 验收：
    - [ ] 技能/模组选择
    - [ ] 潜能/练度应用
    - [ ] 自选 5/6 阶名额
    - [ ] 被禁盟约过滤

- [x] **META-11 — 奖励、评分、奖杯、标题**
  - 状态：`done` · 优先级：`P2` · 规模：`M` · 领域：`meta`
  - 依赖：`META-01`
  - 上游依据：META.md §1；results.js
  - 当前状态：新增 results：per-player rank、roundsPassed、victory、title 贪心分配、trophies、reward、score 字段；MatchSimulator.finish 生成完整结算。
  - 验收：
    - [ ] roundsPassed/奖励
    - [ ] titleRule
    - [ ] trophies
    - [ ] 结算视图

- [x] **META-12 — m.result 结算与 replay**
  - 状态：`done` · 优先级：`P2` · 规模：`M` · 领域：`meta`
  - 依赖：`META-11`, `SIM-33`
  - 上游依据：META.md §1；results.js
  - 当前状态：新增 ReplayRecorder 与 build_match_result：m.result 字段 seed/version/mode/stage/boss/victory/roundsPassed/hidden/players/replay；每 3 tick 记录快照帧，Finish 输出。
  - 验收：
    - [ ] seed/version/stage/boss/players 行
    - [ ] victory/roundsPassed
    - [ ] replay 帧
    - [ ] 与服务器 m.result 字段对齐

- [x] **META-14 — 多人房间、座位、版本切换**
  - 状态：`done` · 优先级：`P2` · 规模：`XL` · 领域：`meta`
  - 依赖：`META-01`
  - 上游依据：META.md §1；lobby.js
  - 当前状态：新增 RoomManager/Room/Seat：创建、加入、观战、准备、开始、版本投票、断线重连窗口、public 快照；MatchSimulator.from_room 从房间生成对局。
  - 验收：
    - [ ] 座位/准备/开始
    - [ ] 版本投票
    - [ ] 观战
    - [ ] 房间状态

- [x] **DATA-03 — 0.4.0 新字段/规则迁移**
  - 状态：`done` · 优先级：`P2` · 规模：`M` · 领域：`data`
  - 依赖：`META-08`, `META-10`
  - 上游依据：DATA.md 0.4.0 字段；config.version.rules
  - 当前状态：新增 data.rules：读取 config.version.rules（equipHand/bondDraw）；Inventory 按 equipHand 决定装备区；BondSystem 使用规程 core 分组；skill_command_rows 校验 61 bands / 74 rows；validate_effect_schema 校验 effectType 与 buffs。
  - 验收：
    - [ ] equipHand 装备区
    - [ ] bondDraw 规程分组
    - [ ] skillInfoDataDict 61 策略
    - [ ] 新效果字段覆盖

- [x] **DATA-04 — 版本数据构建/固定 commit 与可复现**
  - 状态：`done` · 优先级：`P2` · 规模：`M` · 领域：`data`
  - 依赖：无
  - 上游依据：tools/versions/*.mjs；DATA.md pins
  - 当前状态：新增 data.manifest：记录版本、源 commit pin、16 个数据文件 SHA256/大小/行数；scripts/check_data_manifest.py 可 --write 与校验；docs/backlog/data-manifest.json 已生成并通过本地校验。
  - 验收：
    - [ ] 记录每个版本的 commit pin
    - [ ] 校验 SHA/记录数
    - [ ] 更新检查报告来源
    - [ ] 缺失数据有明确提示

- [x] **DATA-05 — 当前规程知识库导入**
  - 状态：`done` · 优先级：`P2` · 规模：`S` · 领域：`data`
  - 依赖：无
  - 上游依据：knowledge import-stronghold
  - 当前状态：已导入 act3autochess@V3_1_1 的 2128 实体/2626 关系。
  - 验收：
    - [ ] 重复导入幂等
    - [ ] 版本标签为 act3autochess@V3_1_1
    - [ ] 实体/关系计数可核对

- [x] **OBS-01 — 真实服务器 match seed 捕获**
  - 状态：`done` · 优先级：`P2` · 规模：`S` · 领域：`obs`
  - 依赖：`GEN-01`
  - 上游依据：Match.js battlePrefix；results.js seed
  - 当前状态：TrainingStep 增加 battle_id/match_seed；sandbox_train 从 lastResult.battleId 用 seed_from_battle_id 解码 base36 seed 并写入轨迹；GameState 同步记录 battle_id/match_seed；m.result.seed 已在 meta.results 输出。
  - 验收：
    - [ ] 从 battleId 前缀 base36 解码 seed
    - [ ] 写入 trajectory metadata
    - [ ] 结算 m.result.seed 可读取
    - [ ] 与生成器对拍

## P3（4 项）

- [x] **META-13 — Bot、AI 托管、掉线与重连**
  - 状态：`done` · 优先级：`P3` · 规模：`L` · 领域：`meta`
  - 依赖：`META-01`
  - 上游依据：META.md §1.3
  - 当前状态：新增 meta.bots：BotController 选策略/机变卡/商店槽；MatchPlayer 增加 connected/last_seen/ai_takeover；MatchSimulator 支持 set_connected/takeover、掉线自动 info/band/sp/prep、600 秒重连窗口。
  - 验收：
    - [ ] AI 队友
    - [ ] 掉线自动 ready
    - [ ] AI 接管
    - [ ] 重连窗口

- [x] **META-15 — 快照、事件流、回放与确定性**
  - 状态：`done` · 优先级：`P3` · 规模：`M` · 领域：`meta`
  - 依赖：`SIM-33`, `META-01`
  - 上游依据：SIM.md §1.3、§9
  - 当前状态：新增 meta.replay：EventStream、MatchRecorder、ReplayBundle；MatchSimulator 每 3 tick 快照、record_event/drain_events、replayId/seed/frames/events 进入 m.result；同 seed 重放快照与事件逐帧一致测试。
  - 验收：
    - [ ] 每 3 tick 快照
    - [ ] 事件 drain
    - [ ] 回放 ID/seed
    - [ ] 同输入逐帧一致

- [x] **META-16 — 0.4.x 规程房间与 MCP 协议验证**
  - 状态：`done` · 优先级：`P3` · 规模：`M` · 领域：`meta`
  - 依赖：`META-14`, `OBS-02`
  - 上游依据：stronghold-mcp；shared/versions.js
  - 当前状态：0.4.0/V3_1 已端到端跑通：room.create → room.contentReady → room.ready → room.start → INFO/BAND/CUSTOM/BATTLE_CHECK → R1 PREP/COMBAT/SETTLE → R2；随后又连续跑到 R3。2026-12-10 复验 0.4.2/V3_1_1：单人房间与双人协作房间（room.create coop + room.join）均完成 R1→R2，UNITE、双方 LP 与 kills/leaks/stats 正常。版本内容集的本地战斗 runner 会拒绝 b.start 并由服务器在 deadline 后结算，完整回合仍完成。复现脚本：scripts/verify_room_flow.py、scripts/verify_coop_flow.py；记录见 docs/verification/2026-12-10-real-server-room-coop.md。
  - 验收：
    - [ ] room.create 传 version
    - [ ] 规程 mode_single_5 房间可进
    - [ ] observation 字段对齐
    - [ ] 完整回合跑通

- [x] **OBS-02 — 0.4.0 规程 observation/版本字段**
  - 状态：`done` · 优先级：`P3` · 规模：`M` · 领域：`obs`
  - 依赖：无
  - 上游依据：META.md views；stronghold-mcp
  - 当前状态：GameState 增加 room_id/room_version/mode_id/battle_id/match_seed；stronghold mapper 读取 room.version、modeId、battle.lastResult.battleId，缺失 room.version 显式进入 missing_fields；version rules 已由 data.rules 读取。
  - 验收：
    - [ ] room.version 字段
    - [ ] 规程 modeId
    - [ ] 新字段映射
    - [ ] 缺失字段显式标记
