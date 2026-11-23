# 版本化更新与更新检查（2026-11-22）

## 1. 版本判定

当前 CN `activity_table.json` 的赛季入口：

```text
autoChessData.versionInfoDict.V3_1:
  activityId = act3autochess
  seasonName = 规程
  startTime  = 2026-11-08

activity.AUTOCHESS.act3autochess.V3_1
```

旧赛季入口 `activity.AUTOCHESS_SEASON.act2autochess` 已不在 master。
因此：

| 版本 | 赛季 | 状态 |
|---|---|---|
| `act3autochess@V3_1` | 规程·序列Ⅰ | 默认 |
| `act2autochess@V2_2` | 盟约 第二期下半（0.3.3） | 历史/回归基线 |

## 2. 新增能力

- `ark_gamer.data.versions`：赛季/子版本检测、模式解析、数据目录发现。
- `ark_gamer.data.update_check`：本地数据 vs 官方 `activity_table.json`。
- `load_stronghold_data()` / `build_wave_scenario()` /
  `build_scenario_from_observation()` 的 `data_dir`、`mode_id` 均可省略。
- `ark-gamer data versions`
- `ark-gamer data check-update [--fetch] [--fail-on-outdated]`
- 知识库导入默认使用检测到的版本标签。

## 3. 本地数据

自动发现结果（2026-11-22）：

```text
act3autochess@V3_1  regulation  mode_single_5
act2autochess@V2_2  covenant    mode_single_normal
act2autochess@V2_1  covenant    mode_single_normal
act1autochess@V1_2  covenant    mode_single_normal
act1autochess@V1_1  covenant    mode_single_normal
```

规程 `data summary`：

```text
chess=310 enemies=343 items=116 bonds=26 bosses=16
waves=50 stages=12 garrisons=334 bands=61 effects=465
tokens=34 factions=93 choices=9 backups=3
```

知识库导入：

```text
act3autochess@V3_1：2113 个实体，2580 条关系
```

## 4. 更新检查

```powershell
.\.venv\Scripts\python.exe -m ark_gamer data check-update `
  --activity-table .external/prts-activity-table.json `
  --now 2026-11-22T00:00:00Z
```

结果：`current`。

记录数全部一致：

```text
chess=310 items=116 bands=61 bonds=26
effects=465 bosses=16 factions=93
```

`garrisonDataDict` 不参与比较：`garrisons.json` 只包含被干员/blackboard
引用的驻防，官方表可能多出未引用记录（本次为 `garrison_193_b`）。

## 5. 当前规程离线战斗链

```powershell
.\.venv\Scripts\python.exe scripts\simulate_full_match.py --life 999 --match-seed 1
```

```text
version=act3autochess@V3_1
mode=mode_single_5
match_seed=1
rounds_played=14
life_remaining=905
round14=act3autochess_h07_03_s
```

真实生命 28（seed=1）：

```text
rounds_played=11
life_remaining=0
```

说明：引擎能连续步进当前版本 14 个 wave；合法 28 生命通关仍受固定阵容的
阻挡/索敌/漏怪控制限制。

## 6. 当前规程覆盖

敌人技能/状态：

```text
enemies=343
with_skills=122
with_supported_skills=74
with_statuses=14
with_talent_effects=125
skill_records=189
supported_skill_records=93
unsupported_skill_records=96
```

效果覆盖：

```text
supported:   297 键 / 2383 条
partial:     156 键 / 853 条
unsupported: 856 键 / 2281 条
total:      1309 键 / 5517 条
```

## 7. 测试

```text
pytest: 120 passed
ruff check: All checks passed
ruff format --check: 122 files already formatted
mypy: Success
```
