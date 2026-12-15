# 进度对照：规划稿 v0.2 vs 当前实现

对照文件：[`plan.md`](plan.md)。状态以代码、测试和真实服务器验证为准，不以计划文字为准。

## 1. 总览

| 规划阶段 | 规划目标 | 当前状态 | 关键差距 |
|---|---|---|---|
| 阶段 0 | 沙盒字段、敌人属性、schema、MCP demo | ✅ 基本完成（数据默认 0.4.0 / 规程） | 0.3.3 已完成 PRTS 字段级核对；0.4.0 数据/更新检查已接入，效果迁移进行中 |
| 阶段 1 | Python 模拟器 + 训练闭环 + 校准 | 🟡 核心、数值效果、敌人技能/状态已跑通，校准部分通过 | 召唤/元素/弹道/伤害结构未校准 |
| 阶段 2 | 知识库 + 决策层 + LLM 理由 | 🟡 知识库/规则候选 | LLM/RAG 未接入，建议质量未量化 |
| 阶段 3 | PC 截图 + OCR + Raw Input | ⛔ 仅接口/坐标/命中测试 | 截图、OCR、Raw Input 未实现 |
| 阶段 4 | 实时辅助 MVP | ⛔ | 依赖阶段 3 |
| 阶段 5 | 覆盖窗口/策略网络/扩展 | ⛔ | 条件触发 |

## 2. 阶段 0：可行性确认与数据准备

规划交付物：

- 数据字段清单
- 敌人属性计算表
- schema v0.1
- MCP 连通 demo

当前：

- ✅ `stronghold-mcp` MCP stdio 已连通，10 个工具。
- ✅ 本地 Stronghold-Protocol 0.3.3 真实服务器：建房、开局、准备、作战、结算、下一回合。
- ✅ schema 已到 v0.2，覆盖状态/动作/敌人/波次/训练轨迹。
- ✅ 真实 `enemies.json` + `config.json` 回合倍率读取：
  `enemy_1007_slime` 第 1 回合 HP 412.5 / ATK 91，与 observation `413/91` 一致。
- ✅ 真实字段映射：`deploy_cap`、`field.region`、`deploy_melee/ranged_only`、手牌装备、`sold`、`active`、`at_s/fly`、`hand_free`、`can_ready`。
- ✅ PRTS 0.3.3 核对：同赛季存档 + 技能表 + 敌人表；638 条技能数值 0 差异，10/10 领袖血池一致，249 个敌人仅 2 项 `massLevel` 待确认。
- ✅ 版本化数据读取：默认 `act3autochess@V3_1_1`（0.4.2 / 规程·序列Ⅰ 调整1），保留 `act3autochess@V3_1`（0.4.0）与 `act2autochess@V2_2`（0.3.3）历史基线；`data versions` / `data check-update` 可检查本地与官方赛季。
- ✅ 官方出怪生成器：Python 实现 match seed → setup → schedule → pick → 占位符替换，act2/act3 各 15 回合与 JS 对拍一致。
- ✅ P0 战斗机制：22/24 完成。30Hz 完整帧顺序、Hook Bus、四类伤害与限伤/生命流失、地形与部署合法性、多地图寻路、敌人远程弹道/前摇/channel、完整索敌、阻挡与释放、重量与推拉、SP/技能触发/runtime kind、62 个子职业、142 个干员 kit 与 smoke；DATA-02 敌人技能已完成，剩余 DATA-01 blackboard 长尾（partial）。
- ✅ P1 全部完成（24/24）：SIM-05 地图装置、SIM-08 可选中、SIM-10 穿透/暴击/闪避/格挡、SIM-11 护盾/伤判链、SIM-12 治疗/孤立、SIM-14 状态叠加、SIM-15 元素 gauge、SIM-19 技能结束、SIM-22 Token、SIM-25 技能调度、SIM-26 形态切换、SIM-27 死亡爆炸/分裂/召唤、SIM-28 敌人光环/区域伤害、SIM-29 恐惧/诱导/隐匿恢复/传送、SIM-31 投射物/回环、SIM-32 DP 经济与再部署、SIM-33 战斗结果统计、GEN-05 悬赏敌人、META-01 Match 状态机、META-02 策略指令、META-03 机变、META-04 悬赏/商店/战术决策、TEST-04 覆盖阈值。
- ✅ Meta 与多人玩法：META-05..12/14、SIM-30/34/35/36 已完成。
- ✅ 剩余收尾：OBS-01/02、DATA-02/03/04、META-13/15/16 已完成；DATA-01 仍为 partial（V3_1_1 覆盖 360 unsupported / 675 条，bond/damage 各 4 个 unsupported）；总进度 68/69。
- 🟡 DATA-01 工作队列（2026-12-12）：720 keys / 2301 entries 已全部分配到 15 WP / 80 批次，并写入 80 项任务清单；当前 11/80 批次完成，五层子智能体探针通过（DEPTH5_OK），编排协议见 `docs/agent-orchestration.md`。
- ✅ 0.4.0 规程房间已端到端跑通：room.create(version) → room.contentReady(cs) → ready/start → INFO/BAND/CUSTOM/BATTLE_CHECK → R1 PREP/COMBAT/SETTLE → R2；详见 `docs/verification/2026-11-24-final-gaps.md` 与 `scripts/verify_room_flow.py`。
- ✅ 真实服务器复验（2026-12-10）：0.4.0/V3_1 与临时完整 0.4.2/V3_1_1 的单人、双人协作房间均完成 R1 → R2；新增 `scripts/verify_coop_flow.py`，详见 `docs/verification/2026-12-10-real-server-room-coop.md`。

验收：

1. ✅ 读取一局状态并输出合法动作（真实 `g.buy` 资金 4→2，槽位售出）。
2. ✅ 对敌人计算当前回合生效血量（真实数据，412.5/91）。

## 3. 阶段 1：本地模拟器与训练闭环

规划要求：

- 确定性帧步进：路径、阻挡、索敌、干员输出、位置/朝向、漏怪扣血。
- 动态敌人属性。
- 动作空间与决策轨迹。
- 用训练房校准。
- 运行多局分析失败模式。

当前：

- ✅ Python 确定性核心 v0.2：多路径、spawn、block 容量、目标选择、物理/法术/真伤、HP、漏怪、固定时间步；天赋/装备/盟约数值与选中技能已进入引擎。
- ✅ 真实 observation → `SimScenario`（lane、range、hp_now/atk_now、技能/天赋/装备/盟约/策略）。
- ✅ `ActionTypeBandit` + JSONL 轨迹 + 2 回合真实训练 smoke test。
- ✅ 30 个固定种子、每个 84 个候选部署的反事实评估；`--no-effects` 可跑基线。
- ✅ 全量数据读取：266 干员、249 敌人、115 装备、23 盟约、10 领袖、38 波次、13 关卡、249 特性、40 策略、361 效果、22 召唤物。
- ✅ PRTS 数据核对：`ark-gamer data audit-prts`；结论 `warn`，仅有 `egirShip` 描述与 2 项 `massLevel` 待确认。
- ✅ 知识库导入 1671 实体/2223 关系（含技能 285、效果 361、驻防 249、波次 38、关卡 13）。
- 🟡 真实完整对局尝试：第一次连续跑到第 5 回合（2/3、10/10、8/8、11/11、20/20）；第 5 回合后进入 `SP_DRAFT`，旧脚本未处理，已补 `g.choice`。第二次因旧房间/请求超时未形成有效 14 回合。
- 🟡 离线 14 回合战斗链：8 名 6 阶干员、真实生命 28 时第 9 回合归零；压力生命 999 可完成全部 14 个 wave（含第 14 回合 Boss），但后期漏怪极大（第 12/13 回合 50/59 漏）。瓶颈是固定阵容的阻挡/索敌/漏怪控制。
- ✅ 多干员/多路径/不同 gate（效果开启）：wave1 单路线 6/6；wave5 lower 9/32、upper 14/32、split 14/32、4 干员 16/32；仍有 7–13 个敌人存活。
- ✅ 与真实同回合战斗对比：baseline 4/5、effects 5/5，真实 5/5；effects 漏怪 0、扣血 0。
- 🟡 校准部分通过：自动施法 predictions arts 5319/phys 2059，真实 arts 3354/phys 5544；手动开启时间扫描最优 35s，arts 2901.6/phys 4429，误差从 5450 降到 1567，但仍是诊断拟合。
- 🟡 30 个固定种子：effects 下 rule/planner 均 5.0、无区分度；baseline 下 rule 4.0、planner 5.0、改进率 1.0。说明效果生效，但 wave1 太简单。
- 🟡 4 干员（16/32）优于 2 干员 lower（9/32），但与 split（14/32）接近；lower/upper 仍未解决，不能作为真实通关结论。
- ✅ 数据已实际进入引擎：雷蛇「反击电弧」、战术防御、装备/盟约数值、敌人技能与眩晕状态均有 `applied_effects` 记录。
- ✅ 效果覆盖记录（0.3.3）：924 个键/4422 条；supported 227 键/1996 条，partial 117/761，unsupported 580/1665。
- ✅ 效果覆盖记录（当前规程 V3_1_1）：1307 个键/5516 条；key 级 supported 582/3189、partial 368/1642、unsupported 333/630；来源级实际执行 3515/5516，partial 778，unsupported 1222，not_applicable 1。已批量收口敌人 P0 运行时消费者，并确认干员技能通用控制概率、HP 比例、持续时间、范围、溅射倍率和投射物运动参数的记录级消费；新增来源级效率指标，避免混合来源导致 key 数变化被低估。当前按语义家族而非单 key 推进，暂缓无运行时证据的 WP13/WP14 长尾。详见 [`backlog/data01-convergence-plan.md`](backlog/data01-convergence-plan.md) 与 [`backlog/coverage-domains.json`](backlog/coverage-domains.json)。
- ✅ 已新增父级 coverage 审计：当前识别 38 个 mixed incomplete keys、442 个有源码引用候选、51 个高影响候选；源码引用不自动等于运行时支持，必须逐记录验证。审计结果见 [`backlog/coverage-audit.json`](backlog/coverage-audit.json)。
- 🟡 召唤、元素 gauge、地图装置、弹道和多段伤判链已接入；持续地形（blower/mire/coldWind）与 turret 攻击仍是长尾。
- ❌ 没有可用 `train=True` 秒算训练房；真实训练用普通 solo 房间，每回合约 30–60 秒。

规划验收“误差可接受”**部分达成**：同回合击杀/漏怪/扣血已一致，但伤害结构与技能时机仍有明显误差。当前训练反馈仍使用上游 JS sim；Python core 作为反事实评估与后续替代基础。

## 4. 阶段 2：知识库与决策层

当前：

- ✅ SQLite 版本化实体/关系库、关系子图、CLI 检索。
- ✅ 规则候选 + 硬约束 + 排序 + 真实波次 HP/ATK 理由。
- ✅ 真实经济价格、可部署格、手牌槽位、`can_ready` 约束。
- ✅ 已导入真实 0.3.3 干员/盟约/装备/技能/效果/驻防关系；默认示例 seed 仍保留给 CLI 演示。
- ❌ LLM 理由生成未接入；没有 RAG/关系子图进入提示词。
- ❌ 建议质量未量化；没有玩家采纳率/一致率数据。

## 5. 阶段 3–5

| 能力 | 当前 |
|---|---|
| PrintWindow / DXGI / mss | mss 基础后端 + 接口；PrintWindow/DXGI 未实现 |
| OCR / 模板匹配 | 只有协议；未实现 PaddleOCR/RapidOCR/OpenCV |
| Raw Input | 协议；未实现监听 |
| 坐标转换/命中测试 | 已实现 |
| 增量同步 | 保守状态机；未实现事件 reducer |
| 透明覆盖窗口 | 无 |
| 实时辅助 MVP | 无 |

## 6. 与规划稿的关键差异

1. **训练反馈来源**：规划希望本地 Python sim；当前实际训练使用上游 JS sim，Python core 只做到击杀/漏怪/扣血同回合一致，伤害结构未校准。这是当前最大的技术债。
2. **“完整版本”**：当前 core 已覆盖数值效果、选中技能、敌人技能、常见状态、召唤物、元素爆发、弹道、地图装置与 Match/draft 状态机，但持续地形、部分特殊指令和 DATA-01/02 长尾仍需补齐，不能宣称游戏级保真。
3. **训练房**：规划中的 `train=True` 秒算训练房在 0.3.3 实测不可用；真实回合按 realtime 跑。
4. **LLM**：规划决策层为 LLM+RAG；当前只有规则+bandit，LLM 是下一步。
5. **PC 端**：规划阶段 3 的视觉/行为链路基本未开始，只有基础设施。

## 7. 当前验证基线

```text
pytest: 745 passed（安装上游 0.4.2 V3_1_1 数据后）
ruff check: All checks passed
ruff format --check: 241 files already formatted
mypy (simulator/data/meta modules): Success
```

本地检查全部通过；GitHub Actions 结果需在远端运行完成后确认。

官方版本核对（2026-12-02）：官方 `act3autochess@V3_1_1`，本地 `act3autochess@V3_1`，
结论 `data-mismatch`（chess 310/312、effects 465/467）；上游 `v0.4.1` 尚未重新生成
`V3_1_1` 数据。详见
[`verification/2026-12-02-version-check.md`](verification/2026-12-02-version-check.md)。

官方版本更新（2026-12-10）：上游 `v0.4.2` 已提供 `act3autochess-v3_1_1` 生成数据；
本地已导入并切换默认版本，`data check-update` 结论 `current`（312/467 全部一致）。
三段版本号解析与比较已修复。详见
[`verification/2026-12-10-v3_1_1-update.md`](verification/2026-12-10-v3_1_1-update.md)。

基础伤害矩阵（2026-12-02）：用上游 JS `makeBattle(content:'none')` 对拍 18 个场景，
修复敌人移速漏乘 `MOVE_SCALE=0.5` 与链术师弹射/减速；18/18 在容差内，15/18 完全一致，
总绝对伤害误差 2229.7 → 425.5。

技能/天赋矩阵（2026-12-02）：上游 `content:'generic'` + 木桩，双方自动施法；
5/5 在容差内，3/5 完全一致，总绝对伤害误差 1114.0。自动施法按
「技能范围出现敌人或受击」触发，需要目标的技能无敌人时不释放。

装备/盟约矩阵（2026-12-02）：上游 `content:'full'` + generic kit；
7/7 在容差内，4/7 完全一致，总绝对伤害误差 3460.4。修正了 ATK% 逐项相乘的
问题，改为官方「相加」规则 `(base + flat) × (1 + Σpct)`。阻挡归零
（`block_cnt: 0`）已核实并由 `tests/test_block_zero.py` 锁定。

Boss 流程（2026-12-03）：`BossEncounter` 按 `bosses.json.templates` 选波，
`scripts/verify_boss_flow.py` 已跑出真实 Boss 承伤 1488.6、池 707261/708750；
奇美拉激活/污染光环已接入，其余 Boss 技能仍待逐 Boss 移植。详见
[`verification/2026-12-02-damage-calibration.md`](verification/2026-12-02-damage-calibration.md)。

真实服务器：Stronghold-Protocol 0.3.3 + stronghold-mcp `c94612b`（0.1.0）+ `stronghold-agent` 插件。

PRTS 核对：`alliance_2nd_p2.json`（act2autochess V2_2）+ `skill_table` + `enemy_database`；结果 `warn`，详见 [`verification/2026-11-22-prts-audit.md`](verification/2026-11-22-prts-audit.md)。

版本化更新：默认 `act3autochess@V3_1`，保留 `act2autochess@V2_2`；`data versions` / `data check-update` 见 [`verification/2026-11-22-versioning.md`](verification/2026-11-22-versioning.md)。

上游机制差距：战斗引擎、Match/经济、出怪种子、子职业、元素、召唤/地图装置等清单见 [`verification/2026-11-22-upstream-gap.md`](verification/2026-11-22-upstream-gap.md)；可逐项实现的 69 项任务见 [`backlog/missing-mechanics.md`](backlog/missing-mechanics.md)。

## 8. 建议的下一优先级

1. **校准伤害结构**：用真实逐秒/逐单位数据修正技能开启时机、持续时间和目标选择。
2. **逐个敌人校准技能/状态**：当前已有通用敌人技能/眩晕模型，但不是每个敌人的完整 AI。
3. **补召唤/元素/弹道/地图装置**：这些仍是 unsupported 的大类。
4. **多干员/多路径场景**：wave1 已无区分度，改用 wave5 或更高难度；再做 20–50 episode 稳定性评估。
5. **0.4.0 字段/规则对比**：已完成数量/ID 隔离，下一步做字段级迁移评估。
6. **LLM 理由**：接本地 LM Studio/Ollama，只解释候选，不产生非法动作。
7. **PC 端阶段 3**：先做一个高价值场景的截图+OCR+Raw Input 端到端原型。
