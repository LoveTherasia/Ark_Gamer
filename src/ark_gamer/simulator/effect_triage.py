"""Explicit damage/element triage for blackboard keys that are not generic.

The coverage report distinguishes four states:

- ``supported``: a generic engine path executes the key;
- ``partial``: a character/enemy kit or the base attack profile executes a
  documented approximation, but the exact conditional is not modeled;
- ``not_applicable``: display/UI-only data with no combat effect.

Keeping the list explicit prevents new damage/element keys from being
silently absorbed into ``partial``.  Remove a key from ``partial`` when it
gains a real engine path and the normal classifier will report it as
supported.
"""

from __future__ import annotations

from typing import Literal

CoverageStatus = Literal["supported", "partial", "unsupported", "not_applicable"]

_NOT_APPLICABLE = frozenset(
    {
        "block_cnt_display",
        "cost_scale_display",
        "damage_reduce_scale_display",
        "damage_scale_display",
        # Internal anchor/selector on dynamic item abilities; the actual
        # behavior is the named handler.
        "at_root",
        # Bond data comment: "probk has no known meaning".  It is duplicated by
        # baseprob/prob and must never be reported as an executed probability.
        "probk",
        # Band scope filter (apply the sibling buff only to golden autochess
        # units); it carries no numeric combat effect of its own.
        "filter_autochess_golden",
        # Pure storage slots; the actual behavior is driven by
        # SkillTrigger + ForeverEnhance / the named handler.
        "AttributeStorage.atk",
        "AttributeStorage.move_speed",
        # Fountain targets do not exist in any device table; the death heal is
        # covered by Boom.*, not FillWater.*.
        "FillWater.dynamic",
        "FillWater.projectile_range",
        # Pure presentation / audio / range-display flags.  The engine reads the
        # named combat field elsewhere; these numbers only feed the client.
        "audio_trigger_cnt",
        "talent_override_rangeid_flag",
        "fake.b",
        "fake_cost",
        "fake_interval",
        # A zero-valued empty namespace left in enemy_1437 data; it does not
        # name any field and cannot carry an effect.
        "0.",
        # No neutral miner/creep units exist in the lane simulator; these
        # fields only feed that absent subsystem. block_mcreep_cnt itself is
        # implemented as the enemy's block weight.
        "BlockMcreep.range_radius",
        "BlockMcreep.range_radius_add",
        # WP11 display/animation/trigger-helper fields.  Each key is listed
        # individually; ``trigger``/``show``/``fx`` prefixes are not blanket
        # not-applicable because sibling keys in the same records are real
        # mechanics (see the note below the set).
        # The enemy ``Show`` prefab's presentation cadence, not a combat tick.
        "ShowTrigger.interval",
        # Client VFX anchor positions bound to the skill animation.
        "pianst_s_2_fxbound_1",
        "pianst_s_2_fxbound_2",
        # Client readout of the AoE target cap; combat uses the sibling
        # ``max_target`` value.
        "show_max_target",
    }
)

# WP11 review note: the remaining keys from that work package are real
# mechanics and intentionally stay unsupported/partial -- ``skill_max_trigger_time``,
# ``max_trigger_cnt``, ``attack_trigger_cnt``, ``interval_projectile_trigger``,
# ``mlyss_s_3[token_melee_trigger].interval``, ``trigger_damage_count``,
# ``Rush.*[trigger].interval/trig_cnt``, ``RopeTriggerAbility.*`` and the
# spawn-stat keys ``born_hp_ratio`` / ``atk_when_born`` /
# ``base_max_atk_when_born`` / ``max_atk_when_born_per_stack``.  Never promote
# them to not-applicable through a prefix rule.

_PARTIAL = frozenset(
    {
        # Conditional enemy spawn parameters under the ``0.`` namespace
        # (enemy_1436/1437 death-spawn rolls); the trigger layer is not modeled.
        "0.cnt",
        "0.offset_bound",
        "0.prob1",
        "0.prob2",
        "1.block_damage_max_times",
        "1.damage_atk_scale",
        "1.scale_attribute",
        "Bleeding.attack@bleeding_damage",
        "ColdShield.max_stack_cnt",
        "CollideChar.atk_scale_collide",
        "DamageOrBullet.attack@minus_bullet",
        "DamageUp.add_on",
        "DamageUp.scale_ratio",
        "DmgUp.sheltr_atk_scale",
        "Empty.attack@chuang_atk_scale",
        "FirstAttack.attack@first_atk_scale",
        "Init.damage_threshold",
        "Overload.block_volume",
        "Passive.fixed_value_damage",
        "SelfFear.speed_duration",
        "Shield.block_damage_cnt",
        "Shield.max_block_damage_cnt",
        "atk_1",
        "atk_2",
        "atk_3",
        "atk_add",
        "atk_addition",
        "atk_buff_cnt",
        "atk_ladder",
        "atk_per_cnt",
        "atk_per_hammer",
        "atk_per_interval",
        "atk_scale_base",
        "atk_scale_per_interval",
        "atk_scale_per_stack",
        "atk_scale_pure",
        "atk_scale_s2_extra",
        "atk_step",
        "atkboostCore.attack@stun_duration",
        "atkboostCore.max_stack_count",
        "atkup.max_stack_cnt",
        "attack@aoe_atk_scale",
        "attack@atk_scale_base",
        "attack@atk_scale_delta",
        "attack@atk_scale_ex",
        "attack@atk_scale_twice",
        "attack@atk_share",
        "attack@base_atk_scale",
        "attack@bounce_atk_scale",
        "attack@buffed_attack_atk_scale",
        "attack@cut_scale",
        "attack@damage",
        "attack@def_dec_duration",
        "attack@def_scale",
        "attack@demetr_s3[bonus].prob_atk_scale",
        "attack@ex_atk_scale",
        "attack@fin_atk_scale",
        "attack@heal_continuously_scale",
        "attack@heal_scale_2",
        "attack@kill_atk_scale",
        "attack@kill_damage",
        "attack@magic_atk_scale",
        "attack@magic_resistance_scale",
        "attack@main_atk_scale",
        "attack@max_atk_scale",
        "attack@max_hp_scale",
        "attack@min_atk_scale",
        "attack@physical_atk_scale",
        "attack@poison_damage",
        "attack@proj_atk_scale_1",
        "attack@proj_atk_scale_2",
        "attack@s2_atk_scale",
        "attack@scale",
        "attack@silence_duration",
        "attack@slow_down",
        "attack@slow_down_max",
        "attack@slow_down_time",
        "attack@splash_atk_scale",
        "attack@split_atk_scale",
        "attack@steal_atk_speed",
        "attack@steal_atk_speed_max",
        "attack@stun_main",
        "attack@t2_atk",
        "attack@t2_magic_atk_scale",
        "base_damage_value",
        "base_ex_damage_scale",
        "base_force_level",
        "bird_atk_scale",
        "blkkgt_s_2[blocked].trig_cnt",
        "blkkgt_s_2[not_blocked].trig_cnt",
        "block_free_time",
        "blockee_atk_scale",
        "bonus_atk_dec_per_sec",
        "bonus_init_atk",
        "buff_to_blocker.block_cnt",
        "buff_to_blocker.max_valid_stack_cnt",
        "c2e_freeze",
        "check_block.hit",
        "combat_atk_scale",
        "d_atk_scale",
        "damage[normal]",
        "damage[ranged]",
        "damage_per_second",
        "damage_remaining_scale",
        "damage_res_base",
        "damage_res_per_stack",
        "damage_resistance_normal",
        "damage_resistance_pm",
        "damage_resistance_scale",
        "damage_resistance_seamonster",
        "damage_scale_cold",
        "damage_scale_extra",
        "damage_scale_freeze",
        "damage_scale_m",
        "damage_scale_minus",
        "damage_scale_normal",
        "damage_seamonster",
        "damage_value",
        "damage_value_base",
        "damage_value_per_stack",
        "def_reduce.change1_stack_cnt",
        "def_reduce.change2_stack_cnt",
        "def_reduce.max_stack_cnt",
        "def_per_interval",
        "default_atk_scale",
        "delta_atk_scale",
        "dot_damage",
        "dot_scale",
        "double_damage",
        "e_atk",
        "e_atk_scale_end",
        "e_force",
        "ex_atk_scale_base",
        "ex_atk_scale_max",
        "ex_atk_scale_per_stack",
        "ex_damage_duration",
        "ex_damage_scale_per_stack",
        "extra_atk_scale",
        "extra_damage_ratio",
        "extra_extend_scale",
        "factor_atk_scale",
        "fake_scale",
        "field_atk_scale",
        "halo2_t_1[weak].damage_scale_add",
        "halo2_t_1[weak].damage_scale_max",
        "have_splash_damage",
        "heatwave_atk_scale",
        "heavy_atk_scale",
        "indigo_s_2[damage].interval",
        "init_atk",
        "init_atk_scale",
        "inside.atk_scale_crhro",
        "inside.atk_scale_crvln",
        "inside.atk_scale_normal",
        "interval_damage",
        "levitate_duration",
        "lose_hp_scale",
        "lumen_t_1[special].status_resistance[limit]",
        "magic_res_add",
        "magic_res_max_base",
        "magic_res_max_min",
        "magic_res_max_per_stack",
        "magic_resistance_per_interval",
        "max_add_on_scale",
        "max_atk",
        "max_atk_scale",
        "max_def",
        "max_free_respawn_cnt",
        "max_magic_resistance",
        "max_respawn_cnt",
        "min_add_on_scale",
        "multi_atk_scale",
        "p_force",
        "poison_damage",
        "pow.add_max_atk",
        "range.attack@atk_scale_range",
        "resistance_scale",
        "s1_atk",
        "s1_def",
        "s3_atk_scale",
        "same_wave_repeat_damage_scale",
        "scale",
        "scale_bonus",
        "scale_delta_to_one",
        "shield_atk_scale",
        "shield_scale",
        "shield_scale_skill",
        "shotbuff.attack@headshot_atk_scale",
        "shotbuff.attack@headshot_trapdamage",
        "special_stun_duration",
        "splash_atk_scale_bonus",
        "status_resistance[limit]",
        "super_scale",
        "sword_begin_atk_scale",
        "sword_end_atk_scale",
        "t1_atk_scale",
        "talent@s2_magic_scale",
        "talent_atk_scale",
        "talent_magic_scale",
        "talent_scale",
        "talent_scale_multiplier",
        "trait_scale",
        "vampire.heal_scale",
        # element: character/enemy-specific conditional ratios or map effects.
        "arcane_step_interval",
        "attack@water_element",
        "ep_damage_ratio_m",
        "ep_damage_ratio_token",
        "4.ep_damage_ratio_depassion",
        "4.ep_damage_ratio_passion",
    }
)


def effect_triage(key: str) -> CoverageStatus | None:
    """Explicit disposition for a remaining damage/element key."""

    if key in _NOT_APPLICABLE:
        return "not_applicable"
    if key.endswith(".display"):
        # Client-only display number; the combat value is carried by a sibling
        # field or by the named handler.
        return "not_applicable"
    if key in _PARTIAL:
        return "partial"
    return None
