from __future__ import annotations

from pathlib import Path

import pytest

from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.effects import enemy_skills
from ark_gamer.simulator.hooks import HookBus
from ark_gamer.simulator.scenario import SimEnemy, SimOperator, SimScenario

DATA = Path(__file__).resolve().parents[1] / ".external" / "Stronghold-Protocol" / "data"


def _path() -> list[GridPosition]:
    return [GridPosition(row=9, col=col) for col in range(10, 1, -1)]


def _operator() -> SimOperator:
    return SimOperator(
        operator_id="op",
        name="角峰",
        hp=5000,
        atk=0,
        defense=500,
        block=3,
        attack_interval=1.2,
        position=GridPosition(row=9, col=8),
        direction="RIGHT",
        range_tiles=[
            GridPosition(row=9, col=8),
            GridPosition(row=9, col=9),
            GridPosition(row=9, col=10),
        ],
    )


def _enemy(key: str, *, name: str = "") -> SimEnemy:
    return SimEnemy(
        enemy_id=key,
        name=name or key,
        hp=30000,
        atk=500,
        defense=250,
        res=30,
        speed=0.3,
        attack_interval=5.0,
        count=1,
        spawn_interval_s=0.0,
        path=_path(),
    )


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_bornbugs_summon_mapping() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    skills = enemy_skills(data.enemies["enemy_1321_wdarft"])
    assert len(skills) == 1
    assert skills[0].prefab_key == "BornBugs"
    assert skills[0].summon_key == "enemy_1269_nhfly"
    assert skills[0].summon_count == 3


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_bornbugs_spawns_three_children() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    parent = _enemy("enemy_1321_wdarft", name="枯朽萃聚使徒")
    parent.skills = enemy_skills(data.enemies["enemy_1321_wdarft"])
    child = _enemy("enemy_1269_nhfly", name="枯朽之种")
    child.hp = 100
    child.spawn_at_s = 999
    scenario = SimScenario(
        scenario_id="born-bugs",
        life=28,
        max_time_s=20,
        auto_cast_skills=False,
        operators=[_operator()],
        enemies=[parent],
        spawn_catalog=[child],
    )
    bus = HookBus()
    spawned = 0

    def on_spawn(event) -> None:
        nonlocal spawned
        if event.get("side") == "enemy":
            spawned += 1

    bus.on("spawn", on_spawn)
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7, hooks=bus)
    assert spawned >= 4  # the parent + 3 枯朽之种
    assert "enemy-skill:BornBugs" in result.applied_effects
