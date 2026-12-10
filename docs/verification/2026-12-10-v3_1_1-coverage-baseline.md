# V3_1_1 覆盖率基线重建（2026-12-10）

## 1. 完整包

```text
file      Stronghold-Protocol-v0.4.2.zip
bytes     1199194087
sha256    05266fd656c7b1fe8f43faddf60480293d34e170576b3deb87faf447a4f4def3
source    https://github.com/sganggs/Stronghold-Protocol/releases/tag/v0.4.2
install   .external/Stronghold-Protocol-042
```

校验结果与 GitHub Release 的 asset digest 一致。完整包包含
`node_modules`、`public/assets`、`data/versions/act3autochess-v3_1_1`。

完整包启动与单人房间已复验：

```text
Stronghold Protocol: Alliance v0.4.2
[versions] enabled: act3autochess@V3_1_1 (第三期下半, default)
room=XRJY  LP=25  kills=4 leaks=0
```

双人协作也已复验：

```text
room=NDRJ  host LP=40 guest LP=25  UNITE
```

## 2. 基线条目

命令：

```powershell
ark-gamer data effect-coverage `
  --data-dir .external/Stronghold-Protocol/data/versions/act3autochess-v3_1_1 `
  --json-report data/processed/effect-coverage-act3.json `
  --report data/processed/effect-coverage-act3.md

python scripts/report_enemy_effects.py `
  --data-dir .external/Stronghold-Protocol/data/versions/act3autochess-v3_1_1 `
  --output data/processed/sim_eval/enemy-effects-act3.json

python scripts/report_coverage_domains.py `
  --data-dir .external/Stronghold-Protocol/data/versions/act3autochess-v3_1_1

python scripts/report_backlog.py
python scripts/backlog.py validate
python scripts/backlog.py render
```

当前基线：

```text
keys            1307
entries         5516
supported        556 keys / 3153 entries
partial          367 keys / 1633 entries
unsupported      360 keys /  675 entries
not_applicable    24 keys /   55 entries
```

## 3. V3_1 → V3_1_1 差异

数据差异：

```text
chess    +2  (chess_char_1_20_a/b, charId=char_4169_caledo, 镜匠)
enemies  +2  (enemy_1111_ucommd_2, enemy_1401_pogpro_2)
enemies  -3  (enemy_10163_mnctur_2, enemy_10196_ubba_2, enemy_1405_boomer_2)
effects  +3  (aceffect_enemy_37/38/39)
effects  -1  (aceffect_band_85)
```

覆盖率键差异：

```text
coverage keys  +11 / -13
changed keys     31 (status and/or count)
```

新增的 11 个键当前全部为 unsupported：

```text
base_damage
bond_eff_kjerag[storm].base_time
bond_eff_kjerag[storm].interval
bond_eff_kjerag[storm].time_per_stack
damage_per_stack
end_duration
ex_bond_char_cnt
hp_ratio_1
hp_ratio_2
slow_down_duration
talent_range_flag
```

其中：

- 谢拉格风暴相关 3 个键进入 bond 域；
- `base_damage` / `damage_per_stack` / `end_duration` / `ex_bond_char_cnt`
  进入 bond/damage 域；
- `hp_ratio_1` / `hp_ratio_2` 来自新干员镜匠天赋；
- `slow_down_duration` / `talent_range_flag` 来自新增技能；
- 镜匠（`char_4169_caledo`）目前没有专属 `kits.py` 条目，只能走通用解析。

## 4. 更新文件

```text
docs/backlog/coverage-baseline.json
docs/backlog/coverage-domains.json
docs/backlog/effect-keys-act3.csv          727 行
docs/backlog/enemy-skill-records-act3.csv   92 行
docs/backlog/missing-mechanics.json
docs/backlog/missing-mechanics.md
data/processed/effect-coverage-act3.json
data/processed/effect-coverage-act3.md
data/processed/sim_eval/enemy-effects-act3.json
```

域变化：

```text
bond    unsupported 4  (V3_1 为 0)
damage  unsupported 4  (V3_1 为 0)
element unsupported 0
```

`scripts/report_coverage_domains.py` 现在同时写 `coverage-baseline.json` 和
`coverage-domains.json`，避免只更新域报告、遗漏基线。

## 5. 测试

覆盖率相关测试已切到 V3_1_1 基线：

- `tests/test_effect_coverage.py` 的回归测试使用
  `.external/.../act3autochess-v3_1_1` 和 `coverage-baseline.json`；
- `tests/test_coverage_domains.py` 校验 V3_1_1 的 `coverage-domains.json`，
  并明确允许 bond/damage 各 4 个 unsupported 长尾键。

完整检查：

```text
pytest:              632 passed
ruff check:          All checks passed
ruff format --check: 231 files already formatted
```

## 6. 边界

1. `docs/backlog/data01-workpackages.json` / `.md` 是更早的工作包台账，
   生成器不在本仓库中，本轮没有重新生成；当前基线以
   `coverage-baseline.json` / `coverage-domains.json` 为准。
2. DATA-01 仍是 `partial`：新增的 11 个 unsupported 键和镜匠 kit 需要后续
   分批实现。
3. 本次只重建 Python 引擎的 blackboard 覆盖率基线，不改变真实服务器
   0.4.2 的战斗模拟保真度。
