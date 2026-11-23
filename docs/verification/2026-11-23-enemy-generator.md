# 出怪生成器对拍（2026-11-23）

## 1. 目标

把上游 Stronghold-Protocol 的官方出怪生成器移植到 Python，并用同一份数据、
同一 seed 与 JS 输出逐回合对拍。

实现：

```text
src/ark_gamer/simulator/enemy_generator.py
```

覆盖 P0 backlog：

- `GEN-01` match seed → RNG
- `GEN-02` 关卡 / 特训类型 / Boss
- `GEN-03` 15 回合类型表与 pick
- `GEN-04` 占位符替换 / 数量 / 时间窗

并额外完成 P1 的 `GEN-06` 规程版本差异。

## 2. 种子链

```text
match seed
  → deriveSeed(seed, "setup")
  → mulberry32
  → 关卡 / 类型 / Boss
  → deriveSeed(setupRng.state(), "waves:schedule")
  → 15 回合类型表
  → pickRoundEntry
  → templateSpawns
```

Python 实现与 `server/sim/rng.js` 一致：

- `deriveSeed` 使用同一 int32 哈希；
- `mulberry32` 逐步 `& 0xffffffff`；
- `weightedPick`、Fisher–Yates shuffle、加权 entry 选择顺序一致；
- `pickRoundEntry` 的候选 entry 按 key 排序，与 JS `entryList` 一致。

## 3. 对拍 fixture

```text
tests/fixtures/upstream_act3_seed1.json
tests/fixtures/upstream_act2_seed42.json
```

每个 fixture 包含：

- stageId / factions / bossId / hiddenBossId；
- 15 回合 typeSlots；
- 15 回合 picks；
- 每回合 templateId 与 spawns（key/count/time/interval/routeIndex）。

生成方式（在 Stronghold-Protocol 仓库内）：

```js
const data = loadData('./data/versions/act3autochess-v3_1', ...);
const gd = new GameData(data, 'mode_single_5');
const setup = setupMatchWaves(gd, createRng(deriveSeed(1, 'setup')));
// buildNormalWave / buildBossWave for r = 1..15
```

## 4. 对拍结果

### 规程 act3autochess@V3_1 / mode_single_5 / seed=1

```text
stageId = act3autochess_m03
factions = [REBORN, CRITIC]
bossId = boss_3
hiddenBossId = boss_15
typeSlots = REBORN,SPECIAL,CRITIC,SPECIAL,REBORN,REBORN,REBORN,
            SPECIAL,SPECIAL,SPECIAL,SPECIAL,CRITIC,SPECIAL,CRITIC,CRITIC
```

15 回合 picks、templateId、每个 spawn 的 key/count/time/interval/routeIndex
全部与 JS 一致。

### 盟约 act2autochess@V2_2 / mode_single_normal / seed=42

同一套 Python 实现，15 回合全部与 JS 一致。

### 测试

```text
pytest tests/test_enemy_generator.py
# 5 passed
```

包括：

- mulberry32 浮点序列对拍；
- battleId 前缀 base36 解码 seed；
- act3 seed=1 全 15 回合对拍；
- act2 seed=42 全 15 回合对拍；
- seed 生成场景选中 `act3autochess_h07_03_s`。

## 5. 当前用法

```powershell
# 当前规程、seed=1、官方生成器
.\.venv\Scripts\python.exe scripts\simulate_full_match.py `
  --match-seed 1 --life 999

# 仍使用原始 waves.json 模板（旧行为）
.\.venv\Scripts\python.exe scripts\simulate_full_match.py `
  --raw-waves --life 999
```

结果：

```text
version=act3autochess@V3_1
mode=mode_single_5
match_seed=1
rounds_played=14
life_remaining=926
round14=act3autochess_h07_03_s
```

真实生命 28：第 11 回合归零。

## 6. 从真实服务器恢复 seed

battleId 格式：

```text
<seed36>[-<matchNo36>].<round>.<seq>[.<fieldId>]
```

```python
from ark_gamer.simulator.enemy_generator import seed_from_battle_id

seed_from_battle_id("1ksvgob-1.1.1.n:p_ec28c05bfb")
# 3434603051
```

结算 `m.result.seed` 也包含同一 master seed（上游 `server/match/results.js`）。
当前 `sandbox_train.py` 还没有把该 seed 写入 trajectory；对应 backlog 为 `OBS-01`。

## 7. 限制

- 生成器只负责敌人组合/spawn，不包含悬赏插入（`GEN-05`）。
- 战斗结果仍受 Python 引擎的路径/阻挡/索敌/伤害限制，不等于真实通关。
- `--raw-waves` 保留旧模板级链，便于回归对比。
