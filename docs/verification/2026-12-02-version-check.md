# 官方版本核对与全量测试（2026-12-02）

## 1. 环境

```text
OS        Windows 10/11
Python    3.13.9
ark-gamer 0.3.1 / schema 0.2.0
```

数据来源：

- act3：`.external/Stronghold-Protocol/data/versions/act3autochess-v3_1`，
  固定到上游 `v0.4.0`（与 `docs/backlog/data-manifest.json` 的 SHA256 一致）。
- act2：`.external/Stronghold-Protocol/data`（上游 master 根数据）。
- 官方表：`.external/prts-snapshots/activity_table.json`，由
  `ark-gamer data check-update --fetch` 抓取。
- PRTS 技能表：`.external/prts-skill-table.json`（`skill_table.json`，1919 个技能）。

## 2. 官方当前版本

```text
version     act3autochess@V3_1_1
label       规程 V3_1_1
start       2026-12-02 07:00 CST
end         2099-09-08 03:59 CST
counts      chess=312 items=116 bands=61 bonds=26
            effects=467 bosses=16 factions=93
```

`V3_1_1` 是 `V3_1` 之后的新子版本，于 2026-12-02 当天切换。

## 3. 本地版本

```text
version     act3autochess@V3_1
counts      chess=310 items=116 bands=61 bonds=26
            effects=465 bosses=16 factions=93
```

## 4. 更新检查结果

```powershell
ark-gamer data check-update --fetch
```

结论：`data-mismatch`。

| 检查项 | 状态 | 本地 | 官方 |
|---|---|---|---|
| local.version | info | `act3autochess@V3_1` | — |
| upstream.version | info | — | `act3autochess@V3_1_1` |
| local.files | pass | 核心文件齐全 | — |
| version.compare | pass | `V3_1` | `V3_1_1` |
| count.chess | **fail** | 310 | **312** |
| count.effects | **fail** | 465 | **467** |
| count.items / bands / bonds / bosses / factions | pass | 一致 | 一致 |
| local.upstream_data | warn | 未放在 `data/versions/` | — |

差异原因是官方新增 2 名干员与 2 条效果，不是本地数据损坏：

- 上游 `Stronghold-Protocol` 的 `v0.4.0` 与 `v0.4.1` 两个标签，
  `data/versions/act3autochess-v3_1` 仍是 `act3autochess@V3_1` / 310 / 465。
- 官方 `V3_1_1` 的 312 / 467 尚未出现在上游生成的版本数据中。

在官方 `V3_1_1` 数据进入上游之前，本地无法通过重新生成消除该差异。

## 5. 测试

安装上游数据后（`.external/Stronghold-Protocol` + PRTS 技能表）：

```text
pytest:              363 passed
ruff check:          All checks passed
ruff format --check: 192 files already formatted
```

未安装上游数据时（仅仓库自带示例）：

```text
pytest: 284 passed, 79 skipped
```

79 个跳过项均由真实数据缺失触发；安装后全部转为通过。

## 6. 结论与后续

1. 代码层与上游 `0.4.0` / `0.4.1` 的生成数据一致，本地测试全绿。
2. 数据层落后官方一个子版本（`V3_1` → `V3_1_1`），当前不能宣称与线上赛季完全一致。
3. 待上游重新生成 `V3_1_1` 数据后：
   - 更新 `.external/Stronghold-Protocol` 或 `data/versions/act3autochess-v3_1/`；
   - 重新生成 `docs/backlog/data-manifest.json`（commit 与 SHA256）；
   - 重跑 `pytest` 与 `data check-update`，确认状态回到 `current`。
4. `data-manifest.json` 中固定的 commit `309dbf2…` 已被上游改写，无法直接检出；
   当前以 `v0.4.0` 标签的 SHA256 作为等价基线。
