# 剩余九项收尾（2026-11-24）

## 1. 结果

本轮处理剩余 9 项：

```text
完成    OBS-01 / OBS-02 / DATA-02 / DATA-03 / DATA-04 / META-13 / META-15 / META-16
部分    DATA-01
```

总进度：

```text
68 / 69 done
partial 1（DATA-01）
```

## 2. OBS-01 match seed

- `TrainingStep` 增加 `battle_id`、`match_seed`。
- `sandbox_train` 从 `battle.lastResult.battleId` 调用 `seed_from_battle_id()` 解码 base36 seed。
- `GameState` 增加 `battle_id` / `match_seed`。
- `m.result.seed` 已输出。
- 测试覆盖 battleId 解码与轨迹写入。

## 3. OBS-02 规程 observation

- `GameState` 增加 `room_id`、`room_version`、`mode_id`、`battle_id`、`match_seed`。
- stronghold mapper 读取 `room.version`、`room.modeId`、`battle.lastResult.battleId`。
- `room.version` 缺失时写入 `missing_fields`。
- 测试覆盖 room/version/mode/seed 映射。

## 4. DATA-03 0.4.0 规则

- 新增 `data.rules`：读取 `config.version.rules` 的 `equipHand`、`bondDraw`。
- `Inventory` 按 `equipHand` 决定 5 格装备区。
- `BondSystem` 使用规程 core 分组。
- 校验 61 个策略 / 74 条 command row。
- `validate_effect_schema()` 校验 `effectType` 与 `buffs`。
- 测试覆盖规则、band 行数和 effect schema。

## 5. DATA-04 版本数据 manifest

- 新增 `data.manifest`：版本、源 commit pin、16 个数据文件 SHA256、大小、行数。
- `scripts/check_data_manifest.py --write` 生成，默认校验。
- `docs/backlog/data-manifest.json` 已生成并通过校验。
- 测试覆盖 manifest 与本地数据一致。

## 6. META-13 Bot / 掉线 / 重连

- 新增 `meta.bots.BotController`：选策略、机变卡、商店槽。
- `MatchPlayer` 增加 `connected`、`last_seen`、`ai_takeover`。
- `MatchSimulator` 增加 `set_connected`、`takeover`、掉线自动确认/选策略/选卡/准备。
- 600 秒重连窗口。
- 测试覆盖 bot seat、AI takeover、掉线 auto-ready、重连窗口。

## 7. META-15 快照 / 事件 / 回放

- 新增 `meta.replay`：`EventStream`、`MatchRecorder`、`ReplayBundle`。
- MatchSimulator 每 3 tick 快照；支持 `record_event` / `drain_events`。
- `m.result.replay` 输出 `replayId`、`seed`、`frames`、`events`。
- 同 seed 重放快照/事件逐帧一致测试。

## 8. DATA-02 敌人技能 triage

96 条剩余记录全部有明确 disposition：

```text
implemented_generic   28
implemented_existing  26
not_applicable        42
long_tail             0
```

- 新增 AOE/多目标/连击/InvisibleShield 映射。
- 新增 `docs/backlog/enemy-skill-triage.json`。
- 动画、地图、水果 token、移动过渡、永不触发技能均明确标记不适用。
- DATA-02 状态为 done。

## 9. DATA-01 覆盖率分域

- 新增 `simulator.coverage_domains`。
- 本轮不再把未实现键统一标成 partial，恢复真实 `supported / partial / unsupported`。
- 已实现并接入真实规则：
  - 策略（band）经济/休整期钩子：老鲤 `give_coin_in_round`、坎诺特 `coin_carry_over`、哈洛德 `gain_bond_char_per_round`、贾维 `refresh_shop_count_gain_coin_bond_char_chess`、玛恩纳购买资金、休露丝首购价格、余/华法琳盟约层数。
  - 元素损伤：技能描述“附带…损伤” + `ep_damage_ratio` 时，命中按真实规则累积元素条并触发爆发。
  - 敌人死亡：`DeadSpawn.*` 死亡分裂；`DeadBoom.*` 死亡爆炸（攻速 debuff 未实现，记 partial）。
  - 召唤与死亡分裂的子敌人通过 `spawn_catalog` 解析，不再要求子敌人已在当前波次。
  - 盟约（bond）休整期钩子：助力 `bond_activated_add_layer`、远见 `bond_layer_gain_coin` 与 `bond_goods_disc_tier2`、奇迹 `bond_refresh_shop_next_free` / `bond_layer_shop_same_tier`。
  - 盟约战斗规则：`power_bond_char_cnt` 上阶门槛、维多利亚 `atk_normal_equip` / `atk_golden_equip`、精准 `power_def_penetrate` / `power_magic_resist_penetrate`、突击 `power_bond_stack_cnt` 攻速、苏特 `power_atk`（金色干员）、迅捷 `normal_sp`（技能结束回 SP）。
  - 修复 `base_prob` 混用：迅捷不再被当成不屈的复活概率。
  - 盟约作用域：稳固/助力作用于所有干员，精准上阶作用于远程，苏特作用于金色干员。
  - 覆盖聚合改为“混合来源记 partial”，不再用多数票把部分实现标成 supported。
  - 盟约补全：
    - 萨尔贡上阶沙地：每 1 秒减速、每 5 秒法术伤害 + 束缚、技能期间每秒额外法术伤害。
    - 谢拉格上阶巨像：按 `BondBuff.stackStep` / `base_atk` / `attack_per_stack` / `base_max_hp` / `max_hp_per_stack` 生成友方 token。
    - 乌萨斯：击杀后按 `temp_bond_stack_cnt` / `[power]` 增加临时层数并实时刷新 ATK/HP；`atk_base` / `hp_base` 纳入层数缩放。
    - 迅捷上阶 `power_sp`：所有干员技能结束额外独立 roll 回复 SP。
    - 苏特 `power_char_cnt` 作为金色干员数量门槛。
    - `layer_max` / `max_layer` / `atk_speed_layer_max` 归回 item 域（它们是装备层数上限，不是盟约机制）。
    - 盟约战斗效果现在合并 `effects.json` 的 `bondeffect_*` 参数，不再只读 `bonds.json` 的简化 `bb`；上阶键如 `ex_bond_char_cnt` / `atk` / `damage_resistance` 因此可见。
    - 新增医护 `docShip`：每秒为范围内干员回复 `heal_base + per_stack × layers` × 施法者 ATK，并回复元素条；上阶提供伤害减免。
    - `power_bond_char_cnt` / `power_bond_stack_cnt` / `layer` 作为已读取的门槛/层数输入记为 supported；对应上阶效果仍按各自效果键跟踪。
- 当前 supported 336 键 / 2340 条；partial 177 键 / 1196 条；unsupported 796 键 / 1981 条。
- 生成 `docs/backlog/coverage-domains.json`；CI 阈值继续阻止回归。
- DATA-01 保持 partial：terrain / enemy-ai / other 仍有长尾；**bond 域已无 unsupported/partial 键**。
- 仍需在各自效果键下补齐的上阶盟约战斗效果：炎佑召唤、阿戈尔吞噬/复活、叙拉古隐匿与真伤、卡西米尔部署叠加与脉冲、伊比利亚 DoT/减速、莱塔尼亚召唤、奥术削抗/附加伤害、灵巧光环范围。

## 10. META-16：0.4.0 规程房间已跑通

- 本地已启动 Stronghold 0.4.0：
  - `SP_VERSIONS=act3autochess@V3_1`
  - `SP_VERSION_DEFAULT=act3autochess@V3_1`
- 完整流程（`scripts/verify_room_flow.py`）：
  ```text
  room.create {version, modeId:"mode_single_5", soloUnlimited:true}
  room.contentReady {cs: welcome.versions[].cs}
  room.ready -> room.start
  INFO_CHECK -> BAND_DRAFT -> CUSTOM_CHECK -> BATTLE_CHECK
  -> R1 PREP -> COMBAT -> SETTLE -> R2
  ```
- 实测证据：R1 结束进入 R2，LP 25→23，`me.stats` 记录 kills/leaks/dmgDealt；继续跑到 R3 也正常。
- 之前 `room.ready` 的报错实际是 `CONTENT_NOT_READY`（“仍有博士未载入房间的插件内容”），不是 seat/readiness 错误；缺的是 `room.contentReady`。
- bundled `stronghold-mcp` 还缺 `g.diyBring` 动作声明（CUSTOM_CHECK / 选择自编）；本验证在本地补了声明，并在 `sandbox.mcp_protocol` 中记录了完整 flow 与 payload。
- 版本内容集的本地战斗 runner 会拒绝 `b.start`（避免用原版数据算错），由服务器在结果 deadline 后接管结算；回合仍完整结束。
- 复现脚本：`scripts/verify_room_flow.py --url ws://127.0.0.1:3000/ws`。
- 因此 META-16 改为 done。

## 11. 验证

```text
pytest: 363 passed
ruff check: All checks passed
ruff format --check: 191 files already formatted
mypy (simulator/data/meta): Success, 47 source files
```

全流程（seed=1）：

```text
真实生命 28：rounds_played=12 life_remaining=0
压力生命 999：rounds_played=14 life_remaining=948
```
