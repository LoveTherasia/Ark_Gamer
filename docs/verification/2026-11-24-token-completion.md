# Token 系统收尾（2026-11-24）

## 1. 完成项

SIM-22：干员 Token / 召唤物系统。

## 2. 新增

### 流形（water copy）
- 仍复制最近友方干员 90% 生命/攻击/防御/抗性/阻挡/范围。
- ranged copy 每 10 次攻击生成一个克隆：
  - 克隆走独立 `SimTokenSpawn`；
  - 持续 25 秒；
  - `is_clone=True`，不会继续 split/steal。
- melee copy 每次命中偷取 10 ATK / 10 DEF，上限 250；
  - 敌方 ATK/DEF 相应降低；
  - 事件：`token:steal`、`token:split`。

### 废品战车残骸
- 死亡时生成 4 个残骸。
- 残骸分布到本体及相邻格，而不是全部重叠在同一格。
- 事件：`token:death-spawn`。

### Token DP 费用
- `SimTokenSpawn.deploy_cost` 从真实 `stats.cost` 读取。
- `economy_enabled` 时按费用扣除 DP。
- DP 不足时记录 `token:deploy-failed:<id>`。

## 3. 验证

```text
pytest: 268 passed
ruff check: All checks passed
ruff format --check: 146 files already formatted
mypy simulator/data: Success
```

全流程（seed=1）：

```text
真实生命 28：rounds_played=12 life_remaining=0
压力生命 999：rounds_played=14 life_remaining=951
```

测试：

- water copy token split + steal；
- token deploy_cost 解析；
- 既有 wolf/cart/reconstruction/countdown/device/deploy_limit/respawn 测试保持通过。

## 4. 仍缺

- 手动召回/整备区 UI 仍按项目范围不实现；
- 真实 endpoint 的 clone 位置选择仍为简化邻格；
- DP 经济与训练奖励尚未完全接入。
