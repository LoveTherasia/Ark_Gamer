"""Parse stored Stronghold data into engine-facing effect models.

The game data stores effects as blackboard dictionaries (``bb``/``bbStr``).
This module keeps the raw values and extracts only the fields the deterministic
engine can execute: stat percentages, attack interval, target count, SP, and
damage type. Unknown fields stay in ``bb`` for future modeling; they are not
silently converted into invented values.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .scenario import (
    ModeStatSet,
    SimDocBond,
    SimEffect,
    SimEnemyAura,
    SimEnemyCharge,
    SimEnemyConfinement,
    SimEnemyDeathExplosion,
    SimEnemyDeathSpawn,
    SimEnemyDeathZone,
    SimEnemyEnhance,
    SimEnemyModeSet,
    SimEnemyPassive,
    SimEnemyRebirth,
    SimEnemyRevive,
    SimEnemySkill,
    SimEnemyStack,
    SimEnemyStone,
    SimEnemyTrait,
    SimEnemyTriggerRage,
    SimSargonBond,
    SimShield,
    SimSkill,
    SimTokenSpawn,
    SimUrsusBond,
)


def _numeric_bb(raw: Any) -> dict[str, float]:
    if not isinstance(raw, dict):
        return {}
    result: dict[str, float] = {}
    for key, value in raw.items():
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            result[str(key)] = float(value)
    return result


def _ci_lookup(raw: Any, key: str) -> Any | None:
    """Case-insensitive blackboard read (``DeathRattle`` vs ``deathrattle``).

    Enemy data spells several namespaces with inconsistent casing.  Only the
    lookup is case-insensitive: the stored values are returned unchanged.
    """

    if not isinstance(raw, dict):
        return None
    if key in raw:
        return raw[key]
    target = key.lower()
    for name, value in raw.items():
        if str(name).lower() == target:
            return value
    return None


def _ci_number(raw: Any, key: str, default: float = 0.0) -> float:
    value = _ci_lookup(raw, key)
    return (
        float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else default
    )


def _damage_type(*, desc: str, fallback: str | None = None) -> str | None:
    if "真实伤害" in desc:
        return "true"
    if "法术伤害" in desc:
        return "arts"
    if "物理伤害" in desc:
        return "phys"
    return fallback


def _first_number(bb: dict[str, float], *keys: str) -> float | None:
    for key in keys:
        if key in bb:
            return bb[key]
    return None


def _lookup(
    bb: dict[str, float],
    key: str,
    *,
    attack_first: bool = False,
) -> float | None:
    """Read one blackboard key with upstream's plain/``attack@`` aliases.

    ``server/sim/content/generic.js`` reads stat modifiers as plain → ``attack@``
    → ``skill@`` and per-attack values in the reverse order.  Keeping the same
    precedence avoids double-counting when a record carries both (薄绿's
    ``attack@atk_scale`` per hit and ``atk_scale`` at skill end).
    """

    aliases = (
        (f"attack@{key}", key, f"skill@{key}")
        if attack_first
        else (key, f"attack@{key}", f"skill@{key}")
    )
    for alias in aliases:
        if alias in bb:
            return bb[alias]
    return None


_SCALE_FALLBACK_KEYS = frozenset(
    {
        "atk_scale_1",
        "atk_scale_2",
        "atk_scale_s1",
        "atk_scale_s2",
        "atk_scale_s3",
        "atk_scale_m",
        "atk_scale_e",
        "atk_scale_ep",
        "atk_scale_up",
        "default_atk_scale",
        "aoe_scale",
        "aoe_damage_scale",
    }
)


def _unique_scale_fallback(bb: dict[str, float], *, primary: float | None) -> float | None:
    """Use a lone safe ``*_atk_scale``/``*_aoe_scale`` value as the primary scale.

    Many skills name their only multiplier ``atk_scale_1`` / ``atk_scale_2`` /
    ``aoe_scale`` instead of plain ``atk_scale``.  Only fall back when every
    whitelisted candidate agrees, so split-damage skills and ramp keys such as
    ``atk_scale_per_interval`` keep their plain value (or 1.0).
    """

    if primary is not None:
        return primary
    candidates: dict[str, float] = {}
    for key, value in bb.items():
        name = key.rsplit(".", 1)[-1]
        if name not in _SCALE_FALLBACK_KEYS:
            continue
        candidates[name] = value
    values = {round(value, 6) for value in candidates.values() if value > 0}
    if len(values) == 1:
        return values.pop()
    return None


def _pct_or_flat(value: float | None, *, threshold: float = 5.0) -> tuple[float, float]:
    """Split one blackboard number into (percent, flat).

    The generic upstream rule treats ``atk`` / ``def`` / ``max_hp`` values
    larger than 5 as flat additions (拜松's ``def: 45``) and smaller values as
    percentages (``0.45`` = +45%).
    """

    if value is None or value == 0:
        return 0.0, 0.0
    if abs(value) > threshold:
        return 0.0, value
    return value, 0.0


def _runtime_kind(
    *,
    skill_type: str,
    duration_type: str,
    duration: float,
    max_charges: int,
    description: str,
    bb: dict[str, float],
) -> str:
    if duration_type == "AMMO":
        return "ammo"
    if _first_number(bb, "attack@trigger_time", "trigger_time", "ammo") is not None:
        return "ammo"
    if duration > 0:
        return "duration"
    if duration < 0:
        if "持续时间无限" in description or "无限持续" in description:
            return "toggle"
        return "instant"
    if skill_type == "PASSIVE":
        return "passive"
    return "instant"


def skill_from_record(raw: dict[str, Any], *, active: bool = True) -> SimSkill:
    """Convert one ``chess.skills[]`` record into a ``SimSkill``."""

    bb = _numeric_bb(raw.get("bb"))
    desc = str(raw.get("desc") or "")
    trigger = raw.get("trigger") or {}
    sp_type = str(raw.get("spType") or "INCREASE_WITH_TIME")
    skill_type = str(raw.get("skillType") or "MANUAL")
    duration_type = str(raw.get("durationType") or "NONE")
    raw_duration = float(raw.get("duration") or 0)
    max_charges = max(1, int(raw.get("maxChargeTime") or bb.get("ct") or 1))
    max_targets = _lookup(bb, "max_target", attack_first=True)
    if max_targets is None:
        max_targets = _first_number(bb, "max_targets")
    interval_pct = _lookup(bb, "base_attack_time")
    atk_pct, atk_flat = _pct_or_flat(_lookup(bb, "atk"))
    hp_pct, hp_flat = _pct_or_flat(_lookup(bb, "max_hp"))
    def_pct, def_flat = _pct_or_flat(_lookup(bb, "def"))
    atk_scale = _unique_scale_fallback(
        bb,
        primary=_lookup(bb, "atk_scale", attack_first=True),
    )
    hit_times = _lookup(bb, "times", attack_first=True)
    stun = _lookup(bb, "stun", attack_first=True)
    stun_main = _lookup(bb, "stun_main", attack_first=True)
    freeze = _lookup(bb, "freeze", attack_first=True)
    sleep = _lookup(bb, "sleep", attack_first=True)
    fear = _lookup(bb, "fear", attack_first=True)
    slow = _lookup(bb, "sluggish", attack_first=True)
    slow_mult = 0.2
    move_speed_delta = float(bb.get("attack@move_speed") or 0.0)
    if move_speed_delta < 0:
        slow = max(slow or 0.0, 1.0)
        slow_mult = max(0.01, min(1.0, 1.0 + move_speed_delta))
    cold = _lookup(bb, "cold", attack_first=True)
    levitate = _lookup(bb, "levitate", attack_first=True)
    silence = _lookup(bb, "silence", attack_first=True)
    bind = _lookup(bb, "root", attack_first=True)
    if bind is None:
        bind = _lookup(bb, "unmovable", attack_first=True)
    # ``not_combat`` is 战栗 duration, not a non-combat marker.  Only skills
    # that tremble enemies when the skill starts consume it here; delayed
    # sources (e.g. a destroyed barrier) belong to their kit.
    tremble = _first_number(bb, "not_combat")
    tremble_duration = 0.0
    if tremble is not None and "战栗" in desc and "技能开启时" in desc:
        tremble_duration = max(0.0, float(tremble))
    stun_prob = _first_number(bb, "attack@buff_prob", "attack@prob", "prob")
    ammo = _first_number(bb, "attack@trigger_time", "trigger_time", "ammo")
    range_extend = int(max(0.0, float(_lookup(bb, "ability_range_forward_extend") or 0.0)))
    splash_radius = max(0.0, float(bb.get("attack@range_radius") or 0.0))
    splash_ratio_value = _first_number(
        bb,
        "attack@aoe_atk_scale",
        "attack@splash_atk_scale",
        "aoe_scale",
        "aoe_damage_scale",
    )
    splash_ratio = max(0.0, float(splash_ratio_value or 1.0))
    if splash_ratio_value is not None and splash_radius <= 0:
        splash_radius = 1.0
    extra_hit_scale = max(
        0.0,
        float(_lookup(bb, "append_atk_scale", attack_first=True) or 0.0),
    )
    extra_hit_damage_type = _damage_type(desc=desc, fallback="phys") or "phys"
    counter_scale = max(
        0.0,
        float(_lookup(bb, "retaliate_atk_scale", attack_first=True) or 0.0),
    )
    counter_damage_type = _damage_type(desc=desc, fallback="phys") or "phys"
    force = _lookup(bb, "force", attack_first=True)
    push_force: int | None = None
    pull_force: int | None = None
    push_mode = "radial"
    pull_mode = "front"
    if force is not None and force > 0:
        pull = "拖拽" in desc or (
            "推开" not in desc
            and "击退" not in desc
            and str(raw.get("subProfessionId")) == "hookmaster"
        )
        directional = "攻击方向" in desc or "向前" in desc or "身前方向" in desc
        if pull:
            pull_force = int(max(0.0, force))
        else:
            push_force = int(max(0.0, force))
            push_mode = "directional" if directional else "radial"
    element = ""
    for marker, element_name in (
        ("凋亡损伤", "apoptosis"),
        ("灼燃损伤", "burn"),
        ("神经损伤", "neural"),
        ("侵蚀损伤", "erosion"),
        ("坏死损伤", "necrosis"),
        # 狂躁 is the official ANGER element (Torappu ElementType 5); the
        # simulator's legacy ``necrosis`` gauge stands in for it, matching
        # 0.4.2 ``ver-caledo``.
        ("狂躁损伤", "necrosis"),
    ):
        if marker in desc:
            element = element_name
            break
    if not element and "water_element" in bb:
        element = "erosion"
    element_gauge = _first_number(bb, "attack@ep_damage_ratio", "ep_damage_ratio")
    # The skill's own hit attaches the gauge when the text says 附带/并造成/
    # 额外造成 (0.4.2 ``generic.js`` + the hand-authored kits).  "受到攻击"
    # (余 S1's retaliatory burn), "其他友方" (余 S3's firewall) and "每秒受到"
    # (酒神 S3's DoT) describe another unit's damage or a periodic rider, not
    # this skill's per-hit gauge.
    element_attached = (
        bool(element)
        and any(marker in desc for marker in ("附带", "并造成", "额外造成"))
        and not any(marker in desc for marker in ("受到攻击", "其他友方", "每秒受到"))
    )
    element_of_damage = re.search(r"伤害\d+(?:\.\d+)?%的[^。，；]{0,3}损伤", desc) is not None
    ep_break = _first_number(bb, "attack@ep_break_duration", "ep_break_duration")
    element_gauge_ratio_boss = max(
        0.0,
        float(bb.get("ep_damage_ratio_boss") or 0.0),
    )
    element_gauge_ratio_token = max(
        0.0,
        float(bb.get("ep_damage_ratio_token") or 0.0),
    )
    extra_element_damage_scale = max(
        0.0,
        float(_lookup(bb, "extra_ep_damage_scale", attack_first=True) or 0.0),
    )
    projectile_speed = max(0.0, float(bb.get("attack@projectile_move_speed") or 0.0))
    projectile_turn_speed = max(
        0.0,
        float(bb.get("attack@projectile_turn_speed") or 0.0),
    )
    projectile_life_time = max(0.0, float(bb.get("projectile_life_time") or 0.0))
    ability_range_radius = max(0.0, float(bb.get("ability_range_radius") or 0.0))
    enemy_projectile_scale = max(
        0.0,
        float(bb.get("projectile_move_scale") or 1.0),
    )
    element_heal_ratio = max(
        0.0,
        float(bb.get("ep_heal_ratio") or bb.get("agoat2_s_1[aura].ep_heal_ratio") or 0.0),
    )
    element_heal_scale = max(0.0, float(bb.get("ep_heal_scale") or 1.0))
    element_burst_recover_speed = max(
        0.0,
        float(bb.get("talent@ep_break_recover_speed") or bb.get("ep_break_recover_speed") or 0.0),
    )
    water_element_gauge = max(
        0.0,
        float(_lookup(bb, "water_element", attack_first=True) or 0.0),
    )
    magic_res = _first_number(bb, "magic_resistance")
    res_mul = 1.0
    res_flat = 0.0
    if magic_res:
        if abs(magic_res) < 1:
            res_mul = max(0.0, 1.0 + magic_res)
        else:
            res_flat = magic_res
    block_value = _lookup(bb, "block_cnt")
    if block_value is None:
        block_value = _lookup(bb, "block")
    block_set = 0 if block_value == 0 else None
    block_delta = int(block_value) if block_value not in (None, 0) else 0
    def_ignore_flat = max(0.0, float(_lookup(bb, "def_penetrate_fixed") or 0.0))
    res_ignore_flat = max(
        0.0,
        float(_lookup(bb, "magic_resist_penetrate_fixed") or 0.0),
    )
    raw_def_penetrate = _lookup(bb, "def_penetrate")
    def_ignore_pct = (
        max(0.0, min(1.0, float(raw_def_penetrate)))
        if raw_def_penetrate is not None and 0.0 < raw_def_penetrate <= 1.0
        else 0.0
    )
    raw_status_resist = _lookup(bb, "one_minus_status_resistance")
    status_resist = (
        max(0.0, min(1.0, -float(raw_status_resist)))
        if raw_status_resist is not None and raw_status_resist < 0
        else 0.0
    )
    heal_scale = max(0.0, float(_lookup(bb, "heal_scale", attack_first=True) or 0.0))
    # Non-medic healing skills: the generic upstream kit heals the most
    # injured ally in range on each hit when the text says 恢复/治疗…友方.
    ally_heal_scale = 0.0
    if heal_scale > 0 and re.search(r"(恢复|治疗)[^。；]*友方", desc):
        ally_heal_scale = heal_scale
    raw_hp_ratio = _lookup(bb, "hp_ratio")
    self_heal_ratio = 0.0
    self_damage_ratio = 0.0
    if raw_hp_ratio is not None and 0.0 < raw_hp_ratio <= 1.0:
        if re.search(r"(立即流失|流失)\d+(?:\.\d+)?%[^。；]*生命", desc):
            self_damage_ratio = float(raw_hp_ratio)
        elif re.search(r"(恢复|回复)[^。；]*生命", desc) and "流失" not in desc:
            self_heal_ratio = float(raw_hp_ratio)
    shield_ratio = 0.0
    shield_duration = 0.0
    raw_shield_ratio = _lookup(bb, "shield_max_hp_ratio")
    if raw_shield_ratio is None and "屏障" in desc and raw_hp_ratio is not None:
        raw_shield_ratio = raw_hp_ratio
    if raw_shield_ratio is not None and float(raw_shield_ratio) > 0:
        shield_ratio = float(raw_shield_ratio)
        shield_duration = max(
            0.0,
            float(
                _lookup(bb, "shield_max_duration") or _lookup(bb, "duration") or raw_duration or 0.0
            ),
        )
    no_attack = bool(
        re.search(r"(^|[，；。;])停止(主动)?攻击(敌人)?([，；。;]|$)", desc) and "之后" not in desc
    )
    range_grid_raw = raw.get("rangeGrid")
    range_grid = None
    if isinstance(range_grid_raw, list):
        range_grid = [
            (int(point[0]), int(point[1]))
            for point in range_grid_raw
            if isinstance(point, (list, tuple)) and len(point) >= 2
        ]
    return SimSkill(
        skill_id=str(raw.get("skillId") or "skill"),
        name=str(raw.get("name") or ""),
        level=max(1, int(raw.get("level") or 1)),
        skill_type=skill_type,
        runtime_kind=_runtime_kind(
            skill_type=skill_type,
            duration_type=duration_type,
            duration=raw_duration,
            max_charges=max_charges,
            description=desc,
            bb=bb,
        ),
        duration=max(0.0, raw_duration),
        sp_cost=max(0.0, float(raw.get("spCost") or 0)),
        init_sp=max(0.0, float(raw.get("initSp") or 0)),
        max_charges=max_charges,
        increment=max(0.01, float(raw.get("increment") or 1.0)),
        duration_type=duration_type,
        ammo=max(0, int(ammo or 0)),
        prefab_id=str(raw.get("prefabId") or ""),
        description=desc,
        range_grid=range_grid,
        sp_type=sp_type,
        trigger=str(trigger.get("rawRule") or trigger.get("rule") or "DEFAULT"),
        bb=bb,
        damage_type=_damage_type(desc=desc),
        element=element,
        element_gauge_ratio=(max(0.0, float(element_gauge or 0.0)) if element_attached else 0.0),
        element_gauge_ratio_boss=element_gauge_ratio_boss,
        element_gauge_ratio_token=element_gauge_ratio_token,
        element_of_damage=element_of_damage,
        ep_break_duration=max(0.0, float(ep_break or 0.0)),
        element_burst_duration=max(0.0, float(ep_break or 0.0)),
        extra_element_damage_scale=extra_element_damage_scale,
        projectile_speed=projectile_speed,
        projectile_turn_speed=projectile_turn_speed,
        projectile_life_time=projectile_life_time,
        ability_range_radius=ability_range_radius,
        enemy_projectile_scale=enemy_projectile_scale,
        element_heal_ratio=element_heal_ratio,
        element_heal_scale=element_heal_scale,
        element_burst_recover_speed=element_burst_recover_speed,
        water_element_gauge=water_element_gauge,
        max_targets=max(1, int(max_targets or 1)),
        atk_pct=atk_pct,
        atk_flat=atk_flat,
        hp_pct=hp_pct,
        hp_flat=hp_flat,
        def_pct=def_pct,
        def_flat=def_flat,
        res_mul=res_mul,
        res_flat=res_flat,
        attack_speed=float(_first_number(bb, "attack_speed") or 0),
        bat_pct=float(interval_pct or 0),
        hp_regen=max(
            0.0,
            float(_first_number(bb, "hp_recovery_per_sec") or 0),
        ),
        hp_regen_ratio=max(
            0.0,
            float(_first_number(bb, "hp_recovery_per_sec_by_max_hp_ratio") or 0),
        ),
        taunt=int(_first_number(bb, "taunt_level") or 0),
        block_set=block_set,
        block_delta=block_delta,
        damage_resistance=min(
            1.0,
            max(0.0, float(_first_number(bb, "damage_resistance") or 0)),
        ),
        attack_interval_mult=max(0.05, 1.0 + float(interval_pct or 0)),
        atk_scale=max(0.0, float(atk_scale or 1)),
        hit_times=max(1, int(hit_times or 1)),
        stun_duration=max(0.0, float(stun or 0)),
        stun_main_duration=max(0.0, float(stun_main or 0)),
        freeze_duration=max(0.0, float(freeze or 0)),
        sleep_duration=max(0.0, float(sleep or 0)),
        fear_duration=max(0.0, float(fear or 0)),
        slow_duration=max(0.0, float(slow or 0)),
        slow_mult=slow_mult,
        cold_duration=max(0.0, float(cold or 0)),
        levitate_duration=max(0.0, float(levitate or 0)),
        silence_duration=max(0.0, float(silence or 0)),
        bind_duration=max(0.0, float(bind or 0)),
        tremble_duration=tremble_duration,
        stun_prob=min(1.0, max(0.0, float(1.0 if stun_prob is None else stun_prob))),
        range_extend=range_extend,
        splash_radius=splash_radius,
        splash_ratio=splash_ratio,
        extra_hit_scale=extra_hit_scale,
        extra_hit_damage_type=extra_hit_damage_type,
        counter_scale=counter_scale,
        counter_damage_type=counter_damage_type,
        push_force=push_force,
        push_mode=push_mode,
        pull_force=pull_force,
        pull_mode=pull_mode,
        def_ignore_flat=def_ignore_flat,
        def_ignore_pct=def_ignore_pct,
        res_ignore_flat=res_ignore_flat,
        status_resist=status_resist,
        heal_scale=heal_scale,
        ally_heal_scale=ally_heal_scale,
        no_attack=no_attack,
        self_heal_ratio=self_heal_ratio,
        self_damage_ratio=self_damage_ratio,
        shield_ratio=shield_ratio,
        shield_duration=shield_duration,
        active=active,
    )


def select_skill(
    chess_raw: dict[str, Any],
    *,
    skill_name: str | None = None,
) -> SimSkill | None:
    """Pick the skill the observation shows, else the default skill."""

    skills = [s for s in chess_raw.get("skills") or [] if isinstance(s, dict)]
    if not skills:
        return None
    selected = None
    if skill_name:
        selected = next((s for s in skills if s.get("name") == skill_name), None)
    if selected is None:
        selected = next((s for s in skills if s.get("isDefault")), None)
    if selected is None:
        selected = skills[-1]
    return skill_from_record(selected)


def talent_effects(chess_raw: dict[str, Any]) -> list[SimEffect]:
    """Extract numeric talent/trait effects for one operator."""

    effects: list[SimEffect] = []
    trait = chess_raw.get("trait")
    if isinstance(trait, dict):
        bb = _numeric_bb(trait.get("bb"))
        if bb:
            effects.append(
                SimEffect(
                    source_id="trait",
                    name="trait",
                    desc=str(trait.get("desc") or ""),
                    kind="trait",
                    bb=bb,
                )
            )
    for index, talent in enumerate(chess_raw.get("talents") or []):
        if not isinstance(talent, dict) or talent.get("hidden"):
            continue
        bb = _numeric_bb(talent.get("bb"))
        if not bb:
            continue
        effects.append(
            SimEffect(
                source_id=f"talent:{index}:{talent.get('name') or ''}",
                name=str(talent.get("name") or f"talent-{index}"),
                desc=str(talent.get("desc") or ""),
                kind="talent",
                bb=bb,
            )
        )
    return effects


def operator_cost_modifiers(chess_raw: dict[str, Any]) -> tuple[float, float]:
    """Return ``(deploy_cost_delta, withdraw_refund_ratio)`` from talents."""

    delta = 0.0
    refund = 0.0
    for talent in chess_raw.get("talents") or []:
        if not isinstance(talent, dict):
            continue
        bb = _numeric_bb(talent.get("bb"))
        delta += float(bb.get("cost") or 0.0)
        delta += float(bb.get("runtime_cost") or 0.0)
        delta += float(bb.get("extra_cost") or 0.0)
        refund = max(refund, float(bb.get("withdraw_cost_recover_ratio") or 0.0))
    trait = chess_raw.get("trait")
    if isinstance(trait, dict):
        bb = _numeric_bb(trait.get("bb"))
        delta += float(bb.get("cost") or 0.0)
        delta += float(bb.get("runtime_cost") or 0.0)
        delta += float(bb.get("extra_cost") or 0.0)
        refund = max(refund, float(bb.get("withdraw_cost_recover_ratio") or 0.0))
    return delta, min(1.0, max(0.0, refund))


def equipment_effect(item_raw: dict[str, Any]) -> SimEffect | None:
    """Combine one item's numeric buffs into a single effect."""

    bb: dict[str, float] = {}
    strings: dict[str, str] = {}
    for buff in item_raw.get("buffs") or []:
        if not isinstance(buff, dict):
            continue
        bb.update(_numeric_bb(buff.get("bb")))
        for key, value in (buff.get("bbStr") or {}).items():
            if isinstance(value, str):
                strings[str(key)] = value
    if not bb:
        return None
    if strings.get("key") == "periodic_damage" and "damage" in bb:
        bb["self_damage_per_sec"] = bb.pop("damage")
    return SimEffect(
        source_id=str(item_raw.get("itemId") or item_raw.get("id") or ""),
        name=str(item_raw.get("name") or ""),
        desc=str(item_raw.get("desc") or ""),
        kind="equipment",
        bb=bb,
    )


def _effect_bb(effect_raw: dict[str, Any] | None) -> dict[str, float]:
    """Numeric params of a bond effect record (``effects.json``)."""

    if not isinstance(effect_raw, dict):
        return {}
    merged: dict[str, float] = {}
    params = effect_raw.get("params")
    if isinstance(params, dict):
        merged.update(_numeric_bb(params))
    for buff in effect_raw.get("buffs") or []:
        if isinstance(buff, dict):
            merged.update(_numeric_bb(buff.get("bb")))
    return merged


def bond_effect(
    bond_raw: dict[str, Any],
    *,
    layers: float,
    active: bool,
    count: int = 0,
    effect_raw: dict[str, Any] | None = None,
) -> SimEffect | None:
    """Build a bond effect, gated by the official upper-tier thresholds.

    ``power_bond_char_cnt`` is the data's upper-tier threshold; ``count`` is the
    number of distinct members on the board.  Tier-2-only keys are removed at
    tier 1, and layer milestones (``power_bond_stack_cnt``) gate their values.
    """

    if not active:
        return None
    bb = _effect_bb(effect_raw)
    bb.update(_numeric_bb(bond_raw.get("bb")))
    if not bb:
        return None
    thresholds = sorted(
        int(value)
        for value in (bond_raw.get("thresholds") or [])
        if isinstance(value, (int, float))
    )
    if not thresholds:
        active_count = bond_raw.get("activeCount")
        if isinstance(active_count, (int, float)):
            thresholds = [int(active_count)]
    tier = sum(1 for threshold in thresholds if count >= threshold)
    upper = int(bb.get("power_bond_char_cnt") or 0)
    if upper > 0 and count >= upper:
        tier = max(tier, 2)
    if tier < 2:
        for key in (
            "atk_normal_equip",
            "atk_golden_equip",
            "power_def_penetrate",
            "power_magic_resist_penetrate",
        ):
            bb.pop(key, None)
    else:
        if "atk_normal_equip" in bb:
            bb["atk_normal_equip"] = float(bb["atk_normal_equip"])
        if "atk_golden_equip" in bb:
            bb["atk_golden_equip"] = float(bb["atk_golden_equip"])
        if "power_def_penetrate" in bb:
            bb["def_ignore_pct"] = bb.pop("power_def_penetrate")
        if "power_magic_resist_penetrate" in bb:
            bb["res_ignore_pct"] = bb.pop("power_magic_resist_penetrate")
    milestone = bb.pop("power_bond_stack_cnt", None)
    if milestone is not None:
        bb.pop("power_attack_speed", None)
    bond_id = str(bond_raw.get("bondId") or "")
    scope = "members"
    if bond_id in {"steadShip", "deputShip"}:
        scope = "all"
    elif bond_id == "suntShip":
        scope = "golden"
        gate = int(bb.get("power_char_cnt") or 0)
        if gate > 0 and count < gate:
            bb.pop("power_atk", None)
        if "power_atk" in bb:
            bb["atk"] = bb.pop("power_atk")
        bb.pop("sp_ratio", None)
        bb.pop("ex_char_cnt", None)
    elif bond_id == "preciShip" and tier >= 2:
        scope = "ranged"
    return SimEffect(
        source_id=bond_id,
        name=str(bond_raw.get("name") or ""),
        desc=str(bond_raw.get("desc") or ""),
        kind="bond",
        scope=scope,
        layers=max(0.0, float(layers)),
        bb=bb,
    )


def bond_global_effects(
    bond_raw: dict[str, Any],
    *,
    layers: float,
    active: bool,
    effect_raw: dict[str, Any] | None = None,
) -> list[SimEffect]:
    """Layer-milestone effects that the official rules apply to every operator."""

    if not active:
        return []
    bond_id = str(bond_raw.get("bondId") or "")
    bb = _effect_bb(effect_raw)
    bb.update(_numeric_bb(bond_raw.get("bb")))
    milestone = bb.get("power_bond_stack_cnt")
    if milestone is None or layers + 1e-9 < float(milestone):
        return []
    source = SimEffect(
        source_id=bond_id,
        name=str(bond_raw.get("name") or ""),
        desc=str(bond_raw.get("desc") or ""),
        kind="bond",
        scope="all",
        layers=max(0.0, float(layers)),
    )
    if bond_id == "raidShip" and "power_attack_speed" in bb:
        source.bb["attack_speed"] = bb["power_attack_speed"]
        return [source]
    if bond_id == "swiftShip" and "power_sp" in bb:
        source.bb["power_sp"] = bb["power_sp"]
        source.bb["base_prob"] = bb.get("base_prob", 0.0)
        source.bb["prob_per_stack"] = bb.get("prob_per_stack", 0.0)
        return [source]
    return []


_ENEMY_STAT_KEYS = {
    "atk",
    "max_hp",
    "def",
    "magic_resistance",
    "attack_speed",
    "move_speed",
    "block_cnt",
    "damage_resistance",
    "range_radius",
    "def_penetrate",
    "def_penetrate_fixed",
    "magic_resist_penetrate",
    "magic_resist_penetrate_fixed",
    "one_minus_status_resistance",
    "ep_damage_resistance",
    "ep_damage_scale",
    "ep_break_recover_speed",
    "first_atk_scale",
    "headshot_atk_scale",
    "headshot_disarmed_duration",
    "headshot_sp",
    "bleeding_damage",
    "bleeding_duration",
}


def _enemy_stat_bb(raw: Any) -> dict[str, float]:
    """Flatten only the enemy blackboard keys the engine applies unconditionally.

    Every dotted/namespaced key is rejected here.  Conditional families
    (``refracting.*``, ``stone.*``, ``def_reduce.*``, ``atkup.*``, ``enhance.*``,
    ``triggerrage.*`` …) are parsed by their own helpers below; flattening a
    tail here would apply a phase/stack/trigger buff for the whole battle.
    """

    result: dict[str, float] = {}
    for key, value in _numeric_bb(raw).items():
        if "." in key:
            continue
        if key in _ENEMY_STAT_KEYS:
            result[key] = result.get(key, 0.0) + value
    return result


def _ci_value(bb: dict[str, float], *keys: str) -> float | None:
    """Return the first case-insensitive blackboard value from ``keys``."""

    for key in keys:
        value = _ci_lookup(bb, key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
    return None


def enemy_conditional_stats(enemy_raw: dict[str, Any]) -> dict[str, float | int]:
    """Parse enemy talent families whose trigger the engine evaluates itself.

    Families with a clear upstream state machine are executed here; the
    remaining ``Passive.*`` / ``traitAbility.*`` keys are documented next to
    their data users and intentionally stay partial/unsupported:

    * ``atkup.atk`` + ``atkup.hp_ratio`` (寻仇者 / 碎骨 / “复仇者”): an ATK
      percentage that is active while HP is below the ratio.  ``atkup.atk``
      alone defaults to the same half-HP rule only for the single-key record
      (寻仇者), matching upstream ``kitReveng``; stacking or death-spawn
      namespaces keep the generic path out.
    * ``Mode_Fuchou_Anger.atk`` (转译基底·α 寻仇者): ATK +100 % while HP is
      below half, attached to the physical form only.  The engine's low-HP ATK
      layer is not form-gated, so the value is surfaced for the whole record
      (exact after the physical transform, over-applied after an arts
      transform); coverage stays partial.
    * ``def_reduce.*`` (弧光镜卫): every damage instance adds one stack of
      ``def / max_stack_cnt`` DEF and ``magic_resistance / max_stack_cnt`` RES
      decay, capped at ``max_stack_cnt``.
    * ``refracting.*`` / ``Refracting.*`` (REFLECTION family): RES while not
      silenced, the 镜膜 max-HP layer that is lost on the first silence, the
      镜眼 arts-hit ASPD cut, and the 镜波 death RES gift.
    * ``enhance.*`` death-stack form (沸血骑士团精锐): ATK%/ASPD per enemy
      death, capped by ``enhance.max_stack_cnt``.  The ``rebirth`` form of the
      same namespace is handled by ``enemy_enhance_effect``.

    Families inspected in upstream 0.4.2 and deliberately left unwired here
    (their blackboard values must not leak into the flat stat path):

    * ``Passive.atk`` / ``.def`` / ``.attack_speed`` / ``.max_stack_cnt``
      (家族灭迹人 / 家族暗影灭迹人): 0.4.2 ``content/enemies/invisible.js``
      gives both records plain ``kitStealth`` and marks the 清算时刻 mode as
      ``n/a``.  The extra stats only exist inside that unmodelled stage state;
      applying +15 % ATK/DEF and +50 ASPD (5 stacks) for a whole battle would
      overstate a record whose mode can never start.
    * ``Passive.sp`` (扎罗): 0.4.2 ``content/enemies/leaders.js``
      ``kitWolfLord`` explicitly leaves 血债账款 / 【狂暴怒嗥】 unmodelled; the
      value is the 1 SP/s regen of that unmodelled resource, while the lane
      runtime charges enemy skills per attack.
    * ``Passive.attack@atk_scale`` (假想敌：鳍): 0.4.2 ``kitEel`` never reads
      it — the unblocked empowered hit is ``ShieldGen.damage_scale`` (1.5) —
      and every shipped value is the neutral 1.0.
    * ``traitAbility.taunt_level`` (深池伙友卫队): the record's enemy taunt is
      the static ``stats.tauntLevel`` (1), which 0.4.2 ``kitHolyGuard`` uses
      "taunt from data"; the talent field is 0 everywhere and the lane
      runtime has no enemy-taunt target priority.
    """

    talents = enemy_raw.get("talents") or {}
    if not isinstance(talents, dict):
        return {}
    bb = _numeric_bb(talents.get("bb"))
    result: dict[str, float | int] = {}

    atk_pct = _ci_value(bb, "atkup.atk", "AtkUp.atk")
    if atk_pct is not None and atk_pct > 0:
        threshold = _ci_value(bb, "atkup.hp_ratio", "AtkUp.hp_ratio")
        if threshold is None and {key.lower() for key in bb} == {"atkup.atk"}:
            # 寻仇者: no hp_ratio key, but upstream hard-codes the half-HP gate.
            threshold = 0.5
        if threshold is not None and 0.0 < threshold <= 1.0:
            result["low_hp_atk_pct"] = atk_pct
            result["low_hp_atk_threshold"] = threshold

    # 转译基底·α's physical form (寻仇者) keeps "生命值低于50%时，攻击力+100%"
    # in ``Mode_Fuchou_Anger.atk``.  Upstream adds the ATK% only while the form
    # is Fuchou (``leaders.js`` ``kitTranslator`` tick); the engine has no
    # form-gated ATK layer, so it is folded into the record-wide half-HP layer,
    # which is exact once the physical form is selected and additionally
    # applies after an arts/blocked transform.  Requiring the Fuchou mode block
    # stops a lone synthetic key from inventing the buff.
    anger_pct = _ci_value(bb, "Mode_Fuchou_Anger.atk")
    if (
        anger_pct is not None
        and anger_pct > 0
        and any(key.lower().startswith("mode_fuchou_passive.") for key in bb)
    ):
        result["low_hp_atk_pct"] = float(result.get("low_hp_atk_pct", 0.0)) + anger_pct
        # Upstream hard-codes "生命值低于50%" for this form.
        result["low_hp_atk_threshold"] = 0.5

    max_stacks = _ci_value(bb, "def_reduce.max_stack_cnt")
    if max_stacks is not None and max_stacks > 0:
        result["def_decay_max_stacks"] = int(max_stacks)
        result["def_decay_def"] = _ci_value(bb, "def_reduce.def") or 0.0
        result["def_decay_res"] = _ci_value(bb, "def_reduce.magic_resistance") or 0.0

    # REFLECTION (深池 family / 守墓石像 / 假想敌 mirrors).  ``refracting`` is
    # spelled with both cases in the data; ``Refracting.max_hp`` only appears
    # capitalised on enemy_9011_acrefr.
    refraction_res = _ci_value(
        bb,
        "refracting.magic_resistance",
        "Refracting.magic_resistance",
    )
    if refraction_res is not None and refraction_res > 0:
        result["refraction_res"] = max(0.0, min(100.0, refraction_res))
    refraction_hp_ratio = _ci_value(bb, "Refracting.max_hp", "refracting.max_hp")
    if refraction_hp_ratio is not None and refraction_hp_ratio > 0:
        result["refraction_hp_ratio"] = max(0.0, refraction_hp_ratio)

    # 镜眼: arts damage taken slows its source.  Both keys carry the SILENCE
    # flag upstream, so the engine checks ``enemy.silence_until`` at runtime.
    refracting_aspd = _ci_value(bb, "refracting.attack_speed")
    refracting_duration = _ci_value(bb, "refracting.duration")
    if (
        refracting_aspd is not None
        and refracting_aspd < 0
        and refracting_duration is not None
        and refracting_duration > 0
    ):
        result["refracting_aspd_debuff"] = abs(refracting_aspd)
        result["refracting_debuff_duration"] = refracting_duration

    # 镜波: on death, the lowest-RES enemy in range gains RES.
    death_res_bonus = _ci_value(
        bb,
        "refracting.acrefd[magic-resistance].magic_resistance",
    )
    death_res_radius = _ci_value(bb, "refracting.range_radius")
    if (
        death_res_bonus is not None
        and death_res_bonus > 0
        and death_res_radius is not None
        and death_res_radius > 0
    ):
        result["death_res_bonus"] = death_res_bonus
        result["death_res_radius"] = death_res_radius

    # 沸血骑士团精锐: "每有一个敌人死亡时攻击力与攻击速度提升".  The data spells
    # the per-stack ATK as a fraction (0.1) and ASPD as points (5); the rebirth
    # form of ``enhance.atk`` (杰斯顿, flat 700) is parsed separately.
    enhance_stacks = _ci_value(bb, "enhance.max_stack_cnt")
    if enhance_stacks is not None and enhance_stacks > 0:
        result["enhance_death_max_stacks"] = int(enhance_stacks)
        result["enhance_death_atk"] = max(0.0, _ci_value(bb, "enhance.atk") or 0.0)
        result["enhance_death_aspd"] = max(
            0.0,
            _ci_value(bb, "enhance.attack_speed") or 0.0,
        )

    # “萨米的意志”: while HP is below half, physical and arts damage taken are
    # reduced by ``Madness.damage_resistance``.  The record has no threshold key;
    # the ability text states 生命值低于一半, matching the upstream half-HP gate.
    madness_dr = _ci_value(bb, "Madness.damage_resistance", "madness.damage_resistance")
    if madness_dr is not None and 0.0 < madness_dr <= 1.0:
        threshold = _ci_value(bb, "Madness.hp_ratio", "madness.hp_ratio")
        result["low_hp_dr_value"] = madness_dr
        result["low_hp_dr_threshold"] = (
            threshold if threshold is not None and 0.0 < threshold <= 1.0 else 0.5
        )

    # 假想敌：胄 (9013_acstmk / _2): "生命值低于一定比例时，受到的物理与法术
    # 伤害降低".  Upstream 0.4.2 ``kitHelm`` reads the threshold from
    # ``1.hp_ratio`` (0.2) and the damage-taken multiplier from
    # ``1.damage_scale`` (0.5), then adds a persistent phys/arts reduction once
    # HP drops below the ratio.  The engine's generic ``low_hp_dr_*`` pair
    # re-evaluates the same gate per hit and only covers phys/arts, exactly like
    # the ability text.  ``1.damage_scale`` is required: 管/弦 also carry
    # ``1.hp_ratio`` (0.5), but there it gates the summon cadence (pipeCore),
    # not a reduction layer, so those records must not inherit a DR buff.
    helm_ratio = _ci_value(bb, "1.hp_ratio")
    helm_scale = _ci_value(bb, "1.damage_scale")
    if (
        "low_hp_dr_value" not in result
        and helm_ratio is not None
        and 0.0 < helm_ratio <= 1.0
        and helm_scale is not None
        and 0.0 < helm_scale < 1.0
    ):
        result["low_hp_dr_value"] = 1.0 - helm_scale
        result["low_hp_dr_threshold"] = helm_ratio
    return result


_MODE_PREFIXES = {
    "physical": "mode_fuchou_passive.",
    "arts": "mode_shushi_passive.",
    "blocked": "mode_youling_passive.",
}
_MODE_FIELDS = {
    "max_hp": "max_hp",
    "atk": "atk",
    "defense": "def",
    "res": "magic_resistance",
    "attack_interval": "base_attack_time",
    "move_speed": "move_speed",
}


def _mode_stat_set(bb: dict[str, float], prefix: str) -> ModeStatSet | None:
    """Read one ``Mode_*_Passive`` block, or ``None`` when it is absent.

    The block is considered present when the record carries any key with the
    prefix, even if every value is 0 (``Mode_Youling_Passive``); the caller
    still needs the blocked switch to fire.
    """

    lower = {key.lower(): value for key, value in bb.items()}
    if not any(key.startswith(prefix) for key in lower):
        return None
    values = {field: lower.get(prefix + key, 0.0) for field, key in _MODE_FIELDS.items()}
    return ModeStatSet(**values)


def enemy_mode_effect(enemy_raw: dict[str, Any]) -> SimEnemyModeSet | None:
    """Parse the 转译基底 three-form mode machine.

    Physical hits / arts hits / being blocked each select a ``Mode_*_Passive``
    stat block; ``Passive.phy_max_count`` / ``Passive.magic_max_count`` are the
    hit thresholds.  Upstream 0.4.2 ``kitTranslator`` (``content/enemies``
    ``leaders.js``) defaults both counters to 4 when the record omits them
    ("受到4次物理攻击后、受到4次法术攻击后") and locks the first form it picks
    ("仅可变化一次"); the shipped ``enemy_10081_mpplai`` record spells both as
    4.  ``Mode_*_Passive.mass_level`` is the form's 重量等级 delta
    upstream (``massFlat``); the engine's displacement weight is read once from
    the static record, so the key is intentionally not read here (coverage
    unsupported).  ``Mode_Fuchou_Anger.atk`` is not a form block: it is the
    physical form's half-HP ATK layer, parsed by ``enemy_conditional_stats``.
    The parser is keyed on the mode namespaces, not on an enemy id, so any
    record carrying the same family is handled.
    """

    talents = enemy_raw.get("talents") or {}
    if not isinstance(talents, dict):
        return None
    bb = _numeric_bb(talents.get("bb"))
    physical = _mode_stat_set(bb, _MODE_PREFIXES["physical"])
    arts = _mode_stat_set(bb, _MODE_PREFIXES["arts"])
    blocked = _mode_stat_set(bb, _MODE_PREFIXES["blocked"])
    phys_hits = _ci_value(bb, "Passive.phy_max_count")
    magic_hits = _ci_value(bb, "Passive.magic_max_count")
    if physical is None and arts is None and blocked is None:
        return None
    return SimEnemyModeSet(
        physical=physical,
        arts=arts,
        blocked=blocked,
        phys_hits=max(0, int(phys_hits or 0)),
        magic_hits=max(0, int(magic_hits or 0)),
    )


def enemy_stone_effect(enemy_raw: dict[str, Any]) -> SimEnemyStone | None:
    """Parse the ``stone.*`` first-knockout statue transform.

    ``stone.duration`` is the only trigger key; without it the family is a
    plain stat leak and stays unapplied.  The post-statue form uses the
    record's own range and the upstream hand-authored arts damage type.
    """

    talents = enemy_raw.get("talents") or {}
    if not isinstance(talents, dict):
        return None
    bb = _numeric_bb(talents.get("bb"))
    duration = _ci_value(bb, "stone.duration", "Stone.duration")
    if duration is None or duration <= 0:
        return None
    stats = enemy_raw.get("stats") or {}
    return SimEnemyStone(
        duration=duration,
        defense=max(0.0, _ci_value(bb, "stone.def", "Stone.def") or 0.0),
        res=max(0.0, min(100.0, _ci_value(bb, "stone.magic_resistance") or 0.0)),
        flight_range=max(0.0, float(stats.get("rangeRadius") or 0.0)),
        flight_damage_type="arts",
    )


def enemy_enhance_effect(enemy_raw: dict[str, Any]) -> SimEnemyEnhance | None:
    """Parse the ``enhance.*`` two-form layer.

    ``enhance.magic_resistance`` is the pre-rebirth RES bonus (upstream adds it
    as a permanent buff, then removes it on rebirth).  The remaining keys are
    the killer form's flat layers.  ``enhance.base_attack_time`` is a seconds
    delta to the base attack interval, as upstream applies ``batPct`` of the
    original ``bat``.
    """

    talents = enemy_raw.get("talents") or {}
    if not isinstance(talents, dict):
        return None
    bb = _numeric_bb(talents.get("bb"))
    if not any(key.lower().startswith("enhance.") for key in bb):
        return None
    return SimEnemyEnhance(
        res_flat=max(0.0, min(100.0, _ci_value(bb, "enhance.magic_resistance") or 0.0)),
        reborn_def_flat=max(0.0, _ci_value(bb, "enhance.def") or 0.0),
        reborn_atk_flat=max(0.0, _ci_value(bb, "enhance.atk") or 0.0),
        reborn_interval_delta=_ci_value(bb, "enhance.base_attack_time") or 0.0,
        reborn_move_flat=_ci_value(bb, "enhance.move_speed") or 0.0,
    )


def enemy_triggerrage_effect(enemy_raw: dict[str, Any]) -> SimEnemyTriggerRage | None:
    """Parse the ``triggerrage.*`` partner-death enrage.

    The data does not name the partner; the enemy key's trailing ``_<n>``
    variant suffix is stripped so the base record and its variants share one
    family prefix (``enemy_1513_dekght`` / ``..._2``).
    """

    talents = enemy_raw.get("talents") or {}
    if not isinstance(talents, dict):
        return None
    bb = _numeric_bb(talents.get("bb"))
    if not any(key.lower().startswith("triggerrage.") for key in bb):
        return None
    key = str(enemy_raw.get("key") or "")
    prefix = re.sub(r"_\d+$", "", key)
    return SimEnemyTriggerRage(
        atk_pct=max(0.0, _ci_value(bb, "triggerrage.atk") or 0.0),
        attack_speed=_ci_value(bb, "triggerrage.attack_speed") or 0.0,
        move_speed_mult=max(0.0, 1.0 + (_ci_value(bb, "triggerrage.move_speed") or 0.0)),
        partner_prefix=prefix,
    )


def _enemy_bleeding_config(raw_bb: dict[str, float]) -> dict[str, float]:
    """Map the enemy ``Bleeding.*`` namespace onto the engine bleed fields.

    The shipped act3 data uses the prefix for two different mechanics:

    * 逐腐兽 ``Bleeding.attack@bleeding_damage`` + ``Bleeding.attack@duration``:
      an arts DoT applied to the operator it hits (upstream ``bleed``).
    * 莱塔尼亚 summon records ``Bleeding.hp_ratio`` + ``Bleeding.interval``:
      the token loses ``hp_ratio * max_hp`` of its own HP every interval
      (upstream ``regulation.js``); these records carry no duration.

    ``Bleeding.interval`` drives both the DoT tick period and the self-loss
    period.  ``Bleeding.hp_ratio`` is also accepted as the per-tick amount of
    the on-hit DoT when a duration is present, but the current data only uses
    it with the duration-less summon records.
    """

    result: dict[str, float] = {}
    damage = _ci_value(raw_bb, "Bleeding.attack@bleeding_damage")
    duration = _ci_value(raw_bb, "Bleeding.attack@duration")
    ratio = _ci_value(raw_bb, "Bleeding.hp_ratio")
    interval = _ci_value(raw_bb, "Bleeding.interval")
    if damage is not None:
        result["bleeding_damage"] = max(0.0, damage)
    if duration is not None:
        result["bleeding_duration"] = max(0.0, duration)
    if ratio is not None:
        result["bleeding_max_hp_ratio"] = max(0.0, ratio)
    if interval is not None and interval > 0:
        result["bleeding_interval"] = interval
    return result


def _enemy_attack_config(raw_bb: dict[str, float]) -> dict[str, float]:
    """Map the enemy ``Attack.attack@*`` / ``Summon.attack@*`` families.

    These keys describe a normal attack, not a skill, so they are carried in
    the ``enemy_talent_effects`` blackboard and consumed by
    ``deterministic._make_enemy_state``:

    * ``Attack.attack@times`` + ``hit_interval`` — a multi-stone volley
      (自制投石机).  The shipped ``projectile_range`` 0.5 is the 入戏 form's
      radius; the normal volley splashes 1.5 tiles, so the generic radius is
      used while 入戏 is not modelled.
    * ``Attack.attack@chain.*`` / ``Attack.attack@freeze`` — 陷落雪祀's jump
      attack: total targets in ``max_target``, per-jump decay in
      ``chain.atk_scale`` and a 1.6-tile jump radius.
    * ``Attack.attack@projectile_delay_time`` + ``projectile_radius`` — the
      bombardier's delayed physical shell.
    * ``Summon.attack@hit_times`` / ``chain.atk_scale`` — 假想敌：械's extra
      chain jumps (hit_times) over the assumed 2.5-tile range.
    """

    config: dict[str, float] = {}
    times = _ci_value(raw_bb, "Attack.attack@times")
    hit_interval = _ci_value(raw_bb, "Attack.attack@hit_interval")
    chain_targets = _ci_value(raw_bb, "Attack.attack@chain.max_target")
    chain_scale = _ci_value(raw_bb, "Attack.attack@chain.atk_scale")
    summon_jumps = _ci_value(raw_bb, "Summon.attack@hit_times")
    summon_scale = _ci_value(raw_bb, "Summon.attack@chain.atk_scale")
    freeze = _ci_value(raw_bb, "Attack.attack@freeze")
    projectile_range = _ci_value(raw_bb, "Attack.attack@projectile_range")
    shell_delay = _ci_value(raw_bb, "Attack.attack@projectile_delay_time")
    shell_radius = _ci_value(raw_bb, "Attack.attack@projectile_radius")
    offset_bound = _ci_value(raw_bb, "Attack.attack@offset_bound")

    if times is not None and times > 1:
        config["normal_attack_volley_times"] = int(times)
        config["normal_attack_volley_interval"] = max(
            0.0,
            hit_interval if hit_interval is not None else 0.3,
        )
        # CATAPULT_SPLASH in upstream special.js; the data's 0.5 is the
        # 入戏-only radius and is intentionally not used here.
        config["normal_attack_volley_radius"] = 1.5
    if chain_targets is not None and chain_targets > 1:
        config["normal_attack_chain_targets"] = int(chain_targets)
        if chain_scale is not None:
            config["normal_attack_chain_scale"] = max(0.0, chain_scale)
        if projectile_range is not None and projectile_range > 0:
            config["normal_attack_chain_radius"] = projectile_range
    if summon_jumps is not None and summon_jumps > 0:
        config["normal_attack_chain_jumps"] = int(summon_jumps)
        config["normal_attack_chain_scale"] = max(
            0.0,
            summon_scale if summon_scale is not None else 0.8,
        )
        config.setdefault("normal_attack_chain_radius", 2.5)
    if freeze is not None and freeze > 0:
        # Upstream leaders.js applies the key as the ``cold`` status.
        config["normal_attack_cold"] = freeze
    if shell_delay is not None and shell_delay >= 0 and shell_radius is not None:
        config["normal_attack_shell_delay"] = shell_delay
        config["normal_attack_shell_radius"] = max(0.0, shell_radius)
        if offset_bound is not None:
            config["normal_attack_shell_offset_bound"] = max(0.0, offset_bound)
    return config


def _enemy_headshot_trapdamage(raw_bb: dict[str, float]) -> dict[str, float]:
    """Carry the ``shotbuff.attack@headshot_trapdamage`` device rider.

    Upstream 0.4.2 ``kitMtrbty`` (寻路者信使) applies the value as one flat
    **arts** hit after the single headshot normal attack lands, and only when
    the struck ally is a ``device``::

        if (trap > 0 && u.kind === 'device' && u.alive)
          hurt(b, e, u, trap, 'arts');

    The two V3_1_1 users are 寻路者阵地破坏者 (3000) and 寻路者信使 (5000);
    both descriptions name the target as the 冰淇淋机 device.  This is a
    fixed rider, not an ATK/headshot multiplier, so it must never be folded
    into ``atk`` or ``headshot_atk_scale``.

    The lane engine has no ally ``device`` unit class — enemies only strike
    operators/tokens — so ``deterministic._make_enemy_state`` intentionally
    has no consumer for the field.  It is still surfaced here so the real-data
    value is inspectable and a future enemy-vs-device path can read it without
    re-parsing the record.
    """

    trap = _ci_value(raw_bb, "shotbuff.attack@headshot_trapdamage")
    if trap is None or trap <= 0:
        return {}
    return {"headshot_trapdamage": trap}


def _enemy_summon_config(raw_bb: dict[str, float]) -> dict[str, float]:
    """On-taken-damage ASPD debuff from the bone defender's ``Summon.*`` keys.

    Upstream ``kitSpnshd``: when the defender takes damage, the damaging ally
    loses ``Summon.attack_speed`` ASPD for ``Summon.duration`` seconds, with
    unique refresh-keep semantics (no stack, no timer reset).  ``Summon.cnt``
    is the death-spawn count and is handled by ``enemy_death_effects``.
    """

    aspd = _ci_value(raw_bb, "Summon.attack_speed")
    duration = _ci_value(raw_bb, "Summon.duration")
    if aspd is None or aspd >= 0 or duration is None or duration <= 0:
        return {}
    return {
        "taken_attack_speed_debuff": abs(aspd),
        "taken_debuff_duration": duration,
    }


def _enemy_death_cloud_config(raw_bb: dict[str, float]) -> dict[str, float]:
    """Carry the 假想敌：蚀裂 death-cloud family (WP14-b02).

    Upstream 0.4.2 ``content/enemies/dot.js`` (``enemy_9006_actoxi``) fires a
    lobbed projectile at its killer when killed; the impact leaves a poison
    cloud that ticks every ``1.interval`` s for ``1.projectile_life_time`` s
    over ``1.projectile_range`` and deals ``atk * 1.damage_atk_scale`` arts
    damage per tick (``dmgZone`` with a sourceless source).

    ``deterministic``'s death hook already reads these exact keys through
    ``_enemy_talent_values`` and places the cloud on the death tile.  The
    numbered ``1.*`` keys used to be dropped here, so that branch could never
    fire.  Only a complete family is emitted: a lone ``1.damage_atk_scale`` has
    no radius/lifetime and must stay inert instead of inventing a zone.
    """

    radius = _ci_value(raw_bb, "1.projectile_range")
    life = _ci_value(raw_bb, "1.projectile_life_time")
    scale = _ci_value(raw_bb, "1.damage_atk_scale")
    if radius is None or radius <= 0 or life is None or life <= 0 or scale is None or scale <= 0:
        return {}
    config = {
        "1.projectile_range": radius,
        "1.projectile_life_time": life,
        "1.damage_atk_scale": scale,
    }
    interval = _ci_value(raw_bb, "1.interval")
    if interval is not None and interval > 0:
        config["1.interval"] = interval
    return config


def _enemy_spring_config(raw_bb: dict[str, float]) -> dict[str, float]:
    """Carry the 碎铳之簧 shield-regeneration delay (WP14-b02).

    ``1.regenerate_duration`` is the 25 s window after a spring's shield breaks
    before it is raised again (upstream ``kitSpring`` ``drop``/``tick``: 9019 /
    9020 additionally carry a silence for that window).  The spawn-time shield
    itself is granted by ``enemy_shield_effects``; the lane engine has no
    re-raise scheduler, so the value is surfaced under a canonical name for
    inspection without a runtime consumer.  Coverage stays partial.
    """

    regen = _ci_value(raw_bb, "1.regenerate_duration")
    if regen is None or regen <= 0:
        return {}
    return {"spring_regenerate_duration": regen}


def _max_number(bb: dict[str, float], *keys: str) -> float:
    """Largest positive value among ``keys`` (0.0 when none is present)."""

    values = [_ci_value(bb, key) for key in keys]
    return max(
        (float(value) for value in values if value is not None and value > 0),
        default=0.0,
    )


def _enemy_equipment_config(raw_bb: dict[str, float]) -> dict[str, float]:
    """Carry the 王权号令 equipment fields (WP14-b02 / WP14-b03).

    The lion's 王权号令 / 莫非王土 flow animates one picked-up equipment piece
    (``enemy_10028_vtswd`` / ``10029_vtshld`` / ``10030_vtwand``).  Each record
    spells the holder-side numbers twice: the generic first-talent block
    (``1.*``) that upstream 0.4.2 ``kitLion`` reads, and an equipment-named
    second-talent block (``2.vtswd.*`` / ``2.vtshld.*`` / ``2.vtwand.*``) that
    upstream never reads:

    * ``1.dynamic`` / ``2.vtswd.dynamic`` / ``2.vtshld.dynamic`` /
      ``2.vtwand.dynamic`` — the barrier amount granted to its holder
      ("获得一定量的屏障"); upstream ``kitLion`` reads the *enemy*-side barrier
      from its own ``store`` / ``storeA`` skill (``dynamic`` 5000) instead.  The
      two spellings agree on every shipped record, so one canonical field
      carries the maximum.
    * ``1.disarmed_duration`` / ``2.vtwand.disarmed_duration`` — the 3 s
      无法攻击 window the wand applies with the holder's first attack after
      pickup (upstream reads the generic ``1.disarmed_duration`` of the global
      ``enemy_10030_vtwand`` talent row, never the ``2.*`` copy).
    * ``2.not_combat`` — the wand's *operator-held* rider: "开启技能后一小段
      时间内的伤害使敌人战栗一定时间".  ``not_combat`` is the 战栗 duration, the
      same meaning the operator skill parser reads (see
      ``skill_from_record``); 10 s on the shipped record.
    * ``2.value`` — the flat 额外法术伤害 that rider deals alongside the
      战栗 (800).
    * ``2.work_time`` — the skill window that gates that rider (0.1 s,
      "开启技能后一小段时间内").  It is part of the same operator-held family
      and is surfaced as evidence; upstream ``kitEquip`` never reads it and
      ``kitLion`` only reads the enemy-side ``1.disarmed_duration``.

    The lane engine has no equipment-pickup flow for either side, so every
    value is only surfaced for inspection.  The barrier/disarm/rider values
    stay partial in coverage; the rider window stays unsupported because
    ``2.work_time`` has no reader even upstream.  The wand's rider is
    additionally gated on the ``2.vtwand.`` block so a lone ``2.not_combat``
    on an unrelated record is not read as a held-item 战栗.
    """

    config: dict[str, float] = {}
    barrier = _max_number(
        raw_bb,
        "1.dynamic",
        "2.vtswd.dynamic",
        "2.vtshld.dynamic",
        "2.vtwand.dynamic",
    )
    if barrier > 0:
        config["equipment_barrier_amount"] = barrier
    disarm = _max_number(
        raw_bb,
        "1.disarmed_duration",
        "2.vtwand.disarmed_duration",
    )
    if disarm > 0:
        config["equipment_disarmed_duration"] = disarm
    if any(str(name).lower().startswith("2.vtwand.") for name in raw_bb):
        tremble = _ci_value(raw_bb, "2.not_combat") or 0.0
        if tremble > 0:
            config["equipment_tremble_duration"] = tremble
        bonus = _ci_value(raw_bb, "2.value") or 0.0
        if bonus > 0:
            config["equipment_bonus_arts_damage"] = bonus
        window = _ci_value(raw_bb, "2.work_time") or 0.0
        if window > 0:
            config["equipment_tremble_window"] = window
    return config


def _enemy_same_target_aspd_config(raw_bb: dict[str, float]) -> dict[str, float]:
    """Carry 假想敌：铳's consecutive-same-target ASPD ramp (WP14-b03).

    ``enemy_9017_achunt`` / ``_2`` carry "对同一个目标进行攻击时，攻击速度逐渐
    提升" in their second talent: ``2.attack_speed`` 80 is the per-stack ASPD
    and ``2.max_stack_cnt`` 5 caps it.  Upstream 0.4.2 ``kitGun``
    (``content/bosses.js``) keeps the previous target and a stack counter::

        attack(c, b2) {
          const t = c.targets[0];
          if (t === P.last) P.n = Math.min(maxN, P.n + 1);
          else { P.last = t; P.n = 0; }
          setAspd(b2);
        }

    i.e. the first hit on a new target is at base ASPD, and every later hit on
    the same target adds one stack up to ``2.max_stack_cnt``.  The lane engine's
    ``_EnemyState`` has no per-target attack history (its only ASPD stacks are
    the ``enhance.*`` death stacks), so the pair is surfaced for inspection and
    coverage stays partial.

    ``2.max_valid_stack_cnt`` is deliberately not part of this family: the same
    upstream kit reads only ``2.max_stack_cnt`` and never the *valid* cap, so
    that key has no execution point at all (coverage: unsupported).
    """

    step = _ci_value(raw_bb, "2.attack_speed")
    cap = _ci_value(raw_bb, "2.max_stack_cnt")
    if step is None or step <= 0 or cap is None or cap <= 0:
        return {}
    return {
        "same_target_aspd_step": float(step),
        "same_target_aspd_max_stacks": int(cap),
    }


def _enemy_gun_charge_config(enemy_raw: dict[str, Any]) -> dict[str, float]:
    """Carry 假想敌：铳's 【最终之罚】 charge family (WP14-b04).

    ``enemy_9017_achunt`` / ``_2`` bind their prefab-``"1"`` row to the
    third-talent charge keys.  Upstream 0.4.2 ``kitGun``
    (``content/bosses.js``) reads them in the row's ``fire`` / ``tick``::

        const dur = T(ab, '3.duration') ?? 0;
        P.charge = { target, until: b2.time + dur, hit: new Set() };
        b2.addBuff(e2, { key: 'boss:charge', duration: dur,
                         flags: { noMove: true, disarm: true } });
        // per tick, toward the locked tile:
        const sp = (e2.s.moveSpeed + (T(ab, '3.move_speed') ?? 0)) * MOVE_SCALE * dt;
        // on each operator entering the 0.35 radius:
        hurt(..., e2.s.atk * (T(ab, '3.atk_scale') ?? 1), 'phys');

    i.e. ``3.duration`` is the dash window, ``3.move_speed`` an additive tile/s
    bonus on top of the unit's own speed and ``3.atk_scale`` the contact damage
    multiplier.  The lane engine's ``schedule_charge`` only drives the
    ``ChargeAttack`` prefab (a rooted target and one delayed blast) and
    ``schedule_rush`` accelerates along the existing path without contact
    damage, so the gun's free dash has no runtime.  The three values are
    surfaced for a future dash state and ``3.duration`` stays partial in
    coverage; they are deliberately not written to ``SimEnemySkill.duration``,
    which only pads the cast cooldown of a prefab-``"1"`` row that is not the
    dash.

    The family is gated on the record owning a prefab-``"1"`` row: upstream
    reads the keys only inside that skill's handler, so a lone ``3.duration``
    on another record is not evidence of a charge.
    """

    skills = enemy_raw.get("skills") or []
    if not any(
        isinstance(skill, dict) and str(skill.get("prefabKey") or "") == "1" for skill in skills
    ):
        return {}
    raw_bb = _numeric_bb((enemy_raw.get("talents") or {}).get("bb"))
    duration = _ci_value(raw_bb, "3.duration")
    if duration is None or duration <= 0:
        return {}
    config: dict[str, float] = {"gun_charge_duration": float(duration)}
    move_speed = _ci_value(raw_bb, "3.move_speed")
    if move_speed is not None and move_speed > 0:
        config["gun_charge_move_speed"] = float(move_speed)
    atk_scale = _ci_value(raw_bb, "3.atk_scale")
    if atk_scale is not None and atk_scale > 0:
        config["gun_charge_atk_scale"] = float(atk_scale)
    return config


def _enemy_armor_config(raw_bb: dict[str, float]) -> dict[str, float]:
    """Carry 假想敌：械's sub-50 % 冲击之械 summon gate (WP14-b04).

    ``enemy_9029_acfnc`` carries ``Armor.hp_ratio`` 0.5.  Upstream 0.4.2
    ``kitMech`` (``content/regulation-bosses.js``) keeps a one-shot flag::

        tick(b, e, a) {
          if (!halfRatio || a.armed || !(e.hpRatio < halfRatio)) return;
          a.armed = true;
          spawnArmorPair(b, e);   // two untargetable part entities, one per side
        }

    The hidden form (``enemy_9029_acfnc_2``) has no ``Armor.hp_ratio`` and
    summons its pair on spawn instead.  The lane engine has no ``part`` /
    untargetable armor entity and no HP-threshold listener, so the gate is
    surfaced as evidence and stays partial in coverage.  The paired
    ``Armor.damage_scale`` directional reduction is a separate key.
    """

    gate = _ci_value(raw_bb, "Armor.hp_ratio")
    if gate is None or not 0.0 < gate <= 1.0:
        return {}
    return {"armor_summon_hp_ratio": float(gate)}


def _enemy_web_config(raw_bb: dict[str, float]) -> dict[str, float]:
    """Carry 淤困之茧's bind duration (WP14-b04).

    ``enemy_9036_acweb`` is a token-only, no-attack web.  Upstream 0.4.2
    ``kitWeb`` (``content/regulation-bosses.js``) applies to every ally
    standing on its tile::

        b.addBuff(u, { key: bind, duration: dur, refresh: 'replace',
                       flags: { disarm: true, silence: true },
                       mods: { blockCnt: -99 } });

    with ``dur = Bundling.duration`` (25 s); the buff is removed when the web
    dies.  The lane engine owns operator ``disarm`` / ``silence`` / ``bind``
    state but no enemy web aura tick, so the duration is surfaced as evidence
    and stays partial.  ``Bundling.hp_ratio`` / ``Bundling.taunt_level`` are
    parsed by a later batch.
    """

    duration = _ci_value(raw_bb, "Bundling.duration")
    if duration is None or duration <= 0:
        return {}
    return {"web_bind_duration": float(duration)}


@dataclass(frozen=True)
class EnemyEchoRatios:
    """``4.ep_damage_ratio_passion`` / ``..._depassion`` form pair (余音).

    Upstream 0.4.2 ``kitEcho`` (``content/bosses.js``) picks the ratio by form
    in the 合奏 skill: gold → ``passion`` (0.3), dark → ``depassion`` (0.5),
    each applied as ``apoptosis`` gauge on the blast.  The lane engine has no
    gold/dark form machine (see ``2.hit_times_to_switch``), so the pair is
    evidence only.
    """

    passion: float
    depassion: float


def enemy_echo_ratios(enemy_raw: dict[str, Any]) -> EnemyEchoRatios | None:
    """Parse the 余音 two-form ensemble ratio pair, gated on its skill row."""

    talents = enemy_raw.get("talents") or {}
    if not isinstance(talents, dict):
        return None
    bb = _numeric_bb(talents.get("bb"))
    passion = _ci_value(bb, "4.ep_damage_ratio_passion")
    depassion = _ci_value(bb, "4.ep_damage_ratio_depassion")
    if passion is None or depassion is None or passion <= 0 or depassion <= 0:
        return None
    # ``kitEcho`` reads the pair inside ``ab.sk.Skill.fire``; a record without
    # the 合奏 row has no handler that would consume them.
    skills = enemy_raw.get("skills") or []
    if not any(
        isinstance(skill, dict) and str(skill.get("prefabKey") or "") == "Skill" for skill in skills
    ):
        return None
    return EnemyEchoRatios(passion=float(passion), depassion=float(depassion))


def enemy_talent_effects(enemy_raw: dict[str, Any]) -> list[SimEffect]:
    """Extract numeric enemy talents that the engine can execute."""

    effects: list[SimEffect] = []
    talents = enemy_raw.get("talents") or {}
    if not isinstance(talents, dict):
        return effects
    bb = _enemy_stat_bb(talents.get("bb"))
    raw_bb = _numeric_bb(talents.get("bb"))
    bb.update(_enemy_bleeding_config(raw_bb))
    bb.update(_enemy_attack_config(raw_bb))
    bb.update(_enemy_headshot_trapdamage(raw_bb))
    bb.update(_enemy_summon_config(raw_bb))
    bb.update(_enemy_death_cloud_config(raw_bb))
    bb.update(_enemy_spring_config(raw_bb))
    bb.update(_enemy_equipment_config(raw_bb))
    bb.update(_enemy_same_target_aspd_config(raw_bb))
    bb.update(_enemy_gun_charge_config(enemy_raw))
    bb.update(_enemy_armor_config(raw_bb))
    bb.update(_enemy_web_config(raw_bb))
    # ``Passive.damage_resistance`` is a permanent self modifier (扎罗 0.3);
    # other ``Passive.*`` families are conditional and parsed separately.
    passive_res = _ci_value(raw_bb, "Passive.damage_resistance") or 0.0
    if passive_res > 0:
        bb["damage_resistance"] = bb.get("damage_resistance", 0.0) + passive_res
    if bb:
        effects.append(
            SimEffect(
                source_id="enemy-talents",
                name="enemy-talents",
                kind="enemy_talent",
                bb=bb,
            )
        )
    return effects


_ELEMENT_TOKEN_RE = re.compile(r"<\$ba\.dt\.([a-z_]+)>")
_ELEMENT_TOKEN_ALIASES = {"burning": "burn"}
_KNOWN_ELEMENT_TOKENS = frozenset({"burn", "neural", "apoptosis", "erosion"})
# Explicit Chinese element phrases used by ability descriptions that carry no
# ``<$ba.dt.*>`` token.  The ``损伤`` suffix is required: bare 凋零/侵蚀 occur in
# enemy names and flavour text (凋零骑士, "被源石严重侵蚀") and must not be read
# as an element attachment.
_ELEMENT_CN_PHRASES = (
    ("凋亡损伤", "apoptosis"),
    ("凋零损伤", "apoptosis"),
    ("神经损伤", "neural"),
    ("侵蚀损伤", "erosion"),
    ("灼燃损伤", "burn"),
    # 狂躁 maps to the legacy ``necrosis`` gauge (0.4.2 ElementType 5 ANGER).
    ("狂躁损伤", "necrosis"),
)
_ELEMENT_RATIO_TAILS = frozenset(
    {
        "ep_damage_ratio",
        "ep_damage_ratio_passion",
        "ep_damage_ratio_depassion",
    }
)
_ELEMENT_RATIO_KEYS = (
    "empty.attack@ep_damage_ratio",
    "EpDamage.attack@ep_damage_ratio",
    "epdamage.attack@ep_damage_ratio",
    "combat.attack@ep_damage_ratio",
    "inside.attack@ep_damage_ratio",
    "pow.attack@ep_damage_ratio_normal",
    "pow.attack@ep_damage_ratio",
    "EpDamage.ep_damage_ratio",
    "ep.ep_damage_ratio",
    "Passive.attack@ep_damage_ratio",
    "attack@ep_damage_ratio",
    "ep_damage_ratio",
)


def _enemy_text_values(enemy_raw: dict[str, Any]):
    """Yield every display text an enemy record carries.

    Ability rows and the record header are the main source; skill descriptions
    are included because some kits repeat the element phrase only there.
    """

    for ability in enemy_raw.get("abilities") or []:
        if isinstance(ability, dict):
            yield ability.get("textRaw")
            yield ability.get("descRaw")
    yield enemy_raw.get("descRaw")
    for skill in enemy_raw.get("skills") or []:
        if isinstance(skill, dict):
            yield skill.get("description")
            yield skill.get("descRaw")


def enemy_element_tokens(enemy_raw: dict[str, Any]) -> list[str]:
    """Return recognised ``<$ba.dt.*>`` element tokens from ability text.

    Only tokens the engine can execute are returned.  ``burning`` is the data
    spelling of the simulator's ``burn`` element; ``element`` is a generic
    marker and is intentionally ignored.
    """

    tokens: list[str] = []
    for value in _enemy_text_values(enemy_raw):
        if not isinstance(value, str):
            continue
        for raw_token in _ELEMENT_TOKEN_RE.findall(value):
            element = _ELEMENT_TOKEN_ALIASES.get(raw_token, raw_token)
            if element in _KNOWN_ELEMENT_TOKENS and element not in tokens:
                tokens.append(element)
    return tokens


def enemy_element_text_tokens(enemy_raw: dict[str, Any]) -> list[str]:
    """Return elements spelled out in Chinese without a data token.

    Only complete phrases with ``损伤`` are recognised, so enemy names such as
    凋零骑士 and flavour-text verbs such as 侵蚀 do not become element carriers.
    """

    tokens: list[str] = []
    for value in _enemy_text_values(enemy_raw):
        if not isinstance(value, str):
            continue
        for phrase, element in _ELEMENT_CN_PHRASES:
            if phrase in value and element not in tokens:
                tokens.append(element)
    return tokens


def _ep_damage_ratio_key(key: str) -> str:
    """Last semantic segment of a key (strip namespace and ``attack@``)."""

    name = key.rsplit(".", 1)[-1]
    if "@" in name:
        name = name.rsplit("@", 1)[-1]
    return name


def _has_ep_damage_ratio(bb: dict[str, float]) -> bool:
    return any(_ep_damage_ratio_key(key) in _ELEMENT_RATIO_TAILS for key in bb)


def _enemy_ep_damage_ratio(bb: dict[str, float]) -> float | None:
    ratio = _first_number(bb, *_ELEMENT_RATIO_KEYS)
    if ratio is None:
        # The ``_passion`` / ``_depassion`` variants belong to the two-form
        # switch of “裂管之音”/“断弦之音”; the engine does not model that state,
        # so only the plain key may supply the always-on ratio.
        candidates = {
            round(value, 6)
            for key, value in bb.items()
            if _ep_damage_ratio_key(key) == "ep_damage_ratio" and value > 0
        }
        if len(candidates) == 1:
            ratio = candidates.pop()
    return None if ratio is None else max(0.0, float(ratio))


def _enemy_element(
    enemy_raw: dict[str, Any],
    *,
    ratio_bb: dict[str, float],
    by_id: dict[str, str],
) -> str:
    """Infer an enemy element from tokens, Chinese text or the hand-authored map.

    A token alone is not enough: the data also has to carry an
    ``ep_damage_ratio``-family key, otherwise the enemy is not actually an
    element carrier.  Chinese phrases are only used when no token exists, so an
    explicit ``<$ba.dt.*>`` marker always wins.
    """

    tokens = enemy_element_tokens(enemy_raw)
    if not tokens:
        tokens = enemy_element_text_tokens(enemy_raw)
    if tokens:
        return tokens[0] if _has_ep_damage_ratio(ratio_bb) else ""
    return by_id.get(str(enemy_raw.get("key") or ""), "")


# Hand-authored enemy content whose element attachment is not spelled out in
# bbStr (server/sim/content/enemies/special.js).
ENEMY_ELEMENT_BY_ID = {
    "enemy_1183_mlasrt": "erosion",
    "enemy_2009_csaudc": "neural",
    "enemy_10094_crstf": "neural",
    "enemy_10098_crhro": "neural",
    "enemy_10099_crvln": "neural",
    "enemy_1148_dssbr": "neural",
    "enemy_1148_dssbr_2": "neural",
    "enemy_1161_tidmag": "erosion",
    "enemy_1161_tidmag_2": "erosion",
    "enemy_1162_magmot": "erosion",
    "enemy_1229_darmy": "apoptosis",
    "enemy_1229_darmy_2": "apoptosis",
    "enemy_1305_mhslim": "burn",
    "enemy_1305_mhslim_2": "burn",
    "enemy_2021_syfish": "erosion",
    "enemy_2025_syufo": "erosion",
    "enemy_10067_ftsjc": "burn",
    "enemy_1435_dsflys": "neural",
    "enemy_2016_csphtm": "neural",
    "enemy_2017_csphts": "neural",
    "enemy_10043_sailor": "erosion",
    "enemy_10054_cjhot": "burn",
    "enemy_10097_crshd": "neural",
}


# Enemies whose *normal* attack carries an element (hand-authored kits).
ENEMY_NORMAL_ELEMENT_BY_ID = {
    "enemy_1275_dwlock_2": "apoptosis",
    "enemy_10067_ftsjc": "burn",
    "enemy_1148_dssbr": "neural",
    "enemy_1148_dssbr_2": "neural",
    "enemy_1161_tidmag": "erosion",
    "enemy_1161_tidmag_2": "erosion",
    "enemy_1162_magmot": "erosion",
    "enemy_1229_darmy": "apoptosis",
    "enemy_1229_darmy_2": "apoptosis",
    "enemy_1305_mhslim": "burn",
    "enemy_1305_mhslim_2": "burn",
    "enemy_2021_syfish": "erosion",
    "enemy_2025_syufo": "erosion",
    "enemy_1435_dsflys": "neural",
    "enemy_2016_csphtm": "neural",
    "enemy_2017_csphts": "neural",
    "enemy_10043_sailor": "erosion",
    "enemy_10054_cjhot": "burn",
    "enemy_10097_crshd": "neural",
}


def enemy_normal_element(enemy_raw: dict[str, Any]) -> tuple[str, float]:
    """(element, ratio) attached by this enemy's normal attack, if any."""

    bb = _numeric_bb((enemy_raw.get("talents") or {}).get("bb"))
    element = _enemy_element(
        enemy_raw,
        ratio_bb=bb,
        by_id=ENEMY_NORMAL_ELEMENT_BY_ID,
    )
    if not element:
        return "", 0.0
    ratio = _enemy_ep_damage_ratio(bb)
    return element, max(0.0, float(ratio or 0.0))


def enemy_attack_timing(enemy_raw: dict[str, Any]) -> tuple[float, float]:
    """(wind-up, rest) seconds from the enemy's attack clip.

    Upstream ``attackStand`` uses ``attackAnim.hit`` for the strike and the
    remaining clip for the post-attack stand; an enemy without a clip stands
    ``ATTACK_PAUSE`` (0.35 s).
    """

    anim = enemy_raw.get("attackAnim") or {}
    hit = max(0.0, float(anim.get("hit") or 0))
    duration = max(0.0, float(anim.get("dur") or 0))
    if duration > 0:
        return min(hit, duration), max(0.0, duration - hit)
    return 0.0, 0.35


def enemy_normal_attack_profile(enemy_raw: dict[str, Any]) -> tuple[float, int]:
    """Return ``(interval_override, hits_per_attack)`` for burst attacks.

    ``Boom.attack@cooldown`` + ``Boom.attack@attack_cd`` is the full cycle of
    enemies like 喷射罐 whose normal attack is a fixed multi-hit sequence and
    does not use the normal attack interval.
    """

    bb = _numeric_bb((enemy_raw.get("talents") or {}).get("bb"))
    raw_hits = bb.get("Boom.attack@times")
    if raw_hits is None:
        raw_hits = bb.get("Attack.attack@times")
    hits = max(1, int(raw_hits or 1))
    cycle = max(0.0, float(bb.get("Boom.attack@cooldown") or 0.0)) + max(
        0.0,
        float(bb.get("Boom.attack@attack_cd") or 0.0),
    )
    return cycle, hits


def enemy_normal_target_caps(enemy_raw: dict[str, Any]) -> tuple[int, int]:
    """Return ``(max_target, batch_max_target)`` for multi-target normal attacks.

    ``Passive.attack@max_target`` is how many operators one normal attack hits;
    ``Passive.attack@batch_max_target`` is the cross-lane cap.  The simulator
    runs a single lane, so the batch value is stored for coverage but never
    lowers the per-attack cap below ``max_target``.  “萨米的意志” spells its
    extra normal-attack target as ``Madness.enemy_smdeer_mad[attack].max_cnt``.
    """

    bb = _numeric_bb((enemy_raw.get("talents") or {}).get("bb"))
    passive_targets = max(1, int(bb.get("Passive.attack@max_target") or 1))
    madness_targets = max(0, int(bb.get("Madness.enemy_smdeer_mad[attack].max_cnt") or 0))
    targets = max(passive_targets, madness_targets)
    batch = max(targets, int(bb.get("Passive.attack@batch_max_target") or targets))
    return targets, batch


def enemy_charge_effect(enemy_raw: dict[str, Any]) -> SimEnemyCharge | None:
    """Parse the ``Charge`` per-attack stack and chained projectile jumps.

    ``Passive.attack@projectile_range`` is the jump radius of the chained
    projectile, not a normal-attack range: upstream 0.4.2 ``kitEel``
    (``content/regulation-bosses.js``) reads it as
    ``tv(ab, 'Passive.attack@projectile_range', 1.5)`` when a charge stack
    triggers the chain and otherwise falls back to 1.5 tiles.  The data value
    is in tiles, matching the grid distance the runtime compares against.
    """

    bb = _numeric_bb((enemy_raw.get("talents") or {}).get("bb"))
    max_stacks = max(0, int(bb.get("Charge.max_stack_cnt") or 0))
    if max_stacks <= 0:
        return None
    chain_radius = _ci_value(bb, "Passive.attack@projectile_range")
    return SimEnemyCharge(
        max_stacks=max_stacks,
        atk_per_stack=float(bb.get("Charge.atk") or 0.0),
        chain_scale=min(
            1.0,
            max(0.0, float(bb.get("Charge.attack@chain.atk_scale") or 1.0)),
        ),
        chain_targets=max(0, int(bb.get("Charge.attack@chain.max_target") or 0)),
        targets_per_stack=max(
            0,
            int(
                bb.get("Charge.attack@selector.stack_per_extra")
                or bb.get("Charge.attack@selector.extra_per_stack")
                or 0
            ),
        ),
        # Keep the upstream default when the record omits the talent key.
        chain_radius=max(0.0, chain_radius if chain_radius is not None else 1.5),
    )


def enemy_stack_effect(enemy_raw: dict[str, Any]) -> SimEnemyStack | None:
    """Parse ``SkillTrigger`` periodic self-stacking plus ``ForeverEnhance``."""

    bb = _numeric_bb((enemy_raw.get("talents") or {}).get("bb"))
    interval = max(0.0, float(bb.get("SkillTrigger.interval") or 0.0))
    max_stacks = max(0, int(bb.get("SkillTrigger.max_stack_cnt") or 0))
    if interval <= 0 or max_stacks <= 0:
        return None
    atk_add = 0.0
    speed_add = 0.0
    for skill in enemy_raw.get("skills") or []:
        if not isinstance(skill, dict):
            continue
        if str(skill.get("prefabKey") or "") != "ForeverEnhance":
            continue
        skill_bb = _numeric_bb(skill.get("bb"))
        atk_add = float(skill_bb.get("atk_add") or 0.0)
        speed_add = float(skill_bb.get("move_speed_add") or 0.0)
        break
    return SimEnemyStack(
        interval=interval,
        max_stacks=max_stacks,
        atk_add=atk_add,
        speed_add=speed_add,
    )


def enemy_projectile_boom_effect(enemy_raw: dict[str, Any]) -> SimEnemyDeathZone | None:
    """Parse ``ProjectileBoomRange`` as a lingering burn zone on hit."""

    bb = _numeric_bb((enemy_raw.get("talents") or {}).get("bb"))
    damage = max(0.0, float(bb.get("ProjectileBoomRange.attack@value") or 0.0))
    if damage <= 0:
        return None
    return SimEnemyDeathZone(
        radius=max(0.0, float(bb.get("ProjectileBoomRange.attack@projectile_range") or 1.0)),
        duration=max(
            0.0,
            float(bb.get("ProjectileBoomRange.attack@projectile_life_time") or 0.0),
        ),
        interval=1.0,
        damage_low=damage,
        damage_high=damage,
        damage_type="arts",
    )


def enemy_revive_effect(enemy_raw: dict[str, Any]) -> SimEnemyRevive | None:
    """Parse ``Revive[Trigger]`` downed/revive state."""

    bb = _numeric_bb((enemy_raw.get("talents") or {}).get("bb"))
    hits = max(0, int(bb.get("Revive[Trigger].prop_max_hp") or 0))
    delay = max(0.0, float(bb.get("Revive[Trigger].interval") or 0.0))
    if hits == 0 and delay == 0:
        return None
    return SimEnemyRevive(
        hits=hits,
        delay=delay,
        shield_hits=max(0, int(bb.get("Aura.max_damage_block_cnt") or 0)),
        shield_radius=max(0.0, float(bb.get("Aura.range_radius") or 1.8)),
    )


def enemy_rebirth_effect(enemy_raw: dict[str, Any]) -> SimEnemyRebirth | None:
    """Parse a self-rebirth from ``reborn.*`` / ``Reborn.*`` talent keys.

    The data carries two spellings of the same mechanic.  ``Reborn.hp_ratio``
    is the HP ratio the enemy stands up with; when it is absent the upstream
    ``reborn()`` default is full HP (1.0), unlike the form-switch default on
    ``SimEnemyRebirth``.  ``reborn.duration`` is the rebirth/telegraph window
    before standing up and maps to ``delay``; ``reborn.invincible`` is the
    post-rebirth invulnerability window.

    The rebirth is always a self form switch, so ``key`` stays empty and the
    engine reuses the enemy's own spec (which also stops after one rebirth via
    ``rebirth_used``).  ``reborn.sp`` is carried as the new form's starting
    skill SP (negative values clamp to zero).  Form-only values such as
    ``reborn.atk`` and the ``[reborn]`` ability prefixes
    (``AtkUp.enemy_...``) cannot be represented on ``SimEnemyRebirth`` and are
    intentionally ignored.
    """

    talents = enemy_raw.get("talents") or {}
    if not isinstance(talents, dict):
        return None
    bb = _numeric_bb(talents.get("bb"))
    if not any(str(key).lower().startswith("reborn.") for key in bb):
        return None
    raw_ratio = _ci_lookup(bb, "Reborn.hp_ratio")
    hp_ratio = 1.0
    if (
        isinstance(raw_ratio, (int, float))
        and not isinstance(raw_ratio, bool)
        and 0.0 < float(raw_ratio) <= 1.0
    ):
        hp_ratio = float(raw_ratio)
    return SimEnemyRebirth(
        key="",
        hp_ratio=hp_ratio,
        delay=max(0.0, _ci_number(bb, "reborn.duration")),
        invulnerable=max(0.0, _ci_number(bb, "reborn.invincible")),
        # Upstream rebirth() resets cooldowns; the data's ``-1`` means the new
        # form starts with no inherited SP (the engine clamps negatives).
        sp=_ci_number(bb, "reborn.sp"),
    )


def enemy_shield_effects(
    enemy_raw: dict[str, Any],
    *,
    max_hp: float | None = None,
) -> list[SimShield]:
    """Parse the enemy shield layers the engine can execute from spawn.

    ``max_hp`` lets the scenario builders pass the already-scaled enemy HP;
    without it the record's base ``stats.maxHp`` is used.

    Supported keys:

    * ``M0Shield.init_shield_hp_ratio`` — HP-ratio barrier (any damage).
    * ``Shield.max_block_damage_cnt`` / ``Shield.block_damage_cnt`` — the
      native phys/arts count shield (``hits``; upstream grants the max count).
    * ``1.block_damage_max_times`` — 碎铳之簧 9020's 频次护盾, the same count
      shield under the talent's numbered namespace (any HP damage type).
    * ``shield.dynamic`` — the initial arts-only barrier of 1509/1511.
    * ``RefreshShield.dynamic`` (skill) — the same arts barrier, refreshed by
      the skill; the initial layer is modelled, the periodic refresh is not.
    * ``refreshshield.hp_ratio`` (skill or talent) — HP-ratio barrier (any
      damage) such as 墓碑's periodic shield.

    Deliberately skipped because their semantics are not a spawn-time shield
    or the engine cannot associate the value with a layer: ``ShieldGen``
    (unblocked-only damage reduction), ``Shield.max_stack_cnt`` /
    ``min_stack_cnt`` and the ColdShield/MeltShield stacks (layered cold
    shield), ``InvisibleShield`` (already modelled as an enemy skill),
    ``ShieldBurst.dynamic`` (shield + delayed blast skill), ``1.shield_ratio``
    (9018's arts-pool barrier: the engine's shield model has the amount, but
    the shield also carries the 0.1 phys-taken cut and the counter hit, which
    are not modelled), and the while-up stat buffs ``M0Shield.damage_resistance``
    / ``M0Shield.attack_speed`` / ``shield.max_hp`` / ``shield.attack_speed``
    (persistent modifiers, not shield amounts).
    """

    talents = enemy_raw.get("talents") or {}
    bb = _numeric_bb(talents.get("bb")) if isinstance(talents, dict) else {}
    stats = enemy_raw.get("stats") or {}
    hp = (
        float(max_hp)
        if isinstance(max_hp, (int, float)) and float(max_hp) > 0
        else max(0.0, float(stats.get("maxHp") or 0))
    )
    shields: list[SimShield] = []

    ratio = _ci_number(bb, "M0Shield.init_shield_hp_ratio")
    if ratio > 0 and hp > 0:
        shields.append(SimShield(amount=ratio * hp, group="M0Shield"))

    hits = 0
    for key in ("Shield.max_block_damage_cnt", "Shield.block_damage_cnt"):
        value = _ci_lookup(bb, key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            hits = max(hits, int(value))
    # 碎铳之簧 (9020_actrpc): the 频次护盾 "受到数次伤害后消失" is the numbered
    # copy of the same count shield.  Upstream ``kitSpring`` raises it at spawn
    # with ``shieldHits = 1.block_damage_max_times`` (5) and no ``shieldType``,
    # so any HP-damage instance consumes one hit.  The shield is re-raised after
    # ``1.regenerate_duration`` (25 s) and the spring is unblockable while it is
    # up; neither the timer nor the unblockable flag is modelled, so this is the
    # initial layer only — the same one-shot treatment as
    # ``Shield.block_damage_cnt`` above.
    spring_hits = int(_ci_number(bb, "1.block_damage_max_times"))
    if spring_hits > 0:
        shields.append(SimShield(hits=spring_hits, group="spring"))
    if hits > 0:
        shields.append(
            SimShield(
                hits=hits,
                damage_types=["phys", "arts"],
                group="Shield",
            )
        )

    skill_shields = [
        _numeric_bb(skill.get("bb"))
        for skill in enemy_raw.get("skills") or []
        if isinstance(skill, dict) and str(skill.get("prefabKey") or "").lower() == "refreshshield"
    ]
    dynamic = 0.0
    for skill_bb in skill_shields:
        dynamic = max(dynamic, _ci_number(skill_bb, "dynamic"))
    if dynamic <= 0:
        dynamic = _ci_number(bb, "shield.dynamic")
    if dynamic > 0:
        shields.append(
            SimShield(
                amount=dynamic,
                damage_types=["arts"],
                group="shield.dynamic",
            )
        )

    ratio = max(
        _ci_number(bb, "refreshshield.hp_ratio"),
        max((_ci_number(skill_bb, "hp_ratio") for skill_bb in skill_shields), default=0.0),
    )
    if ratio > 0 and hp > 0:
        shields.append(SimShield(amount=ratio * hp, group="refreshshield"))
    return shields


def enemy_confinement_effect(enemy_raw: dict[str, Any]) -> SimEnemyConfinement | None:
    """Parse the prisoner confinement/release state from ``talents.bb``."""

    bb = _numeric_bb((enemy_raw.get("talents") or {}).get("bb"))
    attacks = max(0, int(bb.get("confinement.times") or 0))
    if attacks == 0:
        return None
    return SimEnemyConfinement(
        attacks=attacks,
        attack_speed=float(bb.get("confinement.attack_speed") or 0.0),
        defense=max(0.0, float(bb.get("confinement.def") or 0.0)),
        liberty_atk=float(bb.get("liberty.atk") or 0.0),
        liberty_res=max(0.0, float(bb.get("liberty.magic_resistance") or 0.0)),
        liberty_hp_regen=max(0.0, float(bb.get("liberty.hp_recovery_per_sec") or 0.0)),
        liberty_def_penetrate=max(
            0.0,
            float(bb.get("liberty.def_penetrate") or 0.0),
        ),
    )


def enemy_aura_effect(enemy_raw: dict[str, Any]) -> SimEnemyAura | None:
    """Build the generic enemy aura from a talent blackboard.

    Only data-driven, well-defined keys become runtime fields; unknown aura
    keys stay in ``bb`` for the coverage report.  The radius is shared by the
    ``Aura.*``, ``defup.*`` and ``atkSpeedDown.*`` families because the data
    stores it under any of those prefixes.

    Deliberate gaps in the V3_1_1 aura batch (documented in
    ``effect_coverage``): ``Aura.stackStep`` only divides 莱塔尼亚 bond layers
    in 0.4.2 ``bonds/regulation.js`` (the lane engine has no bond-layer
    aura); ``aura.range_radius``/``AuraAttributeUp.range_radius`` are radii for
    the burning-reed and enemy ASPD/RES auras, neither of which has a runtime
    field; ``aura.enemy_talent_disabled`` is never read by 0.4.2 ``kitEmber``.
    A lone radius is not turned into an empty aura here.
    """

    bb = _numeric_bb((enemy_raw.get("talents") or {}).get("bb"))
    if not bb:
        return None
    block_penalty = max(0, -int(bb.get("Aura.block_cnt") or 0))
    operator_aspd = max(
        0.0,
        float(bb.get("Aura.base_attack_speed") or 0.0)
        + float(bb.get("Aura.attack_speed_per_stack") or 0.0),
    )
    self_atk_per_token = max(0.0, float(bb.get("aura.atk") or 0.0))
    self_atk_max_tokens = max(0, int(bb.get("aura.max_valid_stack_cnt") or 0))
    ally_atk_pct = 0.0
    ally_atk_max_stacks = 0
    for key, value in bb.items():
        if key.startswith("aura.") and key.endswith("].atk"):
            ally_atk_pct = max(ally_atk_pct, float(value))
        if key.startswith("aura.") and key.endswith("].max_valid_stack_cnt"):
            ally_atk_max_stacks = max(ally_atk_max_stacks, int(value))

    radius = float(
        _ci_value(
            bb,
            "Aura.range_radius",
            "aura.range_radius",
            "defup.range_radius",
            "atkSpeedDown.range_radius",
        )
        or 1.0
    )

    # ``atkSpeedDown.attack_speed`` is either a fraction (-0.5 = -50%) or a
    # point value (-80).  Normalise both to attack-speed points.
    aspd_down = abs(_ci_value(bb, "atkSpeedDown.attack_speed") or 0.0)
    if aspd_down <= 1.0:
        aspd_down *= 100.0
    has_aspd_radius = _ci_value(bb, "atkSpeedDown.range_radius") is not None
    operator_aspd_debuff = (
        aspd_down
        if has_aspd_radius or (aspd_down > 0 and _ci_value(bb, "defup.range_radius") is not None)
        else 0.0
    )
    blocker_aspd_debuff = aspd_down if aspd_down > 0 and operator_aspd_debuff == 0 else 0.0

    defup = max(0.0, _ci_value(bb, "defup.def") or 0.0)
    has_defup_radius = _ci_value(bb, "defup.range_radius") is not None
    enemy_def_flat = defup if defup > 0 and has_defup_radius else 0.0
    shield_def_flat = defup if defup > 0 and not has_defup_radius else 0.0

    if (
        block_penalty == 0
        and operator_aspd == 0
        and self_atk_per_token == 0
        and ally_atk_pct == 0
        and operator_aspd_debuff == 0
        and blocker_aspd_debuff == 0
        and enemy_def_flat == 0
        and shield_def_flat == 0
    ):
        return None
    return SimEnemyAura(
        radius=max(1e-6, radius),
        block_penalty=block_penalty,
        operator_aspd=operator_aspd,
        operator_aspd_debuff=operator_aspd_debuff,
        enemy_def_flat=enemy_def_flat,
        shield_def_flat=shield_def_flat,
        blocker_aspd_debuff=blocker_aspd_debuff,
        self_atk_per_token=self_atk_per_token,
        self_atk_max_tokens=self_atk_max_tokens,
        ally_atk_pct=ally_atk_pct,
        ally_atk_max_stacks=ally_atk_max_stacks,
    )


def enemy_trait_effect(enemy_raw: dict[str, Any]) -> SimEnemyTrait | None:
    """Parse the ``traitAbility.*`` partner mechanic.

    ``traitAbility.attack_speed`` is a hostile operator ASPD aura that only
    activates while the complementary partner is nearby.  Conversely
    ``traitAbility.base_attack_time`` shortens the owner's own attack interval
    while its partner is nearby.  Partner identity is inferred from the
    complementary key, never from an enemy id.
    """

    bb = _numeric_bb((enemy_raw.get("talents") or {}).get("bb"))
    keys = sorted(key.lower() for key in bb if key.lower().startswith("traitability."))
    if not keys:
        return None
    aspd = _ci_value(bb, "traitAbility.attack_speed") or 0.0
    bat = _ci_value(bb, "traitAbility.base_attack_time") or 0.0
    operator_aspd_debuff = abs(aspd) if aspd < 0 else 0.0
    self_interval_reduction = abs(bat) if bat < 0 else 0.0
    if operator_aspd_debuff == 0 and self_interval_reduction == 0:
        return None
    partner = ""
    if operator_aspd_debuff > 0:
        partner = "traitability.base_attack_time"
    elif self_interval_reduction > 0:
        partner = "traitability.attack_speed"
    radius = float(_ci_value(bb, "traitAbility.range_radius") or 1.1)
    return SimEnemyTrait(
        radius=max(1e-6, radius),
        operator_aspd_debuff=operator_aspd_debuff,
        self_interval_reduction=self_interval_reduction,
        partner_trait_key=partner,
        keys=keys,
    )


def enemy_passive_effect(enemy_raw: dict[str, Any]) -> SimEnemyPassive | None:
    """Parse the deterministic ``Passive.*`` families.

    The namespace is ambiguous, so each sub-key is matched separately:

    * ``Passive.interval`` + ``Passive.range_radius`` + ``Passive.atk_scale``
      — unblocked periodic splash (遮天面包机).
    * ``Passive.hp_ratio`` / ``Passive.fixed_value_damage`` — continuous self
      HP loss (血珀 / 开天汽水瓶).
    * ``Passive.<name>[speed].move_speed`` + ``.interval`` + ``.max_time`` —
      stepwise speed ramp (开天汽水瓶).
    """

    bb = _numeric_bb((enemy_raw.get("talents") or {}).get("bb"))
    if not bb:
        return None
    stats = enemy_raw.get("stats") or {}
    damage_type = str(stats.get("dmgType") or "phys")
    interval = max(0.0, _ci_value(bb, "Passive.interval") or 0.0)
    scale = max(0.0, _ci_value(bb, "Passive.atk_scale") or 0.0)
    radius = max(0.0, _ci_value(bb, "Passive.range_radius") or 0.0)
    unblocked_interval = interval if interval > 0 and scale > 0 and radius > 0 else 0.0

    self_damage_ratio = max(0.0, _ci_value(bb, "Passive.hp_ratio") or 0.0)
    self_damage_flat = max(0.0, _ci_value(bb, "Passive.fixed_value_damage") or 0.0)

    speed_interval = 0.0
    speed_add = 0.0
    speed_max_time = 0.0
    for key, value in bb.items():
        lower = key.lower()
        if not lower.startswith("passive.") or "[speed]." not in lower:
            continue
        field = lower.rsplit("[speed].", 1)[-1]
        if field == "move_speed":
            speed_add = max(0.0, value)
        elif field == "interval":
            speed_interval = max(0.0, value)
        elif field == "max_time":
            speed_max_time = max(0.0, value)
    if speed_interval <= 0 or speed_add <= 0:
        speed_add = 0.0
        speed_interval = 0.0

    if (
        unblocked_interval == 0
        and self_damage_ratio == 0
        and self_damage_flat == 0
        and speed_interval == 0
    ):
        return None
    return SimEnemyPassive(
        unblocked_interval=unblocked_interval,
        unblocked_radius=radius,
        unblocked_atk_scale=scale,
        unblocked_damage_type=damage_type if damage_type in {"phys", "arts", "true"} else "phys",
        self_damage_ratio=self_damage_ratio,
        self_damage_flat=self_damage_flat,
        speed_interval=speed_interval,
        speed_add=speed_add,
        speed_max_time=speed_max_time,
    )


@dataclass(frozen=True)
class EnemySplitTrigger:
    """``0.hp_ratio`` first-low-HP self split (诡核集养者/异光体集养者).

    Upstream 0.4.2 ``kitDsdivi`` (``content/enemies/regulation.js``) splits
    once when a damage instance leaves the enemy below ``0.hp_ratio`` while it
    is not silenced.  The child is summoned on the same route ± the *skill's*
    ``offset_bound`` (0.3), carries the parent's current HP ratio and is marked
    so it cannot split again.  The talent's own ``0.interval`` /
    ``0.offset_bound`` are never read upstream: the summon has no delay and
    PRTS's 0.6 square is the skill's 0.3 offset.  They are carried as evidence
    only and stay partial in ``effect_coverage``.
    """

    hp_ratio: float
    interval: float
    talent_offset_bound: float
    skill_offset_bound: float
    child_key: str


@dataclass(frozen=True)
class EnemyDeathChoice:
    """``0.prob1`` / ``0.prob2`` / ``0.cnt`` weighted death spawn (蕴核饲育者).

    Upstream 0.4.2 ``kitDsfull`` rolls one battle-RNG value when a killed enemy
    dies: ``r < prob1`` selects ``enemy_1``, else ``r < prob1 + prob2`` selects
    ``enemy_2``, otherwise ``enemy_3``; ``cnt`` children spawn immediately on
    the death tile.  The lane runtime's ``SimEnemyDeathSpawn`` carries one fixed
    key and no probability, so the rule is parsed as evidence only and the keys
    stay partial.
    """

    candidates: tuple[str, ...]
    prob1: float
    prob2: float
    count: int


@dataclass(frozen=True)
class EnemyPeriodicSummon:
    """``1.<prefix>_t_1[high_hp|low_hp].interval`` constant summon loop.

    Upstream 0.4.2 ``pipeCore`` (``content/bosses.js``) summons ``enemy_key``
    every ``high_hp`` seconds, or every ``low_hp`` seconds while HP is below
    ``hp_ratio``.  The deterministic engine has no talent-level summon timer,
    so the pair is parsed as evidence only and the keys stay partial.
    """

    key: str
    high_hp_interval: float
    low_hp_interval: float
    hp_threshold: float


@dataclass(frozen=True)
class EnemySummonRules:
    """Talent-triggered summon families the lane runtime cannot execute yet."""

    split: EnemySplitTrigger | None = None
    death_choice: EnemyDeathChoice | None = None
    periodic: EnemyPeriodicSummon | None = None


_PREFIXED_HP_RATIO_RE = re.compile(r"^(\d+)\.hp_ratio$")
_PREFIXED_PROB_RE = re.compile(r"^(\d+)\.prob1$")
_PERIODIC_INTERVAL_RE = re.compile(
    r"^(\d+)\.([a-z0-9_]+)_t_1\[(high|low)_hp\]\.interval$",
    re.IGNORECASE,
)


def _skill_bb_strings(skill: dict[str, Any]) -> dict[str, Any]:
    raw = skill.get("bbStr")
    return raw if isinstance(raw, dict) else {}


def enemy_summon_rules(enemy_raw: dict[str, Any]) -> EnemySummonRules | None:
    """Parse the numbered summon families the talent layer owns.

    Three V3_1_1 records use a numeric blackboard prefix as the link between a
    talent and the row it controls:

    * ``enemy_1436_dsdivi`` / ``_2`` (诡核集养者 / 异光体集养者):
      ``0.hp_ratio`` is the first-low-HP split threshold; the prefab ``"0"``
      row is the split action itself and is cast by the talent listener, not by
      the skill scheduler (see ``_talent_triggered_summon_prefab``).
    * ``enemy_1437_dsfull`` / ``_2`` (蕴核饲育者 / 异光体饲育者): ``0.prob1``
      / ``0.prob2`` / ``0.cnt`` are the weighted death-spawn table over the
      ``0.enemy_1..3`` strings.
    * ``enemy_9021_acduml`` / ``_2`` (假想敌：管) and ``enemy_9022_acdumm``
      (假想敌：弦): ``1.<prefix>_t_1[high_hp|low_hp].interval`` is the constant
      summon loop; ``1.hp_ratio`` selects the low-HP cadence and
      ``1.enemy_key`` names the child.

    None of the three has a runtime consumer in the lane engine, so parsing
    them here is deliberately evidence-only: ``effect_coverage`` keeps every
    key partial instead of pretending the trigger layer runs.  The values are
    still parsed from the record (not hard-coded) so a future trigger/timer
    subsystem can consume them without re-reading the data.
    """

    talents = enemy_raw.get("talents") or {}
    if not isinstance(talents, dict):
        return None
    bb = _numeric_bb(talents.get("bb"))
    strings_raw = talents.get("bbStr")
    strings = strings_raw if isinstance(strings_raw, dict) else {}
    skills = [skill for skill in enemy_raw.get("skills") or [] if isinstance(skill, dict)]
    skills_by_prefab = {
        str(skill.get("prefabKey")): skill for skill in skills if skill.get("prefabKey") is not None
    }

    split: EnemySplitTrigger | None = None
    for key, value in bb.items():
        match = _PREFIXED_HP_RATIO_RE.match(key)
        if match is None or not 0.0 < value <= 1.0:
            continue
        prefix = match.group(1)
        skill = skills_by_prefab.get(prefix)
        if skill is None:
            continue
        skill_bb = _numeric_bb(skill.get("bb"))
        child_key = _skill_bb_strings(skill).get("enemy_key")
        if not isinstance(child_key, str) or not child_key:
            # A numeric HP-ratio key outside a summon row (假想敌：管's skill 1
            # also carries ``1.hp_ratio``) is not the split family.  The split
            # row always names its child in ``bbStr``.
            continue
        split = EnemySplitTrigger(
            hp_ratio=float(value),
            interval=max(0.0, float(bb.get(f"{prefix}.interval", 0.0))),
            talent_offset_bound=max(0.0, float(bb.get(f"{prefix}.offset_bound", 0.0))),
            skill_offset_bound=max(0.0, float(skill_bb.get("offset_bound", 0.0))),
            child_key=child_key,
        )
        break

    death_choice: EnemyDeathChoice | None = None
    prob_prefixes = sorted(
        {match.group(1) for key in bb if (match := _PREFIXED_PROB_RE.match(key))}
    )
    for prefix in prob_prefixes:
        candidates = tuple(
            value
            for _name, value in sorted(
                (name, value)
                for name, value in strings.items()
                if str(name).startswith(f"{prefix}.enemy_") and isinstance(value, str) and value
            )
        )
        if not candidates:
            continue
        death_choice = EnemyDeathChoice(
            candidates=candidates,
            # Upstream ``kitDsfull`` defaults: prob1 0.2, prob2 0.5, cnt 1.
            prob1=max(0.0, float(bb.get(f"{prefix}.prob1", 0.2))),
            prob2=max(0.0, float(bb.get(f"{prefix}.prob2", 0.5))),
            count=max(0, int(bb.get(f"{prefix}.cnt", 1))),
        )
        break

    periodic_intervals: dict[tuple[str, str], dict[str, float]] = {}
    for key, value in bb.items():
        match = _PERIODIC_INTERVAL_RE.match(key)
        if match is None or value <= 0:
            continue
        slot = periodic_intervals.setdefault((match.group(1), match.group(2).lower()), {})
        slot[match.group(3).lower()] = float(value)
    periodic: EnemyPeriodicSummon | None = None
    for (prefix, _stem), slot in sorted(periodic_intervals.items()):
        if "high" not in slot:
            continue
        key = strings.get(f"{prefix}.enemy_key")
        if not isinstance(key, str) or not key:
            continue
        threshold = max(0.0, min(1.0, float(bb.get(f"{prefix}.hp_ratio", 0.0))))
        periodic = EnemyPeriodicSummon(
            key=key,
            high_hp_interval=slot["high"],
            low_hp_interval=slot.get("low", slot["high"]),
            hp_threshold=threshold,
        )
        break

    if split is None and death_choice is None and periodic is None:
        return None
    return EnemySummonRules(split=split, death_choice=death_choice, periodic=periodic)


_OPERATOR_DEBUFF_PREFABS = frozenset(
    {
        "AcidRain",
        "AtkDesWeaken",
        "Bound",
        "FearCage",
        "Roar",
        "SandStorm",
    }
)
_ZONE_PREFABS = frozenset({"AcidRain", "Flame"})


def _prefixed_cd_field(bb: dict[str, float], field: str) -> float | None:
    """Read ``<prefix>[cd].<field>`` when the value is unambiguous.

    Flame/fire store their real duration and cooldown under skill-specific
    prefixes instead of the generic ``bb.duration``/``raw.cooldown`` slots.
    """

    suffix = f"[cd].{field}"
    values = {round(value, 6) for key, value in bb.items() if key.endswith(suffix)}
    if len(values) == 1:
        return values.pop()
    return None


def _enemy_skill_zone(
    enemy_raw: dict[str, Any],
    prefab: str,
    bb: dict[str, float],
    *,
    duration: float,
) -> SimEnemyDeathZone | None:
    """Build the lingering zone for Flame/AcidRain-style skills."""

    stats = enemy_raw.get("stats") or {}
    attack = max(0.0, float(stats.get("atk") or 0.0))
    if prefab == "Flame":
        talent_bb = _numeric_bb((enemy_raw.get("talents") or {}).get("bb"))
        scale = max(0.0, float(bb.get("atk_scale") or 0.0))
        amount = attack * scale
        element_amount = attack * max(0.0, float(bb.get("ep_damage_ratio") or 0.0))
        return SimEnemyDeathZone(
            radius=max(0.0, float(talent_bb.get("traitAbility.range_radius") or 1.1)),
            duration=max(0.0, duration),
            interval=max(0.05, float(bb.get("hit_interval") or 0.5)),
            damage_low=amount,
            damage_high=amount,
            damage_type="arts",
            element="burn" if element_amount > 0 else "",
            element_amount=element_amount,
            follow_source=True,
        )
    if prefab == "AcidRain":
        amount = max(0.0, float(bb.get("damage") or 0.0))
        return SimEnemyDeathZone(
            radius=0.0,
            duration=max(0.0, duration),
            interval=max(0.05, float(bb.get("interval") or 0.5)),
            damage_low=amount,
            damage_high=amount,
            damage_type="true",
            attack_speed_debuff=max(0.0, -float(bb.get("attack_speed") or 0.0)),
            global_scope=True,
        )
    return None


def _talent_triggered_summon_prefab(enemy_raw: dict[str, Any], prefab: str) -> bool:
    """True when a numbered skill row is only cast by its talent listener.

    ``enemy_1436_dsdivi`` / ``_2`` carry a prefab ``"0"`` self-summon row with
    cooldown 0.  Upstream 0.4.2 ``kitDsdivi`` casts that row from the
    ON_APPLIED_MODIFIER listener once a damage instance leaves the enemy below
    ``0.hp_ratio``; it is not an auto skill.  Scheduling it as a normal enemy
    skill would summon a full-HP copy on the first strike, so the row is left
    out until the runtime owns the HP trigger and the copied HP ratio.
    """

    if not prefab.isdigit():
        return False
    talents = enemy_raw.get("talents") or {}
    if not isinstance(talents, dict):
        return False
    bb = _numeric_bb(talents.get("bb"))
    return f"{prefab}.hp_ratio" in bb


def enemy_skills(enemy_raw: dict[str, Any]) -> list[SimEnemySkill]:
    """Convert enemy skill records into timed attack/buff descriptors.

    Numbered rows that a talent listener casts are left out: 诡核集养者's
    prefab-``"0"`` self split is triggered by the HP listener
    ``_talent_triggered_summon_prefab``, not by the skill scheduler.
    """

    result: list[SimEnemySkill] = []
    for index, raw in enumerate(enemy_raw.get("skills") or []):
        if not isinstance(raw, dict):
            continue
        bb = _numeric_bb(raw.get("bb"))
        bb_str_raw = raw.get("bbStr")
        bb_str: dict[str, Any] = bb_str_raw if isinstance(bb_str_raw, dict) else {}
        summon_key = bb_str.get("enemy_key") or bb_str.get("summon_enemy_key")
        if not isinstance(summon_key, str):
            summon_key = None
        branch_id = bb_str.get("branch_id")
        if not isinstance(branch_id, str):
            branch_id = ""
        atk_scale = float(bb.get("atk_scale") or bb.get("damage_scale") or 1.0)
        prefab = str(raw.get("prefabKey") or raw.get("skillId") or "")
        prefixed_duration = _prefixed_cd_field(bb, "duration")
        prefixed_cooldown = _prefixed_cd_field(bb, "cooldown")
        duration = max(
            0.0,
            float(raw.get("duration") or bb.get("duration") or prefixed_duration or 0.0),
        )
        cooldown = max(0.0, float(raw.get("cooldown") or prefixed_cooldown or 0.0))
        zone = _enemy_skill_zone(enemy_raw, prefab, bb, duration=duration)
        applies_to = (
            "operators"
            if prefab in _OPERATOR_DEBUFF_PREFABS or prefab in _ZONE_PREFABS
            else "enemy"
        )
        # Hand-authored content keys whose summon target is not in bbStr.
        # 枯朽萃聚使徒's BornBugs spawns 3 枯朽之种 (enemy_1269_nhfly).
        special_summons = {
            "BornBugs": ("enemy_1269_nhfly", 3),
        }
        special_summon = special_summons.get(prefab)
        if summon_key is None and special_summon is not None:
            summon_key = special_summon[0]
        if summon_key is not None and _talent_triggered_summon_prefab(enemy_raw, prefab):
            # 诡核集养者: the prefab-0 row is the talent listener's split
            # action, not an auto skill.  Casting it from the strike loop would
            # spawn a full-HP copy at the first attack.
            continue
        multi_target_prefabs = {
            "aoeAttack",
            "aoeAttack_enthu",
            "CombatAoe",
            "CircleAttack",
            "CircleAttack2",
            "CrossAttack",
            "CrossAttackMark",
            "CrossAttackMarkReborn",
            "KillOthers",
        }
        double_target_prefabs = {"attackTwoTarget", "attackTwoTarget_enthu"}
        aoe_prefabs = {
            "aoeAttack",
            "aoeAttack_enthu",
            "AOEAttack",
            "CombatAoe",
            "CircleAttack",
            "CircleAttack2",
        }
        triple_prefabs = {"TripleAttack"}
        max_targets = int(bb.get("max_target") or 1)
        if prefab in multi_target_prefabs:
            max_targets = max(max_targets, 3)
        if prefab in double_target_prefabs:
            max_targets = max(max_targets, 2)
        batch_max_target = max(0, int(bb.get("batch_max_target") or 0))
        hit_times = int(bb.get("times") or 1)
        if prefab in triple_prefabs:
            hit_times = max(hit_times, 3)
        aoe_radius = 0.0
        aoe_ratio = 1.0
        if prefab in aoe_prefabs or prefab == "KillOthers":
            aoe_radius = max(0.0, float(bb.get("range_radius") or 1.0))
            aoe_ratio = max(0.0, min(1.0, float(bb.get("damage_scale") or 0.5)))
            if prefab == "AOEAttack":
                # 悖谬暴虐兵长: the swing itself is the splash source
                aoe_radius = 1.0
                aoe_ratio = 1.0
        shield_ratio = 0.0
        if prefab == "InvisibleShield":
            shield_ratio = 1.0
        summon_offset_bound = max(0.0, float(bb.get("offset_bound") or 0.0))
        raw_summon_hp_ratio = _ci_value(bb, "summon.hp_ratio")
        summon_hp_ratio = 1.0
        if raw_summon_hp_ratio is not None and 0.0 < raw_summon_hp_ratio <= 1.0:
            summon_hp_ratio = raw_summon_hp_ratio
        stun = float(bb.get("stun") or bb.get("attack@stun") or 0.0)
        freeze = float(bb.get("freeze") or bb.get("attack@freeze") or 0.0)
        sleep = float(bb.get("sleep") or bb.get("attack@sleep") or 0.0)
        fear = float(bb.get("fear") or bb.get("attack@fear") or 0.0)
        slow = float(bb.get("sluggish") or bb.get("attack@sluggish") or 0.0)
        cold = float(bb.get("cold") or bb.get("attack@cold") or 0.0)
        levitate = float(bb.get("levitate") or bb.get("attack@levitate") or 0.0)
        prob = float(bb.get("prob") or bb.get("attack@prob") or 1.0)
        move_speed = float(bb.get("move_speed") or 1.0)
        talent_bb = _numeric_bb((enemy_raw.get("talents") or {}).get("bb"))
        element = _enemy_element(
            enemy_raw,
            ratio_bb={**talent_bb, **bb},
            by_id=ENEMY_ELEMENT_BY_ID,
        )
        initial_sp = max(0, int(raw.get("spCost") or 0)) if prefab == "PollutedRangedAtk" else 0
        result.append(
            SimEnemySkill(
                skill_id=str(raw.get("skillId") or raw.get("prefabKey") or f"enemy-skill-{index}"),
                prefab_key=str(raw.get("prefabKey") or ""),
                name=str(raw.get("name") or raw.get("prefabKey") or ""),
                cooldown=cooldown,
                init_cooldown=max(0.0, float(raw.get("initCooldown") or 0.0)),
                cast_delay=max(0.0, float(bb.get("delay") or 0.0)),
                priority=int(raw.get("priority") or 0),
                sp_cost=max(0, int(raw.get("spCost") or 0)),
                initial_sp=initial_sp,
                duration=duration,
                atk_scale=max(0.0, atk_scale),
                max_targets=max(1, max_targets),
                batch_max_target=batch_max_target,
                hit_times=max(1, hit_times),
                aoe_radius=aoe_radius,
                aoe_ratio=aoe_ratio,
                shield_ratio=shield_ratio,
                stun=max(0.0, stun),
                freeze=max(0.0, freeze),
                sleep=max(0.0, sleep),
                fear=max(0.0, fear),
                slow=max(0.0, slow),
                slow_mult=0.2,
                cold=max(0.0, cold),
                levitate=max(0.0, levitate),
                stun_prob=min(1.0, max(0.0, prob)),
                damage=max(0.0, float(bb.get("damage") or 0.0)),
                atk_pct=float(bb.get("atk") or 0.0),
                def_pct=float(bb.get("def") or 0.0),
                max_hp_pct=float(bb.get("max_hp") or 0.0),
                attack_speed=float(bb.get("attack_speed") or 0.0),
                move_speed=max(0.01, move_speed),
                damage_resistance=min(1.0, max(0.0, float(bb.get("damage_resistance") or 0.0))),
                # FearCage's ``hp_ratio`` is a cage/bleed parameter, not a heal.
                heal_ratio=(
                    0.0 if prefab == "FearCage" else max(0.0, float(bb.get("hp_ratio") or 0.0))
                ),
                summon_key=summon_key,
                summon_count=(
                    special_summon[1]
                    if special_summon is not None and summon_key == special_summon[0]
                    else max(1, int(bb.get("count") or bb.get("cnt") or 1))
                ),
                summon_hp_ratio=summon_hp_ratio,
                summon_offset_bound=summon_offset_bound,
                summon_branch=branch_id,
                element=element,
                zone=zone,
                applies_to=applies_to,
                bb=bb,
            )
        )
    return result


def enemy_death_effects(
    enemy_raw: dict[str, Any],
    *,
    attack: float = 0.0,
) -> tuple[
    SimEnemyDeathExplosion | None,
    SimEnemyDeathZone | None,
    list[SimEnemyDeathSpawn],
]:
    """Read ``DeadSpawn.*`` / ``DeadBoom.*`` talent keys.

    ``DeadSpawn`` is the death-spawn archetype (the refactor's ``kitDeathSpawn``);
    ``DeadBoom`` is 沸泉's death blast.  Its radius-1.25 arts blast and the
    ``DeadBoom.attack_speed`` / ``DeadBoom.duration`` ASPD debuff are executed
    by the deterministic blast loop.  ``DeadBoom.interval`` is the period of
    the extra ASPD-cut layer carried by ``DeadBoom.attack_speed_add`` (PRTS:
    "攻击速度-40，且固定每3秒额外-0"，"可叠加，每层持续时间和效果独立计算").
    The loop has a single ASPD-debuff slot, so the tick's addend is folded
    once into the initial layer instead of being scheduled; per-layer
    lifetimes and stacking from repeated blasts are not modeled.  Every
    shipped record sets the addend to 0, so the folded tick has no numeric
    effect, which keeps ``DeadBoom.interval`` partial.
    Death-spawn namespaces are matched case-insensitively: the data uses both
    ``deathrattle.*`` and ``DeathRattle.enemy_key`` for the same mechanic.
    """

    talents = enemy_raw.get("talents") or {}
    if not isinstance(talents, dict):
        return None, None, []
    bb = _numeric_bb(talents.get("bb"))
    strings = talents.get("bbStr") or {}
    if not isinstance(strings, dict):
        strings = {}
    spawns: list[SimEnemyDeathSpawn] = []

    def add_spawn(
        prefixes: str | tuple[str, ...],
        default_count: int = 1,
        default_delay: float = 0.0,
    ) -> None:
        names = (prefixes,) if isinstance(prefixes, str) else prefixes
        key = None
        matched_prefix = ""
        for prefix in names:
            for name, value in strings.items():
                if str(name).lower() == f"{prefix}.enemy_key".lower() and isinstance(value, str):
                    key = value
                    matched_prefix = str(name).rsplit(".", 1)[0]
                    break
            if key:
                break
        if not key:
            return
        count = int(
            _ci_number(bb, f"{matched_prefix}.cnt", default_count)
            + _ci_number(bb, f"{matched_prefix}.cnt_add", 0.0)
        )
        delay = max(0.0, _ci_number(bb, f"{matched_prefix}.delay", default_delay))
        offset_bound = max(0.0, _ci_number(bb, f"{matched_prefix}.offset_bound", 0.0))
        if count > 0:
            spawns.append(
                SimEnemyDeathSpawn(
                    key=key,
                    count=max(1, min(10, count)),
                    delay=delay,
                    offset_bound=offset_bound,
                )
            )

    add_spawn("DeadSpawn", default_delay=0.0)
    # Sarkaz child soldiers and mechanics replace themselves on death.
    add_spawn(("deathrattle", "DeathRattle"), default_count=1, default_delay=1.0)
    add_spawn(("Attack", "attack"), default_count=1, default_delay=1.0)
    # ``Summon`` death replacement (blood amber, bone defender): the data
    # always carries an explicit ``Summon.cnt``, so an absent count means no
    # spawn rather than the generic one-child default.
    add_spawn(("Summon", "summon"), default_count=0, default_delay=0.0)
    explosion = None
    death_zone = None
    if any(key.startswith("PollutedDie.") for key in bb):
        death_zone = SimEnemyDeathZone(
            radius=max(0.0, float(bb.get("PollutedDie.projectile_range") or 1.0)),
            duration=max(0.0, float(bb.get("PollutedDie.projectile_life_time") or 0.0)),
            damage_low=max(0.0, float(bb.get("PollutedDie.polluted_damage_low") or 0.0)),
            damage_high=max(0.0, float(bb.get("PollutedDie.polluted_damage_high") or 0.0)),
        )
    if "DeadBoom.attack_speed" in bb or "DeadBoom.duration" in bb:
        attack_speed = float(bb.get("DeadBoom.attack_speed", 0.0))
        tick_interval = max(0.0, float(bb.get("DeadBoom.interval") or 0.0))
        # ``DeadBoom.attack_speed_add`` is the magnitude of the extra layer
        # applied every ``tick_interval`` seconds.  The deterministic blast
        # loop owns one ASPD-debuff slot and has no periodic scheduler, so the
        # addend is folded once into the initial cut; without a tick period it
        # has no carrier and is ignored.  The addend is 0 in every shipped
        # record, so current data takes neither branch observably.
        tick_add = float(bb.get("DeadBoom.attack_speed_add", 0.0)) if tick_interval > 0 else 0.0
        explosion = SimEnemyDeathExplosion(
            radius=1.25,
            damage=max(0.0, attack),
            damage_type="arts",
            attack_speed_debuff=max(0.0, -(attack_speed + tick_add)),
            debuff_duration=max(0.0, float(bb.get("DeadBoom.duration") or 0.0)),
        )
    elif "boom.atk_scale" in bb:
        # Generic death explosion.  卷心籽 (enemy_10065_ftzlc) only explodes
        # when an ignite state is present; that state is not modeled, so the
        # explosion stays the generic physical approximation and must not be
        # special-cased to arts without the ignite trigger.
        explosion = SimEnemyDeathExplosion(
            radius=1.25,
            damage=max(0.0, attack * float(bb.get("boom.atk_scale") or 0.0)),
            damage_type="phys",
            # 冰原卫法者 / 冰爆源石虫: the blast applies 寒冷/冻结 to every
            # operator it hits; these ride the existing death-explosion path.
            cold=max(0.0, float(bb.get("boom.cold") or 0.0)),
            freeze=max(0.0, float(bb.get("boom.freeze") or 0.0)),
        )
    elif "Boom.heal_scale" in bb:
        explosion = SimEnemyDeathExplosion(
            radius=max(0.0, float(bb.get("Boom.projectile_range") or 1.2)),
            heal=max(0.0, attack * float(bb.get("Boom.heal_scale") or 0.0)),
            damage_type="phys",
        )
    return explosion, death_zone, spawns


def enemy_catalog_keys(enemy_raw: dict[str, Any]) -> set[str]:
    """Enemy ids this record can create (``summons`` plus blackboard keys)."""

    keys: set[str] = set()
    summons = enemy_raw.get("summons")
    if isinstance(summons, list):
        keys.update(str(key) for key in summons if isinstance(key, str) and key)
    talents = enemy_raw.get("talents") or {}
    strings = talents.get("bbStr") if isinstance(talents, dict) else None
    if isinstance(strings, dict):
        for name, value in strings.items():
            lowered = str(name).lower()
            if (
                isinstance(value, str)
                and value
                and (lowered.endswith("enemy_key") or lowered.endswith("summon_enemy_key"))
            ):
                keys.add(value)
    for skill in enemy_raw.get("skills") or []:
        if not isinstance(skill, dict):
            continue
        raw_strings = skill.get("bbStr")
        if not isinstance(raw_strings, dict):
            continue
        for name, value in raw_strings.items():
            lowered = str(name).lower()
            if (
                isinstance(value, str)
                and value
                and (lowered.endswith("enemy_key") or lowered.endswith("summon_enemy_key"))
            ):
                keys.add(value)
    return keys


KJERAG_GIANT_KEY = "enemy_9024_acsgnt"
SARGON_TILE_PREFIX = "act3autochess_bond_eff_sargon_power[tile_buff]"


def sargon_bond_spec(
    bond_raw: dict[str, Any],
    *,
    member_ids: list[str],
    layers: float,
    count: int,
) -> SimSargonBond | None:
    """萨尔贡 upper-tier sand tile parameters from the bond blackboard."""

    bb = _numeric_bb(bond_raw.get("bb"))
    power = int(bb.get("power_bond_char_cnt") or 0)
    if power <= 0 or count < power:
        return None

    def value(section: str, name: str) -> float:
        return float(bb.get(f"{SARGON_TILE_PREFIX}[{section}].{name}", 0.0))

    spec = SimSargonBond(
        member_ids=[member for member in member_ids if member],
        layers=max(0.0, float(layers)),
        slow_base=value("slow", "slow_base"),
        slow_per_stack=value("slow", "slow_per_stack"),
        slow_max=value("slow", "slow_max"),
        magic_interval=value("mag_damage", "interval"),
        magic_base=value("mag_damage", "magic_damage_base"),
        magic_per_stack=value("mag_damage", "magic_damage_per_stack"),
        magic_max=value("mag_damage", "magic_damage_max"),
        bind_duration=value("mag_damage", "unmovable_duration"),
        magic2_base=value("mag_damage_2", "magic_damage_base"),
        magic2_per_stack=value("mag_damage_2", "magic_damage_per_stack"),
        magic2_max=value("mag_damage_2", "magic_damage_max"),
    )
    if not (
        spec.slow_base
        or spec.slow_per_stack
        or spec.magic_base
        or spec.magic_per_stack
        or spec.magic2_base
        or spec.magic2_per_stack
    ):
        return None
    return spec


def kjerag_giant_spawn(
    enemies_data: dict[str, Any],
    *,
    layers: float,
) -> SimTokenSpawn | None:
    """谢拉格 upper-tier giant: allied token scaled by Kjerag layers.

    The record also owns ``SwitchMode.interval`` (5 s without an attack in
    覆雪坐定 wakes it into 覆雪苏醒; an enemy inside ``Switch2Snowy.range_radius``
    sits it again).  The token model here has one ranged form, so the sit/awake
    timer and the splash-radii swap stay unmodelled (coverage partial).
    """

    raw = enemies_data.get(KJERAG_GIANT_KEY)
    if not isinstance(raw, dict):
        return None
    stats = raw.get("stats") or {}
    talents = raw.get("talents") or {}
    bb = _numeric_bb(talents.get("bb"))
    step = float(bb.get("BondBuff.stackStep", 0.0))
    steps = int(layers // step) if step > 0 else 0
    atk_mul = (
        1.0
        + float(bb.get("BondBuff.base_atk", 0.0))
        + float(bb.get("BondBuff.attack_per_stack", 0.0)) * steps
    )
    hp_mul = (
        1.0
        + float(bb.get("BondBuff.base_max_hp", 0.0))
        + float(bb.get("BondBuff.max_hp_per_stack", 0.0)) * steps
    )
    return SimTokenSpawn(
        token_id="bond_kjerag_giant",
        name=str(raw.get("name") or "谢拉格巨像"),
        trigger="battle_start",
        spawn_mode="adjacent",
        hp=max(1.0, float(stats.get("maxHp") or 1.0) * hp_mul),
        atk=max(0.0, float(stats.get("atk") or 0.0) * atk_mul),
        defense=max(0.0, float(stats.get("def") or 0.0)),
        res=max(0.0, min(100.0, float(stats.get("res") or 0.0))),
        block=max(0, int(bb.get("BlockEnemy.block_cnt", stats.get("blockCnt") or 0))),
        attack_interval=max(0.1, float(stats.get("bat") or 1.5)),
        range_offsets=[(0, 0), (0, 1), (0, -1), (1, 0), (-1, 0)],
        can_hit_fly=False,
        damage_type=str(stats.get("dmgType") or "phys"),
        remove_with_owner=False,
    )


def ursus_bond_spec(
    bond_raw: dict[str, Any],
    *,
    member_ids: list[str],
    layers: float,
    count: int,
) -> SimUrsusBond | None:
    """乌萨斯 temp-layer values from the bond blackboard."""

    bb = _numeric_bb(bond_raw.get("bb"))
    temp = int(bb.get("temp_bond_stack_cnt") or 0)
    power_temp = int(bb.get("temp_bond_stack_cnt[power]") or 0)
    if temp <= 0 and power_temp <= 0:
        return None
    power = int(bb.get("power_bond_char_cnt") or 0)
    return SimUrsusBond(
        member_ids=[member for member in member_ids if member],
        layers=max(0.0, float(layers)),
        atk_base=float(bb.get("atk_base") or 0.0),
        hp_base=float(bb.get("hp_base") or 0.0),
        atk_per_stack=float(bb.get("atk_per_stack") or 0.0),
        hp_per_stack=float(bb.get("hp_per_stack") or 0.0),
        temp_layers=max(0, temp),
        power_temp_layers=max(0, power_temp),
        power=power > 0 and count >= power,
    )


def doc_bond_spec(
    bond_raw: dict[str, Any],
    *,
    member_ids: list[str],
    layers: float,
    count: int,
) -> SimDocBond | None:
    """医护 bond values from the bond blackboard."""

    bb = _numeric_bb(bond_raw.get("bb"))
    heal = float(bb.get("heal_base") or 0.0) + float(bb.get("heal_per_stack") or 0.0) * layers
    ep = float(bb.get("ep_heal_base") or 0.0) + float(bb.get("ep_heal_per_stack") or 0.0) * layers
    if heal <= 0 and ep <= 0:
        return None
    power = int(bb.get("power_bond_char_cnt") or 0)
    return SimDocBond(
        member_ids=[member for member in member_ids if member],
        layers=max(0.0, float(layers)),
        heal_base=float(bb.get("heal_base") or 0.0),
        heal_per_stack=float(bb.get("heal_per_stack") or 0.0),
        ep_heal_base=float(bb.get("ep_heal_base") or 0.0),
        ep_heal_per_stack=float(bb.get("ep_heal_per_stack") or 0.0),
        res_base=float(bb.get("damage_res_base") or 0.0),
        res_per_stack=float(bb.get("damage_res_per_stack") or 0.0),
        power=power > 0 and count >= power,
    )


def band_effects(band_raw: dict[str, Any]) -> list[SimEffect]:
    """Extract only combat-stat buffs from a strategy (band) record."""

    effects: list[SimEffect] = []
    for index, buff in enumerate(band_raw.get("buffs") or []):
        if not isinstance(buff, dict):
            continue
        bb = _numeric_bb(buff.get("bb"))
        if not bb:
            continue
        effects.append(
            SimEffect(
                source_id=f"band:{index}",
                name=str(band_raw.get("name") or band_raw.get("bandId") or ""),
                desc=str(band_raw.get("desc") or ""),
                kind="band",
                bb=bb,
            )
        )
    return effects
