# 架构与模块边界

本文说明代码如何分层、数据契约在哪里、哪些部分仍是占位实现。规划背景见 [`plan.md`](plan.md)。

## 1. 目标与非目标

目标：

- 沙盒中完整复现休整期与作战期，用模拟结果作为训练反馈。
- PC 端只读同步局面，向玩家输出可解释建议。
- 位置与朝向作为一等决策变量。
- 知识库、模拟器规则、识别 ROI 都带版本。

非目标（当前阶段）：

- 不代替玩家操作，不向官方客户端发送输入。
- 不在模拟器未校准前输出“看起来合理”的战斗结果。
- 不在阶段 0 引入图数据库、向量库或复杂策略网络。

## 2. 分层

```text
schemas/          数据契约（无业务依赖）
simulator/        敌人属性计算 + 战斗模拟边界
knowledge/        版本化实体/关系库
decision/         特征 → 候选 → 硬约束 → 排序
sandbox/          stronghold-mcp observation/action 适配
pc/               截图、坐标、命中测试、视觉锚定、增量同步边界
presentation/     终端呈现
cli.py            组合根
```

依赖方向：

```text
cli ──► sandbox ──► schemas
 │        │
 ├──────► decision ──► schemas
 ├──────► simulator ──► schemas
 ├──────► knowledge ──► schemas
 └──────► presentation ──► decision / schemas
```

`schemas` 不导入任何其他业务包。适配器只负责“外部数据 ↔ `GameState` / `Action`”，决策层不感知数据来源。

## 3. 模块职责

| 模块 | 职责 | 当前状态 |
|---|---|---|
| `schemas/state.py` | 统一状态帧、棋子、商店、盟约、装备、波次 | 可用 |
| `schemas/action.py` | 判别联合动作；支持位置与朝向 | 可用 |
| `schemas/enemy.py` | 敌人基础属性、倍率表、绝对覆盖 | 可用 |
| `schemas/simulation.py` | 模拟结果、击杀/漏怪事件、校准记录 | 可用 |
| `simulator/enemy_stats.py` | 生效属性计算与解释行 | 可用 |
| `simulator/engine.py` | `BattleSimulator` 协议与显式占位实现 | 阶段 1 |
| `simulator/deterministic.py` | Python 确定性核心：阻挡/索敌/基础伤害/漏怪 + 数值效果/技能 | 可用；击杀校准，伤害结构待校准 |
| `simulator/effects.py` | 真实数据 `bb` → 引擎效果 | 可用 |
| `simulator/scenario.py` | 战斗场景模型 | 可用 |
| `simulator/stronghold_scenario.py` | 真实 observation → 场景 | 可用 |
| `simulator/evaluation.py` | 候选部署反事实评估 | 可用 |
| `simulator/reference.py` | Node 参考模拟桥 | 阶段 1 |
| `sandbox/stronghold.py` | observation 映射、动作翻译 | 可用；已对真实 0.3.3 服务器验证准备期 |
| `sandbox/mcp_transport.py` | MCP stdio 客户端（可选依赖） | 已对真实 stronghold-mcp 验证 |
| `sandbox/mcp_protocol.py` | room.create payload 与 0.4.0 version 能力校验 | 可用；MCP 本身未声明 version |
| `data/stronghold_data.py` | 版本化 `enemies.json`/`config.json` → `EnemyCatalog`；全量 `StrongholdData` + 知识库 bundle | 可用（默认 act3，兼容 act2） |
| `data/rules.py` | 0.4.0 `config.version.rules`、61 策略/74 command row、effect schema 校验 | 可用 |
| `data/manifest.py` | 版本数据 SHA256/行数/commit pin 与校验 | 可用 |
| `data/versions.py` | 赛季/子版本检测、模式解析、数据目录发现 | 可用 |
| `data/update_check.py` | 本地数据 vs 官方 `activity_table.json` 更新检查 | 可用 |
| `data/source_audit.py` | 0.3.3 ↔ PRTS 同赛季字段级核对 | 可用（仅 act2） |
| `simulator/wave_scenario.py` | 真实 wave/routes/spawns → 多路径场景；支持 match seed 生成器 | 可用 |
| `simulator/enemy_generator.py` | match seed → setup/schedule/picks → 占位符替换 | 可用（act2/act3 对拍） |
| `simulator/battle_grid.py` | stages.json 地形、可部署/可通行、官方 groundPaths + SPFA fallback | 可用（基础） |
| `simulator/professions.py` | 子职业特质表：62 个 subProfession，含对空/地面、溅射、治疗、自愈、闪避等 | 可用（长尾 partial） |
| `simulator/hooks.py` | 战斗 Hook Bus（优先级/取消/payload/owner） | 可用 |
| `simulator/multiplayer.py` | 多玩家场地、左右半场、共享 composition、LP/漏怪归属 | 可用 |
| `simulator/unite.py` | 联防 helper 选择、合并场地、损失归属 | 可用（简化放置） |
| `simulator/boss.py` | Boss 部件、共享血池、配对、Final Assault 场地 | 可用（模板对拍待补） |
| `meta/match.py` | Match 状态机、计时器、draft、房间对局、Boss/Overtime | 可用 |
| `meta/economy.py` | 收入、pending funds、商店、刷新/冻结/升级/买卖 | 可用 |
| `meta/pool.py` | 共享干员池、装备池、copy-weighted roll、债务 | 可用 |
| `meta/inventory.py` | 手牌/装备区/board/temp、合成与溢出 | 可用 |
| `meta/bonds.py` | 盟约计数、tier、layers、灰禁/分组 | 可用 |
| `meta/loadout.py` | 干员持有、技能/模组、潜能/等级、自选名额 | 可用 |
| `meta/items.py` | 装备穿戴、consume_on_equip、退回、合成 | 可用 |
| `meta/results.py` | m.result、rank、title/trophy/reward、replay | 可用 |
| `meta/rooms.py` | 房间、座位、准备、观战、版本投票、重连 | 可用（无网络层） |
| `meta/bots.py` | Bot 策略/机变/商店选择、AI 托管 | 可用 |
| `meta/replay.py` | 快照、事件流、replay bundle、确定性对拍 | 可用 |
| `simulator/kits.py` | 干员 Kit 注册表（按 charId）：天赋/技能/攻击 proc | 首批 14 个 |
| `simulator/token_spawns.py` | 技能召唤物规则：skill_start/skill_end/attack、位置与真实 token 属性 | 5 个示例 |
| `training/bandit.py` | 动作类型奖励加权策略 | smoke test |
| `training/trajectory.py` | 训练轨迹 JSONL | 可用 |
| `decision/features.py` | 决策特征 | 可用 |
| `decision/candidates.py` | 规则候选生成 | 阶段 0 启发式 |
| `decision/rules.py` | 硬约束与经济假设 | 可用，费用待校准 |
| `decision/pipeline.py` | 过滤、排序、去重展示 | 可用 |
| `knowledge/store.py` | SQLite 实体/关系/版本检索 | 可用 |
| `pc/geometry.py` | 物理/逻辑坐标转换 | 可用 |
| `pc/input.py` | UI 矩形命中测试与点击语义化 | 可用 |
| `pc/capture.py` | mss 客户区截图；PrintWindow 占位 | 部分 |
| `pc/vision.py` | 模板/OCR/锚定协议 | 阶段 3 |
| `pc/sync.py` | 保守增量同步状态机 | 阶段 3 |
| `presentation/terminal.py` | Rich 表格输出 | 可用 |

## 4. 统一状态帧

`GameState` 是唯一跨层状态契约，关键字段：

- 阶段/回合/剩余时间；
- 资金、等级、生命、部署数/上限；
- 刷新/升级实际价格、最大等级、免费刷新；
- 商店、手牌、场上棋子（含 `row/col/direction`）；
- 可部署格（近战 / 仅远程）；
- 手牌空位、是否可就绪；
- 盟约实时层数与 `active` 状态、装备、策略；
- 下一波敌人基础/生效 HP、ATK、防御、抗性、移动方式；
- 下一波敌人、玩家列表；
- 来源、数据版本、观察时间、revision；
- 置信度与缺失字段。

不变量：

- 场上棋子必须有位置和朝向；
- 手牌棋子不得带位置；
- 同一格不能有两个棋子；
- 棋子 uid 在全局唯一；
- 棋盘边界已知时，场上位置必须在边界内；
- 商店可用槽位唯一。

PC 端状态字段不完整时，适配器应写入 `missing_fields` 并降低 `confidence`，而不是猜测。

## 5. 动作与适配

统一动作：

| 动作 | 关键字段 | stronghold 映射 |
|---|---|---|
| `buy` | `slot` | `g.buy {slot}` |
| `sell` | `operator_id` / `piece_uid` | `g.sell {uid}` |
| `refresh` | — | `g.refresh` |
| `level_up` | — | `g.levelUp` |
| `equip` | `equipment_id` / `item_uid`, `operator_id` / `target_uid` | `g.equip {itemUid,targetUid}` |
| `deploy` | `piece_uid`, `position`, `direction` | `g.move {uid,to:{area:"board",row,col},dir}` |
| `move` | `piece_uid`, `position`, `direction` | 同上 |
| `retreat` | `piece_uid`, `hand_index?` | `g.move {uid,to:{area:"hand",...}}` |
| `end_preparation` | — | `g.ready {ready:true}` |

动作翻译层要求沙盒 uid；因此决策前必须消费最新 observation。PC 端没有 uid 时，动作保留 `operator_id`，由 PC 适配器在阶段 3 解决。

## 6. 敌人属性计算

生效属性：

```text
value = override
      if override exists
      else base * difficulty * mode * players * profile_custom * request_custom
```

说明：

- `request_custom` 只作用于 HP/ATK/DEF/RES，不改变攻击间隔与移速。
- `res` 最终上限 100。
- 缺少难度/模式/人数键时显式报错，不回退默认值。
- 每次输出保留综合倍率、覆盖字段与 data version，便于复核。

示例：

```powershell
ark-gamer enemy stats --id enemy.example.husk --difficulty hard --mode challenge --players 2 --custom 1.1
```

## 7. 模拟器边界

阶段 0/1 不伪造战斗结果：

- `DeterministicBattleSimulator` 实现阶段 1 核心（路径/阻挡/基础伤害/漏怪）与真实数据中的数值效果/选中技能；敌人技能、异常状态和非数值效果未建模。
- `PlaceholderSimulator` 仍保留，用于显式表示“没有可用模拟器”。
- `NodeReferenceSimulator` 只保留接口，不调用未锁定版本的 Node 代码。
- 真实训练反馈目前以上游 JS sim 为准；Python core 同回合 baseline 4/5、effects 5/5，伤害结构仍偏离，未达到替换门槛。
- 模拟器接入后，`SimulationResult` 必须包含 `simulator_version`、`fidelity`、`seed` 与警告。
- 校准记录 `CalibrationRecord` 对比预测与实际漏怪/扣血。

这样做是为了保护训练反馈：一个未校准但“看起来合理”的结果，比显式失败更危险。

## 8. 沙盒数据流

```text
stronghold-mcp
  └─ stronghold_observe (detail=full)
       └─ map_stronghold_observation
            └─ GameState
                 ├─ DecisionPipeline → ScoredAction
                 └─ to_stronghold_action → stronghold_action {type, fields}
```

阶段 0 明确不支持增量 observation；遇到 `unchanged` 会报错并要求全量重取。`StrongholdAdapter.observe` 默认传 `resync: true`，避免同一阶段内 MCP 自动返回增量帧。这样可以避免把局部帧误当成完整局面。

2026-11-22 已用 stronghold-mcp 的真实 observation 测试数据校准：`me.deploy_cap`、`field.region = {rows:[r0,r1], cols:[c0,c1]}`、`field.deploy_melee` / `deploy_ranged_only`、`shop.sold`、`bond.active`、`next_enemies.at_s/fly`、手牌中的 `kind:"item"` 装备。`sandbox probe` 已成功启动真实 MCP 服务；并在本地 Stronghold-Protocol 0.3.3 服务器上完成准备期观察与购买动作。详见 [`verification/2026-11-22-live-server.md`](verification/2026-11-22-live-server.md)。

## 9. PC 端数据流

```text
窗口句柄 → Win32 客户区几何
   ├─ mss/PrintWindow 截图 → ROI → 模板/OCR 锚定 → 字段
   └─ Raw Input 点击 → 屏幕坐标 → 客户区坐标 → 命中测试 → 语义事件
                                                       │
                        视觉锚定状态 + 增量事件 → 状态同步 → GameState
```

同步策略：

- 视觉锚定得到绝对状态；
- 每个语义事件先经过命中测试与规则校验；
- 无法解释的事件或界面漂移 → `SyncStatus.STALE`，要求重新锚定；
- 阶段 0/3 不实现事件 reducer 时，所有点击都被视为未解释事件。

### 阶段 0 验证（补充）

2026-11-22 已在本机 Stronghold-Protocol 0.3.3 上跑通：

```text
准备期 → 购买/部署/装备 → g.ready
→ 上游 0.3.3 战斗模拟（MCP 本地运行器，379 模块）
→ b.result / battle.lastResult
→ 真实战斗结算
→ 下一回合准备
```

同时验证真实数据：`enemy_1007_slime` 第 1 回合基础 HP 550 × 0.75 = 412.5，与 observation `hp_now=413` 一致。最小训练闭环见 [`training.md`](training.md)。

Python 确定性核心与校准、30 个固定种子评估见 [`simulator.md`](simulator.md)。当前核心已执行真实数据中的数值效果与选中技能，同回合 baseline 4/5、effects 5/5；但伤害结构和敌人技能仍未校准，暂不能替代上游 JS sim。

## 10. 失败与降级

| 场景 | 行为 |
|---|---|
| observation 缺字段 | 记录 `missing_fields`，降低 confidence，不猜测 |
| 动作缺 uid | 动作翻译报错，提示先观察 |
| 游戏拒绝动作 | `StrongholdActionError`，不静默成功 |
| 模拟器不完整/未校准 | Python core 误差大；训练反馈偏差 | 继续用上游 JS sim；补齐技能/盟约后再替换 |
| 棋盘边界未知 | 不生成部署候选，保留撤退/购买/结束等动作 |
| PC 坐标漂移 | 标记 stale，要求重新视觉锚定 |
| 知识库旧版本 | 默认只查最新版本，可显式指定版本 |

## 11. 版本基线

规划稿面向 stronghold-mcp / Stronghold-Protocol 0.3.x。上游 0.4.0 已于 2026-11-15 发布，字段与规则差异尚未锁定；见 [ADR-0003](adr/0003-upstream-version-pinning.md)。
