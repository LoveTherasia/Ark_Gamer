"""Deterministic enemy stat calculation from a versioned scaling profile."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..errors import UnknownScalingKeyError
from ..schemas.enemy import (
    EffectiveEnemyStats,
    EnemyCatalog,
    EnemyContext,
    EnemyDefinition,
    ScalingProfile,
    StatMultipliers,
    StatOverrides,
)

_COMBAT_STATS = ("hp", "atk", "defense", "res")


def load_enemy_catalog(path: str | Path) -> EnemyCatalog:
    catalog = EnemyCatalog.model_validate_json(Path(path).read_text(encoding="utf-8"))
    if catalog.profile.data_version == "unknown":
        catalog.profile.data_version = catalog.data_version
    return catalog


def _lookup_difficulty(profile: ScalingProfile, key: str) -> StatMultipliers:
    try:
        return profile.difficulty[key]
    except KeyError as exc:
        raise UnknownScalingKeyError(
            f"unknown difficulty {key!r}; known: {', '.join(sorted(profile.difficulty))}"
        ) from exc


def _lookup_mode(profile: ScalingProfile, key: str) -> StatMultipliers:
    try:
        return profile.mode[key]
    except KeyError as exc:
        raise UnknownScalingKeyError(
            f"unknown mode {key!r}; known: {', '.join(sorted(profile.mode))}"
        ) from exc


def _lookup_players(profile: ScalingProfile, players: int) -> StatMultipliers:
    try:
        return profile.players[players]
    except KeyError as exc:
        known = ", ".join(str(key) for key in sorted(profile.players))
        raise UnknownScalingKeyError(
            f"no player-count scaling for {players} players; known: {known}"
        ) from exc


def _lookup_round(profile: ScalingProfile, round_number: int) -> StatMultipliers:
    try:
        return profile.rounds[round_number]
    except KeyError as exc:
        known = ", ".join(str(key) for key in sorted(profile.rounds))
        raise UnknownScalingKeyError(
            f"no round scaling for round {round_number}; known: {known}"
        ) from exc


def _custom_multipliers(scalar: float) -> StatMultipliers:
    return StatMultipliers(hp=scalar, atk=scalar, defense=scalar, res=scalar)


def scaling_breakdown(
    profile: ScalingProfile,
    context: EnemyContext,
) -> dict[str, StatMultipliers]:
    """Return each factor and the combined factor for inspection in the CLI."""

    difficulty = _lookup_difficulty(profile, context.difficulty)
    mode = _lookup_mode(profile, context.mode)
    players = _lookup_players(profile, context.players)
    round_factor = (
        _lookup_round(profile, context.round)
        if context.round is not None and profile.rounds
        else StatMultipliers()
    )
    custom = _custom_multipliers(context.custom_multiplier)
    combined = difficulty.combined(mode, players, round_factor, profile.custom, custom)
    return {
        "difficulty": difficulty,
        "mode": mode,
        "players": players,
        "round": round_factor,
        "profile_custom": profile.custom,
        "request_custom": custom,
        "combined": combined,
    }


def _apply_override(
    base: float,
    multiplier: float,
    override: float | None,
) -> tuple[float, bool]:
    if override is not None:
        return override, True
    return base * multiplier, False


def compute_effective_stats(
    enemy: EnemyDefinition,
    profile: ScalingProfile,
    context: EnemyContext | None = None,
) -> EffectiveEnemyStats:
    """Compute the stats that actually take effect in the current context.

    Effective value = absolute override, otherwise base * every applicable
    multiplier. The custom request multiplier applies to HP/ATK/DEF/RES; it does
    not change attack interval or movement speed.
    """

    resolved_context = context or EnemyContext()
    factors = scaling_breakdown(profile, resolved_context)["combined"]
    overrides: StatOverrides = profile.overrides.get(enemy.enemy_id, StatOverrides())

    base = enemy.base
    hp, hp_override = _apply_override(base.hp, factors.hp, overrides.hp)
    atk, atk_override = _apply_override(base.atk, factors.atk, overrides.atk)
    defense, defense_override = _apply_override(base.defense, factors.defense, overrides.defense)
    res, res_override = _apply_override(base.res, factors.res, overrides.res)
    attack_interval, interval_override = _apply_override(
        base.attack_interval, factors.attack_interval, overrides.attack_interval
    )
    move_speed, speed_override = _apply_override(
        base.move_speed, factors.move_speed, overrides.move_speed
    )

    notes: list[str] = []
    if res > 100:
        res = 100.0
        notes.append("res clamped to 100")
    if hp <= 0:
        raise ValueError(f"effective hp for {enemy.enemy_id!r} must be positive")
    if attack_interval <= 0:
        raise ValueError(f"effective attack_interval for {enemy.enemy_id!r} must be positive")

    overrides_applied: list[str] = []
    for name, applied in (
        ("hp", hp_override),
        ("atk", atk_override),
        ("defense", defense_override),
        ("res", res_override),
        ("attack_interval", interval_override),
        ("move_speed", speed_override),
    ):
        if applied:
            overrides_applied.append(name)

    return EffectiveEnemyStats(
        enemy_id=enemy.enemy_id,
        name=enemy.name,
        hp=hp,
        atk=atk,
        defense=defense,
        res=res,
        attack_interval=attack_interval,
        move_speed=move_speed,
        block=base.block,
        weight=base.weight,
        tags=list(enemy.tags or base.tags),
        multipliers=factors,
        overrides_applied=overrides_applied,
        context=resolved_context,
        profile_id=profile.profile_id,
        data_version=profile.data_version,
        notes=notes,
    )


def effective_stats_as_rows(
    enemy: EnemyDefinition,
    stats: EffectiveEnemyStats,
) -> list[dict[str, Any]]:
    """Build display rows with base, multiplier, effective value, and override."""

    base = enemy.base
    overrides = {
        "hp": stats.hp if "hp" in stats.overrides_applied else None,
        "atk": stats.atk if "atk" in stats.overrides_applied else None,
        "defense": stats.defense if "defense" in stats.overrides_applied else None,
        "res": stats.res if "res" in stats.overrides_applied else None,
        "attack_interval": (
            stats.attack_interval if "attack_interval" in stats.overrides_applied else None
        ),
        "move_speed": (stats.move_speed if "move_speed" in stats.overrides_applied else None),
    }
    rows: list[dict[str, Any]] = []
    for name in (
        "hp",
        "atk",
        "defense",
        "res",
        "attack_interval",
        "move_speed",
    ):
        rows.append(
            {
                "stat": name,
                "base": getattr(base, name),
                "multiplier": getattr(stats.multipliers, name),
                "effective": getattr(stats, name),
                "override": overrides[name],
            }
        )
    return rows
