# 数据效果进入 Python 引擎的验证（2026-11-22）

## 1. 验证目标

把已经导入知识库的 0.3.3 数据（技能、天赋、装备、盟约、策略）接入
`DeterministicBattleSimulator`，确认：

1. 数据确实被解析进 `SimScenario`，而不是只停留在知识库；
2. 效果会改变模拟结果；
3. 与同一回合真实战斗对比，判断提升与剩余误差。

## 2. 输入

| 项目 | 文件 |
|---|---|
| 战前 observation | `.external/round-verification/precombat.observation.json` |
| 真实战斗结果 | `.external/round-verification/battle.raw.json` |
| 数据 | `.external/Stronghold-Protocol-033/data` |
| 干员 | `chess_char_1_20_a` 雷蛇（普通形态，技能等级 4） |
| 选中技能 | `skchr_liskam_2` 反击电弧 |
| 天赋 | 战术防御（受到攻击时 +1 SP） |
| 敌人 | 2 源石虫 + 3 宿主士兵 |

## 3. 同回合校准

```powershell
.\.venv\Scripts\python.exe scripts\calibrate_simulator.py
```

结果：

| 指标 | 基线（效果关闭） | 自动施法 | 手动 35s | 真实服务器 |
|---|---:|---:|---:|---:|
| 击杀 | 4 | **5** | **5** | **5** |
| 漏怪 | 0 | 0 | 0 | 0 |
| 扣血 | 0 | 0 | 0 | 0 |
| 物理伤害 | 6325 | 2059 | 4429 | 5544 |
| 法术伤害 | 0 | 5319.5 | 2901.6 | 3354 |
| 已执行效果 | — | `skill:反击电弧`、`talent:战术防御`、`status:stun` | 同左 | 技能/天赋 |

手动 35s 是扫描诊断值，详见 [`2026-11-22-damage-calibration.md`](2026-11-22-damage-calibration.md)。

结论：

- **击杀/漏怪/扣血完全一致**；
- 数据效果把基线 4/5 提升到 5/5；
- 伤害结构仍偏离：预测法术占比过高、物理占比过低，说明技能开启时机/持续时间/目标选择仍偏乐观；
- 不能据此声称“引擎已完全复现真实战斗”。

## 4. 多路径 / gate 场景

```powershell
.\.venv\Scripts\python.exe scripts\evaluate_wave_scenarios.py
```

| 场景 | 干员 | 敌人 | 基线击杀/漏怪/存活 | 效果击杀/漏怪/存活 |
|---|---:|---:|---:|---:|
| wave1 单路线 | 2 | 6 | 6 / 0 / 0 | 6 / 0 / 0 |
| wave5 lower gate | 2 | 32 | 9 / 10 / 13 | 9 / 10 / 13 |
| wave5 upper gate | 2 | 32 | 13 / 11 / 8 | 14 / 11 / 7 |
| wave5 split | 2 | 32 | 13 / 8 / 11 | 14 / 7 / 11 |
| wave5 多路线 | 4 | 32 | 15 / 7 / 10 | 16 / 6 / 10 |

观察：

- upper/split/4 干员场景各提升 1 个击杀，证明效果进入引擎并改变结果；
- lower 场景没有变化，说明技能触发/索敌/阻挡仍是主要瓶颈；
- wave5 仍有 8–13 个敌人存活，当前 core 不能作为真实通关结论。

## 5. 30 个固定种子

```powershell
# effects
.\.venv\Scripts\python.exe scripts\evaluate_deployment_policy.py --seeds 30

# baseline
.\.venv\Scripts\python.exe scripts\evaluate_deployment_policy.py `
  --seeds 30 --no-effects `
  --output data/processed/sim_eval/deployment_policy-baseline.json
```

| 指标 | baseline | effects |
|---|---:|---:|
| rule mean reward | 4.00 | 5.00 |
| planner mean reward | 5.00 | 5.00 |
| planner improved rate | 1.00 | 0.00 |
| rule leaks | 0 | 0 |
| planner leaks | 0 | 0 |

解释：

- baseline 中 rule 位置会留下 1 个敌人未击杀，planner 能找到全清位置；
- effects 开启后所有 84 个候选都能清场，wave1 失去区分度；
- 这不是“策略稳定”，而是场景太简单；下一阶段应换 wave5/更高难度。

## 6. 发现并修复的旧 bug

旧引擎在敌人 `spawn_at` 之前就推进 `progress`，导致：

- 宿主士兵在 12 秒才生成，却在 10 秒左右就接近出口；
- 基线被误判为 2/5、3 漏；
- 修复后宿主士兵按 12 秒生成，基线变为 4/5、0 漏。

该修复位于 `simulator/deterministic.py` 的移动循环，并新增
`test_enemy_does_not_move_before_spawn_time` 回归测试。

## 7. 已执行 / 未执行

已执行：

- 天赋/装备/盟约/策略的数值 `bb`；
- 选中技能的 SP、持续时间、攻击力、攻击间隔、多目标、法术伤害；
- 敌人天赋数值；敌人技能按 SP/冷却触发倍率/连击；
- stun/freeze/sleep/fear 状态；
- 减伤与不屈盟约复活；
- 装备自伤；
- 伤害类型统计与 `applied_effects`。

未执行：

- 敌人召唤/转阶段；
- 元素损伤、寒冷/减速/沉默/浮空；
- 精确触发规则与手动开启时机；
- 大部分非数值盟约/装备/策略效果；
- 攻击前摇/弹道、地图装置、再部署。

键级覆盖见 [`2026-11-22-effect-coverage.md`](2026-11-22-effect-coverage.md)。

## 8. 结论

数据已经真正进入 Python 战斗引擎，且在同回合校准中把结果从 4/5 提升到 5/5，与真实击杀/漏怪/扣血一致。但伤害结构、敌人技能和触发时机仍未校准，因此：

- 可以用于“带数据依据的反事实评估”；
- 暂不能替代上游 JS sim 作为训练奖励的唯一来源；
- 下一阶段优先校准伤害结构，而不是继续增加未经验证的效果。
