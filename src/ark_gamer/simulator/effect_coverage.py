"""Inventory stored effects and classify engine coverage.

The simulator cannot execute every blackboard field yet. This module scans the
real 0.3.3 data, counts every numeric blackboard entry, and marks it as:

- ``supported``: the deterministic engine reads the key today;
- ``partial``: only a documented subset/interpretation is executed;
- ``unsupported``: recorded for future work, not silently ignored.

The report is intentionally data-driven so it changes when effects are added.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from ..data.band_keys import SUPPORTED_BAND_BUFF_KEYS
from ..data.bond_keys import SUPPORTED_BOND_BUFF_KEYS, UNUSED_BOND_KEYS
from ..data.item_keys import SUPPORTED_ITEM_BUFF_KEYS as META_ITEM_BUFF_KEYS
from ..data.stronghold_data import load_stronghold_data
from .effect_triage import effect_triage

# Item buffs the match executes (consume-on-equip layers / coin).
SUPPORTED_ITEM_BUFF_KEYS = (
    frozenset(
        {
            "use_equip_bond_layer",
            "equip_destory_gain_random_coin",
        }
    )
    | META_ITEM_BUFF_KEYS
)

CoverageStatus = Literal["supported", "partial", "unsupported", "not_applicable"]

SUPPORTED_OPERATOR_KEYS = {
    "atk",
    "max_hp",
    "def",
    "magic_resistance",
    "attack_speed",
    "base_attack_time",
    "min_attack_speed",
    "ability_range_radius",
    "move_speed",
    "block",
    "block_cnt",
    "damage_scale",
    "damage_resistance",
    "self_damage_per_sec",
    "hp_recovery_per_sec",
    "hp_recovery_per_sec_by_max_hp_ratio",
    "taunt_level",
    "sp",
    "sp_recovery_per_sec",
    "base_atk",
    "atk_per_stack",
    "base_max_hp",
    "max_hp_per_stack",
    "base_def",
    "def_per_stack",
    "base_attack_speed",
    "attack_speed_per_stack",
    "base_damage_scale",
    "damage_scale_per_stack",
    "base_prob",
    "prob_per_stack",
    # Selected-skill fields.
    "atk_scale",
    "attack@atk_scale",
    "attack@aoe_atk_scale",
    "max_target",
    "attack@max_target",
    "times",
    "attack@times",
    "trigger_time",
    "attack@trigger_time",
    "ammo",
    "ct",
    "stun",
    "attack@stun",
    "freeze",
    "sleep",
    "fear",
    "levitate",
    "prob",
    "attack@buff_prob",
    "attack@prob",
    # Generic skill parser: plain / attack@ / skill@ aliases and the shared
    # start/penetration fields (server/sim/content/generic.js).
    "def_penetrate",
    "def_penetrate_fixed",
    "magic_resist_penetrate_fixed",
    "one_minus_status_resistance",
    "heal_scale",
    "shield_max_hp_ratio",
    "shield_max_duration",
    "ability_range_forward_extend",
    "force",
    "silence",
    "root",
    "unmovable",
    "atk_to_hp_recovery_ratio",
    "ep_heal_ratio",
    "ep_heal_scale",
    "ep_heal_base",
    "ep_heal_per_stack",
    "ep_damage_resistance",
    "ep_damage_scale",
    "ep_break_recover_speed",
    "ep_break_recover_speed_base",
    "ep_break_recover_speed_max",
    "ep_break_recover_speed_per_stack",
    "extra_ep_damage_scale",
    "ep_damage_ratio_boss",
    "ep_damage_ratio_normal",
    "ep_break_duration",
    "element_atk_scale",
    "element_damage_scale",
    "element_multiplier",
    "arcane_step_interval",
    "attack@projectile_move_speed",
    "attack@projectile_turn_speed",
    "projectile_life_time",
    "projectile_move_scale",
    "damage_scale_cold",
    "damage_scale_freeze",
    "stun_main",
    "append_atk_scale",
    "aoe_scale",
    "aoe_damage_scale",
    "retaliate_atk_scale",
    "respawn_time",
    "damage_resistance_base",
    "max_atk_scale",
    "init_atk_scale",
    "delta_atk_scale",
    "talent_atk_scale",
    "damage_per_second",
    "poison_damage",
    "base_force_level",
    "init_atk",
    # Element gauge attached to a hit (server generic rule: 附带…损伤).
    "ep_damage_ratio",
    "attack@ep_damage_ratio",
}

PARTIAL_OPERATOR_KEYS = {
    "duration",
    "hp_ratio",
    # 镜匠's 工匠的素养: the kit reads the burst-conditioned ratios but the
    # deterministic engine still lacks the burst regen hook.
    "hp_ratio_1",
    "hp_ratio_2",
    "min_hp_ratio",
    "not_combat",
    "heal_scale",
    "cnt",
    "count",
    "max_stack_cnt",
    "range_radius",
    "projectile_delay_time",
    "projectile_range",
    "ep_damage_ratio",
    "element_atk_scale",
    "atk_scale_1",
    "atk_scale_2",
    "atk_scale_s1",
    "atk_scale_s2",
    "atk_scale_s3",
    "atk_scale_m",
    "atk_scale_e",
    "atk_scale_ep",
    "atk_scale_extra",
    "atk_scale_link",
    "atk_scale_up",
    "cold",
    "sluggish",
    "force",
    "def_penetrate_fixed",
    # Percentage RES penetration is consumed by the enemy runtime but not by
    # the item static-stat path that carries the current data occurrences.
    # Keep the key partial instead of letting enemy support leak to items.
    "magic_resist_penetrate",
    # Parsed for the elemental pipeline; burst-duration scaling is pending.
    "element_damage_scale",
    "element_multiplier",
    "ep_damage_scale",
    "ep_break_duration",
    "attack@ep_break_duration",
}

SUPPORTED_ENEMY_KEYS = {
    "atk",
    "max_hp",
    "def",
    "magic_resistance",
    "attack_speed",
    "move_speed",
    "damage_resistance",
    "atk_scale",
    "damage_scale",
    "stun",
    "freeze",
    "sleep",
    "fear",
    "times",
    "max_target",
    # Enemy skill parser and deterministic target selection apply this as the
    # cross-lane cap for one resolution.  Keep it distinct from max_target:
    # the latter is the per-lane cap.
    "batch_max_target",
    "damage",
    "def_penetrate",
    "def_penetrate_fixed",
    "magic_resist_penetrate",
    "magic_resist_penetrate_fixed",
    "one_minus_status_resistance",
    "ep_damage_resistance",
    "ep_damage_scale",
    "ep_break_recover_speed",
    "ep_damage_ratio_normal",
    "first_atk_scale",
    "headshot_atk_scale",
    "headshot_disarmed_duration",
    "headshot_sp",
    "bleeding_damage",
    "bleeding_duration",
    # Enemy ``Bleeding.*`` namespace executed by ``effects.enemy_talent_effects``:
    # 逐腐兽's on-hit arts DoT and the duration-less 9025/9026 self max-HP loss.
    "Bleeding.attack@duration",
    "Bleeding.hp_ratio",
    "Bleeding.interval",
    "atk_add",
    "move_speed_add",
    "base_attack_time",
    "fixed_value_damage",
    "max_time",
    # 冰原卫法者's death blast applies 寒冷 through ``enemy_death_effects``
    # (``SimEnemyDeathExplosion.cold``); the bare ``cold`` tail is not a
    # generic enemy stat, so register the namespaced key explicitly.
    "boom.cold",
    # ``PollutedRangedAtk`` skills: the deterministic skill resolver stores the
    # low/high zone damage on the enemy state (``resolve_enemy_skill``).
    "polluted_damage_low",
    "polluted_damage_high",
}

PARTIAL_ENEMY_KEYS = {
    "range_radius",
    "duration",
    "prob",
    "sp",
    "interval",
    "hp_ratio",
    "ep_damage_ratio",
    "dynamic",
    "projectile_delay_time",
    "projectile_life_time",
    # 寻路者阵地破坏者 / 信使 (upstream 0.4.2 ``kitMtrbty``): after the single
    # headshot normal attack lands, deal the flat blackboard value as **arts**
    # damage to the struck ally *device* (the 冰淇淋机; 3000 / 5000).  The lane
    # engine has no ally ``device`` class, so
    # ``effects._enemy_headshot_trapdamage`` surfaces the value but no combat
    # path consumes it.  Kept partial: do not promote without a device target.
    "shotbuff.attack@headshot_trapdamage",
}

# WP14-b01: the numbered summon/talent families of 诡核集养者/蕴核饲育者 and
# 假想敌：管/弦.  ``effects.enemy_summon_rules`` parses each family, but the
# lane runtime has no talent-level trigger:
#   * 0.hp_ratio + the prefab-"0" split row are a first-low-HP listener
#     (``kitDsdivi``); the row is suppressed from ``enemy_skills`` instead of
#     being cast on the first strike.
#   * 0.prob1 / 0.prob2 / 0.cnt are the weighted death table of ``kitDsfull``;
#     ``SimEnemyDeathSpawn`` carries one fixed key and no probability roll.
#   * 1.acduml_t_1 / 1.acdumm_t_1 [high_hp|low_hp].interval need a periodic
#     talent summon timer (``pipeCore``); enemy skills are attack-gated.
# ``0.interval`` / ``0.offset_bound`` are additionally never read upstream
# (the split has no delay and uses the skill's 0.3 offset), but they stay
# partial rather than not_applicable until a trigger runtime can decide.
_TRIGGERED_SUMMON_KEYS = frozenset(
    {
        "0.cnt",
        "0.hp_ratio",
        "0.interval",
        "0.offset_bound",
        "0.prob1",
        "0.prob2",
        "1.acduml_t_1[high_hp].interval",
        "1.acduml_t_1[low_hp].interval",
        "1.acdumm_t_1[high_hp].interval",
        "1.acdumm_t_1[low_hp].interval",
    }
)

# WP14-b02: the numbered ``1.*`` generic long tail of six V3_1_1 enemy kits.
# Each key below is only promoted when the parser behind its mechanic really
# builds state for this record; the rest stay partial/unsupported with the
# upstream execution point recorded here:
#
# * ``1.block_damage_max_times`` — 9020 碎铳之簧 频次护盾: ``enemy_shield_effects``
#   grants the spawn-time 5-hit shield (any HP damage type, as upstream
#   ``shieldHits``).  The re-raise after ``1.regenerate_duration`` and the
#   "unblockable while shielded" flag are not modelled, which keeps the
#   regenerate key partial (below).
# * ``1.damage_atk_scale`` — 9006 假想敌：蚀裂 death cloud: ``enemy_talent_effects``
#   now carries the complete ``1.projectile_range`` / ``1.projectile_life_time``
#   / ``1.interval`` / ``1.damage_atk_scale`` family, which is exactly what
#   ``deterministic``'s death hook reads, so the zone ticks ``atk * 0.15`` arts
#   per second.  The cloud is placed on the death tile instead of the killer's
#   tile (the lane engine has no post-death projectile).
# * ``1.interval`` — executed for the 蚀裂 cloud only.  元核孽生者
#   (1439_dslntf / _2) uses it as a neural pulse period behind a "first damage
#   taken" state; the engine has no such trigger and no neural aura field, so
#   those entries stay partial.
# * ``1.hp_ratio`` — executed for 假想敌：胄 (9013_acstmk / _2): upstream
#   ``kitHelm`` reads the threshold here and the phys/arts damage-taken
#   multiplier from ``1.damage_scale``, which maps onto the generic
#   ``low_hp_dr_*`` pair.  管/弦 (9021/9022) spell the same number for their
#   summon-cadence switch; that timer is absent, so the key stays partial.
# * ``1.prob`` — 管's 10 % physical/arts dodge while below half HP, not a summon
#   roll.  The engine has no enemy dodge state and no low-HP buff layer.
# * ``1.range_radius`` — 元核孽生者 neural-pulse radius.  ``enemy_aura_effect``
#   would apply it from spawn (no first-damage gate) and has no element field,
#   so the pulse is not approximated.
# * ``1.disarmed_duration`` / ``1.dynamic`` — 王权号令 equipment rows
#   (10028/10029/10030): the wand's first-hit 3 s disarm and each piece's holder
#   barrier.  Upstream ``kitLion`` reads the *enemy*-side barrier from its own
#   ``store`` / ``storeA`` skill; the lane engine has no equipment-pickup flow
#   for either side, so the values are only surfaced by
#   ``enemy_talent_effects`` (``equipment_disarmed_duration`` /
#   ``equipment_barrier_amount``).
# * ``1.regenerate_duration`` — the 25 s shield re-raise of 9018/9019/9020.  The
#   spawn shield and the arts barrier are separate layers (9018's
#   ``1.shield_ratio`` is not modelled), and there is no re-raise scheduler or
#   silence window, so the key is surfaced (``spring_regenerate_duration``) but
#   partial.
# * ``1.hit_times_to_switch`` — 余音 (9023_acdums) form switch after 10 ally
#   damage instances.  The engine has no echo form machine (gold ASPD / dark
#   ATK+move layers, area pulse on hit, ensemble skill), so the key stays
#   unsupported rather than being approximated.
_GENERIC_LONG_TAIL_KEYS = frozenset(
    {
        "1.block_damage_max_times",
        "1.damage_atk_scale",
        "1.disarmed_duration",
        "1.dynamic",
        "1.hit_times_to_switch",
        "1.hp_ratio",
        "1.interval",
        "1.projectile_life_time",
        "1.projectile_range",
        "1.prob",
        "1.range_radius",
        "1.regenerate_duration",
    }
)


def _generic_long_tail_status(
    enemy: dict[str, Any],
    key: str,
) -> CoverageStatus | None:
    """Record-aware status for one WP14-b02 numbered key."""

    from .effects import (
        enemy_conditional_stats,
        enemy_shield_effects,
        enemy_summon_rules,
        enemy_talent_effects,
    )

    if key == "1.block_damage_max_times":
        return (
            "supported"
            if any(
                shield.hits > 0 and shield.group == "spring"
                for shield in enemy_shield_effects(enemy)
            )
            else None
        )
    if key == "1.damage_atk_scale":
        # The talent effect carries the key only when the whole death-cloud
        # family is present, which is what the runtime death hook requires.
        return (
            "supported"
            if any(
                float(effect.bb.get("1.damage_atk_scale", 0.0) or 0.0) > 0
                for effect in enemy_talent_effects(enemy)
            )
            else None
        )
    if key in {"1.projectile_range", "1.projectile_life_time"}:
        # The death-cloud parser emits these only with the complete radius /
        # lifetime / scale family, and deterministic consumes them to place and
        # tick the post-death zone.
        return (
            "supported" if any(key in effect.bb for effect in enemy_talent_effects(enemy)) else None
        )
    if key == "1.interval":
        if any("1.interval" in effect.bb for effect in enemy_talent_effects(enemy)):
            return "supported"
        return "partial"
    if key == "1.hp_ratio":
        conditional = enemy_conditional_stats(enemy)
        if float(conditional.get("low_hp_dr_value", 0.0) or 0.0) > 0:
            return "supported"
        if enemy_summon_rules(enemy) is not None:
            return "partial"
        return None
    if key in {
        "1.disarmed_duration",
        "1.dynamic",
        "1.prob",
        "1.range_radius",
        "1.regenerate_duration",
    }:
        return "partial"
    return None


# WP14-b03: the numbered ``2.*`` second-talent family of six V3_1_1 enemy
# records.  The prefix is the talent index (talent 2), not a difficulty tier.
# Upstream 0.4.2 execution points and the reason each key stays out of the
# runtime:
#
# * ``2.attack_speed`` / ``2.max_stack_cnt`` — 9017 假想敌：铳 (and ``_2``)
#   "对同一个目标进行攻击时，攻击速度逐渐提升": ``kitGun``
#   (``content/bosses.js``) tracks the previous target and adds 80 ASPD per
#   repeat hit, capped at 5, resetting on a new target.  ``_EnemyState`` keeps
#   no per-target attack history, so the pair is surfaced as
#   ``same_target_aspd_step`` / ``same_target_aspd_max_stacks`` and stays
#   partial.  ``2.attack_speed`` itself keeps its existing tail classification
#   (out of this batch); only the cap key is promoted to a deliberate status.
# * ``2.max_valid_stack_cnt`` — same record, same value (5).  ``kitGun`` reads
#   only ``2.max_stack_cnt``; the *valid* cap has no reader anywhere in 0.4.2,
#   so the key stays unsupported instead of pretending the engine drops it.
# * ``2.hit_times_to_switch`` — 余音 (9023_acdums): the dark form switches back
#   to gold after 10 allied damage instances (``kitEcho`` ``echoHit``).  The
#   engine has no echo form machine (gold ASPD / dark ATK+move layers, hit
#   pulse, ensemble skill), exactly like the ``1.hit_times_to_switch`` sibling,
#   so the key stays unsupported.
# * ``2.not_combat`` / ``2.value`` — 10030 冲击式施术单元's *operator-held*
#   rider ("开启技能后一小段时间内的伤害使敌人战栗一定时间，并造成额外法术
#   伤害"): 10 s 战栗 and 800 flat arts damage, gated by ``2.work_time`` 0.1.
#   Upstream never reads them (``kitEquip`` is inert; ``kitLion`` reads the
#   enemy-held side), and the lane engine has no operator equipment pickup, so
#   ``enemy_talent_effects`` surfaces ``equipment_tremble_duration`` /
#   ``equipment_bonus_arts_damage`` for inspection only → partial.
# * ``2.vtswd.dynamic`` / ``2.vtshld.dynamic`` / ``2.vtwand.dynamic`` /
#   ``2.vtwand.disarmed_duration`` — the equipment-named duplicate of the
#   ``1.dynamic`` / ``1.disarmed_duration`` holder numbers (barrier 2000 / 5000
#   and the wand's 3 s disarm).  Upstream reads the generic ``1.*`` copy, never
#   these; the parser folds both spellings into the same canonical fields and
#   coverage stays partial for the missing pickup flow.
# * ``2.range_radius`` — 9012 “炎佑”: 0.8 sits in the ally token's second
#   talent next to ``2.ep_damage_ratio`` (0.2 burn) and ``2.damage_scale``
#   (1.2 元素脆弱).  0.4.2 ``tokens.js`` plays the enemy record as an *ally*
#   token and hardcodes the 元素脆弱 radius at 1.5, building the 祛恶之焰 radius
#   from the skill's ``range_radius``; the talent key has no reader and the lane
#   engine has no ally-from-enemy-record path, so the key stays partial (its
#   bare-``range_radius`` tail already reports partial) without an evidence
#   field that would claim a meaning upstream does not confirm.
_SECOND_TALENT_KEYS = frozenset(
    {
        "2.hit_times_to_switch",
        "2.max_stack_cnt",
        "2.max_valid_stack_cnt",
        "2.not_combat",
        "2.range_radius",
        "2.value",
        "2.vtshld.dynamic",
        "2.vtswd.dynamic",
        "2.vtwand.disarmed_duration",
        "2.vtwand.dynamic",
    }
)

# key → the canonical field ``effects.enemy_talent_effects`` surfaces for it.
_SECOND_TALENT_FIELDS = {
    "2.max_stack_cnt": "same_target_aspd_max_stacks",
    "2.not_combat": "equipment_tremble_duration",
    "2.value": "equipment_bonus_arts_damage",
    "2.vtshld.dynamic": "equipment_barrier_amount",
    "2.vtswd.dynamic": "equipment_barrier_amount",
    "2.vtwand.dynamic": "equipment_barrier_amount",
    "2.vtwand.disarmed_duration": "equipment_disarmed_duration",
}


def _second_talent_status(enemy: dict[str, Any], key: str) -> CoverageStatus | None:
    """Record-aware status for one WP14-b03 ``2.*`` key.

    A key is only promoted to ``partial`` when the parser behind its mechanic
    actually surfaced the value for this record; the unsupported keys return
    ``None`` so the generic classifier keeps reporting them unsupported.
    """

    from .effects import enemy_talent_effects

    if key == "2.range_radius":
        talents = enemy.get("talents") or {}
        bb = talents.get("bb") if isinstance(talents, dict) else None
        return "partial" if isinstance(bb, dict) and "2.range_radius" in bb else None
    field = _SECOND_TALENT_FIELDS.get(key)
    if field is None:
        return None
    surfaced = any(
        float(effect.bb.get(field, 0.0) or 0.0) > 0 for effect in enemy_talent_effects(enemy)
    )
    return "partial" if surfaced else None


# WP14-b04: the third/fourth numbered talent rows plus the named equipment /
# armor / web fields of six V3_1_1 records.  Upstream 0.4.2 execution points:
#
# * ``2.work_time`` — 10030 冲击式施术单元's operator-held rider window ("开启
#   技能后一小段时间内的伤害使敌人战栗一定时间，并造成额外法术伤害").
#   ``kitEquip`` is an empty spawn-only kit and ``kitLion`` reads only the
#   enemy-held ``1.disarmed_duration``; 0.4.2 never reads this key.  The lane
#   engine has no pickup flow either, so the value is surfaced as evidence and
#   the key stays unsupported (no consumer at all), unlike its partial
#   ``2.not_combat`` / ``2.value`` siblings whose rider is at least parsed.
# * ``3.duration`` — 9017 假想敌：铳's 【最终之罚】 dash window:
#   ``kitGun`` reads ``3.duration`` in the prefab-``"1"`` row's ``fire`` to
#   time ``P.charge`` / ``boss:charge``, with ``3.move_speed`` added to the
#   per-tick step and ``3.atk_scale`` as the contact multiplier.  The lane
#   engine's ``ChargeAttack`` scheduler needs its own prefab and the ``Rush``
#   scheduler only accelerates along the path, so the dash is not executed;
#   ``_enemy_gun_charge_config`` surfaces the family and the key stays partial.
# * ``3.hp_ratio`` / ``3.range_radius`` — 1439 元核孽生者's 赘生甲壳
#   interaction ("被<赘生甲壳>阻挡时将其摧毁，每次摧毁时流失一定比例生命
#   值").  0.4.2 ``kitNucleus`` reads only ``0.move_speed`` / ``1.interval`` /
#   ``1.range_radius`` / ``1.ep_damage_ratio``; the ``3.*`` pair has no reader
#   anywhere upstream and the lane engine has no shell entity.  Both keys stay
#   partial (pinned here) so a future shell runtime can consume them, and the
#   pair must not be read as a generic HP gate / aura.
# * ``4.ep_damage_ratio_passion`` / ``..._depassion`` — 9023 “裂管之音”/
#   “断弦之音”'s 合奏: ``kitEcho`` picks ``passion`` (0.3) for the gold form
#   and ``depassion`` (0.5) for the dark form as the apoptosis ratio.
#   ``enemy_echo_ratios`` parses the pair, but the engine has no form machine
#   (``1.hit_times_to_switch`` / ``2.hit_times_to_switch``), so both stay
#   partial.  The generic alias handling already reaches the same status; the
#   record-aware branch ties it to the parsed pair.
# * ``Armor.hp_ratio`` — 9029 假想敌：械's one-shot sub-50 % summon of the two
#   冲击之械 parts (``kitMech``).  The lane engine has no untargetable part
#   entity and no HP-threshold summon listener; ``armor_summon_hp_ratio``
#   carries the gate for inspection and the key stays partial.
# * ``AtkUp.damage_resistance`` — “复仇者” (1539_reid).  The shipped value is
#   0 and ``kitLeaderMisc`` builds its low-HP layer from ``AtkUp.atk`` /
#   ``atkup.hp_ratio`` only (``lowHpBuff`` applies ``mods``), so nothing reads
#   this key.  The gated ``AtkUp.`` namespace already reports partial; it is
#   pinned so it can never become a flat damage-resistance layer.
# * ``BmbcarBuff.range_radius`` — 1363 萨卡兹骸骨卫士长's "周围有<反巫术变位
#   炸弹>时，阻止其移动".  ``kitSpnshd`` reads only ``Summon.attack_speed`` /
#   ``Summon.duration`` and explicitly records that the 反巫术变位炸弹 aura has
#   no counterpart in this mode, so the radius has no reader; it stays partial
#   without inventing an enemy aura.
# * ``Bundling.duration`` — 9036 淤困之茧's 25 s bind.  ``kitWeb`` applies
#   disarm + silence + ``blockCnt -99`` to allies on the web tile with
#   ``duration: Bundling.duration`` and removes it on death.  The engine owns
#   operator bind/disarm state but no enemy web aura tick, so
#   ``web_bind_duration`` is surfaced and the key stays partial.
_LONG_TAIL_B04_KEYS = frozenset(
    {
        "2.work_time",
        "3.duration",
        "3.hp_ratio",
        "3.range_radius",
        "4.ep_damage_ratio_depassion",
        "4.ep_damage_ratio_passion",
        "Armor.hp_ratio",
        "AtkUp.damage_resistance",
        "BmbcarBuff.range_radius",
        "Bundling.duration",
    }
)


def _long_tail_b04_status(enemy: dict[str, Any], key: str) -> CoverageStatus | None:
    """Record-aware status for one WP14-b04 third/fourth-row or named key."""

    from .effects import enemy_echo_ratios, enemy_talent_effects

    if key in {"4.ep_damage_ratio_passion", "4.ep_damage_ratio_depassion"}:
        return "partial" if enemy_echo_ratios(enemy) is not None else None

    talents = enemy.get("talents") or {}
    bb = talents.get("bb") if isinstance(talents, dict) else None
    if not isinstance(bb, dict):
        return None
    if key in {"3.hp_ratio", "3.range_radius"}:
        # The nucleus record is the only shipped user: its ``1.range_radius``
        # neural pulse marks the kit.  A record whose ``3.*`` row belongs to a
        # future kit is deliberately not classified from the bare key.
        return "partial" if key in bb and "1.range_radius" in bb else None
    if key == "AtkUp.damage_resistance":
        return "partial" if key in bb else None
    if key == "BmbcarBuff.range_radius":
        return "partial" if key in bb else None

    surfaced: dict[str, float] = {}
    for effect in enemy_talent_effects(enemy):
        surfaced.update(effect.bb)
    if key == "2.work_time":
        # No pickup flow: even the surfaced rider window has no consumer.
        return "unsupported" if "equipment_tremble_window" in surfaced else None
    if key == "3.duration":
        return "partial" if float(surfaced.get("gun_charge_duration", 0.0)) > 0 else None
    if key == "Armor.hp_ratio":
        return "partial" if float(surfaced.get("armor_summon_hp_ratio", 0.0)) > 0 else None
    if key == "Bundling.duration":
        return "partial" if float(surfaced.get("web_bind_duration", 0.0)) > 0 else None
    return None


# Top-level bond fields read by the hand-authored bond specs or expanded by
# ``deterministic._bb_with_layers``:
#   ursus_bond_spec: hp_base / hp_per_stack
#   doc_bond_spec:   heal_base / heal_per_stack / damage_res_base /
#                    damage_res_per_stack (and the ep_heal_* pair, already
#                    generic operator keys)
#   _bb_with_layers: base_ex_damage_scale + ex_damage_scale_per_stack
SUPPORTED_BOND_LAYER_KEYS = frozenset(
    {
        "hp_per_stack",
        "heal_base",
        "heal_per_stack",
        "damage_res_base",
        "damage_res_per_stack",
        "ex_damage_scale_per_stack",
        # Generic ``<stem>_base`` + ``<stem>_per_stack`` (+ ``_max``) expansion
        # in ``deterministic._bb_with_layers``.
        "damage_one_minus_base",
        "damage_one_minus_per_stack",
        "damage_one_minus_max",
        "dot_atk_scale_base",
        "dot_atk_scale_per_stack",
        "dot_duration",
        "magic_resistance_base",
        "magic_resistance_per_stack",
        "magic_res_base",
        "magic_res_per_stack",
        "ex_damage_scale_base",
        # ``deterministic._bb_with_layers`` reads the bond-layer base ATK.
        "atk_base",
    }
)

# Equipment blackboard fields the combat engine reads directly.  Kept separate
# from the generic stat list because several are item-only mechanics.
SUPPORTED_EQUIPMENT_KEYS = frozenset(
    {
        "hp_cell",
        "def_cell",
        "atk_cell",
        "block_cnt_cell",
        "layer_max",
        "palsy_prob",
        "disarmed_duration",
        "attract_duration",
        "sp_cost_scale",
        "sp_cost_min",
    }
)

# Enemy talent/skill namespaces whose stat is gated by a state the engine does
# not model (a transform, shield stacks or a periodic self-damage tick).  The
# generic tail must not turn these into ``supported``.  The few spawn-time
# shield keys the engine really executes are listed as exceptions and are
# already handled explicitly by the enemy talent scanner.
_ENEMY_GATED_PREFIXES = (
    "ColdShield.",
    "M0Shield.",
    "MeltShield.",
    "ShieldBurst.",
    "ShieldGen.",
    "atkSpeedDown.",
    "atkup.",
    "atkup1.",
    "atkup2.",
    "def_reduce.",
    "defup.",
    "enhance.",
    "periodic_damage.",
    "refracting.",
    "shield.",
    "stone.",
    "traitAbility.",
    "triggerrage.",
    "Passive.",
    "Mode_",
    "AttributeStorage.",
    "FillWater.",
    "Madness.",
)
_ENEMY_GATED_EXECUTED = frozenset(
    {
        "M0Shield.init_shield_hp_ratio",
        "RefreshShield.dynamic",
        "Shield.block_damage_cnt",
        "Shield.max_block_damage_cnt",
        "refreshshield.hp_ratio",
        "shield.dynamic",
        "Passive.attack@max_target",
        "Passive.attack@batch_max_target",
        # ``enemy_conditional_stats`` reads the HP-gated ATK pair and the
        # per-hit DEF/RES decay family; these keys were previously blocked by
        # their namespace prefix.  Bare ``atkup.atk`` is record-dependent
        # (stacking kits such as enemy_2005_axetro never resolve the HP gate),
        # so it is promoted through ``_enemy_runtime_override`` instead.
        "Atkup.atk",
        "AtkUp.atk",
        "atkup.hp_ratio",
        "def_reduce.def",
        "def_reduce.magic_resistance",
        "def_reduce.max_stack_cnt",
        # Enemy auras executed by ``enemy_aura_effect`` / ``enemy_trait_effect``.
        "defup.def",
        "defup.range_radius",
        "atkSpeedDown.attack_speed",
        "traitAbility.attack_speed",
        "traitAbility.range_radius",
        "traitAbility.base_attack_time",
        # Deterministic ``Passive.*`` families executed at runtime.
        "Passive.damage_resistance",
        "Passive.interval",
        "Passive.range_radius",
        "Passive.atk_scale",
        "Passive.fixed_value_damage",
        "Passive.hp_ratio",
        "Passive.enemy_nscola[speed].move_speed",
        "Passive.enemy_nscola[speed].max_time",
        "Passive.enemy_nscola[speed].interval",
        # 假想敌：电: ``Passive.attack@ep_damage_ratio`` is read by
        # ``enemy_normal_element`` and attached as neural on the normal attack.
        "Passive.attack@ep_damage_ratio",
    }
)

# Gated keys that only promote for a complete enemy record.  ``stone.*``,
# ``enhance.*``, ``triggerrage.*`` and the refracting family need their
# trigger key / state data present; the record-aware overrides in
# ``_enemy_runtime_override`` promote them without weakening the key-only
# classification used by the synthetic coverage tests.
_STONE_EXECUTED_KEYS = frozenset({"stone.duration", "stone.def", "stone.magic_resistance"})
_ENHANCE_REBIRTH_EXECUTED_KEYS = frozenset(
    {
        "enhance.magic_resistance",
        "enhance.def",
        "enhance.atk",
        "enhance.move_speed",
        "enhance.base_attack_time",
    }
)
_ENHANCE_DEATH_STACK_EXECUTED_KEYS = frozenset(
    {"enhance.atk", "enhance.attack_speed", "enhance.max_stack_cnt"}
)
_TRIGGER_RAGE_EXECUTED_KEYS = frozenset(
    {"triggerrage.atk", "triggerrage.attack_speed", "triggerrage.move_speed"}
)
_REFRACTION_EXECUTED_KEYS = frozenset(
    {
        "refracting.magic_resistance",
        "Refracting.magic_resistance",
        "Refracting.max_hp",
    }
)
_REFRACTING_OTHER_EXECUTED_KEYS = frozenset(
    {
        "refracting.attack_speed",
        "refracting.duration",
        "refracting.range_radius",
        "refracting.acrefd[magic-resistance].magic_resistance",
    }
)

# 转译基底·α: the three ``Mode_*_Passive`` forms are selected by the physical /
# arts hit counters and by being blocked.  ``mass_level`` is the form's weight
# delta upstream but the engine's ``SimEnemy.weight`` is static, so it stays
# out.  ``Mode_Fuchou_Anger.atk`` is executed as the half-HP ATK layer by
# ``enemy_conditional_stats``, but the engine cannot restrict it to the Fuchou
# form, so it is not part of this supported set either.
_MODE_EXECUTED_KEYS = frozenset(
    f"Mode_{mode}_Passive.{field}"
    for mode in ("Fuchou", "Shushi", "Youling")
    for field in (
        "max_hp",
        "atk",
        "def",
        "magic_resistance",
        "move_speed",
        "base_attack_time",
    )
)

# Iberia bond slow keys executed by ``deterministic._apply_bond_slow`` on every
# member hit: ``max_stack_cnt`` caps the stacks, ``speed_duration`` refreshes
# them and ``move_speed`` is the per-stack multiplier delta.  Lethania's
# ``big_prob_*`` summons are intentionally absent: the engine has no ally
# summon probability roll, so those keys stay unsupported.
_IBERIA_SLOW_EXECUTED_KEYS = frozenset(
    {
        "act3autochess_bond_eff_iberia[enemy][speed].max_stack_cnt",
        "act3autochess_bond_eff_iberia[enemy][speed].speed_duration",
        "act3autochess_bond_eff_iberia[enemy][speed].move_speed",
    }
)

# Keys that deliberately stay partial/unsupported because the engine has no
# execution path for their state yet:
#   Passive.atk / .def / .attack_speed / .max_stack_cnt — 家族灭迹人 only
#     enables them inside the un-modelled ``清算时刻`` mode state.  Upstream
#     0.4.2 ``content/enemies/invisible.js`` maps both records to plain
#     ``kitStealth`` and marks 清算时刻 as ``n/a``; the extra stats must not be
#     applied for a whole battle.
#   Passive.sp — 扎罗's 血债账款 resource is mode-specific and not simulated
#     (0.4.2 ``content/enemies/leaders.js`` ``kitWolfLord``: "Not modelled:
#     血债账款 / 【狂暴怒嗥】").  The value is the resource's 1 SP/s regen, not
#     the lane runtime's per-attack enemy skill charge.
#   Mode_Fuchou_Anger.atk — 转译基底's 寻仇者 form grants ATK +100 % below half
#     HP; ``enemy_conditional_stats`` executes it as the record-wide low-HP ATK
#     layer, but the engine has no form-gated buff, so the arts form would
#     inherit it too → partial.
#   Mode_*_Passive.mass_level — the data value is the form's 重量等级 delta
#     (upstream ``massFlat``); ``SimEnemy.weight`` is read once from the static
#     ``stats.massLevel`` and ``_apply_enemy_mode`` does not update it, so the
#     keys stay unsupported.  The three Passive mode blocks themselves are
#     executed by ``deterministic._apply_enemy_mode``; the ``ChangeTo*`` skills
#     still have no target-form mapping in the record and stay partial.
#   SwitchMode.interval — 不眠雪山's 覆雪坐定 → 覆雪苏醒 timer (5 s without an
#     attack); the token model has one ranged form, so the key stays partial.
#   Passive.attack@atk_scale — 假想敌：鳍's empowered normal attack is
#     ``ShieldGen.damage_scale`` (1.5) upstream; 0.4.2 ``kitEel`` never reads
#     the talent key and every shipped value is the neutral 1.0.
#   traitAbility.taunt_level — 深池伙友卫队's taunt is the static
#     ``stats.tauntLevel`` (1) that 0.4.2 ``kitHolyGuard`` uses "taunt from
#     data"; the talent field is 0 everywhere and the lane runtime has no
#     enemy-taunt target priority.
#   The numbered ``0.`` / ``1.acdum*_t_1`` families — 诡核集养者's first-low-HP
#     split, 蕴核饲育者's weighted death spawn and 假想敌：管/弦's periodic
#     summon loop.  ``effects.enemy_summon_rules`` parses all three, but the
#     lane runtime has no listener, weighted death table or talent timer, so
#     the keys stay partial (see ``_TRIGGERED_SUMMON_KEYS``).

# Data aliases whose meaning is already implemented under another key.
# ``hp`` is deliberately absent: item data spells a max-HP percentage as
# ``hp``, but the item static-stat path never reads it, so aliasing it here
# would overstate coverage instead of documenting an engine gap.
_KEY_ALIASES = {
    # The enemy record spells the periodic self-damage tick with a namespace;
    # item records use the same semantics through ``equipment_effect``.
    "periodic_damage.damage": "self_damage_per_sec",
    # Lethania repeats its enemy-side battle parameters under the bond-effect
    # prefix.  The engine executes the unprefixed ``atk_base`` through
    # ``deterministic._bb_with_layers`` and ``power_bond_char_cnt`` through
    # ``effects.bond_effect``; the prefixed copies are the same fields.
    "act3autochess_bond_eff_lethania[enemy].atk_base": "atk_base",
    "act3autochess_bond_eff_lethania[enemy].power_bond_char_cnt": "power_bond_char_cnt",
}

# WP05 aura/element batch (V3_1_1) — execution map and deliberate gaps:
# * ``ep_damage_ratio``: an operator skill is supported only when
#   ``skill_from_record`` attaches this skill's own hit gauge; a plain value
#   shadowed by ``attack@ep_damage_ratio`` stays partial.  Enemy skills are
#   supported only when the parsed skill resolves an element and consumes that
#   exact ratio (Flame's zone hardcodes burn).  Operator talents/traits and
#   DoT/counter riders stay partial.
# * ``Aura.range_radius`` / ``aura.range_radius``: the radius is read by
#   ``enemy_aura_effect``.  ``enemy_9034_acblk``'s block aura executes, but
#   9030's nearby-death summon (0.4.2 ``kitAcpara``), 1288/1292's burning-reed
#   aura (0.4.2 ``kitEmber`` ignores ``aura.*``) and 10229's
#   ``AuraAttributeUp`` have no deterministic consumer, so both keys stay
#   partial at the record level.
# * ``Aura.stackStep``: 0.4.2 ``bonds/regulation.js`` divides 莱塔尼亚 bond
#   layers by it; the lane engine has no bond-layer aura.  The only shipped
#   record also has ``Aura.attack_speed_per_stack == 0``.  Unsupported.
# * ``AuraAttributeUp.range_radius``: no 0.4.2 kit for 10229 and no enemy
#   ASPD/RES aura fields.  Partial.
# * ``OrigAura.sp_recover_ratio``: 1425's chimera aura requires infection
#   terrain and an SP-recovery multiplier; neither is modeled.  Unsupported.
# * ``aura.enemy_talent_disabled``: 0.4.2 maps 1288/1292 to ``kitEmber`` and
#   never reads the key.  Unsupported.
# * ``aura.interval``: 0.4.2 Lumen S1 uses it as the HoT tick; the engine has
#   no periodic ally-heal field.  Unsupported.
# * ``ep_damage_ratio_m``: Vvana's talent rider is not modeled and every
#   shipped value is 0.  Partial (via ``effect_triage``).
# * ``ep_damage_ratio_token``: parsed into
#   ``SimSkill.element_gauge_ratio_token``, but the 酒神 token DoT has no
#   runtime consumer.  Partial (via ``effect_triage``).
#
# “裂管之音”/“断弦之音” spells its two-form element ratio as
# ``ep_damage_ratio_passion`` / ``ep_damage_ratio_depassion``.  The engine only
# executes the plain ratio (the form switch is not modelled), so the variants
# alias to the generic name for coverage and stay partial at the record level.
_EP_DAMAGE_RATIO_ALIASES = frozenset(
    {
        "ep_damage_ratio_passion",
        "ep_damage_ratio_depassion",
    }
)
_EP_DAMAGE_RATIO_PLAIN = frozenset({"ep_damage_ratio"})


def _operator_skill_ep_status(
    skill: dict[str, Any], key: str, value: float
) -> CoverageStatus | None:
    """Per-skill honesty for an operator ``ep_damage_ratio`` entry.

    ``skill_from_record`` attaches the gauge only when the description names
    this skill's own hit.  ``attack@ep_damage_ratio`` wins over the plain field,
    so a plain value that is not the consumed one (镜匠 S2's 15 % conversion)
    stays partial.
    """

    if key != "ep_damage_ratio":
        return None
    from .effects import skill_from_record

    parsed = skill_from_record(skill)
    if parsed.element_gauge_ratio <= 0:
        return "partial"
    bb = skill.get("bb")
    raw_value = bb.get(key) if isinstance(bb, dict) else None
    if isinstance(raw_value, bool) or not isinstance(raw_value, (int, float)):
        return "partial"
    if abs(float(raw_value) - parsed.element_gauge_ratio) > 1e-9:
        return "partial"
    return "supported"


def _operator_skill_runtime_status(skill: dict[str, Any], key: str) -> CoverageStatus | None:
    """Prove generic operator-skill fields through the parsed SimSkill.

    The aggregate key status must remain conservative because the same names
    occur in talents, traits, items, and bespoke kits.  For a skill record,
    however, the generic parser exposes enough state to prove consumption:
    control ``prob``, self-heal/self-damage ``hp_ratio``, and shield/tremble
    ``duration``.
    """

    if key not in {
        "prob",
        "hp_ratio",
        "attack@hp_ratio",
        "duration",
        "attack@range_radius",
        "attack@aoe_atk_scale",
        "attack@splash_atk_scale",
        "attack@projectile_move_speed",
        "attack@projectile_turn_speed",
        "projectile_life_time",
    }:
        return None
    from .effects import skill_from_record

    bb = skill.get("bb")
    if not isinstance(bb, dict):
        return None
    parsed = skill_from_record(skill)
    if key == "prob":
        controls = ("stun", "freeze", "sleep", "fear", "sluggish")
        if any(name in bb or f"attack@{name}" in bb for name in controls):
            return "supported"
        return None
    parsed_fields = {
        "attack@range_radius": "splash_radius",
        "attack@aoe_atk_scale": "splash_ratio",
        "attack@splash_atk_scale": "splash_ratio",
        "attack@projectile_move_speed": "projectile_speed",
        "attack@projectile_turn_speed": "projectile_turn_speed",
        "projectile_life_time": "projectile_life_time",
    }
    if key in parsed_fields:
        raw = bb.get(key)
        field = parsed_fields[key]
        parsed_value = float(getattr(parsed, field))
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            return "supported" if abs(parsed_value - float(raw)) <= 1e-9 else None
        return None
    if key in {"hp_ratio", "attack@hp_ratio"}:
        raw = bb.get(key)
        if not isinstance(raw, (int, float)) or isinstance(raw, bool):
            return None
        value = float(raw)
        if (parsed.self_heal_ratio > 0 or parsed.self_damage_ratio > 0) and 0 < value <= 1:
            return "supported"
        return None
    raw_duration = bb.get("duration")
    if not isinstance(raw_duration, (int, float)) or isinstance(raw_duration, bool):
        return None
    value = float(raw_duration)
    if value > 0 and (
        abs(parsed.shield_duration - value) <= 1e-9 or abs(parsed.tremble_duration - value) <= 1e-9
    ):
        return "supported"
    return None


def _enemy_skill_ep_status(
    enemy: dict[str, Any], skill: dict[str, Any], key: str
) -> CoverageStatus | None:
    """Per-skill honesty for an enemy ``ep_damage_ratio`` entry.

    The deterministic skill resolver reads the plain ``ep_damage_ratio`` and
    applies the gauge only after resolving an element; ``Flame`` zones hardcode
    burn.  Zero ratios and prefixed copies have no consumer.
    """

    if key != "ep_damage_ratio":
        return "partial"
    from .effects import enemy_skills

    skill_id = str(skill.get("skillId") or skill.get("prefabKey") or "")
    parsed = next((item for item in enemy_skills(enemy) if item.skill_id == skill_id), None)
    if parsed is None:
        return None
    bb = skill.get("bb")
    raw_value = bb.get(key) if isinstance(bb, dict) else None
    if isinstance(raw_value, bool) or not isinstance(raw_value, (int, float)):
        return "partial"
    if float(raw_value) <= 0:
        return "partial"
    if parsed.prefab_key == "Flame":
        return "supported"
    consumed = float(parsed.bb.get("ep_damage_ratio", 0.0))
    if parsed.element and abs(consumed - float(raw_value)) <= 1e-9:
        return "supported"
    return "partial"


_PREFIX_RE = re.compile(r"^\d+\.")


@dataclass(frozen=True)
class KeyCount:
    key: str
    count: int
    status: CoverageStatus


def _numeric_entries(bb: Any) -> list[tuple[str, float]]:
    if not isinstance(bb, dict):
        return []
    result: list[tuple[str, float]] = []
    for key, value in bb.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        result.append((str(key), float(value)))
    return result


def _key_names(key: str) -> tuple[str, ...]:
    """Names to try for one blackboard key.

    The generic skill parser reads a stat as plain → ``attack@`` → ``skill@``.
    Coverage follows the same aliases so ``attack@atk`` is not reported as a
    different, unsupported stat from ``atk``.  A small alias table covers data
    spellings whose meaning is implemented under another key (the periodic
    self-damage tick); ``hp`` is intentionally not aliased because the item
    static path does not execute it.

    Numeric instance prefixes (``1.`` / ``2.`` / ``3.`` / ``0.``) are stripped
    in addition to the last-segment tail so both ``1.ep_damage_ratio`` and
    ``ep_damage_ratio`` resolve to the same executed field.
    """

    final = key.rsplit(".", 1)[-1]
    names: list[str] = []
    alias = _KEY_ALIASES.get(key)
    if alias is not None:
        names.append(alias)
    if final in _EP_DAMAGE_RATIO_ALIASES:
        names.append("ep_damage_ratio")
    names.append(final)
    if "@" in final:
        names.append(final.rsplit("@", 1)[-1])
    prefix = _PREFIX_RE.match(key)
    if prefix is not None:
        names.append(key[prefix.end() :])
        stripped = key[prefix.end() :]
        if stripped in _EP_DAMAGE_RATIO_ALIASES:
            names.append("ep_damage_ratio")
    return tuple(dict.fromkeys(names))


def _classify_operator(key: str) -> CoverageStatus:
    names = (*_key_names(key), key)
    if any(name in SUPPORTED_OPERATOR_KEYS for name in names):
        return "supported"
    if any(name in PARTIAL_OPERATOR_KEYS for name in names):
        return "partial"
    return "unsupported"


def _classify_enemy(key: str) -> CoverageStatus:
    # Include the full key so namespaced fields can be registered explicitly
    # (``boom.cold``) instead of only matching their generic tail.
    names = (*_key_names(key), key)
    # An exact namespaced key in ``_ENEMY_GATED_EXECUTED`` is executed by the
    # engine even when its generic tail is only a ``PARTIAL_ENEMY_KEYS`` name
    # (``Passive.interval``) or is absent (``Passive.attack@batch_max_target``).
    if key in _ENEMY_GATED_EXECUTED:
        return "supported"
    lower_key = key.lower()
    gated = any(lower_key.startswith(prefix.lower()) for prefix in _ENEMY_GATED_PREFIXES)
    if any(name in SUPPORTED_ENEMY_KEYS for name in names):
        # A supported tail inside a gated namespace is only a flat reading of a
        # conditional stat; keep the key honest instead of inheriting support.
        return "partial" if gated else "supported"
    if any(name in PARTIAL_ENEMY_KEYS for name in names):
        return "partial"
    return "unsupported"


def _enemy_runtime_override(
    enemy: dict[str, Any], key: str, *, skill: dict[str, Any] | None = None
) -> CoverageStatus | None:
    """Promote a gated key only when this record carries its state data.

    The key-only classifier must stay conservative (synthetic fixtures and an
    isolated key do not prove the trigger layer exists).  Real records are
    promoted only when the parser that backs the key actually returns a state
    for this enemy:

    * ``stone.*`` needs ``stone.duration``;
    * the ``enhance.*`` rebirth form needs a rebirth record, the second form
      needs ``enhance.max_stack_cnt``;
    * ``triggerrage.*`` needs the complete atk/ASPD/move family;
    * the refracting family needs the matching RES / max-HP / arts-debuff /
      death-gift keys and, for RES, a full record with base stats.
    """

    from .effects import (
        _enemy_attack_config,
        _enemy_summon_config,
        _prefixed_cd_field,
        enemy_aura_effect,
        enemy_charge_effect,
        enemy_conditional_stats,
        enemy_enhance_effect,
        enemy_mode_effect,
        enemy_normal_element,
        enemy_normal_target_caps,
        enemy_rebirth_effect,
        enemy_skills,
        enemy_stone_effect,
        enemy_triggerrage_effect,
    )

    names = _key_names(key)

    if key in {"Summon.duration", "Summon.attack_speed"}:
        raw_talents = enemy.get("talents") or {}
        raw_bb = raw_talents.get("bb") if isinstance(raw_talents, dict) else {}
        if _enemy_summon_config(raw_bb).get(
            "taken_debuff_duration" if key.endswith("duration") else "taken_attack_speed_debuff"
        ):
            return "supported"
        return None

    if key.startswith("Attack.attack@") or key == "Summon.attack@hit_times":
        raw_talents = enemy.get("talents") or {}
        raw_bb = raw_talents.get("bb") if isinstance(raw_talents, dict) else {}
        config = _enemy_attack_config(raw_bb)
        expected = {
            "Attack.attack@times": "normal_attack_volley_times",
            "Attack.attack@hit_interval": "normal_attack_volley_interval",
            "Attack.attack@chain.max_target": "normal_attack_chain_targets",
            "Attack.attack@chain.atk_scale": "normal_attack_chain_scale",
            "Attack.attack@freeze": "normal_attack_cold",
            "Attack.attack@projectile_range": "normal_attack_chain_radius",
            "Attack.attack@projectile_delay_time": "normal_attack_shell_delay",
            "Attack.attack@projectile_radius": "normal_attack_shell_radius",
            "Attack.attack@offset_bound": "normal_attack_shell_offset_bound",
            "Summon.attack@hit_times": "normal_attack_chain_jumps",
        }
        field = expected.get(key)
        if field is not None and field in config:
            return "supported"
        return None

    if skill is not None:
        skill_bb = skill.get("bb")
        if isinstance(skill_bb, dict) and key in {
            "damage",
            "delay",
            "duration",
            "hp_ratio",
            "prob",
            "interval",
        }:
            # enemy_skills() copies these generic fields directly into
            # SimEnemySkill and deterministic consumes them for damage,
            # cast wind-up, and active-skill lifetime.  Keep the promotion
            # source-specific: operator/item records use these names for
            # unrelated mechanics.
            prefab = str(skill.get("prefabKey") or "")
            direct = key in {"damage", "delay", "duration"}
            heal = key == "hp_ratio" and prefab != "FearCage"
            control = key == "prob" and any(
                name in skill_bb for name in ("stun", "freeze", "sleep", "fear", "sluggish")
            )
            zone = key == "interval" and prefab == "AcidRain"
            if key in skill_bb and (direct or heal or control or zone):
                return "supported"
        if key.endswith("[cd].cooldown") or key.endswith("[cd].duration"):
            field = "cooldown" if key.endswith("[cd].cooldown") else "duration"
            prefixed = _prefixed_cd_field(skill_bb if isinstance(skill_bb, dict) else {}, field)
            if prefixed is not None:
                return "supported"
        if key == "hit_interval" and str(skill.get("prefabKey") or "") == "Flame":
            return "supported"

    # WP14-b01 numbered summon families: parsed by ``enemy_summon_rules`` but
    # not executable without a talent trigger/timer.  Keep them partial even
    # if the generic tail or ``effect_triage`` changes later.
    if key in _TRIGGERED_SUMMON_KEYS:
        from .effects import enemy_summon_rules

        if enemy_summon_rules(enemy) is not None:
            return "partial"
        return None

    # WP14-b02 numbered ``1.*`` generic long tail: the status depends on the
    # parser backing each record (see ``_GENERIC_LONG_TAIL_KEYS``).
    if key in _GENERIC_LONG_TAIL_KEYS:
        return _generic_long_tail_status(enemy, key)

    # WP14-b03 numbered ``2.*`` second-talent family (see
    # ``_SECOND_TALENT_KEYS``).
    if key in _SECOND_TALENT_KEYS:
        return _second_talent_status(enemy, key)

    # WP14-b04 numbered third/fourth rows and named equipment/armor/web keys
    # (see ``_LONG_TAIL_B04_KEYS``).
    if key in _LONG_TAIL_B04_KEYS:
        return _long_tail_b04_status(enemy, key)

    # ``Aura.range_radius`` / ``aura.range_radius`` is only meaningful when
    # ``enemy_aura_effect`` builds a runtime aura from the same record.  9034's
    # block aura qualifies; 9030's nearby-death summon and 1288/1292's
    # burning-reed aura have no deterministic consumer and stay partial.
    if key in {"Aura.range_radius", "aura.range_radius"}:
        return "supported" if enemy_aura_effect(enemy) is not None else None

    # Element-ratio family: the deterministic resolver reads these only after
    # it has identified an element for this record.  Chinese-only ability text
    # is now parsed too, so a resolvable element promotes the family; without
    # one it stays partial (the ratio is ignored).  The passion/depassion form
    # switch is not modelled and never promotes.  Skill rows are judged one by
    # one so a zero ratio or an unresolved skill does not inherit a sibling's
    # element.
    if any(name in _EP_DAMAGE_RATIO_ALIASES for name in names):
        return "partial"
    if any(name in _EP_DAMAGE_RATIO_PLAIN for name in names):
        if skill is not None:
            return _enemy_skill_ep_status(enemy, skill, key)
        has_element = bool(enemy_normal_element(enemy)[0]) or any(
            item.element for item in enemy_skills(enemy)
        )
        return "supported" if has_element else "partial"

    # “萨米的意志”: the HP threshold + DR pair is parsed by
    # ``enemy_conditional_stats``; the extra normal-attack target is wired
    # through ``enemy_normal_target_caps``.
    if key.lower().startswith("madness."):
        conditional = enemy_conditional_stats(enemy)
        if key == "Madness.damage_resistance":
            return "supported" if float(conditional.get("low_hp_dr_value", 0.0) or 0) > 0 else None
        if key == "Madness.enemy_smdeer_mad[attack].max_cnt":
            targets, _ = enemy_normal_target_caps(enemy)
            return "supported" if targets > 1 else None
        return None

    # Bare ``atkup.atk`` only executes when ``enemy_conditional_stats`` can
    # resolve an HP gate.  Stacking kits (``atkup.attack_speed`` +
    # ``atkup.max_stack_cnt`` without ``atkup.hp_ratio``) keep it partial.
    if key == "atkup.atk":
        conditional = enemy_conditional_stats(enemy)
        return "supported" if float(conditional.get("low_hp_atk_pct", 0.0) or 0) > 0 else None

    # 转译基底·α: the 4th physical / arts hit flips the form
    # (``deterministic._record_enemy_mode_hit``).  The counter is only executed
    # together with its matching ``Mode_*_Passive`` block, so a lone synthetic
    # key does not promote.
    if key in {"Passive.phy_max_count", "Passive.magic_max_count"}:
        modes = enemy_mode_effect(enemy)
        if modes is None:
            return None
        if key == "Passive.phy_max_count" and modes.physical is not None and modes.phys_hits > 0:
            return "supported"
        if key == "Passive.magic_max_count" and modes.arts is not None and modes.magic_hits > 0:
            return "supported"
        return None

    # 假想敌：鳍: ``Passive.attack@projectile_range`` is the chained projectile
    # jump radius parsed by ``enemy_charge_effect`` (upstream 0.4.2 ``kitEel``);
    # without the ``Charge`` chain targets the radius has no consumer.
    if key == "Passive.attack@projectile_range":
        charge = enemy_charge_effect(enemy)
        if (
            charge is not None
            and charge.chain_radius > 0
            and (charge.chain_targets > 0 or charge.targets_per_stack > 0)
        ):
            return "supported"
        return None

    talents = enemy.get("talents") or {}
    if not isinstance(talents, dict):
        return None
    bb = talents.get("bb")
    if not isinstance(bb, dict):
        return None
    lower_keys = {str(name).lower() for name in bb}

    if key in _MODE_EXECUTED_KEYS:
        # The record must carry the mode block; a bare synthetic key does not
        # prove the state machine exists.
        return "supported" if enemy_mode_effect(enemy) is not None else None

    if key in _STONE_EXECUTED_KEYS:
        return "supported" if enemy_stone_effect(enemy) is not None else None

    if key in _ENHANCE_REBIRTH_EXECUTED_KEYS or key in _ENHANCE_DEATH_STACK_EXECUTED_KEYS:
        if (
            key in _ENHANCE_REBIRTH_EXECUTED_KEYS
            and enemy_enhance_effect(enemy) is not None
            and enemy_rebirth_effect(enemy) is not None
        ):
            return "supported"
        if key in _ENHANCE_DEATH_STACK_EXECUTED_KEYS:
            conditional = enemy_conditional_stats(enemy)
            if int(conditional.get("enhance_death_max_stacks", 0) or 0) > 0:
                return "supported"
        return None

    if key in _TRIGGER_RAGE_EXECUTED_KEYS:
        complete = {"triggerrage.atk", "triggerrage.attack_speed", "triggerrage.move_speed"}
        if complete <= lower_keys and enemy_triggerrage_effect(enemy) is not None:
            return "supported"
        return None

    if key in _REFRACTION_EXECUTED_KEYS:
        # A state-machine RES/HP layer is only meaningful on a full record
        # (synthetic coverage fixtures carry no base stats).
        if not isinstance(enemy.get("stats"), dict) or not enemy.get("stats"):
            return None
        conditional = enemy_conditional_stats(enemy)
        if (
            key.lower() == "refracting.magic_resistance"
            and float(conditional.get("refraction_res", 0.0) or 0.0) > 0
        ):
            return "supported"
        if (
            key.lower() == "refracting.max_hp"
            and float(conditional.get("refraction_hp_ratio", 0.0) or 0.0) > 0
        ):
            return "supported"
        return None

    if key in _REFRACTING_OTHER_EXECUTED_KEYS:
        conditional = enemy_conditional_stats(enemy)
        if (
            key in {"refracting.attack_speed", "refracting.duration"}
            and float(conditional.get("refracting_aspd_debuff", 0.0) or 0.0) > 0
        ):
            return "supported"
        if (
            key
            in {
                "refracting.range_radius",
                "refracting.acrefd[magic-resistance].magic_resistance",
            }
            and float(conditional.get("death_res_bonus", 0.0) or 0.0) > 0
        ):
            return "supported"
        return None

    return None


def _item_key_status(buff: dict[str, Any], key: str) -> CoverageStatus | None:
    """Item-specific corrections applied before the generic classifier."""

    strings = buff.get("bbStr")
    if isinstance(strings, dict) and strings.get("key") == "periodic_damage" and key == "damage":
        # ``effects.equipment_effect`` renames this to self_damage_per_sec.
        return "supported"
    if key in SUPPORTED_EQUIPMENT_KEYS:
        return "supported"
    if key in {"atk_speed_layer_max", "max_layer"}:
        # ``meta.items.EquipmentSystem`` reads and caps the layer count; the
        # deterministic battle engine still applies the resulting stats.
        return "partial"
    if key == "cold" and "prob" in (buff.get("bb") or {}):
        # 谢拉格不融冰: prob + cold is applied by the equipment on-hit path.
        return "supported"
    return None


def _band_key_status(buff_key: str, key: str, bb: dict[str, float]) -> CoverageStatus | None:
    """Band-specific corrections for fields that are pure duplicates.

    The only bare ``value`` entries in band data repeat a named field in the
    same buff (``count`` in band_sargon, ``respawn_time`` in band_emperor).
    The engine reads the named field, never the duplicate, so this specific
    occurrence is not applicable rather than a missing mechanic.
    """

    if (
        buff_key not in SUPPORTED_BAND_BUFF_KEYS
        and key == "value"
        and ("count" in bb or "respawn_time" in bb)
    ):
        return "not_applicable"
    if buff_key == "skill_gain_gold_cd_by_gold" and key in {"mingold", "maxgold"}:
        # ``BandHooks.command_gold`` rolls the payout interval; match-level
        # command wiring still has to call it.
        return "partial"
    return None


def _combine_status(counter: Counter[CoverageStatus]) -> CoverageStatus:
    """Aggregate per-source statuses: mixed support is partial, never supported."""

    if counter["supported"] and not counter["partial"] and not counter["unsupported"]:
        return "supported"
    if counter["supported"] or counter["partial"]:
        return "partial"
    if counter["not_applicable"]:
        return "not_applicable"
    return "unsupported"


def effect_coverage(data_dir: str | Path | None = None) -> dict[str, Any]:
    """Scan the real data and return a deterministic coverage report."""

    data = load_stronghold_data(data_dir)
    counts: Counter[str] = Counter()
    origins: dict[str, set[str]] = defaultdict(set)
    statuses: dict[str, Counter[CoverageStatus]] = defaultdict(Counter)
    source_entry_status: dict[str, Counter[CoverageStatus]] = defaultdict(Counter)

    def add(
        source: str,
        key: str,
        value: float,
        classifier,
        status: CoverageStatus | None = None,
    ) -> None:
        counts[key] += 1
        origins[key].add(source)
        resolved = status or classifier(key)
        statuses[key][resolved] += 1
        source_entry_status[source][resolved] += 1

    for chess in data.chess.values():
        if not isinstance(chess, dict):
            continue
        for skill in chess.get("skills") or []:
            if not isinstance(skill, dict):
                continue
            for key, value in _numeric_entries(skill.get("bb")):
                add(
                    "chess.skill",
                    key,
                    value,
                    _classify_operator,
                    _operator_skill_runtime_status(skill, key)
                    or _operator_skill_ep_status(skill, key, value),
                )
        for talent in chess.get("talents") or []:
            for key, value in _numeric_entries(talent.get("bb")):
                if key in {
                    "cost",
                    "runtime_cost",
                    "extra_cost",
                    "withdraw_cost_recover_ratio",
                }:
                    add("chess.talent", key, value, _classify_operator, "supported")
                elif key == "ep_damage_ratio":
                    # Operator talent element riders (酒神/塔露拉/盟约辅助/黑键)
                    # are not read by the operator runtime.
                    add("chess.talent", key, value, _classify_operator, "partial")
                else:
                    add("chess.talent", key, value, _classify_operator)
        trait = chess.get("trait") or {}
        for key, value in _numeric_entries(trait.get("bb")):
            if key in {
                "cost",
                "runtime_cost",
                "extra_cost",
                "withdraw_cost_recover_ratio",
            }:
                add("chess.trait", key, value, _classify_operator, "supported")
            elif key == "ep_damage_ratio":
                # Vvana's module rider only applies while the target is in a
                # burn burst; the condition is not modeled.
                add("chess.trait", key, value, _classify_operator, "partial")
            else:
                add("chess.trait", key, value, _classify_operator)

    for item in data.items.values():
        if not isinstance(item, dict):
            continue
        for buff in item.get("buffs") or []:
            if not isinstance(buff, dict):
                continue
            item_implemented = str(buff.get("key") or "") in SUPPORTED_ITEM_BUFF_KEYS
            for key, value in _numeric_entries(buff.get("bb")):
                generic = _classify_operator(key)
                status: CoverageStatus | None = _item_key_status(buff, key)
                if status is None:
                    if item_implemented or generic == "supported":
                        status = "supported"
                    elif generic == "partial":
                        status = "partial"
                add("item", key, value, _classify_operator, status)

    for bond in data.bonds.values():
        if not isinstance(bond, dict):
            continue
        implemented: set[str] = set()
        for buff in bond.get("buffs") or []:
            if isinstance(buff, dict) and str(buff.get("key") or "") in SUPPORTED_BOND_BUFF_KEYS:
                implemented.update(key for key, _ in _numeric_entries(buff.get("bb")))
        for key, value in _numeric_entries(bond.get("bb")):
            # Resolve data aliases before the bond-specific branches so a
            # prefixed duplicate inherits the support of the executed key.
            lookup_key = _KEY_ALIASES.get(key, key)
            if key in _IBERIA_SLOW_EXECUTED_KEYS or (
                lookup_key in implemented and lookup_key not in UNUSED_BOND_KEYS
            ):
                status: CoverageStatus | None = "supported"
            elif lookup_key.startswith("bond_eff_kjerag[storm].") or lookup_key == (
                "ex_bond_char_cnt"
            ):
                # ``meta.bond_hooks`` projects the storm parameters and the
                # extra member gate; the deterministic battle has no tick
                # scheduler/cold→freeze chain and no combat consumer for ex yet.
                status = "partial"
            elif (
                lookup_key
                in {
                    "atk_normal_equip",
                    "atk_golden_equip",
                    "power_atk",
                    "power_char_cnt",
                    "power_sp",
                    "power_attack_speed",
                    "power_def_penetrate",
                    "power_magic_resist_penetrate",
                    "normal_sp",
                    "atk_base",
                    "hp_base",
                    "temp_bond_stack_cnt",
                    "temp_bond_stack_cnt[power]",
                }
                or lookup_key.startswith("BondBuff.")
                or lookup_key.startswith("act3autochess_bond_eff_sargon_power[")
            ):
                status = "supported"
            elif lookup_key in {
                "power_bond_char_cnt",
                "power_bond_stack_cnt",
                "layer",
            }:
                # Threshold/layer inputs: the engine reads them to gate tier/layer
                # effects.  The downstream effect keys stay tracked separately.
                status = "supported"
            elif lookup_key in SUPPORTED_BOND_LAYER_KEYS:
                # Consumed by ursus_bond_spec / doc_bond_spec / _bb_with_layers.
                status = "supported"
            else:
                generic = _classify_operator(key)
                status = generic if generic != "unsupported" else None
            add("bond", key, value, _classify_operator, status)

    for band in data.bands.values():
        if not isinstance(band, dict):
            continue
        for buff in band.get("buffs") or []:
            if not isinstance(buff, dict):
                continue
            buff_key = str(buff.get("key") or "")
            bb = dict(_numeric_entries(buff.get("bb")))
            band_implemented = buff_key in SUPPORTED_BAND_BUFF_KEYS
            for key, value in bb.items():
                status: CoverageStatus | None = (
                    "supported" if band_implemented else _band_key_status(buff_key, key, bb)
                )
                add("band", key, value, _classify_operator, status)

    for enemy in data.enemies.values():
        if not isinstance(enemy, dict):
            continue
        talents = enemy.get("talents") or {}
        for key, value in _numeric_entries(talents.get("bb")):
            is_aura_buff = key in {
                "Aura.block_cnt",
                "Aura.max_damage_block_cnt",
                "Aura.base_attack_speed",
                "Aura.attack_speed_per_stack",
                "aura.atk",
                "aura.max_valid_stack_cnt",
            } or (key.startswith("aura.") and key.endswith(("].atk", "].max_valid_stack_cnt")))
            is_death_buff = key.startswith(("DeadSpawn.", "PollutedDie.")) or key in {
                "BlockMcreep.block_mcreep_cnt",
                "buff_to_blocker.block_cnt",
                "buff_to_blocker.max_valid_stack_cnt",
                "confinement.times",
                "confinement.attack_speed",
                "confinement.def",
                "confinement.max_stack_cnt",
                "confinement.max_valid_stack_cnt",
                "liberty.atk",
                "liberty.magic_resistance",
                "liberty.hp_recovery_per_sec",
                "liberty.def_penetrate",
                "Revive[Trigger].prop_max_hp",
                "Revive[Trigger].interval",
                "Reborn.hp_ratio",
                "Reborn.duration",
                "Reborn.invincible",
                "reborn.duration",
                "reborn.invincible",
                "M0Shield.init_shield_hp_ratio",
                "Shield.block_damage_cnt",
                "Shield.max_block_damage_cnt",
                "shield.dynamic",
                "duspfr_flame[cd].cooldown",
                "duspfr_flame[cd].duration",
                "enemy_cnvsax[cd].cooldown",
                "enemy_cnvsax[cd].duration",
                "hit_interval",
                "SkillTrigger.interval",
                "SkillTrigger.max_stack_cnt",
                "Charge.max_stack_cnt",
                "Charge.atk",
                "Charge.attack@chain.atk_scale",
                "Charge.attack@chain.max_target",
                "Charge.attack@selector.stack_per_extra",
                "Charge.attack@selector.extra_per_stack",
                "ProjectileBoomRange.attack@projectile_range",
                "ProjectileBoomRange.attack@projectile_life_time",
                "ProjectileBoomRange.attack@value",
                "Boom.heal_scale",
                "Boom.projectile_range",
                "Boom.attack@cooldown",
                "Boom.attack@attack_cd",
                "deathrattle.delay",
                "deathrattle.cnt",
                "deathrattle.offset_bound",
                "Attack.delay",
                # ``_enemy_attack_config`` maps this normal-attack family to
                # volley, chain, freeze, and delayed-projectile state consumed
                # by the enemy state builder.  These are P0 because they
                # directly change hit count, target count, timing, or damage.
                "Attack.attack@times",
                "Attack.attack@hit_interval",
                "Attack.attack@chain.max_target",
                "Attack.attack@chain.atk_scale",
                "Attack.attack@freeze",
                "Attack.attack@projectile_range",
                "Attack.attack@projectile_delay_time",
                "Attack.attack@projectile_radius",
                "Summon.attack@hit_times",
                # ``enemy_death_effects`` reads this count when the talent
                # carries a Summon enemy_key and schedules the replacement
                # tokens.  It affects lane population and leak results.
                "Summon.cnt",
                "DeadBoom.attack_speed",
                "DeadBoom.attack_speed_add",
                "DeadBoom.duration",
            }
            # ``DeadBoom.interval`` is the period of the extra ASPD-cut layer
            # driven by ``DeadBoom.attack_speed_add``.  ``enemy_death_effects``
            # folds that addend once into the initial blast layer, but the
            # periodic re-application and the independent per-layer lifetimes
            # (PRTS: "可叠加，每层持续时间和效果独立计算") are not modeled.
            # Every shipped record sets the addend to 0, so the tick itself is
            # inert, but the key stays partial via the generic ``interval``
            # tail until the engine can schedule and stack the extra layer.
            override = _enemy_runtime_override(enemy, key)
            if override is not None:
                add("enemy.talent", key, value, _classify_enemy, override)
            elif is_aura_buff or is_death_buff:
                add("enemy.talent", key, value, _classify_enemy, "supported")
            elif key.startswith(("deathrattle.", "Attack.")) or key.startswith("DeadBoom."):
                add("enemy.talent", key, value, _classify_enemy, "partial")
            elif key.startswith("BondBuff."):
                add("enemy.talent", key, value, _classify_enemy, "supported")
            else:
                add("enemy.talent", key, value, _classify_enemy)
        for skill in enemy.get("skills") or []:
            if not isinstance(skill, dict):
                continue
            for key, value in _numeric_entries(skill.get("bb")):
                override = _enemy_runtime_override(enemy, key, skill=skill)
                add("enemy.skill", key, value, _classify_enemy, override)

    rows: list[KeyCount] = []
    for key, count in counts.items():
        status = _combine_status(statuses[key])
        triaged = effect_triage(key)
        if triaged is not None and (status == "unsupported" or triaged == "not_applicable"):
            status = triaged
        rows.append(KeyCount(key=key, count=count, status=status))
    rows.sort(key=lambda row: (-row.count, row.key))

    status_count = Counter(row.status for row in rows)
    entry_count: Counter[str] = Counter()
    for row in rows:
        entry_count[row.status] += row.count
    source_summary: dict[str, dict[str, int]] = {}
    for source in sorted({source for values in origins.values() for source in values}):
        source_keys = [key for key, values in origins.items() if source in values]
        source_summary[source] = {
            "keys": len(source_keys),
            "entries": sum(counts[key] for key in source_keys),
        }

    return {
        "sources": source_summary,
        "summary": {
            "keys": len(rows),
            "entries": sum(counts.values()),
            "supported_keys": status_count["supported"],
            "partial_keys": status_count["partial"],
            "unsupported_keys": status_count["unsupported"],
            "not_applicable_keys": status_count["not_applicable"],
            "supported_entries": entry_count["supported"],
            "partial_entries": entry_count["partial"],
            "unsupported_entries": entry_count["unsupported"],
            "not_applicable_entries": entry_count["not_applicable"],
            # Key-level aggregation intentionally remains conservative: a key
            # is partial when one source is supported and another is not.  This
            # source-level view measures real implementation throughput without
            # hiding those mixed semantics.
            "source_supported_entries": sum(
                values["supported"] for values in source_entry_status.values()
            ),
            "source_partial_entries": sum(
                values["partial"] for values in source_entry_status.values()
            ),
            "source_unsupported_entries": sum(
                values["unsupported"] for values in source_entry_status.values()
            ),
            "source_not_applicable_entries": sum(
                values["not_applicable"] for values in source_entry_status.values()
            ),
        },
        "keys": [
            {
                "key": row.key,
                "count": row.count,
                "status": row.status,
                "sources": sorted(origins[row.key]),
            }
            for row in rows
        ],
    }


def coverage_markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines = [
        "# Python 引擎效果覆盖",
        "",
        f"- 不同 blackboard 键：{summary['keys']}",
        f"- 数值条目：{summary['entries']}",
        f"- supported：{summary['supported_keys']} 键 / {summary['supported_entries']} 条",
        f"- partial：{summary['partial_keys']} 键 / {summary['partial_entries']} 条",
        f"- unsupported：{summary['unsupported_keys']} 键 / {summary['unsupported_entries']} 条",
        f"- 来源级实际执行：{summary['source_supported_entries']} 条 supported / "
        f"{summary['source_partial_entries']} 条 partial / "
        f"{summary['source_unsupported_entries']} 条 unsupported",
        f"- not_applicable：{summary['not_applicable_keys']} 键 / "
        f"{summary['not_applicable_entries']} 条",
        "",
        "## 来源",
        "",
        "| 来源 | 键数 | 条目数 |",
        "|---|---:|---:|",
    ]
    for source, values in report["sources"].items():
        lines.append(f"| `{source}` | {values['keys']} | {values['entries']} |")
    lines.extend(
        [
            "",
            "## 键明细",
            "",
            "| 键 | 条目 | 状态 | 来源 |",
            "|---|---:|---|---|",
        ]
    )
    for row in report["keys"]:
        lines.append(
            f"| `{row['key']}` | {row['count']} | {row['status']} | {', '.join(row['sources'])} |"
        )
    return "\n".join(lines) + "\n"
