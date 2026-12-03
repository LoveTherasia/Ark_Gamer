from __future__ import annotations

from itertools import pairwise
from pathlib import Path

import pytest

from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import (
    DeterministicBattleSimulator,
    _apply_status,
    _enemy_target,
    _make_enemy_state,
    _make_operator_state,
)
from ark_gamer.simulator.effects import enemy_skills
from ark_gamer.simulator.hooks import HookBus
from ark_gamer.simulator.kits import OnHitStatus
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


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_shield_burst_grants_shield_then_bursts() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    raw = data.enemies["enemy_1517_xi"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_1517_xi", name="“自在”")
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.res = float(stats.get("res") or 0)
    enemy.speed = float(stats.get("moveSpeed") or 1)
    enemy.attack_interval = float(stats.get("bat") or 1.5)
    enemy.range_radius = float(stats.get("rangeRadius") or 0)
    enemy.apply_way = "RANGED"
    enemy.damage_type = "arts"
    enemy.skills = enemy_skills(raw)
    operator = _operator()
    operator.hp = 20000
    scenario = SimScenario(
        scenario_id="shield-burst",
        life=28,
        max_time_s=60,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    assert "enemy-skill:ShieldBurst" in result.applied_effects
    assert "enemy-skill:ShieldBurst:burst" in result.applied_effects


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_chimera_activates_and_pulses_aura() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    raw = data.enemies["enemy_1425_lrcmra"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_1425_lrcmra", name="孽罪奇美拉")
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.res = float(stats.get("res") or 0)
    enemy.speed = float(stats.get("moveSpeed") or 1)
    enemy.attack_interval = float(stats.get("bat") or 1.5)
    enemy.skills = enemy_skills(raw)
    operator = _operator()
    operator.atk = 500.0
    scenario = SimScenario(
        scenario_id="chimera",
        life=28,
        max_time_s=6,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    assert "boss:chimera:activate" in result.applied_effects
    assert "boss:chimera:aura" in result.applied_effects


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_rush_speeds_up_unblocked() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    raw = data.enemies["enemy_1539_reid"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_1539_reid", name="“复仇者”")
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.speed = float(stats.get("moveSpeed") or 1)
    enemy.attack_interval = float(stats.get("bat") or 1.5)
    enemy.skills = enemy_skills(raw)
    scenario = SimScenario(
        scenario_id="rush",
        life=28,
        max_time_s=5,
        auto_cast_skills=False,
        operators=[_operator()],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    assert "enemy-skill:Rush" in result.applied_effects


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_blink_moves_past_the_blocker() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    raw = data.enemies["enemy_1502_crowns"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_1502_crowns", name="弑君者")
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.speed = float(stats.get("moveSpeed") or 1)
    enemy.attack_interval = float(stats.get("bat") or 1.5)
    enemy.skills = enemy_skills(raw)
    scenario = SimScenario(
        scenario_id="blink",
        life=28,
        max_time_s=20,
        auto_cast_skills=False,
        operators=[_operator()],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    assert "enemy-skill:blink" in result.applied_effects


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_invisible_combat_parses_the_blocked_multiplier() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    skills = enemy_skills(data.enemies["enemy_1299_ymkilr"])
    assert skills[0].prefab_key == "InvisibleCombat"
    assert skills[0].atk_scale == 2.0


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_triple_attack_delayed_cross_hits() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    raw = data.enemies["enemy_1513_dekght_2"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_1513_dekght_2", name="凋零骑士")
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.speed = float(stats.get("moveSpeed") or 1)
    enemy.attack_interval = float(stats.get("bat") or 1.5)
    enemy.range_radius = float(stats.get("rangeRadius") or 0)
    enemy.skills = enemy_skills(raw)
    scenario = SimScenario(
        scenario_id="triple",
        life=28,
        max_time_s=28,
        auto_cast_skills=False,
        operators=[_operator()],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    assert "enemy-skill:TripleAttack:cast" in result.applied_effects
    assert "enemy-skill:delayed:hit" in result.applied_effects


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_charge_attack_delayed_cross_hits() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    raw = data.enemies["enemy_1513_dekght"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_1513_dekght", name="腐败骑士")
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.speed = float(stats.get("moveSpeed") or 1)
    enemy.attack_interval = float(stats.get("bat") or 1.5)
    enemy.skills = enemy_skills(raw)
    scenario = SimScenario(
        scenario_id="charge",
        life=28,
        max_time_s=30,
        auto_cast_skills=False,
        operators=[_operator()],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    assert "enemy-skill:ChargeAttack:cast" in result.applied_effects
    assert "enemy-skill:delayed:hit" in result.applied_effects


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_aoe_and_stun_attack_patterns_are_parsed() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    aoe = enemy_skills(data.enemies["enemy_1320_wdrrl_2"])[0]
    assert aoe.prefab_key == "AOEAttack"
    assert aoe.atk_scale == 1.5
    assert aoe.aoe_radius == 1.0
    assert aoe.aoe_ratio == 1.0

    stun = enemy_skills(data.enemies["enemy_2003_rockman"])[0]
    assert stun.prefab_key == "StunAttack"
    assert stun.atk_scale == 0.7
    assert stun.stun == 25.0


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_invisible_shield_hides_nearby_enemies() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    raw = data.enemies["enemy_1209_sfden"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_1209_sfden", name="清明")
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.speed = float(stats.get("moveSpeed") or 1)
    enemy.attack_interval = float(stats.get("bat") or 1.5)
    enemy.range_radius = float(stats.get("rangeRadius") or 0)
    enemy.skills = enemy_skills(raw)
    ally = _enemy("enemy_1209_sfden", name="清明")
    ally.spawn_at_s = 0
    scenario = SimScenario(
        scenario_id="invisible-shield",
        life=28,
        max_time_s=20,
        auto_cast_skills=False,
        operators=[_operator()],
        enemies=[enemy, ally],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    assert "enemy-skill:InvisibleShield" in result.applied_effects


def test_cannon_is_immune_to_control_during_the_barrage() -> None:
    from random import Random

    enemy = _enemy("enemy_cannon_test")
    state = _make_enemy_state(enemy, 0.0)
    state.cannon_until = 10.0
    events: set[str] = set()
    _apply_status(
        state,
        OnHitStatus(key="stun", duration=5.0),
        1.0,
        Random(0),
        events,
    )
    assert "status:immune:stun" in events
    assert state.stun_until <= 1.0


def test_polluted_ranged_attack_ignores_flying_targets() -> None:
    from ark_gamer.simulator.scenario import SimEnemySkill

    enemy = _enemy("enemy_polluted_test")
    enemy.range_radius = 2.2
    enemy.apply_way = "ALL"
    enemy.skills = [
        SimEnemySkill(
            skill_id="PollutedRangedAtk",
            prefab_key="PollutedRangedAtk",
            sp_cost=2,
        )
    ]
    state = _make_enemy_state(enemy, 0.0)
    flying = _operator()
    flying.flying = True
    assert _enemy_target(state, [_make_operator_state(flying)]) is None
    flying.flying = False
    assert _enemy_target(state, [_make_operator_state(flying)]) is not None


def test_stuncombat_uses_the_nth_normal_attack() -> None:
    from ark_gamer.simulator.scenario import SimEnemySkill

    enemy = _enemy("enemy_stun_test")
    enemy.skills = [
        SimEnemySkill(
            skill_id="stuncombat",
            prefab_key="stuncombat",
            sp_cost=2,
            stun=7.0,
        )
    ]
    state = _make_enemy_state(enemy, 0.0)
    assert state.stuncombat_every == 3
    assert state.stuncombat_duration == 7.0


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_death_eye_normal_attacks_attach_apoptosis() -> None:
    from ark_gamer.data import load_stronghold_data
    from ark_gamer.simulator.effects import enemy_normal_element

    data = load_stronghold_data(DATA)
    raw = data.enemies["enemy_1275_dwlock_2"]
    stats = raw.get("stats") or {}
    element, ratio = enemy_normal_element(raw)
    assert element == "apoptosis"
    assert ratio > 0
    enemy = _enemy("enemy_1275_dwlock_2", name="萨卡兹王庭军精锐术师")
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.res = float(stats.get("res") or 0)
    enemy.speed = float(stats.get("moveSpeed") or 1)
    enemy.attack_interval = float(stats.get("bat") or 1.5)
    enemy.range_radius = float(stats.get("rangeRadius") or 0)
    enemy.apply_way = "RANGED"
    enemy.damage_type = str(stats.get("dmgType") or "arts")
    enemy.attack_element = element
    enemy.attack_element_ratio = ratio
    enemy.skills = []
    scenario = SimScenario(
        scenario_id="deatheye-normal",
        life=28,
        max_time_s=12,
        auto_cast_skills=False,
        operators=[_operator()],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    assert "element:apoptosis" in result.applied_effects


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_death_eye_channels_and_bursts_apoptosis() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    raw = data.enemies["enemy_1275_dwlock_2"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_1275_dwlock_2", name="萨卡兹王庭军精锐术师")
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.res = float(stats.get("res") or 0)
    enemy.speed = float(stats.get("moveSpeed") or 1)
    enemy.attack_interval = float(stats.get("bat") or 1.5)
    enemy.range_radius = float(stats.get("rangeRadius") or 0)
    enemy.apply_way = "RANGED"
    enemy.damage_type = str(stats.get("dmgType") or "arts")
    enemy.skills = enemy_skills(raw)
    scenario = SimScenario(
        scenario_id="deatheye",
        life=28,
        max_time_s=25,
        auto_cast_skills=False,
        operators=[_operator()],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    assert "enemy-skill:DeathEye:cast" in result.applied_effects
    assert "enemy-skill:DeathEye:burst" in result.applied_effects
    assert "element:apoptosis" in result.applied_effects


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_cannon_barrage_hits_the_zone() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    raw = data.enemies["enemy_1273_stmgun_2"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_1273_stmgun_2", name="高准度伦蒂尼姆城防自行炮")
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.speed = float(stats.get("moveSpeed") or 1)
    enemy.attack_interval = float(stats.get("bat") or 1.5)
    enemy.range_radius = float(stats.get("rangeRadius") or 0)
    enemy.apply_way = "RANGED"
    enemy.skills = enemy_skills(raw)
    scenario = SimScenario(
        scenario_id="cannon",
        life=28,
        max_time_s=20,
        auto_cast_skills=False,
        operators=[_operator()],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    assert "enemy-skill:Cannon:cast" in result.applied_effects
    assert "enemy-skill:Cannon:shot" in result.applied_effects
    assert "enemy-skill:Cannon:end" in result.applied_effects


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_polluted_ranged_attack_leaves_a_zone() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    raw = data.enemies["enemy_1272_nhtank"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_1272_nhtank", name="萨卡兹枯朽战车")
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.speed = float(stats.get("moveSpeed") or 1)
    enemy.attack_interval = float(stats.get("bat") or 1.5)
    enemy.range_radius = float(stats.get("rangeRadius") or 0)
    enemy.apply_way = "ALL"
    enemy.skills = enemy_skills(raw)
    scenario = SimScenario(
        scenario_id="polluted",
        life=28,
        max_time_s=8,
        auto_cast_skills=False,
        operators=[_operator()],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    assert "enemy-skill:PollutedRangedAtk" in result.applied_effects
    assert "enemy-skill:PollutedRangedAtk:tick" in result.applied_effects


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_power_attack_attaches_erosion() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    raw = data.enemies["enemy_1183_mlasrt"]
    skills = enemy_skills(raw)
    assert skills[0].prefab_key == "PowerAttack"
    assert skills[0].element == "erosion"
    assert float(skills[0].bb.get("ep_damage_ratio") or 0) > 0
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_1183_mlasrt", name="无胄盟清扫小队")
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.speed = float(stats.get("moveSpeed") or 1)
    enemy.attack_interval = float(stats.get("bat") or 1.5)
    enemy.range_radius = float(stats.get("rangeRadius") or 0)
    enemy.apply_way = "RANGED"
    enemy.skills = skills
    scenario = SimScenario(
        scenario_id="erosion",
        life=28,
        max_time_s=30,
        auto_cast_skills=False,
        operators=[_operator()],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    assert "element:erosion" in result.applied_effects


def test_enemy_attack_timing_uses_the_clip() -> None:
    from ark_gamer.simulator.effects import enemy_attack_timing

    assert enemy_attack_timing({"attackAnim": {"dur": 1.0, "hit": 0.267}}) == (
        0.267,
        0.733,
    )
    assert enemy_attack_timing({}) == (0.0, 0.35)


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_seed_dives_and_self_destructs() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    raw = data.enemies["enemy_1269_nhfly"]
    stats = raw.get("stats") or {}
    seed = _enemy("enemy_1269_nhfly", name="枯朽之种")
    seed.hp = float(stats.get("maxHp") or 1)
    seed.atk = float(stats.get("atk") or 0)
    seed.defense = float(stats.get("def") or 0)
    seed.speed = float(stats.get("moveSpeed") or 1)
    seed.range_radius = float(stats.get("rangeRadius") or 0)
    seed.flying = True
    scenario = SimScenario(
        scenario_id="seed-dive",
        life=28,
        max_time_s=5,
        auto_cast_skills=False,
        operators=[_operator()],
        enemies=[seed],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    assert "enemy-skill:SeedDive" in result.applied_effects
    assert "enemy-skill:SeedDive:hit" in result.applied_effects
    unit = next(stats for stats in result.unit_stats if stats.side == "operator")
    assert unit.damage_taken > 0
    assert result.surviving_enemies == 0


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_boomb_drops_once_and_speeds_up() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    raw = data.enemies["enemy_1040_bombd"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_1040_bombd", name="暴鸰")
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.speed = float(stats.get("moveSpeed") or 1)
    enemy.attack_interval = float(stats.get("bat") or 1.5)
    enemy.range_radius = float(stats.get("rangeRadius") or 0)
    enemy.flying = True
    enemy.skills = enemy_skills(raw)
    scenario = SimScenario(
        scenario_id="boomb",
        life=28,
        max_time_s=6,
        auto_cast_skills=False,
        operators=[_operator()],
        enemies=[enemy],
    )
    bus = HookBus()
    speeds: list[float] = []

    def on_tick(event) -> None:
        enemies = event.get("enemies") or []
        if enemies:
            speeds.append(enemies[0].speed)

    bus.on("tick", on_tick)
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7, hooks=bus)
    assert "enemy-skill:boomb:cast" in result.applied_effects
    assert "enemy-skill:boomb:release" in result.applied_effects
    assert "enemy-skill:boomb:land" in result.applied_effects
    assert "enemy-skill:boomb:finish" in result.applied_effects
    assert max(speeds) > float(stats.get("moveSpeed") or 1)
    unit = next(stats for stats in result.unit_stats if stats.side == "operator")
    assert unit.damage_taken > 0  # 800 ATK minus the operator's DEF


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_cross_attack_aims_and_stuns() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    raw = data.enemies["enemy_1404_msnip"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_1404_msnip", name="重弩突袭者")
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.speed = float(stats.get("moveSpeed") or 1)
    enemy.attack_interval = float(stats.get("bat") or 1.5)
    enemy.skills = enemy_skills(raw)
    scenario = SimScenario(
        scenario_id="cross",
        life=28,
        max_time_s=15,
        auto_cast_skills=False,
        operators=[_operator()],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    assert "enemy-skill:CrossAttack:aim" in result.applied_effects
    assert "enemy-skill:CrossAttack:shot" in result.applied_effects
    assert "status:stun" in result.applied_effects


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_stun_does_not_cause_a_catch_up_attack_burst() -> None:
    """After a stun ends the unit fires once, then resumes its interval."""

    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    raw = data.enemies["enemy_1045_hammer"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_1045_hammer", name="粉碎攻坚手")
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.speed = float(stats.get("moveSpeed") or 1)
    enemy.attack_interval = float(stats.get("bat") or 1.5)
    enemy.attack_windup = float(((raw.get("attackAnim") or {}).get("hit")) or 0)
    enemy.skills = enemy_skills(raw)
    scenario = SimScenario(
        scenario_id="stun-burst",
        life=28,
        max_time_s=30,
        auto_cast_skills=False,
        operators=[_operator()],
        enemies=[enemy],
    )
    bus = HookBus()
    now = [0.0]
    attacks: list[float] = []

    def on_tick(event) -> None:
        now[0] = float(event.get("time") or 0.0)

    def on_attack(event) -> None:
        source = event.get("source")
        if getattr(getattr(source, "spec", None), "operator_id", None) == "op":
            attacks.append(now[0])

    bus.on("tick", on_tick)
    bus.on("before_attack", on_attack)
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7, hooks=bus)
    assert "status:stun" in result.applied_effects
    assert len(attacks) > 1
    gaps = [b - a for a, b in pairwise(attacks)]
    assert min(gaps) >= 0.5
