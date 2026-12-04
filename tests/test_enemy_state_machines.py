from __future__ import annotations

import pytest

from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator, _make_enemy_state
from ark_gamer.simulator.effects import (
    enemy_enhance_effect,
    enemy_stone_effect,
    enemy_triggerrage_effect,
)
from ark_gamer.simulator.hooks import HookBus
from ark_gamer.simulator.scenario import (
    SimEnemy,
    SimEnemyEnhance,
    SimEnemyRebirth,
    SimEnemyStone,
    SimEnemyTriggerRage,
    SimOperator,
    SimScenario,
)


def _operator(
    *,
    atk: float = 100,
    row: int = 0,
    col: int = 2,
    interval: float = 0.5,
) -> SimOperator:
    return SimOperator(
        operator_id="op",
        name="op",
        hp=1000,
        atk=atk,
        block=0,
        attack_interval=interval,
        position=GridPosition(row=row, col=col),
        range_tiles=[
            GridPosition(row=row, col=col),
            GridPosition(row=row, col=col + 1),
        ],
    )


def _enemy(enemy_id: str, **kwargs) -> SimEnemy:
    defaults = {
        "enemy_id": enemy_id,
        "hp": 100,
        "atk": 0,
        "defense": 0,
        "res": 0,
        "speed": 0.0,
        "count": 1,
        "path": [
            GridPosition(row=0, col=3),
            GridPosition(row=0, col=2),
        ],
    }
    defaults.update(kwargs)
    return SimEnemy(**defaults)


def _capture(bus: HookBus, fields: tuple[str, ...]) -> list[dict[str, float]]:
    snapshots: list[dict[str, float]] = []

    def on_tick(event) -> None:
        enemies = list(event.get("enemies") or [])
        if enemies:
            enemy = enemies[0]
            snapshots.append({name: getattr(enemy, name) for name in fields})

    bus.on("tick", on_tick)
    return snapshots


def test_enemy_stone_effect_parses_real_record() -> None:
    stone = enemy_stone_effect(
        {
            "key": "enemy_1172_dugago",
            "stats": {"rangeRadius": 1.6},
            "talents": {
                "bb": {
                    "stone.magic_resistance": 30,
                    "stone.def": 800,
                    "stone.duration": 10,
                }
            },
        }
    )
    assert stone is not None
    assert stone.duration == pytest.approx(10.0)
    assert stone.defense == pytest.approx(800.0)
    assert stone.res == pytest.approx(30.0)
    assert stone.flight_range == pytest.approx(1.6)
    assert stone.flight_damage_type == "arts"
    assert enemy_stone_effect({"talents": {"bb": {"stone.def": 800}}}) is None


def test_enemy_enhance_effect_parses_real_record() -> None:
    enhance = enemy_enhance_effect(
        {
            "talents": {
                "bb": {
                    "enhance.magic_resistance": 50,
                    "enhance.atk": 700,
                    "enhance.def": 1000,
                    "enhance.base_attack_time": -1.5,
                    "enhance.move_speed": 0.3,
                }
            }
        }
    )
    assert enhance is not None
    assert enhance.res_flat == pytest.approx(50.0)
    assert enhance.reborn_atk_flat == pytest.approx(700.0)
    assert enhance.reborn_def_flat == pytest.approx(1000.0)
    assert enhance.reborn_interval_delta == pytest.approx(-1.5)
    assert enhance.reborn_move_flat == pytest.approx(0.3)
    assert enemy_enhance_effect({"talents": {"bb": {"stone.def": 800}}}) is None


def test_enemy_triggerrage_effect_parses_variant_family() -> None:
    rage = enemy_triggerrage_effect(
        {
            "key": "enemy_1513_dekght_2",
            "talents": {
                "bb": {
                    "triggerrage.atk": 0.8,
                    "triggerrage.attack_speed": 100,
                    "triggerrage.move_speed": 1.5,
                }
            },
        }
    )
    assert rage is not None
    assert rage.atk_pct == pytest.approx(0.8)
    assert rage.attack_speed == pytest.approx(100.0)
    assert rage.move_speed_mult == pytest.approx(2.5)
    assert rage.partner_prefix == "enemy_1513_dekght"
    assert enemy_triggerrage_effect({"talents": {"bb": {"enhance.atk": 1}}}) is None


def test_stone_transform_restores_hp_then_becomes_flying_arts() -> None:
    bus = HookBus()
    snapshot = _capture(bus, ("stone_active", "stone_used"))
    flying: list[bool] = []

    def on_tick(event) -> None:
        enemies = list(event.get("enemies") or [])
        if enemies:
            flying.append(enemies[0].spec.flying)

    bus.on("tick", on_tick)
    scenario = SimScenario(
        scenario_id="stone",
        life=5,
        max_time_s=0.8,
        operators=[_operator(atk=500, interval=10.0)],
        enemies=[
            _enemy(
                "enemy_1172_dugago",
                stone=SimEnemyStone(duration=0.2, defense=800, res=30, flight_range=1.6),
            )
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=1, hooks=bus)
    assert "enemy:stone" in result.applied_effects
    assert "enemy:stone-expire" in result.applied_effects
    assert any(row["stone_active"] for row in snapshot)
    assert any(row["stone_used"] for row in snapshot)
    assert any(flying)


def test_enhance_applies_pre_rebirth_res_and_killer_form_stats() -> None:
    bus = HookBus()

    def on_tick(event) -> None:
        enemies = list(event.get("enemies") or [])
        if enemies:
            enemy = enemies[0]
            rows.append(
                (
                    enemy.res,
                    enemy.defense,
                    enemy.atk,
                    enemy.interval,
                    enemy.speed,
                    enemy.rebirth_used,
                )
            )

    rows: list[tuple[float, float, float, float, float, bool]] = []
    bus.on("tick", on_tick)
    enemy_spec = _enemy(
        "enemy_1516_jakill",
        hp=1500,
        atk=100,
        defense=100,
        res=20,
        speed=0.5,
        attack_interval=4.0,
        rebirth=SimEnemyRebirth(key="", hp_ratio=1.0),
        enhance=SimEnemyEnhance(
            res_flat=50,
            reborn_def_flat=1000,
            reborn_atk_flat=700,
            reborn_interval_delta=-1.5,
            reborn_move_flat=0.3,
        ),
    )
    initial = _make_enemy_state(enemy_spec, 0.0)
    assert initial.res == pytest.approx(70.0)
    scenario = SimScenario(
        scenario_id="enhance",
        life=5,
        max_time_s=0.15,
        operators=[_operator(atk=1000, interval=0.1)],
        enemies=[enemy_spec],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=1, hooks=bus)
    assert "enemy:enhance" in result.applied_effects
    killer = [row for row in rows if row[5]]
    assert killer
    res, defense, atk, interval, speed, _used = killer[-1]
    assert res == pytest.approx(20.0)
    assert defense == pytest.approx(1100.0)
    assert atk == pytest.approx(800.0)
    assert interval == pytest.approx(2.5)
    assert speed == pytest.approx(0.8)


def test_triggerrage_enrages_living_partner_after_death() -> None:
    bus = HookBus()
    survivor_states: list[tuple[bool, float, float, float]] = []

    def on_tick(event) -> None:
        for enemy in event.get("enemies") or []:
            if enemy.spec.enemy_id == "enemy_1513_dekght_2":
                survivor_states.append(
                    (
                        enemy.rage_active,
                        enemy.rage_atk_pct,
                        enemy.rage_move_mult,
                        enemy.interval,
                    )
                )

    bus.on("tick", on_tick)
    rage = SimEnemyTriggerRage(
        atk_pct=0.8,
        attack_speed=100,
        move_speed_mult=2.5,
        partner_prefix="enemy_1513_dekght",
    )
    scenario = SimScenario(
        scenario_id="triggerrage",
        life=5,
        max_time_s=0.4,
        operators=[_operator(atk=2000, interval=10.0)],
        enemies=[
            _enemy(
                "enemy_1513_dekght",
                hp=100,
                attack_interval=4.0,
                triggerrage=rage,
            ),
            _enemy(
                "enemy_1513_dekght_2",
                hp=1000,
                attack_interval=4.0,
                path=[
                    GridPosition(row=5, col=3),
                    GridPosition(row=5, col=2),
                ],
                triggerrage=rage,
            ),
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=1, hooks=bus)
    assert "enemy:triggerrage" in result.applied_effects
    assert survivor_states
    active, atk_pct, move_mult, interval = survivor_states[-1]
    assert active
    assert atk_pct == pytest.approx(0.8)
    assert move_mult == pytest.approx(2.5)
    assert interval == pytest.approx(2.0)
