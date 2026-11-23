# 重量体系与位移（2026-11-23）

## 1. 目标与边界

本轮先完成重量体系，再完成推/拉位移及其后续机制。

明确不实现：

- 传送；
- 路径改写。

两者不属于当前卫戍协议需要复刻的机制范围。

## 2. 重量体系

### 数据来源

真实 `enemies.json`：

```text
stats.massLevel
staticBody
```

`SimEnemy`：

```text
weight: int       # massLevel（当前 act3 数据观测到 0–10）
static_body: bool # staticBody
```

解析位置：

```text
wave_scenario.py
stronghold_scenario.py
```

### 目标选择

攻城手 `siegesniper`：

```text
target_priority = "heaviest"
```

排序：

```text
1. 重量等级从高到低
2. 路径进度从高到低
```

### 阻挡

仍使用 `block` 数量阻挡，没有 blockWeight 扣减；
`staticBody` 只影响位移。

## 3. 推/拉公式

```text
受力等级 = 力度 − 重量等级
```

推力距离：

| 受力等级 | 距离（格） |
|---:|---:|
| ≤ −3 | 0 |
| −2 | 0.12 |
| −1 | 0.44 |
| 0 | 1.70 |
| 1 | 2.14 |
| 2 | 2.96 |
| ≥ 3 | 3.53 |

拉力：

- ≥ 0：拉到目标点，并停在施力者中心 0.6708 格外；
- −1：起始距离 35%；
- −2：0.03 格；
- ≤ −3：不移动。

`staticBody` 单位不产生位移，但仍记录 `displace:static`。

位移免疫：

- `no_displace` / `noDisplace`：完全不移动，记录 `displace:immune`；
- 浮空 `levitate`：位移免疫，记录 `displace:immune`；
- `unbalance_immune`：可以被推拉，但不进入失衡；
- `staticBody`：不移动，只获得 0.1 秒失衡下限。

## 4. 位移后的完整行为

### 2D 身体位置

敌人新增：

```text
row / col     连续身体位置
off_path      是否离开路径
unbalance_until
```

正常移动仍沿路径进度；被推/拉后进入 `off_path`：

- `row/col` 是真实身体位置；
- 攻击、阻挡、范围判断使用身体所在格；
- 移动阶段会重新计算最近路径点并走回路径；
- 回到路径后记录 `displace:repath-complete`。

### 地形

`SimScenario.terrain`：

```text
"." 可通行
"#" 不可通行
```

`build_wave_scenario` 在拿到真实 stage 时从 `BattleGrid.groundPassable`
生成。没有 terrain 的场景按“边界内均可通行”处理。

位移逐 0.1 格推进：

- 撞到 `#` → 尝试沿墙面垂直方向滑动；
- 无法滑动则停止，记录 `displace:blocked:wall`；
- 撞到其他敌人身体（< 0.5 格）→ 尝试绕开，无法绕开则停止并记录 `displace:blocked:body`；
- 滑动成功记录 `displace:slide`；
- 撞墙/撞人后施加 0.5 秒眩晕；
- 飞行敌人只检查边界。

### 失衡

推/拉后进入失衡：

| 受力等级 | 推力失衡 |
|---:|---:|
| −2 | 0.2 s |
| −1 | 0.4 s |
| 0 | 0.8 s |
| 1 | 0.9 s |
| 2 | 32/30 s |
| 3 | 35/30 s |

拉力失衡 1.0 秒，弱拉力 0.5 秒。

失衡期间：

- 不移动；
- 不开始普通攻击；
- 已预定的攻击前摇取消；
- 记录 `status:unbalance`。

### 位移伤害

`SkillKit` 新增：

```text
push_damage_scale
pull_damage_scale
displacement_damage_type
```

实际伤害：

```text
ATK × scale × 实际移动格数
```

记录 `displace:damage`。

### 温蒂 S3 移动创伤

真实数据：

```text
value = 1200
dist = 1
duration = 5
interval = 0.066
```

每次更新：

```text
伤害 = value × dist × 本次移动距离
```

- 真实伤害；
- 单次位移超过 4 格时不结算；
- 持续期间每 0.066 秒更新一次，结束时补最后一次；
- 被推/拉、正常移动、路径重算移动都会被计入；
- 事件：

```text
rupture:applied
rupture:tick
```

### 方向修正

方向推在以下情况改为径向推并降低 2 级受力等级：

- 目标与施力方向夹角 > 45°；
- 目标距离施力者 < 0.25 格。

### 拉拽停止半径

正面拉拽在施力者中心 0.6708 格处停止，不会把目标拉到重叠。

## 5. 技能接入

| 干员 | 技能 | 位移 |
|---|---|---|
| 温蒂 | S1 炮管敲击 | 方向推，力度 1 |
| 温蒂 | S2 水炮模式 | 方向推，力度 0 |
| 温蒂 | S3 液氮大炮 | 方向推 + 即时爆发 |
| 野鬃 | S2 | 方向推，力度 1 |
| 歌蕾蒂娅 | S1/S2 | 拉到面前，力度 1 |
| 山 | S3 | 径向推，力度 1 |
| 圣聆初雪 | S1 | 方向推，力度 1 |
| 寒檀 | S1 | 方向推，力度 1 |

事件：

```text
displace:push
displace:pull
displace:force:<level>
displace:static
displace:repath
displace:repath-complete
displace:blocked:wall
displace:blocked:body
displace:slide
displace:damage
displace:immune
rupture:applied
rupture:tick
status:unbalance
```

## 6. 测试

```text
pytest: 207 passed
ruff check: All checks passed
ruff format --check: 134 files already formatted
mypy: Success
```

覆盖：

- 0 重量敌人被推动；
- 4 重量敌人抵抗推力；
- 歌蕾蒂娅拉拽；
- 攻城手优先攻击最重敌人；
- 推入墙、撞人停止并眩晕；
- 位移后路径重算并回到路径；
- 失衡与攻击打断；
- 位移伤害；
- 温蒂 S3 移动创伤持续伤害；
- `no_displace` 位移免疫；
- 真实 act3 波次解析 `massLevel` 与 `staticBody`。

## 7. 仍缺

- 撞墙/撞人的数据驱动眩晕时长与撞人连锁；
- 位移途中的动态障碍；
- 传送、路径改写（明确不实现）。
