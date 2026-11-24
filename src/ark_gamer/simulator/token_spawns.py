"""Token/summon spawn rules for operator skills.

Only the rules that can be expressed by the current deterministic engine are
registered here: a token is a friendly unit with HP/ATK/DEF/RES, block count,
range, attack interval and a lifetime.  Tokens spawned at the caster, adjacent
free tiles, the caster's range or the attacked target are supported.

Placeable summon decks (夜莺's phantoms, 白铁 platforms, ...) still need a
pre-battle placement UI and are not part of this table yet.
"""

from __future__ import annotations

from typing import Any

from .scenario import SimTokenSpawn

# charId -> skillId -> spawn rule (without token stats)
TOKEN_RULES: dict[str, dict[str, dict[str, Any]]] = {
    "char_4046_ebnhlz": {
        # 黑键 S2: one shadow per stored energy +1, detonating near enemies.
        "skchr_ebnhlz_2": {
            "token_id": "token_10024_ebnhlz_rcube",
            "trigger": "skill_start",
            "duration": 30.0,
            "spawn_mode": "range",
            "count_from_energy": True,
            "no_attack": True,
            "trap_radius": 0.7,
            "trap_explode_radius": 1.5,
            "trap_damage_scale": 1.7,
        }
    },
    "char_2015_dusk": {
        # 夕 S3: each attack summons/refreshes 小自在 at the target tile.
        "skchr_dusk_3": {
            "token_id": "token_10015_dusk_drgn",
            "trigger": "attack",
            "duration": 25.0,
            "spawn_mode": "target",
        }
    },
    "char_4016_kazema": {
        # 风丸 S2: summon the paper substitute next to her.
        "skchr_kazema_2": {
            "token_id": "token_10022_kazema_shadow",
            "trigger": "skill_start",
            "duration": 20.0,
            "spawn_mode": "adjacent",
        }
    },
    "char_1014_nearl2": {
        # 耀骑士临光 S3: 耀阳 in an adjacent deployable ground tile.
        "skchr_nearl2_3": {
            "token_id": "token_10019_nearl2_sword",
            "trigger": "skill_start",
            "duration": 25.0,
            "spawn_mode": "adjacent",
            "on_deploy_damage": 0.9,
            "on_deploy_stun": 3.0,
            "on_deploy_radius": 1.5,
        }
    },
    "char_391_rosmon": {
        # 迷迭香 S3: two tactical equipment pieces in her range.
        "skchr_rosmon_3": {
            "token_id": "token_10012_rosmon_shield",
            "trigger": "skill_start",
            "count": 2,
            "duration": 26.0,
            "spawn_mode": "range",
            "on_deploy_stun": 2.0,
            "on_deploy_radius": 1.5,
            "def_debuff_flat": -160.0,
            "def_debuff_duration": 26.0,
        }
    },
    "char_484_robrta": {
        # 罗比菈塔 S2: at skill end she receives a styling machine.
        "skchr_robrta_2": {
            "token_id": "token_10018_robrta_mach",
            "trigger": "skill_end",
            "duration": 999.0,
            "spawn_mode": "adjacent",
        }
    },
}


# Complex token roles that need engine-side life-cycle behaviour.
TOKEN_ROLES: dict[str, dict[str, Any]] = {
    "token_10028_vigil_wolf": {
        "token_role": "wolf_pack",
        "stack_max": 3,
        "stack_interval": 25.0,
        "stack_block": 1,
        "fatal_stack_loss": True,
        "block": 1,
    },
    "token_10030_mlyss_wtrman": {
        "token_role": "water_copy",
        "copy_owner_stats": True,
        "copy_stat_scale": 0.9,
    },
    "token_10037_mitm_trshrb": {
        "token_role": "cart",
        "block": 1,
        "death_spawn": True,
        "death_spawn_count": 4,
    },
    "token_10050_monstr_prosts": {
        "token_role": "reconstruction",
    },
    "token_10017_skadi2_dedant": {
        "token_role": "countdown",
        "untargetable": True,
        "duration": 25.0,
    },
    "token_10066_closur_ourbase": {
        "token_role": "device",
        "no_attack": True,
    },
    "token_10018_robrta_mach": {
        "token_role": "device",
        "no_attack": True,
    },
    "token_10027_ironmn_pile1": {
        "token_role": "device",
        "no_attack": True,
    },
    "token_10027_ironmn_pile2": {
        "token_role": "device",
        "no_attack": True,
    },
    "token_10029_slent2_protrb": {
        "token_role": "device",
        "no_attack": True,
    },
    "token_10032_jesca2_jckshd": {
        "token_role": "device",
        "no_attack": True,
    },
    "token_10039_ulpia_block": {
        "token_role": "device",
        "no_attack": True,
    },
    "token_10041_cathy_catsld": {
        "token_role": "device",
        "no_attack": True,
    },
}


# Tokens that the mode exposes in the operator ready area even though
# tokens.json marks them non-placeable.  W's 惊吓盒子 is the same
# deploy-from-ready-area summon as Weedy's water cannon in this mode.
READY_TOKEN_OVERRIDES: dict[str, dict[str, dict[str, Any]]] = {
    "char_113_cqbw": {
        "token_10008_cqbw_box": {
            "duration": 120.0,
            "no_attack": True,
            "trap_radius": 0.7,
            "trap_explode_radius": 1.5,
            "trap_damage_scale": 2.2,
            "trap_stun": 1.6,
        }
    }
}


def _skill_fields(raw: dict[str, Any]) -> dict[str, float | int]:
    skill = raw.get("skill") or {}
    bb = skill.get("bb") if isinstance(skill, dict) else {}
    if not isinstance(bb, dict):
        bb = {}
    return {
        "skill_atk_scale": float(bb.get("atk_scale") or 1.0),
        "skill_stun": float(bb.get("stun") or 0.0),
        "skill_max_targets": max(
            1,
            int(bb.get("attack@max_target") or bb.get("max_target") or 1),
        ),
    }


def _token_talent_fields(raw: dict[str, Any]) -> dict[str, float]:
    result: dict[str, float] = {}
    variants = raw.get("variants") or {}
    if not isinstance(variants, dict):
        return result
    for variant in variants.values():
        if not isinstance(variant, dict):
            continue
        for talent in variant.get("talents") or []:
            if not isinstance(talent, dict):
                continue
            bb = talent.get("bb") or {}
            desc = str(talent.get("desc") or "")
            if not isinstance(bb, dict):
                continue
            prob = bb.get("prob")
            if isinstance(prob, (int, float)) and "闪避" in desc:
                result["dodge"] = float(prob)
            for key in ("steal_atk", "steal_atk_max", "steal_def", "steal_def_max"):
                value = bb.get(key)
                if isinstance(value, (int, float)):
                    result[key] = float(value)
            split_every = bb.get("mlyss_wtrman_t_2[range].max_stack_cnt")
            if isinstance(split_every, (int, float)):
                result["split_every"] = float(split_every)
                interval = bb.get("interval")
                if isinstance(interval, (int, float)):
                    result["split_duration"] = float(interval)
            drain = bb.get("hp_ratio")
            if isinstance(drain, (int, float)) and "流失" in desc:
                result["hp_drain_ratio"] = float(drain)
            shield = bb.get("max_shield_ratio")
            if not isinstance(shield, (int, float)):
                shield = bb.get("hp_ratio")
            if (
                isinstance(shield, (int, float))
                and "屏障" in desc
                and ("部署时获得" in desc or "自身" in desc)
            ):
                result["shield_ratio"] = max(result.get("shield_ratio", 0.0), float(shield))
            duration = bb.get("skill@duration") or bb.get("duration")
            if isinstance(duration, (int, float)) and duration > 0:
                result["duration"] = max(result.get("duration", 0.0), float(duration))
            if "友方" in desc or "单位" in desc:
                atk = bb.get("atk")
                if isinstance(atk, (int, float)) and "攻击力" in desc:
                    result["aura_atk_pct"] = float(atk)
                defense = bb.get("def")
                if isinstance(defense, (int, float)) and "防御力" in desc:
                    result["aura_def_pct"] = float(defense)
                shield = bb.get("max_shield_ratio")
                if isinstance(shield, (int, float)) and "屏障" in desc:
                    result["ally_shield_ratio"] = float(shield)
                dr = bb.get("damage_resistance_base") or bb.get("damage_resistance")
                if isinstance(dr, (int, float)) and ("庇护" in desc or "减少" in desc):
                    result["aura_damage_reduction"] = float(dr)
                interval = bb.get("default.interval") or bb.get("s2.interval") or bb.get("interval")
                if isinstance(interval, (int, float)) and interval > 0 and "技力" in desc:
                    result["aura_sp_recovery"] = 1.0 / float(interval)
    return result


def _wreck_spawn(raw: dict[str, Any], token_id: str) -> SimTokenSpawn:
    stats = raw.get("stats") or {}
    return SimTokenSpawn(
        token_id=f"{token_id}_wreck",
        name="残骸",
        trigger="death_spawn",
        hp=max(1.0, float(stats.get("maxHp") or 1) * 0.5),
        atk=0.0,
        defense=0.0,
        res=float(stats.get("res") or 0),
        block=1,
        attack_interval=float(stats.get("bat") or 1.0),
        range_offsets=[(0, 0)],
        damage_type="phys",
        placeable=False,
        remove_with_owner=True,
        duration=17.0,
        no_attack=True,
        token_role="wreck",
    )


def _death_spawn_list(
    raw: dict[str, Any],
    token_id: str,
    role: dict[str, Any],
) -> list[SimTokenSpawn]:
    if not role.get("death_spawn"):
        return []
    return [
        _wreck_spawn(raw, token_id) for _ in range(max(1, int(role.get("death_spawn_count") or 1)))
    ]


def build_token_spawns(
    tokens_data: dict[str, Any],
    char_id: str,
    skill_id: str,
) -> list[SimTokenSpawn]:
    """Build token spawn descriptors for the selected operator skill."""

    rule = TOKEN_RULES.get(char_id, {}).get(skill_id)
    if not rule:
        return []
    token_id = str(rule["token_id"])
    raw = tokens_data.get(token_id)
    if not isinstance(raw, dict):
        return []
    stats = raw.get("stats") or {}
    range_grid = raw.get("rangeGrid") or [[0, 0]]
    skill_fields = _skill_fields(raw)
    talent_fields = _token_talent_fields(raw)
    role = TOKEN_ROLES.get(token_id, {})
    return [
        SimTokenSpawn(
            token_id=token_id,
            name=str(raw.get("name") or token_id),
            trigger=str(rule.get("trigger") or "skill_start"),
            skill_id=skill_id,
            deploy_cost=float(stats.get("cost") or 0),
            count=int(rule.get("count") or 1),
            duration=float(
                role.get("duration") or rule.get("duration") or talent_fields.get("duration") or 0.0
            ),
            spawn_mode=str(rule.get("spawn_mode") or "adjacent"),
            hp=float(stats.get("maxHp") or 1),
            atk=float(stats.get("atk") or 0),
            defense=float(stats.get("def") or 0),
            res=float(stats.get("res") or 0),
            block=int(role.get("block") or stats.get("blockCnt") or 0),
            attack_interval=float(stats.get("bat") or 1.0),
            range_offsets=[
                (int(point[0]), int(point[1]))
                for point in range_grid
                if isinstance(point, (list, tuple)) and len(point) >= 2
            ],
            can_hit_fly=bool(raw.get("canHitFly")),
            damage_type=str(raw.get("dmgType") or "phys"),
            deploy_limit=int(raw.get("deployLimit") or 0),
            placeable=bool(raw.get("placeable")),
            owner_range=bool(raw.get("ownerRange")),
            remove_with_owner=True,
            skill_atk_scale=float(skill_fields["skill_atk_scale"]),
            skill_stun=float(skill_fields["skill_stun"]),
            skill_max_targets=int(skill_fields["skill_max_targets"]),
            on_deploy_damage=float(rule.get("on_deploy_damage") or 0.0),
            on_deploy_stun=float(rule.get("on_deploy_stun") or 0.0),
            on_deploy_radius=float(rule.get("on_deploy_radius") or 0.0),
            def_debuff_flat=float(rule.get("def_debuff_flat") or 0.0),
            def_debuff_duration=float(rule.get("def_debuff_duration") or 0.0),
            dodge=float(talent_fields.get("dodge") or 0.0),
            taunt=max(0, int((raw.get("stats") or {}).get("tauntLevel") or 0)),
            hp_drain_ratio=float(talent_fields.get("hp_drain_ratio") or 0.0),
            shield_ratio=float(talent_fields.get("shield_ratio") or 0.0),
            shield_duration=float(talent_fields.get("duration") or 0.0),
            respawn_time=float((raw.get("stats") or {}).get("respawnTime") or 0.0),
            auto_respawn=False,
            no_attack=bool(rule.get("no_attack")),
            trap_radius=float(rule.get("trap_radius") or 0.0),
            trap_explode_radius=float(rule.get("trap_explode_radius") or 0.0),
            trap_damage_scale=float(rule.get("trap_damage_scale") or 0.0),
            trap_stun=float(rule.get("trap_stun") or 0.0),
            count_from_energy=bool(rule.get("count_from_energy")),
            aura_atk_pct=float(talent_fields.get("aura_atk_pct") or 0.0),
            aura_def_pct=float(talent_fields.get("aura_def_pct") or 0.0),
            aura_damage_reduction=float(talent_fields.get("aura_damage_reduction") or 0.0),
            aura_sp_recovery=float(talent_fields.get("aura_sp_recovery") or 0.0),
            ally_shield_ratio=float(talent_fields.get("ally_shield_ratio") or 0.0),
            token_role=str(role.get("token_role") or ""),
            copy_owner_stats=bool(role.get("copy_owner_stats")),
            copy_stat_scale=float(role.get("copy_stat_scale") or 1.0),
            split_every=int(talent_fields.get("split_every") or role.get("split_every") or 0),
            split_duration=float(
                talent_fields.get("split_duration") or role.get("split_duration") or 0.0
            ),
            steal_atk=float(talent_fields.get("steal_atk") or role.get("steal_atk") or 0.0),
            steal_atk_max=float(
                talent_fields.get("steal_atk_max") or role.get("steal_atk_max") or 0.0
            ),
            steal_def=float(talent_fields.get("steal_def") or role.get("steal_def") or 0.0),
            steal_def_max=float(
                talent_fields.get("steal_def_max") or role.get("steal_def_max") or 0.0
            ),
            stack_max=int(role.get("stack_max") or 1),
            stack_interval=float(role.get("stack_interval") or 0.0),
            stack_block=int(role.get("stack_block") or 0),
            fatal_stack_loss=bool(role.get("fatal_stack_loss")),
            untargetable=bool(role.get("untargetable")),
            no_heal=bool(role.get("no_heal")),
            death_spawns=_death_spawn_list(raw, token_id, role),
        )
    ]


def build_start_tokens(
    tokens_data: dict[str, Any],
    chess_record: dict[str, Any],
) -> list[SimTokenSpawn]:
    """Pre-deployed placeable summons for one operator record.

    The real mode lets the player place these tokens before combat.  The
    deterministic core has no deployment UI, so the first version places them
    next to the owner (or in the owner range) when the battle starts.
    """

    result: list[SimTokenSpawn] = []
    char_id = str(chess_record.get("charId") or "")
    overrides = READY_TOKEN_OVERRIDES.get(char_id, {})
    for token_id in chess_record.get("tokens") or []:
        if not isinstance(token_id, str):
            continue
        raw = tokens_data.get(token_id)
        override = overrides.get(token_id) or {}
        if not isinstance(raw, dict) or (not raw.get("placeable") and not override):
            continue
        stats = raw.get("stats") or {}
        range_grid = raw.get("rangeGrid") or [[0, 0]]
        skill_fields = _skill_fields(raw)
        talent_fields = _token_talent_fields(raw)
        role = TOKEN_ROLES.get(token_id, {})
        variant = next(
            (value for value in (raw.get("variants") or {}).values() if isinstance(value, dict)),
            {},
        )
        trait_bb = ((variant.get("trait") or {}).get("bb") or {}) if variant else {}
        damage_per_second = float(trait_bb.get("damage_per_second") or 0.0)
        max_hp = float(stats.get("maxHp") or 1)
        hp_drain_ratio = damage_per_second / max_hp if damage_per_second > 0 else 0.0
        count = raw.get("count")
        count_value = int(count) if isinstance(count, (int, float)) and count > 0 else 1
        result.append(
            SimTokenSpawn(
                token_id=token_id,
                name=str(raw.get("name") or token_id),
                trigger="battle_start",
                skill_id="",
                deploy_cost=float(stats.get("cost") or 0),
                count=count_value,
                duration=float(
                    role.get("duration")
                    or override.get("duration")
                    or talent_fields.get("duration")
                    or 0.0
                ),
                spawn_mode="range" if raw.get("ownerRange") else "adjacent",
                hp=float(stats.get("maxHp") or 1),
                atk=float(stats.get("atk") or 0),
                defense=float(stats.get("def") or 0),
                res=float(stats.get("res") or 0),
                block=int(role.get("block") or stats.get("blockCnt") or 0),
                attack_interval=float(stats.get("bat") or 1.0),
                range_offsets=[
                    (int(point[0]), int(point[1]))
                    for point in range_grid
                    if isinstance(point, (list, tuple)) and len(point) >= 2
                ],
                can_hit_fly=bool(raw.get("canHitFly")),
                damage_type=str(raw.get("dmgType") or "phys"),
                deploy_limit=int(raw.get("deployLimit") or 0),
                placeable=True,
                owner_range=bool(raw.get("ownerRange")),
                remove_with_owner=True,
                skill_atk_scale=float(skill_fields["skill_atk_scale"]),
                skill_stun=float(skill_fields["skill_stun"]),
                skill_max_targets=int(skill_fields["skill_max_targets"]),
                dodge=float(talent_fields.get("dodge") or 0.0),
                taunt=max(0, int(stats.get("tauntLevel") or 0)),
                hp_drain_ratio=float(hp_drain_ratio or talent_fields.get("hp_drain_ratio") or 0.0),
                shield_ratio=float(talent_fields.get("shield_ratio") or 0.0),
                shield_duration=float(talent_fields.get("duration") or 0.0),
                respawn_time=float(stats.get("respawnTime") or 0.0),
                auto_respawn=True,
                no_attack=bool(override.get("no_attack") or role.get("no_attack")),
                trap_radius=float(override.get("trap_radius") or 0.0),
                trap_explode_radius=float(override.get("trap_explode_radius") or 0.0),
                trap_damage_scale=float(override.get("trap_damage_scale") or 0.0),
                trap_stun=float(override.get("trap_stun") or 0.0),
                aura_atk_pct=float(talent_fields.get("aura_atk_pct") or 0.0),
                aura_def_pct=float(talent_fields.get("aura_def_pct") or 0.0),
                aura_damage_reduction=float(talent_fields.get("aura_damage_reduction") or 0.0),
                aura_sp_recovery=float(talent_fields.get("aura_sp_recovery") or 0.0),
                ally_shield_ratio=float(talent_fields.get("ally_shield_ratio") or 0.0),
                token_role=str(role.get("token_role") or ""),
                copy_owner_stats=bool(role.get("copy_owner_stats")),
                copy_stat_scale=float(role.get("copy_stat_scale") or 1.0),
                stack_max=int(role.get("stack_max") or 1),
                stack_interval=float(role.get("stack_interval") or 0.0),
                stack_block=int(role.get("stack_block") or 0),
                fatal_stack_loss=bool(role.get("fatal_stack_loss")),
                untargetable=bool(role.get("untargetable")),
                no_heal=bool(role.get("no_heal") or "healFree" in (raw.get("abnormal") or [])),
                death_spawns=_death_spawn_list(raw, token_id, role),
            )
        )
    return result
