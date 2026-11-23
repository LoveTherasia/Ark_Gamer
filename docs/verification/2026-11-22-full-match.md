# 完整对局尝试（2026-11-22）

## 1. 目标

把当前 Python 模拟器从“单波次/单回合校准”推进到“连续多回合对局”：

- 真实服务器：连续 14 回合准备 → 作战 → 结算；
- 离线引擎：用真实 14 个 normal wave 模板串成一条战斗链，检查生命值、
  击杀、漏怪和效果是否连续累积。

## 2. 真实服务器尝试

使用 0.3.3 服务器 + `stronghold-agent` + `sandbox_train.py`：

```powershell
.\.venv\Scripts\python.exe scripts\sandbox_train.py --rounds 14 --max-actions 8
```

第一次运行结果：

| 回合 | 击杀/总数 | 漏怪 | 扣血 |
|---|---:|---:|---:|
| 1 | 2 / 3 | 1 | 1 |
| 2 | 10 / 10 | 0 | 0 |
| 3 | 8 / 8 | 0 | 0 |
| 4 | 11 / 11 | 0 | 0 |
| 5 | 20 / 20 | 0 | 0 |

第 5 回合后进入 `SP_DRAFT`（机变阶段），旧脚本只处理 `INFO_CHECK` /
`BAND_DRAFT`，未发送 `g.choice`，最终 `next round not reached` 退出。

已修复：

- `scripts/sandbox_train.py` 新增 `SP_DRAFT` 处理，选择第一张机变卡：
  `g.choice { idx: cards[0].idx }`。

第二次运行在旧房间/旧服务器状态下出现 `g.buy`、`g.ready` 15 秒超时，
没有形成有效的 14 回合结算。因此当前真实服务器结论是：

- **可以连续运行至少 5 个真实回合**；
- **完整 14 回合尚未稳定跑通**，需要先清空房间/重启服务器再跑。

## 3. 离线 14 回合战斗链

新增：

```powershell
.\.venv\Scripts\python.exe scripts\simulate_full_match.py
```

它从 `config.modes[mode].rounds[].template` 取 14 个真实 wave，按固定干员
阵容在每条路线中点部署，串行模拟并累积生命值。

注意：这是**离线战斗链**，没有商店、购买、合成、装备经济，不是真实对局
复刻；它用于验证引擎在 14 个不同 wave 上的连续性和稳定性。

### 结果：真实生命 28

使用 8 名 6 阶干员，按所有路线路径上的高频交汇点部署（覆盖主要行进路线）：

| 回合 | 击杀 | 漏怪 | 存活 | 生命 |
|---|---:|---:|---:|---:|
| 1 | 6 | 0 | 0 | 28 |
| 2 | 14 | 0 | 1 | 28 |
| 3 | 16 | 0 | 6 | 28 |
| 4 | 16 | 0 | 3 | 28 |
| 5 | 20 | 1 | 11 | 27 |
| 6 | 29 | 3 | 7 | 24 |
| 7 | 28 | 11 | 4 | 13 |
| 8 | 22 | 6 | 7 | 7 |
| 9 | 18 | 17 | 2 | 0 |

结果：**9 回合后生命归零**，未能完成 14 回合。

### 结果：压力测试生命 999

同一套阵容把初始生命提高到 999，用于检查 14 个 wave 是否能全部步进：

| 回合 | 击杀 | 漏怪 | 存活 | 生命 |
|---|---:|---:|---:|---:|
| 10 | 19 | 20 | 2 | 941 |
| 11 | 17 | 29 | 0 | 912 |
| 12 | 19 | 50 | 1 | 862 |
| 13 | 9 | 59 | 1 | 803 |
| 14（Boss） | 2 | 12 | 1 | 791 |

结果：**14/14 个 wave 全部完成步进**，包括第 14 回合 Boss 模板
`act1autochess_h07_01_s`。但后期漏怪极大，说明这是压力测试，不是可用的
28 生命通关结果。

运行结果：

```text
data/processed/sim_eval/full-match.json
data/processed/sim_eval/full-match-14.json
```

### 当前规程 act3autochess@V3_1

同一脚本现在默认选择最新本地数据版本 `act3autochess@V3_1` 和
`mode_single_5`：

```powershell
.\.venv\Scripts\python.exe scripts\simulate_full_match.py --life 999 --match-seed 1
```

结果（使用官方 seed 生成器，而不是原始模板）：

```text
version=act3autochess@V3_1
mode=mode_single_5
match_seed=1
rounds_played=14
life_remaining=914
round14=act3autochess_h07_03_s
```

真实生命 28 下第 11 回合生命归零。也就是说，引擎已经能连续步进当前版本
14 个 wave，但固定 8 人阵容仍不足以完成合法 28 生命通关。

运行结果：

```text
data/processed/sim_eval/full-match-act3-seed1-professions.json
data/processed/sim_eval/full-match-act3-seed1-28-professions.json
```

## 4. 当前结论

- 真实服务器已经能连续跑到第 5 回合；第 5 回合的机变阶段已补 `g.choice`，
  但第二次运行受旧房间/请求超时影响，未形成有效 14 回合；
- 离线战斗链在压力生命 999 下已能完成 14/14 个 wave（0.3.3 与当前规程
  均验证）；当前规程 seed=1 在合法 28 生命下第 11 回合归零，0.3.3 为第 9 回合；
- 瓶颈是固定阵容的阻挡/索敌/漏怪控制，不是引擎无法步进；
- 完整对局仍不能作为策略质量结论：经济、购买、装备和商店尚未进入同一闭环。
