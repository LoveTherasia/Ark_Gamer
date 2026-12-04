"""Build a deterministic scenario from a real stronghold observation.

The observation already carries joined operator stats, effective wave stats,
ranges, lane tiles, and spawn times. This builder keeps those values explicit
and never substitutes synthetic enemy numbers.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..data.versions import GameVersion, detect_version, resolve_data_dir, resolve_mode_id
from ..errors import DataValidationError
from ..schemas.common import GridPosition
from .effects import (
    band_effects,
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
    enemy_projectile_boom_effect,
    enemy_rebirth_effect,
    enemy_revive_effect,
    enemy_shield_effects,
    enemy_skills,
    enemy_stack_effect,
    enemy_stone_effect,
    enemy_talent_effects,
    enemy_triggerrage_effect,
    equipment_effect,
    kjerag_giant_spawn,
    operator_cost_modifiers,
    sargon_bond_spec,
    select_skill,
    talent_effects,
    ursus_bond_spec,
)
from .professions import profile_for_traits
from .scenario import SimEnemy, SimOperator, SimScenario, SimTokenPlacement
from .token_spawns import build_start_tokens, build_token_spawns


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


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DataValidationError(f"missing Stronghold data file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise DataValidationError(f"invalid JSON in {path}: {exc}") from exc


def _turned(d_row: int, d_col: int, direction: str) -> tuple[int, int]:
    if direction == "UP":
        return d_col, -d_row
    if direction == "LEFT":
        return -d_row, -d_col
    if direction == "DOWN":
        return -d_col, d_row
    return d_row, d_col


def _range_offsets(piece: dict[str, Any]) -> list[tuple[int, int]]:
    raw = piece.get("range") or []
    if raw:
        return [(int(d_row), int(d_col)) for d_row, d_col in raw]
    row = int(piece.get("row", 0))
    col = int(piece.get("col", 0))
    direction = str(piece.get("dir") or "RIGHT").upper()
    result: list[tuple[int, int]] = []
    for tile in piece.get("range_tiles") or []:
        d_row = int(tile[0]) - row
        d_col = int(tile[1]) - col
        if direction == "UP":
            d_row, d_col = -d_col, d_row
        elif direction == "LEFT":
            d_row, d_col = -d_row, -d_col
        elif direction == "DOWN":
            d_row, d_col = d_col, -d_row
        result.append((d_row, d_col))
    return result


def _range_tiles(piece: dict[str, Any]) -> list[GridPosition]:
    raw_tiles = piece.get("range_tiles") or []
    if raw_tiles:
        return [GridPosition(row=int(row), col=int(col)) for row, col in raw_tiles]
    direction = str(piece.get("dir") or "RIGHT").upper()
    row = int(piece.get("row", 0))
    col = int(piece.get("col", 0))
    result: list[GridPosition] = []
    for d_row, d_col in piece.get("range") or []:
        turned_row, turned_col = _turned(int(d_row), int(d_col), direction)
        result.append(GridPosition(row=row + turned_row, col=col + turned_col))
    return result


def _mode_id(
    raw: dict[str, Any],
    config: dict[str, Any],
    version: GameVersion,
) -> str:
    """Resolve the observation's room to this data version's mode id.

    The official ladder changes ids between seasons (0.3.3
    ``mode_single_normal``, 规程 ``mode_single_5``), so the room's difficulty
    is resolved against the loaded config rather than guessed.
    """

    room = raw.get("room") or {}
    explicit = room.get("modeId") or room.get("mode_id")
    if isinstance(explicit, str) and explicit:
        return resolve_mode_id(config, explicit, version=version)
    mode = str(room.get("mode") or "solo").lower()
    difficulty = str(room.get("difficulty") or "NORMAL").upper()
    players = 1 if mode == "solo" else 2
    return resolve_mode_id(
        config,
        difficulty=difficulty,
        players=players,
        version=version,
    )


def _max_time(config: dict[str, Any], mode_id: str, round_number: int) -> float:
    mode = (config.get("modes") or {}).get(mode_id) or {}
    row = (mode.get("rounds") or {}).get(str(round_number)) or {}
    value = row.get("combatTimeLimit")
    return float(value) if value else 60.0


def _lane_for_gate(lanes: list[dict[str, Any]], gate: str | None) -> list[GridPosition]:
    candidates = [
        lane for lane in lanes if isinstance(lane, dict) and isinstance(lane.get("tiles"), list)
    ]
    if not candidates:
        raise DataValidationError("observation has no usable field.lanes")
    if len(candidates) == 1:
        selected = candidates[0]
    else:
        starts = [int(lane["tiles"][0][0]) for lane in candidates]
        target = min(starts) if (gate or "").lower() == "lower" else max(starts)
        selected = candidates[starts.index(target)]
    return [GridPosition(row=int(row), col=int(col)) for row, col in selected["tiles"]]


def _piece_items(piece: dict[str, Any]) -> list[str]:
    result: list[str] = []
    for item in piece.get("items") or []:
        if isinstance(item, str):
            result.append(item)
        elif isinstance(item, dict) and item.get("id"):
            result.append(str(item["id"]))
    return result


def _piece_equipment(
    piece: dict[str, Any],
    items_data: dict[str, Any],
) -> list[Any]:
    effects = []
    for item_id in _piece_items(piece):
        item = items_data.get(item_id)
        if isinstance(item, dict):
            effect = equipment_effect(item)
            if effect is not None:
                effects.append(effect)
    return effects


def _piece_bonds(
    raw: dict[str, Any],
    bonds_data: dict[str, Any],
    member_bonds: set[str],
    effects_data: dict[str, Any] | None = None,
) -> list[Any]:
    effects = []
    for bond in raw.get("bonds") or []:
        if not isinstance(bond, dict):
            continue
        bond_id = str(bond.get("id") or "")
        if bond_id not in member_bonds:
            continue
        bond_data = bonds_data.get(bond_id)
        if not isinstance(bond_data, dict):
            continue
        count = int(bond.get("count") or 0)
        active = bool(bond.get("active")) or count >= int(bond_data.get("activeCount") or 0)
        effect = bond_effect(
            bond_data,
            layers=float(bond.get("layers") or 0),
            active=active,
            count=count,
            effect_raw=(effects_data or {}).get(str(bond_data.get("effectId") or "")),
        )
        if effect is not None and effect.scope == "members":
            effects.append(effect)
    return effects


def _shared_bond_effects(
    raw: dict[str, Any],
    bonds_data: dict[str, Any],
    effects_data: dict[str, Any] | None = None,
) -> list[Any]:
    """Bond effects that apply beyond the bond's own members (all / ranged)."""

    effects = []
    for bond in raw.get("bonds") or []:
        if not isinstance(bond, dict):
            continue
        bond_id = str(bond.get("id") or "")
        bond_data = bonds_data.get(bond_id)
        if not isinstance(bond_data, dict):
            continue
        count = int(bond.get("count") or 0)
        active = bool(bond.get("active")) or count >= int(bond_data.get("activeCount") or 0)
        effect = bond_effect(
            bond_data,
            layers=float(bond.get("layers") or 0),
            active=active,
            count=count,
            effect_raw=(effects_data or {}).get(str(bond_data.get("effectId") or "")),
        )
        if effect is not None and effect.scope != "members":
            effects.append(effect)
        effects.extend(
            bond_global_effects(
                bond_data,
                layers=float(bond.get("layers") or 0),
                active=active,
                effect_raw=(effects_data or {}).get(str(bond_data.get("effectId") or "")),
            )
        )
    return effects


def build_scenario_from_observation(
    raw: dict[str, Any],
    data_dir: str | Path | None = None,
    *,
    scenario_id: str = "stronghold-live",
    apply_effects: bool = True,
) -> SimScenario:
    root = resolve_data_dir(data_dir)
    config = _read_json(root / "config.json")
    chess = _read_json(root / "chess.json")
    enemies_data = _read_json(root / "enemies.json")
    items_data = _read_json(root / "items.json") if (root / "items.json").exists() else {}
    bonds_data = _read_json(root / "bonds.json") if (root / "bonds.json").exists() else {}
    effects_data = _read_json(root / "effects.json") if (root / "effects.json").exists() else {}
    bands_data = _read_json(root / "bands.json") if (root / "bands.json").exists() else {}
    tokens_data = _read_json(root / "tokens.json") if (root / "tokens.json").exists() else {}
    version = detect_version(root, config=config)

    field = raw.get("field") or {}
    lanes = field.get("lanes") or []
    round_number = int(raw.get("round") or 1)
    mode_id = _mode_id(raw, config, version)

    operators: list[SimOperator] = []
    for board_index, piece in enumerate(raw.get("board") or []):
        if not isinstance(piece, dict) or piece.get("row") is None:
            continue
        chess_id = str(piece.get("id"))
        chess_record = chess.get(chess_id) or {}
        stats = chess_record.get("stats") or {}
        shown_skill = piece.get("skill") or {}
        skill_name = str(shown_skill.get("name") or "") if isinstance(shown_skill, dict) else ""
        skill = select_skill(chess_record, skill_name=skill_name or None) if apply_effects else None
        sub_profession = str(chess_record.get("subProfessionId") or "")
        char_id = str(chess_record.get("charId") or "")
        talents = talent_effects(chess_record) if apply_effects else []
        profile = profile_for_traits(sub_profession, talents)
        position_type = str(chess_record.get("position") or "MELEE").upper()
        damage_type = profile.damage_type or str(piece.get("dmg") or "phys")
        raw_can_hit_fly = chess_record.get("canHitFly")
        if isinstance(raw_can_hit_fly, bool):
            can_hit_fly = raw_can_hit_fly
        else:
            can_hit_fly = (
                profile.can_hit_fly if profile.can_hit_fly is not None else position_type != "MELEE"
            )
        trait_raw = chess_record.get("trait") or {}
        front_offsets = [
            (int(point[0]), int(point[1]))
            for point in (trait_raw.get("rangeGrid") or [])
            if isinstance(point, (list, tuple)) and len(point) >= 2
        ]
        token_spawns = (
            build_token_spawns(tokens_data, char_id, skill.skill_id)
            if apply_effects and skill is not None
            else []
        )
        start_tokens = build_start_tokens(tokens_data, chess_record) if apply_effects else []
        cost_delta, refund_ratio = (
            operator_cost_modifiers(chess_record) if apply_effects else (0.0, 0.0)
        )
        operators.append(
            SimOperator(
                uid=piece.get("uid"),
                operator_id=chess_id,
                char_id=char_id,
                name=str(piece.get("name") or chess_id),
                golden=bool(piece.get("golden")) or bool(chess_record.get("isGolden")),
                hp=float(piece.get("hp") or stats.get("maxHp") or 1),
                atk=float(piece.get("atk") or stats.get("atk") or 0),
                defense=float(piece.get("def") or stats.get("def") or 0),
                res=float(piece.get("res") or stats.get("res") or 0),
                element_res=float(piece.get("element_res") or stats.get("elementDmgRes") or 0),
                block=int(piece.get("block") or stats.get("blockCnt") or 0),
                attack_interval=float(stats.get("bat") or 1.0),
                deploy_cost=max(
                    0.0,
                    float(piece.get("cost") or stats.get("cost") or 0) + cost_delta,
                ),
                withdraw_refund_ratio=refund_ratio,
                redeploy_multiplier=1.0,
                aggro_seq=int(piece.get("aggro_seq") or piece.get("deploy_seq") or board_index),
                sub_profession=sub_profession,
                target_priority=profile.target_priority,
                position_type=str(chess_record.get("position") or "MELEE").upper(),
                block_radius_scale=float(chess_record.get("blockRadiusScale") or 1.0),
                projectile=str(
                    chess_record.get("projectile")
                    or (piece.get("projectile") if isinstance(piece, dict) else None)
                    or "none"
                ).lower(),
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
                position=GridPosition(
                    row=int(piece["row"]),
                    col=int(piece["col"]),
                ),
                range_tiles=_range_tiles(piece),
                range_offsets=_range_offsets(piece),
                direction=str(piece.get("dir") or "RIGHT"),
                sp_recovery=float(stats.get("spRecovery") or 1.0),
                skills=[skill] if skill is not None else [],
                talents=talents,
                token_spawns=token_spawns,
                start_tokens=start_tokens,
                equipment=_piece_equipment(piece, items_data) if apply_effects else [],
                bonds=(
                    _piece_bonds(
                        raw,
                        bonds_data,
                        set(chess_record.get("bonds") or []),
                        effects_data,
                    )
                    if apply_effects
                    else []
                ),
            )
        )

    if apply_effects:
        for effect in _shared_bond_effects(raw, bonds_data, effects_data):
            for operator in operators:
                if operator.is_token:
                    continue
                applies = (
                    effect.scope == "all"
                    or (effect.scope == "ranged" and operator.position_type == "RANGED")
                    or (effect.scope == "golden" and operator.golden)
                )
                if applies:
                    operator.bonds.append(effect)

    summon_placements: list[SimTokenPlacement] = []
    kjerag = next(
        (
            bond
            for bond in raw.get("bonds") or []
            if isinstance(bond, dict) and bond.get("id") == "kjeragShip"
        ),
        None,
    )
    if apply_effects and kjerag is not None:
        count = int(kjerag.get("count") or 0)
        kjerag_data = bonds_data.get("kjeragShip") or {}
        power = int((kjerag_data.get("bb") or {}).get("power_bond_char_cnt") or 0)
        if count >= power > 0:
            spawn = kjerag_giant_spawn(
                enemies_data,
                layers=float(kjerag.get("layers") or 0),
            )
            anchor = next(
                (
                    operator
                    for operator in operators
                    if not operator.is_token
                    and any(effect.source_id == "kjeragShip" for effect in operator.bonds)
                ),
                None,
            )
            if spawn is not None and anchor is not None:
                occupied = {operator.position.key() for operator in operators}
                for d_row, d_col in ((0, 1), (-1, 0), (1, 0), (0, -1)):
                    row = anchor.position.row + d_row
                    col = anchor.position.col + d_col
                    if row < 0 or col < 0 or f"{row},{col}" in occupied:
                        continue
                    anchor.start_tokens.append(spawn)
                    summon_placements.append(
                        SimTokenPlacement(
                            owner_operator_id=anchor.operator_id,
                            token_id=spawn.token_id,
                            position=GridPosition(row=row, col=col),
                        )
                    )
                    break

    sargon_spec = None
    sargon = next(
        (
            bond
            for bond in raw.get("bonds") or []
            if isinstance(bond, dict) and bond.get("id") == "sargonShip"
        ),
        None,
    )
    if apply_effects and sargon is not None:
        sargon_members = [
            operator.operator_id
            for operator in operators
            if not operator.is_token
            and any(effect.source_id == "sargonShip" for effect in operator.bonds)
        ]
        sargon_spec = sargon_bond_spec(
            bonds_data.get("sargonShip") or {},
            member_ids=sargon_members,
            layers=float(sargon.get("layers") or 0),
            count=int(sargon.get("count") or 0),
        )

    ursus_spec = None
    ursus = next(
        (
            bond
            for bond in raw.get("bonds") or []
            if isinstance(bond, dict) and bond.get("id") == "ursusShip"
        ),
        None,
    )
    if apply_effects and ursus is not None:
        ursus_members = [
            operator.operator_id
            for operator in operators
            if not operator.is_token
            and any(effect.source_id == "ursusShip" for effect in operator.bonds)
        ]
        ursus_spec = ursus_bond_spec(
            bonds_data.get("ursusShip") or {},
            member_ids=ursus_members,
            layers=float(ursus.get("layers") or 0),
            count=int(ursus.get("count") or 0),
        )

    doc_spec = None
    doc = next(
        (
            bond
            for bond in raw.get("bonds") or []
            if isinstance(bond, dict) and bond.get("id") == "docShip"
        ),
        None,
    )
    if apply_effects and doc is not None:
        doc_members = [
            operator.operator_id
            for operator in operators
            if not operator.is_token
            and any(effect.source_id == "docShip" for effect in operator.bonds)
        ]
        doc_spec = doc_bond_spec(
            bonds_data.get("docShip") or {},
            member_ids=doc_members,
            layers=float(doc.get("layers") or 0),
            count=int(doc.get("count") or 0),
        )

    band_id = str((raw.get("me") or {}).get("band") or "")
    band = bands_data.get(band_id)
    if apply_effects and isinstance(band, dict):
        effects = band_effects(band)
        for operator in operators:
            operator.band_effects.extend(effects)

    enemies: list[SimEnemy] = []
    for preview in raw.get("next_enemies") or []:
        if not isinstance(preview, dict):
            continue
        enemy_key = str(preview.get("key") or preview.get("id"))
        enemy_record = enemies_data.get(enemy_key) or {}
        stats = enemy_record.get("stats") or {}
        path = _lane_for_gate(lanes, preview.get("gate"))
        atk_value = float(preview.get("atk_now") or preview.get("atk") or stats.get("atk") or 0)
        enemy_hp = float(preview.get("hp_now") or preview.get("hp") or stats.get("maxHp") or 1)
        death_explosion, death_zone, death_spawns = enemy_death_effects(
            enemy_record, attack=atk_value
        )
        talent_bb = (enemy_record.get("talents") or {}).get("bb") or {}
        boom_interval, normal_hits = enemy_normal_attack_profile(enemy_record)
        normal_targets, normal_batch_max_target = enemy_normal_target_caps(enemy_record)
        enemies.append(
            SimEnemy(
                enemy_id=enemy_key,
                name=str(preview.get("name") or enemy_key),
                rank=str(enemy_record.get("rank") or "NORMAL").upper(),
                hp=enemy_hp,
                atk=atk_value,
                defense=float(preview.get("def") or stats.get("def") or 0),
                res=float(preview.get("res") or stats.get("res") or 0),
                element_res=float(preview.get("element_res") or stats.get("elementDmgRes") or 0),
                shields=enemy_shield_effects(enemy_record, max_hp=enemy_hp),
                weight=max(0, int(stats.get("massLevel") or 0)),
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
                unblockable=any(
                    "unblockable" in name for name in _immunity_names(enemy_record, stats)
                ),
                static_body=bool(enemy_record.get("staticBody")),
                no_displace=any(
                    "displace" in name for name in _immunity_names(enemy_record, stats)
                ),
                unbalance_immune=any(
                    "unbalance" in name for name in _immunity_names(enemy_record, stats)
                ),
                speed=float(preview.get("speed") or stats.get("moveSpeed") or 1),
                attack_interval=boom_interval or float(stats.get("bat") or 1.5),
                attack_windup=enemy_attack_timing(enemy_record)[0],
                attack_rest=enemy_attack_timing(enemy_record)[1],
                normal_hits=normal_hits,
                normal_targets=normal_targets,
                normal_batch_max_target=normal_batch_max_target,
                attack_element=enemy_normal_element(enemy_record)[0],
                attack_element_ratio=enemy_normal_element(enemy_record)[1],
                range_radius=float(preview.get("range_radius") or stats.get("rangeRadius") or 0),
                apply_way=str(
                    preview.get("apply_way") or enemy_record.get("applyWay") or "MELEE"
                ).upper(),
                damage_type=str(preview.get("dmg") or "phys"),
                damage_cap=max(0.0, float(stats.get("damageCap") or 0)),
                status_resist=max(
                    0.0,
                    min(1.0, float(stats.get("statusResist") or 0)),
                ),
                status_immunities=sorted(_immunity_names(enemy_record, stats)),
                spawn_at_s=float(preview.get("at_s") or 0),
                count=max(1, int(preview.get("count") or 1)),
                leak_damage=max(0, int(preview.get("boss_lp") or 1)),
                path=path,
                skills=enemy_skills(enemy_record),
                talents=enemy_talent_effects(enemy_record),
                **enemy_conditional_stats(enemy_record),
                modes=enemy_mode_effect(enemy_record),
                aura=enemy_aura_effect(enemy_record),
                stone=enemy_stone_effect(enemy_record),
                enhance=enemy_enhance_effect(enemy_record),
                triggerrage=enemy_triggerrage_effect(enemy_record),
                token_only=bool(enemy_record.get("tokenOnly")),
                confinement=enemy_confinement_effect(enemy_record),
                rebirth=enemy_rebirth_effect(enemy_record),
                revive=enemy_revive_effect(enemy_record),
                stack=enemy_stack_effect(enemy_record),
                charge=enemy_charge_effect(enemy_record),
                projectile_boom_zone=enemy_projectile_boom_effect(enemy_record),
                death_explosion=death_explosion,
                death_zone=death_zone,
                death_spawns=death_spawns,
            )
        )

    if not enemies:
        raise DataValidationError("observation has no next_enemies to simulate")

    catalog: dict[str, SimEnemy] = {}
    pending = [
        key
        for enemy in enemies
        for key in enemy_catalog_keys(enemies_data.get(enemy.enemy_id) or {})
    ]
    for _ in range(3):
        next_pending: list[str] = []
        for key in pending:
            if key in catalog or any(enemy.enemy_id == key for enemy in enemies):
                continue
            record = enemies_data.get(key)
            if not isinstance(record, dict):
                continue
            stats = record.get("stats") or {}
            attack = float(stats.get("atk") or 0)
            enemy_hp = float(stats.get("maxHp") or 1)
            explosion, zone, spawns = enemy_death_effects(record, attack=attack)
            talent_bb = (record.get("talents") or {}).get("bb") or {}
            boom_interval, normal_hits = enemy_normal_attack_profile(record)
            normal_targets, normal_batch_max_target = enemy_normal_target_caps(record)
            catalog[key] = SimEnemy(
                enemy_id=key,
                name=str(record.get("name") or key),
                rank=str(record.get("rank") or "NORMAL").upper(),
                hp=enemy_hp,
                atk=attack,
                defense=float(stats.get("def") or 0),
                res=float(stats.get("res") or 0),
                element_res=float(stats.get("elementDmgRes") or 0),
                shields=enemy_shield_effects(record, max_hp=enemy_hp),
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
                speed=float(stats.get("moveSpeed") or 1),
                attack_interval=boom_interval or float(stats.get("bat") or 1.5),
                normal_hits=normal_hits,
                normal_targets=normal_targets,
                normal_batch_max_target=normal_batch_max_target,
                apply_way=str(record.get("applyWay") or "MELEE").upper(),
                damage_type=str(stats.get("dmgType") or "phys"),
                path=list(enemies[0].path),
                skills=enemy_skills(record),
                talents=enemy_talent_effects(record),
                **enemy_conditional_stats(record),
                modes=enemy_mode_effect(record),
                aura=enemy_aura_effect(record),
                stone=enemy_stone_effect(record),
                enhance=enemy_enhance_effect(record),
                triggerrage=enemy_triggerrage_effect(record),
                token_only=bool(record.get("tokenOnly")),
                confinement=enemy_confinement_effect(record),
                rebirth=enemy_rebirth_effect(record),
                revive=enemy_revive_effect(record),
                stack=enemy_stack_effect(record),
                charge=enemy_charge_effect(record),
                projectile_boom_zone=enemy_projectile_boom_effect(record),
                death_explosion=explosion,
                death_zone=zone,
                death_spawns=spawns,
            )
            next_pending.extend(enemy_catalog_keys(record))
        pending = next_pending

    if not enemies:
        raise DataValidationError("observation has no next_enemies to simulate")

    me = raw.get("me") or {}
    return SimScenario(
        scenario_id=scenario_id,
        life=max(1, int(me.get("lp") or 1)),
        max_time_s=_max_time(config, mode_id, round_number),
        operators=operators,
        enemies=enemies,
        spawn_catalog=list(catalog.values()),
        summon_placements=summon_placements,
        sargon_bond=sargon_spec,
        ursus_bond=ursus_spec,
        doc_bond=doc_spec,
        notes=[
            f"built from stronghold observation mode={mode_id} round={round_number}",
            (
                "data-driven numeric talents/equipment/bonds/band and selected skill are loaded"
                if apply_effects
                else "baseline scenario: stored effects intentionally disabled"
            ),
            "enemy abilities, stuns, projectiles and map devices are not modeled",
        ],
    )


def build_scenario_from_files(
    observation_path: str | Path,
    data_dir: str | Path | None = None,
    *,
    scenario_id: str = "stronghold-live",
    apply_effects: bool = True,
) -> SimScenario:
    raw = _read_json(Path(observation_path))
    return build_scenario_from_observation(
        raw,
        data_dir,
        scenario_id=scenario_id,
        apply_effects=apply_effects,
    )


def melee_tiles_from_observation(raw: dict[str, Any]) -> list[GridPosition]:
    field = raw.get("field") or {}
    return [
        GridPosition(row=int(row), col=int(col)) for row, col in field.get("deploy_melee") or []
    ]
