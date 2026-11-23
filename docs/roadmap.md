# 阶段与里程碑

规划稿见 [`plan.md`](plan.md)。本文把阶段拆成可勾选的工作项，并标注当前仓库真实状态。状态以代码和测试为准，不以计划为准。完整对照见 [`progress.md`](progress.md)。

## 1. 当前阶段：阶段 0 已验收 / 阶段 1 部分完成

阶段 0 的目标：确认沙盒字段、敌人属性来源、复刻版模拟逻辑可复用程度，并固定 schema v0.2。

### 已完成

- [x] 建立 Python 工程骨架、CI、开发文档。
- [x] 定义 `GameState` / `Action` / `EnemyDefinition` / `SimulationResult` / 知识库 schema。
- [x] 实现敌人属性计算：难度 × 模式 × 人数 × 回合 × 自定义倍率 + 绝对覆盖。
- [x] 实现 stronghold-mcp observation 映射（`stronghold_observe`，full + resync）。
- [x] 实现动作翻译（`g.buy/g.sell/g.refresh/g.levelUp/g.equip/g.move/g.ready`）。
- [x] 实现 MCP stdio 传输（可选 `mcp` 依赖）。
- [x] 规则候选生成 + 硬约束 + 排序 + 终端呈现。
- [x] 版本化 SQLite 知识库与关系子图。
- [x] PC 端坐标转换、命中测试、截图接口、保守增量同步状态机。
- [x] 176 项单元/CLI 测试通过；ruff 检查通过。
- [x] `sandbox probe` 已对真实 stronghold-mcp 验证 stdio 传输与 10 个工具。
- [x] 在本地 Stronghold-Protocol 0.3.3 服务器上验证完整准备期 + 作战 + 结算 + 下一回合。
- [x] 战斗模拟：`stronghold-agent` 插件 + MCP 本地战斗运行器已加载 0.3.3 sim。
- [x] 真实数据读取：`enemy real` 读取 `enemies.json` + `config.json` 回合倍率。
- [x] 决策建议接入真实 `next_enemies.hp_now/atk_now`。
- [x] 最小训练闭环：2 回合轨迹 + 战斗奖励 + `ActionTypeBandit` 权重更新。
- [x] 对照真实 observation 形状校准字段映射（`deploy_cap`、`field.region`、手牌装备、`sold`、`active`、`at_s/fly`、可部署格、`hand_free`、`can_ready`）。

### 阶段 0 收尾核对

- [x] 版本化基线：默认数据版本切到 `act3autochess@V3_1`（上游 0.4.0 / 规程），保留 `act2autochess@V2_2`（0.3.3）历史基线；新增 `data versions` / `data check-update`。
- [x] 导出真实 `enemies.json` / `bosses.json` 字段清单，并与 PRTS 核对：10/10 领袖血池一致，249 个敌人 2 项 `massLevel` 待确认。
- [ ] 建立完整的“基础值 + 难度/模式/人数/回合修正”计算表（基础 loader 已具备）。
- [ ] 确认复刻版战斗模拟代码的复用方式：直接调用 / 参考重写 / Node 子进程（当前用 Node/MCP）。
- [ ] 冻结 schema v0.2，并记录一次完整对局的状态帧样本（脱敏）。

阶段 0 验收判据：

1. 能在沙盒中读取一局状态并输出一个合法动作。
2. 能对一种敌人计算出当前难度下的生效血量。

第 1 条已在本地 Stronghold-Protocol 0.3.3 真实服务器上验证（准备期 + 购买 + 完整作战回合）；第 2 条已用真实 `enemy_1007_slime` 验证：第 1 回合 HP 412.5 / ATK 91，与服务器 `hp_now=413` / `atk_now=91` 一致。

### 验证记录（2026-11-22）

详见 [`verification/2026-11-22-stronghold-adapter.md`](verification/2026-11-22-stronghold-adapter.md)、[`verification/2026-11-22-live-server.md`](verification/2026-11-22-live-server.md) 与 [`training.md`](training.md)。

- `stronghold-mcp` 上游单测：228 pass / 2 fail / 1 skipped。2 个 fail 是 Windows 临时目录 rename EPERM，属于上游测试环境问题；1 个 skip 需要游戏源码。
- `ark-gamer sandbox probe --command node --arg .external/stronghold-mcp/mcp/index.js`：成功列出 10 个 MCP 工具。
- 本地 Stronghold-Protocol 0.3.3：建房、开局、INFO_CHECK、BAND_DRAFT、第 1 回合准备、购买/部署/装备、作战、真实战斗结算、第 2 回合准备。
- 战斗结果示例：`cleared 3/3`、`cleared 5/5`、`cleared 8/8`；也出现过漏怪导致扣血的回合，说明结果由真实模拟决定。
- 真实数据：`enemy_1007_slime` 第 1 回合 HP 412.5 / ATK 91，与 observation 一致。
- 最小训练：2 个 episode 写入 `trajectory.jsonl`，按战斗奖励更新策略；策略质量尚未评估。
- 无游戏服务器时 `sandbox observe` 返回 `connect ECONNREFUSED`，无 traceback。
- PRTS 同赛季数据核对：266/266 干员、115/115 装备、40/40 策略、23/23 盟约、10/10 领袖、361/361 效果；638 条技能数值 0 差异；敌人仅 2 项 `massLevel` 待确认。详见 [`verification/2026-11-22-prts-audit.md`](verification/2026-11-22-prts-audit.md)。

## 2. 阶段 1：本地模拟器与沙盒训练闭环

- [x] 实现本项目 Python 确定性帧步进核心：路径、阻挡、索敌、基础输出、位置/朝向、漏怪扣血。
- [x] 接入动态敌人属性（真实 `enemies.json` + `config.json` 回合倍率）。
- [x] 实现动作空间与决策轨迹记录（`Action` + `TrainingStep` + JSONL）。
- [x] 用上游 0.3.3 战斗模拟跑通真实回合并记录战斗结果。
- [x] 用同一回合真实 observation + battle result 校准 Python core：baseline 4/5、effects 5/5，真实 5/5；伤害结构仍待校准。
- [x] 运行 2 个真实回合 smoke test（训练闭环链路可用）。
- [x] 运行 30 个固定种子 episode 的反事实部署评估（84 候选/回合）。
- [x] 全量真实数据读取与知识库导入（1671 实体/2223 关系，含技能/效果/驻防/召唤物）。
- [x] 多干员/多路径/不同 gate 场景（wave1/wave5，lower/upper/split）。
- [x] 从真实数据执行天赋/装备/盟约数值与选中技能（`simulator/effects.py`）。
- [x] 敌人技能/天赋数值与 stun/freeze/sleep/fear 状态的最小模型。
- [x] 效果覆盖扫描：supported 227 键/1996 条，partial 117/761，unsupported 580/1665。
- [ ] 补齐召唤/元素/弹道/地图装置与非数值效果，校准伤害结构。
- [ ] 在更高难度、多路径场景上重新评估策略稳定性。

验收：

- 固定局面下，本地模拟漏怪/扣血与真实结算误差可接受；
- 智能体能完成整局并记录每次决策的模拟反馈。

当前说明：Python core 已执行雷蛇「反击电弧」与战术防御，同回合 effects 为 5/5，baseline 为 4/5，真实为 5/5；击杀/漏怪/扣血一致，但伤害结构仍偏离（预测法术占比过高），因此**校准部分通过**。30 个固定种子在 effects 下全部 5.0 reward，wave1 已失去区分度；baseline 下 planner 可把 rule 的 4.0 提升到 5.0。训练反馈仍应以上游 JS sim 为准。0.3.3 服务器没有可用的 `train=True` 秒算训练房，本次使用普通 solo 房间 + realtime 战斗。

## 3. 阶段 2：知识库与决策层

- [x] 从 PRTS / 社区资料整理干员、盟约、策略、装备、技能、效果、驻防实体与关系。
- [x] 版本字段与按对局过滤的检索（0.3.3 与 0.4.0 已隔离）。
- [ ] 决策流水线接入知识检索与 LLM 理由生成。
- [ ] 在沙盒中评估建议质量。

验收：

- 建议与模拟结果的一致性可量化；
- 检索失败模式被记录并驱动知识库迭代。

## 4. 阶段 3：PC 端视觉锚定与行为追踪原型

- [ ] PrintWindow / DXGI / mss 截图与 ROI 管理。
- [ ] 干员头像模板匹配、盟约/策略/装备 OCR、字色预处理。
- [ ] Raw Input 点击捕获与客户区坐标转换。
- [ ] UI 矩形缓存与命中测试（基础已具备）。
- [ ] 选择一个高价值场景端到端验证。
- [ ] 测量识别准确率、端到端延迟、语义化成功率。

验收：

- 决策窗口内同步出“当前可选干员集合”和“已激活盟约”等最小字段；
- 驱动决策层输出建议到终端。

## 5. 阶段 4：实时辅助集成与呈现

- [ ] 统一沙盒与 PC 状态帧。
- [ ] 信息缺失时的保守建议。
- [ ] 终端/副屏建议输出（终端已有）。
- [ ] 玩家快速纠正机制。
- [ ] 评估建议采纳率、识别错误率、延迟稳定性。

验收：

- 真实对局中建议在决策窗口内显示；
- 玩家可理解理由；
- 识别错误可被人机回环纠正。

## 6. 阶段 5：迭代与扩展（条件触发）

- [ ] 评估 `Arknights_timer` 式操作日志读取。
- [ ] 知识库图结构检索。
- [ ] 模拟器保真度与性能优化。
- [ ] 透明覆盖窗口。
- [ ] 策略网络训练（奖励仍来自模拟结果）。

## 7. 里程碑

| 优先级 | 里程碑 | 完成标志 | 状态 |
|---|---|---|---|
| P0 | 沙盒连通与敌人属性计算 | 能读状态、算生效血量、发动作 | ✅ 0.3.3 全流程 |
| P0 | 模拟器校准 | 漏怪/扣血误差可接受 | 🟡 Python core 2/5 vs 真实 5/5；未通过 |
| P1 | 沙盒训练闭环 | 完成整局并记录模拟反馈 | 🟡 2 回合 smoke test |
| P1 | 知识库 v0.1 + 决策流水线 | 建议可解释、可评估 | 🟡 基础就绪 |
| P2 | PC 端最小状态同步 | 目标字段可读、延迟达标 | ⛔ |
| P2 | 实时辅助 MVP | 终端建议 + 人机回环 | ⛔ |
| P3 | 覆盖窗口与扩展 | 体验优化、信息源补充 | ⛔ |

## 8. 开放问题

- PC 端能否稳定拿到“当前可选干员集合”和“已激活盟约及层数”？
- 位置/朝向机制的模拟保真度需要达到什么水平才足以支撑训练反馈？
- 行为事件到状态增量的规则完整性如何在沙盒中系统验证？
- 建议粒度应是“选哪个”还是“各类选择的侧重与适配局面”？
- 第一版关系表检索是否足够，何时需要图结构？
- 玩家“部署决策进行中”的状态能否被及时识别？

## 9. 风险

| 风险 | 影响 | 缓解 |
|---|---|---|
| 上游版本变化（0.3.x → 0.4.0） | 字段/规则失效 | 版本锁定 + 字段清单 + 映射测试 |
| 模拟器未校准 | 训练反馈系统性偏差 | 显式失败，训练房对比 |
| 视觉识别错误 | 建议基于错误状态 | 置信度、缺失字段、人机回环 |
| 坐标偏移 | 命中测试错位 | 物理/逻辑坐标显式转换 |
| 知识库旧数据 | 建议过期 | 版本强制过滤 |
| 决策窗口延迟 | 建议来不及 | 缓存模板、局部模拟、降级策略 |
| 合规边界 | 账号/协议风险 | 只读、不注入、不发送输入 |
