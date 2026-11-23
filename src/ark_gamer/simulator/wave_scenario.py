"""Build multi-operator, multi-route scenarios from real wave data."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from ..data.stronghold_data import StrongholdData, load_stronghold_data
from ..data.versions import resolve_mode_id
from ..errors import DataValidationError
from ..schemas.common import GridPosition
from .effects import (
    bond_effect,
    enemy_skills,
    enemy_talent_effects,
    select_skill,
    talent_effects,
)
from .enemy_generator import build_generated_wave, setup_match_waves
from .scenario import SimEnemy, SimOperator, SimScenario


def _expand_route(route: dict) -> list[GridPosition]:
    start = route.get("start")
    end = route.get("end")
    if not isinstance(start, list) or not isinstance(end, list):
        raise DataValidationError("wave route needs start/end")
    points = [start, *(route.get("checkpoints") or []), end]
    path: list[GridPosition] = []
    for index in range(len(points) - 1):
        row, col = int(points[index][0]), int(points[index][1])
        next_row, next_col = int(points[index + 1][0]), int(points[index + 1][1])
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
    return SimOperator(
        operator_id=chess_id,
        name=str(raw.get("name") or chess_id),
        hp=float(stats.get("maxHp") or 1),
        atk=float(stats.get("atk") or 0),
        defense=float(stats.get("def") or 0),
        res=float(stats.get("res") or 0),
        block=int(stats.get("blockCnt") or 0),
        attack_interval=float(stats.get("bat") or 1),
        damage_type=str(raw.get("dmgType") or "phys"),
        position=position,
        range_offsets=[(int(d_row), int(d_col)) for d_row, d_col in range_grid],
        direction=direction,
        sp_recovery=float(stats.get("spRecovery") or 1),
        skills=[skill] if skill is not None else [],
        talents=talent_effects(raw) if apply_effects else [],
    )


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
) -> SimScenario:
    data = load_stronghold_data(data_dir)
    resolved_mode = resolve_mode_id(data.config, mode_id, version=data.version)
    generated = None
    if match_seed is not None:
        setup = setup_match_waves(
            data,
            match_seed,
            mode_id=resolved_mode,
            solo=solo,
        )
        generated = build_generated_wave(data, setup, round_number)
        if generated.template_id:
            wave_id = generated.template_id
    wave = data.waves.get(wave_id)
    if not isinstance(wave, dict):
        raise DataValidationError(f"unknown wave id {wave_id}")
    routes = wave.get("routes") or []
    paths = [_expand_route(route) for route in routes if isinstance(route, dict)]
    if not any(len(path) >= 2 for path in paths):
        raise DataValidationError(f"wave {wave_id} has no usable routes")
    scale = _scale(data, resolved_mode, round_number)
    move_multiplier = float(wave.get("moveMultiplier") or 1)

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
        if len(path) < 2:
            continue
        raw = data.enemies.get(key)
        if not isinstance(raw, dict):
            continue
        stats = raw.get("stats") or {}
        flying = bool(raw.get("isFlyEnemy")) or str(stats.get("motion")) == "FLY"
        enemies.append(
            SimEnemy(
                enemy_id=key,
                name=str(raw.get("name") or key),
                hp=float(stats.get("maxHp") or 1) * scale["hp"],
                atk=float(stats.get("atk") or 0) * scale["atk"],
                defense=float(stats.get("def") or 0),
                res=float(stats.get("res") or 0),
                element_res=float(stats.get("elementDmgRes") or 0),
                speed=float(stats.get("moveSpeed") or 1) * scale["speed"] * move_multiplier,
                attack_interval=float(stats.get("bat") or 1.5),
                damage_type=str(stats.get("dmgType") or "phys"),
                flying=flying,
                spawn_at_s=spawn_at,
                spawn_interval_s=spawn_interval if spawn_interval > 0 else 0.5,
                count=count,
                leak_damage=max(0, int(stats.get("lpr") or 1)),
                path=path,
                skills=enemy_skills(raw),
                talents=enemy_talent_effects(raw),
            )
        )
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
            )
            if effect is None:
                continue
            for operator, (chess_id, _, _) in zip(operators, placements, strict=True):
                raw = data.chess.get(chess_id) or {}
                if bond_id in (raw.get("bonds") or []):
                    operator.bonds.append(effect)
    seed_note = f" match_seed={match_seed}" if match_seed is not None else ""
    seed_id = f"-seed{match_seed}" if match_seed is not None else ""
    pick_note = (
        f" pick={generated.pick.get('key') if generated and generated.pick else None}"
        if generated is not None
        else ""
    )
    return SimScenario(
        scenario_id=f"{wave_id}-{resolved_mode}-r{round_number}{seed_id}",
        life=life,
        max_time_s=float(wave.get("maxPlayTime") or 60),
        operators=operators,
        enemies=enemies,
        notes=[
            f"wave={wave_id} mode={resolved_mode} round={round_number} "
            f"version={data.version.version_id}{seed_note}{pick_note}",
            (
                "data-driven talents and default skills; active bond base tier applied"
                if apply_effects
                else "baseline scenario: stored effects intentionally disabled"
            ),
            "bond layers default to 0 unless bond_layers is supplied",
            "enemy abilities, stuns, projectiles and map devices are not modeled",
        ],
    )
