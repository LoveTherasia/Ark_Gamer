"""Sub-profession battle profiles used by the Python core.

The upstream engine resolves each unit's class trait from
``server/sim/professions.js``: profession defaults, sub-profession flags and
the trait blackboard.  This module mirrors that table for the traits the
Python battle core can execute: targeting, splash/range AOE, hit-all-blocked,
anti-air/ground-only, self-heal, dodge, ranged falloff, instructor bonus,
weaken-on-hit, healing attacks and bard regeneration.

Operators whose trait needs a mechanic not modelled here (summons, dolls,
projectile interception, push/pull, ...) still get a profile and the generic
attack cycle; the missing part is tracked by SIM-20/SIM-21 and the trait
coverage report.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from .scenario import SimEffect, SimOperator


@dataclass(frozen=True)
class ProfessionProfile:
    target_priority: str = "progress"
    hit_times: int = 1
    splash_radius: float = 0.0
    splash_ratio: float = 1.0
    range_aoe: bool = False
    hit_all_blocked: bool = False
    slow_duration: float = 0.0
    slow_mult: float = 0.2
    damage_type: str | None = None
    can_hit_fly: bool | None = None

    # Trait behaviours executed by the deterministic engine.
    ground_only: bool = False
    no_attack: bool = False
    no_attack_unless_skill: bool = False
    self_heal_flat: float = 0.0
    dodge: float = 0.0
    ranged_scale: float = 1.0
    unblocked_scale: float = 1.0
    on_hit_status: str = ""
    on_hit_duration: float = 0.0
    on_hit_value: float = 0.0
    no_heal: bool = False
    heal_mode: str = ""
    heal_count: int = 1
    heal_falloff: float = 1.0
    aura_regen_ratio: float = 0.0
    heal_on_damage_ratio: float = 0.0
    front_scale: float = 1.0
    guard_def_pct: float = 0.0
    guard_res_flat: float = 0.0
    ramp_max: float = 0.0
    ramp_time: float = 0.0
    ramp_init: float = 0.0
    funnel_init: float = 0.0
    funnel_delta: float = 0.0
    funnel_max: float = 0.0
    chain_count: int = 0
    chain_radius: float = 0.0
    chain_falloff: float = 0.0
    chain_slow: float = 0.0
    store_max: int = 0
    ammo_max: int = 0
    ammo_scale: float = 1.0
    block_fly: bool = False
    doll_duration: float = 0.0
    doll_no_attack: bool = False


PROFILES: dict[str, ProfessionProfile] = {
    # ---- SNIPER
    "fastshot": ProfessionProfile(target_priority="fly", can_hit_fly=True),
    "closerange": ProfessionProfile(can_hit_fly=True),
    "longrange": ProfessionProfile(target_priority="low_def", can_hit_fly=True),
    "aoesniper": ProfessionProfile(splash_radius=1.1, can_hit_fly=True),
    "bombarder": ProfessionProfile(
        splash_radius=0.9,
        ground_only=True,
        can_hit_fly=False,
    ),
    "hunter": ProfessionProfile(can_hit_fly=True),
    "loopshooter": ProfessionProfile(can_hit_fly=True),
    "reaperrange": ProfessionProfile(range_aoe=True, can_hit_fly=True),
    "siegesniper": ProfessionProfile(can_hit_fly=True, target_priority="heaviest"),
    "supportiveranger": ProfessionProfile(can_hit_fly=True),
    # ---- CASTER
    "splashcaster": ProfessionProfile(splash_radius=1.1, can_hit_fly=True),
    "blastcaster": ProfessionProfile(range_aoe=True, can_hit_fly=True),
    "chain": ProfessionProfile(can_hit_fly=True),
    "funnel": ProfessionProfile(can_hit_fly=True),
    "mystic": ProfessionProfile(can_hit_fly=True),
    "phalanx": ProfessionProfile(
        range_aoe=True,
        no_attack_unless_skill=True,
        can_hit_fly=False,
    ),
    "primcaster": ProfessionProfile(can_hit_fly=True),
    "corecaster": ProfessionProfile(can_hit_fly=True),
    # ---- MEDIC
    "physician": ProfessionProfile(heal_mode="single", can_hit_fly=True),
    "ringhealer": ProfessionProfile(
        heal_mode="multi",
        heal_count=3,
        can_hit_fly=True,
    ),
    "chainhealer": ProfessionProfile(
        heal_mode="chain",
        heal_count=3,
        heal_falloff=0.75,
        can_hit_fly=True,
    ),
    "healer": ProfessionProfile(heal_mode="single", can_hit_fly=True),
    "wandermedic": ProfessionProfile(heal_mode="single", can_hit_fly=True),
    "incantationmedic": ProfessionProfile(can_hit_fly=True),
    # ---- SUPPORT
    "slower": ProfessionProfile(slow_duration=0.8, slow_mult=0.2, can_hit_fly=True),
    "underminer": ProfessionProfile(can_hit_fly=True),
    "bard": ProfessionProfile(
        no_attack=True,
        aura_regen_ratio=0.1,
        can_hit_fly=False,
    ),
    "blessing": ProfessionProfile(can_hit_fly=True),
    "ritualist": ProfessionProfile(can_hit_fly=True),
    "craftsman": ProfessionProfile(can_hit_fly=False),
    "summoner": ProfessionProfile(can_hit_fly=False),
    "traper": ProfessionProfile(ground_only=True, can_hit_fly=False),
    "skywalker": ProfessionProfile(can_hit_fly=True),
    "stalker": ProfessionProfile(
        range_aoe=True,
        dodge=0.5,
        can_hit_fly=False,
    ),
    # ---- TANK
    "protector": ProfessionProfile(can_hit_fly=False),
    "guardian": ProfessionProfile(can_hit_fly=False),
    "shotprotector": ProfessionProfile(can_hit_fly=True),
    "primprotector": ProfessionProfile(can_hit_fly=False),
    "unyield": ProfessionProfile(can_hit_fly=False, no_heal=True),
    "duelist": ProfessionProfile(can_hit_fly=False),
    "fortress": ProfessionProfile(
        splash_radius=1.0,
        ground_only=True,
        can_hit_fly=False,
    ),
    # ---- WARRIOR
    "centurion": ProfessionProfile(hit_all_blocked=True, can_hit_fly=False),
    "crusher": ProfessionProfile(hit_all_blocked=True, can_hit_fly=False),
    "fearless": ProfessionProfile(can_hit_fly=False),
    "fighter": ProfessionProfile(can_hit_fly=False),
    "hammer": ProfessionProfile(
        splash_radius=1.0,
        splash_ratio=0.5,
        can_hit_fly=False,
    ),
    "instructor": ProfessionProfile(unblocked_scale=1.2, can_hit_fly=False),
    "librator": ProfessionProfile(
        no_attack_unless_skill=True,
        can_hit_fly=False,
    ),
    "lord": ProfessionProfile(ranged_scale=0.8, can_hit_fly=True),
    "musha": ProfessionProfile(
        self_heal_flat=50.0,
        no_heal=True,
        can_hit_fly=False,
    ),
    "reaper": ProfessionProfile(
        range_aoe=True,
        self_heal_flat=50.0,
        no_heal=True,
        can_hit_fly=False,
    ),
    "sword": ProfessionProfile(hit_times=2, can_hit_fly=False),
    "artsfghter": ProfessionProfile(damage_type="arts", can_hit_fly=False),
    "swordmaster": ProfessionProfile(hit_times=2, can_hit_fly=False),
    # ---- PIONEER
    "pioneer": ProfessionProfile(can_hit_fly=False),
    "charger": ProfessionProfile(can_hit_fly=False),
    "tactician": ProfessionProfile(can_hit_fly=True),
    "agent": ProfessionProfile(can_hit_fly=True),
    "counsellor": ProfessionProfile(can_hit_fly=False),
    # ---- SPECIAL
    "alchemist": ProfessionProfile(can_hit_fly=True),
    "dollkeeper": ProfessionProfile(can_hit_fly=False),
    "executor": ProfessionProfile(can_hit_fly=False),
    "geek": ProfessionProfile(can_hit_fly=False),
    "hookmaster": ProfessionProfile(can_hit_fly=True),
    "merchant": ProfessionProfile(can_hit_fly=False),
    "pusher": ProfessionProfile(hit_all_blocked=True, can_hit_fly=False),
    "artsprotector": ProfessionProfile(damage_type="arts", can_hit_fly=False),
    "primguard": ProfessionProfile(can_hit_fly=False),
    "watchman": ProfessionProfile(can_hit_fly=True),
}


def profile_for(sub_profession: str | None) -> ProfessionProfile:
    return PROFILES.get(str(sub_profession or ""), ProfessionProfile())


def _trait_number(bb: dict[str, float], *keys: str) -> float | None:
    for key in keys:
        value = bb.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
    return None


def profile_for_operator(operator: SimOperator) -> ProfessionProfile:
    """Resolve a profile plus the current record's trait blackboard."""

    return profile_for_traits(operator.sub_profession, operator.talents)


def profile_for_traits(
    sub_profession: str,
    talents: list[SimEffect],
) -> ProfessionProfile:
    """Resolve a profile plus trait blackboard values."""

    profile = profile_for(sub_profession)
    trait_bb: dict[str, float] = {}
    for effect in talents:
        if effect.kind == "trait":
            for key, value in effect.bb.items():
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    trait_bb[str(key)] = float(value)

    if sub_profession == "lord":
        scale = _trait_number(trait_bb, "atk_scale")
        if scale is not None:
            profile = replace(profile, ranged_scale=scale)
    elif sub_profession == "instructor":
        scale = _trait_number(trait_bb, "atk_scale")
        if scale is not None:
            profile = replace(profile, unblocked_scale=scale)
    elif sub_profession == "underminer":
        value = _trait_number(trait_bb, "atk")
        duration = _trait_number(trait_bb, "duration")
        if value is not None and duration is not None:
            profile = replace(
                profile,
                on_hit_status="weaken",
                on_hit_duration=duration,
                on_hit_value=abs(value),
            )
    elif sub_profession == "stalker":
        dodge = _trait_number(trait_bb, "prob")
        if dodge is not None:
            profile = replace(profile, dodge=dodge)
    elif sub_profession in {"musha", "reaper"}:
        heal = _trait_number(trait_bb, "value")
        if heal is not None:
            profile = replace(profile, self_heal_flat=heal)
    elif sub_profession == "bard":
        ratio = _trait_number(trait_bb, "attack@atk_to_hp_recovery_ratio")
        if ratio is not None:
            profile = replace(profile, aura_regen_ratio=ratio)
    elif sub_profession == "reaperrange":
        scale = _trait_number(trait_bb, "atk_scale")
        if scale is not None:
            profile = replace(profile, front_scale=scale)
    elif sub_profession == "phalanx":
        guard_def = _trait_number(trait_bb, "def")
        guard_res = _trait_number(trait_bb, "magic_resistance")
        profile = replace(
            profile,
            guard_def_pct=guard_def or 2.0,
            guard_res_flat=guard_res or 20.0,
        )
    elif sub_profession == "librator":
        ramp_max = _trait_number(trait_bb, "atk")
        ramp_time = _trait_number(trait_bb, "max_stack_cnt")
        ramp_init = _trait_number(trait_bb, "init_atk")
        profile = replace(
            profile,
            ramp_max=ramp_max or 2.0,
            ramp_time=ramp_time or 40.0,
            ramp_init=ramp_init or 0.0,
        )
    elif sub_profession == "incantationmedic":
        ratio = _trait_number(trait_bb, "scale")
        if ratio is not None:
            profile = replace(profile, heal_on_damage_ratio=ratio)
        else:
            profile = replace(profile, heal_on_damage_ratio=0.5)
    elif sub_profession == "funnel":
        init = _trait_number(trait_bb, "init_atk_scale")
        delta = _trait_number(trait_bb, "delta_atk_scale")
        maximum = _trait_number(trait_bb, "max_atk_scale")
        if init is not None or delta is not None or maximum is not None:
            profile = replace(
                profile,
                funnel_init=init or 0.2,
                funnel_delta=delta or 0.15,
                funnel_max=maximum or 1.1,
            )
    elif sub_profession == "chain":
        count = _trait_number(trait_bb, "attack@max_target")
        falloff = _trait_number(trait_bb, "attack@chain.atk_scale")
        slow = _trait_number(trait_bb, "attack@sluggish")
        profile = replace(
            profile,
            chain_count=int(count or 3),
            chain_radius=1.7,
            chain_falloff=1.0 - (falloff if falloff is not None else 0.85),
            chain_slow=slow if slow is not None else 0.5,
        )
    elif sub_profession == "mystic":
        store = _trait_number(trait_bb, "times")
        profile = replace(profile, store_max=int(store or 3))
    elif sub_profession == "hunter":
        maximum = _trait_number(trait_bb, "value")
        scale = _trait_number(trait_bb, "atk_scale")
        profile = replace(
            profile,
            ammo_max=int(maximum or 8),
            ammo_scale=scale if scale is not None else 1.2,
        )
    elif sub_profession == "skywalker":
        profile = replace(profile, block_fly=True)
    elif sub_profession == "dollkeeper":
        duration = _trait_number(trait_bb, "duration")
        profile = replace(profile, doll_duration=duration or 20.0)
    return profile
