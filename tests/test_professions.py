from __future__ import annotations

from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.hooks import HookBus
from ark_gamer.simulator.professions import PROFILES, profile_for
from ark_gamer.simulator.scenario import SimEffect, SimEnemy, SimOperator, SimScenario, SimSkill
from ark_gamer.simulator.wave_scenario import make_operator

ROOT = Path(__file__).resolve().parents[1]
ACT3_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data" / "versions" / "act3autochess-v3_1"


def _has_data() -> bool:
    return (ACT3_DATA / "config.json").is_file() and (ACT3_DATA / "chess.json").is_file()


def test_profile_table() -> None:
    assert profile_for("fastshot").target_priority == "fly"
    assert profile_for("splashcaster").splash_radius == pytest.approx(1.1)
    assert profile_for("sword").hit_times == 2
    assert profile_for("artsfghter").damage_type == "arts"
    assert profile_for("centurion").hit_all_blocked
    assert profile_for("slower").slow_duration > 0


@pytest.mark.skipif(not _has_data(), reason="Stronghold 0.4.0 data is not installed")
def test_make_operator_applies_profession_profile() -> None:
    data = load_stronghold_data(ACT3_DATA)
    chess_id = next(
        key
        for key, value in data.chess.items()
        if isinstance(value, dict) and value.get("subProfessionId") == "splashcaster"
    )
    operator = make_operator(data, chess_id, GridPosition(row=9, col=5))
    assert operator.sub_profession == "splashcaster"
    assert operator.splash_radius == pytest.approx(1.1)


def test_splash_damage_hits_neighbours() -> None:
    operator = SimOperator(
        operator_id="op",
        name="op",
        hp=1000,
        atk=100,
        block=1,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        range_tiles=[GridPosition(row=0, col=3)],
        splash_radius=1.0,
        splash_ratio=0.5,
    )
    enemies = [
        SimEnemy(
            enemy_id="main",
            hp=1000,
            atk=0,
            speed=0,
            count=1,
            path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)],
        ),
        SimEnemy(
            enemy_id="neighbour",
            hp=1000,
            atk=0,
            speed=0,
            count=1,
            path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)],
        ),
    ]
    scenario = SimScenario(
        scenario_id="splash",
        life=5,
        max_time_s=0.1,
        operators=[operator],
        enemies=enemies,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.damage_by_type["phys"] == pytest.approx(150.0)


@pytest.mark.skipif(not _has_data(), reason="Stronghold 0.4.0 data is not installed")
def test_act3_profiles_cover_class_traits() -> None:
    data = load_stronghold_data(ACT3_DATA)
    expected = {
        "chess_char_2_14_a": {  # 承曦格雷伊, 轰击术师
            "sub_profession": "bombarder",
            "can_hit_fly": False,
            "ground_only": True,
            "splash_radius": 0.9,
        },
        "chess_char_2_08_a": {  # 奥斯塔, 散射手
            "sub_profession": "reaperrange",
            "range_aoe": True,
            "front_scale": 1.5,
        },
        "chess_char_3_02_a": {  # 卡涅利安, 阵法术师
            "sub_profession": "phalanx",
            "no_attack_unless_skill": True,
            "range_aoe": True,
            "guard_def_pct": 2.0,
            "guard_res_flat": 20.0,
            "ignore_trait_static": True,
        },
        "chess_char_4_13_a": {  # 玛恩纳, 解放者
            "sub_profession": "librator",
            "no_attack_unless_skill": True,
            "ramp_max": 2.0,
            "ramp_time": 40.0,
            "ignore_trait_static": True,
        },
        "chess_char_1_09_a": {  # 卡达, 驭械术师
            "sub_profession": "funnel",
            "funnel_init": 0.2,
            "funnel_delta": 0.15,
            "funnel_max": 1.1,
        },
        "chess_char_2_23_a": {  # 星源, 链术师
            "sub_profession": "chain",
            "chain_count": 3,
            "chain_radius": 1.7,
            "chain_falloff": 0.15,
        },
        "chess_char_1_08_a": {  # 深靛, 秘术师
            "sub_profession": "mystic",
            "store_max": 3,
        },
        "chess_char_2_05_a": {  # 雪猎, 猎手
            "sub_profession": "hunter",
            "ammo_max": 6,
            "ammo_scale": 1.2,
        },
        "chess_char_2_11_a": {  # 云迹, 飞行器
            "sub_profession": "skywalker",
            "block_fly": True,
        },
        "chess_char_3_24_a": {  # 风丸, 傀儡师
            "sub_profession": "dollkeeper",
            "doll_duration": 20.0,
        },
        "chess_char_4_10_a": {  # 归溟幽灵鲨, 傀儡师
            "sub_profession": "dollkeeper",
            "doll_duration": 20.0,
            "doll_no_attack": True,
        },
        "chess_char_5_26_a": {  # 阿米娅, 咒愈师
            "sub_profession": "incantationmedic",
            "heal_on_damage_ratio": 0.5,
        },
        "chess_char_2_16_a": {  # 宴, 武者
            "sub_profession": "musha",
            "self_heal_flat": 50,
            "no_heal": True,
        },
        "chess_char_3_18_a": {  # 伊桑, 伏击客
            "sub_profession": "stalker",
            "dodge": 0.5,
            "range_aoe": True,
        },
        "chess_char_1_13_a": {  # 霜叶, 领主
            "sub_profession": "lord",
            "ranged_scale": 0.8,
        },
        "chess_char_3_26_a": {  # 奥尔佳, 教官
            "sub_profession": "instructor",
            "unblocked_scale": 1.2,
        },
        "chess_char_6_03_a": {  # 浊心斯卡蒂, 吟游者
            "sub_profession": "bard",
            "no_attack": True,
            "aura_regen_ratio": 0.1,
        },
        "chess_char_2_04_a": {  # 莎草, 链愈师
            "sub_profession": "chainhealer",
            "heal_mode": "chain",
            "heal_count": 3,
        },
        "chess_char_2_20_a": {  # 瑰盐, 群愈师
            "sub_profession": "ringhealer",
            "heal_mode": "multi",
            "heal_count": 3,
        },
        "chess_char_1_15_a": {  # 褐果, 行医
            "sub_profession": "wandermedic",
            "heal_mode": "single",
        },
    }
    for chess_id, fields in expected.items():
        operator = make_operator(data, chess_id, GridPosition(row=9, col=5))
        for field, value in fields.items():
            actual = getattr(operator, field)
            if isinstance(value, float):
                assert actual == pytest.approx(value), (chess_id, field)
            else:
                assert actual == value, (chess_id, field)
    assert "bombarder" in PROFILES
    assert "chainhealer" in PROFILES


@pytest.mark.skipif(not _has_data(), reason="Stronghold 0.4.0 data is not installed")
def test_all_act3_subprofessions_have_profiles() -> None:
    import json

    data = json.loads((ACT3_DATA / "chess.json").read_text(encoding="utf-8"))
    subs = {
        str(record.get("subProfessionId") or "")
        for key, record in data.items()
        if isinstance(record, dict) and not key.endswith("_b")
    }
    subs.discard("")
    assert subs <= set(PROFILES), sorted(subs - set(PROFILES))


def _simple_operator(
    *,
    atk: float = 100,
    hp: float = 1000,
    defense: float = 0,
    block: int = 1,
    interval: float = 0.5,
    **kwargs,
) -> SimOperator:
    return SimOperator(
        operator_id="op",
        name="op",
        atk=atk,
        hp=hp,
        defense=defense,
        block=block,
        attack_interval=interval,
        position=GridPosition(row=0, col=1),
        range_tiles=[GridPosition(row=0, col=2)],
        **kwargs,
    )


def _simple_enemy(*, hp: float = 1000, atk: float = 0, flying: bool = False) -> SimEnemy:
    return SimEnemy(
        enemy_id="enemy",
        hp=hp,
        atk=atk,
        speed=0,
        count=1,
        flying=flying,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
    )


def test_ground_only_trait_never_targets_flying_enemies() -> None:
    operator = _simple_operator(ground_only=True, can_hit_fly=False)
    scenario = SimScenario(
        scenario_id="ground-only",
        operators=[operator],
        enemies=[_simple_enemy(flying=True)],
        max_time_s=1.0,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert not result.damage_by_type


def test_range_aoe_hits_every_enemy_in_range() -> None:
    operator = _simple_operator(range_aoe=True)
    enemies = [
        _simple_enemy(),
        SimEnemy(
            enemy_id="second",
            hp=1000,
            atk=0,
            speed=0,
            count=1,
            path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
        ),
    ]
    scenario = SimScenario(
        scenario_id="range-aoe",
        operators=[operator],
        enemies=enemies,
        max_time_s=0.1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.damage_by_type["phys"] == pytest.approx(200.0)


def test_bard_does_not_attack_and_regenerates_allies() -> None:
    bard = _simple_operator(atk=100, no_attack=True, aura_regen_ratio=0.1)
    bard.range_tiles = [GridPosition(row=0, col=2)]
    ally = SimOperator(
        operator_id="ally",
        name="ally",
        hp=1000,
        atk=0,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=2),
        range_tiles=[GridPosition(row=0, col=2)],
        equipment=[
            SimEffect(name="self-damage", kind="equipment", bb={"self_damage_per_sec": 100})
        ],
    )
    scenario = SimScenario(
        scenario_id="bard",
        operators=[bard, ally],
        enemies=[_simple_enemy()],
        max_time_s=0.5,
    )
    bus = HookBus()
    heals: list[float] = []
    bus.on("heal", lambda event: heals.append(event["amount"]))
    result = DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert sum(result.damage_by_type.values()) == 0
    assert "trait:aura-regen" in result.applied_effects
    assert heals == []


def test_healer_heals_injured_ally_instead_of_attacking() -> None:
    healer = _simple_operator(atk=100, interval=0.5, heal_mode="single")
    ally = SimOperator(
        operator_id="ally",
        name="ally",
        hp=1000,
        atk=0,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=2),
        range_tiles=[GridPosition(row=0, col=2)],
        equipment=[
            SimEffect(name="self-damage", kind="equipment", bb={"self_damage_per_sec": 100})
        ],
    )
    scenario = SimScenario(
        scenario_id="healer",
        operators=[healer, ally],
        enemies=[_simple_enemy()],
        max_time_s=0.6,
    )
    bus = HookBus()
    heals: list[float] = []
    bus.on("heal", lambda event: heals.append(event["amount"]))
    result = DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert sum(result.damage_by_type.values()) == 0
    assert heals and heals[0] == pytest.approx(100.0)


def test_lord_ranged_falloff_and_instructor_bonus() -> None:
    lord = _simple_operator(ranged_scale=0.8)
    scenario = SimScenario(
        scenario_id="lord",
        operators=[lord],
        enemies=[_simple_enemy()],
        max_time_s=0.1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.damage_by_type["phys"] == pytest.approx(80.0)

    instructor = _simple_operator(unblocked_scale=1.2)
    scenario = SimScenario(
        scenario_id="instructor",
        operators=[instructor],
        enemies=[_simple_enemy()],
        max_time_s=0.1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.damage_by_type["phys"] == pytest.approx(120.0)


def test_musha_self_heal_and_underminer_weaken() -> None:
    musha = _simple_operator(self_heal_flat=50, no_heal=True, hp=1000)
    musha.range_offsets = [(0, 0), (0, 1)]
    enemy = _simple_enemy(atk=100)
    enemy.path = [GridPosition(row=0, col=1), GridPosition(row=0, col=2)]
    scenario = SimScenario(
        scenario_id="musha",
        operators=[musha],
        enemies=[enemy],
        max_time_s=1.0,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "trait:self-heal" in result.applied_effects

    underminer = _simple_operator(
        on_hit_status="weaken",
        on_hit_duration=5,
        on_hit_value=0.1,
    )
    scenario = SimScenario(
        scenario_id="underminer",
        operators=[underminer],
        enemies=[_simple_enemy()],
        max_time_s=0.1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "debuff:atk" in result.applied_effects


def test_stalker_dodge_avoids_all_damage() -> None:
    operator = _simple_operator(hp=1000, dodge=1.0)
    enemy = _simple_enemy(atk=1000)
    enemy.path = [GridPosition(row=0, col=1), GridPosition(row=0, col=2)]
    scenario = SimScenario(
        scenario_id="dodge",
        operators=[operator],
        enemies=[enemy],
        max_time_s=0.1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "dodge:all" in result.applied_effects
    assert not any("operator lost" in warning for warning in result.warnings)


def test_phalanx_guard_applies_only_while_idle() -> None:
    operator = _simple_operator(
        hp=2000,
        defense=100,
        no_attack_unless_skill=True,
        guard_def_pct=2.0,
        guard_res_flat=20.0,
    )
    enemy = _simple_enemy(atk=1000)
    enemy.path = [GridPosition(row=0, col=1), GridPosition(row=0, col=2)]
    scenario = SimScenario(
        scenario_id="phalanx",
        operators=[operator],
        enemies=[enemy],
        max_time_s=0.1,
    )
    bus = HookBus()
    taken: list[float] = []

    def _capture(event) -> None:
        target = event.get("target")
        if getattr(getattr(target, "spec", None), "operator_id", None) == "op":
            taken.append(float(event["amount"]))

    bus.on("damaged", _capture)
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert taken and taken[0] == pytest.approx(700.0)


def test_librator_ramp_carries_into_skill() -> None:
    operator = _simple_operator(
        atk=100,
        no_attack_unless_skill=True,
        ramp_max=2.0,
        ramp_time=2.0,
        ramp_init=0.0,
    )
    operator.skills = [
        SimSkill(
            skill_id="ramp-skill",
            name="ramp",
            duration=1,
            sp_cost=0,
            init_sp=0,
            sp_type="INCREASE_WITH_TIME",
            cast_at_s=2.5,
        )
    ]
    scenario = SimScenario(
        scenario_id="librator",
        operators=[operator],
        enemies=[_simple_enemy(hp=10000)],
        max_time_s=2.6,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    # at t=2.5 the ramp is +200%, and the skill starts attacking
    assert result.damage_by_type["phys"] == pytest.approx(300.0)


def test_reaperrange_front_row_bonus() -> None:
    operator = _simple_operator(
        atk=100,
        front_scale=1.5,
        front_offsets=[(0, 1)],
    )
    operator.range_offsets = [(0, 1), (1, 0), (1, 1)]
    front_enemy = SimEnemy(
        enemy_id="front",
        hp=1000,
        atk=0,
        speed=0,
        count=1,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
    )
    side_enemy = SimEnemy(
        enemy_id="side",
        hp=1000,
        atk=0,
        speed=0,
        count=1,
        path=[GridPosition(row=1, col=1), GridPosition(row=1, col=2)],
    )
    scenario = SimScenario(
        scenario_id="reaperrange",
        operators=[operator],
        enemies=[front_enemy],
        max_time_s=0.1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.damage_by_type["phys"] == pytest.approx(150.0)

    scenario = SimScenario(
        scenario_id="reaperrange-side",
        operators=[operator],
        enemies=[side_enemy],
        max_time_s=0.1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.damage_by_type["phys"] == pytest.approx(100.0)


def test_incantationmedic_heals_from_damage_output() -> None:
    healer = _simple_operator(atk=100, heal_on_damage_ratio=0.5)
    healer.range_offsets = [(0, 1), (0, 2)]
    ally = SimOperator(
        operator_id="ally",
        name="ally",
        hp=1000,
        atk=0,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=2),
        range_tiles=[GridPosition(row=0, col=2)],
        equipment=[
            SimEffect(name="self-damage", kind="equipment", bb={"self_damage_per_sec": 200})
        ],
    )
    enemy = SimEnemy(
        enemy_id="enemy",
        hp=10000,
        atk=0,
        speed=0,
        count=1,
        path=[GridPosition(row=0, col=3), GridPosition(row=0, col=4)],
    )
    scenario = SimScenario(
        scenario_id="incantation",
        operators=[healer, ally],
        enemies=[enemy],
        max_time_s=0.7,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "trait:incantation-heal" in result.applied_effects


def test_funnel_ramp_against_same_target() -> None:
    operator = _simple_operator(
        atk=100,
        interval=0.5,
        funnel_init=0.2,
        funnel_delta=0.15,
        funnel_max=1.1,
    )
    scenario = SimScenario(
        scenario_id="funnel",
        operators=[operator],
        enemies=[_simple_enemy(hp=10000)],
        max_time_s=0.6,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    # 20% then 35% of ATK
    assert result.damage_by_type["phys"] == pytest.approx(55.0)


def test_chain_trait_jumps_with_falloff() -> None:
    operator = _simple_operator(
        atk=100,
        chain_count=3,
        chain_radius=2.0,
        chain_falloff=0.15,
        chain_slow=0.5,
    )
    enemies = [
        SimEnemy(
            enemy_id="a",
            hp=10000,
            atk=0,
            speed=0,
            count=1,
            path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
        ),
        SimEnemy(
            enemy_id="b",
            hp=10000,
            atk=0,
            speed=0,
            count=1,
            path=[GridPosition(row=0, col=3), GridPosition(row=0, col=4)],
        ),
        SimEnemy(
            enemy_id="c",
            hp=10000,
            atk=0,
            speed=0,
            count=1,
            path=[GridPosition(row=1, col=2), GridPosition(row=1, col=3)],
        ),
    ]
    scenario = SimScenario(
        scenario_id="chain",
        operators=[operator],
        enemies=enemies,
        max_time_s=0.1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    # 100 + 85 + 72.25
    assert result.damage_by_type["phys"] == pytest.approx(257.25)
    assert "trait:chain" in result.applied_effects
    assert "status:slow" in result.applied_effects


def test_mystic_stores_energy_without_targets() -> None:
    operator = _simple_operator(atk=100, interval=0.5, store_max=3)
    enemy = _simple_enemy(hp=10000)
    enemy.spawn_at_s = 2.0
    scenario = SimScenario(
        scenario_id="mystic",
        operators=[operator],
        enemies=[enemy],
        max_time_s=2.1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "trait:mystic-store" in result.applied_effects
    assert "trait:mystic-release" in result.applied_effects
    # 1 normal hit + 3 stored energies
    assert result.damage_by_type["phys"] == pytest.approx(400.0)


def test_hunter_consumes_and_reloads_ammo() -> None:
    operator = _simple_operator(
        atk=100,
        interval=0.5,
        ammo_max=2,
        ammo_scale=1.2,
    )
    scenario = SimScenario(
        scenario_id="hunter",
        operators=[operator],
        enemies=[_simple_enemy(hp=10000)],
        max_time_s=2.6,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "trait:ammo" in result.applied_effects
    assert "trait:ammo-reload" in result.applied_effects
    # two shots, then one reloaded shot
    assert result.damage_by_type["phys"] == pytest.approx(360.0)


def test_skywalker_blocks_flying_enemy() -> None:
    operator = _simple_operator(block=2, block_fly=True)
    enemy = SimEnemy(
        enemy_id="flyer",
        hp=1000,
        atk=0,
        speed=1,
        count=1,
        flying=True,
        path=[GridPosition(row=0, col=1), GridPosition(row=0, col=2)],
    )
    scenario = SimScenario(
        scenario_id="skywalker",
        operators=[operator],
        enemies=[enemy],
        max_time_s=1.0,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.leaks == []
    assert result.surviving_enemies == 1


def test_dollkeeper_switches_and_returns_once() -> None:
    operator = _simple_operator(hp=100, doll_duration=1.0)
    enemy = _simple_enemy(atk=1000)
    enemy.path = [GridPosition(row=0, col=1), GridPosition(row=0, col=2)]
    scenario = SimScenario(
        scenario_id="doll",
        operators=[operator],
        enemies=[enemy],
        max_time_s=2.0,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "trait:doll-switch" in result.applied_effects
    assert "trait:doll-return" in result.applied_effects
    # the second lethal hit removes the operator for good; the message stays diagnostic
    assert any("operator lost" in warning for warning in result.warnings)
