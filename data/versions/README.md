# 本地版本数据

真实卫戍协议数据不进入 Git；把 Stronghold-Protocol 生成的数据目录放在这里：

```text
data/versions/
  act3autochess-v3_1/   # 规程·序列Ⅰ（当前默认）
  act2autochess-v2_2/   # 盟约·下半（历史）
```

每个目录必须包含 `config.json`，以及 `chess.json`、`enemies.json`、`items.json`、
`bonds.json`、`bosses.json`、`waves.json`、`stages.json`、`garrisons.json`、
`bands.json`。`effects.json`、`tokens.json`、`factions.json` 等会作为可选补充读取。

也可以不复制，直接把 `ARK_GAMER_STRONGHOLD_DATA_DIR` 指向已有目录，或用
`--data-dir` 传入。默认选择最新版本：

```powershell
ark-gamer data versions
ark-gamer data check-update --fetch
```
