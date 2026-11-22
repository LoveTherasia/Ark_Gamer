# 沙盒训练闭环（最小版）

本文描述 0.3.1 的沙盒训练 smoke test：真实 Stronghold-Protocol 服务器 + stronghold-mcp 战斗模拟 + 最小奖励加权策略。

> 这不是深度强化学习，也不是可用的最终策略。它验证的是“状态 → 动作 → 真实战斗结果 → 奖励 → 策略更新 → 轨迹落盘”这条数据链路。

## 1. 闭环

```text
真实 0.3.3 服务器
  → stronghold_observe (resync=true)
  → GameState
  → DecisionPipeline 候选
  → ActionTypeBandit 重排
  → g.buy / g.move / g.equip / g.levelUp / g.ready
  → MCP 本地战斗模拟（与服务器同一份 0.3.3 sim）
  → battle.lastResult
  → reward
  → 更新策略 + 写 trajectory.jsonl
```

## 2. 当前策略

`ActionTypeBandit` 按动作类型维护权重：

```text
adjusted_score = rule_score + weight[action_kind]
reward          = killed - leaks - 0.5 * hp_lost
weight         += learning_rate * (reward - baseline)
baseline        = decay * baseline + (1 - decay) * reward
```

- 仅用于 smoke test；信用分配是粗粒度的（同一回合所有动作共享奖励）。
- 默认 `learning_rate=0.2`、`decay=0.8`。
- 权重保存在 `data/processed/training/policy.json`，轨迹保存在 `data/processed/training/trajectory.jsonl`（均不入库）。

## 3. 运行

前置：本地 Stronghold-Protocol 0.3.3 服务器 + 启用的 `stronghold-agent` 插件。

```powershell
# 服务器
cd .external/Stronghold-Protocol-033
$env:HOST = "127.0.0.1"
$env:PORT = "3000"
$env:SP_PLUGIN_SCRIPTS = "trusted"
$env:SP_NO_BROWSER = "1"
node server/index.js

# 训练（另一终端）
.\.venv\Scripts\python.exe scripts\sandbox_train.py --rounds 2 --max-actions 6
```

脚本会自动：

1. 连接 MCP、创建 solo/NORMAL 房间、选择第一个策略、进入休整期；
2. 按 bandit 重排后的候选执行购买/部署/装备/升级/刷新；
3. `g.ready` 进入作战，等待真实战斗结果；
4. 计算奖励、更新策略、追加 JSONL 轨迹；
5. 离开对局并断开连接。

## 4. 实测结果（2026-11-22）

一次 2 回合 smoke test（episode `sandbox-20261122T090309Z`）：

| 回合 | 阵容 | 战斗结果 | 漏怪 | 扣血 | reward |
|---|---|---|---|---|---|
| 1 | 1 个干员 + 1 件装备 | `cleared` 1/4 | 3 | 3 | -3.5 |
| 2 | 1 个干员 + 装备 | `cleared` 1/6 | 5 | 5 | -6.5 |

策略更新后：

```json
{
  "weights": {
    "buy": -1.89,
    "deploy": -0.45,
    "equip": -0.86,
    "refresh": -0.29,
    "end_preparation": -0.63,
    "level_up": -0.78
  },
  "baseline": -4.90
}
```

另一轮手工基线（1 个干员，未使用训练策略）曾 `cleared 3/3`，说明结果波动很大。**2 个 episode 不足以评价策略质量**；这里只证明训练数据链路可用。

## 5. 数据驱动的建议

在真正需要“模型辅助”的地方，已经把真实数据接入建议：

- `WaveEnemy` 保存 `hp_now` / `atk_now` / `def` / `res` / `motion` / `block` / `boss_lp`。
- `DecisionResult.notes` 输出“下一波 N 只：合计有效 HP X，最高有效 ATK Y”。
- `enemy real` 直接读真实 `enemies.json` + `config.json` 的回合倍率：

```powershell
ark-gamer enemy real --data-dir .external/Stronghold-Protocol-033/data `
  --id enemy_1007_slime --mode mode_single_normal --round 1
```

结果：基础 HP 550 × 0.75 = **412.5**，与服务器 observation 的 `hp_now=413` 一致。

这使建议至少基于真实当前回合的敌人强度，而不是静态基础值或人工规则。

## 6. 已知限制

- 只有 2 个 episode，策略权重不稳定，不能作为胜率结论。
- 信用分配粗糙：一个回合的所有动作共享同一奖励。
- 战斗模拟使用上游 JS sim 作为训练反馈；Python 确定性核心已实现基础战斗，但校准误差大，暂不替代。
- 只跑 solo/NORMAL；0.4.0、组队、终极难度未验证。
- 未接入 LLM 理由生成；当前“模型”是最小 bandit + 规则决策。

## 6.1 Python 确定性核心（补充）

已实现阶段 1 核心（路径/阻挡/索敌/基础伤害/漏怪），并用真实 observation 构建场景。但校准结果：

```text
Python core: kills=2 leaks=3 hp_lost=3
真实服务器:  kills=5 total=5 cleared
```

差距来自未建模的干员技能/盟约/天赋。30 个固定种子的反事实部署评估中 rule/planner 均为 -2.0 reward，说明该单干员单路径场景没有区分度。因此训练仍使用上游 JS sim，Python core 只作为校准与后续替代的基础。详见 [`simulator.md`](simulator.md)。

## 7. 下一步

1. 跑 20–50 个 episode（已完成 30 个固定种子的战斗级评估），固定 seed/对手，统计 reward 方差。
2. 补齐 Python core 的技能/盟约/装备模型，或继续用上游 JS sim 做训练反馈。
3. 用多干员/多路径场景让反事实信用分配有区分度。
4. 将 0.3.3 的真实数据导入知识库，给 LLM 提供关系子图与版本化检索。
5. 评估 0.4.0 的字段与规则差异。
