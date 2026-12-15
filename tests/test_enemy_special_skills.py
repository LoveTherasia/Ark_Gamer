from __future__ import annotations

import copy
import random
from itertools import pairwise
from pathlib import Path

import pytest

from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import (
    DeterministicBattleSimulator,
    _apply_enemy_buff,
    _apply_enemy_mode,
    _apply_post_damage_effects,
    _apply_status,
    _current_interval,
    _enemy_defense,
    _enemy_skill_targets,
    _enemy_target,
    _make_enemy_state,
    _make_operator_state,
    _record_enemy_mode_hit,
)
from ark_gamer.simulator.effects import (
    bond_effect,
    enemy_aura_effect,
    enemy_charge_effect,
    enemy_conditional_stats,
    enemy_death_effects,
    enemy_element_text_tokens,
    enemy_element_tokens,
    enemy_mode_effect,
    enemy_normal_element,
    enemy_passive_effect,
    enemy_shield_effects,
    enemy_skills,
    enemy_summon_rules,
    enemy_talent_effects,
    enemy_trait_effect,
)
from ark_gamer.simulator.hooks import HookBus
from ark_gamer.simulator.kits import OnHitStatus
from ark_gamer.simulator.scenario import (
    ModeStatSet,
    SimEnemy,
    SimEnemyDeathExplosion,
    SimEnemyDeathZone,
    SimEnemyModeSet,
    SimEnemySkill,
    SimOperator,
    SimScenario,
    SimSkill,
)

DATA = Path(__file__).resolve().parents[1] / ".external" / "Stronghold-Protocol" / "data"
VERSION_DATA = DATA / "versions" / "act3autochess-v3_1"
LATEST_VERSION_DATA = DATA / "versions" / "act3autochess-v3_1_1"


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


def _operator_at(
    operator_id: str,
    *,
    hp: float = 5000,
    row: int = 9,
    col: int = 8,
    aggro_seq: int = 0,
    atk: float = 0.0,
    defense: float = 500.0,
    range_tiles: list[GridPosition] | None = None,
) -> SimOperator:
    operator = _operator()
    operator.operator_id = operator_id
    operator.name = operator_id
    operator.hp = hp
    operator.atk = atk
    operator.defense = defense
    operator.position = GridPosition(row=row, col=col)
    operator.aggro_seq = aggro_seq
    operator.block = 0
    if range_tiles is not None:
        operator.range_tiles = range_tiles
    return operator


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


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_summon_prefabs_parse_counts_and_offset() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(VERSION_DATA)

    token = enemy_skills(data.enemies["enemy_1133_harchn"])[0]
    assert token.prefab_key == "SummonToken"
    assert token.summon_key == "enemy_1137_plasm"
    assert token.summon_count == 1
    assert token.summon_offset_bound == pytest.approx(0.0)

    squad = enemy_skills(data.enemies["enemy_9029_acfnc"])[0]
    assert squad.prefab_key == "SommonSquad"
    assert squad.summon_key == "enemy_9028_acfncb"
    assert squad.summon_count == 4

    net = enemy_skills(data.enemies["enemy_9035_acspider"])[0]
    assert net.prefab_key == "Net"
    assert net.summon_key == "enemy_9036_acweb"
    assert net.max_targets == 2
    assert net.batch_max_target == 4

    # A synthetic offset record exercises the general summon spread.
    offset = enemy_skills(
        {
            "skills": [
                {
                    "prefabKey": "Spawn",
                    "bb": {"cnt": 3, "offset_bound": 0.5},
                    "bbStr": {"enemy_key": "enemy_child"},
                }
            ]
        }
    )[0]
    assert offset.summon_offset_bound == pytest.approx(0.5)


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_net_drops_webs_on_target_tiles() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(VERSION_DATA)
    raw = data.enemies["enemy_9035_acspider"]
    parent = _enemy("enemy_9035_acspider", name="假想敌：茧")
    parent.hp = 20000
    parent.speed = 0.0
    parent.attack_interval = 0.5
    parent.apply_way = "RANGED"
    parent.range_radius = 3.0
    parent.skills = enemy_skills(raw)

    web = _enemy("enemy_9036_acweb", name="淤困之茧")
    web.hp = 20000
    web.speed = 0.0
    web.spawn_at_s = 999

    near = _operator_at("near", row=9, col=8, hp=5000)
    near.block = 3
    far = _operator_at("far", row=9, col=6, hp=3000)
    far.block = 0
    scenario = SimScenario(
        scenario_id="net-webs",
        life=28,
        max_time_s=20,
        auto_cast_skills=False,
        operators=[near, far],
        enemies=[parent],
        spawn_catalog=[web],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    assert "enemy-skill:Net" in result.applied_effects
    # The batch cap is 4 and max_targets is 2: both operators get a web on
    # their own tile, never on the caster.
    assert "enemy-summon:enemy_9036_acweb:9,8" in result.events
    assert "enemy-summon:enemy_9036_acweb:9,6" in result.events
    assert not any(
        event.startswith("enemy-summon:enemy_9036_acweb:9,10") for event in result.events
    )


def test_summon_offset_bound_spreads_children_around_caster() -> None:
    parent = _enemy("summon-offset-parent", name="召唤者")
    parent.hp = 5000
    parent.speed = 0.0
    parent.attack_interval = 0.1
    parent.apply_way = "RANGED"
    parent.range_radius = 3.0
    parent.skills = [
        SimEnemySkill(
            skill_id="spawn",
            prefab_key="Spawn",
            summon_key="enemy_child",
            summon_count=3,
            summon_offset_bound=0.5,
            init_cooldown=0.0,
        )
    ]
    child = _enemy("enemy_child", name="child")
    child.hp = 100
    child.speed = 0.0
    child.spawn_at_s = 999
    blocker = _operator_at("blocker", row=9, col=9, hp=5000)
    blocker.block = 3
    scenario = SimScenario(
        scenario_id="summon-offset",
        life=28,
        max_time_s=1,
        auto_cast_skills=False,
        operators=[blocker],
        enemies=[parent],
        spawn_catalog=[child],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    assert "enemy-summon:enemy_child:9,10" in result.events
    assert "enemy-summon:enemy_child:9.5,10" in result.events
    assert "enemy-summon:enemy_child:8.5,10" in result.events


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_branch_summon_uses_resolvable_enemy_key() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    # boss_summon_enemy has an enemy_key fallback, so the branch table is not
    # needed: the drone can be summoned directly.
    boss = enemy_skills(data.enemies["enemy_9013_acstmk"])
    branch = next(skill for skill in boss if skill.prefab_key == "2")
    assert branch.summon_key == "enemy_1005_yokai"

    # dslily_dstnta points at trap_* map entities, which this simulator does not
    # model; the skill stays without a summon target instead of inventing one.
    dslily = enemy_skills(data.enemies["enemy_1521_dslily"])
    tentacle = next(skill for skill in dslily if skill.prefab_key == "SummonTentac")
    assert tentacle.summon_key is None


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


def _multi_target_enemy(*, max_targets: int, batch_max_target: int = 0) -> SimEnemy:
    from ark_gamer.simulator.scenario import SimEnemySkill

    enemy = _enemy("enemy_multi_target", name="多目标测试")
    enemy.speed = 0.0
    enemy.attack_interval = 1.0
    enemy.range_radius = 3.0
    enemy.apply_way = "RANGED"
    enemy.damage_type = "phys"
    enemy.skills = [
        SimEnemySkill(
            skill_id="attackTwoTarget",
            prefab_key="attackTwoTarget",
            max_targets=max_targets,
            batch_max_target=batch_max_target,
            damage=100.0,
        )
    ]
    return enemy


def _stats_by_id(result) -> dict[str, float]:
    return {item.unit_id: item.damage_taken for item in result.unit_stats}


def test_enemy_skill_parser_reads_batch_max_target() -> None:
    skills = enemy_skills(
        {
            "skills": [
                {
                    "prefabKey": "Net",
                    "bb": {"max_target": 2, "batch_max_target": 4},
                }
            ]
        }
    )
    assert skills[0].max_targets == 2
    assert skills[0].batch_max_target == 4


def test_synthetic_attack_two_target_hits_two_operators() -> None:
    scenario = SimScenario(
        scenario_id="skill-multi-target",
        life=28,
        max_time_s=0.5,
        auto_cast_skills=False,
        operators=[
            _operator_at("op-a", hp=5000, col=8),
            _operator_at("op-b", hp=4000, col=9),
        ],
        enemies=[_multi_target_enemy(max_targets=2)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    damage = _stats_by_id(result)
    assert damage["operator:op-a"] > 0
    assert damage["operator:op-b"] > 0
    assert "enemy-skill:multi-target" in result.applied_effects


def test_enemy_skill_max_targets_cap_is_respected() -> None:
    scenario = SimScenario(
        scenario_id="skill-target-cap",
        life=28,
        max_time_s=0.5,
        auto_cast_skills=False,
        operators=[
            _operator_at("op-a", hp=5000, col=8),
            _operator_at("op-b", hp=4000, col=9),
            _operator_at("op-c", hp=3000, col=7),
        ],
        enemies=[_multi_target_enemy(max_targets=2)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    damage = _stats_by_id(result)
    assert damage["operator:op-a"] > 0
    assert damage["operator:op-b"] > 0
    assert damage.get("operator:op-c", 0.0) == 0


def test_enemy_skill_batch_cap_limits_targets() -> None:
    scenario = SimScenario(
        scenario_id="skill-batch-cap",
        life=28,
        max_time_s=0.5,
        auto_cast_skills=False,
        operators=[
            _operator_at("op-a", hp=5000, col=8),
            _operator_at("op-b", hp=4000, col=9),
            _operator_at("op-c", hp=3000, col=7),
        ],
        enemies=[_multi_target_enemy(max_targets=3, batch_max_target=2)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    damage = _stats_by_id(result)
    assert damage["operator:op-a"] > 0
    assert damage["operator:op-b"] > 0
    assert damage.get("operator:op-c", 0.0) == 0
    assert sum(value > 0 for value in damage.values()) == 2


def test_enemy_skill_target_selection_has_no_duplicates() -> None:
    from ark_gamer.simulator.scenario import SimEnemySkill

    enemy = _multi_target_enemy(max_targets=3)
    state = _make_enemy_state(enemy, 0.0)
    operators = [
        _make_operator_state(_operator_at("op-a", hp=5000, col=8)),
        _make_operator_state(_operator_at("op-b", hp=4000, col=9)),
    ]
    targets = _enemy_skill_targets(
        state,
        operators[0],
        SimEnemySkill(skill_id="fan-out", prefab_key="attackTwoTarget", max_targets=3),
        operators,
    )
    assert [target.spec.operator_id for target in targets] == ["op-a", "op-b"]
    assert len({id(target) for target in targets}) == len(targets)


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_element_token_inference_matches_mapped_erosion() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    element, ratio = enemy_normal_element(data.enemies["enemy_1161_tidmag"])
    assert element == "erosion"
    assert ratio == pytest.approx(0.8)


def _synthetic_element_enemy(
    key: str,
    token: str,
    *,
    ratio_key: str = "EpDamage.attack@ep_damage_ratio",
    ratio: float = 0.3,
) -> dict:
    return {
        "key": key,
        "abilities": [
            {
                "textRaw": f"攻击额外造成<$ba.dt.{token}>损伤</>",
                "descRaw": "",
            }
        ],
        "talents": {"bb": {ratio_key: ratio}},
        "skills": [],
    }


def test_element_token_inference_apoptosis() -> None:
    raw = _synthetic_element_enemy(
        "enemy_1225_dkmage",
        "apoptosis",
        ratio_key="epdamage.attack@ep_damage_ratio",
    )
    assert enemy_normal_element(raw) == ("apoptosis", pytest.approx(0.3))


def test_element_token_inference_neural_uses_passive_alias() -> None:
    raw = _synthetic_element_enemy(
        "enemy_9037_aceel",
        "neural",
        ratio_key="Passive.attack@ep_damage_ratio",
        ratio=0.4,
    )
    raw["skills"] = [
        {
            "prefabKey": "PowerAtk",
            "bb": {"atk_scale": 1.0, "ep_damage_ratio": 0.4},
        }
    ]
    assert enemy_normal_element(raw) == ("neural", pytest.approx(0.4))
    assert enemy_skills(raw)[0].element == "neural"


def test_element_token_inference_maps_burning_to_burn() -> None:
    raw = _synthetic_element_enemy(
        "enemy_synthetic_burning",
        "burning",
        ratio_key="fire.ep_damage_ratio",
        ratio=0.1,
    )
    assert enemy_normal_element(raw) == ("burn", pytest.approx(0.1))


def test_element_token_prefers_token_over_id_map() -> None:
    raw = _synthetic_element_enemy(
        "enemy_1161_tidmag",
        "neural",
        ratio_key="EpDamage.attack@ep_damage_ratio",
        ratio=0.5,
    )
    assert enemy_normal_element(raw) == ("neural", pytest.approx(0.5))


def test_element_token_without_ep_ratio_is_not_attached() -> None:
    raw = _synthetic_element_enemy("enemy_9007_acelem", "neural")
    raw["talents"] = {"bb": {}}
    assert enemy_normal_element(raw) == ("", 0.0)
    assert enemy_skills(raw) == []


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


def _run_and_capture(scenario, *, seed: int = 7):
    bus = HookBus()
    snapshot: dict[str, list] = {"operators": [], "enemies": []}

    def on_tick(event) -> None:
        snapshot["operators"] = list(event.get("operators") or [])
        snapshot["enemies"] = list(event.get("enemies") or [])

    bus.on("tick", on_tick)
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=seed, hooks=bus)
    return result, snapshot


def _by_id(states) -> dict[str, object]:
    result: dict[str, object] = {}
    for state in states:
        key = getattr(state.spec, "operator_id", "") or getattr(state.spec, "enemy_id", "")
        result[key] = state
    return result


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_flame_and_fire_parse_prefixed_duration_and_cooldown() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(DATA)
    flame = enemy_skills(data.enemies["enemy_1174_duholy"])[0]
    assert flame.prefab_key == "Flame"
    assert flame.duration == pytest.approx(7.0)
    assert flame.cooldown == pytest.approx(10.0)
    assert flame.applies_to == "operators"
    assert flame.zone is not None
    assert flame.zone.follow_source is True
    assert flame.zone.global_scope is False
    assert flame.zone.radius == pytest.approx(1.1)
    assert flame.zone.interval == pytest.approx(0.5)
    assert flame.zone.element == "burn"
    assert flame.zone.element_amount == pytest.approx(900.0)
    assert flame.zone.damage_low == pytest.approx(180.0)

    fire = enemy_skills(data.enemies["enemy_10034_cnvsax"])[0]
    assert fire.prefab_key == "fire"
    assert fire.duration == pytest.approx(10.6)
    assert fire.cooldown == pytest.approx(10.0)
    assert fire.zone is None


def test_synthetic_flame_and_fire_prefixed_keys() -> None:
    flame_raw = {
        "stats": {"atk": 500},
        "talents": {"bb": {"traitAbility.range_radius": 1.1}},
        "skills": [
            {
                "prefabKey": "Flame",
                "bb": {
                    "flame[cd].duration": 7,
                    "flame[cd].cooldown": 10,
                    "atk_scale": 0.2,
                    "ep_damage_ratio": 1,
                    "hit_interval": 0.5,
                },
            }
        ],
    }
    flame = enemy_skills(flame_raw)[0]
    assert flame.duration == pytest.approx(7.0)
    assert flame.cooldown == pytest.approx(10.0)
    assert flame.zone is not None
    assert flame.zone.damage_low == pytest.approx(100.0)
    assert flame.zone.element == "burn"

    fire_raw = {
        "skills": [
            {
                "prefabKey": "fire",
                "cooldown": 0,
                "bb": {
                    "fire[cd].duration": 10.6,
                    "fire[cd].cooldown": 10,
                    "atk_scale": 0.2,
                },
            }
        ]
    }
    fire = enemy_skills(fire_raw)[0]
    assert fire.duration == pytest.approx(10.6)
    assert fire.cooldown == pytest.approx(10.0)
    assert fire.zone is None


def test_acid_rain_builds_a_global_zone() -> None:
    raw = {
        "skills": [
            {
                "prefabKey": "AcidRain",
                "bb": {
                    "interval": 0.5,
                    "damage": 75,
                    "duration": 25,
                    "attack_speed": -50,
                },
            }
        ]
    }
    skill = enemy_skills(raw)[0]
    assert skill.applies_to == "operators"
    assert skill.duration == pytest.approx(25.0)
    assert skill.zone is not None
    assert skill.zone.global_scope is True
    assert skill.zone.interval == pytest.approx(0.5)
    assert skill.zone.damage_low == pytest.approx(75.0)
    assert skill.zone.attack_speed_debuff == pytest.approx(50.0)


def test_negative_blackboard_does_not_buff_the_enemy() -> None:
    enemy = _enemy("enemy_negative")
    state = _make_enemy_state(enemy, 0.0)
    base_atk = state.atk
    base_interval = state.interval
    skill = SimEnemySkill(
        skill_id="negative",
        prefab_key="UnknownDebuff",
        atk_pct=-0.5,
        attack_speed=-30,
        duration=15,
    )
    assert _apply_enemy_buff(state, skill, 0.0) is False
    assert state.atk == pytest.approx(base_atk)
    assert state.interval == pytest.approx(base_interval)


def test_positive_self_buff_is_unchanged() -> None:
    enemy = _enemy("enemy_positive")
    state = _make_enemy_state(enemy, 0.0)
    base_atk = state.atk
    base_interval = state.interval
    skill = SimEnemySkill(
        skill_id="positive",
        prefab_key="SelfBuff",
        atk_pct=0.5,
        attack_speed=30,
        duration=10,
    )
    assert _apply_enemy_buff(state, skill, 0.0) is True
    assert state.atk == pytest.approx(base_atk * 1.5)
    assert state.interval == pytest.approx(base_interval / 1.3)
    assert state.buff_atk_pct == pytest.approx(0.5)


def _debuff_enemy(*skills: SimEnemySkill) -> SimEnemy:
    enemy = _enemy("enemy_debuff", name="debuff")
    enemy.speed = 0.0
    enemy.atk = 0.0
    enemy.hp = 30000.0
    enemy.skills = list(skills)
    return enemy


def test_atk_des_weaken_debuffs_the_highest_atk_operator_only() -> None:
    enemy = _debuff_enemy(
        SimEnemySkill(
            skill_id="AtkDesWeaken",
            prefab_key="AtkDesWeaken",
            atk_pct=-0.5,
            duration=25,
            init_cooldown=0,
            cooldown=100,
        )
    )
    strong = _operator_at("strong", hp=5000, col=8)
    weak = _operator_at("weak", hp=5000, col=9)
    strong.atk = 1000.0
    weak.atk = 500.0
    scenario = SimScenario(
        scenario_id="atk-des-weaken",
        life=28,
        max_time_s=1.0,
        auto_cast_skills=False,
        operators=[strong, weak],
        enemies=[enemy],
    )
    result, snapshot = _run_and_capture(scenario)
    operators = _by_id(snapshot["operators"])
    enemies = _by_id(snapshot["enemies"])
    assert operators["strong"].atk_debuff_mult == pytest.approx(0.5)
    assert operators["weak"].atk_debuff_mult == pytest.approx(1.0)
    assert enemies["enemy_debuff"].atk == pytest.approx(0.0)
    assert enemies["enemy_debuff"].buff_attack_speed == 0.0
    assert "enemy-skill:AtkDesWeaken" in result.applied_effects


def test_roar_debuffs_operators_not_the_enemy() -> None:
    enemy = _debuff_enemy(
        SimEnemySkill(
            skill_id="Roar",
            prefab_key="Roar",
            attack_speed=-30,
            duration=15,
            init_cooldown=0,
            cooldown=100,
        )
    )
    one = _operator_at("one", hp=5000, col=8)
    two = _operator_at("two", hp=5000, col=9)
    scenario = SimScenario(
        scenario_id="roar",
        life=28,
        max_time_s=1.0,
        auto_cast_skills=False,
        operators=[one, two],
        enemies=[enemy],
    )
    result, snapshot = _run_and_capture(scenario)
    operators = _by_id(snapshot["operators"])
    state = _by_id(snapshot["enemies"])["enemy_debuff"]
    assert operators["one"].aspd_debuff == pytest.approx(30.0)
    assert operators["two"].aspd_debuff == pytest.approx(30.0)
    assert state.atk == pytest.approx(0.0)
    assert state.interval == pytest.approx(state.base_interval)
    assert "enemy-skill:Roar" in result.applied_effects


def test_acid_rain_is_global_true_damage_and_aspd() -> None:
    enemy = _debuff_enemy(
        SimEnemySkill(
            skill_id="AcidRain",
            prefab_key="AcidRain",
            duration=2,
            init_cooldown=0,
            cooldown=100,
            zone=SimEnemyDeathZone(
                radius=0.0,
                duration=2,
                interval=0.5,
                damage_low=75,
                damage_high=75,
                damage_type="true",
                attack_speed_debuff=50,
                global_scope=True,
            ),
        )
    )
    near = _operator_at("near", hp=5000, col=8)
    far = _operator_at("far", hp=5000, col=2)
    scenario = SimScenario(
        scenario_id="acid-rain",
        life=28,
        max_time_s=1.5,
        auto_cast_skills=False,
        operators=[near, far],
        enemies=[enemy],
    )
    result, snapshot = _run_and_capture(scenario)
    operators = _by_id(snapshot["operators"])
    for operator in (operators["near"], operators["far"]):
        assert operator.aspd_debuff == pytest.approx(50.0)
        assert operator.hp < 5000.0
    assert "enemy-skill:AcidRain:zone" in result.applied_effects
    assert "enemy:zone:aspd-debuff" in result.applied_effects
    damage = _stats_by_id(result)
    # 75 true damage per 0.5 s: both operators are hit regardless of distance.
    assert damage["operator:near"] == pytest.approx(damage["operator:far"])


def test_flame_zone_ticks_burn_on_nearby_operators() -> None:
    enemy = _debuff_enemy(
        SimEnemySkill(
            skill_id="Flame",
            prefab_key="Flame",
            duration=1.5,
            init_cooldown=0,
            cooldown=100,
            zone=SimEnemyDeathZone(
                radius=1.1,
                duration=1.5,
                interval=0.5,
                damage_low=100,
                damage_high=100,
                damage_type="arts",
                element="burn",
                element_amount=500,
                follow_source=True,
            ),
        )
    )
    near = _operator_at("near", hp=5000, col=9)
    far = _operator_at("far", hp=5000, col=2)
    scenario = SimScenario(
        scenario_id="flame",
        life=28,
        max_time_s=1.2,
        auto_cast_skills=False,
        operators=[near, far],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    damage = _stats_by_id(result)
    assert damage["operator:near"] > 0
    assert damage.get("operator:far", 0.0) == 0.0
    assert "enemy-skill:Flame:zone" in result.applied_effects
    assert "element:burn" in result.applied_effects


def test_fear_cage_debuffs_without_healing_the_enemy() -> None:
    enemy = _debuff_enemy(
        SimEnemySkill(
            skill_id="FearCage",
            prefab_key="FearCage",
            attack_speed=-70,
            max_targets=3,
            init_cooldown=0,
            cooldown=100,
            bb={"duration_s": 5, "hp_ratio": 0.3},
        )
    )
    enemy.hp = 1000.0
    operators = [_operator_at(f"op-{index}", hp=5000, col=8 + index) for index in range(4)]
    scenario = SimScenario(
        scenario_id="fear-cage",
        life=28,
        max_time_s=1.0,
        auto_cast_skills=False,
        operators=operators,
        enemies=[enemy],
    )
    result, snapshot = _run_and_capture(scenario)
    states = _by_id(snapshot["operators"])
    assert sum(state.aspd_debuff == pytest.approx(70.0) for state in states.values()) == 3
    assert _by_id(snapshot["enemies"])["enemy_debuff"].hp == pytest.approx(1000.0)
    assert "enemy-skill:FearCage:partial" in result.applied_effects


def test_fear_cage_parser_does_not_map_hp_ratio_to_heal() -> None:
    raw = {
        "skills": [
            {
                "prefabKey": "FearCage",
                "bb": {"max_target": 3, "attack_speed": -70, "hp_ratio": 0.3},
            }
        ]
    }
    skill = enemy_skills(raw)[0]
    assert skill.heal_ratio == 0.0
    assert skill.applies_to == "operators"


def test_sand_storm_weakens_lowest_max_hp_operator_and_neighbour() -> None:
    enemy = _debuff_enemy(
        SimEnemySkill(
            skill_id="SandStorm",
            prefab_key="SandStorm",
            atk_pct=-0.7,
            damage=70,
            duration=15,
            init_cooldown=0,
            cooldown=100,
        )
    )
    target = _operator_at("target", hp=3000, col=9)
    neighbour = _operator_at("neighbour", hp=5000, col=8)
    far = _operator_at("far", hp=6000, col=2)
    scenario = SimScenario(
        scenario_id="sand-storm",
        life=28,
        max_time_s=1.0,
        auto_cast_skills=False,
        operators=[target, neighbour, far],
        enemies=[enemy],
    )
    result, snapshot = _run_and_capture(scenario)
    operators = _by_id(snapshot["operators"])
    enemies = _by_id(snapshot["enemies"])
    assert operators["target"].atk_debuff_mult == pytest.approx(0.3)
    assert operators["neighbour"].atk_debuff_mult == pytest.approx(0.3)
    assert operators["far"].atk_debuff_mult == pytest.approx(1.0)
    assert operators["target"].dot_damage == pytest.approx(70.0)
    assert operators["target"].dot_damage_type == "arts"
    assert enemies["enemy_debuff"].atk == pytest.approx(0.0)
    assert "enemy-skill:SandStorm" in result.applied_effects


def test_bound_is_reported_as_unsupported() -> None:
    enemy = _debuff_enemy(
        SimEnemySkill(
            skill_id="Bound",
            prefab_key="Bound",
            init_cooldown=0,
            cooldown=100,
        )
    )
    operator = _operator_at("op", hp=5000, col=8)
    scenario = SimScenario(
        scenario_id="bound",
        life=28,
        max_time_s=1.0,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[enemy],
    )
    result, snapshot = _run_and_capture(scenario)
    assert "enemy-skill:Bound:unsupported" in result.applied_effects
    state = _by_id(snapshot["operators"])["op"]
    assert state.atk_debuff_mult == pytest.approx(1.0)
    assert state.aspd_debuff == pytest.approx(0.0)


def _prefab_enemy(*, atk: float, skills: list[dict]) -> SimEnemy:
    enemy = _enemy("enemy_prefab", name="prefab")
    enemy.speed = 0.0
    enemy.atk = atk
    enemy.hp = 30000.0
    enemy.defense = 0.0
    enemy.res = 0.0
    enemy.range_radius = 0.0
    enemy.apply_way = "MELEE"
    enemy.attack_interval = 999.0
    enemy.skills = enemy_skills({"stats": {"atk": atk}, "skills": skills})
    return enemy


def test_one_shot_prefabs_parse_their_blackboards() -> None:
    skills = enemy_skills(
        {
            "skills": [
                {"prefabKey": "DriftSand", "bb": {"damage": 800}},
                {"prefabKey": "C4", "bb": {"atk_scale": 1.8, "range_radius": 2.5}},
                {
                    "prefabKey": "CrossBomb",
                    "bb": {"projectile_range": 1.1, "times": 2, "atk_scale": 0.5},
                },
                {"prefabKey": "Bomb", "bb": {"atk_scale": 2, "projectile_range": 1.1}},
            ]
        }
    )
    parsed = {skill.prefab_key: skill for skill in skills}
    assert parsed["DriftSand"].damage == pytest.approx(800.0)
    assert parsed["C4"].atk_scale == pytest.approx(1.8)
    assert parsed["CrossBomb"].atk_scale == pytest.approx(0.5)
    assert parsed["CrossBomb"].hit_times == 2
    assert parsed["Bomb"].atk_scale == pytest.approx(2.0)


def test_drift_sand_hits_highest_max_hp_operator_plus_cross() -> None:
    enemy = _prefab_enemy(
        atk=0.0,
        skills=[
            {
                "prefabKey": "DriftSand",
                "cooldown": 15,
                "initCooldown": 0,
                "bb": {"damage": 800},
            }
        ],
    )
    high = _operator_at("high", hp=6000, row=9, col=8, defense=0)
    left = _operator_at("left", hp=3000, row=9, col=7, defense=0)
    up = _operator_at("up", hp=3000, row=8, col=8, defense=0)
    diagonal = _operator_at("diagonal", hp=3000, row=8, col=7, defense=0)
    scenario = SimScenario(
        scenario_id="drift-sand",
        life=28,
        max_time_s=1.0,
        auto_cast_skills=False,
        operators=[high, left, up, diagonal],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    damage = _stats_by_id(result)
    assert damage["operator:high"] == pytest.approx(800.0)
    assert damage["operator:left"] == pytest.approx(800.0)
    assert damage["operator:up"] == pytest.approx(800.0)
    assert damage.get("operator:diagonal", 0.0) == 0.0
    assert "enemy-skill:DriftSand:cast" in result.applied_effects


def test_c4_fuses_then_hits_radius_one() -> None:
    enemy = _prefab_enemy(
        atk=500.0,
        skills=[
            {
                "prefabKey": "C4",
                "cooldown": 20,
                "initCooldown": 0,
                "bb": {"atk_scale": 1.8, "range_radius": 2.5},
            }
        ],
    )
    target = _operator_at("target", hp=5000, row=9, col=9, defense=0)
    splash = _operator_at("splash", hp=5000, row=9, col=8, defense=0)
    outside = _operator_at("outside", hp=5000, row=9, col=7, defense=0)
    scenario = SimScenario(
        scenario_id="c4",
        life=28,
        max_time_s=1.5,
        auto_cast_skills=False,
        operators=[target, splash, outside],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    damage = _stats_by_id(result)
    assert damage["operator:target"] == pytest.approx(900.0)
    assert damage["operator:splash"] == pytest.approx(900.0)
    assert damage.get("operator:outside", 0.0) == 0.0
    assert "enemy-skill:C4:cast" in result.applied_effects
    assert "enemy-skill:C4:hit" in result.applied_effects


def test_cross_bomb_fires_two_half_atk_shots() -> None:
    enemy = _prefab_enemy(
        atk=400.0,
        skills=[
            {
                "prefabKey": "CrossBomb",
                "cooldown": 10,
                "initCooldown": 0,
                "bb": {"projectile_range": 1.1, "times": 2, "atk_scale": 0.5},
            }
        ],
    )
    aligned = _operator_at("aligned", hp=5000, row=9, col=9, defense=0)
    off_axis = _operator_at("off-axis", hp=5000, row=8, col=8, defense=0)
    scenario = SimScenario(
        scenario_id="cross-bomb",
        life=28,
        max_time_s=1.0,
        auto_cast_skills=False,
        operators=[aligned, off_axis],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    damage = _stats_by_id(result)
    # Two 0.5x ATK shots land on the aligned operator.
    assert damage["operator:aligned"] == pytest.approx(400.0)
    assert damage.get("operator:off-axis", 0.0) == 0.0
    assert "enemy-skill:CrossBomb:hit" in result.applied_effects
    assert "enemy-skill:CrossBomb:cast" in result.applied_effects


def test_bomb_fires_four_cardinal_bombs_once_on_first_damage() -> None:
    enemy = _prefab_enemy(
        atk=400.0,
        skills=[
            {
                "prefabKey": "Bomb",
                "cooldown": 0,
                "initCooldown": 0,
                "bb": {"atk_scale": 2, "projectile_range": 1.1},
            }
        ],
    )
    left = _operator_at(
        "left",
        hp=5000,
        row=9,
        col=9,
        defense=0,
        atk=200.0,
        range_tiles=[GridPosition(row=9, col=10)],
    )
    right = _operator_at("right", hp=5000, row=9, col=11, defense=0)
    up = _operator_at("up", hp=5000, row=8, col=10, defense=0)
    down = _operator_at("down", hp=5000, row=10, col=10, defense=0)
    scenario = SimScenario(
        scenario_id="bomb",
        life=28,
        max_time_s=2.0,
        auto_cast_skills=False,
        operators=[left, right, up, down],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    damage = _stats_by_id(result)
    for operator_id in ("left", "right", "up", "down"):
        assert damage[f"operator:{operator_id}"] == pytest.approx(800.0)
    # The volley is one-shot even though the enemy keeps taking damage.
    assert result.events.count("enemy-skill:Bomb:trigger") == 1
    assert "enemy-skill:Bomb:hit" in result.applied_effects


def test_one_shot_prefab_is_not_also_resolved_as_a_generic_hit() -> None:
    enemy = _prefab_enemy(
        atk=500.0,
        skills=[
            {
                "prefabKey": "C4",
                "cooldown": 20,
                "initCooldown": 100,
                "bb": {"atk_scale": 1.8, "range_radius": 2.5},
            }
        ],
    )
    enemy.apply_way = "RANGED"
    enemy.range_radius = 2.5
    enemy.attack_interval = 100.0
    operator = _operator_at("op", hp=5000, row=9, col=9, defense=0)
    scenario = SimScenario(
        scenario_id="c4-no-generic-hit",
        life=28,
        max_time_s=0.5,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    damage = _stats_by_id(result)
    # One plain 1.0x ATK hit; a generic 1.8x C4 strike would deal 900.
    assert damage["operator:op"] == pytest.approx(500.0)
    assert "enemy-skill:C4:cast" not in result.applied_effects


def _raw_enemy(key: str, *, speed: float = 0.0) -> SimEnemy:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(VERSION_DATA)
    raw = data.enemies[key]
    stats = raw.get("stats") or {}
    enemy = _enemy(key)
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.res = float(stats.get("res") or 0)
    enemy.speed = speed
    enemy.attack_interval = float(stats.get("bat") or 1.5)
    enemy.range_radius = float(stats.get("rangeRadius") or 0)
    enemy.damage_type = str(stats.get("dmgType") or "phys")
    enemy.aura = enemy_aura_effect(raw)
    enemy.trait = enemy_trait_effect(raw)
    enemy.passive = enemy_passive_effect(raw)
    enemy.talents = enemy_talent_effects(raw)
    return enemy


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_defup_aura_grants_nearby_enemy_defense() -> None:
    source = _raw_enemy("enemy_1017_defdrn")
    source.path = [GridPosition(row=9, col=8), GridPosition(row=9, col=7)]
    near = _enemy("near")
    near.defense = 100.0
    near.path = [GridPosition(row=9, col=9), GridPosition(row=9, col=8)]
    far = _enemy("far")
    far.defense = 100.0
    far.path = [GridPosition(row=9, col=3), GridPosition(row=9, col=2)]
    scenario = SimScenario(
        scenario_id="defup-aura",
        life=28,
        max_time_s=0.2,
        auto_cast_skills=False,
        operators=[],
        enemies=[source, near, far],
    )
    _, snapshot = _run_and_capture(scenario)
    states = _by_id(snapshot["enemies"])
    assert _enemy_defense(states["near"], 0.0) == pytest.approx(400.0)
    assert _enemy_defense(states["far"], 0.0) == pytest.approx(100.0)


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_frost_aura_slows_operators_inside_the_radius() -> None:
    enemy = _raw_enemy("enemy_1042_frostd")
    enemy.path = [GridPosition(row=9, col=8), GridPosition(row=9, col=7)]
    near = _operator_at("near", row=9, col=7)
    far = _operator_at("far", row=9, col=2)
    scenario = SimScenario(
        scenario_id="frost-aura",
        life=28,
        max_time_s=0.2,
        auto_cast_skills=False,
        operators=[near, far],
        enemies=[enemy],
    )
    _, snapshot = _run_and_capture(scenario)
    states = _by_id(snapshot["operators"])
    assert _current_interval(states["near"], 0.0) == pytest.approx(2.4)
    assert _current_interval(states["far"], 0.0) == pytest.approx(1.2)


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_partnered_traits_require_both_enemies() -> None:
    guard = _raw_enemy("enemy_1174_duholy")
    guard.path = [GridPosition(row=9, col=8), GridPosition(row=9, col=7)]
    blade = _raw_enemy("enemy_1175_dushdo_2")
    blade.path = [GridPosition(row=9, col=9), GridPosition(row=9, col=8)]
    operator = _operator_at("op", row=9, col=7)

    paired = SimScenario(
        scenario_id="trait-paired",
        life=28,
        max_time_s=0.2,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[guard, blade],
    )
    _, snapshot = _run_and_capture(paired)
    operators = _by_id(snapshot["operators"])
    enemies = _by_id(snapshot["enemies"])
    assert _current_interval(operators["op"], 0.0) == pytest.approx(1.2 / 0.7)
    assert enemies["enemy_1175_dushdo_2"].interval == pytest.approx(0.8)

    separated = SimScenario(
        scenario_id="trait-separated",
        life=28,
        max_time_s=0.2,
        auto_cast_skills=False,
        operators=[_operator_at("op", row=9, col=7)],
        enemies=[
            guard.model_copy(deep=True),
            blade.model_copy(
                update={"path": [GridPosition(row=2, col=2), GridPosition(row=2, col=1)]}
            ),
        ],
    )
    _, snapshot = _run_and_capture(separated)
    operators = _by_id(snapshot["operators"])
    enemies = _by_id(snapshot["enemies"])
    assert _current_interval(operators["op"], 0.0) == pytest.approx(1.2)
    assert enemies["enemy_1175_dushdo_2"].interval == pytest.approx(2.1)


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_nsbomb_pulses_every_two_point_five_seconds_while_unblocked() -> None:
    enemy = _raw_enemy("enemy_10147_nsbomb")
    enemy.path = [GridPosition(row=9, col=8), GridPosition(row=9, col=7)]
    operator = _operator_at("op", hp=5000, row=9, col=7, defense=0, atk=0)
    scenario = SimScenario(
        scenario_id="nsbomb-pulse",
        life=28,
        max_time_s=3.0,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    damage = _stats_by_id(result)
    # Pulses at t=0 and t=2.5, each 330 × 2 physical against 0 DEF.
    assert damage["operator:op"] == pytest.approx(1320.0)


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_nscola_ramps_speed_and_loses_hp_every_second() -> None:
    enemy = _raw_enemy("enemy_10146_nscola", speed=0.3)
    enemy.path = _path()
    operator = _operator_at("op", hp=5000, row=1, col=1, defense=0, atk=0)
    scenario = SimScenario(
        scenario_id="nscola-ramp",
        life=28,
        max_time_s=3.05,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[enemy],
    )
    _, snapshot = _run_and_capture(scenario)
    states = _by_id(snapshot["enemies"])
    state = states["enemy_10146_nscola"]
    # +0.3 every 0.5 s for 3 s.
    assert state.speed == pytest.approx(2.1)
    # 120 HP/s self damage.
    assert state.hp == pytest.approx(5000.0 - 360.0, rel=0.02)


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_dseed_loses_ten_percent_max_hp_per_second() -> None:
    enemy = _raw_enemy("enemy_1367_dseed")
    enemy.path = [GridPosition(row=9, col=8), GridPosition(row=9, col=7)]
    operator = _operator_at("op", hp=5000, row=1, col=1, defense=0, atk=0)
    scenario = SimScenario(
        scenario_id="dseed-decay",
        life=28,
        max_time_s=2.0,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[enemy],
    )
    _, snapshot = _run_and_capture(scenario)
    state = _by_id(snapshot["enemies"])["enemy_1367_dseed"]
    assert state.hp == pytest.approx(2400.0, rel=0.02)


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_wlfmster_has_constant_damage_resistance() -> None:
    enemy = _raw_enemy("enemy_1535_wlfmster")
    enemy.path = [GridPosition(row=9, col=8), GridPosition(row=9, col=7)]
    operator = _operator_at("op", hp=5000, row=1, col=1, defense=0, atk=0)
    scenario = SimScenario(
        scenario_id="wlfmster-dr",
        life=28,
        max_time_s=0.2,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[enemy],
    )
    _, snapshot = _run_and_capture(scenario)
    state = _by_id(snapshot["enemies"])["enemy_1535_wlfmster"]
    assert state.damage_taken_mult == pytest.approx(0.7)


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_mousek_shield_grants_self_defense_while_alive() -> None:
    enemy = _raw_enemy("enemy_1509_mousek")
    enemy.path = [GridPosition(row=9, col=8), GridPosition(row=9, col=7)]
    enemy.shields = enemy_shield_effects(
        {"talents": {"bb": {"shield.dynamic": 4667, "defup.def": 3000}}},
        max_hp=enemy.hp,
    )
    operator = _operator_at("op", hp=5000, row=1, col=1, defense=0, atk=0)
    scenario = SimScenario(
        scenario_id="mousek-shield-def",
        life=28,
        max_time_s=0.2,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[enemy],
    )
    _, snapshot = _run_and_capture(scenario)
    state = _by_id(snapshot["enemies"])["enemy_1509_mousek"]
    assert _enemy_defense(state, 0.0) == pytest.approx(3350.0)


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_tumor_slows_the_blocking_operator() -> None:
    enemy = _raw_enemy("enemy_1138_tumor")
    enemy.path = [GridPosition(row=9, col=8), GridPosition(row=9, col=7)]
    operator = _operator_at("op", hp=5000, row=9, col=8, defense=0, atk=0)
    operator.block = 3
    scenario = SimScenario(
        scenario_id="tumor-block",
        life=28,
        max_time_s=0.5,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[enemy],
    )
    _, snapshot = _run_and_capture(scenario)
    state = _by_id(snapshot["operators"])["op"]
    assert state.aspd_debuff == pytest.approx(80.0)


def test_death_boom_cold_rides_the_blast_path() -> None:
    explosion, _, _ = enemy_death_effects(
        {"talents": {"bb": {"boom.atk_scale": 1.0, "boom.cold": 4}}},
        attack=500.0,
    )
    assert explosion is not None
    assert explosion.cold == pytest.approx(4.0)
    assert explosion.damage == pytest.approx(500.0)

    enemy = _enemy("enemy_1191_krgrg")
    enemy.hp = 10.0
    enemy.speed = 0.0
    enemy.path = [GridPosition(row=9, col=7), GridPosition(row=9, col=8)]
    enemy.death_explosion = explosion
    operator = _operator_at(
        "op",
        row=9,
        col=6,
        atk=100.0,
        range_tiles=[GridPosition(row=9, col=6), GridPosition(row=9, col=7)],
    )
    operator.attack_interval = 0.05
    scenario = SimScenario(
        scenario_id="death-boom-cold",
        life=5,
        max_time_s=0.5,
        operators=[operator],
        enemies=[enemy],
    )
    result, _ = _run_and_capture(scenario)
    assert "enemy:death-explosion" in result.applied_effects
    assert "status:cold" in result.applied_effects


@pytest.mark.skipif(
    not LATEST_VERSION_DATA.exists(), reason="Stronghold V3_1_1 data is not installed"
)
def test_dead_boom_interval_real_records_are_teapot_only() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(LATEST_VERSION_DATA)
    users = {
        key: (raw.get("talents") or {}).get("bb") or {}
        for key, raw in data.enemies.items()
        if "DeadBoom.interval" in ((raw.get("talents") or {}).get("bb") or {})
    }
    assert set(users) == {"enemy_1203_sfhu", "enemy_1203_sfhu_2"}
    for key, base_cut in (("enemy_1203_sfhu", 40.0), ("enemy_1203_sfhu_2", 50.0)):
        bb = users[key]
        assert bb["DeadBoom.interval"] == 3
        assert bb["DeadBoom.attack_speed_add"] == 0
        explosion, _zone, _spawns = enemy_death_effects(data.enemies[key], attack=280.0)
        assert explosion is not None
        assert explosion.attack_speed_debuff == pytest.approx(base_cut)
        assert explosion.debuff_duration == pytest.approx(15.0)


@pytest.mark.skipif(
    not LATEST_VERSION_DATA.exists(), reason="Stronghold V3_1_1 data is not installed"
)
def test_dead_boom_interval_ticks_do_not_add_extra_layers() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(LATEST_VERSION_DATA)
    raw = data.enemies["enemy_1203_sfhu"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_1203_sfhu", name="烹泉")
    enemy.hp = 10.0
    enemy.atk = float(stats.get("atk") or 0.0)
    enemy.defense = float(stats.get("def") or 0.0)
    enemy.res = float(stats.get("res") or 0.0)
    enemy.speed = 0.0
    enemy.path = [GridPosition(row=9, col=7), GridPosition(row=9, col=8)]
    explosion, _zone, _spawns = enemy_death_effects(raw, attack=enemy.atk)
    assert explosion is not None
    enemy.death_explosion = explosion

    # Keeps the simulation alive after the teapot dies so the full 15 s
    # debuff lifetime and its expiry can be observed.
    dummy = _enemy("dummy")
    dummy.hp = 1_000_000.0
    dummy.atk = 0.0
    dummy.speed = 0.0
    dummy.path = [GridPosition(row=0, col=0), GridPosition(row=0, col=1)]

    operator = _operator_at(
        "op",
        hp=5000,
        row=9,
        col=6,
        atk=100.0,
        range_tiles=[
            GridPosition(row=9, col=6),
            GridPosition(row=9, col=7),
            GridPosition(row=9, col=8),
        ],
    )
    operator.attack_interval = 0.05
    scenario = SimScenario(
        scenario_id="dead-boom-interval",
        life=28,
        max_time_s=18.0,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[enemy, dummy],
    )

    timeline: list[tuple[float, float, float, float, float]] = []
    bus = HookBus()

    def on_tick(event) -> None:
        time_s = float(event["time"])
        for state in event.get("operators") or []:
            if state.spec.operator_id == "op":
                timeline.append(
                    (
                        time_s,
                        state.aspd_debuff,
                        state.aspd_debuff_until,
                        _current_interval(state, time_s),
                        state.interval,
                    )
                )

    bus.on("tick", on_tick)
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7, hooks=bus)

    assert "enemy:death-explosion" in result.applied_effects
    assert "status:aspd-down" in result.applied_effects
    active = [row for row in timeline if row[0] + 1e-9 < row[2] and row[1] > 0]
    assert active
    # interval=3 never raises the cut: attack_speed_add is 0 in the data, so
    # the extra tick is inert and the blast keeps its single -40 layer.
    assert all(row[1] == pytest.approx(40.0) for row in active)
    first = active[0]
    assert first[2] - first[0] == pytest.approx(15.0, abs=0.25)
    assert first[3] > first[4]
    expired = [row for row in timeline if row[0] > first[2] + 0.5]
    assert expired
    assert expired[-1][3] == pytest.approx(expired[-1][4])


def test_dead_boom_repeated_blasts_share_one_capped_slot() -> None:
    def teapot(key: str, cut: float, hp: float, *, spawn_at: float = 0.0) -> SimEnemy:
        enemy = _enemy(key, name=key)
        enemy.hp = hp
        enemy.atk = 0.0
        enemy.defense = 0.0
        enemy.speed = 0.0
        enemy.spawn_at_s = spawn_at
        enemy.path = [GridPosition(row=9, col=7), GridPosition(row=9, col=8)]
        enemy.death_explosion = SimEnemyDeathExplosion(
            radius=2.0,
            damage=0.0,
            damage_type="arts",
            attack_speed_debuff=cut,
            debuff_duration=15.0,
        )
        return enemy

    first = teapot("first", 40.0, 1.0)
    # The stronger blast lands 5 s later, after the first layer is already up.
    second = teapot("second", 50.0, 1.0, spawn_at=5.0)
    dummy = _enemy("dummy")
    dummy.hp = 1_000_000.0
    dummy.atk = 0.0
    dummy.speed = 0.0
    dummy.path = [GridPosition(row=0, col=0), GridPosition(row=0, col=1)]

    operator = _operator_at(
        "op",
        hp=5000,
        row=9,
        col=6,
        atk=100.0,
        range_tiles=[
            GridPosition(row=9, col=6),
            GridPosition(row=9, col=7),
            GridPosition(row=9, col=8),
        ],
    )
    operator.attack_interval = 0.05
    scenario = SimScenario(
        scenario_id="dead-boom-stacking",
        life=28,
        max_time_s=8.0,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[first, second, dummy],
    )

    timeline: list[tuple[float, float, float]] = []
    bus = HookBus()

    def on_tick(event) -> None:
        time_s = float(event["time"])
        for state in event.get("operators") or []:
            if state.spec.operator_id == "op" and state.aspd_debuff > 0:
                timeline.append((time_s, state.aspd_debuff, state.aspd_debuff_until))

    bus.on("tick", on_tick)
    DeterministicBattleSimulator().simulate_scenario(scenario, seed=7, hooks=bus)

    assert timeline
    # PRTS says layers stack independently; the engine has one slot, so the
    # second blast only refreshes the expiry and keeps the stronger magnitude.
    assert max(row[1] for row in timeline) == pytest.approx(50.0)
    assert all(row[1] <= 50.0 + 1e-9 for row in timeline)
    assert 14.5 < timeline[0][2] < 15.5
    assert 19.5 < max(row[2] for row in timeline) < 20.5


def test_enemy_bleeding_on_hit_dot_uses_duration_and_interval() -> None:
    enemy = _enemy("enemy_1270_nhstlk", name="逐腐兽")
    enemy.hp = 5000.0
    enemy.atk = 100.0
    enemy.defense = 0.0
    enemy.speed = 0.0
    enemy.attack_interval = 0.5
    enemy.range_radius = 3.0
    enemy.apply_way = "RANGED"
    enemy.damage_type = "phys"
    enemy.talents = enemy_talent_effects(
        {
            "talents": {
                "bb": {
                    "Bleeding.attack@bleeding_damage": 100.0,
                    "Bleeding.attack@duration": 10.0,
                    "Bleeding.interval": 0.5,
                }
            }
        }
    )
    scenario = SimScenario(
        scenario_id="bleeding-on-hit",
        life=28,
        max_time_s=2.0,
        auto_cast_skills=False,
        operators=[_operator_at("op", hp=5000, col=8, defense=0)],
        enemies=[enemy],
    )
    result, snapshot = _run_and_capture(scenario)
    state = _by_id(snapshot["operators"])["op"]
    assert state.dot_damage == pytest.approx(100.0)
    assert state.dot_interval == pytest.approx(0.5)
    assert state.dot_until > 0
    assert "status:bleeding" in result.applied_effects


def test_enemy_bleeding_hp_ratio_drains_its_own_hp_every_interval() -> None:
    enemy = _enemy("enemy_9025_aclts", name="“一个小节”")
    enemy.hp = 1000.0
    enemy.atk = 0.0
    enemy.speed = 0.0
    enemy.talents = enemy_talent_effects(
        {"talents": {"bb": {"Bleeding.hp_ratio": 0.1, "Bleeding.interval": 2.0}}}
    )
    scenario = SimScenario(
        scenario_id="bleeding-self-drain",
        life=28,
        max_time_s=5.0,
        auto_cast_skills=False,
        operators=[],
        enemies=[enemy],
    )
    result, snapshot = _run_and_capture(scenario)
    state = _by_id(snapshot["enemies"])["enemy_9025_aclts"]
    # Two ticks at t=2 and t=4 remove 10% of max HP each.
    assert state.hp == pytest.approx(800.0)
    assert "enemy:bleeding-self" in result.applied_effects


def test_death_boom_key_coverage() -> None:
    from ark_gamer.simulator.effect_coverage import _classify_enemy

    assert _classify_enemy("boom.cold") == "supported"
    # 烹泉's extra ASPD tick is inert in current data and not modeled.
    assert _classify_enemy("DeadBoom.interval") == "partial"


def test_bleeding_and_headshot_trap_key_coverage() -> None:
    from ark_gamer.simulator.effect_coverage import _classify_enemy

    assert _classify_enemy("Bleeding.attack@duration") == "supported"
    assert _classify_enemy("Bleeding.hp_ratio") == "supported"
    assert _classify_enemy("Bleeding.interval") == "supported"
    # Headshot trap damage needs an enemy-vs-device hit path.
    assert _classify_enemy("shotbuff.attack@headshot_trapdamage") == "partial"


@pytest.mark.skipif(
    not LATEST_VERSION_DATA.exists(),
    reason="Stronghold act3 v3_1_1 data is not installed",
)
def test_v3_1_1_headshot_trapdamage_parses_as_device_arts_rider() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(LATEST_VERSION_DATA)
    expected = {"enemy_1216_cansld": 3000.0, "enemy_1219_mtrbty": 5000.0}
    for enemy_id, trap in expected.items():
        raw = data.enemies[enemy_id]
        assert raw["talents"]["bb"]["shotbuff.attack@headshot_trapdamage"] == pytest.approx(trap)
        parsed: dict[str, float] = {}
        for effect in enemy_talent_effects(raw):
            parsed.update(effect.bb)
        assert parsed["headshot_trapdamage"] == pytest.approx(trap)
        # The rider is a separate flat arts hit; it must not become ATK or a
        # headshot multiplier.
        assert "atk" not in parsed
        assert "headshot_atk_scale" not in parsed

    # 寻路者狙击手 uses the shotbuff namespace without the device rider.
    sniper = enemy_talent_effects(data.enemies["enemy_1213_mtrsnp"])
    assert all("headshot_trapdamage" not in effect.bb for effect in sniper)


@pytest.mark.skipif(
    not LATEST_VERSION_DATA.exists(),
    reason="Stronghold act3 v3_1_1 data is not installed",
)
def test_headshot_trapdamage_does_not_hit_operator_targets() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(LATEST_VERSION_DATA)
    raw = data.enemies["enemy_1216_cansld"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_1216_cansld", name="寻路者阵地破坏者")
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = 800.0
    enemy.defense = 0.0
    enemy.res = 0.0
    enemy.speed = 0.0
    enemy.attack_interval = 1.0
    enemy.range_radius = 2.5
    enemy.apply_way = "RANGED"
    enemy.damage_type = "phys"
    enemy.talents = enemy_talent_effects(raw)

    scenario = SimScenario(
        scenario_id="headshot-trap-no-device",
        life=28,
        max_time_s=2.5,
        auto_cast_skills=False,
        operators=[_operator_at("op", hp=30000, col=8, defense=0)],
        enemies=[enemy],
    )
    _, snapshot = _run_and_capture(scenario)
    state = _by_id(snapshot["operators"])["op"]
    # Strikes at t=0, 1, 2: 3 * 800 phys.  The second strike is the engine's
    # one-shot headshot, but its scale is 1.0 and the 3000 arts device rider
    # must never be applied to an operator.
    assert state.hp == pytest.approx(30000.0 - 3 * 800.0)
    enemy_state = _by_id(snapshot["enemies"])["enemy_1216_cansld"]
    assert enemy_state.headshot_scale == pytest.approx(1.0)
    assert enemy_state.headshot_used is True


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_bombardier_shell_lands_after_delay() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(VERSION_DATA)
    raw = data.enemies["enemy_1361_dthrow"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_1361_dthrow", name="萨卡兹子裔轰击者")
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.res = float(stats.get("res") or 0)
    enemy.speed = 0.0
    enemy.attack_interval = 1.0
    enemy.apply_way = "RANGED"
    enemy.range_radius = 2.0
    enemy.talents = enemy_talent_effects(raw)

    operator = _operator_at("op", hp=5000, col=8, defense=0)
    scenario = SimScenario(
        scenario_id="bombardier-shell",
        life=28,
        max_time_s=5.5,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[enemy],
    )
    result, snapshot = _run_and_capture(scenario)
    state = _by_id(snapshot["operators"])["op"]
    assert "enemy:shell-fired" in result.events
    assert "enemy:normal-stone" in result.events
    # The 450 ATK shell lands after the four-second fuse.
    assert state.hp < 5000


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_catapult_volley_fires_three_stones() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(VERSION_DATA)
    raw = data.enemies["enemy_10162_mnctpt"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_10162_mnctpt", name="自制投石机")
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.speed = 0.0
    enemy.attack_interval = 1.0
    enemy.apply_way = "RANGED"
    enemy.range_radius = 4.0
    enemy.talents = enemy_talent_effects(raw)

    operator = _operator_at("op", hp=5000, col=7, defense=0)
    scenario = SimScenario(
        scenario_id="catapult-volley",
        life=28,
        max_time_s=2.0,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[enemy],
    )
    result, snapshot = _run_and_capture(scenario)
    state = _by_id(snapshot["operators"])["op"]
    assert "enemy:normal-volley" in result.events
    assert "enemy:normal-stone" in result.events
    assert state.hp < 5000


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_snow_chain_jumps_and_applies_cold() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(VERSION_DATA)
    raw = data.enemies["enemy_2050_smsha"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_2050_smsha", name="陷落雪祀")
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.res = float(stats.get("res") or 0)
    enemy.speed = 0.0
    enemy.attack_interval = 1.0
    enemy.apply_way = "RANGED"
    enemy.range_radius = 3.5
    enemy.skills = enemy_skills(raw)
    enemy.talents = enemy_talent_effects(raw)

    operators = [
        _operator_at("a", hp=5000, col=8, defense=0),
        _operator_at("b", hp=5000, col=7, defense=0),
        _operator_at("c", hp=5000, col=6, defense=0),
    ]
    scenario = SimScenario(
        scenario_id="snow-chain",
        life=28,
        max_time_s=2.0,
        auto_cast_skills=False,
        operators=operators,
        enemies=[enemy],
    )
    result, snapshot = _run_and_capture(scenario)
    states = _by_id(snapshot["operators"])
    assert "enemy:normal-chain" in result.events
    assert "status:cold" in result.events
    assert all(state.hp < 5000 for state in states.values())


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_bone_defender_cuts_attacker_attack_speed() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(VERSION_DATA)
    raw = data.enemies["enemy_1363_spnshd_2"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_1363_spnshd_2", name="萨卡兹骸骨卫士长")
    enemy.hp = 5000.0
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.speed = 0.0
    enemy.attack_interval = 5.0
    enemy.talents = enemy_talent_effects(raw)

    operator = _operator_at("op", hp=5000, atk=100, col=8, defense=0)
    scenario = SimScenario(
        scenario_id="bone-defender-aspd",
        life=28,
        max_time_s=2.0,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[enemy],
    )
    result, snapshot = _run_and_capture(scenario)
    state = _by_id(snapshot["operators"])["op"]
    assert "enemy-talent:spnshd-aspd" in result.events
    assert state.aspd_debuff == pytest.approx(40.0)
    assert state.aspd_debuff_until > 0


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_refracting_mirror_arts_hit_slows_the_attacker() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(VERSION_DATA)
    raw = data.enemies["enemy_9039_acrefm"]
    stats = raw.get("stats") or {}
    enemy = _enemy("enemy_9039_acrefm", name="假想敌：镜眼")
    enemy.hp = 20000.0
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.res = 0.0
    enemy.speed = 0.0
    enemy.attack_interval = 5.0
    for key, value in enemy_conditional_stats(raw).items():
        setattr(enemy, key, value)

    art_skill = SimSkill(
        skill_id="arts-hit",
        sp_cost=0,
        duration=100,
        damage_type="arts",
    )
    operator = _operator_at("op", hp=5000, atk=100, col=8, defense=0)
    operator.skills = [art_skill]
    scenario = SimScenario(
        scenario_id="refracting-arts-aspd",
        life=28,
        max_time_s=1.0,
        operators=[operator],
        enemies=[enemy],
    )
    result, snapshot = _run_and_capture(scenario)
    state = _by_id(snapshot["operators"])["op"]
    assert "enemy-talent:refracting-aspd" in result.events
    assert state.aspd_debuff == pytest.approx(50.0)
    assert state.aspd_debuff_until > 0


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_refracting_mirror_death_gives_res_to_lowest_res_neighbour() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(VERSION_DATA)
    raw = data.enemies["enemy_9031_acrefd"]
    stats = raw.get("stats") or {}
    source = _enemy("enemy_9031_acrefd", name="假想敌：镜波")
    source.hp = 100.0
    source.atk = float(stats.get("atk") or 0)
    source.defense = float(stats.get("def") or 0)
    source.res = 0.0
    source.speed = 0.0
    source.attack_interval = 5.0
    for key, value in enemy_conditional_stats(raw).items():
        setattr(source, key, value)

    # The target is one tile from the source's path but outside the operator's
    # range (row 9), so only the death-RES branch can change it.
    target = _enemy("enemy_target", name="target")
    target.hp = 10000.0
    target.res = 5.0
    target.speed = 0.0
    target.attack_interval = 5.0
    target.path = [
        GridPosition(row=8, col=10),
        GridPosition(row=8, col=9),
    ]

    operator = _operator_at("op", hp=5000, atk=5000, col=8, defense=0)
    operator.attack_interval = 0.1
    scenario = SimScenario(
        scenario_id="refracting-death-res",
        life=28,
        max_time_s=0.6,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[source, target],
    )
    result, snapshot = _run_and_capture(scenario)
    state = _by_id(snapshot["enemies"])["enemy_target"]
    assert "enemy:death-res" in result.events
    assert state.res == pytest.approx(15.0)


def test_enhance_death_stack_boosts_living_survivor() -> None:
    victim = _enemy("victim")
    victim.hp = 100.0
    victim.speed = 0.0
    survivor = _enemy("survivor")
    survivor.hp = 10000.0
    survivor.atk = 100.0
    survivor.speed = 0.0
    survivor.attack_interval = 2.0
    survivor.enhance_death_max_stacks = 10
    survivor.enhance_death_atk = 0.1
    survivor.enhance_death_aspd = 5.0
    survivor.path = [
        GridPosition(row=5, col=3),
        GridPosition(row=5, col=2),
    ]

    operator = _operator_at("op", hp=5000, atk=5000, col=8, defense=0)
    operator.attack_interval = 0.1
    scenario = SimScenario(
        scenario_id="enhance-death-stack",
        life=28,
        max_time_s=0.6,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[victim, survivor],
    )
    result, snapshot = _run_and_capture(scenario)
    state = _by_id(snapshot["enemies"])["survivor"]
    assert "enemy:enhance-stack" in result.events
    assert state.enhance_stacks == 1
    assert state.enhance_atk_pct == pytest.approx(0.1)
    assert state.enhance_aspd == pytest.approx(5.0)


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_iberia_bond_hit_caps_slow_stacks_and_refreshes_duration() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(VERSION_DATA)
    effect = bond_effect(data.bonds["iberiaShip"], layers=0.0, active=True, count=6)
    assert effect is not None

    operator = _operator_at("iberia", hp=5000, atk=100, col=8)
    operator.bonds = [effect]
    source = _make_operator_state(operator)
    assert source.bond_slow_cap == 20
    assert source.bond_slow_duration == pytest.approx(10.0)
    assert source.bond_slow_move == pytest.approx(-0.04)

    target = _make_enemy_state(_enemy("slow-target"), 0.0)
    rng = random.Random(7)
    events: set[str] = set()

    _apply_post_damage_effects(source, target, 1.0, 0.0, rng, events)
    assert target.slow_stacks == 1
    assert target.slow_mult == pytest.approx(0.96)
    assert target.slow_until == pytest.approx(10.0)

    # A later hit stacks and refreshes the 10 s window from that hit.
    _apply_post_damage_effects(source, target, 1.0, 5.0, rng, events)
    assert target.slow_stacks == 2
    assert target.slow_mult == pytest.approx(0.92)
    assert target.slow_until == pytest.approx(15.0)

    for index in range(3, 30):
        _apply_post_damage_effects(source, target, 1.0, 5.0 + index * 0.1, rng, events)
    # ``max_stack_cnt`` caps at 20 stacks, so movement can never drop below
    # 1 - 0.04 * 20 even after dozens of hits.
    assert target.slow_stacks == 20
    assert target.slow_mult == pytest.approx(0.2)
    assert "bond:iberia:slow" in events

    # After the bond's own duration lapses, the next hit restarts at one stack.
    _apply_post_damage_effects(source, target, 1.0, 30.0, rng, events)
    assert target.slow_stacks == 1
    assert target.slow_mult == pytest.approx(0.96)
    assert target.slow_until == pytest.approx(40.0)


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
@pytest.mark.parametrize(
    ("enemy_key", "element", "ratio"),
    [
        ("enemy_1225_dkmage", "apoptosis", 0.3),
        ("enemy_9017_achunt", "erosion", 0.4),
        ("enemy_9037_aceel", "neural", 0.4),
    ],
)
def test_chinese_element_phrases_resolve_real_enemies(
    enemy_key: str,
    element: str,
    ratio: float,
) -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(VERSION_DATA)
    raw = data.enemies[enemy_key]
    # The Chinese phrase parser reads the real ability rows even though the
    # records also carry an explicit <$ba.dt.*> token.
    assert enemy_element_text_tokens(raw) == [element]
    assert enemy_element_tokens(raw) == [element]
    assert enemy_normal_element(raw) == (element, pytest.approx(ratio))


@pytest.mark.skipif(not VERSION_DATA.exists(), reason="Stronghold act3 data is not installed")
def test_chinese_only_element_text_rescues_burn_ratio() -> None:
    from ark_gamer.data import load_stronghold_data

    data = load_stronghold_data(VERSION_DATA)
    # “炎佑” spells the element with an unrecognised <$ba.dt.burning2> token;
    # only the Chinese 灼燃损伤 phrase identifies the burn attachment.
    raw = data.enemies["enemy_9012_acloon"]
    assert enemy_element_tokens(raw) == []
    assert enemy_element_text_tokens(raw) == ["burn"]
    assert enemy_normal_element(raw) == ("burn", pytest.approx(0.2))
    # Unequipped text must not turn names/flavour words into elements.
    for key in ("enemy_1513_dekght", "enemy_2005_axetro", "enemy_9013_acstmk"):
        assert enemy_element_text_tokens(data.enemies[key]) == [], key


def _mode_set() -> SimEnemyModeSet:
    return SimEnemyModeSet(
        physical=ModeStatSet(
            max_hp=4000,
            atk=500,
            defense=250,
            res=20,
            attack_interval=1.3,
            move_speed=-0.55,
        ),
        arts=ModeStatSet(
            max_hp=2000,
            atk=300,
            defense=200,
            res=30,
            attack_interval=3.0,
            move_speed=-0.4,
        ),
        blocked=ModeStatSet(),
        phys_hits=4,
        magic_hits=4,
    )


def test_enemy_mode_switches_after_four_physical_hits() -> None:
    enemy = _enemy("enemy_mode", name="转译基底")
    enemy.hp = 30000
    enemy.atk = 100
    enemy.speed = 0.3
    enemy.attack_interval = 5.0
    enemy.modes = _mode_set()
    operator = _operator_at(
        "op",
        atk=100,
        row=9,
        col=8,
        range_tiles=[
            GridPosition(row=9, col=8),
            GridPosition(row=9, col=9),
            GridPosition(row=9, col=10),
        ],
    )
    operator.attack_interval = 0.3
    scenario = SimScenario(
        scenario_id="enemy-mode-physical",
        life=10,
        max_time_s=12,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    assert "enemy:mode:physical" in result.applied_effects


def test_enemy_mode_switches_when_blocked() -> None:
    enemy = _enemy("enemy_mode_blocked")
    enemy.hp = 30000
    enemy.atk = 0
    enemy.speed = 0.5
    enemy.modes = _mode_set()
    operator = _operator_at("blocker", row=9, col=8, hp=5000)
    operator.block = 1
    scenario = SimScenario(
        scenario_id="enemy-mode-blocked",
        life=10,
        max_time_s=12,
        auto_cast_skills=False,
        operators=[operator],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=7)
    assert "enemy:mode:blocked" in result.applied_effects


def test_enemy_mode_magic_and_zero_block_form_keep_base_stats() -> None:
    enemy = _enemy("enemy_mode_unit")
    enemy.atk = 100
    enemy.defense = 450
    enemy.res = 40
    enemy.speed = 1.0
    enemy.attack_interval = 1.0
    enemy.modes = _mode_set()
    state = _make_enemy_state(enemy, 0.0)

    events: set[str] = set()
    for _ in range(4):
        _record_enemy_mode_hit(state, "arts", 0.0, events)
    assert state.mode_form == "arts"
    assert state.atk == pytest.approx(300.0)
    assert state.defense == pytest.approx(200.0)
    assert state.res == pytest.approx(30.0)
    assert state.max_hp == pytest.approx(2000.0)
    assert state.interval == pytest.approx(3.0)
    assert state.base_speed == pytest.approx(0.6)

    # ``Mode_Youling_Passive`` is all zero: the form is selected but the
    # current stats must not be wiped.
    enemy.speed = 0.3
    enemy.attack_interval = 5.0
    state = _make_enemy_state(enemy, 0.0)
    _apply_enemy_mode(state, "blocked", 0.0, events)
    assert state.mode_form == "blocked"
    assert state.atk == pytest.approx(100.0)
    assert state.defense == pytest.approx(450.0)
    assert state.res == pytest.approx(40.0)
    assert state.max_hp == pytest.approx(30000.0)
    assert state.interval == pytest.approx(5.0)
    assert state.base_speed == pytest.approx(0.3)


def test_enemy_mode_does_not_reapply_the_same_form() -> None:
    enemy = _enemy("enemy_mode_repeat")
    enemy.atk = 100
    enemy.modes = _mode_set()
    state = _make_enemy_state(enemy, 0.0)
    events: set[str] = set()
    for _ in range(4):
        _record_enemy_mode_hit(state, "phys", 0.0, events)
    assert state.mode_form == "physical"
    assert "enemy:mode:physical" in events
    state.atk = 123.0
    for _ in range(4):
        _record_enemy_mode_hit(state, "phys", 0.0, events)
    assert state.atk == pytest.approx(123.0)
    assert state.mode_forms_applied == {"physical"}


def _v311_enemy(key: str) -> tuple[SimEnemy, dict]:
    """Build a lane enemy from the real V3_1_1 record (stats + talent parsers)."""

    from ark_gamer.data import load_stronghold_data

    raw = load_stronghold_data(LATEST_VERSION_DATA).enemies[key]
    stats = raw.get("stats") or {}
    enemy = _enemy(key, name=str(raw.get("name") or key))
    enemy.hp = float(stats.get("maxHp") or 1)
    enemy.atk = float(stats.get("atk") or 0)
    enemy.defense = float(stats.get("def") or 0)
    enemy.res = float(stats.get("res") or 0)
    enemy.speed = float(stats.get("moveSpeed") or 0)
    enemy.attack_interval = float(stats.get("bat") or 1.5)
    enemy.range_radius = float(stats.get("rangeRadius") or 0)
    enemy.damage_type = str(stats.get("dmgType") or "phys")
    enemy.modes = enemy_mode_effect(raw)
    enemy.charge = enemy_charge_effect(raw)
    enemy.talents = enemy_talent_effects(raw)
    return enemy, raw


@pytest.mark.skipif(
    not LATEST_VERSION_DATA.exists(), reason="Stronghold V3_1_1 data is not installed"
)
def test_translator_v3_1_1_hit_counters_drive_the_form_switch() -> None:
    enemy, raw = _v311_enemy("enemy_10081_mpplai")
    # ``Passive.phy_max_count`` / ``Passive.magic_max_count`` are the two hit
    # thresholds of 转译基底·α; both come straight from the real record.
    assert enemy.modes is not None
    assert (enemy.modes.phys_hits, enemy.modes.magic_hits) == (4, 4)
    assert enemy.modes.physical is not None
    assert enemy.modes.arts is not None

    events: set[str] = set()
    state = _make_enemy_state(enemy, 0.0)
    for _ in range(3):
        _record_enemy_mode_hit(state, "phys", 0.0, events)
    assert state.mode_form == ""
    assert "enemy:mode:physical" not in events
    # The 4th physical instance switches to 寻仇者 with the form's flat stats.
    _record_enemy_mode_hit(state, "phys", 0.0, events)
    assert state.mode_form == "physical"
    assert "enemy:mode:physical" in events
    assert state.atk == pytest.approx(500.0)
    assert state.max_hp == pytest.approx(4000.0)

    # The arts counter is independent: 4 arts instances select 特战术师.
    arts_events: set[str] = set()
    arts_state = _make_enemy_state(enemy, 0.0)
    for _ in range(4):
        _record_enemy_mode_hit(arts_state, "arts", 0.0, arts_events)
    assert arts_state.mode_form == "arts"
    assert arts_state.atk == pytest.approx(300.0)
    # The translator's flat form stats are the record's own values.
    bb = (raw.get("talents") or {}).get("bb") or {}
    assert bb["Mode_Shushi_Passive.atk"] == pytest.approx(arts_state.atk)


@pytest.mark.skipif(
    not LATEST_VERSION_DATA.exists(), reason="Stronghold V3_1_1 data is not installed"
)
def test_eel_v3_1_1_projectile_range_is_the_charge_chain_radius() -> None:
    enemy, raw = _v311_enemy("enemy_9037_aceel_2")
    charge = enemy.charge
    assert charge is not None
    # Upstream kitEel: Passive.attack@projectile_range is the chain jump radius.
    assert charge.chain_radius == pytest.approx(1.5)
    assert charge.chain_targets == 2
    assert charge.targets_per_stack == 1

    narrowed = copy.deepcopy(raw)
    narrowed["talents"]["bb"]["Passive.attack@projectile_range"] = 0.5
    narrowed_charge = enemy_charge_effect(narrowed)
    assert narrowed_charge is not None
    assert narrowed_charge.chain_radius == pytest.approx(0.5)

    def chain_events(radius: float) -> tuple[set[str], float]:
        wide, wide_raw = _v311_enemy("enemy_9037_aceel_2")
        record = copy.deepcopy(wide_raw)
        record["talents"]["bb"]["Passive.attack@projectile_range"] = radius
        wide.charge = enemy_charge_effect(record)
        tank = _operator()
        near = _operator_at("near", row=9, col=7)
        scenario = SimScenario(
            scenario_id=f"eel-chain-{radius}",
            life=28,
            max_time_s=12.0,
            auto_cast_skills=False,
            operators=[tank, near],
            enemies=[wide],
        )
        result, snapshot = _run_and_capture(scenario)
        near_state = _by_id(snapshot["operators"])["near"]
        return result.applied_effects, near_state.hp

    events, near_hp = chain_events(1.5)
    assert "enemy:charge-chain" in events
    assert near_hp < 5000.0
    # A 0.5-tile radius cannot reach the neighbour one tile away.
    events, near_hp = chain_events(0.5)
    assert "enemy:charge-chain" not in events
    assert near_hp == pytest.approx(5000.0)


@pytest.mark.skipif(
    not LATEST_VERSION_DATA.exists(), reason="Stronghold V3_1_1 data is not installed"
)
def test_conditional_enemy_batch_reports_its_coverage_status() -> None:
    from ark_gamer.simulator.effect_coverage import effect_coverage

    rows = {row["key"]: row["status"] for row in effect_coverage(LATEST_VERSION_DATA)["keys"]}
    # Executed by ``enemy_mode_effect`` / ``enemy_charge_effect``.
    for key in (
        "Passive.phy_max_count",
        "Passive.magic_max_count",
        "Passive.attack@projectile_range",
    ):
        assert rows[key] == "supported", key
    # ``batch_max_target`` is read by enemy_skills() and enforced by the
    # deterministic cross-lane target selector.
    if "batch_max_target" in rows:
        assert rows["batch_max_target"] == "supported"
    if "Summon.cnt" in rows:
        assert rows["Summon.cnt"] == "supported"
    for key in (
        "Attack.attack@times",
        "Attack.attack@hit_interval",
        "Attack.attack@chain.max_target",
        "Attack.attack@chain.atk_scale",
        "Attack.attack@freeze",
        "Attack.attack@projectile_range",
        "Attack.attack@projectile_delay_time",
        "Attack.attack@projectile_radius",
        "Summon.attack@hit_times",
    ):
        if key in rows:
            assert rows[key] == "supported", key
    for key in (
        "1.projectile_range",
        "1.projectile_life_time",
        "Summon.duration",
        "duspfr_flame[cd].cooldown",
        "duspfr_flame[cd].duration",
        "enemy_cnvsax[cd].duration",
    ):
        if key in rows:
            assert rows[key] == "supported", key
    # 清算时刻 / 血债账款 / taunt are not modelled: never claim support.
    for key in (
        "Passive.atk",
        "Passive.attack@atk_scale",
        "Passive.attack_speed",
        "Passive.def",
        "Passive.max_stack_cnt",
        "Passive.sp",
        "traitAbility.taunt_level",
    ):
        assert rows[key] in {"partial", "unsupported"}, key


def test_numbered_summon_rules_preserve_runtime_parameters() -> None:
    record = {
        "talents": {
            "bb": {
                "0.hp_ratio": 0.4,
                "0.offset_bound": 0.9,
                "0.prob1": 0.2,
                "0.prob2": 0.5,
                "0.cnt": 2,
                "1.acduml_t_1[high_hp].interval": 10,
                "1.acduml_t_1[low_hp].interval": 5,
                "1.hp_ratio": 0.5,
            },
            "bbStr": {
                "0.enemy_1": "enemy_a",
                "0.enemy_2": "enemy_b",
                "0.enemy_3": "enemy_c",
                "1.enemy_key": "enemy_summon",
            },
        },
        "skills": [
            {
                "prefabKey": "0",
                "bb": {"offset_bound": 0.3},
                "bbStr": {"enemy_key": "enemy_child"},
            }
        ],
    }
    rules = enemy_summon_rules(record)
    assert rules is not None
    assert rules.split is not None
    assert rules.split.hp_ratio == pytest.approx(0.4)
    assert rules.split.skill_offset_bound == pytest.approx(0.3)
    assert rules.death_choice is not None
    assert rules.death_choice.count == 2
    assert rules.periodic is not None
    assert rules.periodic.low_hp_interval == pytest.approx(5)
