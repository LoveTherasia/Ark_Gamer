# 客户端战斗、观战差异与可获取数据（2026-12-15）

## 1. 结论

可以获取当前对局数据，但要区分三类东西，不能混为一谈：

1. **战斗输入**：服务器发给客户端的 `b.start` / `b.start.spec`。
2. **客户端上报**：权威客户端的 `b.progress` / `b.result`。
3. **服务器结算**：`m.public` / `m.result` 以及赛后保留的结果回放。

Stronghold-Protocol 默认是**客户端模拟战斗、服务器验收**；不是简单的“本机算完上传结果”。
服务器会校验客户端结果，遇到不可信结果、内容集不一致、超时或断线时会接管并重算。
因此观战方与玩家本机看到的结果不一致时，**不能直接推断本地结果可以改**，也不能直接推断服务器只是被动接收。

**补充更正：正常路径下，就是权威客户端的结果直接决定漏怪/生命损失和结算。**
服务器不是每局都独立重算一份来裁决；只有结果不可信、内容集不一致、超时或断线时才会接管重算。
所以如果要拿“当前这局到底漏了多少”，优先看权威客户端的 `b.progress` / `b.result`，以及服务器的 `m.public` / `m.result` 和赛后回放。

最可能的差异来源是：本机结果被服务器拒绝并重新模拟，或者内容集/版本不一致、超时接管、观战副本滞后。
只有时间差时属于正常现象；如果最终数值不同，需要抓 `b.start`、`b.result`、`m.public` / `m.result` 和服务器日志定位。

> 本文分析的是 Stronghold-Protocol 这个非官方复刻，不是《明日方舟》官方客户端。
> 对官方游戏，不能把这里的协议分析当成修改客户端或注入的依据；应另走只读截图/OCR 路线。
>
> **官方 PC 端没有本文所说的公开 `b.start` / `b.result` 协议。**
> 那些帧只存在于复刻版的 Node 服务器与浏览器之间。官方 PC 端目前不能用
> 浏览器开发者工具或 stronghold-mcp 直接抓取；本项目当前也没有已实现的可验证
> 官方实时数据接口。对官方 PC 端，只能考虑只读截图/OCR、赛后回放和公开数据表，
> 不能承诺拿到官方客户端的实时战斗数据。

## 2. 战斗与验收链路（代码依据）

### 2.1 谁算战斗

`server/match/match/clientCombat.js`：

- `_ccField()` 生成 `BattleSpec`，包含 `battleId`、`fieldId`、`kind`、敌人波次、Boss、内容集 `cs`、`vs`、`version` 等。
- `_authorityFor()` 选择当前仍在连线的最低座位人类作为权威客户端；无人可算时由服务器模拟。
- `_startMsg()` 给客户端发 `b.start`。观战者（`watch`）只拿到展示用 spec，`authoritative=false`，跑的是 display-only replica。
- `_armDeadline()` / `_authorityLost()`：超时、断线或结果不可信时由服务器接管。

`server/match/Match.js` 的说明也写明：默认 client-side combat；`SP_COMBAT=server` 才是旧式服务器流式快照模式。

### 2.2 客户端结果如何被接受或拒绝

`server/match/match/reports.js`：

- `_onProgress()` 只接受当前权威客户端的 `b.progress`，更新击杀/漏怪/Boss 伤害等。
- `_onResult()` 用 `validateClientResult()` 校验 `b.result`；带玩法插件的房间还要求结果里的 `cs` 与房间一致。
- 校验失败：服务器重跑（`_runOnServer`）；Boss 场景可能转交伙伴/服务器（`_bossHandover`）。
- 服务器内部 `resultSource` 会区分 `client` / `server`。这个内部字段不在协议帧里，外部只能靠服务器日志和结果差异判断。

所以：观战方看到的结算，未必就是玩家本机刚算出的结果。
如果本机结果被拒绝、被接管或发生版本/内容不一致，最终结算会来自服务器重算，而不是本机那次模拟。

### 2.3 本地 runner / stronghold-mcp

`stronghold-mcp/mcp/battle/local-sim.js`：

- runner 收到 `b.start` 后运行确定性模拟，发送 `b.progress` / `b.result`。
- 内容集不是原版时，runner 会拒绝（`contentAccepted`），由服务器接管结算。
- `observation.js` 的 `battle.lastResult` 是 runner 状态摘要；`battle.report` 是原始报告（可能为空）。它不等于服务器的最终结算，也不保证有逐帧过程。
- `stale` 只表示 runner 的 `current.round` 与当前 `m.public.round` 不一致，不是结算错误。

### 2.4 结果回放

`server/lobby.js` 会保存赛后 `m.public` 和 `m.result`，用于重连/结果回放。
它提供的是**最终结果**，不是完整逐帧过程；要分析中间过程，需要同时抓 `b.progress`。

## 3. 观战差异应该怎么解释

按可能性排序：

1. **显示时序不同**：本机结果已被接受并广播，观战副本只是慢半拍。最终数值应当一致，不是 bug。
2. **本机结果被拒绝并重算**：这是最需要关注的情况。本机看到的只是自己那次模拟，服务器最后采用了另一份结果。
3. **内容集/版本不一致**：`cs` 或 `version.id` 不同，服务器拒绝结果并重跑。带玩法插件的房间尤其要查这个。
4. **超时、断线、权威客户端丢失**：服务器接管，观战方看到接管后的结果。
5. **真正的模拟器/数据差异**：同一 `spec`、同一 `cs`、同一版本下，如果最终值仍不同，才应当怀疑模拟器或数据 bug，而不是先怀疑“本机可改结果”。

本项目已经实测过后一类情况：版本内容集的本地 runner 会拒绝 `b.start`，服务器在结果 deadline 后接管结算。
这类对局不能用 runner 的结果当裁判，必须看服务器的 `m.result` / 回放。

## 4. 可以获取哪些数据

| 数据 | 来源 | 能回答的问题 |
|---|---|---|
| `b.start.spec` | 服务器 → 客户端 | 当前战斗的敌人、Boss、波次、内容集、版本、时间限制 |
| `b.progress` | 权威客户端 → 服务器 | 当前击杀/漏怪/Boss 伤害/进度，含 `resolved` |
| `b.result` | 权威客户端 → 服务器 | 本次战斗结果、伤害、击杀、漏怪、原因、时间 |
| `m.public` / `m.result` | 服务器 → 全体/回放 | 最终回合状态与结算 |
| 结果回放 | `server/lobby.js` | 赛后最终结果与重连回放 |
| 静态版本数据 | `data/versions/<slug>/*.json` | 当前版本的敌人/干员/装备/盟约/波次 |
| PRTS 表 | `skill_table.json`、`activity_table.json`、`enemy_database.json` | 数值核对与版本确认 |
| `stronghold_observe` | stronghold-mcp | 局面、回合、商店、手牌、站位、`battle.lastResult` / `battle.report` |
| 服务器日志 | `server/match/*` | 是否拒绝结果、是否接管、是否重算 |

特别注意：`stronghold_observe` 的 `battle.lastResult` 是 runner 的状态摘要，不是服务器最终结算本身。
需要严格对账时，应同时抓原始 WebSocket 帧或服务器日志，而不是只看这个摘要。

### 其他可行获取方式

1. **在权威客户端侧直接抓协议帧**：浏览器开发者工具/代理/自建 WS 客户端记录 `b.start`、`b.progress`、`b.result`、`m.public`、`m.result`。这是拿到“本机到底上报了什么”的最直接方式。
2. **在服务器侧看结果与日志**：如果是自己开的房间，直接看 `m.public`、`m.result`、赛后回放，以及 `rejected client result` / `server takeover` 日志。它能告诉你最后采用了哪份结果，以及为什么接管。
3. **用 stronghold-mcp 观察**：`stronghold_observe` 能直接给出当前局面和 `battle.lastResult` / `battle.report`，适合做代理读取；但它只是摘要，不能替代原始帧。
4. **用静态数据校验当前版本**：`data/versions/<slug>/*.json`、`/cs/<cs>/index.json`、`/cs/<cs>/bounds/official.json`、PRTS 的 `skill_table` / `activity_table` / `enemy_database`，用来确认当前版本的数据集。
5. **不要把观战副本当原始数据**：`g.watch` 的 display-only replica 只能用于看过程，不能证明权威客户端上报了什么。要拿权威结果，必须看权威客户端上报或服务器最终结果/回放。

## 5. 中间可以做什么

### A. 诊断观战差异

按 `battleId`、`round`、`cs` 对齐双方帧：

1. 比较 `b.start.spec` 是否一致（敌人、Boss、版本、内容集）。
2. 比较 `b.result` 与 `m.result` 是否一致。
3. 查服务器日志是否有 `rejected client result`、`server takeover`。
4. 如果只有时间差，停止排查；如果最终值不同，按“结果被拒绝/接管/内容不一致”继续查。

如果接受的结果与本机结果不同，**不要拿本机结果去校准模拟器**，应拿服务器的 `m.result` / 回放。

### B. 用真实输入/结果校准模拟器

可以安全地做：

- 保存每回合的 `b.start.spec` 与最终 `b.result` / `m.result`，形成真实对局样本。
- 用这些样本比较 Python 确定性模拟器与上游实现：敌人 HP/ATK、技能、天赋、伤害类型、击杀/漏怪、Boss 血池。
- 对照 `validateClientResult` / `resultDigest` 检查“同一份输入是否应得到同一结果”。
- 把差异样本转成回归测试；不要把不可信的客户端结果当成标准答案。

### C. 做只读实时辅助

- 用 `stronghold_observe` 读取当前局面、回合、商店、手牌、站位和下一波敌人，生成合法动作建议。
- 不注入、不修改游戏状态、不对抗反作弊。
- 对官方客户端只能走只读视觉/OCR，不读取进程内存、不发送输入。

### D. 复现验证

- 用 `SP_VERIFY=all` 或 `sample` 让服务器重新模拟并比较结果。
- 版本内容集对局不要依赖本地 runner；以服务器结算为准。
- 保留 `b.start`、`b.progress`、`b.result`、`m.public` / `m.result` 作为诊断证据。

## 6. 边界与限制

1. 这是非官方复刻，不是官方客户端。对官方游戏不能用本分析去推断或修改客户端数据。
2. 结果回放只有最终结果，不包含全部中间过程；中间过程要抓 `b.progress`。
3. `stronghold_observe` 的 `battle.report` 可能为空，不能当作完整战斗日志。
4. 本项目 Python 模拟器仍有 DATA-01 长尾，不能当作最终裁判；真实结算以服务器 `m.result` 为准。
5. 观战差异不是修改数据的依据。任何采集都应只读，并保留原始帧和服务器日志以便复核。

## 7. 建议下一步

1. 先抓一局 solo 和一局 coop 的 `b.start` / `b.result` / `m.public` / `m.result`，判断差异是时序还是最终值不同。
2. 若最终值不同，检查 `cs`、`version.id`、rejected/takeover 日志，确定是内容不一致、结果不可信还是超时接管。
3. 把 `spec + result` 存入本地诊断目录（不入库），用于模拟器校准与回归测试。
4. 对复刻版用服务器 `m.result` / 回放作为唯一结算事实；对官方游戏则另走只读截图/OCR 路线。
