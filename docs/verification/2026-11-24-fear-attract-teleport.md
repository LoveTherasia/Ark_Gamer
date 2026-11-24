# 恐惧、诱导、隐匿恢复与传送（2026-11-24）

## 1. 完成项

SIM-29：恐惧/诱导移动、隐匿恢复、传送/消失/出现。

## 2. 实现

### 恐惧
- 恐惧期间不再只是定身，而是按可达邻格四散移动。
- 优先选择远离恐惧来源的格子。
- 每 0.2 秒重新选点。
- 恐惧结束后通过 `off_path` 重新寻路回原路线。
- 事件：`enemy:fear-move`。

### 诱导
- `attract` 记录施法者位置作为目标点。
- 敌人沿直线向目标点移动。
- 眩晕/冻结/睡眠/失衡等控制状态会打断移动。
- 结束后回路径。
- 事件：`enemy:attract-move`。

### 隐匿恢复
- `SimEnemy.stealth_restore` 默认 3 秒。
- 被阻挡的隐匿敌人在阻挡结束时，`stealth_until` 延长到
  `当前时间 + stealth_restore`。
- 支援每敌人自定义恢复时间。

### 传送/消失/出现
- `SimEnemyTeleport`：
  - `at_s` 触发时间；
  - `wait_s` 隐藏时间；
  - `to` 目标格。
- 触发时解除阻挡、移动到目标格、进入不可选中/不可行动状态。
- 等待结束后恢复移动并重新寻路。
- 事件：`enemy:teleport:<enemy_id>`。

## 3. 验证

```text
pytest: 303 passed
ruff check: All checks passed
ruff format --check: 156 files already formatted
mypy simulator/data: Success
```

全流程（seed=1）：

```text
真实生命 28：rounds_played=12 life_remaining=0
压力生命 999：rounds_played=14 life_remaining=948
```

测试：

- 恐惧后敌人离开路径；
- attract 记录目标点并向施法者移动；
- 隐匿在阻挡结束后恢复到 3 秒以上；
- 传送到目标格并在等待期间隐藏；
- 传送后恢复路线。

## 4. 仍缺

- 真实 route `steps` 到 Teleport 的自动解析；
- 恐惧的完整可达区域 fan 与随机检查点仍需与上游逐图对拍；
- SIM-31 干员投射物/AOE/回环仍开放。
