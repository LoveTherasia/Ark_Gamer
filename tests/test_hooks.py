from __future__ import annotations

from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.hooks import HookBus
from ark_gamer.simulator.scenario import SimEnemy, SimOperator, SimScenario


def _scenario() -> SimScenario:
    return SimScenario(
        scenario_id="hooks",
        life=5,
        max_time_s=0.1,
        operators=[
            SimOperator(
                operator_id="op",
                name="测试干员",
                hp=1000,
                atk=100,
                block=1,
                attack_interval=100,
                position=GridPosition(row=0, col=1),
                range_tiles=[
                    GridPosition(row=0, col=1),
                    GridPosition(row=0, col=2),
                    GridPosition(row=0, col=3),
                ],
            )
        ],
        enemies=[
            SimEnemy(
                enemy_id="enemy",
                hp=1000,
                atk=0,
                speed=0,
                count=1,
                path=[
                    GridPosition(row=0, col=3),
                    GridPosition(row=0, col=2),
                    GridPosition(row=0, col=1),
                ],
            )
        ],
    )


def test_hook_priority_and_owner_cleanup() -> None:
    bus = HookBus()
    calls: list[str] = []
    owner = object()
    bus.on("tick", lambda event: calls.append("low"), priority=0, owner=owner)
    bus.on("tick", lambda event: calls.append("high"), priority=10)
    bus.emit("tick")
    assert calls == ["high", "low"]
    bus.off_owner(owner)
    bus.emit("tick")
    assert calls == ["high", "low", "high"]


def test_before_damage_can_modify_amount() -> None:
    bus = HookBus()
    bus.on("before_damage", lambda event: event.__setitem__("amount", event["amount"] * 2))
    result = DeterministicBattleSimulator().simulate_scenario(_scenario(), hooks=bus)
    assert result.damage_by_type["phys"] == 200


def test_before_attack_can_cancel() -> None:
    bus = HookBus()
    bus.on("before_attack", lambda event: event.cancel())
    result = DeterministicBattleSimulator().simulate_scenario(_scenario(), hooks=bus)
    assert result.damage_by_type == {}
    assert result.surviving_enemies == 1


def test_skill_start_and_end_events_fire() -> None:
    from ark_gamer.simulator.scenario import SimSkill

    scenario = _scenario()
    scenario.max_time_s = 0.5
    scenario.operators[0].sp_recovery = 0
    scenario.operators[0].skills = [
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
    bus = HookBus()
    seen: list[str] = []
    bus.on("skill_start", lambda event: seen.append("start"))
    bus.on("skill_end", lambda event: seen.append("end"))
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert seen == ["start", "end"]


def test_release_event_fires_after_the_tick_that_removed_a_unit() -> None:
    bus = HookBus()
    events: list[str] = []
    bus.on("kill", lambda event: events.append("kill"))
    bus.on("release", lambda event: events.append(f"release:{event['side']}"))
    scenario = _scenario()
    scenario.enemies[0].hp = 50
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert events == ["kill", "release:enemy"]


def test_tick_and_spawn_events_fire() -> None:
    bus = HookBus()
    seen: list[str] = []
    bus.on("spawn", lambda event: seen.append(f"spawn:{event['side']}"))
    bus.on("tick", lambda event: seen.append("tick"))
    DeterministicBattleSimulator().simulate_scenario(_scenario(), hooks=bus)
    assert "spawn:operator" in seen
    assert "spawn:enemy" in seen
    assert "tick" in seen
