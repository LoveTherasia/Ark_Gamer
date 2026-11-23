# 重量体系与位移（2026-11-23）

## 1. 目标与边界

本轮先完成重量体系，再实现推/拉位移。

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

`SimEnemy` 新增：

```text
weight: int       # massLevel，0–6
static_body: bool # staticBody
```

解析位置：

```text
wave_scenario.py
stronghold_scenario.py
```

### 目标选择

攻城手 `siegesniper` 新增：

```python
target_priority = "heaviest"
```

候选敌人按：

```text
1. 重量等级从高到低
2. 路径进度从高到低
```

排序。

### 防守/阻挡

当前仍只使用 `block` 数量阻挡，没有引入 blockWeight 扣减；
`staticBody` 只影响位移，不影响阻挡。

## 3. 推/拉公式

使用上游真实规则：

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

- 受力等级 ≥ 0：拉到目标点；
- −1：起始距离的 35%；
- −2：0.03 格；
- ≤ −3：不移动。

`staticBody` 单位不产生位移，但仍记录 `displace:static`。

## 4. 方向

支持：

```text
radial       从施力者指向敌人，向外推
directional  沿施力者部署方向
inward       反向推开（向施力者）
front        拉向施力者面前 0.5 格，停止半径 0.6708
```

实际移动按当前路径段投影：

- 推力/拉力向量与路径段同向 → `progress` 增加；
- 反向 → `progress` 减少；
- 垂直 → 本次不移动。

这是当前 1D 路径模型的限制。没有实现离开路径、墙体/空洞阻挡、
碰撞体滑动和真正的 2D 位移。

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
```

## 6. 测试

```text
pytest: 200 passed
ruff check: All checks passed
ruff format --check: 134 files already formatted
mypy: Success
```

覆盖：

- 0 重量敌人被推动；
- 4 重量敌人抵抗推力；
- 歌蕾蒂娅拉拽事件；
- 攻城手优先攻击最重敌人；
- 真实 act3 波次解析出 `massLevel` 与 `staticBody`。

## 7. 仍缺

- 2D 碰撞/墙体/空洞阻挡；
- 推拉过程中的路径重算；
- 失衡状态与攻击打断；
- 撞墙/撞人眩晕；
- 位移伤害；
- 传送、路径改写（明确不实现）。
