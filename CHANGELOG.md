# Changelog

所有重要变更记录在此。格式参考 Keep a Changelog；版本遵循语义化版本。

## [Unreleased]

### Added

- 版本化数据层：自动检测 `config.season` / 子版本 / 默认模式，默认选择最新本地数据（当前 `act3autochess@V3_1`，保留 `act2autochess@V2_2`）。
- `data versions`：列出本地可用生成数据版本、赛季、默认模式与目录。
- `data check-update`：对比官方 `activity_table.json` 的当前赛季/子版本、记录数与本地数据完整性；支持 `--fetch`、`--json`、`--fail-on-outdated`。
- `data/versions.py`、`data/update_check.py` 与对应单元测试。
- 当前规程离线 14 回合链：`simulate_full_match.py --life 999` 可步进全部 14 个 wave（含 `act3autochess_h07_01_s`）。
- 新增与上游 Stronghold-Protocol 0.4.0 的机制差距报告：战斗引擎、Match/经济、出怪种子、子职业、元素、召唤/地图装置等。
- 新增可逐项实现的 69 项机制 backlog（JSON 源 + 生成的 Markdown 清单 + 键级/敌人技能附录 CSV）。
- 官方出怪生成器移植：match seed → setup RNG → schedule → 15 回合 pick → 占位符替换；act2/act3 与 JS 对拍一致。
- `simulate_full_match.py` 默认按 `--match-seed` 生成敌人组合，保留 `--raw-waves` 旧模板模式。
- 战斗默认 tick 改为 1/30；加入 elemental 伤害与元素抗性。
- 新增 `battle_grid.py`：地形可通行/可部署、官方 groundPaths、SPFA fallback；seed 场景按真实 stage 展开路线。
- 敌人支持 `rangeRadius` 远程攻击和 `attackAnim.hit` 前摇；干员优先攻击自己阻挡的敌人，敌人远程目标按 taunt/aggro_seq 选择。
- 新增 `HookBus`：优先级/取消/payload/owner，引擎发出 spawn/deploy/tick/attack/damage/kill/leak/skill 事件。
- 状态第一批：sluggish/slow、cold（二次寒冷冻结）、levitate；技能/敌人技能解析与状态事件同步。
- 技能运行时补充：maxChargeTime 充能、ON_DEPLOY、技能 range_grid；PRTS skill_table 718 条 act3 技能元数据对拍 0 差异。
- 30Hz 帧对齐：`timing.py` + 攻击/技能持续时间按帧取整，测试覆盖 1.2s=36 tick、1.25s=38 tick。
- 子职业第一版：fastshot/longrange/溅射/range-AOE/二连击/法术/阻挡群攻/对空/减速。
- 新增 5 个上游 JS `makeBattle(content:'none')` golden 场景，Python/JS 的 killed/leaked/damage 对拍通过。
- 干员 Kit 注册表 `simulator/kits.py`：按 `charId` 查找，规避不同版本复用 `chess_char_*` id；首批 9 个 kit（折桠/艾丝黛尔/慕斯/杰克/拜松/陨星/拉普兰德/深靛/霜叶）。
- Kit 第二批 5 个：砾（两段 50% 普攻、部署护盾）、蓝毒（中毒 DoT）、蛇屠箱（S2 停止攻击）、泡泡（受击 debuff 与防御反击）、幽灵鲨（S2 1 HP 锁定与结束晕眩）；共 14 个。
- Kit 行为：技能结束治疗、击杀治疗、双击、物理闪避与反击、守护姿态、暴击、即时 AoE + 减防、沉默、束缚、减速；第二批加入护盾、中毒 DoT、多段伤害、受击 debuff/反击、minHP 与结束晕眩。
- 技能运行时扩展：`runtime_kind` 区分 duration/ammo/instant/passive/toggle；技能 `hp/def/res/aspd/bat/hpRegen/taunt/block` 修正按 activation/end 应用与恢复。
- 天赋数值解析区分百分比与固定值（`abs(value) > 5` 为 flat），并支持每秒/最大生命比例回复；避免把陨星暴击天赋的 `atk: 0.6` 当成常驻攻击力。
- 全子职业特质表：act3 v3_1 的 62 个 `subProfession` 全部有 profile；接入仅地面、范围 AOE、通常不攻击、禁疗、自愈、闪避、领主远程衰减、教官未阻挡增伤、削弱、治疗攻击与吟游者范围回复。
- 特质长尾第二批：阵法术师未攻击防御/法抗、解放者攻击力 ramp/阻挡 0、散射手前方 150%、驭械术师浮游单元 ramp、链术师弹射、秘术师无目标储能、咒愈师伤害转治疗；修正无目标时攻击冷却被重复累加的问题。
- 特质长尾第三批：猎手弹药消耗/装填、飞行器阻挡飞行敌人。
- 特质长尾第四批：傀儡师致命伤切换替身（20 秒后返回；归溟幽灵鲨替身不攻击）。
- 召唤物/Token 体系：真实 `tokens.json` 属性、攻击/阻挡/被治疗、生命周期、刷新，支持 skill_start/skill_end/attack 触发；接入夕 S3、风丸 S2、耀骑士 S3、迷迭香 S3、罗比菈塔 S2。
- Token 体系第二批：可部署召唤物在对应干员部署后进入整备区，由 `summon_placements` 表示玩家部署；`deploy_limit` 上限、主人死亡联动移除；接入夜莺/白铁/浊心斯卡蒂/伺夜/缪尔赛思/涤火杰西卡/罗比菈塔/机械师。
- Token 技能与落地效果：读取 token 自身的 `atk_scale`/`stun`/`max_target`；耀阳落地真实伤害+眩晕、迷迭香战术装备落地震眩与减防。
- Token 被动天赋：夜莺幻影 30% 物理闪避/3% 每秒流失、机械师结构体 40% 护盾、token taunt 与技能倍率。
- 范围说明：酒神、可露希尔等非当前卫戍协议重点干员暂不进入 summon 接入清单。
- 干员死亡保留 `operator lost` warning，但仅作诊断，不进入 `result_reward`/训练信号；不实现整备区部署 UI，`summon_placements` 表示玩家选择。
- 召唤物再部署：placeable token 读取 `respawnTime`，死亡/到期后在主人周围自动刷新；技能临时 token 默认不刷新；整备区未部署的 token 不进入战斗。
- Token 独立统计：`SimulationResult.token_stats` 记录每个 token 的部署数、击杀、伤害与治疗。
- 复杂召唤：黑键 S2 残影（按储存能量生成，170% 爆炸）；W 惊吓盒子与温蒂蓄水炮改为干员部署后进入整备区，玩家部署后生效。
- Token 光环：白铁平台攻击力/技力/物理减伤、罗比菈塔防御、凯瑟琳护盾、夜灯庇护。
- `canHitFly` 优先读取真实记录，修复轰击术师/阵法术师等“远程站位但不能对空”的干员。
- 干员 Kit 覆盖率扩展：act3 v3_1 注册 141 / 143 名干员（排除酒神/可露希尔），按 tier 覆盖 tier1–2 全部、tier3 全部、tier4 全部、tier5 25/26、tier6 20/21；每个 kit 的 `notes` 记录尚未执行的特殊机制。
- 新增通用 Kit 引擎能力：友方攻击/防御/攻速/法抗/庇护/生命回复/技力回复光环，按子职业/`charId`/最低生命过滤；生命比例换攻速、生命阈值减伤、低生命增伤、溅射集群增伤、定时/击杀攻速层数、阻挡敌人法术脆弱、技能开始首次目标伤害与状态、治疗附加护盾、技能伤害类型切换、攻击自愈、开启即时治疗/自损、浮游单元附伤、停滞目标额外倍率。
- 新增固定区域（zone）执行：技能开始时在首个目标处留下半径、持续时间、脉冲间隔、伤害/治疗/减速/沉默；接入波登可 S2、承曦格雷伊 S2、Miss.Christine S2、锡人 S1/S2、旅骨 S1/S2、歌蕾蒂娅 S3、异客 S3。
- 重量体系：`SimEnemy.weight` 读取真实 `massLevel`，`static_body` 读取 `staticBody`；攻城手按重量从高到低索敌。
- 位移：按官方 `受力等级 = 力度 − 重量` 与推拉距离表实现方向推、径向推、反向推与拉到面前；接入温蒂 S1/S2/S3、野鬃 S2、歌蕾蒂娅 S1/S2、山 S3、圣聆初雪 S1、寒檀 S1。
- 位移后续：2D 身体位置与地形 `terrain` 碰撞；撞墙/撞人停止并眩晕，斜向推拉会尝试贴墙/绕体滑动；位移后路径重算与回到路径；失衡状态打断移动/攻击；方向角修正；拉拽停止半径；位移伤害字段。
- 温蒂 S3 移动创伤：按真实 `value × dist × 移动格数` 每 0.066 秒结算真实伤害，结束补最后一次；接入 `rupture:applied` / `rupture:tick`。
- 位移免疫：`no_displace` / `noDisplace`、浮空、`staticBody`、`unbalance_immune`；免位移记录 `displace:immune`，静态刚体只获得 0.1 秒失衡下限。
- 阻挡体系：使用真实 `blockCnt` 作为敌人 `block_weight`，按重量扣减干员阻挡容量；地面碰撞半径 0.7071、空中 0.8944；`unblockable`、眩晕/睡眠/恐惧/浮空会释放阻挡；阻挡者死亡/眩晕时释放。
- 状态目录补充：`OnHitStatus` 现在可施加 freeze/sleep/fear/disarm；disarm 阻止敌人普通攻击，睡眠/恐惧/浮空/眩晕会释放阻挡。
- SIM-21 专属行为扩展：史尔特尔法抗穿透/余烬免死/S3 生命流失 ramp；耀骑士 S3 对阻挡目标真实伤害；夕击杀攻击层数；斥罪部署护盾与护盾反射；水月命中额外法术伤害。
- 复杂 Token：狼群层数/阻挡/额外攻击/致命掉层、流形复制最近友方 90% 属性、废品战车死亡残骸、重构体生命流失、海嗣 25 秒倒计时与不可选中、healFree 禁疗、device 不攻击。传送与路径改写明确不实现。
- 基础伤害矩阵：`tests/fixtures/upstream_damage_matrix.json`（18 个上游 JS `makeBattle(content:'none')` 场景）、`tests/test_upstream_damage_matrix.py` 参数化回归、`scripts/calibrate_damage_matrix.py` 报告脚本。
- 技能/天赋矩阵：`tests/fixtures/upstream_effects_matrix.json`（5 个上游 `content:'generic'` 木桩场景）、`tests/test_upstream_effects_matrix.py`、`scripts/calibrate_effects_matrix.py`。
- 自动施法规则单测：`tests/test_skill_autocast.py`（DEFAULT/SKILL_RANGE/TAKE_DAMAGE/SP_FULL）。
- 装备/盟约矩阵：`tests/fixtures/upstream_loadout_matrix.json`（7 个上游 `content:'full'` + generic kit 场景）、`tests/test_upstream_loadout_matrix.py`、`scripts/calibrate_loadout_matrix.py`。
- `tests/test_block_zero.py`：`block_cnt: 0` 释放被阻挡敌人并在技能结束后恢复。
- `tests/test_enemy_special_skills.py`：`BornBugs` 召唤 `enemy_1269_nhfly` ×3 与敌人技能触发计数。
- `docs/verification/2026-12-02-damage-calibration.md`：移动、链术师、伤害结构与技能/天赋的校准记录。

### Changed

- `load_stronghold_data` / `load_enemy_catalog_from_stronghold` / `build_wave_scenario` / `build_scenario_from_observation` 的 `data_dir` 与 `mode_id` 可省略。
- 知识库导入默认使用检测到的数据版本标签，而不是固定的 `stronghold-0.3.3`。
- `garrisons.json` 不参与更新检查的记录数比较（只包含被引用的驻防）。

### Fixed

- 敌人移动补齐上游 `MOVE_SCALE = 0.5`：`tilesPerSecond = moveSpeed × 0.5`，修正接触/攻击/漏怪时间整体提前。
- 链术师按连续坐标 `CHAIN_RADIUS = 1.7` 弹射，而非格子距离；主目标与弹射目标同步施加 `sluggish`；主目标死亡后仍从其最后位置继续弹射。
- 自动施法按上游规则：`DEFAULT/SEARCH/ACTIVE_RANGE` 检查攻击范围，`SKILL_RANGE/CUSTOM_RANGE` 检查技能范围，`TAKE_DAMAGE` 受击后尝试但需要目标的技能必须有敌人，`SP_FULL` 无需敌人，`GDGLOW_SKILL_2` 检查全场目标。
- 攻击力百分比按官方 `DIRECT_BONUS_STACKING = add` 相加：天赋/装备/盟约/技能的 ATK% 不再逐项相乘，公式为 `(base + flat) × (1 + Σpct)`。
- 敌人技能改为按上游 `nthOf(spCost) = spCost + 1` 的攻击计数触发；`BornBugs` 映射为召唤 3 个 `enemy_1269_nhfly`。
- 修复眩晕/停手结束后的补攻击爆发：过期攻击只在当前帧补一次，并从当前时间重新计时。
- `CrossAttack`：对齐目标（同行/列 6 格）、1.4 秒蓄力、施法停步/缴械、法术伤害与 5 秒眩晕，受击打断取消射击。
- `boomb`：暴鸰不普攻，0.267 秒投弹、5 格/秒飞行、主目标+8 格溅射、落地后 200% 移速，投弹前眩晕会取消。
- 枯朽之种：接近干员后进入不可选中/无敌/不可阻挡状态，以 10 格/秒自爆并造成 100% ATK 物理伤害，目标死亡时只飞到最后一个位置。
- 远程敌人攻击前摇/后摇按 `attackAnim` 停步（无 clip 时 0.35 秒）；`enemy_1183_mlasrt` 等按上游映射补充侵蚀/神经元素附着。
- `DeathEye`：8 秒持续光束 + 结束凋亡爆发；`Cannon`：9 格炮击区 10 发；`PollutedRangedAtk`：首次及每 3 次攻击留下 10 秒污染区域。
- `stuncombat` 改为 `nthAttackStatus` 语义：每第 `spCost + 1` 次普通攻击附带眩晕，不再额外触发技能攻击。
- DeathEye 普攻附带 25% 凋亡；Cannon 炮击期间免疫眩晕/冻结/寒冷/浮空/睡眠；PollutedRangedAtk 只打地面、阻挡时普攻 ×2。
- 攻击回合节奏：`CrossAttack` / `DeathEye` / `Cannon` 仅在 `next_attack` 就绪时起手，技能结束+冷却写回 `next_attack`，不再与普攻并行。
- `AOEAttack` 1 格溅射、`StunAttack` 0.7×/25s 解析、`InvisibleShield` 范围隐匿已接入。
- `TripleAttack` 3 目标延迟十字溅射、`ChargeAttack` 4 秒蓄力十字 300% 物理伤害已接入。
- `Rush` 4.5 秒 ×3 移速、`blink` 越过阻挡者 1.5 格、`InvisibleCombat` 阻挡时普攻 ×2 已接入。
- Boss 脚本首轮：奇美拉受伤激活、0.5 秒污染光环（1.2 格、50 真实伤害）；`BossEncounter` 按 `bosses.json.templates` 选择 Boss 波，新增 `scripts/verify_boss_flow.py`，实测 Boss 承伤 1488.6。
- `ShieldBurst` / `ShieldBurstReborn`：2500/3000 护盾 15 秒，到期对半径 3 内干员造成 6×/8× 法术伤害；`SummonTentac`/`Doom` 因数据缺少可解析目标/效果暂未实现。
- 通用 blackboard 解析：plain / `attack@` / `skill@` 别名，DEF/RES 穿透、状态抵抗、治疗倍率、护盾、自伤/自疗、停止攻击、前向射程扩展、溅射半径、力度推拉、沉默/束缚、`ct` 充能与 `trigger_time` 弹药；敌人天赋的穿透/抵抗也进入运行时。
- damage 域长尾：技能倍率变体回退、额外命中、溅射倍率、受击反击、再部署倍率、基础减伤；剩余角色/敌人专属键逐键标记 `partial`，展示型键标记 `not_applicable`，damage 域 unsupported 清零。
- element 域长尾：元素治疗/倍率、元素损伤抗性、额外元素伤害、Boss/Token 元素比例、爆发恢复速度、水蚀、奥术停手增伤与敌人元素倍率；element 域 unsupported 清零，剩余专属条件登记为 partial。
- 角色 kit 移植：灵知寒冷/冻结增伤、佩佩主目标眩晕已接入；剩余高阶角色专属分支继续逐角色处理。
- 通用敌人机制：`deathrattle` / `Attack` 死亡替换、`deathrattle.offset_bound` 生成偏移、`boom.atk_scale` 死亡爆炸与寒冷/冻结、`DeadBoom` 攻速 debuff、`FirstAttack` / `shotbuff` 首次攻击与爆头、`Bleeding` 命中 DoT、`PollutedDie` 死亡污染区域已接入。
- 通用弹道：`attack@projectile_move_speed` 覆盖干员弹速，`projectile_move_scale` 缩放敌方弹速。
- 通用阻挡：`BlockMcreep.block_mcreep_cnt` 作为敌人阻挡权重，`buff_to_blocker.block_cnt/max_valid_stack_cnt` 提升阻挡者有效阻挡数。
- 通用敌方光环：`Aura.block_cnt` 降低范围内干员阻挡数，`Aura.base_attack_speed` / `Aura.attack_speed_per_stack` 提供攻速光环，`aura.atk` / `aura.*[attr_buff].atk` 支持召唤物攻击叠层。
- 通用囚犯机制：`confinement.*` 初始禁锢与 `liberty.*` 解放后的攻击/法抗/自回/穿透。
- 通用弹道生命周期：`attack@projectile_turn_speed` 与 `projectile_life_time`。
- 通用死亡/周期爆炸：`Boom.heal_scale` / `Boom.projectile_range` 死亡治疗，`Boom.attack@times/cooldown/attack_cd` 周期多段普攻。
- 通用费用：`cost` / `runtime_cost` / `extra_cost` 调整部署费用，`withdraw_cost_recover_ratio` 提高撤退返还。
- 通用敌人复活：`Revive[Trigger].prop_max_hp` / `interval` 支持倒地多段受击与延迟满血复活。
- 通用弹道落点：`ProjectileBoomRange.*` 生成持续燃烧区域。
- 通用技能范围/减速：`ability_range_radius`、`attack@ability_range_radius`、`attack@move_speed`。
- 通用敌人叠层：`SkillTrigger.interval` / `max_stack_cnt` 与 `ForeverEnhance.atk_add` / `move_speed_add`。
- 复活护盾：`Aura.max_damage_block_cnt` 在敌人进入倒地状态时为周围友军提供多层物理/法术护盾。
- 充能连锁：`Charge` 电能叠层、攻击倍率与最多 2+层数 次的连锁跳跃，逐跳按 0.75 衰减。
- 敌人多目标普攻：`Passive.attack@max_target` / `batch_max_target` 按当前生命值选择额外目标。
- 敌人技能起手：`delay` 进入 pending-skill 蓄力，目标丢失/死亡/禁用可取消。
- 坚忍公式：`min_attack_speed` / `min_hp_ratio` 按损失生命线性提升，阈值处吃满。
- 战栗：`not_combat` 在折桠技能开启、维娜首次伤害、锏暴击时施加。
- 装备/盟约经济：备战随机装备、池抽卡、刷新返币、商店升级折扣与装备消耗钩子。
- 敌人技能多目标：`max_targets` / `batch_max_target` fan-out，按 blocker/HP/aggro 排序去重。
- 元素附着：从 `<$ba.dt.*>` token 推断 burn/neural/apoptosis/erosion，替换硬编码白名单。
- 敌人技能 zone：`Flame` 跟随源燃烧区、`AcidRain` 全局真伤区，tick 附加 ASPD/ATK/元素。
- 操作员减益方向：`AtkDesWeaken` / `Roar` / `SandStorm` / `FearCage` / `AcidRain` 不再错误作用于敌人自身。
- 复活/护盾适配器：`Reborn.*` / `reborn.*`、`M0Shield.init_shield_hp_ratio`、`Shield.block_damage_cnt`、`shield.dynamic`。
- DeathRattle 大小写归一化，修复 `DeathRattle.enemy_key` 被丢弃。
- 敌人一次性 AoE/投射物：`DriftSand`、`C4`、`CrossBomb`、`Bomb` 接入共享 blast 队列。
- 第三批道具/策略经济：存折累积、主盟约刷新、同阶奖励、盟约购买赠装备、出售换层数。
- 覆盖率口径校正：条件前缀不再因尾部通用键被误标 supported，`probk`/`filter_autochess_golden` 等登记 not_applicable。
- 敌人光环：`defup.*` / `traitAbility.*` / `atkSpeedDown.*` 支持敌人 DEF 光环、干员 ASPD 光环与同伴条件。
- 条件/周期属性：遮天面包机周期溅射、开天汽水瓶加速自损、血珀流失、扎罗常驻减伤。
- wave 模板：读取 `devices` / `branches` / `overrides`，`dslily_dstnta` 触手眩晕与昆图斯属性覆盖。
- 地图装置：`blower` 气流、`waterPlatform` 部署位。
- 敌人状态机：`stone` 石像/飞行形态、`enhance` 阶段切换、`triggerrage` 同族死亡触发。
- 地图装置补全：`mireController` 叠层、`tideController` 深水、`coldWind` 寒冷、`turret` 炮台、`sandstorm` 沙暴。
- 新增 `ark-gamer task` 持久化任务清单：`init/next/done/block/status --require-complete`，配合 `AGENTS.md` 作为多步骤工作的闭环。
- 依赖移动时间的敌人技能/复活测试窗口按官方移速调整（`max_time_s` 4 → 6）。

### Verified

- 基础伤害矩阵 18/18 在容差内，15/18 伤害完全一致；总绝对伤害误差 2229.7 → 425.5。
- 技能/天赋矩阵 5/5 在容差内，3/5 伤害完全一致；总绝对伤害误差 1114.0。
- 装备/盟约矩阵 7/7 在容差内，4/7 伤害完全一致；总绝对伤害误差 3460.4。
- 敌人特殊技能首轮：`BornBugs` 召唤与枯朽之种自爆、`stuncombat` 第 N 次普攻眩晕、眩晕后补攻击修复、`CrossAttack`、`boomb`、远程停步、元素附着、`DeathEye`、`Cannon`、`PollutedRangedAtk` 已接入；整体攻击序列仍有差距。
- 测试增至 627 项（安装上游数据后）。

## [0.3.1] - 2026-11-22

### Added

- `simulator/effects.py`：从真实 `chess/items/bonds/bands` 的 `bb` 提取引擎可执行效果。
- `SimOperator` 增加技能、天赋、装备、盟约、策略效果；`SimScenario` 增加 `auto_cast_skills`。
- 引擎执行：SP 回复/技能激活/持续时间、攻击力与攻击间隔修正、多目标、法术伤害覆盖、装备自伤。
- 敌人天赋数值与敌人技能：按 `spCost`/`cooldown` 触发特殊攻击，支持倍率/连击、自增益、治疗。
- stun/freeze/sleep/fear 状态、减伤、不屈盟约复活。
- `scripts/calibrate_damage_profile.py`：扫描手动技能开启时间，拟合真实 phys/arts。
- `scripts/report_enemy_effects.py`：逐敌人记录技能/状态/天赋解析与可执行性。
- `scripts/simulate_full_match.py`：真实 14 个 wave 模板串行战斗链。
- `sandbox_train.py` 支持 `SP_DRAFT` 机变阶段。
- `data effect-coverage`：扫描 924 个 blackboard 键/4422 条，记录 supported/partial/unsupported。
- 结果新增 `damage_by_type` 与 `applied_effects`，用于和真实结算核对。
- `scripts/calibrate_simulator.py` 同时输出 baseline/effects；`evaluate_deployment_policy.py --no-effects`、`evaluate_wave_scenarios.py` 支持效果对比。

### Fixed

- 敌人不再在 `spawn_at` 之前移动；此 bug 曾导致提前漏怪和基线误判。

### Verified

- 同回合真实校准：baseline 4/5，effects 5/5，真实 5/5；effects 漏怪 0、扣血 0。
- 伤害扫描：自动施法 phys 2059/arts 5319.5；手动 35s 为 phys 4429/arts 2901.6，误差从 5450 降到 1567。
- 敌人覆盖：249 个敌人，83 个带技能，50 个至少一个可执行技能；126 条技能记录中 65 条可执行、61 条特殊记录待补。
- 完整对局：真实服务器连续 5 回合；离线战斗链真实生命 28 到第 9 回合，压力生命 999 可完成全部 14 个 wave（后期漏怪极大）。
- wave5 upper 13→14 杀、split 13→14 杀、4 干员 15→16 杀；wave1 6/6 不变。
- 30 个固定种子：baseline rule 4.0/planner 5.0，effects 均 5.0（wave1 失去区分度）。
- 测试增至 187 项。

### Known limitations

- 自动施法伤害结构仍偏离真实：arts 5319/phys 2059；手动 35s 只是诊断拟合，不是官方规则。
- 61 条敌人特殊技能记录（召唤/弹道/转阶段/地图）未执行；状态仍是“停止行动”简化语义。
- 真实生命 28 的完整 14 回合未跑通：真实服务器到第 5 回合，离线战斗链到第 9 回合；压力生命 999 可步进 14 wave 但漏怪不可接受。
- effects 下 wave1 所有候选都能清场，不能据此评价策略质量。

## [0.3.0] - 2026-11-22

### Added

- `ark-gamer data audit-prts`：对本地 0.3.3 数据与 PRTS 同赛季存档做字段级核对，输出 Markdown/JSON；可选技能表与敌人表。
- `scripts/fetch_prts_snapshots.py`：下载 PRTS 快照并记录 URL、字节数、SHA-256。
- `docs/data-sources.md`：来源层级、0.3.3/0.4.0 版本映射、冲突处理与复现方法。
- `docs/verification/2026-11-22-prts-audit.md`：0.3.3 全量核对结果与待确认差异。
- 知识库新增技能（285）、效果（361）、驻防/特性（249）、召唤物（22）实体，以及 `has_skill`、`has_garrison`、`has_effect`、`has_token`、`spawns_enemy`、`summons_boss` 等关系。

### Changed

- `StrongholdData` 增加 `effects` / `tokens`；`data summary` 同步显示。
- 知识库实体从 754 增至 1671，关系从 451 增至 2223；测试增至 73 项。
- 关卡实体使用 `stage:<id>`、token 使用 `token:<id>` 命名空间，避免与波次/敌人 ID 冲突。
- 包版本升至 0.3.0；schema 仍为 0.2.0。

### Verified

- PRTS `alliance_2nd_p2.json`（act2autochess V2_2）：266/266 干员、115/115 装备、40/40 策略、23/23 盟约、10/10 领袖、361/361 效果。
- 638 条技能实例按技能等级比较 blackboard：0 差异。
- 10/10 领袖四档血池一致；249 个敌人全部在 PRTS 全局表中，2151 项属性中仅 2 项 `massLevel` 差异。
- 审计结论 `warn`：`egirShip` 描述文字与 2 项 `massLevel` 待确认；无缺失记录或技能数值错误。

### Known limitations

- 技能/盟约/装备/敌人效果仍未逐条进入 Python 战斗引擎。
- PRTS 基础表为 latest，与 0.3.3 发布时间存在时间差；重新抓取后需重跑审计。
- 0.4.0 仅完成数量/ID 隔离对比，未迁移。

## [0.2.0] - 2026-11-22

### Added

- 真实沙盒全流程：0.3.3 服务器 + `stronghold-agent` 插件 + stronghold-mcp 本地战斗运行器；准备 → 作战 → 真实结算 → 下一回合。
- 真实数据读取：`data/stronghold_data.py` 与 `ark-gamer enemy real`，读取 `enemies.json` + `config.json` 的回合倍率；新增 `ScalingProfile.rounds` / `EnemyContext.round`。
- 决策建议接入真实 `next_enemies.hp_now/atk_now`，输出下一波总有效 HP / 最高 ATK。
- 最小训练闭环：`ActionTypeBandit`、`TrainingStep`、JSONL 轨迹、`scripts/sandbox_train.py`；2 个真实回合 smoke test。
- Python 确定性模拟器核心 v0.1：路径、阻挡、索敌、基础伤害、漏怪；真实 observation → 场景；30 个固定种子反事实部署评估。
- 全量真实数据读取 `StrongholdData`：干员/敌人/装备/盟约/领袖/波次/关卡/特性/策略；`knowledge import-stronghold` 导入真实记录。
- 多干员/多路径/不同 gate 场景构建：`wave_scenario.py`、飞行敌人不被地面阻挡。
- `GameState` 新增 `can_ready`、`hand_free`；`PieceState` 新增 `slot`；`WaveEnemy` 新增基础/生效 HP、ATK、防御、抗性、移动方式等字段。

### Changed

- 撤退动作使用真实手牌槽位 `hand_index`；无空位时不再生成撤退候选。
- 只有一个场上棋子且手牌为空时，不生成撤退候选，避免空场进入战斗。
- 测试增至 68 项。

### Verified

- 完整回合：战斗模拟加载 0.3.3 的 379 个模块，`cleared 3/3`、`5/5`、`8/8` 等结果来自真实 MCP 战斗运行器。
- 真实数据：`enemy_1007_slime` 第 1 回合 HP 412.5 / ATK 91，与 observation `hp_now=413` / `atk_now=91` 一致。
- 训练：2 回合轨迹写入 `trajectory.jsonl`；策略权重根据 `killed - leaks - 0.5*hp_lost` 更新。
- 多干员/多路径/不同 gate：wave1 单路线 6/6；wave5 lower 15/32、upper 7/32、split 12/32、4 干员 15/32。
- 全量真实数据：266 干员、249 敌人、115 装备、23 盟约、10 领袖、38 波次、13 关卡；知识库 754 实体/451 关系。

### Known limitations

- 训练只跑了 2 个 episode，策略权重不稳定，不能作为胜率结论。
- Python 确定性核心只覆盖基础战斗；真实校准 2/5 vs 5/5，技能/盟约/装备未建模，暂不能替代上游 JS sim。
- 0.4.0、组队、完整 14 回合与 LLM 理由生成未验证。

## [0.1.1] - 2026-11-22

### Changed

- 对照 stronghold-mcp 真实 observation 形状校准映射：`deploy_cap`、`field.region` 嵌套结构、手牌/临时区装备、`shop.sold`、`bond.active`、`next_enemies.at_s/fly/bounty`、`players.connected`。
- `GameState` 新增 `DeployableTiles`、刷新/升级费用、最大等级与免费刷新字段；部署候选与硬约束使用游戏给出的可部署格。
- 决策候选按干员区分近战/远程可部署格，并使用 observation 中的实际经济价格。
- `StrongholdAdapter.observe` 默认请求 `resync: true`，避免同一阶段内 MCP 自动返回增量 observation。
- 空 `bonds` / `shop` 不再被误报为缺失字段。
- 示例 observation 改为 stronghold-mcp 的真实字段形状；测试增至 54 项。

### Verified

- `ark-gamer sandbox probe` 成功启动真实 stronghold-mcp 并列出 10 个工具。
- 无游戏服务器时 `sandbox observe` 返回 `connect ECONNREFUSED`，无 traceback。
- 本地 Stronghold-Protocol **0.3.3** 真实服务器：建房、开局、INFO_CHECK、BAND_DRAFT、第 1 回合休整期、读取状态、生成建议、`g.buy`，资金 4→2 且槽位售出。
- 上游 stronghold-mcp 测试：228 pass / 2 fail（Windows 临时目录 rename EPERM，上游问题）/ 1 skipped（需游戏源码）。

### Known limitations

- 作战期/战斗结算尚未验证；需要启用 `stronghold-agent` 插件并运行本地战斗模拟。
- 0.4.0（规程·序列Ⅰ）尚未验证。
- 真实敌人属性数据尚未替换示例倍率表。

## [0.1.0] - 2026-11-22

### Added

- 初始化 Python 工程骨架（`src/ark_gamer`、pyproject、ruff、pytest、pre-commit、CI）。
- Pydantic v2 数据契约：`GameState`、`Action`、`EnemyDefinition`、`ScalingProfile`、`SimulationResult`、`CalibrationRecord`。
- 敌人生效属性计算：难度 × 模式 × 人数 × 自定义倍率 + 绝对覆盖，支持 CLI 解释输出。
- stronghold-mcp 适配：`stronghold_observe` observation 映射、`stronghold_action` 动作翻译、MCP stdio 传输。
- 阶段 0 决策层：特征提取、规则候选、硬约束、排序、终端呈现。
- 版本化 SQLite 知识库：实体/关系导入、按版本检索、关系子图。
- PC 端基础：物理/逻辑坐标转换、UI 矩形命中测试、mss 截图接口、保守增量同步状态机。
- 文档：规划稿、架构、schema、路线图、开发指南、合规、ADR。
- 示例数据与 50 项测试。

### Known limitations

- 战斗模拟器未实现（阶段 1），调用时显式报错。
- stronghold-mcp 适配尚未连接真实服务器验证（0.1.0 时的状态；0.1.1 已补上 0.3.3 准备期验证）。
- 上游已发布 0.4.0，本项目仍以规划稿的 0.3.x 为基线。
- Raw Input / OCR / 透明覆盖窗口未实现（阶段 3+）。
- 决策层尚未接入知识检索、LLM 理由生成与模拟反馈。
