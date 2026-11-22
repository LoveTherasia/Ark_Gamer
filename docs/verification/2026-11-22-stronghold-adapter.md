# 验证记录：stronghold-mcp 适配（2026-11-22）

## 1. 目标

阶段 0 的下一步是确认 sandbox 接入的真实字段与 MCP 传输，而不是继续在示例数据上开发。本次验证不连接真实游戏服务器，重点验证：

- `stronghold-mcp` 的 MCP stdio 传输是否能被本项目启动并列出工具；
- 本项目 observation 映射是否匹配上游真实 `observation()` 输出；
- 无游戏服务器时错误是否干净、可诊断。

## 2. 环境与版本

| 项 | 值 |
|---|---|
| 日期 | 2026-11-22 |
| OS | Windows |
| Python | 3.13.7 |
| Node.js | 24.14.0 |
| npm | 11.9.0 |
| stronghold-mcp | `main` @ `c94612bf4a65f2422c6efa02cdc888bcf8be6448`（2026-11-02） |
| stronghold-mcp 声明适配 | Stronghold-Protocol 0.3.x |
| Stronghold-Protocol 最新发布 | 0.4.0（2026-11-15，规程·序列Ⅰ） |
| 本仓库 | 0.2.0 / schema 0.2.0 |

`stronghold-mcp` 放在 `.external/stronghold-mcp`，该目录已被 `.gitignore` 排除，不进入本仓库。

## 3. 上游测试

```powershell
cd .external/stronghold-mcp
npm install
npm test
```

结果：

```text
tests 231
suites 36
pass 228
fail 2
skipped 1
```

失败项：

- `test/cache.test.mjs` 的两个并发缓存测试，Windows 临时目录 `rename` 返回 `EPERM`。
- 这是上游测试在 Windows 上的文件系统行为问题，不是本项目的适配层回归。

跳过项：

- 需要游戏源码 `STRONGHOLD_SRC` 的 fixture 同步测试。

## 4. MCP stdio 传输

```powershell
ark-gamer sandbox probe --command node --arg .external/stronghold-mcp/mcp/index.js --timeout 30
```

结果：成功列出 10 个工具：

```text
stronghold_connect
stronghold_observe
stronghold_lookup
stronghold_guide
stronghold_review
stronghold_state
stronghold_wait_event
stronghold_protocol
stronghold_action
stronghold_disconnect
```

无游戏服务器时：

```powershell
ark-gamer sandbox observe --command node --arg .external/stronghold-mcp/mcp/index.js --timeout 15
```

结果：

```text
connect ECONNREFUSED 127.0.0.1:3000
```

CLI 以退出码 1 结束，没有 traceback。这是预期的连接失败，不是映射错误。

## 5. observation 形状校准

用上游 `observation()` 和其测试中的合成 `state()` / `DATA` 生成一份真实形状的 full observation，输入本项目：

```powershell
node .external/probe_observation.mjs > .external/observation.actual.json
ark-gamer decision demo --observation .external/observation.actual.json --json
```

发现并修复的差异：

| 上游字段 | 原实现 | 修复 |
|---|---|---|
| `me.deploy_cap` | 只读 `deploy_limit` | 映射为 `GameState.deploy_limit` |
| `me.refresh_price` / `upgrade_price` | 使用规则默认值 | 映射为 `refresh_cost` / `level_up_cost`，决策优先使用 |
| `field.region = {rows:[r0,r1], cols:[c0,c1]}` | 只支持 `[r0,r1,c0,c1]` 或扁平 rows/cols | 支持嵌套 rows/cols |
| `field.deploy_melee` / `deploy_ranged_only` | 忽略，使用整张棋盘 | 映射为 `DeployableTiles`，候选与校验按近战/远程过滤 |
| `hand` 中的 `kind:"item"` | 被当作可部署棋子 | 只把 `kind:"chess"` 放入手牌；item 映射为装备 |
| `shop[].sold` | 未读取 | `available = not sold` |
| `shop[].tier/prof/pos` | 只读 rarity/class | 支持 tier/prof/pos |
| `bonds[].active` | 只看 layers > 0 | 优先使用 `active` |
| `bonds[].disabled_this_match` / `off` | 只读 disabled/banned | 映射为 `disabled` |
| `next_enemies[].at_s/fly/bounty` | 只读 t/time/flying | 支持 at_s/fly/bounty |
| `players[].connected` | 只读 online | 支持 connected |
| `players[].board` | 只读 boardCount | 支持 board |

校准后，真实 observation 的决策结果：

```text
deploy_limit = 3
open_tiles = 4
equipment_count = 1
generated_count = 23
```

部署候选出现在 `(10,7)` 与 `(10,8)` 等真实可部署格；手牌中的装备不再被当作干员部署。

## 6. 本仓库验证

```text
pytest: 65 passed
ruff check: All checks passed
ruff format --check: 81 files already formatted
```

真实服务器验证：本地 Stronghold-Protocol 0.3.3，准备期 + 作战 + 结算 + 下一回合；真实数据与 2 回合训练轨迹。详见 [`2026-11-22-live-server.md`](2026-11-22-live-server.md) 与 [`training.md`](../training.md)。

## 7. 仍未完成

- 确认锁定 0.3.x 还是迁移 0.4.0；0.4.0 的规程规则与新字段尚未核对。
- 完整 14 回合、组队与策略质量评估。
- 本项目 Python 确定性战斗模拟器与误差校准。
- LLM 理由生成与知识库关系子图接入。

## 8. 复现命令

```powershell
# 本仓库
python -m pytest
ruff check .
ruff format --check .

# 上游（放在 .external，不提交）
cd .external/stronghold-mcp
npm install
npm test
cd ../..

# MCP 传输
ark-gamer sandbox probe --command node --arg .external/stronghold-mcp/mcp/index.js

# 真实形状 observation
node .external/probe_observation.mjs > .external/observation.actual.json
ark-gamer decision demo --observation .external/observation.actual.json --json
```

`probe_observation.mjs` 是本次验证的临时脚本，不在仓库内；如需长期保留，应改写成脱敏 fixture 或测试 helper。
