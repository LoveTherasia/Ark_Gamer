# 进度对照：规划稿 v0.2 vs 当前实现

对照文件：[`plan.md`](plan.md)。状态以代码、测试和真实服务器验证为准，不以计划文字为准。

## 1. 总览

| 规划阶段 | 规划目标 | 当前状态 | 关键差距 |
|---|---|---|---|
| 阶段 0 | 沙盒字段、敌人属性、schema、MCP demo | ✅ 基本完成（0.3.3） | 0.4.0 与 PRTS 领袖数据未核对 |
| 阶段 1 | Python 模拟器 + 训练闭环 + 校准 | 🟡 核心已跑通，校准未通过 | 技能/盟约/装备/敌人技能未建模 |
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
- 🟡 0.4.0、组队、PRTS 领袖血量核对未完成。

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

- ✅ Python 确定性核心 v0.1：多路径、spawn、block 容量、目标选择、物理/法术/真伤、HP、漏怪、固定时间步。
- ✅ 真实 observation → `SimScenario`（lane、range、hp_now/atk_now、chest 数据）。
- ✅ `ActionTypeBandit` + JSONL 轨迹 + 2 回合真实训练 smoke test。
- ✅ 30 个固定种子、每个 84 个候选部署的反事实评估。
- ✅ 与真实同回合战斗对比：Python core 2/5 vs 真实 5/5，漏怪 3 vs 0。
- ❌ 校准未通过：真实雷蛇技能「反击电弧」+105% ATK、AoE、法术伤害未建模；盟约/天赋/装备也未建模。
- ❌ 30 个固定种子评估中 rule/planner 都是 -2.0 reward，说明单干员单路径场景没有区分度，策略稳定性无法据此判断。
- ❌ 没有可用 `train=True` 秒算训练房；真实训练用普通 solo 房间，每回合约 30–60 秒。

规划验收“误差可接受”**未达成**。当前训练反馈仍使用上游 JS sim；Python core 仅作为后续替代基础。

## 4. 阶段 2：知识库与决策层

当前：

- ✅ SQLite 版本化实体/关系库、关系子图、CLI 检索。
- ✅ 规则候选 + 硬约束 + 排序 + 真实波次 HP/ATK 理由。
- ✅ 真实经济价格、可部署格、手牌槽位、`can_ready` 约束。
- 🟡 知识库仍是示例 seed，未导入真实干员/盟约/装备关系。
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

1. **训练反馈来源**：规划希望本地 Python sim；当前实际训练使用上游 JS sim，Python core 校准未通过。这是当前最大的技术债。
2. **“完整版本”**：当前 core 是阶段 1 核心，不是完整游戏复刻。技能/盟约/装备/敌人技能缺失，不能宣称游戏级保真。
3. **训练房**：规划中的 `train=True` 秒算训练房在 0.3.3 实测不可用；真实回合按 realtime 跑。
4. **LLM**：规划决策层为 LLM+RAG；当前只有规则+bandit，LLM 是下一步。
5. **PC 端**：规划阶段 3 的视觉/行为链路基本未开始，只有基础设施。

## 7. 当前验证基线

```text
pytest: 65 passed
ruff check: All checks passed
ruff format --check: 81 files already formatted
CI: success
```

真实服务器：Stronghold-Protocol 0.3.3 + stronghold-mcp `c94612b`（0.1.0）+ `stronghold-agent` 插件。

## 8. 建议的下一优先级

1. **Python sim 补技能/盟约最小模型**，把真实场景误差从 2/5 提升到可接受范围。
2. **多干员/多路径场景**，让反事实信用分配有区分度；再做 20–50 episode 稳定性评估。
3. **0.4.0 字段/规则对比**，决定是否迁移。
4. **LLM 理由**：接本地 LM Studio/Ollama，只解释候选，不产生非法动作。
5. **知识库真实数据导入**：干员/盟约/装备/领袖，按版本检索。
6. **PC 端阶段 3**：先做一个高价值场景的截图+OCR+Raw Input 端到端原型。
