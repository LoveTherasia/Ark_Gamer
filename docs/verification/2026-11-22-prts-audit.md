# PRTS 多来源数据核对（2026-11-22）

> 历史记录：本文核对的是 `act2autochess@V2_2`（0.3.3）。当前默认数据版本已切到
> `act3autochess@V3_1`，见 [`2026-11-22-versioning.md`](2026-11-22-versioning.md)。

## 1. 结论

对 Stronghold-Protocol **0.3.3** 的真实数据与 PRTS 同赛季机器可读存档做了字段级核对：

- **数量与 ID 完整**：干员 266、装备 115、策略 40、盟约 23、领袖 10、效果 361，均与 PRTS `alliance_2nd_p2.json` 的 `act2autochess` 数据一致。
- **技能数值完整**：638 条技能实例（普通/精锐重复计入）按 `skill.level` 与 PRTS `skill_table` 对应等级的 blackboard 逐键比较，**0 条差异**。
- **领袖血池完整**：10/10 的四档血池一致。
- **敌人基础属性基本一致**：249 个敌人全部能在 PRTS 全局敌人表中找到；2151 项属性核对，2 项差异（`massLevel`）；另有 2 个敌人的 ATK 差异由上游 `seasonOverride` 有意覆盖。
- **没有可安全补入的 0.3.3 记录**：PRTS 多出的记录属于其他期次/其他模式，或 0.4.0 规程，不能合并。
- **两处需要人工确认的冲突**：`egirShip` 描述中的吞噬优先级文字，以及两个“假想敌：铳”的 `massLevel`（8 vs 10）。

因此，0.3.3 的**数据层**已经基本齐全；“所有技能/盟约/装备/敌人效果已在 Python 引擎中生效”仍未完成，这是模拟器实现问题，不是数据缺失问题。

## 2. 数据源与版本

| 项目 | 值 |
|---|---|
| 上游 | `Stronghold-Protocol-033/data`，包版本 0.3.3（2026-10-25） |
| 上游赛季 | `config.season = act2autochess` |
| PRTS 存档 | `alliance_2nd_p2.json`，`activity.AUTOCHESS_SEASON.act2autochess`，版本键 `V2_2` |
| PRTS 路由 | `alliance_2nd_2`（Alliance 2nd Phase Update #2） |
| 技能表 | PRTS `excel/skill_table.json` |
| 敌人表 | PRTS `levels/enemydata/enemy_database.json` |
| 0.4.0 隔离参考 | PRTS `activity_table.json` 的 `act3autochess/V3_1`（未合并） |

PRTS 相关页面：

- <https://prts.wiki/w/卫戍协议：盟约/PRTS盟约记录>
- <https://prts.wiki/w/卫戍协议：盟约_下半/PRTS盟约记录>
- <https://prts.wiki/w/卫戍协议·规程/PRTS盟约记录>
- <https://prts.wiki/w/卫戍协议/帮助>
- <https://static.prts.wiki/app/spdatabase/index.html>

## 3. 快照校验和

抓取时间：2026-11-22。原始快照位于 `.external/`，不进入仓库。

| 文件 | 字节 | SHA-256 |
|---|---:|---|
| `alliance_2nd_p2.json` | 2,684,507 | `0D77A8117275B1BBBC5CA8997FECF5B6A0E27D6B465D473B2A1F663AE18C38F6` |
| `character_table.json` | 8,238,264 | `0349615D87B40BC6C2E995B18ACE08F15FD3446E8279AF45F64001570BF54537` |
| `skill_table.json` | 7,344,148 | `10A439879C0028EECBDFD7406EB59343510640686D9BD0CF251A230B17CFAC98` |
| `enemy_database.json` | 6,890,009 | `D499651643C8CEC5444DAD5908A2FC3C7FC7718D22D8AB321D087F0FEA1F9DF5` |
| `activity_table.json`（0.4.0） | 8,682,157 | `01C55BE2B78300F6806C88EAE7D87F4920339167CC338B6A740BD6707AF47061` |

> 字节数来自本机快照；如重新抓取，PRTS 可能已更新，必须以新 `manifest.json` 的校验和为准。

## 4. 核对结果

### 4.1 数量与 ID

| 类别 | 上游 | PRTS 同赛季 | 共享 | 缺失 | 备注 |
|---|---:|---:|---:|---:|---|
| 干员 `chess` | 266 | 266 | 266 | 0 | 含 8 条 DIY，无 `charId` 属设计 |
| 装备 `items` | 115 | 115 | 115 | 0 | |
| 策略 `bands` | 40 | 40 | 40 | 0 | PRTS 另有 `band_zumama` 全局记录，不在本季列表 |
| 盟约 `bonds` | 23 | 23 | 23 | 0 | |
| 领袖 `bosses` | 10 | 10 | 10 | 0 | |
| 效果 `effects` | 361 | 361 | 361 | 0 | |
| 驻防/特性 `garrisons` | 249 | 320 | 249 | 0 | PRTS 多出 71 条其他期次记录，未合并 |

### 4.2 技能

- 核对对象：`chess.skills[].bb + bbStr`。
- 参考：PRTS `skill_table[skillId].levels[level - 1].blackboard`。
- 结果：**638 条技能实例，0 缺失，0 数值差异**。
- 覆盖普通与精锐形态；同一技能在不同干员形态下重复计入。

雷蛇「反击电弧」的 blackboard（`atk=1.05`、`attack@max_target=3`、`base_attack_time=0.7` 等）与 PRTS 完全一致；Python 引擎尚未执行这些效果，属于引擎缺口，不是数据缺口。

### 4.3 敌人

- 249/249 个上游敌人均存在于 PRTS 全局敌人表。
- 属性核对字段：HP、ATK、DEF、RES、攻击间隔、移速、攻速、阻挡数、攻击半径、质量等级、嘲讽等级、每秒回血。
- 2151 项有效属性中 2 项差异：

| 敌人 | 字段 | 上游 0.3.3 | PRTS 最新 |
|---|---|---:|---:|
| `enemy_9017_achunt` | `massLevel` | 8 | 10 |
| `enemy_9017_achunt_2` | `massLevel` | 8 | 10 |

- 2 个 ATK 差异属于上游显式 `seasonOverride`，保留上游值：

| 敌人 | 字段 | 上游 | PRTS 基础值 | 覆盖标记 |
|---|---|---:|---:|---|
| `enemy_10067_ftsjc` | `atk` | 400 | 800 | `seasonOverride: ["atk"]` |
| `enemy_1439_dslntf` | `atk` | 400 | 500 | `seasonOverride: ["atk", "talentBlackboard"]` |

`massLevel` 影响位移/重量相关技能。当前没有 0.3.3 客户端原始表可直接裁决 8 还是 10，先记录为待确认，不用 PRTS 最新值覆盖。

### 4.4 领袖

10/10 的四档血池（FUNNY/NORMAL/HARD/ABYSS）一致，例如：

```text
boss_1: FUNNY 247500 / NORMAL 675000 / HARD 1800000 / ABYSS 3600000
```

### 4.5 装备/盟约/策略元数据

- 装备 115/115：`identifier`、价格、持续时间、升级链、`effectId`、`giveBondId` 等一致。
- 策略 40/40：排序、总生命、胜利次数、奖励系数、描述一致。
- 盟约 23/23：激活人数、计数模式、类型、排序、核心标记一致。
- 盟约描述 1 处文字冲突：

| 盟约 | 上游 0.3.3 | PRTS |
|---|---|---|
| `egirShip`（阿戈尔） | “【阿戈尔】之间优先更靠**左和上**的干员发起吞噬” | “【阿戈尔】之间优先更靠**下和左**的干员发起吞噬” |

该差异会影响吞噬顺序，需结合 0.3.3 实机/客户端文本确认；在确认前不修改上游。

### 4.6 空字段

| 字段 | 数量 | 说明 |
|---|---:|---|
| 敌人无 `desc` | 3 | `enemy_9016_acstmr`、`enemy_9019_actrpb`、`enemy_9020_actrpc`；PRTS 也为空 |
| 敌人无 `abilities` | 23 | PRTS 同一批记录也没有额外能力 |
| DIY 干员无 `charId`/技能 | 8 | 游戏设计，非缺失 |

## 5. 0.4.0 隔离对比

PRTS `activity_table.json` 中的 `act3autochess/V3_1`（规程·序列Ⅰ）与 0.3.3 的 `act2autochess` 不是同一套数据：

| 类别 | 0.3.3 | 0.4.0 | 共享 ID | 仅 0.4.0 | 仅 0.3.3 |
|---|---:|---:|---:|---:|---:|
| 干员 `charChessDataDict` | 266 | 310 | 264 | 46 | 2 |
| 装备 `trapChessDataDict` | 115 | 116 | 91 | 25 | 24 |
| 策略 `bandDataListDict` | 40 | 61 | 17 | 44 | 23 |
| 盟约 `bondInfoDict` | 23 | 26 | 22 | 4 | 1 |
| 效果 `effectInfoDataDict` | 361 | 465 | 276 | 189 | 85 |
| 领袖 `bossInfoDict` | 10 | 16 | 9 | 7 | 1 |
| 关卡 `stageDatasDict` | 11 | 10 | 0 | 10 | 11 |

> 表中 0.3.3 列的关卡数使用 PRTS 赛季表 `stageDatasDict`（11）；上游 `stages.json` 为 13（含 escaped 关卡），两者不是同一集合。

结论：

- 0.4.0 新增了莱塔尼亚、伊比利亚、乌萨斯、谢拉格等盟约，以及大量策略/效果/关卡。
- 0.3.3 的雷蛇（`chess_char_1_20_a/b`）在 0.4.0 干员表中不存在；0.4.0 另有 46 条新干员。
- 关卡 ID 完全不重叠，不能把 0.4.0 的波次/敌人/策略直接灌入 0.3.3。

## 6. 知识库补全

`knowledge import-stronghold` 现在除干员/敌人/装备/盟约/策略/波次/关卡外，还导入：

- 效果（361）
- 驻防/特性（249）
- 技能（285 个去重技能）
- 召唤物/地图角色（22 个去重 token）
- 关卡使用 `stage:<id>`、token 使用 `token:<id>` 命名空间，避免与波次/敌人 ID 冲突

实测：

```text
实体 1671，关系 2223
- operator 266
- enemy 259（249 敌人 + 10 领袖）
- equipment 115
- bond 23
- strategy 40
- mechanic 946（技能 285 + 效果 361 + 驻防 249 + 波次 38 + 关卡 13）
- other 22（token）
```

关系包括：`has_skill`、`has_garrison`、`has_effect`、`has_token`、`spawns_enemy`、`summons_boss`、`grants_bond`、`requires_bond`、`contributes_to_bond`、`available_to` 等。这样知识库可以按版本检索“某干员的技能/驻防/效果链”，而不只是干员名称和基础属性。

## 7. 复现

```powershell
# 下载快照
.\.venv\Scripts\python.exe scripts\fetch_prts_snapshots.py

# 核对
ark-gamer data audit-prts `
  --data-dir .external/Stronghold-Protocol-033/data `
  --prts-archive .external/prts-snapshots/alliance_2nd_p2.json `
  --skill-table .external/prts-snapshots/skill_table.json `
  --enemy-database .external/prts-snapshots/enemy_database.json `
  --report data/processed/prts-audit.md `
  --json-report data/processed/prts-audit.json

# 知识库
ark-gamer knowledge import-stronghold `
  --data-dir .external/Stronghold-Protocol-033/data `
  --db data/processed/knowledge-real.db
```

审计结论状态为 `warn`（不是 `fail`）：仅有两处需要人工确认的文本/质量等级差异，没有缺记录或技能数值错误。

## 8. 仍未完成

1. 技能/盟约/装备/敌人效果尚未逐条进入 Python 战斗引擎；当前 core 仍只做基础攻击。
2. `massLevel` 与 `egirShip` 描述冲突尚未用 0.3.3 客户端原始数据裁决。
3. 0.4.0 仅做数量/ID 对比，未做字段级规则迁移。
4. PRTS 基础表是“latest”，与 0.3.3 发布时间存在时间差；技能/敌人表后续变化需重新跑审计。
