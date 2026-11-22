# 数据来源、版本映射与核对方法

本文说明项目使用的数据源、版本检测与更新检查、如何把 PRTS 记录映射到各版本基线，以及哪些差异可以合并、哪些必须隔离。当前默认 `act3autochess@V3_1`，历史核对见 [`verification/2026-11-22-prts-audit.md`](verification/2026-11-22-prts-audit.md)，版本化验证见 [`verification/2026-11-22-versioning.md`](verification/2026-11-22-versioning.md)。

## 1. 来源层级

| 优先级 | 来源 | 用途 | 是否可覆盖模式内数值 |
|---|---|---|---|
| 1 | 本地 Stronghold-Protocol 生成数据（默认 `act3autochess@V3_1`；历史 `act2autochess@V2_2`） | 对局、结算、训练反馈的运行时基线 | 是（按版本） |
| 2 | PRTS `activity_table.json` 的当前赛季（当前 `activity.AUTOCHESS.act3autochess.V3_1`） | 版本/子版本、记录数、更新检查 | 只核对，不直接覆盖 |
| 3 | PRTS 同赛季存档（0.3.3：`alliance_2nd_p2.json`，`act2autochess` V2_2） | 旧赛季字段级核对 | 只核对，不直接覆盖 |
| 4 | PRTS `excel/skill_table.json`、`character_table.json`、`enemy_database.json` | 基础游戏技能 blackboard、干员/敌人元数据 | 只核对，不直接覆盖 |
| 5 | PRTS Wiki 页面 | 规则解释、描述、人工交叉验证 | 不作为数值来源 |

> **当前官方 vs 本项目默认（2026-11-22）**：当前 CN `excel/activity_table.json` 的赛季入口是
> `activity.AUTOCHESS.act3autochess.V3_1`（规程·序列Ⅰ）；`activity.AUTOCHESS_SEASON.act2autochess`
> 已不在 master。本项目默认数据版本为 `act3autochess@V3_1`，并保留
> `act2autochess@V2_2`（0.3.3）作为历史/回归基线。重建旧赛季必须使用 pin
> `17759cc8cdf37388414145d16262a3a06f3ab25e`（CN 2.7.81），不能用当前 master。

原则：**同一版本内，生成数据是运行时事实；PRTS 用于证明“没有漏、值是否一致”。** 跨版本数据只记录差异，不合并。

## 2. 版本映射

| 本项目 | 上游数据 | PRTS 路由/存档 | 关键标识 |
|---|---|---|---|
| 默认：规程·序列Ⅰ | `.external/Stronghold-Protocol/data/versions/act3autochess-v3_1` 或 `data/versions/act3autochess-v3_1/` | `activity_table.json` 的 `activity.AUTOCHESS.act3autochess.V3_1` | `config.season = act3autochess`，`V3_1` |
| 历史：盟约 第二期下半 | `.external/Stronghold-Protocol-033/data`（0.3.3）或 0.4.0 根 `data/` | `alliance_2nd_2` / `alliance_2nd_p2.json` | `config.season = act2autochess`，`V2_2` |

两条线不能混用：

- 0.3.3 的干员招募 ID、关卡 ID、策略/盟约集合与 0.4.0 不同。
- 0.4.0 新增 `equipSlotNum`、`canFuse`、`bandType`、`bloodDataDict` 等字段；0.3.3 没有。
- 例如 0.3.3 的 `chess_char_1_20_a/b`（雷蛇）在 0.4.0 的 `charChessDataDict` 中不存在；0.4.0 新增 46 条干员记录。
- 规程单人模式 ID 是 `mode_single_1..20`，标准/险境默认 `mode_single_5`；旧 `mode_single_normal` 只作为兼容别名。

## 2.1 版本检测与更新检查

生成数据目录只带 `config.season`，旧赛季没有子版本字段；`ark_gamer.data.versions`
会按以下顺序确定版本：

1. 显式 `--version-id`（如 `act3autochess@V3_1`）；
2. `config.version`（如果生成器写入）；
3. 目录名中的 `-v3_1` / `-v2_2`；
4. 已知赛季的最终子版本（`act2autochess` → `V2_2`，`act3autochess` → `V3_1`）。

默认数据目录按“新版本优先”自动选择：

```text
data/versions/
.external/Stronghold-Protocol/data/versions/
.external/Stronghold-Protocol/data/
.external/Stronghold-Protocol-033/data/
```

常用命令：

```powershell
# 本地有哪些版本
ark-gamer data versions

# 对比官方当前赛季；--fetch 从 PRTS 下载最新 activity_table.json
ark-gamer data check-update --fetch

# 只看本地/官方版本与记录数，适合 CI
ark-gamer data check-update --activity-table .external/prts-activity-table.json --json

# 版本不是 current 时返回 1
ark-gamer data check-update --fail-on-outdated
```

更新检查会读取：

- `autoChessData.versionInfoDict`：`activityId`、`versionId`、`startTime`、`endTime`；
- 兼容 `activity.AUTOCHESS_SEASON.<season>`（盟约）和
  `activity.AUTOCHESS.<season>.<version>`（规程）；
- 本地 `config.json` + `chess/items/bands/bonds/effects/bosses/factions` 数量。

状态：

| 状态 | 含义 |
|---|---|
| `current` | 本地赛季/子版本与官方当前一致，记录数一致 |
| `outdated` | 官方已有更新的赛季/子版本，本地需更新 |
| `ahead` | 本地版本比官方当前更新（预发布/测试数据） |
| `data-mismatch` | 版本一致，但记录数不同，需要重新生成数据 |
| `error` | 核心文件缺失或无法解析 |

`garrisons.json` 只包含被干员/blackboard 引用的驻防，官方 `garrisonDataDict` 可能多出未引用记录，
因此不参与数量比较。

## 3. 机器可读快照

PRTS 的查询页 `https://static.prts.wiki/app/spdatabase/index.html` 由前端脚本拼接数据。实际接口：

```text
# 同赛季存档（0.3.3）
https://static.prts.wiki/app/spdatabase/archive/alliance_2nd_p2.json

# 基础表
https://torappu.prts.wiki/gamedata/latest/excel/character_table.json
https://torappu.prts.wiki/gamedata/latest/excel/skill_table.json
https://torappu.prts.wiki/gamedata/latest/levels/enemydata/enemy_database.json

# 当前规程（更新检查）
https://torappu.prts.wiki/gamedata/latest/excel/activity_table.json
```

下载并记录校验和：

```powershell
.\.venv\Scripts\python.exe scripts\fetch_prts_snapshots.py
```

快照保存在 `.external/prts-snapshots/`，`manifest.json` 记录 URL、字节数、SHA-256 和抓取时间；原始快照不进入仓库。

## 4. 核对内容

`ark-gamer data audit-prts` 做以下检查：

1. **版本**：上游 `config.season` 是否等于 `act2autochess`；PRTS 存档是否包含该赛季。
2. **ID/数量**：干员、装备、策略、盟约、领袖、效果、驻防/特性。
3. **招募元数据**：`status`（精英阶段/等级/技能等级/模组等级）、`bonds`、`garrisonIds`、升级链。
4. **技能 blackboard**：按 `chess.skill.level` 取 PRTS `skill_table` 对应等级，逐键比较 `bb + bbStr`。
5. **敌人基础属性**：HP/ATK/DEF/RES/攻击间隔/移速/攻速/阻挡/质量等级等；`seasonOverride` 字段列出的属性跳过并单独记录。
6. **领袖血池**：FUNNY/NORMAL/HARD/ABYSS 四档。
7. **装备/盟约/策略元数据**：价格、升级链、效果 ID、描述（去除 PRTS 富文本标签后比较）。
8. **字段完整性**：空描述、空能力、DIY 干员等；同时检查 PRTS 是否也为空。
9. **引用完整性**：升级链、盟约、驻防、装备、领袖、波次 spawn 是否都能解析。

PRTS 独有记录分为三类，不视为“上游缺失”：

- 其他期次/模式的驻防、敌人；
- PRTS 全局敌人表（2234 条）中不属于本模式池的记录；
- 0.4.0 `act3autochess` 的新增内容。

## 5. 冲突处理

| 情况 | 处理 |
|---|---|
| ID、数量、技能 blackboard、血池不一致 | 视为失败，先查版本/关卡再修数据 |
| 敌人属性不一致但上游标了 `seasonOverride` | 视为模式内有意覆盖，保留上游值 |
| 描述文字不一致 | 记录为警告；人工判断是笔误、旧版描述还是 PRTS 更新 |
| PRTS 独有记录 | 只在报告中列出，不写入旧版本 |
| 新版本字段/规则 | 单独版本目录，不参与旧版本校准 |

## 6. 复现

```powershell
# 1) 下载/刷新快照（可选，已有快照可跳过）
.\.venv\Scripts\python.exe scripts\fetch_prts_snapshots.py

# 2) 运行核对并输出 Markdown + JSON
ark-gamer data audit-prts `
  --data-dir .external/Stronghold-Protocol-033/data `
  --prts-archive .external/prts-snapshots/alliance_2nd_p2.json `
  --skill-table .external/prts-snapshots/skill_table.json `
  --enemy-database .external/prts-snapshots/enemy_database.json `
  --report data/processed/prts-audit.md `
  --json-report data/processed/prts-audit.json

# 3) 重新导入 0.3.3 知识库
ark-gamer knowledge import-stronghold `
  --data-dir .external/Stronghold-Protocol-033/data `
  --version act2autochess@V2_2 `
  --db data/processed/knowledge-real.db

# 4) 导入当前规程数据（默认自动选择最新版本）
ark-gamer knowledge import-stronghold `
  --data-dir .external/Stronghold-Protocol/data/versions/act3autochess-v3_1 `
  --version act3autochess@V3_1 `
  --db data/processed/knowledge-real.db
```

## 7. 已知边界

- PRTS 是社区 Wiki，不是官方数据接口；页面/存档可能随游戏更新变化，必须记录抓取时间和 SHA-256。
- PRTS 的富文本标签、`\\n` 转义与上游的纯文本/真实换行不同；核对时只做展示层归一化，不修改原始数据。
- 当前 PRTS 基础表是“最新版本”，可能与 0.3.3 发布时的客户端数据存在时间差；这类差异只能标记，不能自动判定谁对。
- 数据完整不等于效果已实现。技能/盟约/装备/敌人效果进入 Python 引擎仍需逐条建模与校准。
