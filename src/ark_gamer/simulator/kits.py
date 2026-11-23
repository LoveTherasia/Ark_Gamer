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
    atk_scale: float | None = None
    hits: int = 0
    max_targets: int = 0
    splash_radius: float | None = None
    hit_all_blocked: bool = False
    no_attack: bool = False
    dodge_phys: float = 0.0
    counter_scale: float = 0.0
    counter_interval_ratio: float = 0.0
    on_hit: tuple[OnHitStatus, ...] = ()
    debuff: OnHitDebuff | None = None
    burst: Burst | None = None
    immediate: bool = False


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
    on_kill_heal_ratio: float = 0.0
    on_kill_heal_radius: float = 1.0
    on_skill_end_heal_ratio: float = 0.0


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
        notes=("S2 战栗 (blocked enemies cannot normal-attack) and S1 抵抗 are not modeled yet",),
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
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        talent=Talent(
            on_hit=(OnHitStatus(key="silence", duration=duration),) if duration > 0 else (),
        ),
        skills={
            "skchr_whitew_1": SkillKit(runtime_kind="toggle", dodge_phys=0.25),
            "skchr_whitew_2": SkillKit(max_targets=2),
        },
        notes=("the lord ranged falloff (80% ATK out of melee) is not modeled yet",),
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
    return Kit(
        char_id=operator.char_id,
        name=operator.name,
        skills=skills,
        notes=("the lord ranged falloff (80% ATK out of melee) is not modeled yet",),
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
