# DP 经济、部署费与再部署（2026-11-24）

## 1. 完成项

SIM-32：DP、部署费、撤退与再部署。

## 2. 实现

`SimOperator` 新增：

```text
deploy_cost          真实 stats.cost
redeploy_multiplier  再部署费用倍率
```

`SimScenario` 新增：

```text
economy_enabled      开启后按 cost 扣费
retreat_refund_ratio 撤退返还比例，默认 0.5
retreat_actions      脚本化撤退动作
redeploy_actions     脚本化再部署动作
```

`SimulationResult` 新增：

```text
dp_spent
dp_refunded
```

行为：

- DP 每帧增加，封顶 `dp_max`。
- `economy_enabled=True` 时，初始部署按顺序扣除 `deploy_cost`；
- DP 不足时跳过该干员，写入 `deploy:failed:<operator_id>` 和 warning；
- 撤退返还 `deploy_cost × retreat_refund_ratio`，写入 `retreat:<id>`；
- 再部署费用为 `deploy_cost × redeploy_multiplier`，DP 不足时写入
  `redeploy:failed:<id>`；
- 再部署后重置生命/SP/状态并分配新的 `aggro_seq`；
- token 自动再部署时间乘主人 `redeploy_multiplier`。

手动召回/整备区 UI 仍按项目范围不实现；`retreat_actions` 用于离线模拟验证。

## 3. 验证

```text
pytest: 277 passed
ruff check: All checks passed
ruff format --check: 147 files already formatted
mypy simulator/data: Success
```

全流程（economy_enabled=False，保持既有基线）：

```text
真实生命 28：rounds_played=12 life_remaining=0
压力生命 999：rounds_played=14 life_remaining=951
```

测试：

- 两个 6 费干员、初始 10 DP：第一个成功，第二个 `deploy:failed`；
- 10 费干员撤退返还 5，1.2 倍再部署扣 12；
- `aggro_seq` 递增由再部署路径覆盖。

## 4. 仍缺

- 手动召回/整备区 UI 不实现；
- 干员死亡自动再部署仍只保留诊断；
- DP 经济尚未接入正式训练奖励。
