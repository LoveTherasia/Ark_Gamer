# 真实服务器房间/联机复验（2026-12-10）

## 1. 环境

```text
OS        Windows 10/11
Node      v24.14.0
Python    3.13.7
ark-gamer 0.3.1 / schema 0.2.0
```

本地有两套 Stronghold-Protocol：

- `.external/Stronghold-Protocol`：当前保留 0.4.2 数据快照（`data/`）；本次 0.4.0
  验证使用的是当时的 0.4.0 服务器代码。
- 临时目录 `.external/../sp042-merged`：0.4.0 基础安装 + v0.4.2 更新包，
  官方版本注册表包含 `act3autochess@V3_1_1`。

`stronghold-mcp` 使用 `.external/stronghold-mcp`，其中已声明
`room.contentReady` 与 `g.diyBring`。

## 2. 0.4.0 + V3_1

启动：

```powershell
$env:SP_VERSIONS="act3autochess@V3_1"
$env:SP_VERSION_DEFAULT="act3autochess@V3_1"
$env:HOST="127.0.0.1"
$env:PORT="3001"
node .external/Stronghold-Protocol/server/index.js
```

### 单人房间

```powershell
python scripts/verify_room_flow.py `
  --url ws://127.0.0.1:3001/ws `
  --version act3autochess@V3_1 `
  --data-dir .external/Stronghold-Protocol/data/versions/act3autochess-v3_1
```

结果：通过。

```text
INFO_CHECK -> BAND_DRAFT -> CUSTOM_CHECK -> BATTLE_CHECK
-> ROUND_START -> PREP -> COMBAT -> SETTLE -> ROUND_START(2)
LP 25
stats: kills=4 leaks=0 dmgDealt=9075
```

### 双人协作房间

新脚本 `scripts/verify_coop_flow.py`：两个 MCP 客户端，
`room.create(coop)` -> `room.join(code)` -> 双方 `room.contentReady` /
`room.ready` -> `room.start`，然后双方各自过阶段。

结果：通过。

```text
INFO_CHECK -> BAND_DRAFT -> CUSTOM_CHECK -> BATTLE_CHECK
-> ROUND_START -> PREP -> COMBAT -> UNITE -> SETTLE -> ROUND_START(2)
room=TZEZ
host LP=40  stats: kills=3 leaks=2 dmgDealt=4416
guest LP=25 stats: kills=7 leaks=0 dmgDealt=12032
```

## 3. 0.4.2 完整包 + V3_1_1

0.4.2 更新包（95 MB）不能单独解压运行：它只包含相对 0.4.0 / 0.4.1 变化的文件，
缺少 `server/data.js` 等未变化文件。已另外下载完整包：

```text
file      Stronghold-Protocol-v0.4.2.zip
bytes     1199194087
sha256    05266fd656c7b1fe8f43faddf60480293d34e170576b3deb87faf447a4f4def3
extracted .external/Stronghold-Protocol-042
```

启动：

```powershell
$env:SP_VERSIONS="act3autochess@V3_1_1"
$env:SP_VERSION_DEFAULT="act3autochess@V3_1_1"
$env:HOST="127.0.0.1"
$env:PORT="3010"
node server/index.js
```

服务器日志确认：

```text
Stronghold Protocol: Alliance v0.4.2
[versions] enabled: act3autochess@V3_1_1 (第三期下半, default)
[versions] act3autochess@V3_1_1 data loaded (16 files)
```

### 单人房间

结果：通过。

```text
INFO_CHECK -> BAND_DRAFT -> CUSTOM_CHECK -> BATTLE_CHECK
-> ROUND_START -> PREP -> COMBAT -> SETTLE -> ROUND_START(2)
room=XRJY
LP 25
stats: kills=4 leaks=0 dmgDealt=9075
```

### 双人协作房间

结果：通过。

```text
INFO_CHECK -> BAND_DRAFT -> CUSTOM_CHECK -> BATTLE_CHECK
-> ROUND_START -> PREP -> COMBAT -> UNITE -> SETTLE -> ROUND_START(2)
room=NDRJ
host LP=40  stats: kills=5 leaks=0 dmgDealt=11200
guest LP=25 stats: kills=3 leaks=1 dmgDealt=4320
```

## 4. 验证边界

1. 版本房间的本地战斗运行器仍会拒绝 `b.start`（避免用原版数据算错），
   由服务器在结果 deadline 后接管结算；因此本验证覆盖**房间/阶段/联机/NPC
   结算流程**，不等于完整 0.4.2 战斗模拟保真。
2. 没有启动浏览器客户端，未验证 UI 渲染、主题、商店交互。
3. 双人协作已验证；4 人、观战、掉线重连、版本投票尚未重新验证。
4. 0.4.2 完整包已解压到 `.external/Stronghold-Protocol-042`；
   `.external/Stronghold-Protocol` 现在只保留数据快照（`data/`），不包含 0.4.0
   服务器代码。
5. `scripts/verify_room_flow.py` 的默认数据/版本已改为
   `act3autochess@V3_1_1`，并新增 `--data-dir`，旧版本可显式传参。
6. 新增 `scripts/verify_coop_flow.py`；`sandbox` 状态映射现在也会把
   `room.code` 映射为 `room_id`（之前只认 `roomId` / `room_id` / `id`）。

## 5. 复现命令

```powershell
# 0.4.2 完整包 + V3_1_1 单人
python scripts/verify_room_flow.py --url ws://127.0.0.1:3010/ws

# 0.4.2 完整包 + V3_1_1 双人
python scripts/verify_coop_flow.py --url ws://127.0.0.1:3011/ws

# 0.4.0 + V3_1 回归
python scripts/verify_room_flow.py --url ws://127.0.0.1:3001/ws `
  --version act3autochess@V3_1 `
  --data-dir .external/Stronghold-Protocol/data/versions/act3autochess-v3_1
python scripts/verify_coop_flow.py --url ws://127.0.0.1:3005/ws `
  --version act3autochess@V3_1 `
  --data-dir .external/Stronghold-Protocol/data/versions/act3autochess-v3_1
```
