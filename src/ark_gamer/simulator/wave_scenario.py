"""Build multi-operator, multi-route scenarios from real wave data."""

from __future__ import annotations

import copy
import re
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from ..data.stronghold_data import StrongholdData, load_stronghold_data
from ..data.versions import resolve_mode_id
from ..errors import DataValidationError
from ..schemas.common import GridPosition
from .battle_grid import BattleGrid
from .effects import (
    bond_effect,
    bond_global_effects,
    doc_bond_spec,
    enemy_attack_timing,
    enemy_aura_effect,
    enemy_catalog_keys,
    enemy_charge_effect,
    enemy_conditional_stats,
    enemy_confinement_effect,
    enemy_death_effects,
    enemy_enhance_effect,
    enemy_mode_effect,
    enemy_normal_attack_profile,
    enemy_normal_element,
    enemy_normal_target_caps,
    enemy_passive_effect,
    enemy_projectile_boom_effect,
    enemy_rebirth_effect,
    enemy_revive_effect,
    enemy_shield_effects,
    enemy_skills,
    enemy_stack_effect,
    enemy_stone_effect,
    enemy_talent_effects,
    enemy_trait_effect,
    enemy_triggerrage_effect,
    kjerag_giant_spawn,
    operator_cost_modifiers,
    sargon_bond_spec,
    select_skill,
    talent_effects,
    ursus_bond_spec,
)
from .enemy_generator import Bounty, build_generated_wave, setup_match_waves
from .professions import profile_for_traits
from .scenario import (
    SimDevice,
    SimEnemy,
    SimEnemySkill,
    SimOperator,
    SimScenario,
    SimTokenPlacement,
)
from .token_spawns import build_start_tokens, build_token_spawns


def _orthogonal_path(points: tuple[tuple[int, int], ...]) -> list[GridPosition]:
    """Fill diagonal official steps orthogonally (SimEnemy requires 4-dir)."""

    path: list[GridPosition] = []
    for index in range(len(points) - 1):
        row, col = points[index]
        next_row, next_col = points[index + 1]
        if not path:
            path.append(GridPosition(row=row, col=col))
        while row != next_row:
            row += 1 if next_row > row else -1
            path.append(GridPosition(row=row, col=col))
        while col != next_col:
            col += 1 if next_col > col else -1
            path.append(GridPosition(row=row, col=col))
    if not path and points:
        path.append(GridPosition(row=points[0][0], col=points[0][1]))
    return path


def _expand_route(route: dict, grid: BattleGrid | None = None) -> list[GridPosition]:
    start = route.get("start")
    end = route.get("end")
    if not isinstance(start, list) or not isinstance(end, list):
        raise DataValidationError("wave route needs start/end")
    start_point = (int(start[0]), int(start[1]))
    end_point = (int(end[0]), int(end[1]))
    fly = str(route.get("motion") or "").upper() == "FLY"
    if grid is not None and not route.get("checkpoints") and not fly:
        try:
            grid_points = grid.path_for_route(start_point, end_point, fly=False)
            return _orthogonal_path(grid_points)
        except DataValidationError:
            pass
    raw_points = [start, *(route.get("checkpoints") or []), end]
    path: list[GridPosition] = []
    for index in range(len(raw_points) - 1):
        row, col = int(raw_points[index][0]), int(raw_points[index][1])
        next_row, next_col = int(raw_points[index + 1][0]), int(raw_points[index + 1][1])
        if not path:
            path.append(GridPosition(row=row, col=col))
        while row != next_row:
            row += 1 if next_row > row else -1
            path.append(GridPosition(row=row, col=col))
        while col != next_col:
            col += 1 if next_col > col else -1
            path.append(GridPosition(row=row, col=col))
    if len(path) < 2:
        # Stationary boss/token routes (start == end) are valid level data;
        # their spawns are not lane enemies and are skipped by the caller.
        return []
    return path


def _immunity_names(record: dict, stats: dict) -> set[str]:
    names: set[str] = set()
    for source in (
        record.get("otherImmunities"),
        stats.get("otherImmunities"),
        record.get("immunities"),
        stats.get("immunities"),
    ):
        if isinstance(source, list):
            names.update(str(name).lower() for name in source)
        elif isinstance(source, dict):
            names.update(str(key).lower() for key, enabled in source.items() if enabled)
    return names


def _scale(data: StrongholdData, mode_id: str, round_number: int) -> dict[str, float]:
    mode = (data.config.get("modes") or {}).get(mode_id) or {}
    row = (mode.get("enemyScale") or {}).get(str(round_number)) or {}
    return {
        "hp": float(row.get("hp", 1)),
        "atk": float(row.get("atk", 1)),
        "speed": float(row.get("speed", 1)),
    }


def make_operator(
    data: StrongholdData,
    chess_id: str,
    position: GridPosition,
    direction: str = "RIGHT",
    *,
    apply_effects: bool = True,
) -> SimOperator:
    raw = data.chess.get(chess_id)
    if not isinstance(raw, dict):
        raise DataValidationError(f"unknown chess id {chess_id}")
    stats = raw.get("stats") or {}
    range_grid = raw.get("rangeGrid") or [[0, 0]]
    skill = select_skill(raw) if apply_effects else None
    sub_profession = str(raw.get("subProfessionId") or "")
    talents = talent_effects(raw) if apply_effects else []
    profile = profile_for_traits(sub_profession, talents)
    position_type = str(raw.get("position") or "MELEE").upper()
    damage_type = profile.damage_type or str(raw.get("dmgType") or "phys")
    raw_can_hit_fly = raw.get("canHitFly")
    if isinstance(raw_can_hit_fly, bool):
        can_hit_fly = raw_can_hit_fly
    else:
        can_hit_fly = (
            profile.can_hit_fly if profile.can_hit_fly is not None else position_type != "MELEE"
        )
    trait_raw = raw.get("trait") or {}
    front_offsets = [
        (int(point[0]), int(point[1]))
        for point in (trait_raw.get("rangeGrid") or [])
        if isinstance(point, (list, tuple)) and len(point) >= 2
    ]
    char_id = str(raw.get("charId") or "")
    token_spawns = (
        build_token_spawns(data.tokens, char_id, skill.skill_id)
        if apply_effects and skill is not None
        else []
    )
    start_tokens = build_start_tokens(data.tokens, raw) if apply_effects else []
    cost_delta, refund_ratio = operator_cost_modifiers(raw) if apply_effects else (0.0, 0.0)
    return SimOperator(
        operator_id=chess_id,
        char_id=char_id,
        name=str(raw.get("name") or chess_id),
        hp=float(stats.get("maxHp") or 1),
        atk=float(stats.get("atk") or 0),
        defense=float(stats.get("def") or 0),
        res=float(stats.get("res") or 0),
        block=int(stats.get("blockCnt") or 0),
        attack_interval=float(stats.get("bat") or 1),
        deploy_cost=max(0.0, float(stats.get("cost") or 0) + cost_delta),
        withdraw_refund_ratio=refund_ratio,
        redeploy_multiplier=1.0,
        sub_profession=sub_profession,
        target_priority=profile.target_priority,
        position_type=position_type,
        block_radius_scale=float(raw.get("blockRadiusScale") or 1.0),
        projectile=str(raw.get("projectile") or "none").lower(),
        hit_times=profile.hit_times,
        splash_radius=profile.splash_radius,
        splash_ratio=profile.splash_ratio,
        range_aoe=profile.range_aoe,
        hit_all_blocked=profile.hit_all_blocked,
        ground_only=profile.ground_only,
        no_attack=profile.no_attack,
        no_attack_unless_skill=profile.no_attack_unless_skill,
        self_heal_flat=profile.self_heal_flat,
        dodge=profile.dodge,
        ranged_scale=profile.ranged_scale,
        unblocked_scale=profile.unblocked_scale,
        on_hit_status=profile.on_hit_status,
        on_hit_duration=profile.on_hit_duration,
        on_hit_value=profile.on_hit_value,
        no_heal=profile.no_heal,
        heal_mode=profile.heal_mode,
        heal_count=profile.heal_count,
        heal_falloff=profile.heal_falloff,
        aura_regen_ratio=profile.aura_regen_ratio,
        heal_on_damage_ratio=profile.heal_on_damage_ratio,
        front_scale=profile.front_scale,
        front_offsets=front_offsets,
        guard_def_pct=profile.guard_def_pct,
        guard_res_flat=profile.guard_res_flat,
        ramp_max=profile.ramp_max,
        ramp_time=profile.ramp_time,
        ramp_init=profile.ramp_init,
        funnel_init=profile.funnel_init,
        funnel_delta=profile.funnel_delta,
        funnel_max=profile.funnel_max,
        chain_count=profile.chain_count,
        chain_radius=profile.chain_radius,
        chain_falloff=profile.chain_falloff,
        chain_slow=profile.chain_slow,
        store_max=profile.store_max,
        ammo_max=profile.ammo_max,
        ammo_scale=profile.ammo_scale,
        block_fly=profile.block_fly,
        doll_duration=profile.doll_duration,
        doll_no_attack=char_id == "char_1023_ghost2",
        ignore_trait_static=sub_profession in {"phalanx", "librator"},
        slow_duration=profile.slow_duration,
        slow_mult=profile.slow_mult,
        can_hit_fly=can_hit_fly,
        damage_type=damage_type,
        position=position,
        range_offsets=[(int(d_row), int(d_col)) for d_row, d_col in range_grid],
        direction=direction,
        sp_recovery=float(stats.get("spRecovery") or 1),
        skills=[skill] if skill is not None else [],
        talents=talents,
        token_spawns=token_spawns,
        start_tokens=start_tokens,
    )


def _stage_devices(stage: dict | None) -> list[SimDevice]:
    if not isinstance(stage, dict):
        return []
    devices: list[SimDevice] = []
    for raw in stage.get("devices") or []:
        if not isinstance(raw, dict):
            continue
        position = raw.get("pos")
        if not isinstance(position, list) or len(position) < 2:
            continue
        stats = raw.get("stats") or {}
        skill = raw.get("skill") or {}
        raw_bb = skill.get("bb")
        bb: dict[str, Any] = dict(raw_bb) if isinstance(raw_bb, dict) else {}
        desc = str(skill.get("desc") or "")
        duration_match = re.search(r"持续(\d+(?:\.\d+)?)秒", desc)
        if duration_match and "fragile_duration" not in bb:
            bb["fragile_duration"] = float(duration_match.group(1))
        devices.append(
            SimDevice(
                device_id=str(raw.get("key") or "device"),
                role=str(raw.get("role") or ""),
                position=GridPosition(row=int(position[0]), col=int(position[1])),
                alias=str(raw.get("alias") or ""),
                hp=max(1.0, float(stats.get("maxHp") or 100)),
                active=bool(raw.get("active", True)),
                block=max(0, int(stats.get("blockCnt") or 0)),
                direction=str(raw.get("dir") or "UP"),
                atk=max(0.0, float(stats.get("atk") or 0)),
                defense=max(0.0, float(stats.get("def") or 0)),
                res=max(0.0, min(100.0, float(stats.get("res") or 0))),
                attack_speed=max(1.0, float(stats.get("aspd") or 100)),
                base_attack_time=max(0.05, float(stats.get("bat") or 1.0)),
                range_tiles=[
                    GridPosition(row=int(point[0]), col=int(point[1]))
                    for point in raw.get("rangeTiles") or []
                    if isinstance(point, (list, tuple)) and len(point) >= 2
                ],
                bb={str(key): value for key, value in bb.items()},
            )
        )
    return devices


def _merge_enemy_override(
    raw: dict[str, Any],
    override: Any,
) -> dict[str, Any]:
    """Apply one ``waves.json`` enemy override on top of the base record."""

    if not isinstance(override, dict) or not override:
        return raw
    merged = copy.deepcopy(raw)
    for key, value in override.items():
        target = merged.get(key)
        if key in {"stats", "talents"} and isinstance(value, dict) and isinstance(target, dict):
            updated = dict(target)
            for sub_key, sub_value in value.items():
                if sub_key == "bb" and isinstance(sub_value, dict):
                    bb = dict(updated.get("bb") or {})
                    bb.update(sub_value)
                    updated["bb"] = bb
                else:
                    updated[sub_key] = copy.deepcopy(sub_value)
            merged[key] = updated
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _branch_device_positions(wave: dict[str, Any]) -> dict[str, list[GridPosition]]:
    """Resolve branch ids to the positions of the devices they activate.

    ``waves.json`` lists devices with a stable ``alias`` and branches whose
    spawn keys reference that alias with ``action: ACTIVATE_PREDEFINED``.  The
    simulator has no full device system, but the positions are enough to place
    the branch's trap effect (dslily's 1-tile / 5 s stun tentacles).
    """

    positions: dict[str, GridPosition] = {}
    for raw in wave.get("devices") or []:
        if not isinstance(raw, dict):
            continue
        point = raw.get("pos")
        if not isinstance(point, list) or len(point) < 2:
            continue
        position = GridPosition(row=int(point[0]), col=int(point[1]))
        alias = str(raw.get("alias") or "")
        if alias:
            positions[alias] = position
        key = str(raw.get("key") or "")
        if key and key not in positions:
            positions[key] = position
    result: dict[str, list[GridPosition]] = {}
    branches = wave.get("branches") or {}
    if not isinstance(branches, dict):
        return result
    for branch_id, groups in branches.items():
        if not isinstance(groups, list):
            continue
        resolved: list[GridPosition] = []
        for group in groups:
            if not isinstance(group, list):
                continue
            for spawn in group:
                if not isinstance(spawn, dict):
                    continue
                position = positions.get(str(spawn.get("key") or ""))
                if position is not None and position not in resolved:
                    resolved.append(position)
        if resolved:
            result[str(branch_id)] = resolved
    return result


def _enemy_skills_for(
    raw: dict[str, Any],
    branch_positions: dict[str, list[GridPosition]],
) -> list[SimEnemySkill]:
    skills = enemy_skills(raw)
    for skill in skills:
        if not skill.summon_branch:
            continue
        positions = branch_positions.get(skill.summon_branch)
        if positions:
            skill.summon_positions = list(positions)
    return skills


def build_wave_scenario(
    data_dir: str | Path | None = None,
    wave_id: str = "",
    placements: Iterable[tuple[str, GridPosition, str]] = (),
    *,
    mode_id: str | None = None,
    round_number: int = 1,
    life: int = 28,
    apply_effects: bool = True,
    apply_bonds: bool = True,
    bond_layers: dict[str, float] | None = None,
    match_seed: int | None = None,
    solo: bool = True,
    bounties: tuple[Bounty, ...] = (),
    owner_player_id: str = "",
) -> SimScenario:
    data = load_stronghold_data(data_dir)
    resolved_mode = resolve_mode_id(data.config, mode_id, version=data.version)
    generated = None
    grid: BattleGrid | None = None
    stage_id: str | None = None
    stage: dict | None = None
    if match_seed is not None:
        setup = setup_match_waves(
            data,
            match_seed,
            mode_id=resolved_mode,
            solo=solo,
        )
        stage_id = setup.stage_id
        stage = data.stages.get(stage_id) if stage_id else None
        if isinstance(stage, dict):
            grid = BattleGrid.from_stage(stage)
        generated = build_generated_wave(data, setup, round_number, bounties)
        if generated.template_id:
            wave_id = generated.template_id
    wave = data.waves.get(wave_id)
    if not isinstance(wave, dict):
        raise DataValidationError(f"unknown wave id {wave_id}")
    routes = wave.get("routes") or []
    paths = [_expand_route(route, grid) for route in routes if isinstance(route, dict)]
    if not any(len(path) >= 2 for path in paths):
        raise DataValidationError(f"wave {wave_id} has no usable routes")
    scale = _scale(data, resolved_mode, round_number)
    move_multiplier = float(wave.get("moveMultiplier") or 1)
    overrides = wave.get("overrides") or {}
    if not isinstance(overrides, dict):
        overrides = {}
    branch_positions = _branch_device_positions(wave)

    if generated is not None:
        spawn_rows = [
            (
                spawn.enemy_key,
                spawn.count,
                spawn.time,
                spawn.interval,
                spawn.route_index,
            )
            for spawn in generated.spawns
        ]
    else:
        spawn_rows = [
            (
                str(spawn.get("key") or ""),
                max(1, int(spawn.get("count") or 1)),
                float(spawn.get("time") or 0),
                float(spawn.get("interval") or 0),
                int(spawn.get("routeIndex") or 0),
            )
            for spawn in wave.get("spawns") or []
            if isinstance(spawn, dict)
        ]

    enemies: list[SimEnemy] = []
    for key, count, spawn_at, spawn_interval, route_index in spawn_rows:
        if route_index < 0 or route_index >= len(paths):
            continue
        path = paths[route_index]
        raw_base = data.enemies.get(key)
        if not isinstance(raw_base, dict):
            continue
        if len(path) < 2:
            # Stationary bosses (start == end) are valid level data.  Keep the
            # static-body record so its skills still run; the movement pass
            # skips it because ``static_body`` is set.
            route = routes[route_index] if route_index < len(routes) else None
            start = route.get("start") if isinstance(route, dict) else None
            if not isinstance(start, list) or not bool(raw_base.get("staticBody")):
                continue
            row, col = int(start[0]), int(start[1])
            path = [
                GridPosition(row=row, col=col),
                GridPosition(row=row, col=col + 1),
            ]
        raw = _merge_enemy_override(raw_base, overrides.get(key))
        stats = raw.get("stats") or {}
        flying = bool(raw.get("isFlyEnemy")) or str(stats.get("motion")) == "FLY"
        immunity_names = _immunity_names(raw, stats)
        no_displace = any("displace" in name for name in immunity_names)
        unbalance_immune = any("unbalance" in name for name in immunity_names)
        scaled_atk = float(stats.get("atk") or 0) * scale["atk"]
        attack_windup, attack_rest = enemy_attack_timing(raw)
        boom_interval, normal_hits = enemy_normal_attack_profile(raw)
        normal_targets, normal_batch_max_target = enemy_normal_target_caps(raw)
        attack_element, attack_element_ratio = enemy_normal_element(raw)
        death_explosion, death_zone, death_spawns = enemy_death_effects(raw, attack=scaled_atk)
        enemy_hp = float(stats.get("maxHp") or 1) * scale["hp"]
        talent_bb = (raw.get("talents") or {}).get("bb") or {}
        block_weight = max(
            1,
            int(talent_bb.get("BlockMcreep.block_mcreep_cnt") or stats.get("blockCnt") or 1),
        )
        blocker_block_bonus = max(0, int(talent_bb.get("buff_to_blocker.block_cnt") or 0))
        blocker_block_bonus_max = max(
            0,
            int(talent_bb.get("buff_to_blocker.max_valid_stack_cnt") or 0),
        )
        enemies.append(
            SimEnemy(
                enemy_id=key,
                name=str(raw.get("name") or key),
                owner_player_id=owner_player_id,
                rank=str(raw.get("rank") or "NORMAL").upper(),
                hp=enemy_hp,
                atk=scaled_atk,
                defense=float(stats.get("def") or 0),
                res=float(stats.get("res") or 0),
                element_res=float(stats.get("elementDmgRes") or 0),
                shields=enemy_shield_effects(raw, max_hp=enemy_hp),
                weight=max(0, int(stats.get("massLevel") or 0)),
                block_weight=block_weight,
                blocker_block_bonus=blocker_block_bonus,
                blocker_block_bonus_max=blocker_block_bonus_max,
                unblockable=any("unblockable" in name for name in immunity_names),
                static_body=bool(raw.get("staticBody")),
                no_displace=no_displace,
                unbalance_immune=unbalance_immune,
                speed=float(stats.get("moveSpeed") or 1) * scale["speed"] * move_multiplier,
                attack_interval=boom_interval or float(stats.get("bat") or 1.5),
                attack_windup=attack_windup,
                attack_rest=attack_rest,
                normal_hits=normal_hits,
                normal_targets=normal_targets,
                normal_batch_max_target=normal_batch_max_target,
                attack_element=attack_element,
                attack_element_ratio=attack_element_ratio,
                range_radius=float(stats.get("rangeRadius") or 0),
                apply_way=str(raw.get("applyWay") or "MELEE").upper(),
                damage_type=str(stats.get("dmgType") or "phys"),
                damage_cap=max(0.0, float(stats.get("damageCap") or 0)),
                status_resist=max(0.0, min(1.0, float(stats.get("statusResist") or 0))),
                status_immunities=sorted(immunity_names),
                flying=flying,
                channel_duration=max(0.0, float(raw.get("channelDuration") or 0)),
                spawn_at_s=spawn_at,
                spawn_interval_s=spawn_interval if spawn_interval > 0 else 0.5,
                count=count,
                leak_damage=max(0, int(stats.get("lpr") or 1)),
                path=path,
                skills=_enemy_skills_for(raw, branch_positions),
                talents=enemy_talent_effects(raw),
                **enemy_conditional_stats(raw),
                modes=enemy_mode_effect(raw),
                aura=enemy_aura_effect(raw),
                trait=enemy_trait_effect(raw),
                passive=enemy_passive_effect(raw),
                stone=enemy_stone_effect(raw),
                enhance=enemy_enhance_effect(raw),
                triggerrage=enemy_triggerrage_effect(raw),
                token_only=bool(raw.get("tokenOnly")),
                confinement=enemy_confinement_effect(raw),
                rebirth=enemy_rebirth_effect(raw),
                revive=enemy_revive_effect(raw),
                stack=enemy_stack_effect(raw),
                charge=enemy_charge_effect(raw),
                projectile_boom_zone=enemy_projectile_boom_effect(raw),
                death_explosion=death_explosion,
                death_zone=death_zone,
                death_spawns=death_spawns,
            )
        )
    catalog: dict[str, SimEnemy] = {}
    pending = [
        child
        for enemy in enemies
        for child in enemy_catalog_keys(data.enemies.get(enemy.enemy_id) or {})
    ]
    for _ in range(3):
        next_pending: list[str] = []
        for key in pending:
            if key in catalog or any(enemy.enemy_id == key for enemy in enemies):
                continue
            raw_base = data.enemies.get(key)
            if not isinstance(raw_base, dict):
                continue
            raw = _merge_enemy_override(raw_base, overrides.get(key))
            stats = raw.get("stats") or {}
            attack = float(stats.get("atk") or 0) * scale["atk"]
            enemy_hp = float(stats.get("maxHp") or 1) * scale["hp"]
            attack_windup, attack_rest = enemy_attack_timing(raw)
            boom_interval, normal_hits = enemy_normal_attack_profile(raw)
            normal_targets, normal_batch_max_target = enemy_normal_target_caps(raw)
            attack_element, attack_element_ratio = enemy_normal_element(raw)
            explosion, zone, spawns = enemy_death_effects(raw, attack=attack)
            talent_bb = (raw.get("talents") or {}).get("bb") or {}
            catalog[key] = SimEnemy(
                enemy_id=key,
                name=str(raw.get("name") or key),
                owner_player_id=owner_player_id,
                rank=str(raw.get("rank") or "NORMAL").upper(),
                hp=enemy_hp,
                atk=attack,
                defense=float(stats.get("def") or 0),
                res=float(stats.get("res") or 0),
                element_res=float(stats.get("elementDmgRes") or 0),
                shields=enemy_shield_effects(raw, max_hp=enemy_hp),
                block_weight=max(
                    1,
                    int(
                        talent_bb.get("BlockMcreep.block_mcreep_cnt") or stats.get("blockCnt") or 1
                    ),
                ),
                blocker_block_bonus=max(
                    0,
                    int(talent_bb.get("buff_to_blocker.block_cnt") or 0),
                ),
                blocker_block_bonus_max=max(
                    0,
                    int(talent_bb.get("buff_to_blocker.max_valid_stack_cnt") or 0),
                ),
                speed=float(stats.get("moveSpeed") or 1) * scale["speed"] * move_multiplier,
                attack_interval=boom_interval or float(stats.get("bat") or 1.5),
                attack_windup=attack_windup,
                attack_rest=attack_rest,
                normal_hits=normal_hits,
                normal_targets=normal_targets,
                normal_batch_max_target=normal_batch_max_target,
                attack_element=attack_element,
                attack_element_ratio=attack_element_ratio,
                apply_way=str(raw.get("applyWay") or "MELEE").upper(),
                damage_type=str(stats.get("dmgType") or "phys"),
                path=paths[0],
                skills=_enemy_skills_for(raw, branch_positions),
                talents=enemy_talent_effects(raw),
                **enemy_conditional_stats(raw),
                modes=enemy_mode_effect(raw),
                aura=enemy_aura_effect(raw),
                trait=enemy_trait_effect(raw),
                passive=enemy_passive_effect(raw),
                stone=enemy_stone_effect(raw),
                enhance=enemy_enhance_effect(raw),
                triggerrage=enemy_triggerrage_effect(raw),
                token_only=bool(raw.get("tokenOnly")),
                confinement=enemy_confinement_effect(raw),
                rebirth=enemy_rebirth_effect(raw),
                revive=enemy_revive_effect(raw),
                stack=enemy_stack_effect(raw),
                charge=enemy_charge_effect(raw),
                projectile_boom_zone=enemy_projectile_boom_effect(raw),
                death_explosion=explosion,
                death_zone=zone,
                death_spawns=spawns,
            )
            next_pending.extend(enemy_catalog_keys(raw))
        pending = next_pending

    if not enemies:
        raise DataValidationError(f"wave {wave_id} has no usable spawns")

    placements = list(placements)
    operators = [
        make_operator(
            data,
            chess_id,
            position,
            direction,
            apply_effects=apply_effects,
        )
        for chess_id, position, direction in placements
    ]
    for index, operator in enumerate(operators):
        operator.aggro_seq = index
    for operator, (chess_id, _, _) in zip(operators, placements, strict=True):
        operator.golden = bool((data.chess.get(chess_id) or {}).get("isGolden"))
    if apply_effects and apply_bonds:
        counts = Counter(
            str(bond_id)
            for chess_id, _, _ in placements
            for bond_id in (data.chess.get(chess_id) or {}).get("bonds") or []
        )
        layer_values = bond_layers or {}
        for bond_id, count in counts.items():
            bond_data = data.bonds.get(bond_id)
            if not isinstance(bond_data, dict):
                continue
            if count < int(bond_data.get("activeCount") or 0):
                continue
            effect = bond_effect(
                bond_data,
                layers=float(layer_values.get(bond_id, 0)),
                active=True,
                count=count,
                effect_raw=data.effects.get(str(bond_data.get("effectId") or "")),
            )
            if effect is not None:
                for operator, (chess_id, _, _) in zip(operators, placements, strict=True):
                    if operator.is_token:
                        continue
                    raw = data.chess.get(chess_id) or {}
                    member = bond_id in (raw.get("bonds") or [])
                    applies = (
                        effect.scope == "all"
                        or (effect.scope == "ranged" and operator.position_type == "RANGED")
                        or (effect.scope == "golden" and operator.golden)
                        or (effect.scope == "members" and member)
                    )
                    if applies:
                        operator.bonds.append(effect)
            for global_effect in bond_global_effects(
                bond_data,
                layers=float(layer_values.get(bond_id, 0)),
                active=True,
                effect_raw=data.effects.get(str(bond_data.get("effectId") or "")),
            ):
                for operator in operators:
                    if not operator.is_token:
                        operator.bonds.append(global_effect)

        summon_placements: list[SimTokenPlacement] = []
        kjerag_count = counts.get("kjeragShip", 0)
        kjerag_data = data.bonds.get("kjeragShip") or {}
        kjerag_power = int((kjerag_data.get("bb") or {}).get("power_bond_char_cnt") or 0)
        if kjerag_count > 0 and kjerag_count >= kjerag_power > 0:
            spawn = kjerag_giant_spawn(
                data.enemies,
                layers=float(layer_values.get("kjeragShip", 0)),
            )
            anchor = next(
                (
                    operator
                    for operator, (chess_id, _, _) in zip(operators, placements, strict=True)
                    if "kjeragShip" in ((data.chess.get(chess_id) or {}).get("bonds") or [])
                ),
                None,
            )
            if spawn is not None and anchor is not None:
                occupied = {operator.position.key() for operator in operators}
                position = None
                for d_row, d_col in ((0, 1), (-1, 0), (1, 0), (0, -1)):
                    row = anchor.position.row + d_row
                    col = anchor.position.col + d_col
                    if row < 0 or col < 0:
                        continue
                    if grid is not None and (row >= grid.height or col >= grid.width):
                        continue
                    if f"{row},{col}" in occupied:
                        continue
                    position = GridPosition(row=row, col=col)
                    break
                if position is not None:
                    anchor.start_tokens.append(spawn)
                    summon_placements.append(
                        SimTokenPlacement(
                            owner_operator_id=anchor.operator_id,
                            token_id=spawn.token_id,
                            position=position,
                        )
                    )
        sargon_data = data.bonds.get("sargonShip") or {}
        sargon_members = [
            operator.operator_id
            for operator, (chess_id, _, _) in zip(operators, placements, strict=True)
            if "sargonShip" in ((data.chess.get(chess_id) or {}).get("bonds") or [])
        ]
        sargon_spec = sargon_bond_spec(
            sargon_data,
            member_ids=sargon_members,
            layers=float(layer_values.get("sargonShip", 0)),
            count=counts.get("sargonShip", 0),
        )
        ursus_data = data.bonds.get("ursusShip") or {}
        ursus_members = [
            operator.operator_id
            for operator, (chess_id, _, _) in zip(operators, placements, strict=True)
            if "ursusShip" in ((data.chess.get(chess_id) or {}).get("bonds") or [])
        ]
        ursus_spec = ursus_bond_spec(
            ursus_data,
            member_ids=ursus_members,
            layers=float(layer_values.get("ursusShip", 0)),
            count=counts.get("ursusShip", 0),
        )
        doc_data = data.bonds.get("docShip") or {}
        doc_members = [
            operator.operator_id
            for operator, (chess_id, _, _) in zip(operators, placements, strict=True)
            if "docShip" in ((data.chess.get(chess_id) or {}).get("bonds") or [])
        ]
        doc_spec = doc_bond_spec(
            doc_data,
            member_ids=doc_members,
            layers=float(layer_values.get("docShip", 0)),
            count=counts.get("docShip", 0),
        )
    else:
        summon_placements = []
        sargon_spec = None
        ursus_spec = None
        doc_spec = None
    seed_note = f" match_seed={match_seed}" if match_seed is not None else ""
    seed_id = f"-seed{match_seed}" if match_seed is not None else ""
    pick_note = (
        f" pick={generated.pick.get('key') if generated and generated.pick else None}"
        if generated is not None
        else ""
    )
    terrain = (
        [
            "".join("." if grid.passable(row, col) else "#" for col in range(grid.width))
            for row in range(grid.height)
        ]
        if grid is not None
        else []
    )
    dp = wave.get("dp") or {}
    melee_deployable: list[str] = []
    ranged_deployable: list[str] = []
    tile_keys: dict[str, str] = {}
    tile_specials: dict[str, str] = {}
    if grid is not None:
        for row in range(grid.height):
            for col in range(grid.width):
                key = f"{row},{col}"
                tile = grid.tile_at(row, col)
                tile_keys[key] = tile.tile_key
                if tile.special:
                    tile_specials[key] = str(tile.special)
                if grid.deployable(row, col, ranged=False):
                    melee_deployable.append(key)
                if grid.deployable(row, col, ranged=True):
                    ranged_deployable.append(key)
    devices = _stage_devices(stage)
    seen_devices = {
        (device.alias or device.device_id, device.position.row, device.position.col)
        for device in devices
    }
    for device in _stage_devices(wave):
        identity = (device.alias or device.device_id, device.position.row, device.position.col)
        if identity in seen_devices:
            continue
        seen_devices.add(identity)
        devices.append(device)
    for device in devices:
        if device.role not in {"platform", "waterPlatform", "mound"}:
            continue
        key = f"{device.position.row},{device.position.col}"
        tile_specials[key] = device.role
        if key not in ranged_deployable:
            ranged_deployable.append(key)
        if device.role == "mound" and key not in melee_deployable:
            melee_deployable.append(key)
    device_bond_layers = {
        str(bond_id): float(layers) for bond_id, layers in (bond_layers or {}).items()
    }
    cold_wind = next((device for device in devices if device.role == "coldWind"), None)
    if cold_wind is not None and apply_effects and apply_bonds:
        kjerag_data = data.bonds.get("kjeragShip") or {}
        kjerag_effect = data.effects.get(str(kjerag_data.get("effectId") or "")) or {}
        kjerag_bb: dict[str, Any] = {}
        for buff in kjerag_effect.get("buffs") or []:
            if isinstance(buff, dict) and isinstance(buff.get("bb"), dict):
                kjerag_bb = buff["bb"]
                break
        interval = float(kjerag_bb.get("bond_eff_kjerag[storm].interval") or 0.0)
        base = float(kjerag_bb.get("bond_eff_kjerag[storm].base_time") or 0.0)
        per_stack = float(kjerag_bb.get("bond_eff_kjerag[storm].time_per_stack") or 0.0)
        kjerag_members = sum(
            1
            for chess_id, _, _ in placements
            if "kjeragShip" in ((data.chess.get(chess_id) or {}).get("bonds") or [])
        )
        required = int((kjerag_data.get("bb") or {}).get("power_bond_char_cnt") or 0)
        duration = base + per_stack * device_bond_layers.get("kjeragShip", 0.0)
        if interval > 0 and duration > 0 and kjerag_members >= required > 0:
            # Upstream drives the 盟约寒风 device from the kjerag bond layer
            # blackboard; the exported device skill itself is empty.
            cold_wind.bb.setdefault("interval", interval)
            cold_wind.bb.setdefault("duration", duration)
    return SimScenario(
        scenario_id=f"{wave_id}-{resolved_mode}-r{round_number}{seed_id}",
        owner_player_id=owner_player_id,
        life=life,
        max_time_s=float(wave.get("maxPlayTime") or 60),
        operators=operators,
        enemies=enemies,
        spawn_catalog=list(catalog.values()),
        summon_placements=summon_placements,
        sargon_bond=sargon_spec,
        ursus_bond=ursus_spec,
        doc_bond=doc_spec,
        devices=devices,
        bond_layers=device_bond_layers,
        terrain=terrain,
        melee_deployable_tiles=melee_deployable,
        ranged_deployable_tiles=ranged_deployable,
        tile_keys=tile_keys,
        tile_specials=tile_specials,
        dp_init=float(dp.get("init", 10)),
        dp_per_sec=float(dp.get("perSec", 1)),
        dp_max=float(dp.get("max", 99)),
        notes=[
            f"wave={wave_id} mode={resolved_mode} round={round_number} "
            f"version={data.version.version_id}{seed_note}{pick_note}"
            + (f" stage={stage_id}" if stage_id else ""),
            (
                "data-driven talents and default skills; active bond base tier applied"
                if apply_effects
                else "baseline scenario: stored effects intentionally disabled"
            ),
            "bond layers default to 0 unless bond_layers is supplied",
            "enemy abilities, stuns, projectiles and map devices are partly modeled",
        ],
    )
