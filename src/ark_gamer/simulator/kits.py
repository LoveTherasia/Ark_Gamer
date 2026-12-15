"""Operator kit registry.

The upstream engine gives every chess a hand-written kit on top of the
profession defaults (``server/sim/content/kits``).  A kit adds the operator's
talents, namespaced skill blackboards and attack procs that the generic
blackboard parser cannot express.

This module starts the Python registry by character id (not chess id: official
versions reuse chess ids for different operators) and covers the first batch of
tier-1/2 operators present in ``act3autochess@V3_1``.  Operators without an
entry keep the generic data-driven kit; their absence is tracked in
``docs/backlog/missing-mechanics.json`` (SIM-21).

Numbers are read from the record's talent/skill blackboards whenever the data
carries them.  Sources for the batch: the upstream kit files named in each
builder and the official tables under
``data/versions/act3autochess-v3_1``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .scenario import SimEffect, SimOperator, SimSkill


@dataclass(frozen=True)
class OnHitStatus:
    """A status applied to a hit enemy."""

    key: str
    duration: float
    chance: float = 1.0
    value: float = 0.0


@dataclass(frozen=True)
class OnHitDebuff:
    """A temporary enemy stat debuff applied by a skill hit."""

    atk_pct: float = 0.0
    def_flat: float = 0.0
    duration: float = 0.0
    chance: float = 1.0


@dataclass(frozen=True)
class Dot:
    """A damage-over-time applied to a hit enemy."""

    damage: float
    duration: float
    interval: float = 1.0
    damage_type: str = "arts"


@dataclass(frozen=True)
class Burst:
    """An immediate area attack (陨星 S2)."""

    atk_scale: float = 1.0
    def_flat: float = 0.0
    def_duration: float = 0.0
    radius: float = 0.0
    damage_type: str | None = None


@dataclass(frozen=True)
class SkillKit:
    """Kit overrides/additions for one selected skill.

    Values are additive to the generic blackboard parse unless the field is an
    explicit override (``runtime_kind``, ``block_set``, ``atk_scale``,
    ``splash_radius``, ``hits``, ``max_targets``).
    """

    runtime_kind: str | None = None
    duration: float | None = None
    ammo: int = 0
    atk_pct: float = 0.0
    hp_pct: float = 0.0
    hp_flat: float = 0.0
    def_pct: float = 0.0
    def_flat: float = 0.0
    res_mul: float = 1.0
    res_flat: float = 0.0
    aspd: float = 0.0
    bat_pct: float = 0.0
    hp_regen: float = 0.0
    hp_regen_ratio: float = 0.0
    taunt: int = 0
    block_set: int | None = None
    shield_ratio: float = 0.0
    shield_duration: float = 0.0
    self_stun: float = 0.0
    min_hp: float = 0.0
    suppress_stun: bool = False
    atk_scale: float | None = None
    hits: int = 0
    max_targets: int = 0
    splash_radius: float | None = None
    hit_all_blocked: bool = False
    no_attack: bool = False
    dodge_phys: float = 0.0
    counter_scale: float = 0.0
    counter_interval_ratio: float = 0.0
    counter_on_damaged_scale: float = 0.0
    on_hit: tuple[OnHitStatus, ...] = ()
    debuff: OnHitDebuff | None = None
    burst: Burst | None = None
    immediate: bool = False
    self_heal_ratio: float = 0.0
    instant_heal_ratio: float = 0.0
    self_damage_ratio: float = 0.0
    damage_type: str | None = None
    drone_scale: float = 0.0
    atk_scale_stationary: float = 1.0
    # A fixed area left on the field when the skill starts.
    zone_scale: float = 0.0
    zone_radius: float = 0.0
    zone_interval: float = 1.0
    zone_duration: float = 0.0
    zone_damage_type: str = "arts"
    zone_statuses: tuple[OnHitStatus, ...] = ()
    zone_ally_regen_ratio: float = 0.0
    # Displacement: 力度 (force level) and direction mode.  None = no displacement.
    push_force: int | None = None
    push_mode: str = "radial"
    pull_force: int | None = None
    pull_mode: str = "front"
    push_damage_scale: float = 0.0
    pull_damage_scale: float = 0.0
    displacement_damage_type: str = "phys"
    rupture_duration: float = 0.0
    rupture_per_tile: float = 0.0
    rupture_interval: float = 2.0 / 30.0
    rupture_damage_type: str = "true"
    hp_drain_ratio: float = 0.0
    hp_drain_ramp_time: float = 0.0
    res_ignore_flat: float = 0.0
    def_ignore_flat: float = 0.0
    true_damage_vs_blocked: bool = False


@dataclass(frozen=True)
class Talent:
    """Static/attack talents that the battle engine executes."""

    double_attack_prob: float = 0.0
    crit_prob: float = 0.0
    crit_atk_pct: float = 0.0
    physical_dodge: float = 0.0
    dodge_aspd: float = 0.0
    dodge_aspd_duration: float = 5.0
    on_hit: tuple[OnHitStatus, ...] = ()
    on_hit_dot: Dot | None = None
    on_damaged_debuff: OnHitDebuff | None = None
    hits: int = 1
    hit_damage_mult: float = 1.0
    on_kill_heal_ratio: float = 0.0
    on_kill_heal_radius: float = 1.0
    on_skill_end_heal_ratio: float = 0.0
    # Generic aura shared by operator kits.  The radius is in tiles and
    # ``aura_professions`` filters by sub-profession id (empty = every ally).
    aura_atk_pct: float = 0.0
    aura_def_pct: float = 0.0
    aura_aspd: float = 0.0
    aura_res_flat: float = 0.0
    aura_sp_recovery: float = 0.0
    aura_dr: float = 0.0
    aura_regen_ratio: float = 0.0
    aura_radius: float = 1.5
    aura_professions: tuple[str, ...] = ()
    aura_char_ids: tuple[str, ...] = ()
    aura_include_self: bool = False
    aura_min_hp_ratio: float = 0.0
    # HP-conditioned self buffs.
    hp_aspd_max: float = 0.0
    hp_aspd_threshold: float = 0.0
    dr_below_ratio: float = 0.0
    dr_below_value: float = 0.0
    dr_above_ratio: float = 0.0
    dr_above_value: float = 0.0
    # Attack-conditioned multipliers.
    atk_scale_low_hp: float = 1.0
    atk_scale_weight_min: float = 0.0
    atk_scale_weight: float = 1.0
    splash_cluster_scale: float = 1.0
    splash_cluster_min: int = 0
    splash_cluster_radius: float = 0.0
    # ``not_combat`` on talents whose text says 战栗.
    first_hit_tremble: float = 0.0
    crit_tremble: float = 0.0
    # Timed ASPD stacks (星极, 星源) and kill-count ASPD (铸铁).
    stack_aspd: float = 0.0
    stack_interval: float = 0.0
    stack_max: int = 0
    stack_aspd_on_kill: float = 0.0
    stack_kills_max: int = 0
    # Arts fragility applied to blocked enemies.
    arts_fragile_blocked: float = 0.0
    # Status/damage applied to the first in-range enemy when a skill starts.
    skill_start_statuses: tuple[OnHitStatus, ...] = ()
    skill_start_damage_scale: float = 0.0
    # Healing attacks: shield granted to the healed ally as a share of ATK.
    heal_shield_ratio: float = 0.0
    heal_shield_duration: float = 0.0
    # Deploy / skill-start effects.
    on_deploy_shield_ratio: float = 0.0
    on_deploy_shield_duration: float = 0.0
    on_skill_start_heal_ratio: float = 0.0
    # Persistent kill stacks.
    on_kill_atk_pct: float = 0.0
    on_kill_atk_max: int = 0
    # One-shot survival (Surtr ember).
    undying_once: bool = False
    # Continuous HP loss while a skill runs.
    hp_drain_ratio_while_skill: float = 0.0
    # Damage-side modifiers.
    atk_scale_vs_blocked: float = 1.0
    extra_arts_on_hit_scale: float = 0.0
    damage_reflect_scale: float = 0.0
    damage_reflect_type: str = "arts"
    damage_reflect_requires_shield: bool = False
    res_ignore_flat: float = 0.0


@dataclass(frozen=True)
class Kit:
    char_id: str
    name: str
    talent: Talent = field(default_factory=Talent)
    skill: SkillKit | None = None
    skills: dict[str, SkillKit] = field(default_factory=dict)
    ignored_talent_keys: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


def _talent_bb(operator: SimOperator, name: str | None = None) -> dict[str, float]:
    effects: list[SimEffect] = operator.talents
    if name:
        effects = [effect for effect in effects if effect.name == name]
    merged: dict[str, float] = {}
    for effect in effects:
        for key, value in effect.bb.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                merged[str(key)] = float(value)
    return merged


def _talent_tremble(operator: SimOperator, marker: str) -> float:
    """Read ``not_combat`` only from a talent whose text names 战栗."""

    for effect in operator.talents:
        if marker not in effect.desc or "战栗" not in effect.desc:
            continue
        value = effect.bb.get("not_combat")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return max(0.0, float(value))
    return 0.0


def _skill(operator: SimOperator, skill_id: str) -> SimSkill | None:
    return next((skill for skill in operator.skills if skill.skill_id == skill_id), None)


def _branch(operator: SimOperator) -> Kit:
    """折桠 (char_4207_branch): self heal on skill end; S2 hits every blocked enemy."""

    heal = _talent_bb(operator, "简易包扎").get("hp_ratio", 0.0)
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(on_skill_end_heal_ratio=heal),
        skills={
            "skchr_branch_2": SkillKit(hit_all_blocked=True),
        },
        notes=("S1 抵抗 is not modeled yet",),
    )


def _estell(operator: SimOperator) -> Kit:
    """艾丝黛尔 (char_127_estell): heal on nearby kills; S2 sets block to 0."""

    heal = _talent_bb(operator, "自愈能力").get("hp_ratio", 0.0)
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(on_kill_heal_ratio=heal, on_kill_heal_radius=1.0),
        skills={
            "skchr_estell_2": SkillKit(block_set=0),
        },
    )


def _frncat(operator: SimOperator) -> Kit:
    """慕斯 (char_185_frncat): 13% double attack; S1 shreds the target's ATK."""

    talent = _talent_bb(operator, "连击")
    s1 = _skill(operator, "skchr_frncat_1")
    debuff = None
    if s1 is not None:
        atk_pct = s1.bb.get("frncat_s_1[debuff].atk")
        duration = s1.bb.get("frncat_s_1[debuff].duration")
        if isinstance(atk_pct, (int, float)) and isinstance(duration, (int, float)):
            debuff = OnHitDebuff(atk_pct=float(atk_pct), duration=float(duration))
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(double_attack_prob=talent.get("prob", 0.0)),
        skills={
            "skchr_frncat_1": SkillKit(debuff=debuff),
        },
    )


def _jaksel(operator: SimOperator) -> Kit:
    """杰克 (char_347_jaksel): physical dodge, ASPD on dodge, S2 counter."""

    talent = _talent_bb(operator, "极速闪避")
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(
            physical_dodge=talent.get("prob", 0.0),
            dodge_aspd=talent.get("charge_atk_speed_on_evade.attack_speed", 0.0),
            dodge_aspd_duration=talent.get("charge_atk_speed_on_evade.duration", 5.0),
        ),
        skills={
            "skchr_jaksel_2": SkillKit(
                no_attack=True,
                dodge_phys=0.5,
                counter_scale=1.35,
                counter_interval_ratio=0.8,
                bat_pct=-0.8,
            ),
        },
        notes=("S2's counter cooldown uses the current attack interval",),
    )


def _bison(operator: SimOperator) -> Kit:
    """拜松 (char_325_bison): S2 keeps the shield stance (no attack) and taunts."""

    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        skills={
            "skchr_bison_2": SkillKit(
                no_attack=True,
                def_pct=0.65,
                taunt=1,
            ),
        },
        notes=("the talent/S2 DEF aura for the operator behind is not modeled yet",),
    )


def _meteo(operator: SimOperator) -> Kit:
    """陨星 (char_219_meteo): attack crit, S1 wider splash, S2 immediate blast."""

    talent = _talent_bb(operator, "爆破附着改装")
    s2 = _skill(operator, "skchr_meteo_2")
    burst = None
    if s2 is not None:
        burst = Burst(
            atk_scale=float(s2.bb.get("atk_scale") or 2.1),
            def_flat=float(s2.bb.get("def") or 0.0),
            def_duration=float(s2.bb.get("duration") or 0.0),
            radius=1.1,
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(
            crit_prob=talent.get("prob", 0.0),
            crit_atk_pct=talent.get("atk", 0.0),
        ),
        skills={
            "skchr_meteo_1": SkillKit(splash_radius=2.0),
            "skchr_meteo_2": SkillKit(
                runtime_kind="instant",
                immediate=True,
                burst=burst,
            ),
        },
        # the talent's `atk: 0.6` is the crit bonus, not a permanent ATK buff
        ignored_talent_keys=("atk",),
    )


def _whitew(operator: SimOperator) -> Kit:
    """拉普兰德 (char_140_whitew): silence on hit; S1 toggle dodge, S2 arts."""

    duration = _talent_bb(operator, "精神摧毁").get("duration", 0.0)
    lorx = _lorx_arts_on_hit(operator)
    notes = ["the lord ranged falloff (80% ATK out of melee) is not modeled yet"]
    if lorx > 0:
        notes.append(_lorx_note(lorx))
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(
            on_hit=(OnHitStatus(key="silence", duration=duration),) if duration > 0 else (),
            extra_arts_on_hit_scale=lorx,
        ),
        skills={
            "skchr_whitew_1": SkillKit(runtime_kind="toggle", dodge_phys=0.25),
            "skchr_whitew_2": SkillKit(max_targets=2),
        },
        notes=tuple(notes),
    )


def _indigo(operator: SimOperator) -> Kit:
    """深靛 (char_469_indigo): 14% bind on hit; attack-charge storage is pending."""

    talent = _talent_bb(operator, "柔光缚目")
    chance = talent.get("prob", 0.0)
    duration = talent.get("duration", 0.0)
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(
            on_hit=(OnHitStatus(key="bind", duration=duration, chance=chance),)
            if chance > 0 and duration > 0
            else (),
        ),
        notes=("the trait's 3-charge attack storage and S2 damage-over-time are not modeled",),
    )


def _frostl(operator: SimOperator) -> Kit:
    """霜叶 (char_193_frostl): S1/S2 slow, S2 bind chance."""

    s1 = _skill(operator, "skchr_frostl_1")
    s2 = _skill(operator, "skchr_frostl_2")
    lorx = _lorx_arts_on_hit(operator)
    skills: dict[str, SkillKit] = {}
    if s1 is not None:
        value = abs(float(s1.bb.get("move_speed") or 0.0))
        duration = float(s1.bb.get("duration") or 0.0)
        if value > 0 and duration > 0:
            skills["skchr_frostl_1"] = SkillKit(
                on_hit=(OnHitStatus(key="slow", duration=duration, value=value),),
            )
    if s2 is not None:
        value = abs(float(s2.bb.get("move_speed") or 0.0))
        duration = float(s2.bb.get("debuff") or 0.0)
        bind_chance = float(s2.bb.get("prob") or 0.0)
        statuses: list[OnHitStatus] = []
        if value > 0 and duration > 0:
            statuses.append(OnHitStatus(key="slow", duration=duration, value=value))
        if bind_chance > 0 and duration > 0:
            statuses.append(OnHitStatus(key="bind", duration=duration, chance=bind_chance))
        if statuses:
            skills["skchr_frostl_2"] = SkillKit(on_hit=tuple(statuses))
    notes = ["the lord ranged falloff (80% ATK out of melee) is not modeled yet"]
    if lorx > 0:
        notes.append(_lorx_note(lorx))
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(extra_arts_on_hit_scale=lorx),
        skills=skills,
        notes=tuple(notes),
    )


def _gravel(operator: SimOperator) -> Kit:
    """砾 (char_237_gravel): two 50% hits; deployment shield/DEF windows."""

    s1 = _skill(operator, "skchr_gravel_1")
    s2 = _skill(operator, "skchr_gravel_2")
    skills: dict[str, SkillKit] = {}
    if s1 is not None:
        skills["skchr_gravel_1"] = SkillKit(
            runtime_kind="duration",
            duration=float(s1.bb.get("duration") or 7.0),
        )
    if s2 is not None:
        duration = float(s2.bb.get("duration") or 10.0)
        skills["skchr_gravel_2"] = SkillKit(
            runtime_kind="duration",
            duration=duration,
            shield_ratio=float(s2.bb.get("hp_ratio") or 1.4),
            shield_duration=duration,
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(hits=2, hit_damage_mult=0.5),
        skills=skills,
        notes=("barrier/DEF decay is simplified to a proportional shield decay",),
    )


def _bluep(operator: SimOperator) -> Kit:
    """蓝毒 (char_129_bluep): poison DoT and extra targets."""

    talent = _talent_bb(operator, "神经毒素")
    dot = None
    if talent.get("duration", 0.0) > 0 and talent.get("poison_damage", 0.0) > 0:
        dot = Dot(
            damage=talent["poison_damage"],
            duration=talent["duration"],
            interval=1.0,
            damage_type="arts",
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(on_hit_dot=dot),
        skills={
            "skchr_bluep_1": SkillKit(max_targets=2),
            "skchr_bluep_2": SkillKit(max_targets=3),
        },
        notes=("the module's ground-enemy ASPD aura is not modeled yet",),
    )


def _snakek(operator: SimOperator) -> Kit:
    """蛇屠箱 (char_150_snakek): S2 keeps blocking but stops attacking."""

    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        skills={"skchr_snakek_2": SkillKit(no_attack=True)},
        notes=("the module's DEF while blocking is not modeled yet",),
    )


def _bubble(operator: SimOperator) -> Kit:
    """泡泡 (char_381_bubble): attacker ATK debuff and DEF-based counter."""

    talent = _talent_bb(operator, "尖刺盾")
    s2 = _skill(operator, "skchr_bubble_2")
    debuff = None
    if talent.get("atk", 0.0) < 0 and talent.get("duration", 0.0) > 0:
        debuff = OnHitDebuff(
            atk_pct=talent["atk"],
            duration=talent["duration"],
        )
    counter_scale = float(s2.bb.get("atk_scale") or 0.4) if s2 is not None else 0.4
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(on_damaged_debuff=debuff),
        skills={
            "skchr_bubble_2": SkillKit(
                no_attack=True,
                counter_on_damaged_scale=counter_scale,
            )
        },
        notes=("the module's DEF while blocking is not modeled yet",),
    )


def _ghost(operator: SimOperator) -> Kit:
    """幽灵鲨 (char_143_ghost): S2 keeps her at 1 HP, then self-stuns."""

    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        skills={
            "skchr_ghost_2": SkillKit(
                self_stun=10.0,
                min_hp=1.0,
                suppress_stun=True,
            )
        },
    )


def _number(value: object, default: float = 0.0) -> float:
    return float(value) if isinstance(value, (int, float)) else default


def _text_count(text: str, pattern: str, default: int) -> int:
    match = re.search(pattern, text or "")
    return int(match.group(1)) if match else default


def _trait_bb(operator: SimOperator) -> dict[str, float]:
    return _talent_bb(operator, "trait")


def _lorx_arts_on_hit(operator: SimOperator) -> float:
    """LOR-X module share: ``atk_scale_m`` × ATK as extra arts damage.

    The four lord kits read it from the merged trait blackboard.  The engine's
    single-target projectile path never runs ``Talent.extra_arts_on_hit_scale``,
    so the value only lands on multi-target/splash skill hits; the kit notes
    spell that limitation out.
    """

    return max(0.0, _number(_trait_bb(operator).get("atk_scale_m")))


def _lorx_note(scale: float) -> str:
    return (
        f"LOR-X's atk_scale_m {scale:g} is extra arts damage on hit; the "
        "engine's single-target projectile path skips talent extra-arts hits, "
        "so only multi-target/splash skill hits receive it"
    )


def _skgoat(operator: SimOperator) -> Kit:
    """地灵: trait 停顿; S2 slows in an area."""

    sluggish = max(0.8, _talent_bb(operator).get("sluggish", 0.0))
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(
            on_hit=(OnHitStatus(key="sluggish", duration=sluggish),),
        ),
        notes=("sluggish is modelled as a brief movement stop",),
    )


def _yak(operator: SimOperator) -> Kit:
    """角峰: RES and all S1/S2 stats come from the data blackboards."""

    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        notes=("pure data-driven talent/skill stats; module block count is already in data",),
    )


def _wildmn(operator: SimOperator) -> Kit:
    """野鬃: S2 directional push; the deploy-cost discount is pending."""

    s2 = _skill(operator, "skchr_wildmn_2")
    skills: dict[str, SkillKit] = {}
    if s2 is not None:
        skills["skchr_wildmn_2"] = SkillKit(
            push_force=int(_number(s2.bb.get("attack@force"), 1)),
            push_mode="directional",
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        skills=skills,
        notes=("the deploy-cost discount is not modeled",),
    )


def _leto(operator: SimOperator) -> Kit:
    """烈夏: S2's stats are data-driven; the student skill-ready effect is pending."""

    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        notes=("the student skill-ready effect is not modeled",),
    )


def _swllow(operator: SimOperator) -> Kit:
    """灰喉: critical attacks and the S1/S2 volleys."""

    talent = _talent_bb(operator)
    s1 = _skill(operator, "skchr_swllow_1")
    s2 = _skill(operator, "skchr_swllow_2")
    skills: dict[str, SkillKit] = {}
    if s1 is not None:
        skills["skchr_swllow_1"] = SkillKit(
            atk_scale=_number(s1.bb.get("atk_scale"), 1.0),
            hits=_text_count(s1.description, r"连续射击(\d+)次", 2),
        )
    if s2 is not None:
        skills["skchr_swllow_2"] = SkillKit(
            hits=_text_count(s2.description, r"(\d+)连射", 3),
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(
            crit_prob=_number(talent.get("prob")),
            crit_atk_pct=max(0.0, _number(talent.get("atk_scale"), 1.0) - 1.0),
        ),
        skills=skills,
    )


def _cammou(operator: SimOperator) -> Kit:
    """卡达: S2 releases the drone and can stun on hit."""

    s2 = _skill(operator, "skchr_cammou_2")
    skill_kit = None
    if s2 is not None:
        skill_kit = SkillKit(drone_scale=1.0)
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        skills={"skchr_cammou_2": skill_kit} if skill_kit is not None else {},
        notes=("the drone is approximated as a bonus arts hit on each attack",),
    )


def _chnut(operator: SimOperator) -> Kit:
    """褐果: element healing and S2's repeated-heal multiplier are not modeled."""

    s2 = _skill(operator, "skchr_chnut_2")
    notes = ["element gauge/healing and the S1 direct element heal are not modeled"]
    if s2 is not None:
        cont = _number(s2.bb.get("attack@heal_continuously_scale"), 1.0)
        if cont != 1.0:
            notes.append(
                f"S2's attack@heal_continuously_scale {cont:g} raises the HP and "
                "element heal when the same ally is healed again; the engine has "
                "no per-target consecutive-heal tracker, so repeat heals keep "
                "the base amount"
            )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        notes=tuple(notes),
    )


def _varkis(operator: SimOperator) -> Kit:
    """摆渡人: ATK against lower-HP targets, 3-hit S1 and S2 lifesteal."""

    talent = _talent_bb(operator)
    s1 = _skill(operator, "skchr_varkis_1")
    s2 = _skill(operator, "skchr_varkis_2")
    skills: dict[str, SkillKit] = {}
    if s1 is not None:
        skills["skchr_varkis_1"] = SkillKit(
            atk_scale=_number(s1.bb.get("atk_scale"), 1.0),
            hits=3,
        )
    if s2 is not None:
        hp_ratio = _number(s2.bb.get("attack@hp_ratio"))
        skills["skchr_varkis_2"] = SkillKit(
            atk_scale=_number(s2.bb.get("attack@s2_atk_scale"), 1.0),
            self_heal_ratio=hp_ratio,
        )
    notes = ["the S2 barrier decay after the skill and Minos scaling are not modeled"]
    if s2 is not None and hp_ratio > 0:
        notes.append(
            f"S2's attack@hp_ratio {hp_ratio:g} self-heal lands once per attack "
            "through SkillKit.self_heal_ratio; its overflow becomes a shield, "
            "while the barrier's post-skill decay is not modeled"
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(
            atk_scale_low_hp=_number(talent.get("talent_atk_scale"), 1.0),
        ),
        skills=skills,
        notes=tuple(notes),
    )


def _quercu(operator: SimOperator) -> Kit:
    """夏栎: 庇护 aura for healthy allies; S1/S2 healing attacks."""

    talent = _talent_bb(operator)
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(
            aura_dr=_number(talent.get("damage_resistance")),
            aura_radius=2.0,
            aura_min_hp_ratio=_number(talent.get("hp_ratio")),
        ),
        notes=("the healing attack replacement and S2 SP gift are not modeled",),
    )


def _utage(operator: SimOperator) -> Kit:
    """宴: HP-scaled ASPD, S1 defensive stance, S2 arts conversion."""

    talent = _talent_bb(operator)
    s1 = _skill(operator, "skchr_utage_1")
    s2 = _skill(operator, "skchr_utage_2")
    skills: dict[str, SkillKit] = {}
    if s1 is not None:
        skills["skchr_utage_1"] = SkillKit(
            runtime_kind="duration",
            duration=_number(s1.bb.get("duration"), s1.duration or 8.0),
            no_attack=True,
            block_set=0,
        )
    if s2 is not None:
        skills["skchr_utage_2"] = SkillKit(
            runtime_kind="duration",
            duration=_number(s2.bb.get("duration"), s2.duration or 14.0),
            damage_type="arts",
            self_damage_ratio=_number(s2.bb.get("hp_ratio")),
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(
            hp_aspd_max=_number(talent.get("min_attack_speed")),
            hp_aspd_threshold=_number(talent.get("min_hp_ratio")),
        ),
        skills=skills,
        notes=("the S2 retreat/redeploy cycle is not modeled",),
    )


def _podego(operator: SimOperator) -> Kit:
    """波登可: SUPPORT ATK aura, S2 spore zone and S1 heal replacement."""

    talent = _talent_bb(operator)
    s2 = _skill(operator, "skchr_podego_2")
    skills: dict[str, SkillKit] = {}
    if s2 is not None:
        skills["skchr_podego_2"] = SkillKit(
            zone_scale=_number(s2.bb.get("atk_scale")),
            zone_radius=0.9,
            zone_interval=1.0,
            zone_duration=_number(s2.bb.get("projectile_delay_time"), 5.0),
            zone_damage_type="arts",
            zone_statuses=(
                OnHitStatus(key="slow", duration=1.05, value=0.2),
                OnHitStatus(key="silence", duration=1.05),
            ),
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(
            aura_atk_pct=_number(talent.get("atk")),
            aura_professions=("slower",),
            aura_radius=99.0,
        ),
        skills=skills,
        notes=("the S1 healing attack is not modeled",),
    )


def _greyy2(operator: SimOperator) -> Kit:
    """承曦格雷伊: slow on hit; the third shockwave is a data trait."""

    talent = _talent_bb(operator)
    trait = _trait_bb(operator)
    third = _number(trait.get("attack@enable_third_attack")) > 0
    s2 = _skill(operator, "skchr_greyy2_2")
    skills: dict[str, SkillKit] = {}
    if s2 is not None:
        skills["skchr_greyy2_2"] = SkillKit(
            zone_scale=_number(s2.bb.get("atk_scale")),
            zone_radius=1.0,
            zone_interval=_number(s2.bb.get("interval"), 1.5),
            zone_duration=_number(s2.bb.get("projectile_delay_time"), 8.0),
            zone_damage_type="arts",
            zone_statuses=(
                OnHitStatus(
                    key="slow",
                    duration=_number(s2.bb.get("sluggish"), 1.4),
                    chance=_number(s2.bb.get("prob"), 1.0),
                    value=0.2,
                ),
            ),
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(
            on_hit=(
                OnHitStatus(
                    key="slow",
                    duration=_number(talent.get("attack@sluggish")),
                    chance=_number(talent.get("attack@prob"), 1.0),
                    value=0.2,
                ),
            ),
            hits=3 if third else 1,
        ),
        skills=skills,
        notes=(
            (
                "the trait's attack@enable_third_attack raises the shockwave "
                "count to 3; all three shockwaves hit the same target"
            ),
        )
        if third
        else (),
    )


def _halo(operator: SimOperator) -> Kit:
    """星源: timed ASPD stacks and S2 double targeting."""

    talent = _talent_bb(operator)
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(
            stack_aspd=_number(talent.get("attack_speed")),
            stack_interval=_number(talent.get("interval")),
            stack_max=int(_number(talent.get("max_stack_cnt"))),
        ),
    )


def _cuttle(operator: SimOperator) -> Kit:
    """安哲拉: S2 slows on hit; the Abyssal ASPD aura is noted."""

    s2 = _skill(operator, "skchr_cuttle_2")
    skills = {}
    if s2 is not None:
        skills["skchr_cuttle_2"] = SkillKit(
            on_hit=(
                OnHitStatus(
                    key="slow",
                    duration=_number(s2.bb.get("attack@duration")),
                    value=abs(_number(s2.bb.get("attack@move_speed"))),
                ),
            ),
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        skills=skills,
        notes=("the Abyssal-only ASPD aura and distance damage scale are not modeled",),
    )


def _astesi(operator: SimOperator) -> Kit:
    """星极: timed ASPD stacks, arts fragility and S2 multi-block attacks."""

    talent = _talent_bb(operator)
    s2 = _skill(operator, "skchr_astesi_2")
    skills = {}
    if s2 is not None:
        skills["skchr_astesi_2"] = SkillKit(hit_all_blocked=True)
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(
            stack_aspd=_number(talent.get("attack_speed")),
            stack_interval=_number(talent.get("interval")),
            stack_max=int(_number(talent.get("max_stack_cnt"))),
            arts_fragile_blocked=0.1,
        ),
        skills=skills,
        notes=("the module arts-fragile refresh is approximated as 10% on blocked enemies",),
    )


def _sidero(operator: SimOperator) -> Kit:
    """铸铁: S1 self-heal and S2 regeneration; kill stacks are pending."""

    s1 = _skill(operator, "skcom_heal_self[3]")
    skills: dict[str, SkillKit] = {}
    if s1 is not None:
        skills["skcom_heal_self[3]"] = SkillKit(
            runtime_kind="instant",
            immediate=True,
            instant_heal_ratio=_number(s1.bb.get("heal_scale")),
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        skills=skills,
        notes=("kill-count ASPD and status resistance are not modeled",),
    )


def _glassb(operator: SimOperator) -> Kit:
    """真理: S2's three targets and base attack time are data-driven."""

    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        notes=("base_attack_time is a flat reduction in the data; generic parsing is used",),
    )


def _kaitou(operator: SimOperator) -> Kit:
    """折光: primcaster element riders are not modeled."""

    s2 = _skill(operator, "skchr_kaitou_2")
    skills = {}
    if s2 is not None:
        skills["skchr_kaitou_2"] = SkillKit(
            max_targets=max(1, 1 + _text_count(s2.description, r"额外攻击(\d+)个目标", 0)),
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        skills=skills,
        notes=("凋亡 gauge/burst riders are not modeled",),
    )


def _papyrs(operator: SimOperator) -> Kit:
    """莎草: every heal grants a barrier; S2 locks one ally."""

    talent = _talent_bb(operator)
    s2 = _skill(operator, "skchr_papyrs_2")
    extra = _number(s2.bb.get("attack@chain.extra_value")) if s2 is not None else 0.0
    notes = ["S2 ally lock and chain-target extension are not modeled"]
    if extra > 0:
        notes.append(
            f"S2's attack@chain.extra_value +{extra:g} extra chain jump needs a "
            "heal-count override; the chain-healer profile keeps its fixed "
            "3 jumps and 25% falloff"
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(
            heal_shield_ratio=_number(talent.get("attack@scale")),
            heal_shield_duration=_number(talent.get("attack@shield_duration")),
        ),
        notes=tuple(notes),
    )


def _snhunt(operator: SimOperator) -> Kit:
    """雪猎: skill-start cold/beast hit and the stationary-target bonus."""

    talent = _talent_bb(operator)
    s1 = _skill(operator, "skchr_snhunt_1")
    s2 = _skill(operator, "skchr_snhunt_2")
    skills: dict[str, SkillKit] = {}
    if s1 is not None:
        skills["skchr_snhunt_1"] = SkillKit(atk_scale=_number(s1.bb.get("atk_scale"), 1.0))
    if s2 is not None:
        # atk_scale_1 is the per-hit scale of the two-shot volley; atk_scale_2
        # is the same shot against a stationary (blocked / stunned / stopped)
        # target, so the kit stores it as a multiplier over the base scale.
        still = _number(s2.bb.get("atk_scale_2"), 1.0)
        base = _number(s2.bb.get("atk_scale_1"), 1.0)
        skills["skchr_snhunt_2"] = SkillKit(
            runtime_kind="duration",
            duration=1.0,
            atk_scale=base,
            hits=2,
            atk_scale_stationary=still / max(1e-6, base),
        )
    notes = ["the hunter magazine and charge semantics are approximated"]
    if s2 is not None:
        notes.append(
            f"S2 reads atk_scale_1 {_number(s2.bb.get('atk_scale_1'), 1.0):g} "
            f"per hit and atk_scale_2 {_number(s2.bb.get('atk_scale_2'), 1.0):g} "
            "for stationary targets"
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(
            skill_start_statuses=(
                OnHitStatus(
                    key="cold",
                    duration=_number(talent.get("cold")),
                ),
            ),
            skill_start_damage_scale=_number(talent.get("atk_scale")),
        ),
        skills=skills,
        notes=tuple(notes),
    )


def _liesel(operator: SimOperator) -> Kit:
    """复奏: cluster damage bonus and the S2 blast."""

    talent = _talent_bb(operator)
    s1 = _skill(operator, "skchr_liesel_1")
    s2 = _skill(operator, "skchr_liesel_2")
    skills: dict[str, SkillKit] = {}
    if s1 is not None:
        skills["skchr_liesel_1"] = SkillKit(splash_radius=1.7)
    if s2 is not None:
        skills["skchr_liesel_2"] = SkillKit(
            runtime_kind="instant",
            immediate=True,
            burst=Burst(
                atk_scale=_number(s2.bb.get("atk_scale"), 1.0),
                radius=1.7,
                damage_type="arts",
            ),
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(
            splash_cluster_scale=_number(talent.get("damage_scale"), 1.0),
            splash_cluster_min=int(_number(talent.get("min_target_cnt"))),
            splash_cluster_radius=1.7,
        ),
        skills=skills,
        ignored_talent_keys=("damage_scale",),
        notes=("the S2 damage-over-time is not modeled",),
    )


def _aosta(operator: SimOperator) -> Kit:
    """奥斯塔: unblocked bleed and S2 bind."""

    talent = _talent_bb(operator)
    s2 = _skill(operator, "skchr_aosta_2")
    skills = {}
    if s2 is not None:
        skills["skchr_aosta_2"] = SkillKit(
            on_hit=(
                OnHitStatus(
                    key="bind",
                    duration=_number(s2.bb.get("attack@frozen_duration")),
                ),
            ),
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(
            on_hit_dot=Dot(
                damage=operator.atk * _number(talent.get("atk_scale")),
                duration=_number(talent.get("duration")),
                interval=1.0,
                damage_type="arts",
            )
            if _number(talent.get("duration")) > 0
            else None,
        ),
        skills=skills,
        notes=("the bleed is applied on every hit; the unblocked-only condition is approximate",),
    )


def _christ(operator: SimOperator) -> Kit:
    """Miss.Christine: S2 stops attacks and summons a spirit zone."""

    s2 = _skill(operator, "skchr_christ_2")
    skills: dict[str, SkillKit] = {}
    notes = ["the nervous-burst rider is not modeled"]
    if s2 is not None:
        skills["skchr_christ_2"] = SkillKit(
            no_attack=True,
            duration=_number(s2.bb.get("projectile_delay_time"), s2.duration),
            zone_scale=_number(s2.bb.get("atk_scale")),
            zone_radius=_number(s2.bb.get("projectile_range"), 1.5),
            zone_interval=_number(s2.bb.get("interval"), 1.0),
            zone_duration=_number(s2.bb.get("projectile_delay_time"), s2.duration),
            zone_damage_type="arts",
        )
        ep = _number(s2.bb.get("atk_scale_ep"))
        if ep > 0:
            notes.append(
                f"S2's atk_scale_ep {ep:g} extra elemental damage on "
                "nervous-burst targets has no zone elemental rider"
            )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        skills=skills,
        notes=tuple(notes),
    )


def _harold(operator: SimOperator) -> Kit:
    """哈洛德: ASPD healer; element damage reduction is pending."""

    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        notes=("element gauge healing and 我即军营's element cut are not modeled",),
    )


def _ctrail(operator: SimOperator) -> Kit:
    """云迹: airborne dodge and S2 slow; permanent flyer block is removed in data."""

    s1 = _skill(operator, "skchr_ctrail_1")
    skills: dict[str, SkillKit] = {}
    if s1 is not None:
        skills["skchr_ctrail_1"] = SkillKit(
            dodge_phys=_number(s1.bb.get("prob")),
            duration=_number(s1.bb.get("duration"), s1.duration),
        )
    notes = ["takeoff/landing and flying-only block are not modeled"]
    height = max(
        (
            _number(skill.bb.get("attack@height_offset"))
            for skill in (s1, _skill(operator, "skchr_ctrail_2"))
            if skill is not None
        ),
        default=0.0,
    )
    if height > 0:
        notes.append(
            f"S1/S2's attack@height_offset {height:g} is presentation only "
            "(upstream 0.4.2 marks it as such); the lane engine has no "
            "altitude offset or liftoff state"
        )
    s2 = _skill(operator, "skchr_ctrail_2")
    if s2 is not None and "attack@max_walk_target" in s2.bb:
        notes.append(
            f"S2's attack@max_walk_target "
            f"{int(_number(s2.bb['attack@max_walk_target']))} caps the "
            "walk-through targets; the lane engine keeps its ordinary selector"
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        skills=skills,
        notes=tuple(notes),
    )


def _ju(operator: SimOperator) -> Kit:
    """矩: high-weight damage and S2 low-HP extra hit."""

    s1 = _skill(operator, "skchr_ju_1")
    s2 = _skill(operator, "skchr_ju_2")
    skills: dict[str, SkillKit] = {}
    if s1 is not None:
        skills["skchr_ju_1"] = SkillKit(atk_scale=_number(s1.bb.get("atk_scale_s1"), 1.0))
    if s2 is not None:
        skills["skchr_ju_2"] = SkillKit(
            max_targets=max(1, int(_number(s2.bb.get("attack@max_target_s2"), 1))),
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        skills=skills,
        notes=("the dying/execute state and weight-based ATK multiplier are not modeled",),
    )


def _rosesa(operator: SimOperator) -> Kit:
    """瑰盐: healing-taken aura; S2's deferred damage is documented."""

    s2 = _skill(operator, "skchr_rosesa_2")
    notes = ["healing-taken aura is not modeled"]
    if s2 is not None:
        scale = _number(s2.bb.get("attack@damage_scale"), 0.8)
        final = _number(s2.bb.get("attack@final_duration"), 5.0)
        interval = max(0.1, _number(s2.bb.get("attack@interval"), 1.0))
        if final > 0:
            notes.append(
                f"S2's ally hits keep {scale:g} up front and defer the rest "
                f"over attack@final_duration {final:g}s in attack@interval "
                f"{interval:g}s ticks; the engine has no ally damage-deferral "
                "channel, so the hit is neither cut nor paid back over time"
            )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        notes=tuple(notes),
    )


def _caledo(operator: SimOperator) -> Kit:
    """镜匠 (char_4169_caledo): S1/S2 strike every enemy she is blocking.

    The talent's ``hp_ratio_1`` / ``hp_ratio_2`` are the 工匠的素养 regeneration
    during an element burst; a 狂躁 (necrosis) burst uses the second ratio.  The
    deterministic engine has no burst-conditioned regeneration hook, so the
    values are read here and recorded in the notes instead of being applied as
    a permanent regeneration (which would overstate the talent).

    The WP batch also lists ``slow_down_duration`` / ``talent_range_flag``, but
    those are not fields of this operator: in V3_1_1 they belong to 截云's S2
    and 诗怀雅's S1.  They are deliberately not read by this kit.

    S1/S2 necrosis conversion, S2's mirror injury cut and the module's
    blocking element-damage bonus are also not expressible in the current kit
    model.
    """

    talent = _talent_bb(operator)
    ratio1 = _number(talent.get("hp_ratio_1"))
    ratio2 = _number(talent.get("hp_ratio_2"))
    skills: dict[str, SkillKit] = {}
    s1 = _skill(operator, "skchr_caledo_1")
    if s1 is not None:
        s1_scale = s1.bb.get("atk_scale")
        skills["skchr_caledo_1"] = SkillKit(
            atk_scale=_number(s1_scale) if s1_scale is not None else None,
            hit_all_blocked=True,
        )
    if _skill(operator, "skchr_caledo_2") is not None:
        skills["skchr_caledo_2"] = SkillKit(hit_all_blocked=True)
    notes: list[str] = []
    if ratio1 > 0 or ratio2 > 0:
        notes.append(
            "工匠的素养 element-burst regen "
            f"(hp_ratio_1={ratio1:.0%}, hp_ratio_2={ratio2:.0%}) is not modeled: "
            "the engine has no burst-conditioned HP regen hook"
        )
    notes.append(
        "S1/S2 necrosis conversion, S2 mirror injury cut and the module's "
        "blocking element-damage bonus are not modeled"
    )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        skills=skills,
        ignored_talent_keys=tuple(
            key for key in ("max_hp", "hp_ratio_1", "hp_ratio_2") if key in talent
        ),
        notes=tuple(notes),
    )


def _notes_kit(
    operator: SimOperator,
    *,
    talent: Talent | None = None,
    skills: dict[str, SkillKit] | None = None,
    ignored: tuple[str, ...] = (),
    notes: tuple[str, ...] = (),
) -> Kit:
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=talent or Talent(),
        skills=skills or {},
        ignored_talent_keys=ignored,
        notes=notes,
    )


def _tier3_pianst(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        skills={"skchr_pianst_1": SkillKit(damage_type="arts")},
        notes=("the arts echo counter and S2 damage stacks are not modeled",),
    )


def _tier3_billro(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("charged-cast guards, per-enemy marks and the S3 ATK ramp are not modeled",),
    )


def _tier3_turdus(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator, "久病良医")
    scale = _number(talent.get("attack@chain.atk_scale_2"), 1.0)
    s1 = _skill(operator, "skchr_turdus_1")
    extra = _number(s1.bb.get("attack@chain.extra_value")) if s1 is not None else 0.0
    notes = [
        "the extra self-hop, chain falloff and S2 heal-over-time are "
        "approximated by the class healer",
    ]
    if scale > 1 or extra > 0:
        notes.append(
            f"天赋's attack@chain.atk_scale_2 {scale:g} self-hop heal and S1's "
            f"attack@chain.extra_value +{extra:g} extra jump need per-hop chain "
            "target selection; the chain-healer profile keeps its fixed jumps "
            "and 25% falloff"
        )
    if s1 is not None and "bonus_duration" in s1.bb:
        notes.append(
            f"S1's bonus_duration {_number(s1.bb.get('bonus_duration')):g}s is "
            "a temporary chain-heal rider; the generic healer has no timed "
            "per-hop bonus hook"
        )
    return _notes_kit(operator, notes=tuple(notes))


def _tier3_highmo(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator)
    return _notes_kit(
        operator,
        talent=Talent(
            on_kill_heal_ratio=_number(talent.get("hp_ratio")),
            on_kill_heal_radius=3.0,
        ),
        skills={"skchr_highmo_1": SkillKit(hits=2)},
        notes=("element gauge recovery and the S2-only kill heal are approximated",),
    )


def _tier3_hbound(operator: SimOperator) -> Kit:
    skills: dict[str, SkillKit] = {}
    for skill_id in ("skchr_hbound_1", "skchr_hbound_2"):
        skill = _skill(operator, skill_id)
        if skill is None:
            continue
        slow = abs(_number(skill.bb.get("move_speed")))
        skills[skill_id] = SkillKit(
            zone_scale=_number(skill.bb.get("atk_scale")),
            zone_radius=_number(skill.bb.get("projectile_range"), 1.5),
            zone_interval=1.0,
            zone_duration=_number(skill.bb.get("projectile_delay_time"), 8.0),
            zone_damage_type="arts",
            zone_statuses=(OnHitStatus(key="slow", duration=1.25, value=slow),) if slow > 0 else (),
        )
    return _notes_kit(
        operator,
        skills=skills,
        notes=("hit-rate reduction and weight-gated heavy bonuses are not modeled",),
    )


def _tier3_taraxa(operator: SimOperator) -> Kit:
    """风絮: liftoff, fly-key presentation and S2's splash heal are documented."""

    s1 = _skill(operator, "skchr_taraxa_1")
    s2 = _skill(operator, "skchr_taraxa_2")
    notes = ["liftoff/landing, heal splash and airborne-ally auras are not modeled"]
    skills: dict[str, SkillKit] = {}
    if s2 is not None:
        splash_num = max(1, int(_number(s2.bb.get("attack@splash_num"), 1)))
        skills["skchr_taraxa_2"] = SkillKit(
            atk_scale=_number(s2.bb.get("attack@atk"), 1.0),
            max_targets=splash_num,
        )
        notes.append(
            f"S2's attack@splash_num {splash_num} and attack@atk "
            f"{_number(s2.bb.get('attack@atk'), 1.0):g} are mapped to the "
            "skill target cap; heal splash remains unmodeled"
        )
    fly_values = {
        key: _number(skill.bb.get(key))
        for skill in (s1, s2)
        if skill is not None
        for key in (
            "attack@fly_duration",
            "attack@fly_end_duration",
            "attack@fly_height",
        )
        if key in skill.bb
    }
    if fly_values:
        notes.append(
            "S1/S2's "
            f"attack@fly_duration {fly_values.get('attack@fly_duration', 0.0):g}s, "
            "attack@fly_end_duration "
            f"{fly_values.get('attack@fly_end_duration', 0.0):g}s and "
            f"attack@fly_height {fly_values.get('attack@fly_height', 0.0):g} are "
            "animation only (upstream 0.4.2 notes the keys as presentation); the "
            "lane engine has no liftoff timer or altitude, so takeoff/landing "
            "changes no state"
        )
    if s2 is not None:
        heal_scale = _number(s2.bb.get("attack@heal_scale_2"))
        splash_num = max(0, int(_number(s2.bb.get("attack@splash_num"))))
        if heal_scale > 0:
            notes.append(
                f"S2's attack@heal_scale_2 {heal_scale:g} × ATK splash-heals up "
                f"to attack@splash_num {splash_num} nearby allies around the "
                "healed target; the engine has no ally splash-heal channel, so "
                "the extra heals do not land"
            )
    return _notes_kit(operator, skills=skills, notes=tuple(notes))


def _tier3_aurora(operator: SimOperator) -> Kit:
    """极光: S2 冷 on every attack; the frozen-target reroll is not modeled."""

    s2 = _skill(operator, "skchr_aurora_2")
    skills: dict[str, SkillKit] = {}
    notes = ["SP gating while not blocking, disarm and the S2 ammo count are not modeled"]
    if s2 is not None:
        cold = _number(s2.bb.get("attack@cold"))
        if cold > 0:
            # The data's atk_scale 2.5 is the frozen-target *replacement*
            # scale (base ATK, not the +45% skill ATK), so normal S2 hits
            # must stay at 1.0.
            skills["skchr_aurora_2"] = SkillKit(
                atk_scale=1.0,
                on_hit=(OnHitStatus(key="cold", duration=cold),),
            )
            notes.append(
                f"S2's attack@cold {cold:g} chills the targets it hits; normal "
                "hits stay at 1.0 ATK, while the frozen-target reroll at "
                "atk_scale 2.5 over the skilled ATK is not modeled"
            )
    return _notes_kit(operator, skills=skills, notes=tuple(notes))


def _tier3_kjera(operator: SimOperator) -> Kit:
    s2 = _skill(operator, "skchr_kjera_2")
    skills: dict[str, SkillKit] = {}
    notes = ["the drone sub-units and the low-tile ATK talent are not modeled"]
    if s2 is not None:
        extra = max(0, int(_number(s2.bb.get("attack@cnt"))))
        cold = _number(s2.bb.get("attack@cold"))
        chance = _number(s2.bb.get("attack@prob"), 1.0)
        statuses: tuple[OnHitStatus, ...] = ()
        if cold > 0 and chance > 0:
            statuses = (OnHitStatus(key="cold", duration=cold, chance=chance),)
        if extra > 0 or statuses:
            skills["skchr_kjera_2"] = SkillKit(
                drone_scale=float(extra),
                on_hit=statuses,
            )
        if extra > 0:
            notes.append(
                f"S2's attack@cnt +{extra} released drone is one bonus arts "
                "hit at the funnel ramp per attack; the release/lock/return "
                "cycle is not modeled"
            )
        if statuses:
            notes.append(
                f"S2's attack@cold {cold:g} rolls at attack@prob {chance:g} "
                "on her own attack; the drone hits share that single roll "
                "because the extra funnel hit has no status roll of its own"
            )
    return _notes_kit(operator, skills=skills, notes=tuple(notes))


def _tier3_slbell(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("enemy DEF/RES/ASPD auras and the low-HP fragile talent are not modeled",),
    )


def _tier3_udflow(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        talent=Talent(
            on_hit_dot=Dot(
                damage=90.0,
                duration=3.0,
                interval=1.0,
                damage_type="arts",
            )
        ),
        notes=("the sea-monster double DoT and stealth reveal are not modeled",),
    )


_ABYSSAL = (
    "char_263_skadi",
    "char_143_ghost",
    "char_218_cuttle",
    "char_474_glady",
    "char_1023_ghost2",
    "char_4145_ulpia",
)


def _tier3_skadi(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator)
    return _notes_kit(
        operator,
        talent=Talent(
            aura_atk_pct=_number(talent.get("atk")),
            aura_char_ids=_ABYSSAL,
            aura_radius=99.0,
            aura_include_self=True,
        ),
        notes=("the module revive and redeploy-time changes are not modeled",),
    )


def _tier3_blemsh(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("sleep, dynamic extra range and the S2 hp-regen zone are not modeled",),
    )


def _tier3_vulpis(operator: SimOperator) -> Kit:
    s3 = _skill(operator, "skchr_vulpis_3")
    skills = {"skchr_vulpis_3": SkillKit(hit_all_blocked=True)} if s3 else {}
    return _notes_kit(
        operator,
        skills=skills,
        notes=("DP generation, camouflage and decaying ASPD are not modeled",),
    )


def _tier3_vigil(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("the wolf pack lifecycle, per-wolf block and DP packets are not modeled",),
    )


def _tier3_brigid(operator: SimOperator) -> Kit:
    """水灯心: S2's boomerang sticks and cuts the target four more times."""

    s2 = _skill(operator, "skchr_brigid_2")
    skills: dict[str, SkillKit] = {}
    notes = ["the 20-hit dodge trigger and boomerang bounce targeting are not modeled"]
    if s2 is not None:
        cut_duration = _number(s2.bb.get("attack@cut_duration"))
        interval = _number(s2.bb.get("attack@interval"))
        cut_scale = _number(s2.bb.get("attack@cut_scale"), 1.0)
        cuts = max(0, round(cut_duration / interval)) if interval > 0 and cut_duration > 0 else 0
        if cuts > 0:
            # The main hit keeps its 100% ATK scale; every extra cut is
            # ``cut_scale`` × ATK one attack@interval apart.  SkillKit has one
            # scale for all hits, so the extra cuts are folded into the mean.
            hits = cuts + 1
            mean_scale = (1.0 + cuts * cut_scale) / hits
            sluggish = _number(s2.bb.get("attack@sluggish"))
            skills["skchr_brigid_2"] = SkillKit(
                atk_scale=mean_scale,
                hits=hits,
                on_hit=(OnHitStatus(key="sluggish", duration=sluggish),) if sluggish > 0 else (),
            )
            notes.append(
                f"S2's {cuts} extra cuts (attack@cut_duration {cut_duration:g}s "
                f"/ attack@interval {interval:g}s at attack@cut_scale "
                f"{cut_scale:g}) are folded into {hits} hits at the mean "
                f"{mean_scale:g} scale; the engine lands them together instead "
                "of one attack interval apart after the boomerang sticks"
            )
    return _notes_kit(operator, skills=skills, notes=tuple(notes))


def _tier3_archet(operator: SimOperator) -> Kit:
    skills: dict[str, SkillKit] = {}
    if _skill(operator, "skchr_archet_3") is not None:
        skills["skchr_archet_3"] = SkillKit(hits=3, max_targets=2)
    if _skill(operator, "skchr_archet_2") is not None:
        skills["skchr_archet_2"] = SkillKit(hits=5)
    notes = ["the shield-break SP and sniper SP timer are not modeled"]
    s1 = _skill(operator, "skchr_archet_1")
    if s1 is not None:
        extra = _number(s1.bb.get("atk_scale_2"))
        if extra > 0:
            # The main hit keeps the generic ``atk_scale``; the extra targets
            # around it should use atk_scale_2, but SkillKit applies one scale
            # to every selected target.
            notes.append(
                f"S1's atk_scale_2 {extra:g} extra targets share the main hit's "
                "scale because SkillKit has one scale per attack"
            )
    return _notes_kit(
        operator,
        skills=skills,
        notes=tuple(notes),
    )


def _tier3_kichi(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("kill-type damage stacks and the S2 status cycle are not modeled",),
    )


def _tier3_ethan(operator: SimOperator) -> Kit:
    """伊桑: bind talent, S1's poison and the module slow aura."""

    talent = _talent_bb(operator)
    s1 = _skill(operator, "skchr_ethan_1")
    notes = ["the module slow aura is not modeled"]
    dot = None
    if s1 is not None:
        damage = _number(s1.bb.get("attack@poison_damage"))
        duration = _number(s1.bb.get("attack@duration"))
        if damage > 0 and duration > 0:
            # S1 毒雾 is passive: every hit applies a flat arts poison that
            # ticks once per second for ``attack@duration`` s.  The talent DoT
            # channel executes the tick; S1's main-hit-only filter is not
            # modeled, so skill hits carry the poison too.
            dot = Dot(damage=damage, duration=duration, interval=1.0, damage_type="arts")
            notes.append(
                f"S1's attack@poison_damage {damage:g} for attack@duration "
                f"{duration:g}s is a 1 s arts poison on every hit; the "
                "main-hit-only filter is not modeled"
            )
    return _notes_kit(
        operator,
        talent=Talent(
            on_hit=(
                OnHitStatus(
                    key="bind",
                    duration=_number(talent.get("frozen_duration")),
                    chance=_number(talent.get("prob"), 1.0),
                ),
            ),
            on_hit_dot=dot,
        ),
        notes=tuple(notes),
    )


def _tier3_robrta(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=(
            "device stock, placement and shield layers are not modeled; "
            "the start token is data-driven",
        ),
    )


def _tier3_nothin(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("the merchant DP drain, ambush timer and random S2 branch are not modeled",),
    )


def _tier3_fang2(operator: SimOperator) -> Kit:
    skills: dict[str, SkillKit] = {}
    if _skill(operator, "skchr_fang2_1") is not None:
        skills["skchr_fang2_1"] = SkillKit(hits=2)
    if _skill(operator, "skchr_fang2_2") is not None:
        skills["skchr_fang2_2"] = SkillKit(hit_all_blocked=True)
    return _notes_kit(
        operator,
        skills=skills,
        notes=("DP refunds and kill DP are not modeled",),
    )


def _tier3_cathy(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("device shields and the shield-holder aura are not modeled",),
    )


def _tier3_pithst(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("triple-element gauge application is not modeled",),
    )


def _tier3_kazema(operator: SimOperator) -> Kit:
    s1 = _skill(operator, "skchr_kazema_1")
    skills = {}
    if s1 is not None:
        skills["skchr_kazema_1"] = SkillKit(atk_scale=_number(s1.bb.get("atk_scale"), 1.0))
    return _notes_kit(
        operator,
        skills=skills,
        notes=("doll substitution and the summon burst are not modeled",),
    )


def _tier3_malist(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator)
    s2 = _skill(operator, "skchr_malist_2")
    skills = {}
    if s2 is not None:
        skills["skchr_malist_2"] = SkillKit(hits=_text_count(s2.description, r"连续攻击(\d+)次", 2))
    return _notes_kit(
        operator,
        talent=Talent(
            crit_prob=_number(talent.get("prob")),
            crit_atk_pct=max(0.0, _number(talent.get("atk_scale"), 1.0) - 1.0),
        ),
        skills=skills,
        notes=("the funnel per-target ramp is provided by the profession profile",),
    )


def _tier3_alga(operator: SimOperator) -> Kit:
    """奥尔佳: S2's stop duration comes from ``attack@debuff_duration``."""

    s1 = _skill(operator, "skchr_alga_1")
    s2 = _skill(operator, "skchr_alga_2")
    skills: dict[str, SkillKit] = {}
    notes = ["the instructor aura and elite-enemy targeting are not modeled"]
    if s1 is not None:
        skills["skchr_alga_1"] = SkillKit(hits=2)
    if s2 is not None:
        duration = _number(s2.bb.get("attack@debuff_duration"))
        taunt = _number(s2.bb.get("attack@taunt_level"))
        statuses: tuple[OnHitStatus, ...] = ()
        if duration > 0:
            statuses = (OnHitStatus(key="sluggish", duration=duration),)
        if statuses:
            skills["skchr_alga_2"] = SkillKit(on_hit=statuses)
            notes.append(
                f"S2's attack@debuff_duration {duration:g}s stops each hit "
                "target; the enemy taunt status has no engine consumer"
            )
        if taunt:
            notes.append(
                f"S2's attack@taunt_level {taunt:g} is not modeled: the engine "
                "stores an enemy taunt timer but no enemy targeting path reads it"
            )
    return _notes_kit(operator, skills=skills, notes=tuple(notes))


def _tier3_buildr(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("DP packets, the delayed max-HP buff and per-cast toggle state are not modeled",),
    )


_CASTER_SUBS = (
    "corecaster",
    "splashcaster",
    "blastcaster",
    "chain",
    "funnel",
    "mystic",
    "phalanx",
    "primcaster",
)


def _tier4_ebnhlz(operator: SimOperator) -> Kit:
    s1 = _skill(operator, "skchr_ebnhlz_1")
    notes = [
        "stored energy types, tile-priority summoning and delayed remnant blasts are not modeled",
    ]
    if s1 is not None and "attack@cnt" in s1.bb:
        notes.append(
            f"S1's attack@cnt {_number(s1.bb.get('attack@cnt')):g} has no text "
            "or upstream consumer (0.4.2 marks it [unused]); the energy store "
            "is driven by times/times_2"
        )
    return _notes_kit(operator, notes=tuple(notes))


def _tier4_amgoat(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator)
    skills: dict[str, SkillKit] = {}
    notes = ["random deployment SP and the S2 RES shred/explosion order are not modeled"]
    s2 = _skill(operator, "skchr_amgoat_2")
    if s2 is not None:
        # The main target takes the explosion hit and then atk_scale_2 again
        # (1.55 + 1.55 = the data's 3.1), so two hits reproduce its total.
        # Splash victims should take one atk_scale hit; without a SkillKit
        # splash-ratio field they receive both hits instead.
        half = _number(s2.bb.get("atk_scale_2"), _number(s2.bb.get("atk_scale"), 1.0))
        skills["skchr_amgoat_2"] = SkillKit(
            atk_scale=half,
            hits=2,
            splash_radius=1.5,
        )
        notes.append(
            f"S2's atk_scale_2 {half:g} is applied twice to the main target "
            f"(the {2 * half:g} explosion) and also twice to splash victims, "
            "which should take it once; SkillKit has no splash-ratio field"
        )
    return _notes_kit(
        operator,
        talent=Talent(
            aura_atk_pct=_number(talent.get("atk")),
            aura_professions=_CASTER_SUBS,
            aura_radius=99.0,
            aura_include_self=True,
        ),
        skills=skills,
        notes=tuple(notes),
    )


def _tier4_helage(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator)
    skills: dict[str, SkillKit] = {}
    if _skill(operator, "skchr_helage_1") is not None:
        skills["skchr_helage_1"] = SkillKit(hits=2)
    if _skill(operator, "skchr_helage_2") is not None:
        skills["skchr_helage_2"] = SkillKit(hits=2)
    return _notes_kit(
        operator,
        talent=Talent(
            hp_aspd_max=_number(talent.get("min_attack_speed")),
            hp_aspd_threshold=_number(talent.get("min_hp_ratio")),
        ),
        skills=skills,
        notes=("the module revive and out-of-block regeneration are not modeled",),
    )


def _tier4_veen(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator, "战争技艺")
    war_value = _number(talent.get("attack@value"))
    war_duration = _number(talent.get("attack@duration"))
    war_max = int(_number(talent.get("attack@max_stack_cnt")))
    dot = None
    s3 = _skill(operator, "skchr_veen_3")
    skills: dict[str, SkillKit] = {}
    notes = ["dual energy resources, per-shot stacks and bounce targeting are not modeled"]
    if war_value > 0 and war_duration > 0:
        # 战争技艺 marks the target with a flat arts tick once per second for
        # ``attack@duration`` s.  The engine's DoT channel keeps one timer per
        # enemy, so the shipped 3-stack cap and the "never target a marked
        # enemy" selection rule are documented instead of executed.
        dot = Dot(damage=war_value, duration=war_duration, interval=1.0, damage_type="arts")
        notes.append(
            f"战争技艺's attack@value {war_value:g} for attack@duration "
            f"{war_duration:g}s is a 1 s arts DoT on every hit; the "
            f"attack@max_stack_cnt {war_max} stack cap is not modeled (one "
            "timer per enemy) and the engine still selects marked enemies"
        )
    if s3 is not None:
        base = _number(s3.bb.get("attack@base_atk_scale"), 1.0)
        bounce = _number(s3.bb.get("attack@bounce_atk_scale"), 1.0)
        if base > 0:
            skills["skchr_veen_3"] = SkillKit(atk_scale=base)
        notes.append(
            f"S3's attack@base_atk_scale {base:g} is the main bolt's scale; "
            f"attack@bounce_atk_scale {bounce:g} scales every released stored "
            "energy, but the engine's mystic store adds the stored energy as "
            "extra hits of the main bolt, so bounce hits use the main scale"
        )
        delay = _number(s3.bb.get("attack@delay"))
        if delay > 0:
            notes.append(
                f"S3's attack@delay {delay:g}s is a client flight/wind-up "
                "field: 0.4.2 never reads it, and the engine's bounce cadence "
                "is the fixed 0.5s kit interval"
            )
    return _notes_kit(
        operator,
        talent=Talent(on_hit_dot=dot),
        skills=skills,
        notes=tuple(notes),
    )


def _tier4_weedy(operator: SimOperator) -> Kit:
    skills: dict[str, SkillKit] = {}
    s1 = _skill(operator, "skchr_weedy_1")
    if s1 is not None:
        skills["skchr_weedy_1"] = SkillKit(
            push_force=int(_number(s1.bb.get("force"), 1)),
            push_mode="directional",
        )
    s2 = _skill(operator, "skchr_weedy_2")
    if s2 is not None:
        skills["skchr_weedy_2"] = SkillKit(
            push_force=int(_number(s2.bb.get("base_force_level"), 0)),
            push_mode="directional",
        )
    s3 = _skill(operator, "skchr_weedy_3")
    if s3 is not None:
        skills["skchr_weedy_3"] = SkillKit(
            runtime_kind="instant",
            immediate=True,
            burst=Burst(
                atk_scale=_number(s3.bb.get("atk_scale"), 1.0),
                radius=1.2,
                damage_type="arts",
            ),
            push_force=int(_number(s3.bb.get("force"), 1)),
            push_mode="directional",
            rupture_duration=_number(s3.bb.get("duration"), s3.duration or 5.0),
            rupture_per_tile=_number(s3.bb.get("value"), 1200.0) * _number(s3.bb.get("dist"), 1.0),
            rupture_interval=_number(s3.bb.get("interval"), 2.0 / 30.0),
            rupture_damage_type="true",
        )
    return _notes_kit(
        operator,
        skills=skills,
        notes=(
            "DP refunds and cannon deployment economy are not modeled; "
            "the cannon token is data-driven",
        ),
    )


def _tier4_lumen(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=(
            "abnormal-status cleanse, heal-over-time and the "
            "ammo-only-on-abnormal rule are not modeled",
        ),
    )


def _tier4_yu(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("teleport, firewall interception and burn-gauge damage are not modeled",),
    )


def _tier4_zumama(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=(
            "阻回 SP gating, blocked-enemy stun pulses and 庇护 "
            "strongest-source rules are not modeled",
        ),
    )


def _tier4_gnosis(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator)
    skills: dict[str, SkillKit] = {}
    if _skill(operator, "skchr_gnosis_1") is not None:
        skills["skchr_gnosis_1"] = SkillKit(hits=2)
    return _notes_kit(
        operator,
        talent=Talent(
            on_hit=(
                OnHitStatus(
                    key="cold",
                    duration=max(1.0, _number(talent.get("cold"), 1.0)),
                ),
            )
        ),
        skills=skills,
        notes=("freeze-duration mutation is not modeled",),
    )


def _tier4_ghost2(operator: SimOperator) -> Kit:
    notes = ["doll switching, HP-ratio swaps and per-target branches are not modeled"]
    s3 = _skill(operator, "skchr_ghost2_3")
    if s3 is not None:
        extra = _number(s3.bb.get("attack@atk_scale_ex"))
        if extra > 0:
            # 生存的重压: an attacked enemy whose HP ratio is ≥ hers takes
            # attack@atk_scale_ex × ATK extra phys.  SkillKit has no
            # per-target HP-ratio extra-hit hook, and a plain second hit would
            # also strike the lower-HP targets that must not take it.
            notes.append(
                f"S3's attack@atk_scale_ex {extra:g} extra physical hit on "
                "enemies whose HP ratio is ≥ hers has no per-target HP-ratio "
                "extra-hit hook; the normal skill hit stays 100% ATK"
            )
        hp_ratio = _number(s3.bb.get("attack@hp_ratio"))
        if hp_ratio > 0:
            notes.append(
                f"S3's attack@hp_ratio {hp_ratio:g} is the max-HP loss when the "
                "struck enemy's HP ratio is below hers (the ≥ branch takes "
                "attack@atk_scale_ex instead); the engine has no per-target "
                "HP-ratio branch or per-attack self-loss hook, so neither the "
                "loss nor the branch is modeled"
            )
    return _notes_kit(
        operator,
        skills={"skchr_ghost2_2": SkillKit(min_hp=1.0)},
        notes=tuple(notes),
    )


def _tier4_mizuki(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator)
    notes = ["the lowest-HP target selection and bind/stun riders are not modeled"]
    s3 = _skill(operator, "skchr_mizuki_3")
    if s3 is not None:
        loss = _number(s3.bb.get("attack@hp_ratio"))
        if loss > 0:
            notes.append(
                f"S3's attack@hp_ratio {loss:g} is the max-HP loss per attack "
                "while fewer than 3 enemies are in range; the engine's only "
                "self-damage field fires once at the cast, not per attack, so "
                "the loss is not modeled"
            )
    return _notes_kit(
        operator,
        talent=Talent(
            extra_arts_on_hit_scale=_number(talent.get("attack@mizuki_t_1.atk_scale")),
        ),
        notes=tuple(notes),
    )


def _tier4_fartth(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=(
            "wanted/extra-range targets, distance-scaled damage and dodge-ignore are not modeled",
        ),
    )


def _tier4_mlynar(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator)
    notes = [
        "the per-kill ramp reduction, ally-faction true damage and "
        "damage-origin marks are not modeled"
    ]
    base = _number(talent.get("atk_scale_base"), 1.0)
    up = _number(talent.get("atk_scale_up"), base)
    near = int(_number(talent.get("cnt")))
    kitted = Talent()
    if base > 0:
        # 游侠 scales every damage instance (normal attacks and skills), so the
        # base value lands in the generic per-hit multiplier.
        kitted = Talent(hit_damage_mult=base)
        notes.append(
            f"游侠's atk_scale_base {base:g} is applied to every hit through hit_damage_mult"
        )
    if base > 0 and up > base and near > 0:
        # The ≥cnt branch is dynamic (self-centred 1.5 tiles).  The engine has
        # no self-area damage multiplier, but splash_cluster_scale is a
        # target-centred "enough enemies nearby" multiplier applied to every
        # hit, so it carries the up/base ratio as an approximation.
        kitted = Talent(
            hit_damage_mult=base,
            splash_cluster_scale=up / base,
            splash_cluster_min=near,
            splash_cluster_radius=1.5,
        )
        notes.append(
            f"游侠's atk_scale_up {up:g} with ≥{near} nearby enemies is "
            f"approximated by splash_cluster_scale {up / base:g} over a "
            "target-centred 1.5-tile radius (the talent checks self-centred "
            "neighbours); it is not a permanent replacement for the base value"
        )
    return _notes_kit(
        operator,
        talent=kitted,
        skills={"skchr_mlynar_3": SkillKit(max_targets=5)},
        notes=tuple(notes),
    )


def _tier4_jesca2(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        skills={"skchr_jesca2_2": SkillKit(dodge_phys=0.75)},
        notes=("the mobile shield token, facing changes and extra shell are not modeled",),
    )


def _tier4_ironmn(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=(
            "device stock, enemy-camp summon and per-device auras are not "
            "modeled; start tokens are data-driven",
        ),
    )


def _tier4_judge(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator)
    notes = ["barrier kill-growth, barrier cap and 蓄力 SP are not modeled"]
    s1 = _skill(operator, "skchr_judge_1")
    if s1 is not None:
        extra = _number(s1.bb.get("atk_scale_2"))
        if extra > 0:
            # The extra arts rider follows the normal physical hit; SkillKit
            # has no per-skill extra-hit hook, and the generic lone-scale
            # fallback reads atk_scale_2 as the main hit instead.
            notes.append(
                f"S1's atk_scale_2 {extra:g} is an extra arts hit after the "
                "normal attack; the generic fallback applies it as the main hit"
            )
    return _notes_kit(
        operator,
        talent=Talent(
            on_deploy_shield_ratio=_number(talent.get("born_hp_ratio")),
            damage_reflect_scale=_number(talent.get("atk_scale")),
            damage_reflect_type="arts",
            damage_reflect_requires_shield=True,
        ),
        notes=tuple(notes),
    )


def _tier4_cqbw(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        skills={
            "skchr_cqbw_1": SkillKit(splash_radius=1.2),
            "skchr_cqbw_3": SkillKit(max_targets=3),
        },
        notes=(
            "delayed bombs with cached ATK, the arming mine delay and dodge "
            "ramp are not modeled; the mine token is data-driven",
        ),
    )


def _tier4_heyak(operator: SimOperator) -> Kit:
    s2 = _skill(operator, "skchr_heyak_2")
    notes = ["levitate/weight, silence on air hits and traveling whirlwinds are not modeled"]
    if s2 is not None:
        minimum = _number(s2.bb.get("attack@min_atk_scale"))
        if minimum > 0:
            notes.append(
                f"S2's attack@min_atk_scale {minimum:g} is the minimum whirlwind "
                "scale; the moving projectile is not represented by the fixed lane attack"
            )
    return _notes_kit(operator, notes=tuple(notes))


def _tier4_f12yin(operator: SimOperator) -> Kit:
    skills: dict[str, SkillKit] = {"skchr_f12yin_1": SkillKit(max_targets=2)}
    s3 = _skill(operator, "skchr_f12yin_3")
    if s3 is not None:
        skills["skchr_f12yin_3"] = SkillKit(
            push_force=int(_number(s3.bb.get("attack@force"), 1)),
            push_mode="radial",
        )
    return _notes_kit(
        operator,
        skills=skills,
        notes=("stance toggles and the weaken rider are not modeled",),
    )


def _tier4_slent2(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("the ramping 庇护 aura, undying window and night-lamp summon are not modeled",),
    )


def _tier4_cgbird(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator)
    return _notes_kit(
        operator,
        talent=Talent(
            aura_res_flat=_number(talent.get("magic_resistance")),
            aura_radius=3.5,
            aura_include_self=True,
        ),
        notes=(
            "phantom stock/economy and typed arts shields are not modeled; "
            "phantoms are data-driven tokens",
        ),
    )


def _tier4_qiubai(operator: SimOperator) -> Kit:
    lorx = _lorx_arts_on_hit(operator)
    notes = [
        "the first-hit guaranteed bind, bind-expiry AoE and "
        "status-conditional bonus are not modeled"
    ]
    if lorx > 0:
        notes.append(_lorx_note(lorx))
    return _notes_kit(
        operator,
        talent=Talent(
            on_hit=(OnHitStatus(key="bind", duration=3.0, chance=0.5),),
            extra_arts_on_hit_scale=lorx,
        ),
        notes=tuple(notes),
    )


def _tier4_pasngr(operator: SimOperator) -> Kit:
    s3 = _skill(operator, "skchr_pasngr_3")
    skills: dict[str, SkillKit] = {}
    if s3 is not None:
        skills["skchr_pasngr_3"] = SkillKit(
            zone_scale=_number(s3.bb.get("atk_scale"), 2.0),
            zone_radius=1.0,
            zone_interval=_number(s3.bb.get("interval"), 0.5),
            zone_duration=_number(s3.bb.get("duration"), 4.0),
            zone_damage_type="arts",
            zone_statuses=(
                OnHitStatus(
                    key="slow",
                    duration=0.5,
                    value=abs(_number(s3.bb.get("attack@sluggish"), 0.5)),
                ),
            ),
        )
    return _notes_kit(
        operator,
        skills=skills,
        notes=("the high-HP mark, adjacent-enemy ATK check and chain jumps are not modeled",),
    )


def _tier4_aglina(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator)
    return _notes_kit(
        operator,
        talent=Talent(
            aura_aspd=_number(talent.get("attack_speed")),
            aura_radius=99.0,
            aura_include_self=True,
        ),
        notes=("weightless and the off-skill global regeneration are not modeled",),
    )


def _tier4_bldsk(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("the kill SP gift, random ally buff and HP-loss plasma are not modeled",),
    )


def _tier4_hodrer(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator)
    base = _number(talent.get("atk_scale_2"), 1.0)
    held = _number(talent.get("atk_scale"), 1.0)
    notes = ["damage-origin marks and periodic true damage are not modeled"]
    if base > 1:
        # 及锋而试 scales every attack; a crusher's attacks land on the
        # enemies it blocks, so atk_scale_vs_blocked carries the base 110%.
        # The 140% stunned/bound branch has no target-status multiplier hook.
        notes.append(
            f"T1's atk_scale_2 {base:g} is applied only to enemies blocked by him "
            f"through atk_scale_vs_blocked; the atk_scale {held:g} stunned/bound "
            "branch is not modeled"
        )
    s3 = _skill(operator, "skchr_hodrer_3")
    skills: dict[str, SkillKit] = {}
    if s3 is not None:
        hp_ratio = _number(s3.bb.get("attack@hp_ratio"))
        if hp_ratio > 0:
            # S3 heals attack@hp_ratio of his max HP once per attack action
            # (upstream op-hodrer onAttack); SkillKit.self_heal_ratio runs at
            # the same point and turns the overflow into a shield.
            skills["skchr_hodrer_3"] = SkillKit(self_heal_ratio=hp_ratio)
            notes.append(
                f"S3's attack@hp_ratio {hp_ratio:g} self-heal lands once per "
                "attack through SkillKit.self_heal_ratio; the overflow becomes "
                "a shield"
            )
        burn = _number(s3.bb.get("attack@damage"))
        if burn > 0:
            # The mark is per enemy, lasts until the skill ends and only
            # covers enemies he (or they) already damaged; the zone_* kit
            # fields would hit every enemy in range and scale with ATK.
            notes.append(
                f"S3's attack@damage {burn:g} is the flat true damage of each "
                "marked enemy's 1s burn; the engine has no per-enemy skill "
                "mark/DoT channel, so the burn is not modeled"
            )
    return _notes_kit(
        operator,
        talent=Talent(atk_scale_vs_blocked=base if base > 1 else 1.0),
        skills=skills,
        notes=tuple(notes),
    )


def _tier4_sntlla(operator: SimOperator) -> Kit:
    s1 = _skill(operator, "skchr_sntlla_1")
    s2 = _skill(operator, "skchr_sntlla_2")
    skills: dict[str, SkillKit] = {}
    notes = ["the 20 s ATK/resist talent and the random icicle rows are not modeled"]
    if s1 is not None:
        skills["skchr_sntlla_1"] = SkillKit(
            push_force=int(_number(s1.bb.get("force"), 1)),
            push_mode="directional",
        )
    if s2 is not None:
        cold = _number(s2.bb.get("attack@cold"))
        scale = _number(s2.bb.get("attack@atk_scale"), 1.0)
        flat_bat = _number(s2.bb.get("base_attack_time"))
        # The generic parser stores ``base_attack_time`` as a relative
        # multiplier even though S2 carries a flat seconds cut (-2.4 s on the
        # 2.9 s attack interval).  SkillKit.bat_pct is additive, so add the
        # delta that turns the raw value into the intended multiplier.
        bat_pct = (
            flat_bat / operator.attack_interval - flat_bat if operator.attack_interval > 0 else 0.0
        )
        statuses: tuple[OnHitStatus, ...] = ()
        if cold > 0:
            statuses = (OnHitStatus(key="cold", duration=cold),)
        skills["skchr_sntlla_2"] = SkillKit(
            atk_scale=scale,
            splash_radius=1.5,
            bat_pct=bat_pct,
            on_hit=statuses,
        )
        notes.append(
            f"S2's icicles (attack@atk_scale {scale:g}, attack@cold {cold:g}) "
            f"are approximated as a 1.5 radius splash attack at the "
            f"{operator.attack_interval + flat_bat:g}s BAT; the random "
            "left/right/own row cycle and the 0.3 s fall delay are not modeled"
        )
    return _notes_kit(operator, skills=skills, notes=tuple(notes))


_WARRIOR_SUBS = (
    "fighter",
    "artsfghter",
    "sword",
    "hammer",
    "crusher",
    "librator",
    "musha",
    "reaper",
    "centurion",
    "charger",
    "instructor",
    "unyield",
    "primguard",
    "lord",
    "dreadnought",
)

_SUPPORT_SUBS = (
    "slower",
    "underminer",
    "blessing",
    "bard",
    "ritualist",
    "craftsman",
    "tactician",
    "summoner",
    "supportiveranger",
    "watchman",
    "skywalker",
)


def _tier5_agoat2(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=(
            "element gauge/heal, cached heal stacks and the field-wide 5-shot S3 are not modeled",
        ),
    )


def _tier5_headb2(operator: SimOperator) -> Kit:
    """怒潮凛冬: S3's ``atk_base`` + ``atk_step`` become five averaged hammer hits."""

    trait = _trait_bb(operator)
    talent_bb = _talent_bb(operator)
    skills: dict[str, SkillKit] = {}
    notes: list[str] = []
    s3 = _skill(operator, "skchr_headb2_3")
    if s3 is not None:
        atk_base = _number(s3.bb.get("atk_base"))
        atk_step = _number(s3.bb.get("atk_step"))
        # 无可抵挡 has five hammers (the count is only in the text); hammer k
        # uses ATK + atk_base + atk_step × (k − 1).  SkillKit has one ATK bonus
        # per attack, so five hits at the mean bonus preserve the total damage.
        hammers = 5
        if atk_base > 0 or atk_step > 0:
            mean_bonus = atk_base + atk_step * (hammers - 1) / 2.0
            skills["skchr_headb2_3"] = SkillKit(atk_pct=mean_bonus, hits=hammers)
            notes.append(
                f"S3's atk_base {atk_base:g} and atk_step {atk_step:g} × "
                f"{hammers - 1} hammers are folded into {hammers} hits at the "
                f"mean +{mean_bonus:g} ATK bonus; hammer timing, the 1.5 splash "
                "and the 高台 round are not modeled"
            )
        else:
            notes.append("S3's five hammers and their per-hammer step are not modeled")
    splash_scale = _number(talent_bb.get("attack@splash_atk_scale"))
    splash_cnt = int(_number(talent_bb.get("attack@splash_num")))
    if splash_scale <= 1:
        splash_scale = _number(trait.get("atk_scale_e"), 1.0)
    if splash_cnt <= 0:
        splash_cnt = int(_number(trait.get("cnt")))
    talent = Talent()
    if splash_scale > 1 and splash_cnt > 0:
        # HAM-X: ≥ cnt ground enemies around the target (the target counts)
        # scale every damage instance of the attack by atk_scale_e.
        talent = Talent(
            splash_cluster_scale=splash_scale,
            splash_cluster_min=splash_cnt,
            splash_cluster_radius=_number(trait.get("attack@ability_range_radius"), 1.0),
        )
        notes.append(
            f"HAM-X's atk_scale_e {splash_scale:g} with ≥{splash_cnt} enemies "
            "in the splash area is driven by splash_cluster; the 高台 round is "
            "not modeled"
        )
    share = _number(trait.get("attack@atk_scale_2"), 0.0)
    if share > 0:
        notes.append(
            f"the hammer trait's attack@atk_scale_2 {share:g} splash share is "
            "carried by the hammer profession on normal attacks; the engine "
            "uses the skill's own splash ratio while a skill runs, so S3's "
            "splash victims are not given this share"
        )
    notes.append("the all-field skill aura is not modeled")
    if talent_bb.get("attack@sluggish", 0) > 0:
        notes.append(
            f"talent attack@sluggish {_number(talent_bb.get('attack@sluggish')):g} "
            "is a presentation slow rider and has no attack-speed aura hook"
        )
    return _notes_kit(operator, talent=talent, skills=skills, notes=tuple(notes))


def _tier5_irene(operator: SimOperator) -> Kit:
    skills: dict[str, SkillKit] = {}
    if _skill(operator, "skchr_irene_1") is not None:
        skills["skchr_irene_1"] = SkillKit(hits=2)
    return _notes_kit(
        operator,
        skills=skills,
        notes=("per-instance DEF penetration, levitate and random bombardments are not modeled",),
    )


def _tier5_thorns(operator: SimOperator) -> Kit:
    lorx = _lorx_arts_on_hit(operator)
    notes = ["ranged double poison, stacks and the S2 spike counter are not modeled"]
    if lorx > 0:
        notes.append(_lorx_note(lorx))
    return _notes_kit(
        operator,
        talent=Talent(
            on_hit_dot=Dot(damage=140.0, duration=3.0, interval=1.0, damage_type="arts"),
            extra_arts_on_hit_scale=lorx,
        ),
        notes=tuple(notes),
    )


def _tier5_shu(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("sown tiles, profession auras and teleport marks are not modeled",),
    )


def _tier5_pepe(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator)
    trait = _trait_bb(operator)
    splash_scale = _number(trait.get("atk_scale_e"), 1.0)
    splash_cnt = int(_number(trait.get("cnt")))
    notes = ["kill-to-SP refund, random targeting and splash-stack growth are not modeled"]
    s2 = _skill(operator, "skchr_pepe_2")
    if s2 is not None and _number(s2.bb.get("attack_speed_extra")) > 0:
        notes.append(
            f"S2 attack_speed_extra {_number(s2.bb.get('attack_speed_extra')):g} "
            "is a hammer-module ASPD rider; the generic aura does not expose "
            "its temporary target scope"
        )
    kitted = Talent(
        aura_atk_pct=_number(talent.get("atk")),
        aura_professions=_WARRIOR_SUBS,
        aura_radius=99.0,
    )
    if splash_scale > 1 and splash_cnt > 0:
        # The HAM-X-style module: ≥ cnt enemies around the target (the target
        # counts) raise every instance of the attack to atk_scale_e.
        kitted = Talent(
            aura_atk_pct=kitted.aura_atk_pct,
            aura_professions=kitted.aura_professions,
            aura_radius=kitted.aura_radius,
            splash_cluster_scale=splash_scale,
            splash_cluster_min=splash_cnt,
            splash_cluster_radius=_number(trait.get("attack@ability_range_radius"), 1.0),
        )
        notes.append(
            f"the module's atk_scale_e {splash_scale:g} with ≥{splash_cnt} "
            "enemies in the splash area is driven by splash_cluster"
        )
    share = _number(trait.get("attack@atk_scale_2"), 0.0)
    if share > 0:
        notes.append(
            f"the hammer trait's attack@atk_scale_2 {share:g} splash share is "
            "carried by the hammer profession on normal attacks; a skill's "
            "splash ratio is not replaced by the trait share"
        )
    return _notes_kit(operator, talent=kitted, notes=tuple(notes))


def _tier5_sbell2(operator: SimOperator) -> Kit:
    """圣聆初雪: S2/S3 name their damage scale with ``attack@atk_scale_sN``."""

    s1 = _skill(operator, "skchr_sbell2_1")
    skills: dict[str, SkillKit] = {}
    if s1 is not None:
        skills["skchr_sbell2_1"] = SkillKit(
            push_force=int(_number(s1.bb.get("force"), 1)),
            push_mode="directional",
        )
    s2 = _skill(operator, "skchr_sbell2_2")
    if s2 is not None:
        skills["skchr_sbell2_2"] = SkillKit(
            atk_scale=_number(s2.bb.get("attack@atk_scale_s2"), 1.0)
        )
    s3 = _skill(operator, "skchr_sbell2_3")
    if s3 is not None:
        skills["skchr_sbell2_3"] = SkillKit(
            atk_scale=_number(s3.bb.get("attack@atk_scale_s3"), 1.0)
        )
    attract = _number(s3.bb.get("attract_time")) if s3 is not None else 0.0
    trig = int(_number(s1.bb.get("trig_cnt"))) if s1 is not None else 0
    notes = ["snow tiles, death prevention and freeze interactions are not modeled"]
    if attract or trig:
        notes.append(
            f"S1 attack@trig_cnt {trig} and S3 attract_time {attract:g}s "
            "control the token/freeze sequence; token timing is not modeled"
        )
    return _notes_kit(
        operator,
        skills=skills,
        notes=tuple(notes),
    )


def _tier5_svash2(operator: SimOperator) -> Kit:
    s3 = _skill(operator, "skchr_svash2_3")
    bird = _number(s3.bb.get("bird_atk_scale")) if s3 is not None else 0.0
    notes = ["DP/cost queue, the eye token and line targeting are not modeled"]
    if bird > 0:
        notes.append(
            f"the bird token's bird_atk_scale {bird:g} is recorded, but the "
            "engine has no summon-token attack channel"
        )
    return _notes_kit(
        operator,
        notes=tuple(notes),
    )


def _tier5_glady(operator: SimOperator) -> Kit:
    skills: dict[str, SkillKit] = {}
    for skill_id in ("skchr_glady_1", "skchr_glady_2"):
        skill = _skill(operator, skill_id)
        if skill is not None:
            skills[skill_id] = SkillKit(
                pull_force=int(_number(skill.bb.get("force"), 1)),
                pull_mode="front",
            )
    s3 = _skill(operator, "skchr_glady_3")
    if s3 is not None:
        skills["skchr_glady_3"] = SkillKit(
            zone_scale=_number(s3.bb.get("attack@atk_scale"), 0.85),
            zone_radius=1.5,
            zone_interval=1.5,
            zone_duration=_number(s3.bb.get("duration"), s3.duration or 8.0),
            zone_damage_type="arts",
            zone_statuses=(OnHitStatus(key="slow", duration=1.5, value=0.5),),
        )
    return _notes_kit(
        operator,
        skills=skills,
        notes=("pull physics, the moving tornado centre and the Abyssal aura are not modeled",),
    )


def _tier5_ulpia(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("kill-growth stats, pull/anchor movement and damage-taken healing are not modeled",),
    )


def _tier5_vvana(operator: SimOperator) -> Kit:
    # The chess table exposes this auto skill as ``_3`` even though its
    # upstream kit slot is S2; accept both ids so real records and fixtures
    # share the same runtime.
    s2 = _skill(operator, "skchr_vvana_2") or _skill(operator, "skchr_vvana_3")
    skills: dict[str, SkillKit] = {}
    notes = ["conversion shields, gauge riders and per-cast form changes are not modeled"]
    if s2 is not None:
        twice = _number(s2.bb.get("attack@atk_scale_twice"), 1.0)
        prob_twice = _number(s2.bb.get("attack@prob_twice"), -1.0)
        if prob_twice < 0:
            prob_twice = max(0.0, 1.0 - _number(s2.bb.get("attack@prob_once"), 1.0))
        if twice > 0 and 0.0 < prob_twice < 1.0:
            expected = 1.0 + prob_twice * (2.0 * twice - 1.0)
            skills[s2.skill_id] = SkillKit(
                atk_scale=expected,
                hit_all_blocked=True,
            )
            notes.append(
                f"S2's attack@atk_scale_twice {twice:g} with attack@prob_twice "
                f"{prob_twice:g} is collapsed to the expected {expected:g} scale "
                "per attack; the per-attack once/twice roll is not modeled "
                "(the 0.8/0.2 split becomes its mean)"
            )
        steal_aspd = _number(s2.bb.get("attack@steal_atk_speed"))
        if steal_aspd > 0:
            skill_id = s2.skill_id
            current = skills.get(skill_id, SkillKit())
            skills[skill_id] = SkillKit(
                runtime_kind=current.runtime_kind,
                duration=current.duration,
                atk_scale=current.atk_scale,
                aspd=steal_aspd,
                hit_all_blocked=current.hit_all_blocked,
            )
            notes.append(
                f"S2's attack@steal_atk_speed {steal_aspd:g} (cap "
                f"{_number(s2.bb.get('attack@steal_atk_speed_max')):g}) is "
                "applied as the deterministic skill ASPD rider"
            )
    return _notes_kit(operator, skills=skills, notes=tuple(notes))


def _tier5_lisa(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator)
    return _notes_kit(
        operator,
        talent=Talent(
            aura_sp_recovery=_number(talent.get("sp_recovery_per_sec")),
            aura_professions=_SUPPORT_SUBS,
            aura_radius=99.0,
        ),
        notes=("the sluggish fragile aura and S3 no-attack regeneration are not modeled",),
    )


def _tier5_demetr(operator: SimOperator) -> Kit:
    """贝洛内: S3's 35% damage roll is folded into an expected scale."""

    talent = _talent_bb(operator)
    s3 = _skill(operator, "skchr_demetr_3")
    skills: dict[str, SkillKit] = {}
    notes = ["stacking DEF shred, HP-ratio scaling and move-redeploy are not modeled"]
    if s3 is not None:
        timer_key = "attack@demetr_s3[target_timer].interval"
        stacks_key = "attack@demetr_s3[target_timer].time_stack"
        if timer_key in s3.bb and stacks_key in s3.bb:
            timer = _number(s3.bb.get(timer_key), 0.5)
            stacks = max(1.0, _number(s3.bb.get(stacks_key), 2.0))
            notes.append(
                f"S3's {timer_key} {timer:g}s × {stacks_key} {stacks:g} = a "
                f"{timer * stacks:g}s idle re-target timer that restarts with "
                "each damage instance; the engine has no move-redeploy/"
                "retarget hook, so the timer and the elite-kill retarget "
                "never fire"
            )
        prob = _number(s3.bb.get("attack@demetr_s3[bonus].prob"))
        prob_scale = _number(s3.bb.get("attack@demetr_s3[bonus].prob_atk_scale"), 1.0)
        if prob > 0 and prob_scale != 1.0:
            expected = 1.0 + prob * (prob_scale - 1.0)
            skills["skchr_demetr_3"] = SkillKit(atk_scale=expected)
            notes.append(
                f"S3's attack@demetr_s3[bonus].prob {prob:g} roll to deal "
                f"attack@demetr_s3[bonus].prob_atk_scale {prob_scale:g} × "
                f"damage is folded into the expected {expected:g} per hit; the "
                "engine has no per-hit random damage roll hook"
            )
        finish = _number(s3.bb.get("attack@finish_listener_duration"))
        if finish > 0:
            notes.append(
                f"S3's attack@finish_listener_duration {finish:g}s is the window "
                "after hitting an elite/leader during which its death re-targets "
                "him; the engine has no move-redeploy or elite-kill listener, so "
                "the re-target never fires"
            )
    def_pct = abs(_number(talent.get("attack@def")))
    def_duration = _number(talent.get("attack@def_dec_duration"))
    if def_pct > 0 and def_duration > 0:
        cap5 = int(_number(talent.get("attack@limited_stack_cnt")))
        cap8 = int(_number(talent.get("attack@s2_limited_stack_cnt")))
        notes.append(
            f"家族手段's attack@def_dec_duration {def_duration:g}s "
            f"{def_pct:.0%}-per-stack DEF shred ({cap5}/{cap8} stacks, final "
            "multiplicative) is not modeled: the enemy debuff channel only "
            "carries a flat DEF cut, not a stacked percentage multiplier"
        )
    return _notes_kit(operator, skills=skills, notes=tuple(notes))


def _tier5_siege2(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        talent=Talent(first_hit_tremble=_talent_tremble(operator, "首次造成伤害")),
        notes=("the talent-area aura, true damage and summon lions are not modeled",),
    )


def _tier5_rosmon(operator: SimOperator) -> Kit:
    s2 = _skill(operator, "skchr_rosmon_2")
    add_times = _number(s2.bb.get("add_times")) if s2 is not None else 0.0
    notes = ["DEF ignore, splash profile changes and the caster link are not modeled"]
    if add_times > 0:
        notes.append(
            f"S2's add_times +{add_times:g} extra aftershocks have no engine shock counter"
        )
    notes.append("tactical tokens are data-driven")
    return _notes_kit(operator, notes=tuple(notes))


def _tier5_etlchi(operator: SimOperator) -> Kit:
    """隐德来希: S3 summons 心烛 clones, which the engine cannot spawn."""

    s3 = _skill(operator, "skchr_etlchi_3")
    notes = ["max-HP stealing, blood-sickle zones and clone candles are not modeled"]
    if s3 is not None:
        hp_scale = _number(s3.bb.get("attack@max_hp_scale"))
        def_scale = _number(s3.bb.get("attack@def_scale"), 1.0)
        res_scale = _number(s3.bb.get("attack@magic_resistance_scale"), 1.0)
        notes.append(
            f"S3's 心烛 clones would copy attack@max_hp_scale {hp_scale:g}, "
            f"attack@def_scale {def_scale:g} and attack@magic_resistance_scale "
            f"{res_scale:g} of their target; the engine has no clone-enemy "
            "spawn channel, so the candles are not modeled"
        )
    steal = _number(_talent_bb(operator).get("attack@steal_hp"))
    steal_max = _number(_talent_bb(operator).get("attack@steal_hp_max"))
    if steal > 0:
        notes.append(
            f"talent attack@steal_hp {steal:g} capped by "
            f"attack@steal_hp_max {steal_max:g} is clone HP theft; no "
            "clone-enemy spawn channel is available"
        )
    return _notes_kit(operator, notes=tuple(notes))


def _tier5_demkni(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("timed ATK/DEF stacks, SP gifts and the S3 heal/slow field are not modeled",),
    )


def _tier5_halo2(operator: SimOperator) -> Kit:
    s2 = _skill(operator, "skchr_halo2_2")
    s3 = _skill(operator, "skchr_halo2_3")
    skills: dict[str, SkillKit] = {}
    notes = [
        "sluggish-to-ASPD stacks, target locks and the exact damage-transfer chain are not modeled"
    ]
    if s2 is not None:
        link = _number(s2.bb.get("atk_scale_link"), _number(s2.bb.get("atk_scale"), 1.0))
        main_targets = max(1, int(_number(s2.bb.get("max_target_attack"), 1)))
        linked = max(0, int(_number(s2.bb.get("max_target"))))
        if link > 0:
            skills["skchr_halo2_2"] = SkillKit(
                atk_scale=link,
                max_targets=main_targets + linked,
            )
            notes.append(
                f"S2's atk_scale_link {link:g} is an alias of the main atk_scale; "
                f"the kit selects {main_targets} main + {linked} linked target(s), "
                "but the generic force read pushes instead of pulling toward the "
                "target and farthest-target selection is not modeled"
            )
    if s3 is not None:
        share = _number(s3.bb.get("attack@atk_share"))
        linked = max(0, int(_number(s3.bb.get("attack@max_target"))))
        if share > 0 and linked > 0:
            skills["skchr_halo2_3"] = SkillKit(
                atk_scale=1.0 + share,
                max_targets=linked,
            )
            notes.append(
                f"S3's attack@atk_share {share:g} transfer between the {linked} "
                f"linked targets is collapsed into a {1.0 + share:g} scale on "
                "each hit; exact while two or more linked targets are hit, "
                "overstated in a single-target fight"
            )
    return _notes_kit(operator, skills=skills, notes=tuple(notes))


def _tier5_lmlee(operator: SimOperator) -> Kit:
    s3 = _skill(operator, "skchr_lmlee_3")
    skills: dict[str, SkillKit] = {}
    notes = ["merchant DP drain, guard counters and the delayed bomb are not modeled"]
    if s3 is not None:
        chance = _number(s3.bb.get("attack@prob_knockback"))
        force = int(_number(s3.bb.get("attack@force")))
        if chance > 0:
            skills["skchr_lmlee_3"] = SkillKit(push_force=max(1, force), push_mode="radial")
            notes.append(
                f"S3's attack@prob_knockback {chance:g} enables a radial "
                f"force-{max(1, force)} knockback; the conditional probability "
                "is collapsed to the deterministic displacement hook"
            )
    return _notes_kit(
        operator,
        skills=skills,
        notes=tuple(notes),
    )


def _tier5_closur(operator: SimOperator) -> Kit:
    """������: S3's repeated attack slow is represented by a capped hit slow."""

    s3 = _skill(operator, "skchr_closur_3")
    skills: dict[str, SkillKit] = {}
    notes = ["support-unit deployment, DP economy and the exact stack cadence are not modeled"]
    if s3 is not None:
        slow = _number(s3.bb.get("attack@slow_down"))
        duration = _number(s3.bb.get("attack@slow_down_time"))
        cap = int(_number(s3.bb.get("attack@slow_down_max")))
        if slow > 0 and duration > 0:
            skills["skchr_closur_3"] = SkillKit(
                on_hit=(OnHitStatus(key="slow", duration=duration, value=slow),)
            )
            notes.append(
                f"S3's attack@slow_down {slow:g} for attack@slow_down_time "
                f"{duration:g}s is applied per hit; attack@max_stack_cnt "
                f"{int(_number(s3.bb.get('attack@max_stack_cnt')))} and "
                f"attack@slow_down_max {cap:g} are recorded, while the engine "
                "keeps the strongest single slow instead of stack growth"
            )
    return _notes_kit(operator, skills=skills, notes=tuple(notes))


def _tier5_monstr(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("custom reconstruction summon, undying and chain-heal links are not modeled",),
    )


def _tier5_acrbot(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("the death explosion, cleanse/immunity and ally-targeting attacks are not modeled",),
    )


def _tier5_bgsnow(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("the typewriter token copy, DEF shred and front-line multipliers are not modeled",),
    )


def _tier5_flamtl(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("DP packets, the dodge riposte and the Kazimierz aura are not modeled",),
    )


def _tier5_tocka(operator: SimOperator) -> Kit:
    s3 = _skill(operator, "skchr_tocka_3")
    skills: dict[str, SkillKit] = {}
    notes = [
        "ally-attached trigger effects, decaying barriers and SP-ratio targeting are not modeled",
    ]
    if s3 is not None:
        duration = _number(s3.bb.get("bonus_duration"))
        initial = _number(s3.bb.get("bonus_init_atk"))
        decay = _number(s3.bb.get("bonus_atk_dec_per_sec"))
        mean_bonus = max(0.0, initial - decay * duration / 2.0)
        skills["skchr_tocka_3"] = SkillKit(
            runtime_kind="duration",
            duration=duration,
            atk_scale=_number(s3.bb.get("attack@atk_scale"), 1.0),
            atk_pct=mean_bonus,
            max_targets=max(1, int(_number(s3.bb.get("attack@max_target"), 1))),
        )
        notes.append(
            f"S3's bonus_init_atk {initial:g} decays by "
            f"bonus_atk_dec_per_sec {decay:g} over bonus_duration {duration:g}s; "
            f"runtime uses mean +{mean_bonus:g} ATK and records bonus_sp "
            f"{_number(s3.bb.get('bonus_sp')):g}"
        )
    talent = _talent_bb(operator)
    if "attack@t2_buff_duration" in talent:
        notes.append(
            f"talent attack@t2_atk {_number(talent.get('attack@t2_atk')):g}, "
            f"attack@t2_magic_atk_scale "
            f"{_number(talent.get('attack@t2_magic_atk_scale')):g} for "
            f"attack@t2_buff_duration "
            f"{_number(talent.get('attack@t2_buff_duration')):g}s is "
            "recorded; the conditional weaken/arts rider has no generic "
            "on-hit elemental hook"
        )
    return _notes_kit(
        operator,
        skills=skills,
        notes=tuple(notes),
    )


def _tier5_amiya3(operator: SimOperator) -> Kit:
    """阿米娅（医疗）: S2's opening volley slow comes from the debuff blackboard."""

    skills: dict[str, SkillKit] = {}
    s2 = _skill(operator, "skchr_amiya3_2")
    if s2 is not None:
        duration = _number(s2.bb.get("amiya3_s_2[debuff].duration"))
        slow = abs(_number(s2.bb.get("amiya3_s_2[debuff].move_speed")))
        if duration > 0 and slow > 0:
            # ``amiya3_s_2[debuff].duration`` is the debuff lifetime shared by
            # the -60 ASPD and -60% move speed riders.  Only the slow has an
            # engine status; the ASPD rider and the opening-volley-only
            # application are not modeled.
            skills["skchr_amiya3_2"] = SkillKit(
                on_hit=(OnHitStatus(key="slow", duration=duration, value=slow),),
            )
    return _notes_kit(
        operator,
        skills=skills,
        notes=(
            "the max-HP aura, heal-on-hit and once-per-battle true-damage phase "
            "are not modeled; S2's -60 ASPD debuff is not modeled and the slow "
            "is applied on every skill hit instead of only the opening volley",
        ),
    )


def _tier6_thorn2(operator: SimOperator) -> Kit:
    s3 = _skill(operator, "skchr_thorn2_3")
    per_interval = _number(s3.bb.get("atk_per_interval")) if s3 is not None else 0.0
    max_atk = _number(s3.bb.get("max_atk")) if s3 is not None else 0.0
    notes = [
        "drifting alchemy zones, healing-taken reduction and straight-road geometry are not modeled"
    ]
    ally_extra = _number(_talent_bb(operator).get("attack_speed_ally_extra"))
    if ally_extra > 0:
        notes.append(
            f"talent attack_speed_ally_extra {ally_extra:g} is an ally ASPD "
            "rider; the current aura scope cannot select the three lowest-block "
            "allies, so it remains evidence only"
        )
    ally_extra = _number(_talent_bb(operator).get("attack_speed_ally_extra"))
    if ally_extra > 0:
        notes.append(
            f"talent attack_speed_ally_extra {ally_extra:g} is an ally ASPD "
            "rider; the current aura scope cannot select the three lowest-block "
            "allies, so it remains evidence only"
        )
    if per_interval:
        notes.append(
            f"S3's enemy ATK ramp (atk_per_interval {per_interval:g} per stack, "
            f"max_atk {max_atk:g}) is not modeled"
        )
    if s3 is not None:
        scale = _number(s3.bb.get("atk_scale"))
        scale_per_interval = _number(s3.bb.get("atk_scale_per_interval"))
        max_scale = _number(s3.bb.get("max_atk_scale"))
        if scale_per_interval:
            # The zones anchor to the three lowest-block allies and ramp their
            # pulse damage every `interval`; the engine has no drifting or
            # ramping zone, so only the numbers are recorded.
            notes.append(
                f"S3's atk_scale_per_interval {scale_per_interval:g} ramps the "
                f"zone damage from atk_scale {scale:g} to max_atk_scale "
                f"{max_scale:g}; no drifting/ramping zone hook"
            )
    return _notes_kit(operator, notes=tuple(notes))


def _tier6_blaze2(operator: SimOperator) -> Kit:
    s2 = _skill(operator, "skchr_blaze2_2")
    s3 = _skill(operator, "skchr_blaze2_3")
    ammo_recover = _number(s3.bb.get("ammo_recover")) if s3 is not None else 0.0
    notes = [
        "burn gauge/burst riders, the downed shield state and burning ground tiles are not modeled"
    ]
    if s2 is not None:
        loss = _number(s2.bb.get("attack@hp_ratio"))
        if loss > 0:
            notes.append(
                f"S2's attack@hp_ratio {loss:g} costs her max HP on every attack; "
                "the engine has no per-attack self HP cost (SkillKit's "
                "self_damage_ratio fires once at the cast), so the cost is not "
                "modeled"
            )
    if ammo_recover > 0:
        notes.append(f"S3's ammo_recover +{ammo_recover:g} on burn bursts has no ammo-refill hook")
    return _notes_kit(operator, notes=tuple(notes))


def _tier6_skadi2(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator)
    return _notes_kit(
        operator,
        talent=Talent(
            aura_atk_pct=max(0.09, _number(talent.get("atk"))),
            aura_radius=3.0,
        ),
        notes=("the seaborn range union, damage transfer and true-damage tide are not modeled",),
    )


def _tier6_clemnt(operator: SimOperator) -> Kit:
    s2 = _skill(operator, "skchr_clemnt_2")
    skills: dict[str, SkillKit] = {}
    notes = ["cargo/passenger movement, delayed shell crosses and erosion gauge are not modeled"]
    if s2 is not None:
        skills["skchr_clemnt_2"] = SkillKit(
            atk_scale=_number(s2.bb.get("attack@physical_atk_scale"), 1.0),
            max_targets=max(1, int(_number(s2.bb.get("attack@max_target"), 1))),
        )
        notes.append(
            f"S2's attack@physical_atk_scale "
            f"{_number(s2.bb.get('attack@physical_atk_scale')):g} hits up to "
            f"{int(_number(s2.bb.get('attack@max_target')))} targets; passenger "
            f"caps are attack@max_passenger_cnt "
            f"{int(_number(s2.bb.get('attack@max_passenger_cnt')))} and "
            f"attack@max_passenger_mass {int(_number(s2.bb.get('attack@max_passenger_mass')))}"
        )
        water = _number(s2.bb.get("attack@water_element"))
        if water > 0:
            notes.append(
                f"S2 attack@water_element {water:g} is a water gauge packet; "
                "element gauge progression is outside SkillKit"
            )
    return _notes_kit(operator, skills=skills, notes=tuple(notes))


def _tier6_nearl2(operator: SimOperator) -> Kit:
    skills: dict[str, SkillKit] = {}
    if _skill(operator, "skchr_nearl2_3") is not None:
        skills["skchr_nearl2_3"] = SkillKit(true_damage_vs_blocked=True)
    return _notes_kit(
        operator,
        skills=skills,
        notes=("on-deploy true damage, hit shields and the S3 weapon token are not modeled",),
    )


def _tier6_whitw2(operator: SimOperator) -> Kit:
    skills: dict[str, SkillKit] = {}
    counts: dict[str, int] = {}
    for skill_id in ("skchr_whitw2_1", "skchr_whitw2_2", "skchr_whitw2_3"):
        skill = _skill(operator, skill_id)
        if skill is None:
            continue
        extra = max(0, int(_number(skill.bb.get("attack@cnt"))))
        counts[skill_id] = extra
        if extra > 0:
            skills[skill_id] = SkillKit(drone_scale=float(extra))
        magic = _number(skill.bb.get("attack@magic_atk_scale"))
        if magic > 0:
            current = skills.get(skill_id, SkillKit())
            skills[skill_id] = SkillKit(
                atk_scale=magic,
                drone_scale=current.drone_scale,
                damage_type="arts",
                splash_radius=_number(skill.bb.get("attack@range_radius")),
            )
    notes = ["virtual drones and HP-stage talents are not modeled"]
    silence = _number(_talent_bb(operator).get("attack@silence_duration"))
    if silence > 0:
        notes.append(
            f"talent attack@silence_duration {silence:g}s is applied on the "
            "element hit; the generic drone hit remains the deterministic approximation"
        )
    if skills:
        filled = ", ".join(
            f"{label} +{counts[skill_id]}"
            for skill_id, label in (
                ("skchr_whitw2_2", "S2"),
                ("skchr_whitw2_3", "S3"),
            )
            if counts.get(skill_id)
        )
        notes.append(
            f"attack@cnt drones ({filled}) are collapsed into one bonus arts "
            "hit at that scale per attack; the flying spread/lock/return drones "
            "and the hidden talent's 0 placeholder are not modeled"
        )
    return _notes_kit(operator, skills=skills, notes=tuple(notes))


def _tier6_logos(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator)
    addition = _number(talent.get("atk_addition"))
    res = _number(talent.get("magic_resistance"))
    notes = ["execute thresholds and projectile slowing are not modeled"]
    if addition or res:
        notes.append(
            f"剜魂具辞's +{addition:g} flat arts addition and {res:g} RES shred "
            "(atk_addition) have no target-debuff field"
        )
    skills: dict[str, SkillKit] = {}
    s1 = _skill(operator, "skchr_logos_1")
    if s1 is not None:
        kill_scale = _number(s1.bb.get("attack@kill_atk_scale"), 1.0)
        kill_damage = _number(s1.bb.get("attack@kill_damage"))
        notes.append(
            f"S1's attack@kill_atk_scale {kill_scale:g} and attack@kill_damage "
            f"{kill_damage:g} are an execute/true-damage rider; the engine has "
            "no target-HP execute hook, so the normal hit is retained"
        )
    s2 = _skill(operator, "skchr_logos_2")
    if s2 is not None:
        base = _number(s2.bb.get("attack@atk_scale_base"), 1.0)
        delta = _number(s2.bb.get("attack@atk_scale_delta"))
        max_n = max(0, int(_number(s2.bb.get("attack@max_stack_cnt"))))
        cooldown = _number(s2.bb.get("attack@cooldown"))
        if base > 0:
            # 提喻 hits the locked target every attack@cooldown s at
            # attack@atk_scale_base + attack@atk_scale_delta × n (n = hits so
            # far, capped).  The engine has no per-target hit counter, so the
            # ramp is averaged over the skill's hit count and the cadence is
            # forced through bat_pct.  Target switches reset the real ramp;
            # the averaged value therefore overstates multi-target fights.
            hits = max(1, int(s2.duration / cooldown + 1e-9)) if cooldown > 0 else 1
            total = sum(base + delta * min(n, max_n) for n in range(hits))
            mean_scale = total / hits
            args: dict[str, float] = {"atk_scale": mean_scale}
            if cooldown > 0 and operator.attack_interval > 0:
                args["bat_pct"] = cooldown / operator.attack_interval - 1.0
            skills["skchr_logos_2"] = SkillKit(**args)
            notes.append(
                f"S2's attack@atk_scale_base {base:g} + attack@atk_scale_delta "
                f"{delta:g} × n (n≤{max_n}) is averaged to {mean_scale:g} per "
                f"hit over {hits} hits and the {cooldown:g}s attack@cooldown "
                "cadence through bat_pct; per-target lock resets are not modeled"
            )
    return _notes_kit(operator, skills=skills, notes=tuple(notes))


def _tier6_mantra(operator: SimOperator) -> Kit:
    return _notes_kit(
        operator,
        notes=("palsy stacks, element bursts and chained neural bounces are not modeled",),
    )


def _tier6_nymph(operator: SimOperator) -> Kit:
    skills: dict[str, SkillKit] = {}
    notes = ["apoptosis burst riders, fear and per-hit stack growth are not modeled"]
    s3 = _skill(operator, "skchr_nymph_3")
    if s3 is not None:
        magic = _number(s3.bb.get("attack@magic_atk_scale"))
        split = _number(s3.bb.get("attack@split_atk_scale"))
        scale = magic if magic > 0 else split
        if scale > 0:
            skills["skchr_nymph_3"] = SkillKit(
                atk_scale=scale,
                damage_type="arts",
                max_targets=max(1, int(_number(s3.bb.get("attack@max_target"), 1))),
            )
        notes.append(
            f"S3's attack@magic_atk_scale {magic:g} / "
            f"attack@split_atk_scale {split:g} is the arts branch; "
            "apoptosis-gated conversion remains outside the generic damage hook"
        )
    return _notes_kit(operator, skills=skills, notes=tuple(notes))


def _tier6_haruka(operator: SimOperator) -> Kit:
    s2 = _skill(operator, "skchr_haruka_2")
    skills: dict[str, SkillKit] = {}
    notes = ["bubble shields, delayed break heals and levitate damage are not modeled"]
    talent = _talent_bb(operator)
    max_heal = int(_number(talent.get("attack@max_target_heal")))
    if max_heal:
        notes.append(
            f"trait attack@max_target_heal {max_heal} limits the healing target; "
            "the converted S2 damage path uses its explicit target cap"
        )
    if s2 is not None:
        extra = _number(s2.bb.get("atk_scale_extra"))
        targets = int(_number(s2.bb.get("max_target_extra")))
        if extra > 0:
            skills["skchr_haruka_2"] = SkillKit(
                atk_scale=extra,
                max_targets=max(1, targets),
                splash_radius=_number(s2.bb.get("ability_range_radius"), 1.0),
            )
            notes.append(
                f"S2's atk_scale_extra {extra:g} (heal × arts to {targets} nearby "
                f"enemies; attack@max_target_heal_add is "
                f"{int(_number(s2.bb.get('attack@max_target_heal_add')))}"
            )
    return _notes_kit(operator, skills=skills, notes=tuple(notes))


def _tier6_cetsyr(operator: SimOperator) -> Kit:
    s3 = _skill(operator, "skchr_cetsyr_3")
    s2 = _skill(operator, "skchr_cetsyr_2")
    notes = ["orbiting motes, inspire and HP-ratio equalization are not modeled"]
    trait_mul = _number(_talent_bb(operator).get("attack@trait_mul"))
    if trait_mul > 0:
        notes.append(
            f"talent attack@trait_mul {trait_mul:g} scales the orbiting-mote "
            "trait; no persistent trait-multiplier hook is available"
        )
    if s2 is not None and _number(s2.bb.get("unmoveable_duration")) > 0:
        notes.append(
            f"S2 unmoveable_duration {_number(s2.bb.get('unmoveable_duration')):g}s "
            "is a mote immobilize rider; no persistent unmoveable status hook exists"
        )
    if s3 is not None:
        cal = _number(s3.bb.get("attack@cetsyr_s_3[cal_hp_ratio].interval"))
        collect = _number(s3.bb.get("attack@cetsyr_s_3[collect_hp_ratio].interval"))
        if cal > 0 or collect > 0:
            notes.append(
                "S3's HP redistribution cadence "
                f"attack@cetsyr_s_3[cal_hp_ratio].interval {cal:g}s and "
                f"attack@cetsyr_s_3[collect_hp_ratio].interval {collect:g}s "
                "have no HP-equalization hook, so neither timer executes "
                "(upstream 0.4.2 also reads only cal_hp_ratio)"
            )
    return _notes_kit(operator, notes=tuple(notes))


def _tier6_surtr(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator)
    s3 = _skill(operator, "skchr_surtr_3")
    skills: dict[str, SkillKit] = {}
    if s3 is not None:
        skills["skchr_surtr_3"] = SkillKit(
            hp_drain_ratio=_number(s3.bb.get("hp_ratio"), 0.2),
            hp_drain_ramp_time=_number(s3.bb.get("duration"), 60.0),
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(
            res_ignore_flat=_number(talent.get("magic_resist_penetrate_fixed")),
            undying_once=True,
        ),
        skills=skills,
        notes=("the S2 single-target critical and ember retreat cycle are not modeled",),
    )


def _tier6_blkkgt(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator)
    skills: dict[str, SkillKit] = {}
    s1 = _skill(operator, "skchr_blkkgt_1")
    if s1 is not None:
        scale = _number(s1.bb.get("atk_scale_s1"), 1.0)
        targets = max(1, int(_number(s1.bb.get("max_target"), 1)))
        # S1 is the next attack: up to max_target ground enemies, each hit
        # twice at atk_scale_s1.  Her melee profession already excludes air;
        # the 3×3 selection is approximated by her normal attack range.
        skills["skchr_blkkgt_1"] = SkillKit(
            atk_scale=scale,
            hits=2,
            max_targets=targets,
        )
    s2 = _skill(operator, "skchr_blkkgt_2")
    blocked_hits = 0
    unblocked_hits = 0
    if s2 is not None:
        unblocked_hits = max(1, int(_number(s2.bb.get("blkkgt_s_2[not_blocked].trig_cnt"), 1)))
        blocked_hits = max(
            unblocked_hits,
            int(_number(s2.bb.get("blkkgt_s_2[blocked].trig_cnt"), unblocked_hits)),
        )
        skills["skchr_blkkgt_2"] = SkillKit(
            atk_scale=_number(s2.bb.get("dot_scale"), 1.0),
            hits=unblocked_hits,
            max_targets=max(1, int(_number(s2.bb.get("max_target"), 1))),
        )
    notes = ["DEF ignore and the S3 channelled slashes are not modeled"]
    if s1 is not None:
        notes.append(
            "S1's atk_scale_s1 "
            f"{_number(s1.bb.get('atk_scale_s1'), 1.0):g} × two hits on up to "
            f"{max(1, int(_number(s1.bb.get('max_target'), 1)))} enemies are "
            "mapped through SkillKit; the 3×3 ground-only selection is "
            "approximated by her normal range"
        )
    if s2 is not None:
        notes.append(
            f"S2's blkkgt_s_2[not_blocked].trig_cnt {unblocked_hits} and "
            f"blkkgt_s_2[blocked].trig_cnt {blocked_hits} use the unblocked "
            "count in SkillKit; blocked-target extra cadence is not modeled"
        )
    return _notes_kit(
        operator,
        talent=Talent(
            crit_prob=_number(talent.get("prob")),
            crit_atk_pct=max(0.0, _number(talent.get("atk_scale"), 1.0) - 1.0),
            crit_tremble=_talent_tremble(operator, "造成伤害时"),
        ),
        skills=skills,
        notes=tuple(notes),
    )


def _tier6_mcnist(operator: SimOperator) -> Kit:
    s1 = _skill(operator, "skchr_mcnist_1")
    notes = ["barrier type filtering, token redeploy and delayed cross blasts are not modeled"]
    if s1 is not None:
        times = max(0, int(_number(s1.bb.get("attack@times"))))
        interval = _number(s1.bb.get("attack@interval"))
        if times > 1 and interval > 0:
            notes.append(
                f"S1's attack@times {times} strikes are spaced attack@interval "
                f"{interval:g}s apart after impact; the engine resolves all "
                f"{times} hits of the volley at once, so the cadence is not "
                "modeled"
            )
    return _notes_kit(operator, notes=tuple(notes))


def _tier6_oxi(operator: SimOperator) -> Kit:
    # 怒火 is data-driven: the generic static-effect parser reads
    # arcane_idle_delay / arcane_step_interval / arcane_step / arcane_max and
    # deterministic.py applies the idle-ramped arts multiplier.
    s2 = _skill(operator, "skchr_oxi_2")
    skills: dict[str, SkillKit] = {}
    notes = [
        "burn gauge/footprints and lane volleys are not modeled; "
        "the 怒火 arcane multiplier is data-driven",
    ]
    if s2 is not None:
        buffed = _number(s2.bb.get("attack@buffed_attack_atk_scale"), 1.0)
        duration = _number(s2.bb.get("stack_duration"), 5.0)
        skills["skchr_oxi_2"] = SkillKit(
            runtime_kind="duration",
            duration=duration,
            hit_all_blocked=True,
            atk_scale=buffed,
        )
        notes.append(
            f"S2's attack@buffed_attack_atk_scale {buffed:g} buffed attack is "
            f"modeled as a {duration:g}s window whose attacks hit every blocked "
            "enemy; the 5-stack ATK/DEF ramp, the shelter decay and the "
            "retaliate blast are not modeled"
        )
    return _notes_kit(operator, skills=skills, notes=tuple(notes))


def _tier6_dusk(operator: SimOperator) -> Kit:
    talent = _talent_bb(operator)
    token_duration = _number(talent.get("attack@tokenduration"))
    notes = ["token move/refresh is not modeled; the dragon token is data-driven"]
    if token_duration > 0:
        notes.append(
            f"talent attack@tokenduration {token_duration:g}s is recorded; "
            "token lifetime is owned by the data-driven summon path"
        )
    return _notes_kit(
        operator,
        talent=Talent(
            on_kill_atk_pct=_number(talent.get("atk")),
            on_kill_atk_max=int(_number(talent.get("max_stack_cnt"))),
        ),
        notes=tuple(notes),
    )


def _lemuen_aim_ramp(bb: dict[str, float]) -> tuple[float, float, float, int]:
    """(main, ex per step, fin cap, steps) of 归乡邀约's aim ramp.

    The ramp runs ``attack@interval`` steps for up to ``attack@aim_duration``
    seconds (``attack@trig_cnt`` caps the steps) and fires the aimed shot at
    the reached scale.
    """

    main = _number(bb.get("attack@main_atk_scale"), 1.0)
    extra = _number(bb.get("attack@ex_atk_scale"))
    final = _number(bb.get("attack@fin_atk_scale"), main)
    if final <= 0:
        final = main
    interval = max(0.05, _number(bb.get("attack@interval"), 0.25))
    duration = _number(bb.get("attack@aim_duration"), 2.5)
    max_steps = max(0, int(_number(bb.get("attack@trig_cnt"), 10)))
    steps = min(max_steps, int(duration / interval + 1e-9))
    return main, extra, final, steps


def _lemuen_aim_scale(bb: dict[str, float]) -> float:
    """Final scale of 归乡邀约's ramp: main + ex × steps, capped by fin."""

    main, extra, final, steps = _lemuen_aim_ramp(bb)
    return min(final, main + extra * steps)


def _tier6_lemuen(operator: SimOperator) -> Kit:
    """蕾缪安: ammo bonus, S2's full-charge aim and S3's lock cadence."""

    talent = _talent_bb(operator)
    add_count = int(max(0.0, _number(talent.get("add_count"))))
    skills: dict[str, SkillKit] = {}
    notes = [
        "wanted timers and delayed shells are not modeled; the 20 s delay of "
        "逃犯引渡手续 is not modeled, so add_count applies to every cast; "
        "the laterano-bond ex_add_count for allied ammo skills is not modeled"
    ]
    for skill_id in ("skchr_lemuen_1", "skchr_lemuen_2", "skchr_lemuen_3"):
        skill = _skill(operator, skill_id)
        if skill is None:
            continue
        bb = skill.bb
        base_ammo = int(max(0.0, _number(bb.get("attack@trigger_time"))))
        ammo = base_ammo + add_count if base_ammo > 0 and add_count > 0 else base_ammo
        args: dict[str, object] = {}
        if ammo > 0:
            # SkillKit.ammo replaces the parsed magazine.
            args["ammo"] = ammo
        if skill_id == "skchr_lemuen_2":
            scale = _lemuen_aim_scale(bb)
            main, extra, final, steps = _lemuen_aim_ramp(bb)
            if scale > 0:
                args["atk_scale"] = scale
            notes.append(
                f"S2's attack@aim_duration {_number(bb.get('attack@aim_duration'), 2.5):g}s "
                f"and attack@interval {_number(bb.get('attack@interval'), 0.25):g}s ramp "
                f"from attack@main_atk_scale {main:g} by attack@ex_atk_scale "
                f"{extra:g} × {steps} steps, capped by attack@fin_atk_scale "
                f"{final:g}, and is applied at its full-charge scale {scale:g} "
                "to every ammo shot; the aim lock, the per-step timing and the "
                "early-fire threshold are not modeled"
            )
        elif skill_id == "skchr_lemuen_3":
            interval = max(0.05, _number(bb.get("attack@aim_interval"), 0.5))
            shell_scale = _number(bb.get("attack@proj_atk_scale_1"), 1.0)
            radius = _number(
                bb.get("attack@dist_2"),
                _number(bb.get("attack@projectile_range"), 1.5),
            )
            inner = _number(bb.get("attack@dist_1"))
            spread = _number(bb.get("attack@emit_offset"))
            outer_scale = _number(bb.get("attack@proj_atk_scale_2"), shell_scale)
            limited_hits = max(1, int(_number(bb.get("attack@limited_hit_time"), 1)))
            if interval > 0 and shell_scale > 0 and ammo > 0:
                # S3 locks one target every attack@aim_interval s (one bullet
                # each) and fires the shells after the skill ends.  The engine
                # has no post-skill shells, so the locks become zero-damage
                # attacks at the same cadence and a zone pulses once per lock.
                args.update(
                    atk_scale=0.0,
                    bat_pct=(
                        interval / operator.attack_interval - 1.0
                        if operator.attack_interval > 0
                        else 0.0
                    ),
                    zone_scale=shell_scale,
                    zone_radius=radius,
                    zone_interval=interval,
                    zone_duration=interval * ammo,
                    zone_damage_type="phys",
                )
                notes.append(
                    f"S3's attack@aim_interval {interval:g}s × {ammo} locks is "
                    f"modeled as {ammo} zero-damage lock attacks plus a "
                    f"{interval * ammo:g}s zone pulsing proj_atk_scale_1 "
                    f"{shell_scale:g} within attack@dist_2 {radius:g}; the "
                    f"attack@dist_1 {inner:g} inner band and the outer "
                    f"attack@proj_atk_scale_2 {outer_scale:g} band collapse "
                    f"into the one zone scale, the attack@emit_offset {spread:g} "
                    f"attack@limited_hit_time {limited_hits} limits each lock's "
                    "impact count; the inner/outer bands, random impact offset, and mark tracking "
                    "plus the post-skill shells are not modeled"
                )
        if args:
            skills[skill_id] = SkillKit(**args)
    return _notes_kit(operator, skills=skills, notes=tuple(notes))


def _tier6_mlyss(operator: SimOperator) -> Kit:
    s3 = _skill(operator, "skchr_mlyss_3")
    notes = ["the water-copy token, stat stealing and clone splits are not modeled"]
    if s3 is not None:
        duration = _number(s3.bb.get("mlyss_s_3[unmoveable].duration"))
        if duration > 0:
            notes.append(
                f"S3 mlyss_s_3[unmoveable].duration {duration:g}s is a token "
                "immobilize rider; no token status hook is available"
            )
    return _notes_kit(
        operator,
        notes=tuple(notes),
    )


def _tier6_pallas(operator: SimOperator) -> Kit:
    skills: dict[str, SkillKit] = {}
    talent = _talent_bb(operator)
    if _skill(operator, "skchr_pallas_1") is not None:
        skills["skchr_pallas_1"] = SkillKit(hits=2)
    notes = ["the Minos peak-performance aura, heal-on-damage and blessing holder are not modeled"]
    peak = _number(talent.get("peak_performance.hp_ratio"))
    peak_atk = _number(talent.get("peak_performance.atk"))
    if peak > 0:
        notes.append(
            f"peak_performance.hp_ratio {peak:g} gates the "
            f"peak_performance.atk {peak_atk:g} ally bonus; the engine lacks "
            "an adjacent-ally HP-conditioned aura"
        )
    return _notes_kit(
        operator,
        skills=skills,
        notes=tuple(notes),
    )


def _tinman(operator: SimOperator) -> Kit:
    """锡人: alchemy zones with ally regeneration."""

    skills: dict[str, SkillKit] = {}
    for skill_id in ("skchr_tinman_1", "skchr_tinman_2"):
        skill = _skill(operator, skill_id)
        if skill is None:
            continue
        skills[skill_id] = SkillKit(
            zone_scale=_number(skill.bb.get("atk_scale")),
            zone_radius=_number(skill.bb.get("projectile_range"), 1.0),
            zone_interval=1.0,
            zone_duration=_number(skill.bb.get("projectile_delay_time"), 8.0),
            zone_damage_type="arts",
            zone_ally_regen_ratio=_number(skill.bb.get("hp_recovery_per_sec_ratio")),
        )
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        skills=skills,
        notes=("the wither amplification and S1 weaken are not modeled",),
    )


def _mitm(operator: SimOperator) -> Kit:
    """渡桥: the junk cart token is not part of the current token table."""

    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        notes=("the junk-cart token, wreckage and DP packets are not modeled",),
    )


_BUILDERS = {
    "char_4207_branch": _branch,
    "char_127_estell": _estell,
    "char_185_frncat": _frncat,
    "char_347_jaksel": _jaksel,
    "char_325_bison": _bison,
    "char_219_meteo": _meteo,
    "char_140_whitew": _whitew,
    "char_469_indigo": _indigo,
    "char_193_frostl": _frostl,
    "char_237_gravel": _gravel,
    "char_129_bluep": _bluep,
    "char_150_snakek": _snakek,
    "char_381_bubble": _bubble,
    "char_143_ghost": _ghost,
    # Tier 1/2 batch: data-driven or engine-expressible hand kits.
    "char_183_skgoat": _skgoat,
    "char_199_yak": _yak,
    "char_496_wildmn": _wildmn,
    "char_194_leto": _leto,
    "char_367_swllow": _swllow,
    "char_328_cammou": _cammou,
    "char_4041_chnut": _chnut,
    "char_4166_varkis": _varkis,
    "char_492_quercu": _quercu,
    "char_337_utage": _utage,
    "char_258_podego": _podego,
    "char_1027_greyy2": _greyy2,
    "char_135_halo": _halo,
    "char_218_cuttle": _cuttle,
    "char_274_astesi": _astesi,
    "char_333_sidero": _sidero,
    "char_195_glassb": _glassb,
    "char_499_kaitou": _kaitou,
    "char_4139_papyrs": _papyrs,
    "char_4211_snhunt": _snhunt,
    "char_4031_liesel": _liesel,
    "char_346_aosta": _aosta,
    "char_4198_christ": _christ,
    "char_4114_harold": _harold,
    "char_4165_ctrail": _ctrail,
    "char_4221_ju": _ju,
    "char_4163_rosesa": _rosesa,
    # V3_1_1 operator.
    "char_4169_caledo": _caledo,
    "char_4151_tinman": _tinman,
    "char_4147_mitm": _mitm,
    # Tier 3.
    "char_4047_pianst": _tier3_pianst,
    "char_426_billro": _tier3_billro,
    "char_4224_turdus": _tier3_turdus,
    "char_4066_highmo": _tier3_highmo,
    "char_4232_hbound": _tier3_hbound,
    "char_4222_taraxa": _tier3_taraxa,
    "char_422_aurora": _tier3_aurora,
    "char_4013_kjera": _tier3_kjera,
    "char_174_slbell": _tier3_slbell,
    "char_4137_udflow": _tier3_udflow,
    "char_263_skadi": _tier3_skadi,
    "char_423_blemsh": _tier3_blemsh,
    "char_4026_vulpis": _tier3_vulpis,
    "char_427_vigil": _tier3_vigil,
    "char_4177_brigid": _tier3_brigid,
    "char_332_archet": _tier3_archet,
    "char_4203_kichi": _tier3_kichi,
    "char_355_ethan": _tier3_ethan,
    "char_484_robrta": _tier3_robrta,
    "char_455_nothin": _tier3_nothin,
    "char_1036_fang2": _tier3_fang2,
    "char_4162_cathy": _tier3_cathy,
    "char_616_pithst": _tier3_pithst,
    "char_4016_kazema": _tier3_kazema,
    "char_4054_malist": _tier3_malist,
    "char_4245_alga": _tier3_alga,
    "char_488_buildr": _tier3_buildr,
    # Tier 4.
    "char_4046_ebnhlz": _tier4_ebnhlz,
    "char_180_amgoat": _tier4_amgoat,
    "char_188_helage": _tier4_helage,
    "char_4226_veen": _tier4_veen,
    "char_400_weedy": _tier4_weedy,
    "char_4042_lumen": _tier4_lumen,
    "char_2026_yu": _tier4_yu,
    "char_416_zumama": _tier4_zumama,
    "char_206_gnosis": _tier4_gnosis,
    "char_1023_ghost2": _tier4_ghost2,
    "char_437_mizuki": _tier4_mizuki,
    "char_430_fartth": _tier4_fartth,
    "char_4064_mlynar": _tier4_mlynar,
    "char_1034_jesca2": _tier4_jesca2,
    "char_4072_ironmn": _tier4_ironmn,
    "char_4065_judge": _tier4_judge,
    "char_113_cqbw": _tier4_cqbw,
    "char_4027_heyak": _tier4_heyak,
    "char_264_f12yin": _tier4_f12yin,
    "char_1031_slent2": _tier4_slent2,
    "char_179_cgbird": _tier4_cgbird,
    "char_4082_qiubai": _tier4_qiubai,
    "char_472_pasngr": _tier4_pasngr,
    "char_291_aglina": _tier4_aglina,
    "char_171_bldsk": _tier4_bldsk,
    "char_341_sntlla": _tier4_sntlla,
    "char_4088_hodrer": _tier4_hodrer,
    # Tier 5 (可露希尔 remains explicitly out of scope).
    "char_1016_agoat2": _tier5_agoat2,
    "char_1051_headb2": _tier5_headb2,
    "char_4009_irene": _tier5_irene,
    "char_293_thorns": _tier5_thorns,
    "char_2025_shu": _tier5_shu,
    "char_4058_pepe": _tier5_pepe,
    "char_1046_sbell2": _tier5_sbell2,
    "char_1045_svash2": _tier5_svash2,
    "char_474_glady": _tier5_glady,
    "char_4145_ulpia": _tier5_ulpia,
    "char_4098_vvana": _tier5_vvana,
    "char_4228_closur": _tier5_closur,
    "char_358_lisa": _tier5_lisa,
    "char_4037_demetr": _tier5_demetr,
    "char_1019_siege2": _tier5_siege2,
    "char_391_rosmon": _tier5_rosmon,
    "char_4010_etlchi": _tier5_etlchi,
    "char_202_demkni": _tier5_demkni,
    "char_1047_halo2": _tier5_halo2,
    "char_322_lmlee": _tier5_lmlee,
    "char_4179_monstr": _tier5_monstr,
    "char_618_acrbot": _tier5_acrbot,
    "char_4055_bgsnow": _tier5_bgsnow,
    "char_420_flamtl": _tier5_flamtl,
    "char_4244_tocka": _tier5_tocka,
    "char_1037_amiya3": _tier5_amiya3,
    # Tier 6 (酒神 remains explicitly out of scope).
    "char_1039_thorn2": _tier6_thorn2,
    "char_1040_blaze2": _tier6_blaze2,
    "char_1012_skadi2": _tier6_skadi2,
    "char_4231_clemnt": _tier6_clemnt,
    "char_1014_nearl2": _tier6_nearl2,
    "char_1038_whitw2": _tier6_whitw2,
    "char_4133_logos": _tier6_logos,
    "char_4204_mantra": _tier6_mantra,
    "char_4146_nymph": _tier6_nymph,
    "char_4202_haruka": _tier6_haruka,
    "char_4134_cetsyr": _tier6_cetsyr,
    "char_350_surtr": _tier6_surtr,
    "char_4116_blkkgt": _tier6_blkkgt,
    "char_4230_mcnist": _tier6_mcnist,
    "char_4247_oxi": _tier6_oxi,
    "char_2015_dusk": _tier6_dusk,
    "char_4193_lemuen": _tier6_lemuen,
    "char_249_mlyss": _tier6_mlyss,
    "char_485_pallas": _tier6_pallas,
}


def build_kit(operator: SimOperator) -> Kit | None:
    """Return the registered kit for this operator, if one exists."""

    builder = _BUILDERS.get(operator.char_id)
    return builder(operator) if builder is not None else None


def kit_for(operator: SimOperator) -> Kit | None:
    """Alias used by the battle engine."""

    return build_kit(operator)


def kitted_char_ids() -> tuple[str, ...]:
    return tuple(sorted(_BUILDERS))
