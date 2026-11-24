# 敌人形态、死亡效果与光环（2026-11-24）

## 1. 完成项

- SIM-26 敌人转阶段、重生、形态切换
- SIM-27 死亡分裂、死亡爆炸、死亡召唤
- SIM-28 敌人光环、伤害区域、污染/毒雾
- SIM-25 敌人技能调度：攻击槽位、优先级、冷却

四项均为 P1。

## 2. SIM-26 形态切换

`SimEnemyRebirth`：

```text
key              切换后的敌人 key（空 = 原形态）
hp_ratio         新形态生命比例
invulnerable     切换后无敌窗口
unblockable      切换后不可阻挡窗口
clears_buffs     清空状态
```

实现：

- 致死时不立即移除，先切换到新形态；
- 清空 stun/freeze/sleep/fear/silence/disarm/stealth/camou/groundbind/
  palsy/tremble/taunt/fragile/slow/cold/bind/levitate/DoT/rupture；
- 重置技能 SP 与冷却；
- 按 `hp_ratio` 设置新生命；
- 写入 `enemy:rebirth:<key>` 事件；
- 每只敌人只切换一次。

## 3. SIM-27 死亡效果

`SimEnemyDeathExplosion`：

```text
radius
damage
damage_type
```

`SimEnemyDeathSpawn`：

```text
key
count
delay
```

实现：

- 死亡爆炸按敌人当前位置对半径内干员造成伤害，走护盾、受击 SP、
  `damaged` 事件与伤害统计；
- 死亡召唤从 `SimScenario.spawn_catalog` 查找模板，按父体位置/进度生成；
- 支持延迟生成，延迟 spawn 在后续 spawn 阶段进入场景；
- 子敌人不会重复加入初始出怪列表；
- 事件：`enemy:death-explosion`、`enemy:death-spawn:<key>`。

## 4. SIM-28 敌人光环

`SimEnemyAura`：

```text
radius
damage_per_sec
damage_type
interval
affects_flying
affects_stealth
```

实现：

- 默认每 0.5 秒 tick；
- 伤害 = `damage_per_sec × interval`；
- 走护盾、受击 SP、`damaged` 事件；
- 可配置不对空、不对隐匿；
- 事件：`enemy:aura`。

## 4.5 SIM-25 敌人技能调度

- `SimEnemySkill.priority` 从数据 `priority` 读取。
- 多个技能就绪时按 `priority` 选择；相同 priority 按记录顺序。
- 攻击型技能占用一次普通攻击槽位，成功释放后本次普通攻击取消。
- 冷却从技能 `duration` 结束后开始计算。
- 普通攻击与技能互斥、优先级均有测试。

## 5. 验证

```text
pytest: 261 passed
ruff check: All checks passed
ruff format --check: 143 files already formatted
mypy simulator/data: Success
```

全流程：

```text
真实生命 28：rounds_played=12 life_remaining=0
压力生命 999：rounds_played=14 life_remaining=951
```

测试覆盖：

- 形态切换后生命/属性/冷却重置；
- 死亡爆炸对干员造成伤害；
- 死亡召唤 2 个子敌人；
- 光环持续伤害与对空/隐匿过滤。

## 6. 仍缺

- DATA-02 仍有 96 条敌人技能记录未执行；
- 传送/装置/特殊 AI 仍依赖 SIM-05 / SIM-29 等；
- 大型单位 hitArea 与干员投射物仍属 SIM-31。
