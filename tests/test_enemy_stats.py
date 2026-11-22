from __future__ import annotations

import pytest

from ark_gamer.errors import UnknownScalingKeyError
from ark_gamer.schemas.enemy import EnemyCatalog, EnemyContext
from ark_gamer.simulator.enemy_stats import (
    compute_effective_stats,
    effective_stats_as_rows,
    load_enemy_catalog,
    scaling_breakdown,
)


def test_normal_stats_are_base(catalog: EnemyCatalog) -> None:
    enemy = catalog.get_enemy("enemy.example.husk")
    stats = compute_effective_stats(enemy, catalog.profile)
    assert stats.hp == pytest.approx(1000)
    assert stats.atk == pytest.approx(100)
    assert stats.defense == pytest.approx(50)
    assert stats.res == pytest.approx(10)
    assert stats.attack_interval == pytest.approx(1.2)


def test_stacked_multipliers(catalog: EnemyCatalog) -> None:
    enemy = catalog.get_enemy("enemy.example.husk")
    stats = compute_effective_stats(
        enemy,
        catalog.profile,
        EnemyContext(
            difficulty="hard",
            mode="challenge",
            players=2,
            custom_multiplier=1.1,
        ),
    )
    assert stats.hp == pytest.approx(1000 * 1.25 * 1.2 * 1.5 * 1.1)
    assert stats.atk == pytest.approx(100 * 1.2 * 1.1 * 1.2 * 1.1)
    assert stats.defense == pytest.approx(50 * 1.1 * 1.1)
    assert stats.attack_interval == pytest.approx(1.2)
    assert stats.multipliers.hp == pytest.approx(2.475)


def test_absolute_override_wins_and_is_reported(catalog: EnemyCatalog) -> None:
    enemy = catalog.get_enemy("enemy.example.boss")
    stats = compute_effective_stats(
        enemy,
        catalog.profile,
        EnemyContext(difficulty="hard", players=4),
    )
    assert stats.hp == pytest.approx(5000)
    assert "hp" in stats.overrides_applied
    rows = {row["stat"]: row for row in effective_stats_as_rows(enemy, stats)}
    assert rows["hp"]["override"] == pytest.approx(5000)


def test_res_is_capped_at_100(catalog: EnemyCatalog) -> None:
    enemy = catalog.get_enemy("enemy.example.husk")
    stats = compute_effective_stats(
        enemy,
        catalog.profile,
        EnemyContext(custom_multiplier=20),
    )
    assert stats.res == pytest.approx(100)
    assert any("res" in note for note in stats.notes)


def test_unknown_scaling_key_is_explicit(catalog: EnemyCatalog) -> None:
    enemy = catalog.get_enemy("enemy.example.husk")
    with pytest.raises(UnknownScalingKeyError, match="unknown difficulty"):
        compute_effective_stats(enemy, catalog.profile, EnemyContext(difficulty="does-not-exist"))
    with pytest.raises(UnknownScalingKeyError, match="player-count"):
        compute_effective_stats(enemy, catalog.profile, EnemyContext(players=9))


def test_breakdown_contains_each_factor(catalog: EnemyCatalog) -> None:
    breakdown = scaling_breakdown(
        catalog.profile,
        EnemyContext(difficulty="hard", mode="challenge", players=2, custom_multiplier=1.1),
    )
    assert set(breakdown) >= {"difficulty", "mode", "players", "combined"}
    assert breakdown["combined"].hp == pytest.approx(2.475)


def test_catalog_loader_syncs_data_version(enemy_catalog_path) -> None:
    catalog = load_enemy_catalog(enemy_catalog_path)
    assert catalog.profile.data_version == catalog.data_version
