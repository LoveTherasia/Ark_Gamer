from __future__ import annotations

import pytest

from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.hooks import HookBus
from ark_gamer.simulator.scenario import SimEnemy, SimOperator, SimScenario, SimSkill
from ark_gamer.simulator.timing import TICKS_PER_SECOND, frame_seconds, ticks_for_seconds


def _operator(*, interval: float = 1.2) -> SimOperator:
    return SimOperator(
        operator_id="op",
        name="op",
        hp=1000,
        atk=10,
        block=1,
        attack_interval=interval,
        position=GridPosition(row=0, col=1),
        range_tiles=[GridPosition(row=0, col=3)],
    )


def _enemy(**kwargs) -> SimEnemy:
    defaults = {
        "enemy_id": "enemy",
        "hp": 100000,
        "atk": 0,
        "speed": 0,
        "count": 1,
        "path": [
            GridPosition(row=0, col=3),
            GridPosition(row=0, col=2),
            GridPosition(row=0, col=1),
        ],
    }
    defaults.update(kwargs)
    return SimEnemy(**defaults)


def test_frame_rounding() -> None:
    assert TICKS_PER_SECOND == 30
    assert ticks_for_seconds(1.2) == 36
    assert ticks_for_seconds(1.25) == 38
    assert ticks_for_seconds(0.2) == 6
    assert frame_seconds(1.25) == pytest.approx(38 / 30)


def test_attack_times_are_frame_aligned() -> None:
    bus = HookBus()
    times: list[float] = []
    bus.on("after_attack", lambda event: times.append(event["time"]))
    scenario = SimScenario(
        scenario_id="timing-attack",
        life=5,
        max_time_s=3.7,
        operators=[_operator(interval=1.25)],
        enemies=[_enemy()],
    )
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert len(times) >= 3
    assert times[0] == 0.0
    assert times[1] == pytest.approx(38 / 30)
    assert times[2] == pytest.approx(76 / 30)


def test_enemy_fire_precedes_ally_and_projectile_impact_settles_before_tick() -> None:
    operator = _operator(interval=10)
    operator.atk = 10
    enemy = _enemy(
        hp=1000,
        atk=10,
        range_radius=3,
        apply_way="RANGED",
        attack_interval=10,
    )
    order: list[str] = []
    tick_state: list[tuple[float, float]] = []
    bus = HookBus()

    def on_damaged(event) -> None:
        source = event.get("source")
        spec = getattr(source, "spec", None)
        if spec is not None and hasattr(spec, "enemy_id"):
            order.append("enemy_damage")

    def on_tick(event) -> None:
        order.append("tick")
        if event["time"] == 0.0:
            tick_state.append((event["operators"][0].hp, event["enemies"][0].hp))

    bus.on("damaged", on_damaged)
    bus.on("after_attack", lambda event: order.append("ally_attack"))
    bus.on("projectile_fire", lambda event: order.append("enemy_fire"))
    bus.on("projectile_hit", lambda event: order.append("enemy_projectile_hit"))
    bus.on("tick", on_tick)
    scenario = SimScenario(
        scenario_id="frame-order",
        life=5,
        max_time_s=0.2,
        operators=[operator],
        enemies=[enemy],
    )
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert order.index("enemy_fire") < order.index("ally_attack")
    impact = order.index("enemy_projectile_hit")
    damage = order.index("enemy_damage")
    next_tick = order.index("tick", impact)
    assert impact < damage < next_tick
    assert tick_state
    operator_hp, enemy_hp = tick_state[0]
    assert operator_hp == 1000
    assert enemy_hp < 1000


def test_enemy_windup_and_projectile_land_on_frames() -> None:
    operator = _operator(interval=100)
    operator.hp = 10000
    operator.atk = 0
    enemy = _enemy(
        hp=1000,
        atk=100,
        range_radius=3,
        apply_way="RANGED",
        attack_interval=10,
        attack_windup=0.2,
    )
    strikes: list[int] = []
    frames: list[float] = []
    bus = HookBus()

    def on_damaged(event) -> None:
        source = event.get("source")
        spec = getattr(source, "spec", None)
        if spec is not None and hasattr(spec, "enemy_id"):
            strikes.append(len(frames))

    def on_tick(event) -> None:
        frames.append(event["time"])

    bus.on("damaged", on_damaged)
    bus.on("tick", on_tick)
    scenario = SimScenario(
        scenario_id="windup-frame",
        life=5,
        max_time_s=0.5,
        operators=[operator],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert strikes
    assert strikes[0] == 11
    assert frames[11] == pytest.approx(11 / 30)
    assert "projectile:enemy" in result.applied_effects
    assert "projectile:impact" in result.applied_effects


def test_enemy_windup_is_cancelled_by_stun() -> None:
    operator = _operator(interval=100)
    operator.atk = 0
    operator.skills = [
        SimSkill(
            skill_id="stun",
            name="stun",
            duration=0,
            sp_cost=0,
            init_sp=0,
            sp_type="INCREASE_WITH_TIME",
            runtime_kind="instant",
            stun_duration=0.3,
            active=True,
        )
    ]
    enemy = _enemy(
        hp=1000,
        atk=100,
        range_radius=3,
        apply_way="RANGED",
        attack_interval=10,
        attack_windup=0.5,
    )
    strikes: list[int] = []
    frames: list[float] = []
    bus = HookBus()

    def on_damaged(event) -> None:
        source = event.get("source")
        spec = getattr(source, "spec", None)
        if spec is not None and hasattr(spec, "enemy_id"):
            strikes.append(len(frames))

    def on_tick(event) -> None:
        frames.append(event["time"])

    bus.on("damaged", on_damaged)
    bus.on("tick", on_tick)
    scenario = SimScenario(
        scenario_id="windup-cancel",
        life=5,
        max_time_s=1.0,
        operators=[operator],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert "status:stun" in result.applied_effects
    assert strikes
    assert strikes[0] == 29
    assert frames[29] == pytest.approx(29 / 30)


def test_enemy_spawn_hook_fires_on_its_spawn_frame() -> None:
    operator = _operator(interval=100)
    operator.atk = 0
    enemy = _enemy(hp=1000, speed=0, spawn_at_s=0.2)
    spawned: list[int] = []
    frames: list[float] = []
    bus = HookBus()

    def on_spawn(event) -> None:
        if event["side"] == "enemy":
            spawned.append(len(frames))

    def on_tick(event) -> None:
        frames.append(event["time"])

    bus.on("spawn", on_spawn)
    bus.on("tick", on_tick)
    scenario = SimScenario(
        scenario_id="spawn-frame",
        life=5,
        max_time_s=0.3,
        operators=[operator],
        enemies=[enemy],
    )
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert spawned == [6]
    assert frames[6] == pytest.approx(0.2)


def test_skill_duration_ends_on_a_frame() -> None:
    operator = _operator(interval=100)
    operator.skills = [
        SimSkill(
            skill_id="skill",
            name="skill",
            duration=0.2,
            sp_cost=1,
            init_sp=1,
            sp_type="INCREASE_WITH_TIME",
            active=True,
        )
    ]
    operator.sp_recovery = 0
    bus = HookBus()
    ends: list[float] = []
    bus.on("skill_end", lambda event: ends.append(event["time"]))
    scenario = SimScenario(
        scenario_id="timing-skill",
        life=5,
        max_time_s=0.5,
        operators=[operator],
        enemies=[_enemy()],
    )
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert ends
    assert ends[0] == pytest.approx(0.2)
