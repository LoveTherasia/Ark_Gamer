from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import (
    DeterministicBattleSimulator,
    _enemy_attack_power,
    _make_enemy_state,
)
from ark_gamer.simulator.effect_coverage import _classify_enemy, _enemy_runtime_override
from ark_gamer.simulator.effects import (
    enemy_conditional_stats,
    enemy_enhance_effect,
    enemy_mode_effect,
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


ACT3_1_1_DATA = (
    Path(__file__).resolve().parents[1]
    / ".external"
    / "Stronghold-Protocol"
    / "data"
    / "versions"
    / "act3autochess-v3_1_1"
)


def _real_enemy(key: str) -> dict:
    path = ACT3_1_1_DATA / "enemies.json"
    if not path.exists():
        pytest.skip("Stronghold V3_1_1 data is not installed")
    records = json.loads(path.read_text(encoding="utf-8"))
    return records[key]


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


def test_translator_mode_forms_match_v3_1_1_record() -> None:
    raw = _real_enemy("enemy_10081_mpplai")
    modes = enemy_mode_effect(raw)
    assert modes is not None
    assert modes.phys_hits == 4
    assert modes.magic_hits == 4

    assert modes.physical is not None
    assert modes.physical.max_hp == pytest.approx(4000.0)
    assert modes.physical.atk == pytest.approx(500.0)
    assert modes.physical.defense == pytest.approx(250.0)
    assert modes.physical.res == pytest.approx(20.0)
    assert modes.physical.attack_interval == pytest.approx(1.3)
    assert modes.physical.move_speed == pytest.approx(-0.55)

    assert modes.arts is not None
    assert modes.arts.max_hp == pytest.approx(2000.0)
    assert modes.arts.atk == pytest.approx(300.0)
    assert modes.arts.defense == pytest.approx(200.0)
    assert modes.arts.res == pytest.approx(30.0)
    assert modes.arts.attack_interval == pytest.approx(3.0)
    assert modes.arts.move_speed == pytest.approx(-0.4)

    # 幽灵: every stat is 0, which keeps the base stats and only selects the
    # unblockable form.
    assert modes.blocked is not None
    assert modes.blocked.model_dump() == {
        "max_hp": 0.0,
        "atk": 0.0,
        "defense": 0.0,
        "res": 0.0,
        "attack_interval": 0.0,
        "move_speed": 0.0,
    }


def test_translator_mass_level_is_not_applied_by_the_mode_machine() -> None:
    raw = _real_enemy("enemy_10081_mpplai")
    assert raw["talents"]["bb"]["Mode_Fuchou_Passive.mass_level"] == 1
    assert raw["talents"]["bb"]["Mode_Shushi_Passive.mass_level"] == 1
    assert raw["talents"]["bb"]["Mode_Youling_Passive.mass_level"] == 0

    stripped = deepcopy(raw)
    for key in list(stripped["talents"]["bb"]):
        if key.endswith(".mass_level"):
            del stripped["talents"]["bb"][key]

    # The engine has no per-form weight delta (``SimEnemy.weight`` is static),
    # so mass_level must not change the parsed mode set.
    assert enemy_mode_effect(raw) == enemy_mode_effect(stripped)


def test_fuchou_anger_executes_half_hp_atk_layer() -> None:
    raw = _real_enemy("enemy_10081_mpplai")
    conditional = enemy_conditional_stats(raw)
    assert conditional["low_hp_atk_pct"] == pytest.approx(1.0)
    assert conditional["low_hp_atk_threshold"] == pytest.approx(0.5)

    spec = _enemy(
        "enemy_10081_mpplai",
        hp=1000,
        atk=500,
        low_hp_atk_pct=float(conditional["low_hp_atk_pct"]),
        low_hp_atk_threshold=float(conditional["low_hp_atk_threshold"]),
    )
    state = _make_enemy_state(spec, 0.0)
    state.hp = state.max_hp * 0.6
    assert _enemy_attack_power(state, 0.0) == pytest.approx(500.0)
    state.hp = state.max_hp * 0.49
    assert _enemy_attack_power(state, 0.0) == pytest.approx(1000.0)

    # A lone synthetic key must not invent the half-HP layer without the
    # Fuchou form block.
    assert enemy_conditional_stats({"talents": {"bb": {"Mode_Fuchou_Anger.atk": 1}}}) == {}


def test_sleeping_snow_switch_interval_is_not_a_boss_mode() -> None:
    raw = _real_enemy("enemy_9024_acsgnt")
    assert raw["talents"]["bb"]["SwitchMode.interval"] == 5

    # 覆雪坐定 → 覆雪苏醒 is a timed sit/awake state; the engine has no such
    # state, so no mode machine is invented and no conditional stat is applied.
    assert enemy_mode_effect(raw) is None
    assert enemy_conditional_stats(raw) == {}


def test_boss_form_key_coverage_does_not_fake_support() -> None:
    translator = _real_enemy("enemy_10081_mpplai")
    giant = _real_enemy("enemy_9024_acsgnt")
    cases = (
        (translator, "Mode_Fuchou_Anger.atk", "partial"),
        (translator, "Mode_Fuchou_Passive.mass_level", "unsupported"),
        (translator, "Mode_Shushi_Passive.mass_level", "unsupported"),
        (translator, "Mode_Youling_Passive.mass_level", "unsupported"),
        (giant, "SwitchMode.interval", "partial"),
    )
    for record, key, expected in cases:
        status = _enemy_runtime_override(record, key) or _classify_enemy(key)
        assert status == expected, key
