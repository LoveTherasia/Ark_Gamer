# Ark Gamer · 卫戍协议智能体助手

面向《明日方舟》卫戍协议玩法的智能体助手：先在沙盒中完整复现游玩与战斗结算，让模型基于“当前局面 + 模拟结果”学习决策；再在 PC 端真实对局中做**只读**局面同步与实时建议。

> v0.3.1 · 阶段 0 收尾 / 阶段 1 数据效果校准
>
> 这是陪玩辅助，不是代打。PC 端只读：不注入、不修改游戏、不发送输入、不对抗反作弊。

---

## 1. 项目定位

系统只做三件事：

1. **把局面讲清楚**：策略、资金、商店、手牌、站位、朝向、盟约层数、装备、下一波敌人。
2. **把结果算出来**：在本地模拟器中复现战斗，作为训练反馈与建议依据。
3. **把建议给出来**：规则、知识库与模拟结果共同产生可解释的候选建议。

不做的事：

- 不代替玩家操作，不向官方客户端发送输入。
- 不使用人工“威胁标签”作为训练信号；反馈来自模拟结果与真实结算校准。
- 不把静态敌人血量写死；所有模拟必须使用当前难度/模式/人数/倍率下的**生效属性**。

---

## 2. 当前实现状态

| 模块 | 状态 | 说明 |
|---|---|---|
| 统一数据契约 | ✅ | Pydantic v2：状态帧、动作空间、敌人、模拟结果、校准记录 |
| 敌人属性计算 | ✅ | 难度 × 模式 × 人数 × 回合 × 自定义倍率 + 绝对覆盖，可解释输出 |
| 真实数据读取 | ✅ | 版本化读取 `act3autochess@V3_1_1` / `act2autochess@V2_2`；当前规程知识库 2128 实体/2626 关系 |
| 数据核对 | 🟡 | 0.3.3 ↔ PRTS 同赛季存档；0.4.2 已接入版本化读取与更新检查，效果迁移进行中 |
| 版本更新检查 | ✅ | `data check-update` 对比官方 `activity_table.json` 的赛季/子版本与本地记录数 |
| 敌人出怪生成器 | ✅ | match seed → 关卡/类型/15 回合 pick → 占位符替换；act2/act3 与 JS 对拍 |
| stronghold-mcp 接入 | 🟡 | 0.3.3 全流程已验证；0.4.0/V3_1 与 0.4.2/V3_1_1 的单人、双人协作房间已在真实服务器复验；浏览器 UI/4 人未验证 |
| 决策层 | 🟡 | 规则候选 + 真实波次 HP/ATK；LLM/RAG 待接入 |
| 沙盒训练闭环 | 🟡 | 真实战斗结果 + 2 回合 bandit smoke test；策略质量未评估 |
| 知识库 | ✅ | SQLite 实体/关系表，版本为强制检索条件 |
| 战斗模拟器 | 🟡 | 30Hz 帧对齐、Hook Bus、地形/路线、敌人远程/前摇、真实 blockWeight 与阻挡碰撞半径、重量等级与推拉位移、技能充能/ON_DEPLOY/runtime kind、62 个子职业特质、141 个干员 kit、召唤物 Token、慢/冷/浮空/沉默/束缚/护盾/DoT；同回合 baseline 4/5、effects 5/5，完整 kit/触发规则仍待校准 |
| PC 端视觉/行为 | 🟡 | 坐标转换、命中测试、截图接口与 mss 基础后端；Raw Input/OCR 待阶段 3 |
| 呈现层 | ✅ | Rich 终端输出；覆盖窗口待 P2 |

> **版本口径**：数据层默认自动选择最新本地版本；当前官方是
> **`act3autochess@V3_1_1`**（卫戍协议·规程 序列Ⅰ 调整1，上游 0.4.2），
> 0.3.3 / `act2autochess@V2_2`（盟约 第二期下半）保留为历史与回归基线。
> 两者不能混用；`data check-update` 会报告本地是否落后于官方赛季。

验证记录（2026-11-22）：

- 真实 observation 形状校准：`deploy_cap`、`field.region`、手牌装备、`sold`、`active`、`at_s/fly`、可部署格。
- 本地 **Stronghold-Protocol 0.3.3**：建房 → 开局 → INFO_CHECK → BAND_DRAFT → 第 1 回合准备 → 购买/部署/装备 → 作战 → 真实战斗结算 → 第 2 回合准备。战斗模拟通过 `stronghold-agent` 插件加载。
- 真实数据：`enemy_1007_slime` 第 1 回合计算 HP 412.5 / ATK 91，与服务器 `hp_now=413` / `atk_now=91` 一致。
- 最小训练：2 个真实回合写入 `trajectory.jsonl`，按战斗奖励更新 `ActionTypeBandit` 权重。
- Python core：同回合真实校准 baseline 4/5、数据效果开启 5/5（真实 5/5）；技能「反击电弧」和天赋已实际执行。wave5 多路径/不同 gate：lower 9/32、upper 14/32、split 14/32、4 干员 16/32；效果开启后 upper/split/4 干员各提升 1 杀，但仍不能作为真实通关结论。
- 历史盟约 0.3.3 数据：266 干员、249 敌人、115 装备、23 盟约、10 领袖、38 波次、361 效果；知识库 1671 实体/2223 关系。
- 当前规程 `act3autochess@V3_1_1`：312 干员、342 敌人、116 装备、26 盟约、16 领袖、50 波次、467 效果；知识库导入 2128 实体/2626 关系。
- PRTS 核对（0.3.3 同赛季）：266/266 干员、115/115 装备、40/40 策略、23/23 盟约、10/10 领袖、361/361 效果；638 条技能数值 0 差异；敌人仅 2 项 `massLevel` 待确认。详见 [`docs/verification/2026-11-22-prts-audit.md`](docs/verification/2026-11-22-prts-audit.md)。
- 完整对局尝试：真实服务器连续 5 回合；当前规程 seed=1 离线链压力生命 999 下可完成 14/14 个 wave（含 Boss），真实生命 28 下第 11 回合归零。详见 [`docs/verification/2026-11-22-full-match.md`](docs/verification/2026-11-22-full-match.md)。
- 0.4.0 规程真实房间、组队、合法 28 生命通关与策略质量仍待验证。
- 真实服务器复验（2026-12-10）：0.4.0/V3_1 与完整 0.4.2/V3_1_1 的单人、双人协作房间均完成 R1 → R2；详见 [`docs/verification/2026-12-10-real-server-room-coop.md`](docs/verification/2026-12-10-real-server-room-coop.md)。

---

## 3. 快速开始

要求 Python 3.11+。Windows PowerShell：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"

ark-gamer info
ark-gamer enemy stats --id enemy.example.husk --difficulty hard --mode challenge --players 2 --custom 1.1
ark-gamer data versions
ark-gamer enemy real --id enemy_1007_slime --round 1
ark-gamer data summary
ark-gamer data check-update --fetch
ark-gamer data audit-prts --data-dir .external/Stronghold-Protocol-033/data --prts-archive .external/prts-snapshots/alliance_2nd_p2.json
ark-gamer decision demo
ark-gamer simulate --observation .external/round-verification/precombat.observation.json
ark-gamer knowledge import
ark-gamer knowledge search 先锋
ark-gamer task init --goal "本次目标" --task "第一项" --task "第二项"
ark-gamer task next
pytest
```

多步骤工作可使用持久化任务清单：`ark-gamer task`。它会在 `data/processed/tasklist.json` 记录本次会话的待办，完成后通过 `ark-gamer task status --require-complete` 判断是否满足结束条件。详见 [`docs/tasklists.md`](docs/tasklists.md)。

`--data-dir` 可省略：默认自动选择最新的本地版本（当前为 `act3autochess@V3_1`）。
审计 0.3.3 时才需要显式指定 0.3.3 的目录。

`enemy stats` 会显示每个属性的基础值、综合倍率和生效值。示例目录是**结构示例**，不是游戏真实数值。

### 连接 stronghold-mcp（阶段 0 验收路径）

`stronghold-mcp` 是 Node.js MCP 服务，不是 Python 包。先按它的 README 启动 driver/MCP，然后：

```powershell
python -m pip install -e ".[sandbox]"

ark-gamer sandbox probe --command node --arg C:/tools/stronghold-mcp/mcp/index.js
ark-gamer sandbox observe --command node --arg C:/tools/stronghold-mcp/mcp/index.js
```

默认会先调用 `stronghold_connect`。如果 MCP 客户端配置里已经自动连接，可加 `--no-connect`。

验证一个动作（默认 dry-run，不发给游戏）：

```powershell
ark-gamer sandbox act --action '{\"kind\":\"buy\",\"slot\":0}' --command node --arg C:/tools/stronghold-mcp/mcp/index.js
```

确认动作合法后加 `--send` 才真正发送。发送动作会改变训练房/对局状态，请自行确认目标房间。

### 真实沙盒训练（0.3.3 + 战斗插件）

本地服务器以 `HOST=127.0.0.1`、`SP_PLUGIN_SCRIPTS=trusted` 启动后：

```powershell
.\.venv\Scripts\python.exe scripts\sandbox_train.py --rounds 2 --max-actions 6
```

脚本会打完整回合（准备 → 作战 → 真实结算 → 下一回合），写入训练轨迹并按战斗奖励更新最小策略。详见 [`docs/training.md`](docs/training.md)。

---

## 4. 架构

```text
┌─────────────────────────────────────────────────────────────┐
│ 知识库层：实体表 + 关系表 + 版本字段 + 检索接口              │
└──────────────────────┬──────────────────────────────────────┘
                       │ 关系子图 / 版本过滤
┌──────────────────────▼──────────────────────────────────────┐
│ 决策层：特征 → 检索 → 候选 → 硬约束 → 排序 → 理由          │
└──────────────────────┬──────────────────────────────────────┘
                       │ GameState / Action
┌──────────────────────▼──────────────────────────────────────┐
│ 数据接入层                                                   │
│  A. stronghold-mcp：observation + 协议动作                   │
│  B. 本地模拟器：敌人属性 + 战斗结算 + 校准                   │
│  C. PC 端：视觉锚定 + Raw Input + 命中测试 + 增量同步        │
└──────────────────────┬──────────────────────────────────────┘
                       │ 结构化建议
┌──────────────────────▼──────────────────────────────────────┐
│ 呈现层：终端/副屏 → 透明覆盖窗口；人机回环纠正               │
└─────────────────────────────────────────────────────────────┘
```

关键解耦：

- 数据接入层向上只提供 `GameState`；决策层不关心数据来自沙盒还是 PC。
- 动作统一为 `Action`，再由各适配器翻译成 `g.buy` / `g.move` / `g.ready` 等协议动作。
- 模拟器是独立边界；未校准前显式失败，避免污染训练反馈。
- 知识库所有读取都带版本条件，旧期次数据不会污染新对局。

更完整的边界说明见 [`docs/architecture.md`](docs/architecture.md)，数据契约见 [`docs/schema.md`](docs/schema.md)。

---

## 5. 仓库结构

```text
Ark_Gamer/
├── src/ark_gamer/
│   ├── schemas/        # 状态、动作、敌人、模拟结果（Pydantic v2）
│   ├── simulator/      # 敌人属性计算；战斗模拟器边界
│   ├── sandbox/        # stronghold-mcp observation/action 适配
│   ├── decision/       # 特征、候选、硬约束、排序
│   ├── knowledge/      # SQLite 版本化实体/关系库
│   ├── pc/             # 坐标、命中测试、截图、视觉、增量同步边界
│   ├── presentation/   # Rich 终端呈现
│   └── cli.py          # ark-gamer 命令
├── data/
│   ├── examples/       # 结构示例（非真实游戏数值）
│   ├── knowledge/      # 知识库 seed；本地 db 不入库
│   ├── raw/            # 原始数据（不入库）
│   ├── versions/       # 本地生成数据版本（数据不入库，仅 README）
│   └── processed/      # 处理后数据（不入库）
├── docs/               # 规划、架构、路线图、开发与合规
├── tests/
├── .github/workflows/  # CI
└── pyproject.toml
```

---

## 6. 统一状态与动作

状态帧 `GameState` 同时表达绝对状态和来源质量：

- `phase / round / seconds_left`
- `gold / level / life / deploy_count / deploy_limit`
- `shop / hand / board_pieces / bonds / equipment / strategy`
- `waves / players`
- `source / data_version / observed_at / revision`
- `confidence / missing_fields`

动作空间支持 `(干员, 行, 列, 朝向)` 联合部署，以及购买、出售、刷新、升级、装备、撤退、移动、结束休整期。

沙盒动作要求 `piece_uid` / `item_uid` / `target_uid`，这些由最新 observation 提供。阶段 0 的决策候选生成器只生成合法候选，不做完整组合搜索。

---

## 7. 数据与版本基线

- **当前默认数据版本**：`act3autochess@V3_1_1`（规程·序列Ⅰ 调整1，对应上游 Stronghold-Protocol 0.4.2）。
  本地生成数据放在 `.external/Stronghold-Protocol/data/versions/act3autochess-v3_1_1/` 或 `data/versions/`。
- **历史基线**：`act3autochess@V3_1`（上游 0.4.0）与 `act2autochess@V2_2`（盟约 第二期下半，0.3.3），继续用于回归与旧观测校准。
- 自动发现顺序：`data/versions/` → `.external/Stronghold-Protocol/data/versions/` →
  上游根 `data/` → 0.3.3 `data/`；同版本只保留一个目录。
- `ark-gamer data versions` 列出本地可用版本；`ark-gamer data check-update` 对比官方
  `activity_table.json` 的当前赛季/子版本、记录数和本地数据完整性。
- 0.3.3 仍保留 PRTS 同赛季核对：干员/装备/策略/盟约/领袖/效果数量全部一致，
  638 条技能数值 0 差异，详见 [`docs/verification/2026-11-22-prts-audit.md`](docs/verification/2026-11-22-prts-audit.md)。

因此：示例数据只用于验证结构；任何真实训练/建议都必须先确认目标服务器版本。

---

## 8. 安全与合规

- PC 端只读：不注入、不修改游戏文件、不发送鼠标/键盘输入、不对抗反作弊。
- 截图、对局记录、OCR 结果可能包含个人信息，默认只存本地，且已被 `.gitignore` 排除。
- 凭据只从环境变量/`.env` 读取，不写入仓库；`.env` 不入库。
- 本仓库暂未选择开源许可证。上游项目许可不同：
  - `stronghold-mcp`：MIT
  - `Stronghold-Protocol`：GPL-3.0-or-later
  - 《明日方舟》相关名称、美术、音频、数据归原权利人，不适用上述代码许可。
- 如后续引入上游代码或数据，必须保留其许可、NOTICE 与版本声明。详见 [`docs/compliance.md`](docs/compliance.md)。

使用本工具即表示你自行确认目标游戏/服务器的规则与当地法律边界。

---

## 9. 路线图

| 优先级 | 里程碑 | 状态 |
|---|---|---|
| P0 | 沙盒连通与敌人属性计算 | ✅ 0.3.3 真实服务器与真实数据 |
| P0 | 模拟器校准 | 🟡 同回合 baseline 4/5、effects 5/5；技能/天赋已执行，伤害结构与敌人技能仍待校准 |
| P1 | 沙盒训练闭环 | 🟡 2 回合 bandit smoke test；30 个固定种子反事实评估 |
| P1 | 知识库 v0.1 + 决策流水线 | 🟡 知识库/规则候选已就绪 |
| P2 | PC 端最小状态同步 | ⛔ 阶段 3 |
| P2 | 实时辅助 MVP | ⛔ |
| P3 | 覆盖窗口与扩展 | ⛔ |

详细拆解与验收判据见 [`docs/roadmap.md`](docs/roadmap.md)。

---

## 10. 文档

- [规划稿 v0.2](docs/plan.md)
- [架构与模块边界](docs/architecture.md)
- [数据契约](docs/schema.md)
- [Python 确定性模拟器](docs/simulator.md)
- [数据来源、版本映射与核对方法](docs/data-sources.md)
- [沙盒训练闭环](docs/training.md)
- [阶段与里程碑](docs/roadmap.md)
- [进度对照：规划稿 vs 当前实现](docs/progress.md)
- [开发指南](docs/development.md)
- [合规与安全边界](docs/compliance.md)
- [验证记录：stronghold-mcp 适配（2026-11-22）](docs/verification/2026-11-22-stronghold-adapter.md)
- [验证记录：本地真实游戏服务器（2026-11-22）](docs/verification/2026-11-22-live-server.md)
- [验证记录：版本化更新与更新检查（2026-11-22）](docs/verification/2026-11-22-versioning.md)
- [验证记录：官方版本核对与全量测试（2026-12-02）](docs/verification/2026-12-02-version-check.md)
- [观战/结算差异与可获取数据（2026-12-15）](docs/verification/2026-12-15-client-combat-data.md)
- [验证记录：伤害结构与模拟战斗校准（2026-12-02）](docs/verification/2026-12-02-damage-calibration.md)
- [验证记录：出怪生成器对拍（2026-11-23）](docs/verification/2026-11-23-enemy-generator.md)
- [验证记录：P0 战斗机制第一批（2026-11-23）](docs/verification/2026-11-23-battle-p0.md)
- [对比记录：与上游 Stronghold-Protocol 0.4.0 的机制差距（2026-11-22）](docs/verification/2026-11-22-upstream-gap.md)
- [缺失机制 Backlog（可逐项勾选）](docs/backlog/README.md)
- [验证记录：PRTS 多来源数据核对（2026-11-22）](docs/verification/2026-11-22-prts-audit.md)
- [验证记录：数据效果进入 Python 引擎（2026-11-22）](docs/verification/2026-11-22-effects-engine.md)
- [效果覆盖记录（2026-11-22）](docs/verification/2026-11-22-effect-coverage.md)
- [伤害结构校准（2026-11-22）](docs/verification/2026-11-22-damage-calibration.md)
- [敌人技能与状态覆盖（2026-11-22）](docs/verification/2026-11-22-enemy-effects.md)
- [完整对局尝试（2026-11-22）](docs/verification/2026-11-22-full-match.md)
- [ADR：src 布局与 schema-first](docs/adr/0001-src-layout-and-schema-first.md)
- [ADR：PC 端只读适配](docs/adr/0002-read-only-pc-adapter.md)
- [ADR：上游版本锁定](docs/adr/0003-upstream-version-pinning.md)

## 11. 上游与致谢

- [sganggs/Stronghold-Protocol](https://github.com/sganggs/Stronghold-Protocol)：卫戍协议：盟约的非官方同人复刻（GPL-3.0-or-later）。
- [yuzelingsha/stronghold-mcp](https://github.com/yuzelingsha/stronghold-mcp)：浏览器玩家协议的 MCP 桥接（MIT）。
- PRTS 与社区资料：用于规则核对与数据整理。

本项目是非官方、非商业的玩家工具，与鹰角网络、Yostar 及上述项目维护者无隶属或授权关系。
