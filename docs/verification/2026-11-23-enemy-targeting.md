# 敌人索敌与攻击前摇（2026-11-23）

## 1. 范围

本轮继续 P0 的 SIM-23 / SIM-24：

- SIM-23 敌人远程攻击与 `rangeRadius`：完成并标记 `done`；
- SIM-24 攻击前摇：补上未命中挥砍的中断规则，`channel` 仍保留为缺口。

上游依据：

- `.external/Stronghold-Protocol/server/sim/ai.js` `enemyAttack` / `updateEnemy`；
- `.external/Stronghold-Protocol/server/sim/targeting.js` `sortAllyTargets`；
- `.external/Stronghold-Protocol/docs/SIM.md` §1.2。

## 2. 敌人索敌

`_enemy_target` 当前顺序：

```text
阻挡者
→ 最高 taunt
→ 最高 aggro_seq（最后部署）
```

不再使用距离作为 tie-break，与上游 `sortAllyTargets` 一致。

射程判断：

```text
distance(enemy body, operator tile) <= rangeRadius + 0.25
```

`0.25` 是上游 `ALLY_COLLIDER_RADIUS`；`applyWay == MELEE` 或
`rangeRadius <= 0` 的敌人只攻击自己的阻挡者。

远程敌人：

- 射程内有目标时停止移动并攻击；
- 无目标时沿路线继续移动；
- `attackWindup` 期间停在原地；
- 攻击间隔按 30Hz 帧对齐；
- 前摇结束后发射速度 10 格/秒的 homing 投射物，命中时才结算伤害。

## 3. 前摇中断

`attackAnim.hit` 在读入时写入 `SimEnemy.attack_windup`，到期才发射。

以下情况会取消尚未发射的挥砍：

- 眩晕、冻结、睡眠、恐惧、浮空、失衡；
- 缴械；
- 目标死亡、离场或离开射程。

取消后清空 `pending_target` / `pending_strike_at`；状态结束后重新从
完整前摇开始，不会补发旧挥砍。

## 4. 验证

```text
pytest: 336 passed
ruff check: All checks passed
ruff format --check: 185 files already formatted
mypy simulator/data: Success
```

全流程 `scripts/simulate_full_match.py`（seed=1）：

```text
真实生命 28：rounds_played=12 life_remaining=0
压力生命 999：rounds_played=14 life_remaining=948
```

新增测试：

- `test_enemy_target_priority_is_blocker_then_taunt_then_deploy_order`
  - 阻挡者优先；
  - 其次 taunt；
  - 最后按 `aggro_seq`（最后部署）。
- `test_enemy_windup_is_cancelled_by_stun`
  - 0.5s 前摇在 t=0 被眩晕；
  - 0.3s 眩晕结束后重新前摇；
  - 0.8s 发射、0.9667s（第 29 帧）弹道命中，没有在 0.5s 补发。
- 敌方投射物 `projectile:enemy` / `projectile:impact` 事件与命中帧。

## 5. 仍缺

- SIM-24 `channel`（持续施法）期间停止移动、结束/打断后恢复路线；
- 攻击 clip 的完整结束停顿与「不停止移动」类型；
- 敌人自身 `canTarget` 规则（只攻击地面、优先装置等）；
- 大型单位 hitArea；干员投射物与弹种速度（SIM-31）。
