# 验证记录：本地真实游戏服务器（2026-11-22）

## 1. 结论

已在本机启动真实的 **Stronghold-Protocol 0.3.3** 服务器，并通过 `stronghold-mcp` 完成一局 solo 对局的准备阶段闭环：

```text
connect
  -> room.create (solo/NORMAL)
  -> room.start
  -> INFO_CHECK -> g.infoReady
  -> BAND_DRAFT -> g.band
  -> PREP round 1
  -> stronghold_observe -> GameState
  -> DecisionPipeline -> 候选建议
  -> g.buy slot 0 -> 资金 4 → 2，槽位 0 变为 sold
  -> g.leave / disconnect
```

这不是模拟的 HTTP 假数据，而是真实 Node.js 游戏服务器、真实 WebSocket 会话、真实服务端校验与真实状态变化。

## 2. 环境

| 项 | 值 |
|---|---|
| 日期 | 2026-11-22 |
| OS | Windows |
| Python | 3.13.7 |
| Node.js | 24.14.0 |
| 游戏服务器 | Stronghold-Protocol **0.3.3**（tag `v0.3.3` / `f07b896`） |
| 服务器地址 | `http://127.0.0.1:3000` / `ws://127.0.0.1:3000/ws` |
| 默认版本 | `act2autochess`（第二期下半） |
| MCP | stronghold-mcp `main` @ `c94612b`（0.1.0） |
| 本仓库 | 0.2.0 / schema 0.2.0 |
| 插件 | `stronghold-agent` 已安装但显示 `trusted, disabled` |

插件被禁用的原因：服务器默认监听 `0.0.0.0`，`trusted` 模式拒绝通配地址。预备期的观察与购买不需要战斗模拟插件，因此本次验证不受影响。若要验证作战/战斗结算，应以 `HOST=127.0.0.1` 重启服务器并启用 `SP_PLUGIN_SCRIPTS=trusted`。

## 3. 服务器启动

```powershell
# 0.3.3 源码放在 .external/Stronghold-Protocol-033（不入库）
cd .external/Stronghold-Protocol-033
npm install
$env:PORT = "3000"
$env:SP_NO_BROWSER = "1"
node server/index.js
```

健康检查：

```json
{
  "ok": true,
  "app": "0.3.3",
  "plugins": 1,
  "rooms": 0,
  "versions": { "default": "act2autochess" }
}
```

## 4. 真实对局结果

### 4.1 建房与开局

```text
stronghold_action room.create {mode:"solo", difficulty:"NORMAL"}
  -> {"t":"ok","rid":3}

stronghold_action room.start {}
  -> {"t":"ok","rid":4}
```

服务器日志：

```text
[lobby] XXXX created (solo/NORMAL) by ArkVerify
[lobby] XXXX match #1 starting (solo/NORMAL, 1 seats, seed ...)
```

### 4.2 阶段推进

| 阶段 | 动作 | 结果 |
|---|---|---|
| `INFO_CHECK` | `g.infoReady {}` | ok |
| `BAND_DRAFT` | `g.band {bandId:"band_bldsk"}` | ok |
| `PREP` round 1 | `stronghold_observe {detail:"full", resync:true}` | 完整状态 |

### 4.3 映射后的真实状态

```text
phase=preparation round=1
gold=4 level=1 life=28
deploy=0/8
refresh_cost=1 level_up_cost=5 max_level=6
shop=4 hand=0 board=0 equipment=0
deployable=21
missing=[]
```

关键点：

- 0.3.3 的实际经济价格与示例不同：刷新 1、升级 5、等级上限 6。
- 部署上限 8，初始生命 28。
- 可部署格来自 `field.deploy_melee` / `deploy_ranged_only`，共 21 格。
- 初始 `bonds` 为空数组是有效状态，不再是“缺失字段”；修复后 `missing=[]`。
- 随后一次观察出现 `yanShip` 盟约：`count=0, active=false, layers=1`；`active_bonds` 正确排除它。

### 4.4 决策与动作

```text
decision: generated=6 recommendations=5
  1. buy 3.10
  2. buy 3.05
  3. buy 3.05
  4. buy 3.05
  5. refresh 0.80

verification action: g.buy {"slot":0}
  -> {"t":"ok","rid":7}

before/after gold: 4 -> 2
shop slot 0: available True -> False
```

这验证了：

- 我们的 `GameState` 能承载真实服务器状态；
- `DecisionPipeline` 能基于真实资金/商店生成合法候选；
- `to_stronghold_action` 的 wire 翻译被服务端接受；
- 动作后的状态变化与预期一致（扣钱、售出）。

### 4.5 清理

```text
g.leave -> ok
disconnect -> ok
server process killed
```

## 5. 本次发现并修复

| 问题 | 修复 |
|---|---|
| MCP 在同一阶段会自动返回增量 observation | `StrongholdAdapter.observe` 默认请求 `resync: true`，每次拿全量状态 |
| 空 `bonds` / `shop` 被误报为缺失字段 | 只有 key 不存在才记入 `missing_fields` |
| 验证脚本把 `GameState` 当 dict 用 | 脚本改为先取 raw observation，再映射 |
| 真实服务器 0.3.3 的刷新/升级价格与示例不同 | 已映射 `refresh_price` / `upgrade_price` 并由决策层优先使用 |

## 6. 后续扩展（同日 0.2.0）

在准备期验证之后，继续启用了 `stronghold-agent` 插件并跑通完整回合：

- 服务器以 `HOST=127.0.0.1` + `SP_PLUGIN_SCRIPTS=trusted` 启动，`/x/stronghold-agent/manifest` 返回 200。
- MCP 加载 0.3.3 战斗模拟：379 个模块，fingerprint `b6b8eb79...`。
- 真实流程：`PREP` → `COMBAT` → `SETTLE` → `ROUND_START` → 下一回合 `PREP`。
- 战斗结果示例：`cleared 3/3`、`cleared 5/5`、`cleared 8/8`；也出现过 `1/4`、`1/6` 等漏怪结果，说明反馈来自真实模拟。
- 训练脚本 `scripts/sandbox_train.py` 跑 2 个 episode，写入轨迹并更新 `ActionTypeBandit`；详见 [`training.md`](../training.md)。

这使准备期之外的作战/结算/下一回合也进入已验证范围；仍未验证的是 0.4.0、组队与完整 14 回合。

## 7. 仍未验证

- **0.4.0（规程·序列Ⅰ）**：本次使用 0.3.3；0.4.0 的规则/字段/插件版本范围尚未验证。
- **组队与完整 14 回合**：只跑 solo/NORMAL 的 1–2 回合；未验证组队、终极/隐秘核心与最终结算。
- **策略质量**：训练只跑了 2 个 episode，不能得出胜率结论。
- **真实素材与浏览器端**：本次没有执行 `npm run setup`，没有加载美术/音频；不影响服务端协议、MCP 观察与战斗模拟。
- **LLM 理由生成**：当前建议是规则 + 真实数据（波次 HP/ATK、经济、盟约），尚未接入 LLM。

## 8. 复现

```powershell
# 1. 启动 0.3.3 服务器（作战/训练需要插件）
cd .external/Stronghold-Protocol-033
npm install
$env:HOST = "127.0.0.1"
$env:PORT = "3000"
$env:SP_PLUGIN_SCRIPTS = "trusted"
$env:SP_NO_BROWSER = "1"
node server/index.js

# 2. 另一终端跑验证脚本
cd E:\Ark_Gamer
.\.venv\Scripts\python.exe .external\verify_live.py

# 3. 完整回合/训练
.\.venv\Scripts\python.exe scripts\sandbox_train.py --rounds 2 --max-actions 6

# 4. 结束后停止服务器
```

验证脚本与原始 observation 保存在 `.external/live-verification/`，已 gitignore，不进入仓库。
