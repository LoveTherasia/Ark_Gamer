# Meta 系统与多人玩法（2026-11-24）

## 1. 完成项

本批次完成 13 项：

```text
META-05  商店、金币、升级与刷新
META-06  共享卡池、复制、合成、精锐化
META-07  手牌、备战席、装备区、溢出区
META-08  盟约层数、计数、灰禁与分组
META-09  装备效果、消耗、退回与合成
META-10  干员持有、潜能、练度、模组、自选编队
META-11  奖励、评分、奖杯、标题
META-12  m.result 结算与 replay
META-14  多人房间、座位、版本切换
SIM-30   Boss 部件、伤害转移、共享血池、配对
SIM-34   多玩家场地、所有权与 LP 归属
SIM-35   联防 Unite
SIM-36   Final Assault / Hidden Core
```

总进度：

```text
60 / 69 done
P0 22 done / 2 partial
P1 24 done
P2 14 done / 2 partial / 1 missing
P3 0 done / 3 missing / 1 blocked
```

## 2. Meta 系统

### META-05 经济与商店

新增 `ark_gamer.meta.economy`：

- 官方 `income` 表与 `incomeCap`，第 1 回合收入 4。
- `pending_funds` 在下一回合 ROUND_START 合并。
- 商店槽位按等级：1 级 3 棋 + 1 装备，2 级 4 + 1，4 级 5 + 1。
- 复制加权抽卡、物品 tier pick、刷新价、免费刷新、冻结、升级价与等级上限。
- `buy`：资金、槽位、手牌/装备容量校验；售出/回池。
- `MatchSimulator.buy_slot / refresh_shop / freeze_shop / level_up_shop / sell_piece`。

### META-06 共享池与合成

- `SharedPool`：按 tier 复制数、co-op 翻倍、copy-weighted roll、take/give/overdraw。
- `SharedItemPool`：装备池债务与 `can_gain`。
- `Inventory` 三件同名普通干员自动合成 golden；售出按普通 1 份 / 精锐 3 份回池。
- 两件同名可合并装备自动合成 golden。

### META-07 库存

- 10 格手牌 + 5 格装备区 + 8 格 board + temp 溢出。
- 手牌/装备/board/temp 查找、移除、移动。
- 手牌/装备满时拒绝新棋子和新装备。
- temp 支持 `due_at` 与 `expire_temp(now)`。

### META-08 盟约

- `BondSystem`：BOARD / BOARD_AND_DECK / BOARD_ALL_CHESS 计数。
- threshold tier、deputy 变体、mani 调和 +1、layers cap。
- mode inactive 的 `off` 状态与 banned chess。
- 规程 core 分组、`draw_disabled`、`pick_bond_group`。

### META-09 装备

- 装备槽容量、穿戴、卸下、退回整备区。
- `consume_on_equip`：金币、盟约层数。
- 两件同名装备合并为 golden。

### META-10 干员持有

- `OwnedOperator`：chessId、charId、skillId、moduleId、potential、level、phase、bonds、equipment。
- `Roster`：技能/模组选择、等级/潜能、tier 名额、被禁盟约过滤、bring_set。
- `MatchSimulator.recruit_operator / select_skill / select_module`。

### META-11 / META-12 结算

- per-player rank、roundsPassed、victory、lp、damage、leaks、title、trophies、reward。
- `m.result` 字段：seed/version/mode/stage/boss/victory/roundsPassed/hidden/reason。
- `ReplayRecorder` 每 3 tick 记录 phase/round/player 快照，随结果输出 replay frames。

### META-14 房间

- `RoomManager` / `Room` / `Seat`：创建、加入、观战、准备、开始、版本投票、断线重连窗口、public 快照。
- `MatchSimulator.from_room` 从房间座位生成对局。

## 3. 多人玩法

### SIM-34 多玩家场地

- `SimScenario.owner_player_id`、`SimEnemy.owner_player_id`。
- `FieldSpec` / `MultiplayerRound` / `MultiplayerRoundResult`。
- 每位玩家独立场地、左右半场、同一 composition 校验。
- `FieldResult` 记录 leaks、leak damage、LP loss、life after、owner scenario。
- perfect / leaker 列表用于联防。

### SIM-35 联防

- `plan_unite`：从 perfect 玩家按伤害排序选最多 2 名 helper。
- `run_unite`：把 helper 干员合并到 leaker 场地后重跑，损失归属 leaker。
- `MatchSimulator.resolve_multiplayer_round` / `resolve_unite` 接入 UNITE 阶段。

### SIM-30 Boss 部件

- `SimEnemy.part_of`、`damage_transfer_ratio`、`shared_pool_id`。
- 部位伤害按比例转移给 leader，并写入 `shared_damage_sink`。
- `BossPool`：共享 HP、per-player damage、dead 判定。
- `BossEncounter`：配对、共享池、每玩家 Boss 伤害汇总。

### SIM-36 Final Assault / Hidden Core

- `MatchSimulator` 支持 `FINAL_ASSAULT` / `HIDDEN_CORE` 阶段。
- boss 模板、配对、共享 Boss HP、`resolve_boss_damage`。
- Overtime 每秒扣 Boss HP。
- Hidden Core 条件：Boss 死亡且 team LP 超过 `hiddenCore.minTeamLpExclusive`。
- 结算输出 boss 行、victory、hiddenReached/hiddenCleared、replay。

## 4. 验证

```text
pytest: 336 passed
ruff check: All checks passed
ruff format --check: 185 files already formatted
mypy (simulator/data/meta): Success
```

全流程（seed=1）：

```text
真实生命 28：rounds_played=12 life_remaining=0
压力生命 999：rounds_played=14 life_remaining=948
```

## 5. 仍为长尾

- META-05 的利息规则数据未单独建模；当前按官方 income 表与 pending funds 处理。
- META-07 的 temp 截止由调用方传入，未绑定每个奖励来源的完整 UI 流程。
- META-08 的盟约效果派发仍复用既有战斗静态效果，非全部 meta 钩子。
- SIM-35 的 helper 放置使用空余格，不含完整“位置/血量/SP 保留”排序。
- SIM-36 的 Boss 模板分支与最终奖励评分仍需与真实服务器逐场对拍。
- META-13 Bot/掉线托管、META-15 事件流/回放、META-16 0.4.0 房间验证仍未完成。
