# 剩余敌人属性族与地图装置审计（2026-12-04）

本报告对应 T9 / T11，由 worktree G 只读审计产出，父会话落盘。

## 1. 覆盖率基线

```text
supported      485 键 / 3001 条
partial        423 键 / 1748 条
unsupported    385 键 /  725 条
not_applicable  16 键 /   43 条
```

## 2. 覆盖率假阳性

`_enemy_stat_bb` 的 gating 仍漏掉以下前缀，导致 31 键 / 40 条被报 `supported` 但实际未执行：

```text
defup.*
atkSpeedDown.*
traitAbility.*
Passive.*
Mode_*
AttributeStorage.*
Refracting.max_hp
```

已由父会话补入 gating，并改为大小写不敏感前缀匹配。

## 3. 剩余属性族结论

| 族 | 语义 | 处置 |
|---|---|---|
| `defup.*` | 御4 敌人 DEF 光环 / 寒霜干员 ASPD 光环 / 鼠王屏障期 DEF | partial，不能扁平化 |
| `traitAbility.*` | 深池卫队与影刃同伴邻近光环 | partial |
| `Passive.*` | 一族多义：清算时刻叠层、周期溅射、自损、常驻减伤 | partial；`Passive.damage_resistance` 可白名单提升 |
| `Mode_*` | 转译基底三形态状态机 | partial / 后续状态机任务 |
| `AttributeStorage.*` | 属性存储槽，真实机制由 `SkillTrigger + ForeverEnhance` 执行 | not_applicable |
| `refracting.*` | 未沉默时 RES，部分变体 | partial；沉默未建模 |
| `FillWater.*` | 喷泉水池目标实体不存在，死亡治疗由 `Boom.*` 承担 | not_applicable |

## 4. 缺失实体

- `BlockMcreep.block_mcreep_cnt` 已作为阻挡重量执行，保持 supported。
- `BlockMcreep.range_radius(_add)` 依赖矿工/中立单位子系统，保持 not_applicable。
- `FillWater.*` 目标实体不存在，not_applicable。
- `AttributeStorage.*` 纯存储槽，not_applicable。
- 地图装置中只有 `crate` / `platform` 有真实执行；`coldWind` / `blower` / `mire` / `tide` / `turret` / `waterPlatform` / `mound` / `sandstorm` 有完整数据，可后续通用化。
- `dslily_dstnta` 不需要完整装置系统，只需读取 `waves.json` 的 `devices` + `branches`，在 `trap_039_dstnta#1..#4` 坐标生成 1 格 / 5s 眩晕触手；顺带补 `wave.overrides`。

## 5. 建议后续批次

1. `SIM-37` 敌人光环补全：`defup` / `traitAbility` / `atkSpeedDown`。
2. `DATA-06` 覆盖率假阳性收口（已在本轮父会话完成 gating）。
3. `SIM-38` 条件/周期敌人属性：遮天面包机、开天汽水瓶、血珀、扎罗。
4. `SIM-39` 地图装置通用化：coldWind / blower / mire / tide / turret / waterPlatform / mound / sandstorm。
5. `SIM-40` wave 模板 devices/branches/overrides + `dslily_dstnta`。

## 6. 可达性

上述敌人多数只经悬赏卡进入，不在 act3 常规波次；只有寒霜、茧、鳍、昆图斯在基础波次。后续排期应优先“基础波次 + 悬赏可达”，不要按 343 条敌人全表铺开。
