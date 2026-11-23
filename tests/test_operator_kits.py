from __future__ import annotations

from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.hooks import HookBus
from ark_gamer.simulator.kits import build_kit, kitted_char_ids
from ark_gamer.simulator.scenario import SimEffect, SimEnemy, SimOperator, SimScenario, SimSkill
from ark_gamer.simulator.wave_scenario import make_operator

ROOT = Path(__file__).resolve().parents[1]
ACT3_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data" / "versions" / "act3autochess-v3_1"
ACT2_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data"


def _has_stronghold_data(path: Path) -> bool:
    return (path / "config.json").is_file() and (path / "chess.json").is_file()


def _operator(
    char_id: str,
    *,
    name: str = "op",
    hp: float = 5000,
    atk: float = 100,
    defense: float = 0,
    block: int = 1,
    interval: float = 1000.0,
    row: int = 0,
    col: int = 1,
    range_cols: tuple[int, ...] = (1,),
    talents: list[SimEffect] | None = None,
    skills: list[SimSkill] | None = None,
    damage_type: str = "phys",
) -> SimOperator:
    return SimOperator(
        operator_id=char_id,
        char_id=char_id,
        name=name,
        hp=hp,
        atk=atk,
        defense=defense,
        block=block,
        attack_interval=interval,
        position=GridPosition(row=row, col=col),
        range_tiles=[GridPosition(row=row, col=col + offset) for offset in range_cols],
        talents=talents or [],
        skills=skills or [],
        damage_type=damage_type,
    )


def _enemy(
    *,
    hp: float = 100000,
    atk: float = 0,
    speed: float = 0.0,
    path: list[GridPosition] | None = None,
    skills: list | None = None,
) -> SimEnemy:
    return SimEnemy(
        enemy_id="enemy",
        hp=hp,
        atk=atk,
        speed=speed,
        count=1,
        path=path or [GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
        skills=skills or [],
    )


def _run(
    operator: SimOperator,
    enemy: SimEnemy,
    *,
    seconds: float = 3.0,
    seed: int = 1,
) -> tuple[object, list[dict]]:
    events: list[dict] = []
    bus = HookBus()
    bus.on("skill_start", lambda event: events.append({"name": "skill_start"}))
    scenario = SimScenario(
        scenario_id="kit",
        life=10,
        max_time_s=seconds,
        operators=[operator],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=seed, hooks=bus)
    return result, events


def test_registry_covers_first_batch() -> None:
    assert len(kitted_char_ids()) == 14
    assert "char_4207_branch" in kitted_char_ids()
    assert "char_237_gravel" in kitted_char_ids()
    assert build_kit(_operator("char_unknown_operator")) is None


def test_branch_heals_when_skill_ends() -> None:
    operator = _operator(
        "char_4207_branch",
        hp=1000,
        atk=10,
        talents=[SimEffect(name="简易包扎", kind="talent", bb={"hp_ratio": 0.5})],
        skills=[
            SimSkill(
                skill_id="skchr_branch_2",
                name="生存决心",
                duration=1.0,
                sp_cost=999,
                init_sp=999,
                sp_type="INCREASE_WITH_TIME",
                active=True,
            )
        ],
    )
    result, _ = _run(operator, _enemy(), seconds=2.0)
    assert "talent:skill-end-heal" in result.applied_effects


def test_estell_heals_on_nearby_kill() -> None:
    operator = _operator(
        "char_127_estell",
        atk=1000,
        block=2,
        talents=[SimEffect(name="自愈能力", kind="talent", bb={"hp_ratio": 0.09})],
    )
    enemy = _enemy(hp=10, path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)])
    result, _ = _run(operator, enemy, seconds=0.2)
    assert result.kills
    assert "talent:on-kill-heal" in result.applied_effects


def test_frncat_double_attack_and_attack_debuff() -> None:
    operator = _operator(
        "char_185_frncat",
        atk=100,
        damage_type="arts",
        talents=[SimEffect(name="连击", kind="talent", bb={"prob": 1.0})],
        skills=[
            SimSkill(
                skill_id="skchr_frncat_1",
                name="挠伤",
                duration=0,
                sp_cost=0,
                init_sp=1,
                sp_type="INCREASE_WITH_TIME",
                atk_pct=0.45,
                runtime_kind="instant",
                bb={"frncat_s_1[debuff].atk": -0.2, "frncat_s_1[debuff].duration": 5},
                active=True,
            )
        ],
    )
    result, _ = _run(operator, _enemy(hp=1000), seconds=0.1)
    # two 145% hits, then the target takes 80% ATK for 5 s
    assert result.damage_by_type["arts"] == pytest.approx(290.0)
    assert "talent:double-attack" in result.applied_effects
    assert "debuff:atk" in result.applied_effects


def test_jaksel_dodges_and_counters_during_s2() -> None:
    operator = _operator(
        "char_347_jaksel",
        hp=5000,
        atk=100,
        talents=[
            SimEffect(
                name="极速闪避",
                kind="talent",
                bb={
                    "prob": 1.0,
                    "charge_atk_speed_on_evade.attack_speed": 6,
                    "charge_atk_speed_on_evade.duration": 5,
                },
            )
        ],
        skills=[
            SimSkill(
                skill_id="skchr_jaksel_2",
                name="全神贯注！",
                duration=5,
                sp_cost=0,
                init_sp=1,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="duration",
                active=True,
            )
        ],
    )
    enemy = _enemy(atk=100, path=[GridPosition(row=0, col=1), GridPosition(row=0, col=2)])
    result, _ = _run(operator, enemy, seconds=0.1)
    assert "dodge:phys" in result.applied_effects
    assert "kit:counter" in result.applied_effects
    assert result.damage_by_type["phys"] == pytest.approx(135.0)


def test_bison_s2_keeps_guard_stance() -> None:
    operator = _operator(
        "char_325_bison",
        skills=[
            SimSkill(
                skill_id="skchr_bison_2",
                name="深化阵线",
                duration=5,
                sp_cost=0,
                init_sp=1,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="duration",
                active=True,
            )
        ],
    )
    kit = build_kit(operator)
    assert kit is not None
    stance = kit.skills["skchr_bison_2"]
    assert stance.no_attack
    assert stance.def_pct == pytest.approx(0.65)
    assert stance.taunt == 1
    result, _ = _run(operator, _enemy(), seconds=0.2)
    assert not result.damage_by_type


def test_meteo_burst_and_attack_crit() -> None:
    operator = _operator(
        "char_219_meteo",
        atk=100,
        talents=[
            SimEffect(
                name="爆破附着改装",
                kind="talent",
                bb={"atk": 0.6, "prob": 1.0},
            )
        ],
        skills=[
            SimSkill(
                skill_id="skchr_meteo_2",
                name="高爆弹头",
                duration=0,
                sp_cost=999,
                init_sp=999,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="instant",
                active=True,
                bb={"atk_scale": 2.1, "def": -170, "duration": 10},
            )
        ],
    )
    enemy = _enemy(hp=10000, path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)])
    result, _ = _run(operator, enemy, seconds=0.1)
    assert "skill-burst:skchr_meteo_2" in result.applied_effects
    assert "talent:crit" in result.applied_effects
    assert "debuff:def" in result.applied_effects
    # burst 210% x 1.6 + normal attack 100% x 1.6
    assert result.damage_by_type["phys"] == pytest.approx(496.0)


def test_whitew_silences_enemy_skills() -> None:
    skill = {
        "skill_id": "enemy-skill",
        "name": "enemy-skill",
        "prefab_key": "test",
        "cooldown": 10.0,
        "init_cooldown": 0.0,
        "atk_scale": 2.0,
        "damage_type": "arts",
    }
    from ark_gamer.simulator.scenario import SimEnemySkill

    operator = _operator(
        "char_140_whitew",
        atk=100,
        talents=[SimEffect(name="精神摧毁", kind="talent", bb={"duration": 2.0})],
    )
    enemy = SimEnemy(
        enemy_id="enemy",
        hp=10000,
        atk=100,
        speed=0,
        count=1,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
        skills=[SimEnemySkill(**skill)],
    )
    result, _ = _run(operator, enemy, seconds=0.2)
    assert "status:silence" in result.applied_effects
    assert not any(effect.startswith("enemy-skill:") for effect in result.applied_effects)


def test_indigo_binds_and_frostl_slows() -> None:
    indigo = _operator(
        "char_469_indigo",
        atk=100,
        talents=[
            SimEffect(
                name="柔光缚目",
                kind="talent",
                bb={"prob": 1.0, "duration": 1.0},
            )
        ],
    )
    result, _ = _run(indigo, _enemy(hp=1000), seconds=0.1)
    assert "status:bind" in result.applied_effects

    frostl = _operator(
        "char_193_frostl",
        atk=100,
        skills=[
            SimSkill(
                skill_id="skchr_frostl_1",
                name="寒霜枪刃",
                duration=0,
                sp_cost=0,
                init_sp=1,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="instant",
                atk_scale=1.2,
                active=True,
                bb={"move_speed": -0.28, "duration": 2},
            )
        ],
    )
    result, _ = _run(frostl, _enemy(hp=1000), seconds=0.1)
    assert "status:slow" in result.applied_effects


def test_gravel_hits_twice_for_half_damage() -> None:
    operator = _operator("char_237_gravel", atk=100)
    result, _ = _run(operator, _enemy(hp=1000), seconds=0.1)
    # two hits at 50% = one normal hit, not double damage
    assert result.damage_by_type["phys"] == pytest.approx(100.0)


def test_gravel_shield_absorbs_damage() -> None:
    operator = _operator(
        "char_237_gravel",
        hp=1000,
        atk=0,
        skills=[
            SimSkill(
                skill_id="skchr_gravel_2",
                name="鼠群",
                duration=10,
                sp_cost=999,
                init_sp=999,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="duration",
                active=True,
                bb={"hp_ratio": 1.4, "duration": 10},
            )
        ],
    )
    enemy = _enemy(atk=1000, path=[GridPosition(row=0, col=1), GridPosition(row=0, col=2)])
    bus = HookBus()
    taken: list[float] = []

    def _capture(event) -> None:
        target = event.get("target")
        if getattr(getattr(target, "spec", None), "operator_id", None) == "char_237_gravel":
            taken.append(float(event["amount"]))

    bus.on("damaged", _capture)
    scenario = SimScenario(
        scenario_id="gravel-shield",
        life=10,
        max_time_s=0.1,
        operators=[operator],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=1, hooks=bus)
    assert "kit:shield" in result.applied_effects
    assert "shield:absorb" in result.applied_effects
    assert taken and taken[0] == 0.0


def test_bluep_applies_poison_damage_over_time() -> None:
    operator = _operator(
        "char_129_bluep",
        atk=100,
        talents=[
            SimEffect(
                name="神经毒素",
                kind="talent",
                bb={"duration": 3.0, "poison_damage": 40.0},
            )
        ],
    )
    result, _ = _run(operator, _enemy(hp=1000), seconds=3.2)
    assert "dot:applied" in result.applied_effects
    assert "dot:tick" in result.applied_effects
    assert result.damage_by_type["arts"] == pytest.approx(120.0)


def test_snakek_s2_stops_attacking() -> None:
    operator = _operator(
        "char_150_snakek",
        skills=[
            SimSkill(
                skill_id="skchr_snakek_2",
                name="壳状防御",
                duration=5,
                sp_cost=999,
                init_sp=999,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="duration",
                active=True,
                def_pct=0.75,
                block_delta=1,
                hp_regen_ratio=0.01,
            )
        ],
    )
    kit = build_kit(operator)
    assert kit is not None
    assert kit.skills["skchr_snakek_2"].no_attack
    result, _ = _run(operator, _enemy(hp=1000), seconds=0.2)
    assert not result.damage_by_type


def test_bubble_debuffs_attacker_and_counters_with_defense() -> None:
    operator = _operator(
        "char_381_bubble",
        hp=10000,
        atk=0,
        defense=1000,
        talents=[
            SimEffect(
                name="尖刺盾",
                kind="talent",
                bb={"atk": -0.05, "duration": 5.0},
            )
        ],
        skills=[
            SimSkill(
                skill_id="skchr_bubble_2",
                name="“挨打”",
                duration=5,
                sp_cost=999,
                init_sp=999,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="duration",
                active=True,
                bb={"atk_scale": 0.4},
            )
        ],
    )
    enemy = _enemy(atk=100, path=[GridPosition(row=0, col=1), GridPosition(row=0, col=2)])
    result, _ = _run(operator, enemy, seconds=0.2)
    assert "debuff:atk" in result.applied_effects
    assert "kit:counter" in result.applied_effects
    # 1000 DEF x 0.4
    assert result.damage_by_type["phys"] == pytest.approx(400.0)


def test_ghost_s2_keeps_one_hp_then_self_stuns() -> None:
    operator = _operator(
        "char_143_ghost",
        hp=100,
        atk=0,
        skills=[
            SimSkill(
                skill_id="skchr_ghost_2",
                name="肉斩骨断",
                duration=1,
                sp_cost=999,
                init_sp=999,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="duration",
                active=True,
                stun_duration=10,
            )
        ],
    )
    enemy = _enemy(atk=1000, path=[GridPosition(row=0, col=1), GridPosition(row=0, col=2)])
    result, _ = _run(operator, enemy, seconds=1.1)
    assert "skill:min-hp" in result.applied_effects
    assert "status:self-stun" in result.applied_effects
    assert not any("operator lost" in warning for warning in result.warnings)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_DATA),
    reason="Stronghold 0.4.0 data is not installed",
)
def test_real_act3_data_keys_kits_by_char_id() -> None:
    data = load_stronghold_data(ACT3_DATA)
    branch = make_operator(data, "chess_char_1_01_a", GridPosition(row=9, col=5))
    meteo = make_operator(data, "chess_char_1_17_a", GridPosition(row=9, col=5))
    assert branch.char_id == "char_4207_branch"
    assert branch.name == "折桠"
    assert build_kit(branch) is not None
    assert build_kit(branch).name == "折桠"
    assert meteo.char_id == "char_219_meteo"
    assert build_kit(meteo) is not None
    assert build_kit(meteo).name == "陨星"


@pytest.mark.skipif(
    not _has_stronghold_data(ACT2_DATA),
    reason="Stronghold data is not installed",
)
def test_old_version_reusing_chess_id_does_not_get_a_kit() -> None:
    data = load_stronghold_data(ACT2_DATA)
    operator = make_operator(data, "chess_char_1_01_a", GridPosition(row=9, col=5))
    assert operator.char_id == "char_498_inside"
    assert build_kit(operator) is None


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_DATA),
    reason="Stronghold 0.4.0 data is not installed",
)
def test_every_registered_kit_runs_in_a_real_act3_scenario() -> None:
    data = load_stronghold_data(ACT3_DATA)
    chess_ids = {
        "char_4207_branch": "chess_char_1_01_a",
        "char_127_estell": "chess_char_1_02_a",
        "char_185_frncat": "chess_char_1_05_a",
        "char_347_jaksel": "chess_char_1_12_a",
        "char_325_bison": "chess_char_1_14_a",
        "char_219_meteo": "chess_char_1_17_a",
        "char_140_whitew": "chess_char_1_18_a",
        "char_469_indigo": "chess_char_1_08_a",
        "char_193_frostl": "chess_char_1_13_a",
        "char_237_gravel": "chess_char_2_06_a",
        "char_129_bluep": "chess_char_2_02_a",
        "char_150_snakek": "chess_char_2_12_a",
        "char_381_bubble": "chess_char_2_03_a",
        "char_143_ghost": "chess_char_1_03_a",
    }
    for char_id, chess_id in chess_ids.items():
        operator = make_operator(data, chess_id, GridPosition(row=9, col=5))
        assert operator.char_id == char_id
        assert operator.skills
        for skill in operator.skills:
            skill.init_sp = skill.sp_cost
        enemy = SimEnemy(
            enemy_id="dummy",
            hp=100000,
            atk=10,
            speed=1,
            count=1,
            path=[GridPosition(row=9, col=6), GridPosition(row=9, col=5)],
        )
        scenario = SimScenario(
            scenario_id=f"kit-{char_id}",
            life=10,
            max_time_s=2.0,
            operators=[operator],
            enemies=[enemy],
        )
        result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=1)
        assert result is not None
