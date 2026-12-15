from __future__ import annotations

from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.effects import skill_from_record
from ark_gamer.simulator.hooks import HookBus
from ark_gamer.simulator.kits import (
    Dot,
    Kit,
    OnHitStatus,
    SkillKit,
    Talent,
    build_kit,
    kitted_char_ids,
)
from ark_gamer.simulator.scenario import SimEffect, SimEnemy, SimOperator, SimScenario, SimSkill
from ark_gamer.simulator.wave_scenario import build_wave_scenario, make_operator

ROOT = Path(__file__).resolve().parents[1]
ACT3_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data" / "versions" / "act3autochess-v3_1"
ACT3_1_1_DATA = (
    ROOT / ".external" / "Stronghold-Protocol" / "data" / "versions" / "act3autochess-v3_1_1"
)
ACT2_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data"


def _has_stronghold_data(path: Path) -> bool:
    return (path / "config.json").is_file() and (path / "chess.json").is_file()


def _real_skill(data, chess_id: str, skill_id: str) -> dict:
    return next(skill for skill in data.chess[chess_id]["skills"] if skill["skillId"] == skill_id)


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
    sub_profession: str = "",
    splash_radius: float = 0.0,
    target_priority: str = "progress",
    direction: str = "RIGHT",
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
        sub_profession=sub_profession,
        splash_radius=splash_radius,
        target_priority=target_priority,
        direction=direction,
    )


def _enemy(
    *,
    hp: float = 100000,
    atk: float = 0,
    speed: float = 0.0,
    path: list[GridPosition] | None = None,
    skills: list | None = None,
    enemy_id: str = "enemy",
    weight: int = 0,
    static_body: bool = False,
) -> SimEnemy:
    return SimEnemy(
        enemy_id=enemy_id,
        hp=hp,
        atk=atk,
        speed=speed,
        weight=weight,
        static_body=static_body,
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
    terrain: list[str] | None = None,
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
        terrain=terrain or [],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=seed, hooks=bus)
    return result, events


def test_registry_covers_first_batch() -> None:
    assert len(kitted_char_ids()) == 143
    assert "char_4207_branch" in kitted_char_ids()
    assert "char_237_gravel" in kitted_char_ids()
    assert "char_135_halo" in kitted_char_ids()
    assert "char_4169_caledo" in kitted_char_ids()
    assert build_kit(_operator("char_unknown_operator")) is None


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_wp13_b08_b09_b10_runtime_values() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)

    lemuen = build_kit(make_operator(data, "chess_char_6_18_a", GridPosition(row=9, col=5)))
    assert lemuen is not None
    assert lemuen.skills["skchr_lemuen_3"].zone_radius == pytest.approx(1.5)
    assert any("attack@limited_hit_time 1" in note for note in lemuen.notes)

    clemnt = build_kit(make_operator(data, "chess_char_6_04_a", GridPosition(row=9, col=5)))
    assert clemnt is not None
    assert clemnt.skills["skchr_clemnt_2"].atk_scale == pytest.approx(2.65)
    assert any("max_passenger_cnt 15" in note for note in clemnt.notes)

    whitw = build_kit(make_operator(data, "chess_char_6_06_a", GridPosition(row=9, col=5)))
    assert whitw is not None
    assert whitw.skills["skchr_whitw2_3"].damage_type == "arts"
    assert any("silence_duration 2s" in note for note in whitw.notes)

    logos_operator = make_operator(data, "chess_char_6_08_a", GridPosition(row=9, col=5))
    logos_operator = logos_operator.model_copy(
        update={
            "skills": [
                skill_from_record(skill) for skill in data.chess["chess_char_6_08_a"]["skills"]
            ]
        }
    )
    logos = build_kit(logos_operator)
    assert logos is not None
    assert any("kill_atk_scale 0.9" in note and "kill_damage 1e+07" in note for note in logos.notes)

    haruka = build_kit(make_operator(data, "chess_char_6_11_a", GridPosition(row=9, col=5)))
    assert haruka is not None
    assert haruka.skills["skchr_haruka_2"].max_targets == 2

    pallas = build_kit(make_operator(data, "chess_char_6_20_a", GridPosition(row=9, col=5)))
    assert pallas is not None
    assert any("peak_performance.hp_ratio 0.8" in note for note in pallas.notes)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_wp13_b11_b12_b13_runtime_values() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)

    headb = build_kit(make_operator(data, "chess_char_5_02_a", GridPosition(row=9, col=5)))
    assert headb is not None
    assert any("attack@sluggish" in note for note in headb.notes)

    taraxa = build_kit(make_operator(data, "chess_char_3_06_a", GridPosition(row=9, col=5)))
    assert taraxa is not None
    assert taraxa.skills["skchr_taraxa_2"].max_targets == 2

    vvana = build_kit(make_operator(data, "chess_char_5_11_a", GridPosition(row=9, col=5)))
    assert vvana is not None

    tocka = build_kit(make_operator(data, "chess_char_5_25_a", GridPosition(row=9, col=5)))
    assert tocka is not None
    assert tocka.skills["skchr_tocka_3"].duration == pytest.approx(15)
    assert tocka.skills["skchr_tocka_3"].max_targets == 4

    nymph_operator = make_operator(data, "chess_char_6_10_a", GridPosition(row=9, col=5))
    nymph_operator = nymph_operator.model_copy(
        update={
            "skills": [
                skill_from_record(skill) for skill in data.chess["chess_char_6_10_a"]["skills"]
            ]
        }
    )
    nymph = build_kit(nymph_operator)
    assert nymph is not None
    assert nymph.skills["skchr_nymph_3"].atk_scale == pytest.approx(1)

    blkkgt_operator = make_operator(data, "chess_char_6_14_a", GridPosition(row=9, col=5))
    blkkgt_operator = blkkgt_operator.model_copy(
        update={
            "skills": [
                skill_from_record(skill) for skill in data.chess["chess_char_6_14_a"]["skills"]
            ]
        }
    )
    blkkgt = build_kit(blkkgt_operator)
    assert blkkgt is not None
    assert blkkgt.skills["skchr_blkkgt_2"].hits == 2
    assert any("blocked].trig_cnt 3" in note for note in blkkgt.notes)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_wp13_b09_closur_and_lmlee_hooks() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    closur = build_kit(make_operator(data, "chess_char_5_21_a", GridPosition(row=9, col=5)))
    assert closur is not None
    assert closur.skills["skchr_closur_3"].on_hit == (
        OnHitStatus(key="slow", duration=3.0, value=0.04),
    )
    lmlee_operator = make_operator(data, "chess_char_5_19_a", GridPosition(row=9, col=5))
    lmlee_operator = lmlee_operator.model_copy(
        update={
            "skills": [
                skill_from_record(skill) for skill in data.chess["chess_char_5_19_a"]["skills"]
            ]
        }
    )
    lmlee = build_kit(lmlee_operator)
    assert lmlee is not None
    assert lmlee.skills["skchr_lmlee_3"].push_force == 1


@pytest.mark.skipif(not _has_stronghold_data(ACT3_DATA), reason="Stronghold data is not installed")
def test_every_registered_kit_runs_a_smoke_scenario() -> None:
    data = load_stronghold_data(ACT3_DATA)
    by_char: dict[str, str] = {}
    for chess_id, raw in data.chess.items():
        if not isinstance(raw, dict):
            continue
        char_id = str(raw.get("charId") or "")
        if char_id:
            by_char.setdefault(char_id, chess_id)
    missing = sorted(char_id for char_id in kitted_char_ids() if char_id not in by_char)
    # 镜匠 was added in V3_1_1; this fixture is the V3_1 table.  Its own
    # real-data smoke test runs against ACT3_1_1_DATA below.
    assert missing == ["char_4169_caledo"]
    for char_id in sorted(kitted_char_ids()):
        if char_id not in by_char:
            continue
        operator = make_operator(data, by_char[char_id], GridPosition(row=0, col=1))
        scenario = SimScenario(
            scenario_id=f"kit-smoke-{char_id}",
            life=5,
            max_time_s=0.05,
            operators=[operator],
            enemies=[_enemy(hp=1000)],
        )
        DeterministicBattleSimulator().simulate_scenario(scenario, seed=1)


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


def test_skgoat_applies_sluggish_on_hit() -> None:
    operator = _operator("char_183_skgoat", atk=100, interval=0.1)
    result, _ = _run(operator, _enemy(hp=1000), seconds=0.05)
    assert "status:sluggish" in result.applied_effects


def test_varkis_s1_hits_three_times() -> None:
    operator = _operator(
        "char_4166_varkis",
        atk=100,
        interval=0.1,
        skills=[
            SimSkill(
                skill_id="skchr_varkis_1",
                name="迅击",
                duration=0,
                sp_cost=0,
                init_sp=1,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="instant",
                active=True,
            )
        ],
    )
    result, _ = _run(operator, _enemy(hp=10000), seconds=0.05)
    assert result.damage_by_type["phys"] == pytest.approx(300.0)


def test_utage_s2_converts_attacks_to_arts() -> None:
    operator = _operator(
        "char_337_utage",
        atk=100,
        interval=0.1,
        skills=[
            SimSkill(
                skill_id="skchr_utage_2",
                name=" specialist",
                duration=14,
                sp_cost=0,
                init_sp=0,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="duration",
                atk_pct=0.65,
                bb={"atk": 0.65, "hp_ratio": 0.5},
                active=True,
            )
        ],
    )
    result, _ = _run(operator, _enemy(hp=10000), seconds=0.05)
    assert result.damage_by_type["arts"] == pytest.approx(165.0)
    assert "kit:self-damage" in result.applied_effects


def test_podego_aura_buffs_support_ally() -> None:
    caster = _operator(
        "char_258_podego",
        name="podego",
        atk=0,
        block=0,
        talents=[SimEffect(name="园丁", kind="talent", bb={"atk": 0.07})],
        sub_profession="slower",
    )
    ally = _operator(
        "char_test_support",
        name="support",
        atk=100,
        block=0,
        interval=0.1,
        col=2,
        range_cols=(1,),
        sub_profession="slower",
    )
    enemy = _enemy(hp=1000, path=[GridPosition(row=0, col=3), GridPosition(row=0, col=4)])
    scenario = SimScenario(
        scenario_id="aura",
        life=10,
        max_time_s=0.05,
        operators=[caster, ally],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=1)
    assert result.damage_by_type["phys"] == pytest.approx(107.0)


def test_liesel_cluster_bonus_applies_to_splash() -> None:
    operator = _operator(
        "char_4031_liesel",
        atk=100,
        interval=0.1,
        damage_type="arts",
        splash_radius=1.1,
        talents=[
            SimEffect(
                name="执笔",
                kind="talent",
                bb={"damage_scale": 1.15, "min_target_cnt": 3},
            )
        ],
    )
    enemies = [
        _enemy(
            hp=10000,
            enemy_id=f"enemy-{index}",
            path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
        )
        for index in range(3)
    ]
    scenario = SimScenario(
        scenario_id="liesel",
        life=10,
        max_time_s=0.05,
        operators=[operator],
        enemies=enemies,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=1)
    assert result.damage_by_type["arts"] == pytest.approx(345.0)


def test_snhunt_skill_start_cold_and_beast_hit() -> None:
    operator = _operator(
        "char_4211_snhunt",
        atk=100,
        talents=[
            SimEffect(
                name="裂云",
                kind="talent",
                bb={"atk_scale": 1.55, "cold": 2},
            )
        ],
        skills=[
            SimSkill(
                skill_id="skchr_snhunt_2",
                name="风雪连弩",
                duration=0,
                sp_cost=0,
                init_sp=0,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="instant",
                active=True,
            )
        ],
    )
    result, _ = _run(operator, _enemy(hp=10000), seconds=0.1)
    assert "status:cold" in result.applied_effects
    assert result.damage_by_type["phys"] >= 155.0


def test_podego_s2_spore_zone_pulses() -> None:
    operator = _operator(
        "char_258_podego",
        atk=100,
        interval=1000,
        sub_profession="slower",
        skills=[
            SimSkill(
                skill_id="skchr_podego_2",
                name="孢子扩散",
                duration=0,
                sp_cost=0,
                init_sp=0,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="instant",
                bb={"atk_scale": 0.5, "projectile_delay_time": 5},
                active=True,
            )
        ],
    )
    result, _ = _run(operator, _enemy(hp=1000), seconds=0.05)
    assert "kit:zone" in result.applied_effects
    assert "kit:zone-pulse" in result.applied_effects
    assert result.damage_by_type["arts"] == pytest.approx(50.0)
    assert "status:slow" in result.applied_effects
    assert "status:silence" in result.applied_effects


def test_cammou_drone_adds_arts_damage() -> None:
    operator = _operator(
        "char_328_cammou",
        atk=100,
        interval=0.1,
        sub_profession="funnel",
        skills=[
            SimSkill(
                skill_id="skchr_cammou_2",
                name="同频共振",
                duration=10,
                sp_cost=0,
                init_sp=0,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="duration",
                active=True,
            )
        ],
    )
    result, _ = _run(operator, _enemy(hp=10000), seconds=0.05)
    assert "kit:drone" in result.applied_effects
    assert result.damage_by_type["arts"] > 0


def test_push_displacement_and_weight_resistance() -> None:
    operator = _operator(
        "char_400_weedy",
        atk=100,
        interval=0.1,
        col=1,
        direction="RIGHT",
        skills=[
            SimSkill(
                skill_id="skchr_weedy_2",
                name="水炮模式",
                duration=10,
                sp_cost=0,
                init_sp=0,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="duration",
                active=True,
            )
        ],
    )
    light = _enemy(
        hp=10000,
        enemy_id="light",
        weight=0,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
    )
    result, _ = _run(operator, light, seconds=0.05)
    assert "displace:push" in result.applied_effects

    heavy = _enemy(
        hp=10000,
        enemy_id="heavy",
        weight=4,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
    )
    heavy_result, _ = _run(operator, heavy, seconds=0.05)
    assert "displace:push" not in heavy_result.applied_effects


def test_pull_displacement_moves_enemy_toward_operator() -> None:
    operator = _operator(
        "char_474_glady",
        atk=100,
        interval=0.1,
        col=2,
        direction="RIGHT",
        range_cols=(1, 2),
        skills=[
            SimSkill(
                skill_id="skchr_glady_1",
                name="缺水的大洋裂断",
                duration=0,
                sp_cost=0,
                init_sp=0,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="instant",
                active=True,
            )
        ],
    )
    enemy = _enemy(
        hp=10000,
        enemy_id="pull-target",
        weight=0,
        path=[
            GridPosition(row=0, col=4),
            GridPosition(row=0, col=3),
            GridPosition(row=0, col=2),
        ],
    )
    result, _ = _run(operator, enemy, seconds=0.05)
    assert "displace:pull" in result.applied_effects


def test_no_displace_immune_enemy_is_not_pushed() -> None:
    operator = _operator(
        "char_400_weedy",
        atk=100,
        interval=0.1,
        col=1,
        direction="RIGHT",
        skills=[
            SimSkill(
                skill_id="skchr_weedy_2",
                name="水炮模式",
                duration=10,
                sp_cost=0,
                init_sp=0,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="duration",
                active=True,
            )
        ],
    )
    enemy = _enemy(
        hp=10000,
        enemy_id="immune",
        weight=0,
        static_body=False,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
    )
    enemy.no_displace = True
    result, _ = _run(operator, enemy, seconds=0.05)
    assert "displace:immune" in result.applied_effects
    assert "displace:push" not in result.applied_effects


def test_push_wall_collision_stuns_and_repaths() -> None:
    operator = _operator(
        "char_400_weedy",
        atk=100,
        interval=0.1,
        col=1,
        direction="RIGHT",
        skills=[
            SimSkill(
                skill_id="skchr_weedy_2",
                name="水炮模式",
                duration=10,
                sp_cost=0,
                init_sp=0,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="duration",
                active=True,
            )
        ],
    )
    enemy = _enemy(
        hp=10000,
        enemy_id="wall-target",
        weight=0,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
    )
    result, _ = _run(operator, enemy, seconds=0.05, terrain=["..##"])
    assert "displace:blocked:wall" in result.applied_effects
    assert "status:unbalance" in result.applied_effects


def test_push_body_collision_stuns() -> None:
    operator = _operator(
        "char_400_weedy",
        atk=100,
        interval=0.1,
        col=1,
        direction="RIGHT",
        skills=[
            SimSkill(
                skill_id="skchr_weedy_2",
                name="水炮模式",
                duration=10,
                sp_cost=0,
                init_sp=0,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="duration",
                active=True,
            )
        ],
    )
    target = _enemy(
        hp=10000,
        enemy_id="pushed",
        weight=0,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
    )
    body = _enemy(
        hp=10000,
        enemy_id="body",
        weight=0,
        path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)],
    )
    scenario = SimScenario(
        scenario_id="body-block",
        life=10,
        max_time_s=0.05,
        operators=[operator],
        enemies=[target, body],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=1)
    assert "displace:blocked:body" in result.applied_effects
    assert "status:unbalance" in result.applied_effects


def test_displacement_next_frame_blocks_from_new_body_position(monkeypatch) -> None:
    custom = Kit(
        char_id="char_test_push",
        name="push-test",
        skills={
            "push": SkillKit(
                duration=10,
                push_force=0,
                push_mode="directional",
            )
        },
    )
    monkeypatch.setattr(
        "ark_gamer.simulator.deterministic.build_kit",
        lambda operator: custom,
    )
    pusher = _operator(
        "char_test_push",
        atk=0,
        interval=1000,
        col=1,
        direction="RIGHT",
        skills=[
            SimSkill(
                skill_id="push",
                name="push",
                duration=10,
                sp_cost=0,
                init_sp=0,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="duration",
                active=True,
            )
        ],
    )
    blocker = _operator("char_blocker", atk=0, interval=1000, col=4, direction="RIGHT")
    enemy = _enemy(
        hp=10000,
        enemy_id="displaced-block",
        weight=0,
        speed=1.0,
        path=[
            GridPosition(row=0, col=2),
            GridPosition(row=0, col=3),
            GridPosition(row=0, col=4),
            GridPosition(row=0, col=5),
        ],
    )
    frames: dict[float, tuple[bool, str | None, bool, float, float]] = {}
    bus = HookBus()

    def on_tick(event) -> None:
        if event["time"] <= 1.0 / 30.0 + 1e-9 and event["enemies"]:
            enemy_state = event["enemies"][0]
            frames[round(event["time"], 6)] = (
                enemy_state.off_path,
                None if enemy_state.blocked_by is None else enemy_state.blocked_by.spec.operator_id,
                bool(enemy_state.repath),
                enemy_state.row,
                enemy_state.col,
            )

    bus.on("tick", on_tick)
    scenario = SimScenario(
        scenario_id="displaced-block",
        life=10,
        max_time_s=0.1,
        operators=[pusher, blocker],
        enemies=[enemy],
    )
    DeterministicBattleSimulator().simulate_scenario(scenario, seed=1, hooks=bus)
    assert 0.0 in frames
    assert round(1.0 / 30.0, 6) in frames
    pushed_off_path, pushed_blocker, pushed_has_repath, _, pushed_col = frames[0.0]
    assert pushed_off_path
    assert pushed_blocker is None
    assert pushed_has_repath
    assert pushed_col > 3.5
    next_off_path, next_blocker, _, _, _ = frames[round(1.0 / 30.0, 6)]
    assert next_off_path
    assert next_blocker == "char_blocker"


def test_push_repath_completes() -> None:
    operator = _operator(
        "char_400_weedy",
        atk=0,
        interval=1000,
        col=1,
        direction="RIGHT",
        skills=[
            SimSkill(
                skill_id="skchr_weedy_2",
                name="水炮模式",
                duration=10,
                sp_cost=0,
                init_sp=0,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="duration",
                active=True,
            )
        ],
    )
    enemy = _enemy(
        hp=10000,
        enemy_id="repath",
        weight=0,
        speed=3.0,
        path=[
            GridPosition(row=0, col=2),
            GridPosition(row=0, col=3),
            GridPosition(row=0, col=4),
            GridPosition(row=0, col=5),
            GridPosition(row=0, col=6),
        ],
    )
    result, _ = _run(operator, enemy, seconds=1.8)
    assert "displace:repath" in result.applied_effects
    assert "displace:repath-complete" in result.applied_effects


def test_siegesniper_targets_heaviest_enemy_first() -> None:
    operator = _operator(
        "char_4221_ju",
        atk=100,
        interval=0.1,
        col=1,
        target_priority="heaviest",
    )
    light = _enemy(
        hp=10000,
        enemy_id="light",
        weight=0,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
    )
    heavy = _enemy(
        hp=10000,
        enemy_id="heavy",
        weight=3,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
    )
    events: list[str] = []
    bus = HookBus()
    bus.on(
        "damaged",
        lambda event: events.append(
            getattr(getattr(event.get("target"), "spec", None), "enemy_id", "")
        ),
    )
    scenario = SimScenario(
        scenario_id="weight-priority",
        life=10,
        max_time_s=0.05,
        operators=[operator],
        enemies=[light, heavy],
    )
    DeterministicBattleSimulator().simulate_scenario(scenario, seed=1, hooks=bus)
    assert events
    assert events[0] == "heavy"


def test_weedy_s3_rupture_damages_per_tile_moved() -> None:
    operator = _operator(
        "char_400_weedy",
        atk=100,
        interval=1000,
        col=1,
        direction="RIGHT",
        skills=[
            SimSkill(
                skill_id="skchr_weedy_3",
                name="液氮大炮",
                duration=0,
                sp_cost=0,
                init_sp=0,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="instant",
                bb={
                    "atk_scale": 2.9,
                    "force": 1,
                    "value": 1200,
                    "dist": 1,
                    "duration": 5,
                    "interval": 0.066,
                },
                active=True,
            )
        ],
    )
    enemy = _enemy(
        hp=100000,
        enemy_id="rupture-target",
        weight=0,
        path=[
            GridPosition(row=0, col=2),
            GridPosition(row=0, col=3),
            GridPosition(row=0, col=4),
            GridPosition(row=0, col=5),
        ],
    )
    result, _ = _run(operator, enemy, seconds=0.1)
    assert "rupture:applied" in result.applied_effects
    assert "rupture:tick" in result.applied_effects
    assert result.damage_by_type["true"] >= 2040.0


def test_displacement_damage_scales_with_tiles_moved(monkeypatch) -> None:
    custom = Kit(
        char_id="char_test_push",
        name="push-test",
        skills={
            "push": SkillKit(
                duration=10,
                push_force=0,
                push_mode="directional",
                push_damage_scale=0.5,
                displacement_damage_type="arts",
            )
        },
    )
    monkeypatch.setattr(
        "ark_gamer.simulator.deterministic.build_kit",
        lambda operator: custom,
    )
    operator = _operator(
        "char_test_push",
        atk=100,
        interval=0.1,
        col=1,
        direction="RIGHT",
        skills=[
            SimSkill(
                skill_id="push",
                name="push",
                duration=10,
                sp_cost=0,
                init_sp=0,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="duration",
                active=True,
            )
        ],
    )
    enemy = _enemy(
        hp=10000,
        enemy_id="push-damage",
        weight=0,
        path=[
            GridPosition(row=0, col=2),
            GridPosition(row=0, col=3),
            GridPosition(row=0, col=4),
        ],
    )
    result, _ = _run(operator, enemy, seconds=0.05)
    assert "displace:damage" in result.applied_effects
    assert result.damage_by_type["arts"] == pytest.approx(85.0)


def test_surtr_undying_survives_lethal_hit() -> None:
    operator = _operator(
        "char_350_surtr",
        hp=10,
        atk=0,
        interval=1000,
        block=1,
    )
    enemy = _enemy(
        hp=10000,
        atk=1000,
        speed=0,
        path=[GridPosition(row=0, col=1), GridPosition(row=0, col=2)],
    )
    result, _ = _run(operator, enemy, seconds=0.1)
    assert "talent:undying" in result.applied_effects


def test_penance_deploy_shield_and_reflect() -> None:
    operator = _operator(
        "char_4065_judge",
        hp=1000,
        atk=100,
        interval=1000,
        block=1,
        talents=[
            SimEffect(
                name="律法卫士",
                kind="talent",
                bb={"born_hp_ratio": 0.55, "atk_scale": 0.53},
            )
        ],
    )
    enemy = _enemy(
        hp=10000,
        atk=1000,
        speed=0,
        path=[GridPosition(row=0, col=1), GridPosition(row=0, col=2)],
    )
    result, _ = _run(operator, enemy, seconds=0.1)
    assert "talent:deploy-shield" in result.applied_effects
    assert "shield:absorb" in result.applied_effects
    assert "talent:damage-reflect" in result.applied_effects
    assert result.damage_by_type["arts"] == pytest.approx(53.0)


def test_dusk_gains_attack_stack_on_kill() -> None:
    operator = _operator(
        "char_2015_dusk",
        atk=1000,
        interval=0.1,
        block=1,
        talents=[
            SimEffect(
                name="化境",
                kind="talent",
                bb={"atk": 0.02, "max_stack_cnt": 18},
            )
        ],
    )
    enemy = _enemy(
        hp=10,
        atk=0,
        speed=0,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
    )
    result, _ = _run(operator, enemy, seconds=0.1)
    assert "talent:kill-atk" in result.applied_effects


def test_mizuki_extra_arts_hit() -> None:
    operator = _operator(
        "char_437_mizuki",
        atk=100,
        interval=0.1,
        talents=[
            SimEffect(
                name="创伤性癔症",
                kind="talent",
                bb={"attack@mizuki_t_1.atk_scale": 0.5},
            )
        ],
    )
    result, _ = _run(operator, _enemy(hp=10000), seconds=0.05)
    assert "talent:extra-arts-hit" in result.applied_effects
    assert result.damage_by_type["arts"] == pytest.approx(50.0)


def test_status_catalog_applies_freeze_sleep_fear_disarm(monkeypatch) -> None:
    custom = Kit(
        char_id="char_test_status",
        name="status-test",
        talent=Talent(
            on_hit=(
                OnHitStatus(key="freeze", duration=1.0),
                OnHitStatus(key="sleep", duration=1.0),
                OnHitStatus(key="fear", duration=1.0),
                OnHitStatus(key="disarm", duration=1.0),
            )
        ),
    )
    monkeypatch.setattr(
        "ark_gamer.simulator.deterministic.build_kit",
        lambda operator: custom,
    )
    operator = _operator("char_test_status", atk=100, interval=0.1)
    result, _ = _run(operator, _enemy(hp=10000), seconds=0.05)
    assert "status:freeze" in result.applied_effects
    assert "status:sleep" in result.applied_effects
    assert "status:fear" in result.applied_effects
    assert "status:disarm" in result.applied_effects


def test_stack_aspd_kit_fields() -> None:
    halo = build_kit(
        _operator(
            "char_135_halo",
            talents=[
                SimEffect(
                    name="星源",
                    kind="talent",
                    bb={"attack_speed": 3, "interval": 15, "max_stack_cnt": 5},
                )
            ],
        )
    )
    assert halo is not None
    assert halo.talent.stack_aspd == pytest.approx(3.0)
    assert halo.talent.stack_interval == pytest.approx(15.0)
    assert halo.talent.stack_max == 5

    astesi = build_kit(
        _operator(
            "char_274_astesi",
            talents=[
                SimEffect(
                    name="星极",
                    kind="talent",
                    bb={"attack_speed": 3, "interval": 20, "max_stack_cnt": 5},
                )
            ],
        )
    )
    assert astesi is not None
    assert astesi.talent.arts_fragile_blocked == pytest.approx(0.1)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_DATA),
    reason="Stronghold 0.4.0 data is not installed",
)
def test_real_act3_enemy_weight_and_static_body_are_parsed() -> None:
    scenario = build_wave_scenario(
        ACT3_DATA,
        "act3autochess_03",
        [("chess_char_1_01_a", GridPosition(row=9, col=5), "RIGHT")],
        match_seed=1,
        round_number=3,
    )
    assert scenario.terrain
    assert any(enemy.weight > 0 for enemy in scenario.enemies)
    raw = build_wave_scenario(
        ACT3_DATA,
        "act3autochess_03",
        [("chess_char_1_01_a", GridPosition(row=9, col=5), "RIGHT")],
    )
    assert any(enemy.static_body for enemy in raw.enemies)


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
    chess_by_char: dict[str, str] = {}
    for chess_id, raw in data.chess.items():
        if not isinstance(raw, dict) or chess_id.endswith("_b"):
            continue
        char_id = str(raw.get("charId") or "")
        if char_id:
            chess_by_char.setdefault(char_id, chess_id)
    for char_id in kitted_char_ids():
        chess_id = chess_by_char.get(char_id)
        if chess_id is None:
            # 镜匠 only exists in V3_1_1; see its dedicated test below.
            continue
        operator = make_operator(data, chess_id, GridPosition(row=9, col=5))
        assert operator.char_id == char_id
        assert build_kit(operator) is not None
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
            max_time_s=1.0,
            operators=[operator],
            enemies=[enemy],
        )
        result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=1)
        assert result is not None


def test_branch_s2_trembles_ground_enemies_at_skill_start() -> None:
    operator = _operator(
        "char_4207_branch",
        atk=10,
        interval=1000,
        skills=[
            SimSkill(
                skill_id="skchr_branch_2",
                name="生存决心",
                duration=5,
                sp_cost=0,
                init_sp=1,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="duration",
                tremble_duration=5,
                active=True,
            )
        ],
    )
    enemy = _enemy(
        hp=10000,
        atk=100,
        speed=0,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
    )
    result, _ = _run(operator, enemy, seconds=0.1)
    assert "status:tremble" in result.applied_effects


def test_siege2_talent_trembles_each_enemy_only_on_first_damage() -> None:
    operator = _operator(
        "char_1019_siege2",
        atk=1,
        interval=0.1,
        block=0,
        range_cols=(1, 2),
        talents=[
            SimEffect(
                name="无拘的锋芒",
                kind="talent",
                desc="对每个敌人首次造成伤害时，使其战栗5（+1）秒",
                bb={"not_combat": 5},
            )
        ],
    )
    enemy = _enemy(
        hp=10000,
        speed=0,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
    )
    tremble_values: list[float] = []
    bus = HookBus()

    def on_tick(event) -> None:
        for enemy_state in event["enemies"]:
            if enemy_state.tremble_until > 0:
                tremble_values.append(enemy_state.tremble_until)

    bus.on("tick", on_tick)
    scenario = SimScenario(
        scenario_id="first-hit-tremble",
        life=10,
        max_time_s=0.6,
        operators=[operator],
        enemies=[enemy],
    )
    DeterministicBattleSimulator().simulate_scenario(scenario, seed=1, hooks=bus)
    assert tremble_values
    # Later hits must not refresh the first-hit tremble.
    assert len({round(value, 6) for value in tremble_values}) == 1


def test_degenbrecher_crit_also_applies_tremble() -> None:
    operator = _operator(
        "char_4116_blkkgt",
        atk=100,
        interval=0.1,
        block=0,
        range_cols=(1, 2),
        talents=[
            SimEffect(
                name="“天生的武者”",
                kind="talent",
                desc="造成伤害时有100%的几率攻击力提升至165%，并使目标战栗5秒",
                bb={"prob": 1.0, "atk_scale": 1.65, "not_combat": 5},
            )
        ],
    )
    result, _ = _run(operator, _enemy(hp=10000), seconds=0.1)
    assert "talent:crit" in result.applied_effects
    assert "status:tremble" in result.applied_effects


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_DATA),
    reason="Stronghold 0.4.0 data is not installed",
)
def test_real_act3_hp_aspd_and_tremble_talents_parse() -> None:
    from ark_gamer.simulator.deterministic import _hp_aspd_bonus, _make_operator_state

    data = load_stronghold_data(ACT3_DATA)
    utage = make_operator(data, "chess_char_2_16_a", GridPosition(row=9, col=5))
    state = _make_operator_state(utage)
    assert state.hp_aspd_max == pytest.approx(75.0)
    assert state.hp_aspd_threshold == pytest.approx(0.4)
    state.hp = state.max_hp * 0.4
    assert _hp_aspd_bonus(state) == pytest.approx(75.0)

    helage = make_operator(data, "chess_char_4_03_a", GridPosition(row=9, col=5))
    state = _make_operator_state(helage)
    assert state.hp_aspd_max == pytest.approx(100.0)
    assert state.hp_aspd_threshold == pytest.approx(0.3)
    state.hp = state.max_hp * 0.3
    assert _hp_aspd_bonus(state) == pytest.approx(100.0)

    branch = make_operator(data, "chess_char_1_01_a", GridPosition(row=9, col=5))
    branch_skill = next(skill for skill in branch.skills if skill.skill_id == "skchr_branch_2")
    assert branch_skill.tremble_duration == pytest.approx(5.0)

    siege2 = make_operator(data, "chess_char_5_14_a", GridPosition(row=9, col=5))
    assert build_kit(siege2).talent.first_hit_tremble == pytest.approx(5.0)

    degenbrecher = make_operator(data, "chess_char_6_14_a", GridPosition(row=9, col=5))
    assert build_kit(degenbrecher).talent.crit_tremble == pytest.approx(5.0)


def test_caledo_kit_reads_talent_ratios_and_skill_shapes() -> None:
    operator = _operator(
        "char_4169_caledo",
        talents=[
            SimEffect(
                name="工匠的素养",
                kind="talent",
                bb={"max_hp": 0, "hp_ratio_1": 0.02, "hp_ratio_2": 0.05},
            )
        ],
        skills=[
            SimSkill(
                skill_id="skchr_caledo_1",
                name="无公差切割",
                duration=0,
                sp_cost=0,
                init_sp=0,
                sp_type="INCREASE_WHEN_TAKEN_DAMAGE",
                runtime_kind="instant",
                bb={"atk_scale": 2.2},
                active=True,
            ),
            SimSkill(
                skill_id="skchr_caledo_2",
                name="多面镜",
                duration=35,
                sp_cost=0,
                init_sp=0,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind="duration",
                bb={"atk": 0.7, "max_hp": 0.6},
                active=True,
            ),
        ],
    )
    kit = build_kit(operator)
    assert kit is not None
    assert kit.name == "op"
    assert kit.skills["skchr_caledo_1"].atk_scale == pytest.approx(2.2)
    assert kit.skills["skchr_caledo_1"].hit_all_blocked
    assert kit.skills["skchr_caledo_2"].hit_all_blocked
    # The talent's max_hp 0 is not a stat; the two burst ratios are read but
    # cannot be executed until the engine has a burst-conditioned regen hook.
    assert kit.ignored_talent_keys == ("max_hp", "hp_ratio_1", "hp_ratio_2")
    assert any("hp_ratio_1=2%" in note and "hp_ratio_2=5%" in note for note in kit.notes)


def test_caledo_s1_hits_every_blocked_enemy() -> None:
    operator = _operator(
        "char_4169_caledo",
        atk=100,
        block=2,
        interval=1000.0,
        range_cols=(0, 1),
        skills=[
            SimSkill(
                skill_id="skchr_caledo_1",
                name="无公差切割",
                duration=0,
                sp_cost=0,
                init_sp=0,
                sp_type="INCREASE_WHEN_TAKEN_DAMAGE",
                runtime_kind="instant",
                cast_at_s=0.0,
                bb={"atk_scale": 2.0},
                active=True,
            )
        ],
    )
    blocked = [
        SimEnemy(
            enemy_id=f"blocked-{index}",
            hp=10000,
            atk=0,
            speed=1,
            count=1,
            path=[GridPosition(row=0, col=1), GridPosition(row=0, col=2)],
        )
        for index in range(2)
    ]
    scenario = SimScenario(
        scenario_id="caledo-s1-blocked",
        life=10,
        max_time_s=0.1,
        operators=[operator],
        enemies=blocked,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=1)
    # Two blocked enemies each take 200% ATK; without hit_all_blocked only one
    # would be selected by the default single-target attack.
    assert result.damage_by_type["phys"] == pytest.approx(400.0)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_caledo_kit_uses_v3_1_1_data() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    operator = make_operator(data, "chess_char_1_20_a", GridPosition(row=9, col=5))
    assert operator.char_id == "char_4169_caledo"
    assert operator.name == "镜匠"
    kit = build_kit(operator)
    assert kit is not None
    assert kit.char_id == "char_4169_caledo"
    assert kit.name == "镜匠"
    assert set(kit.skills) == {"skchr_caledo_2"}
    assert kit.skills["skchr_caledo_2"].hit_all_blocked
    assert kit.ignored_talent_keys == ("max_hp", "hp_ratio_1", "hp_ratio_2")
    assert any("hp_ratio_1=2%" in note and "hp_ratio_2=5%" in note for note in kit.notes)
    s2 = next(skill for skill in operator.skills if skill.skill_id == "skchr_caledo_2")
    assert s2.atk_pct == pytest.approx(0.7)
    assert s2.hp_pct == pytest.approx(0.6)

    for skill in operator.skills:
        skill.init_sp = skill.sp_cost
    scenario = SimScenario(
        scenario_id="caledo-real-smoke",
        life=10,
        max_time_s=1.0,
        operators=[operator],
        enemies=[
            SimEnemy(
                enemy_id="dummy",
                hp=100000,
                atk=10,
                speed=1,
                count=1,
                path=[GridPosition(row=9, col=6), GridPosition(row=9, col=5)],
            )
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=1)
    assert result is not None


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_headb2_s3_atk_base_and_step_become_five_hits() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.chess["chess_char_5_02_a"]
    raw_s3 = next(skill for skill in raw["skills"] if skill["skillId"] == "skchr_headb2_3")
    assert raw_s3["bb"]["atk_base"] == pytest.approx(0.65)
    assert raw_s3["bb"]["atk_step"] == pytest.approx(0.3)
    s3 = skill_from_record(raw_s3)
    s3.init_sp = s3.sp_cost
    operator = _operator("char_1051_headb2", atk=100, interval=1000, skills=[s3])

    kit = build_kit(operator)
    assert kit is not None
    hammer = kit.skills["skchr_headb2_3"]
    # Five hammers at +65%, +95%, +125%, +155% and +185% ATK.
    assert hammer.hits == 5
    assert hammer.atk_pct == pytest.approx(1.25)
    assert any(
        "atk_base 0.65" in note and "atk_step 0.3" in note and "5 hits" in note
        for note in kit.notes
    )

    # 5 × 190% × (1 + 1.25) ATK is the five-hammer total against one target.
    kitted, _ = _run(operator, _enemy(hp=100000), seconds=0.1)
    baseline_operator = operator.model_copy(update={"char_id": "char_test_headb2"})
    baseline, _ = _run(baseline_operator, _enemy(hp=100000), seconds=0.1)
    assert kitted.damage_by_type["phys"] == pytest.approx(baseline.damage_by_type["phys"] * 11.25)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_amiya3_s2_debuff_duration_slows_the_target() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.chess["chess_char_5_26_a"]
    raw_s2 = next(skill for skill in raw["skills"] if skill["skillId"] == "skchr_amiya3_2")
    assert raw_s2["bb"]["amiya3_s_2[debuff].duration"] == pytest.approx(6.0)
    assert raw_s2["bb"]["amiya3_s_2[debuff].move_speed"] == pytest.approx(-0.6)
    s2 = skill_from_record(raw_s2)
    s2.init_sp = s2.sp_cost
    operator = _operator(
        "char_1037_amiya3",
        atk=100,
        interval=1000,
        sub_profession="incantationmedic",
        skills=[s2],
    )

    kit = build_kit(operator)
    assert kit is not None
    status = kit.skills["skchr_amiya3_2"].on_hit[0]
    assert status == OnHitStatus(key="slow", duration=6.0, value=0.6)

    result, _ = _run(operator, _enemy(hp=100000), seconds=0.2)
    assert "status:slow" in result.applied_effects


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_lemuen_add_count_raises_ammo_magazines() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    operator = make_operator(data, "chess_char_6_18_a", GridPosition(row=9, col=5))
    assert operator.char_id == "char_4193_lemuen"
    skill = operator.skills[0]
    assert skill.skill_id == "skchr_lemuen_3"
    assert skill.ammo == 5

    kit = build_kit(operator)
    assert kit is not None
    assert kit.skills["skchr_lemuen_3"].ammo == 6

    skill.init_sp = skill.sp_cost
    ammo_seen: list[int] = []
    bus = HookBus()

    def on_tick(event) -> None:
        ammo_seen.extend(state.ammo_remaining for state in event["operators"])

    bus.on("tick", on_tick)
    scenario = SimScenario(
        scenario_id="lemuen-ammo",
        life=10,
        max_time_s=0.1,
        operators=[operator],
        enemies=[
            SimEnemy(
                enemy_id="dummy",
                hp=100000,
                atk=0,
                speed=0,
                count=1,
                path=[GridPosition(row=9, col=6), GridPosition(row=9, col=7)],
            )
        ],
    )
    DeterministicBattleSimulator().simulate_scenario(scenario, seed=1, hooks=bus)
    assert max(ammo_seen, default=0) == 6


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_oxi_arcane_keys_reach_the_operator_state() -> None:
    from ark_gamer.simulator.deterministic import _make_operator_state

    data = load_stronghold_data(ACT3_1_1_DATA)
    operator = make_operator(data, "chess_char_6_16_a", GridPosition(row=9, col=5))
    assert operator.char_id == "char_4247_oxi"
    state = _make_operator_state(operator)
    assert state.arcane_idle_delay == pytest.approx(3.0)
    assert state.arcane_step_interval == pytest.approx(0.5)
    assert state.arcane_step == pytest.approx(0.03)
    assert state.arcane_max == pytest.approx(0.18)

    kit = build_kit(operator)
    assert kit is not None
    assert any("data-driven" in note for note in kit.notes)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_partial_wp13_keys_are_documented_in_kit_notes() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)

    rosmon = make_operator(data, "chess_char_5_15_a", GridPosition(row=9, col=5))
    assert any("add_times +2" in note for note in build_kit(rosmon).notes)

    blaze2 = make_operator(data, "chess_char_6_02_a", GridPosition(row=9, col=5))
    assert any("ammo_recover +2" in note for note in build_kit(blaze2).notes)

    logos = make_operator(data, "chess_char_6_08_a", GridPosition(row=9, col=5))
    assert any(
        "atk_addition" in note and "+165" in note and "-10" in note
        for note in build_kit(logos).notes
    )

    thorn2_raw = data.chess["chess_char_6_01_a"]
    thorn2_s3 = next(
        skill for skill in thorn2_raw["skills"] if skill["skillId"] == "skchr_thorn2_3"
    )
    assert thorn2_s3["bb"]["atk_per_interval"] == pytest.approx(-0.006)
    thorn2 = _operator("char_1039_thorn2", skills=[skill_from_record(thorn2_s3)])
    assert any(
        "atk_per_interval -0.006" in note and "max_atk -0.21" in note
        for note in build_kit(thorn2).notes
    )


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_snhunt_atk_scale_1_and_2_drive_the_two_shot_volley() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.chess["chess_char_2_05_b"]
    raw_s2 = next(skill for skill in raw["skills"] if skill["skillId"] == "skchr_snhunt_2")
    assert raw_s2["bb"]["atk_scale_1"] == pytest.approx(1.8)
    assert raw_s2["bb"]["atk_scale_2"] == pytest.approx(2.1)

    operator = make_operator(data, "chess_char_2_05_b", GridPosition(row=9, col=5))
    operator = operator.model_copy(
        update={"skills": [skill_from_record(raw_s2)]},
    )
    kit = build_kit(operator)
    s2 = kit.skills["skchr_snhunt_2"]
    assert s2.atk_scale == pytest.approx(1.8)
    assert s2.hits == 2
    assert s2.atk_scale_stationary == pytest.approx(2.1 / 1.8)
    assert any("atk_scale_1 1.8" in note and "atk_scale_2 2.1" in note for note in kit.notes)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_blkkgt_s1_atk_scale_s1_hits_twice() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.chess["chess_char_6_14_b"]
    raw_s1 = next(skill for skill in raw["skills"] if skill["skillId"] == "skchr_blkkgt_1")
    assert raw_s1["bb"]["atk_scale_s1"] == pytest.approx(1.9)
    assert raw_s1["bb"]["max_target"] == pytest.approx(6)

    s1 = skill_from_record(raw_s1)
    s1.init_sp = s1.sp_cost
    operator = _operator(
        "char_4116_blkkgt",
        atk=100,
        interval=1000,
        block=0,
        row=9,
        col=5,
        skills=[s1],
    )
    kit = build_kit(operator)
    kitted = kit.skills["skchr_blkkgt_1"]
    assert kitted.atk_scale == pytest.approx(1.9)
    assert kitted.hits == 2
    assert kitted.max_targets == 6
    assert any("atk_scale_s1 1.9" in note for note in kit.notes)

    result, _ = _run(
        operator,
        _enemy(
            hp=100000,
            path=[GridPosition(row=9, col=6), GridPosition(row=9, col=7)],
        ),
        seconds=0.1,
    )
    assert result.damage_by_type["phys"] == pytest.approx(380.0)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_amgoat_s2_atk_scale_2_is_the_half_explosion() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.chess["chess_char_4_02_b"]
    raw_s2 = next(skill for skill in raw["skills"] if skill["skillId"] == "skchr_amgoat_2")
    assert raw_s2["bb"]["atk_scale_2"] == pytest.approx(1.55)

    s2 = skill_from_record(raw_s2)
    s2.init_sp = s2.sp_cost
    operator = _operator(
        "char_180_amgoat",
        atk=100,
        interval=1000,
        damage_type="arts",
        skills=[s2],
    )
    kit = build_kit(operator)
    kitted = kit.skills["skchr_amgoat_2"]
    assert kitted.atk_scale == pytest.approx(1.55)
    assert kitted.hits == 2
    assert kitted.splash_radius == pytest.approx(1.5)
    assert any("atk_scale_2 1.55" in note and "twice" in note for note in kit.notes)

    result, _ = _run(operator, _enemy(hp=100000), seconds=0.1)
    assert result.damage_by_type["arts"] == pytest.approx(310.0)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_hammer_atk_scale_e_feeds_splash_cluster() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)

    headb2 = make_operator(data, "chess_char_5_02_b", GridPosition(row=9, col=5))
    headb2_kit = build_kit(headb2)
    assert headb2_kit.talent.splash_cluster_scale == pytest.approx(1.15)
    assert headb2_kit.talent.splash_cluster_min == 3
    assert headb2_kit.talent.splash_cluster_radius == pytest.approx(1.0)
    assert any("atk_scale_e 1.15" in note for note in headb2_kit.notes)

    pepe = make_operator(data, "chess_char_5_06_b", GridPosition(row=9, col=5))
    pepe_kit = build_kit(pepe)
    assert pepe_kit.talent.splash_cluster_scale == pytest.approx(1.15)
    assert pepe_kit.talent.splash_cluster_min == 3
    assert any("atk_scale_e 1.15" in note for note in pepe_kit.notes)

    trait = next(effect for effect in headb2.talents if effect.kind == "trait")
    operator = _operator(
        "char_1051_headb2",
        atk=100,
        interval=1000,
        sub_profession="hammer",
        splash_radius=1.0,
        talents=[trait],
    ).model_copy(update={"splash_ratio": 0.5})
    enemies = [
        _enemy(
            hp=100000,
            enemy_id=f"cluster-{index}",
            path=[GridPosition(row=row, col=col), GridPosition(row=row, col=col + 1)],
        )
        for index, (row, col) in enumerate(((0, 2), (0, 3), (1, 2)))
    ]
    scenario = SimScenario(
        scenario_id="headb2-hamx",
        life=10,
        max_time_s=0.1,
        operators=[operator],
        enemies=enemies,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=1)
    # 3 enemies in the splash area: main 100×1.15 plus two 100×1.15×50% splashes.
    assert result.damage_by_type["phys"] == pytest.approx(230.0)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_lord_atk_scale_m_records_extra_arts_hit() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    for chess_id in (
        "chess_char_1_13_b",
        "chess_char_1_18_b",
        "chess_char_4_23_b",
        "chess_char_5_04_b",
    ):
        operator = make_operator(data, chess_id, GridPosition(row=9, col=5))
        kit = build_kit(operator)
        assert kit.talent.extra_arts_on_hit_scale == pytest.approx(0.1), chess_id
        assert any("atk_scale_m 0.1" in note for note in kit.notes), chess_id


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_halo2_atk_scale_link_hits_main_plus_links() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.chess["chess_char_5_18_b"]
    raw_s2 = next(skill for skill in raw["skills"] if skill["skillId"] == "skchr_halo2_2")
    assert raw_s2["bb"]["atk_scale_link"] == pytest.approx(1.3)
    assert raw_s2["bb"]["max_target_attack"] == pytest.approx(1)
    assert raw_s2["bb"]["max_target"] == pytest.approx(2)

    operator = _operator(
        "char_1047_halo2",
        skills=[skill_from_record(raw_s2)],
    )
    kit = build_kit(operator)
    kitted = kit.skills["skchr_halo2_2"]
    assert kitted.atk_scale == pytest.approx(1.3)
    assert kitted.max_targets == 3
    assert any("atk_scale_link 1.3" in note for note in kit.notes)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_partial_atk_scale_variants_are_documented() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)

    archet_raw = data.chess["chess_char_3_16_b"]
    archet_s1 = next(
        skill for skill in archet_raw["skills"] if skill["skillId"] == "skchr_archet_1"
    )
    archet = _operator("char_332_archet", skills=[skill_from_record(archet_s1)])
    assert any("atk_scale_2 1.5" in note for note in build_kit(archet).notes)

    judge_raw = data.chess["chess_char_4_16_b"]
    judge_s1 = next(skill for skill in judge_raw["skills"] if skill["skillId"] == "skchr_judge_1")
    judge = _operator("char_4065_judge", skills=[skill_from_record(judge_s1)])
    assert any("atk_scale_2 1.8" in note for note in build_kit(judge).notes)

    hodrer = make_operator(data, "chess_char_4_21_b", GridPosition(row=9, col=5))
    hodrer_kit = build_kit(hodrer)
    assert hodrer_kit.talent.atk_scale_vs_blocked == pytest.approx(1.1)
    assert any("atk_scale_2 1.1" in note and "atk_scale 1.4" in note for note in hodrer_kit.notes)

    mlynar = make_operator(data, "chess_char_4_13_b", GridPosition(row=9, col=5))
    mlynar_notes = build_kit(mlynar).notes
    assert any("atk_scale_base 1.13" in note for note in mlynar_notes)
    assert any("atk_scale_up 1.18" in note for note in mlynar_notes)

    christ_raw = data.chess["chess_char_2_09_b"]
    christ_s2 = next(
        skill for skill in christ_raw["skills"] if skill["skillId"] == "skchr_christ_2"
    )
    christ = _operator("char_4198_christ", skills=[skill_from_record(christ_s2)])
    christ_kit = build_kit(christ)
    assert christ_kit.skills["skchr_christ_2"].zone_scale == pytest.approx(0.85)
    assert any("atk_scale_ep 0.75" in note for note in christ_kit.notes)

    haruka_raw = data.chess["chess_char_6_11_b"]
    haruka_s2 = next(
        skill for skill in haruka_raw["skills"] if skill["skillId"] == "skchr_haruka_2"
    )
    haruka = _operator("char_4202_haruka", skills=[skill_from_record(haruka_s2)])
    assert any(
        "atk_scale_extra 2" in note and "3 nearby" in note for note in build_kit(haruka).notes
    )

    thorn2_raw = data.chess["chess_char_6_01_b"]
    thorn2_s3 = next(
        skill for skill in thorn2_raw["skills"] if skill["skillId"] == "skchr_thorn2_3"
    )
    thorn2 = _operator("char_1039_thorn2", skills=[skill_from_record(thorn2_s3)])
    assert any(
        "atk_scale_per_interval 0.12" in note and "max_atk_scale 3.3" in note
        for note in build_kit(thorn2).notes
    )


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_mlynar_atk_scale_up_uses_hit_and_cluster_multipliers() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.chess["chess_char_4_13_b"]
    raw_talent = next(talent for talent in raw["talents"] if talent["name"] == "游侠")
    assert raw_talent["bb"]["atk_scale_base"] == pytest.approx(1.13)
    assert raw_talent["bb"]["atk_scale_up"] == pytest.approx(1.18)
    assert raw_talent["bb"]["cnt"] == pytest.approx(3)

    operator = _operator(
        "char_4064_mlynar",
        atk=100,
        interval=1000,
        talents=[SimEffect(name="游侠", kind="talent", bb=raw_talent["bb"])],
    )
    kit = build_kit(operator)
    assert kit is not None
    assert kit.talent.hit_damage_mult == pytest.approx(1.13)
    assert kit.talent.splash_cluster_scale == pytest.approx(1.18 / 1.13)
    assert kit.talent.splash_cluster_min == 3
    assert kit.talent.splash_cluster_radius == pytest.approx(1.5)
    assert any("atk_scale_base 1.13" in note for note in kit.notes)
    assert any("atk_scale_up 1.18" in note for note in kit.notes)

    alone, _ = _run(operator, _enemy(hp=100000), seconds=0.05)
    assert alone.damage_by_type["phys"] == pytest.approx(113.0)

    # Three enemies around the target trigger the atk_scale_up branch.
    clustered = SimScenario(
        scenario_id="mlynar-cluster",
        life=10,
        max_time_s=0.05,
        operators=[operator],
        enemies=[
            _enemy(hp=100000, path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)]),
            _enemy(
                hp=100000,
                enemy_id="near",
                path=[GridPosition(row=0, col=3), GridPosition(row=0, col=4)],
            ),
            _enemy(
                hp=100000,
                enemy_id="near2",
                path=[GridPosition(row=1, col=2), GridPosition(row=1, col=3)],
            ),
        ],
    )
    clustered_result = DeterministicBattleSimulator().simulate_scenario(clustered, seed=1)
    assert clustered_result.damage_by_type["phys"] == pytest.approx(118.0)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_logos_s2_scale_base_and_delta_drive_the_lock_cadence() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_s2 = next(
        skill
        for skill in data.chess["chess_char_6_08_b"]["skills"]
        if skill["skillId"] == "skchr_logos_2"
    )
    assert raw_s2["bb"]["attack@atk_scale_base"] == pytest.approx(0.5)
    assert raw_s2["bb"]["attack@atk_scale_delta"] == pytest.approx(0.1)
    assert raw_s2["bb"]["attack@cooldown"] == pytest.approx(0.5)

    s2 = skill_from_record(raw_s2)
    s2.init_sp = s2.sp_cost
    operator = _operator(
        "char_4133_logos",
        atk=100,
        interval=1.6,
        damage_type="arts",
        skills=[s2],
    )
    kit = build_kit(operator)
    assert kit is not None
    logos_s2 = kit.skills["skchr_logos_2"]
    # 40 hits at the 0.5 s cadence: 11 ramp hits 0.5 … 1.5, then 29 at 1.5.
    assert logos_s2.atk_scale == pytest.approx(1.3625)
    assert logos_s2.bat_pct == pytest.approx(0.5 / 1.6 - 1.0)
    assert any("atk_scale_base 0.5" in note and "atk_scale_delta 0.1" in note for note in kit.notes)

    result, _ = _run(operator, _enemy(hp=100000), seconds=1.1)
    assert result.damage_by_type["arts"] == pytest.approx(408.75)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_lemuen_s2_aim_duration_reaches_the_full_charge_scale() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_s2 = next(
        skill
        for skill in data.chess["chess_char_6_18_a"]["skills"]
        if skill["skillId"] == "skchr_lemuen_2"
    )
    assert raw_s2["bb"]["attack@aim_duration"] == pytest.approx(2.5)
    assert raw_s2["bb"]["attack@fin_atk_scale"] == pytest.approx(3.55)

    s2 = skill_from_record(raw_s2)
    s2.init_sp = s2.sp_cost
    operator = _operator("char_4193_lemuen", atk=100, skills=[s2])
    kit = build_kit(operator)
    assert kit is not None
    assert kit.skills["skchr_lemuen_2"].atk_scale == pytest.approx(3.55)
    assert any(
        "attack@aim_duration 2.5s" in note and "full-charge scale 3.55" in note
        for note in kit.notes
    )
    # The ramp reads its per-step and cap keys explicitly: 1.8 + 0.175 × 10.
    assert any(
        "attack@main_atk_scale 1.8" in note
        and "attack@ex_atk_scale 0.175" in note
        and "attack@fin_atk_scale 3.55" in note
        for note in kit.notes
    )

    # One full-charge ammo shot: ATK 100 × (1 + 40 %) × 3.55.
    result, _ = _run(operator, _enemy(hp=100000), seconds=0.1)
    assert result.damage_by_type["phys"] == pytest.approx(497.0)

    raw_s2_elite = next(
        skill
        for skill in data.chess["chess_char_6_18_b"]["skills"]
        if skill["skillId"] == "skchr_lemuen_2"
    )
    assert raw_s2_elite["bb"]["attack@fin_atk_scale"] == pytest.approx(3.9)
    elite_operator = _operator(
        "char_4193_lemuen",
        atk=100,
        skills=[skill_from_record(raw_s2_elite)],
    )
    assert build_kit(elite_operator).skills["skchr_lemuen_2"].atk_scale == pytest.approx(3.9)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_lemuen_s3_aim_interval_drives_the_lock_zone() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_s3 = next(
        skill
        for skill in data.chess["chess_char_6_18_a"]["skills"]
        if skill["skillId"] == "skchr_lemuen_3"
    )
    assert raw_s3["bb"]["attack@aim_interval"] == pytest.approx(0.5)
    assert raw_s3["bb"]["attack@trigger_time"] == pytest.approx(5)

    s3 = skill_from_record(raw_s3)
    s3.init_sp = s3.sp_cost
    operator = _operator("char_4193_lemuen", atk=100, skills=[s3])
    kit = build_kit(operator)
    assert kit is not None
    lemuen_s3 = kit.skills["skchr_lemuen_3"]
    assert lemuen_s3.ammo == 5
    assert lemuen_s3.atk_scale == pytest.approx(0.0)
    assert lemuen_s3.zone_interval == pytest.approx(0.5)
    assert lemuen_s3.zone_duration == pytest.approx(2.5)
    assert lemuen_s3.zone_radius == pytest.approx(1.5)
    assert lemuen_s3.zone_scale == pytest.approx(3.6)
    assert any("attack@aim_interval 0.5s" in note for note in kit.notes)

    result, _ = _run(operator, _enemy(hp=100000), seconds=2.1)
    assert "kit:zone" in result.applied_effects
    assert "kit:zone-pulse" in result.applied_effects
    # Five 3.6 × ATK lock pulses inside the 2.5 s lock window.
    assert result.damage_by_type["phys"] == pytest.approx(1800.0)

    real = make_operator(data, "chess_char_6_18_a", GridPosition(row=9, col=5))
    real_s3 = build_kit(real).skills["skchr_lemuen_3"]
    assert real_s3.ammo == 6
    assert real_s3.zone_duration == pytest.approx(3.0)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_sbell2_atk_scale_s2_and_s3_are_the_skill_scales() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    base = make_operator(data, "chess_char_5_07_b", GridPosition(row=9, col=5))
    assert base.char_id == "char_1046_sbell2"

    raw_s2 = next(
        skill
        for skill in data.chess["chess_char_5_07_b"]["skills"]
        if skill["skillId"] == "skchr_sbell2_2"
    )
    assert raw_s2["bb"]["attack@atk_scale_s2"] == pytest.approx(3.5)
    s2 = skill_from_record(raw_s2)
    s2.init_sp = s2.sp_cost
    operator = base.model_copy(update={"skills": [s2]})
    kit = build_kit(operator)
    assert kit.skills["skchr_sbell2_2"].atk_scale == pytest.approx(3.5)

    enemies = [
        _enemy(
            hp=100000,
            enemy_id=f"tile-{index}",
            path=[GridPosition(row=9, col=6), GridPosition(row=9, col=7)],
        )
        for index in range(2)
    ]
    scenario = SimScenario(
        scenario_id="sbell2-s2",
        life=10,
        max_time_s=0.1,
        operators=[operator],
        enemies=enemies,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=1)
    assert result.damage_by_type["arts"] == pytest.approx(2 * 3.5 * operator.atk)

    raw_s3 = next(
        skill
        for skill in data.chess["chess_char_5_07_b"]["skills"]
        if skill["skillId"] == "skchr_sbell2_3"
    )
    assert raw_s3["bb"]["attack@atk_scale_s3"] == pytest.approx(2.1)
    s3 = skill_from_record(raw_s3)
    s3.init_sp = s3.sp_cost
    operator_s3 = base.model_copy(update={"skills": [s3]})
    kit_s3 = build_kit(operator_s3)
    assert kit_s3.skills["skchr_sbell2_3"].atk_scale == pytest.approx(2.1)

    result_s3, _ = _run(
        operator_s3,
        _enemy(
            hp=100000,
            path=[GridPosition(row=9, col=6), GridPosition(row=9, col=7)],
        ),
        seconds=0.1,
    )
    assert result_s3.damage_by_type["arts"] == pytest.approx(
        2.1 * operator_s3.atk * (1.0 + s3.atk_pct)
    )


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_giant_hammer_trait_atk_scale_2_matches_the_profession_share() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    for chess_id in ("chess_char_5_02_b", "chess_char_5_06_b"):
        operator = make_operator(data, chess_id, GridPosition(row=9, col=5))
        trait = next(effect for effect in operator.talents if effect.kind == "trait")
        assert trait.bb["attack@atk_scale_2"] == pytest.approx(0.5)
        assert operator.splash_ratio == pytest.approx(0.5)
        assert any("attack@atk_scale_2 0.5" in note for note in build_kit(operator).notes), chess_id


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_ghost2_s3_atk_scale_ex_is_documented() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_s3 = next(
        skill
        for skill in data.chess["chess_char_4_10_b"]["skills"]
        if skill["skillId"] == "skchr_ghost2_3"
    )
    assert raw_s3["bb"]["attack@atk_scale_ex"] == pytest.approx(0.6)
    operator = _operator("char_1023_ghost2", skills=[skill_from_record(raw_s3)])
    assert any(
        "attack@atk_scale_ex 0.6" in note and "HP ratio" in note
        for note in build_kit(operator).notes
    )


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_vvana_s2_atk_scale_twice_is_the_expected_roll_scale() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.chess["chess_char_5_11_a"]
    raw_s2 = next(skill for skill in raw["skills"] if skill["skillId"] == "skchr_vvana_2")
    assert raw_s2["bb"]["attack@atk_scale_twice"] == pytest.approx(1.3)
    assert raw_s2["bb"]["attack@prob_twice"] == pytest.approx(0.2)
    assert raw_s2["bb"]["attack@prob_once"] == pytest.approx(0.8)

    operator = _operator(
        "char_4098_vvana",
        atk=100,
        damage_type="arts",
        skills=[skill_from_record(raw_s2).model_copy(update={"init_sp": 32.0})],
    )
    kit = build_kit(operator)
    s2 = kit.skills["skchr_vvana_2"]
    # 80% single 100% hit + 20% two 130% hits = 1.32 expected per attack.
    assert s2.atk_scale == pytest.approx(1.32)
    assert s2.hit_all_blocked
    assert any(
        "attack@atk_scale_twice 1.3" in note and "attack@prob_twice 0.2" in note
        for note in kit.notes
    )

    result, _ = _run(operator, _enemy(hp=100000), seconds=1.2)
    # (1 + S2 atk 0.2) x 1.32 expected scale.
    assert result.damage_by_type["arts"] == pytest.approx(158.4)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_halo2_s3_atk_share_scales_linked_hits() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.chess["chess_char_5_18_b"]
    raw_s3 = next(skill for skill in raw["skills"] if skill["skillId"] == "skchr_halo2_3")
    assert raw_s3["bb"]["attack@atk_share"] == pytest.approx(0.2)
    assert raw_s3["bb"]["attack@max_target"] == pytest.approx(2)

    operator = _operator("char_1047_halo2", skills=[skill_from_record(raw_s3)])
    kit = build_kit(operator)
    s3 = kit.skills["skchr_halo2_3"]
    assert s3.atk_scale == pytest.approx(1.2)
    assert s3.max_targets == 2
    assert any("attack@atk_share 0.2" in note and "2 linked targets" in note for note in kit.notes)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_veen_s3_base_and_bounce_scales_are_documented() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.chess["chess_char_4_04_b"]
    raw_s3 = next(skill for skill in raw["skills"] if skill["skillId"] == "skchr_veen_3")
    assert raw_s3["bb"]["attack@base_atk_scale"] == pytest.approx(1.0)
    assert raw_s3["bb"]["attack@bounce_atk_scale"] == pytest.approx(1.4)
    assert raw_s3["bb"]["attack@trigger_time"] == pytest.approx(21)

    operator = make_operator(data, "chess_char_4_04_b", GridPosition(row=9, col=5))
    kit = build_kit(operator)
    assert kit.skills["skchr_veen_3"].atk_scale == pytest.approx(1.0)
    assert any(
        "attack@base_atk_scale 1" in note and "attack@bounce_atk_scale 1.4" in note
        for note in kit.notes
    )


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_oxi_s2_buffed_attack_hits_every_blocked_enemy() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.chess["chess_char_6_16_a"]
    raw_s2 = next(skill for skill in raw["skills"] if skill["skillId"] == "skchr_oxi_2")
    assert raw_s2["bb"]["attack@buffed_attack_atk_scale"] == pytest.approx(1.0)
    assert raw_s2["bb"]["stack_duration"] == pytest.approx(5.0)

    operator = _operator(
        "char_4247_oxi",
        atk=100,
        block=2,
        damage_type="arts",
        range_cols=(1, 2),
        skills=[skill_from_record(raw_s2).model_copy(update={"cast_at_s": 0.0})],
    )
    kit = build_kit(operator)
    s2 = kit.skills["skchr_oxi_2"]
    assert s2.runtime_kind == "duration"
    assert s2.duration == pytest.approx(5.0)
    assert s2.hit_all_blocked
    assert s2.atk_scale == pytest.approx(1.0)
    assert any("attack@buffed_attack_atk_scale 1" in note for note in kit.notes)

    targets = [
        SimEnemy(
            enemy_id=f"oxi-target-{index}",
            hp=10000,
            atk=0,
            speed=0,
            count=1,
            path=[
                GridPosition(row=0, col=2 + index),
                GridPosition(row=0, col=3 + index),
            ],
        )
        for index in range(2)
    ]
    scenario = SimScenario(
        scenario_id="oxi-s2-buffed",
        life=10,
        max_time_s=1.1,
        operators=[operator],
        enemies=targets,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=1)
    # Both blocked targets take (1 + S2 atk 0.37) x attack@buffed_attack_atk_scale 1.
    assert result.damage_by_type["arts"] == pytest.approx(274.0)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_cetsyr_s3_hp_share_intervals_are_documented() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.chess["chess_char_6_12_b"]
    raw_s3 = next(skill for skill in raw["skills"] if skill["skillId"] == "skchr_cetsyr_3")
    cal_key = "attack@cetsyr_s_3[cal_hp_ratio].interval"
    collect_key = "attack@cetsyr_s_3[collect_hp_ratio].interval"
    assert raw_s3["bb"][cal_key] == pytest.approx(2.0)
    assert raw_s3["bb"][collect_key] == pytest.approx(2.0)

    operator = make_operator(data, "chess_char_6_12_b", GridPosition(row=9, col=5))
    notes = build_kit(operator).notes
    assert any(f"{cal_key} 2s" in note and f"{collect_key} 2s" in note for note in notes)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_chain_heal_keys_are_documented() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)

    turdus_raw = data.chess["chess_char_3_03_a"]
    talent = next(talent for talent in turdus_raw["talents"] if talent["name"] == "久病良医")
    assert talent["bb"]["attack@chain.atk_scale_2"] == pytest.approx(1.25)
    turdus_s1 = next(
        skill for skill in turdus_raw["skills"] if skill["skillId"] == "skchr_turdus_1"
    )
    assert turdus_s1["bb"]["attack@chain.extra_value"] == pytest.approx(1.0)
    turdus = make_operator(data, "chess_char_3_03_a", GridPosition(row=9, col=5)).model_copy(
        update={"skills": [skill_from_record(turdus_s1)]}
    )
    turdus_notes = build_kit(turdus).notes
    assert any("attack@chain.atk_scale_2 1.25" in note for note in turdus_notes)
    assert any("attack@chain.extra_value +1" in note for note in turdus_notes)

    papyrs_raw = data.chess["chess_char_2_04_a"]
    papyrs_s2 = next(
        skill for skill in papyrs_raw["skills"] if skill["skillId"] == "skchr_papyrs_2"
    )
    assert papyrs_s2["bb"]["attack@chain.extra_value"] == pytest.approx(1.0)
    papyrs = _operator("char_4139_papyrs", skills=[skill_from_record(papyrs_s2)])
    papyrs_notes = build_kit(papyrs).notes
    assert any("attack@chain.extra_value +1" in note and "3 jumps" in note for note in papyrs_notes)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_attack_cnt_adds_drone_hits() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)

    kjera = make_operator(data, "chess_char_3_08_a", GridPosition(row=9, col=5))
    assert kjera.skills[0].bb["attack@cnt"] == pytest.approx(1.0)
    kjera_kit = build_kit(kjera)
    assert kjera_kit.skills["skchr_kjera_2"].drone_scale == pytest.approx(1.0)
    assert any("attack@cnt +1" in note for note in kjera_kit.notes)

    whitw2_raw = data.chess["chess_char_6_06_a"]
    whitw2 = make_operator(data, "chess_char_6_06_a", GridPosition(row=9, col=5))
    assert whitw2.skills[0].bb["attack@cnt"] == pytest.approx(2.0)
    whitw2_kit = build_kit(whitw2)
    assert whitw2_kit.skills["skchr_whitw2_3"].drone_scale == pytest.approx(2.0)
    assert any("S3 +2" in note for note in whitw2_kit.notes)

    whitw2_s2 = next(
        skill for skill in whitw2_raw["skills"] if skill["skillId"] == "skchr_whitw2_2"
    )
    assert whitw2_s2["bb"]["attack@cnt"] == pytest.approx(3.0)
    s2_operator = _operator("char_1038_whitw2", skills=[skill_from_record(whitw2_s2)])
    assert build_kit(s2_operator).skills["skchr_whitw2_2"].drone_scale == pytest.approx(3.0)

    ebnhlz_raw = data.chess["chess_char_4_01_a"]
    ebnhlz_s1 = next(
        skill for skill in ebnhlz_raw["skills"] if skill["skillId"] == "skchr_ebnhlz_1"
    )
    assert ebnhlz_s1["bb"]["attack@cnt"] == pytest.approx(1.0)
    ebnhlz = _operator("char_4046_ebnhlz", skills=[skill_from_record(ebnhlz_s1)])
    ebnhlz_kit = build_kit(ebnhlz)
    assert "skchr_ebnhlz_1" not in ebnhlz_kit.skills
    assert any("attack@cnt 1" in note and "[unused]" in note for note in ebnhlz_kit.notes)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_aurora_s2_cold_keeps_normal_hits_at_one_scale() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_s2 = next(
        skill
        for skill in data.chess["chess_char_3_07_a"]["skills"]
        if skill["skillId"] == "skchr_aurora_2"
    )
    assert raw_s2["bb"]["attack@cold"] == pytest.approx(2.5)
    # The flattened atk_scale 2.5 is the frozen-target replacement, not the
    # normal attack scale.
    assert raw_s2["bb"]["atk_scale"] == pytest.approx(2.5)

    s2 = skill_from_record(raw_s2).model_copy(update={"cast_at_s": 0.0})
    operator = _operator("char_422_aurora", atk=100, interval=0.1, skills=[s2])
    kit = build_kit(operator)
    aurora_s2 = kit.skills["skchr_aurora_2"]
    assert aurora_s2.atk_scale == pytest.approx(1.0)
    assert aurora_s2.on_hit == (OnHitStatus(key="cold", duration=2.5),)
    assert any("attack@cold 2.5" in note and "atk_scale 2.5" in note for note in kit.notes)

    result, _ = _run(operator, _enemy(hp=10000), seconds=0.25)
    assert "status:cold" in result.applied_effects
    # A pre-skill hit at 100, then at least one crafted hit at 100 × (1 + 45 %).
    assert result.damage_by_type["phys"] >= 245.0


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_kjera_s2_cold_roll_reads_prob_and_duration() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_s2 = next(
        skill
        for skill in data.chess["chess_char_3_08_a"]["skills"]
        if skill["skillId"] == "skchr_kjera_2"
    )
    assert raw_s2["bb"]["attack@cold"] == pytest.approx(2.5)
    assert raw_s2["bb"]["attack@prob"] == pytest.approx(0.15)

    operator = make_operator(data, "chess_char_3_08_a", GridPosition(row=9, col=5))
    kit = build_kit(operator)
    kjera_s2 = kit.skills["skchr_kjera_2"]
    assert kjera_s2.drone_scale == pytest.approx(1.0)
    assert kjera_s2.on_hit == (OnHitStatus(key="cold", duration=2.5, chance=0.15),)
    assert any("attack@cold 2.5" in note and "attack@prob 0.15" in note for note in kit.notes)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_sntlla_s2_icicles_use_scale_cold_and_flat_bat() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_s2 = next(
        skill
        for skill in data.chess["chess_char_4_27_a"]["skills"]
        if skill["skillId"] == "skchr_sntlla_2"
    )
    assert raw_s2["bb"]["attack@atk_scale"] == pytest.approx(0.65)
    assert raw_s2["bb"]["attack@cold"] == pytest.approx(1.0)
    assert raw_s2["bb"]["base_attack_time"] == pytest.approx(-2.4)

    operator = make_operator(data, "chess_char_4_27_a", GridPosition(row=9, col=5))
    kit = build_kit(operator)
    sntlla_s2 = kit.skills["skchr_sntlla_2"]
    assert sntlla_s2.atk_scale == pytest.approx(0.65)
    assert sntlla_s2.splash_radius == pytest.approx(1.5)
    assert sntlla_s2.on_hit == (OnHitStatus(key="cold", duration=1.0),)
    # The raw -2.4 s flat cut becomes a 0.5 s BAT on the 2.9 s interval.
    assert sntlla_s2.bat_pct == pytest.approx(-2.4 / operator.attack_interval + 2.4)
    assert any("attack@atk_scale 0.65" in note and "attack@cold 1" in note for note in kit.notes)
    assert any("0.5s BAT" in note for note in kit.notes)

    active = skill_from_record(raw_s2).model_copy(update={"cast_at_s": 0.0})
    active_operator = _operator(
        "char_341_sntlla",
        atk=678,
        interval=2.9,
        row=9,
        col=5,
        damage_type="arts",
        range_cols=(1, 2, 3),
        skills=[active],
    )
    result, _ = _run(
        active_operator,
        _enemy(
            hp=10000,
            path=[GridPosition(row=9, col=6), GridPosition(row=9, col=7)],
        ),
        seconds=0.6,
    )
    assert "status:cold" in result.applied_effects
    # Two icicle attacks at 0.5 s and 65 % of the recorded 678 ATK.
    assert result.damage_by_type["arts"] == pytest.approx(2 * 678 * 0.65)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_brigid_s2_cuts_become_all_five_boomerang_hits() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_s2 = next(
        skill
        for skill in data.chess["chess_char_3_15_a"]["skills"]
        if skill["skillId"] == "skchr_brigid_2"
    )
    assert raw_s2["bb"]["attack@cut_duration"] == pytest.approx(1.0)
    assert raw_s2["bb"]["attack@interval"] == pytest.approx(0.25)
    assert raw_s2["bb"]["attack@cut_scale"] == pytest.approx(1.0)
    assert raw_s2["bb"]["attack@sluggish"] == pytest.approx(1.0)

    operator = make_operator(data, "chess_char_3_15_a", GridPosition(row=9, col=5))
    kit = build_kit(operator)
    brigid_s2 = kit.skills["skchr_brigid_2"]
    assert brigid_s2.hits == 5
    assert brigid_s2.atk_scale == pytest.approx(1.0)
    assert brigid_s2.on_hit == (OnHitStatus(key="sluggish", duration=1.0),)
    assert any("4 extra cuts" in note for note in kit.notes)

    active = skill_from_record(raw_s2).model_copy(update={"cast_at_s": 0.0})
    active_operator = operator.model_copy(update={"skills": [active]})
    result, _ = _run(
        active_operator,
        _enemy(
            hp=100000,
            path=[GridPosition(row=9, col=6), GridPosition(row=9, col=5)],
        ),
        seconds=0.1,
    )
    # One boomerang: 5 hits (main + 4 cuts) at the +20 % skill ATK.
    assert result.damage_by_type["phys"] == pytest.approx(5 * 518 * 1.2)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_alga_s2_debuff_duration_feeds_the_stop() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_s2 = next(
        skill
        for skill in data.chess["chess_char_3_25_a"]["skills"]
        if skill["skillId"] == "skchr_alga_2"
    )
    assert raw_s2["bb"]["attack@debuff_duration"] == pytest.approx(2.0)
    assert raw_s2["bb"]["attack@taunt_level"] == pytest.approx(1.0)

    operator = make_operator(data, "chess_char_3_25_a", GridPosition(row=9, col=5))
    kit = build_kit(operator)
    assert kit.skills["skchr_alga_2"].on_hit == (OnHitStatus(key="sluggish", duration=2.0),)
    assert any("attack@debuff_duration 2s" in note for note in kit.notes)
    assert any("attack@taunt_level 1" in note for note in kit.notes)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_veen_s3_attack_delay_is_documented_as_unused() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_s3 = next(
        skill
        for skill in data.chess["chess_char_4_04_a"]["skills"]
        if skill["skillId"] == "skchr_veen_3"
    )
    assert raw_s3["bb"]["attack@delay"] == pytest.approx(0.4)

    operator = make_operator(data, "chess_char_4_04_a", GridPosition(row=9, col=5))
    assert any(
        "attack@delay 0.4s" in note and "0.4.2 never reads it" in note
        for note in build_kit(operator).notes
    )


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_hodrer_s3_attack_damage_burn_is_documented() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_s3 = next(
        skill
        for skill in data.chess["chess_char_4_21_b"]["skills"]
        if skill["skillId"] == "skchr_hodrer_3"
    )
    assert raw_s3["bb"]["attack@damage"] == pytest.approx(200.0)

    operator = make_operator(data, "chess_char_4_21_b", GridPosition(row=9, col=5))
    assert any(
        "attack@damage 200" in note and "burn is not modeled" in note
        for note in build_kit(operator).notes
    )


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_demetr_s3_prob_atk_scale_becomes_expected_damage() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_s3 = next(
        skill
        for skill in data.chess["chess_char_5_13_a"]["skills"]
        if skill["skillId"] == "skchr_demetr_3"
    )
    assert raw_s3["bb"]["attack@demetr_s3[bonus].prob"] == pytest.approx(0.35)
    assert raw_s3["bb"]["attack@demetr_s3[bonus].prob_atk_scale"] == pytest.approx(1.4)

    operator = make_operator(data, "chess_char_5_13_a", GridPosition(row=9, col=5))
    s3 = skill_from_record(raw_s3).model_copy(update={"cast_at_s": 0.0})
    operator = operator.model_copy(update={"skills": [s3]})
    kit = build_kit(operator)
    demetr_s3 = kit.skills["skchr_demetr_3"]
    # 35 % chance of ×1.4 damage = 1 + 0.35 × 0.4 expected per hit.
    assert demetr_s3.atk_scale == pytest.approx(1.14)
    assert any(
        "prob 0.35" in note and "prob_atk_scale 1.4" in note and "expected 1.14" in note
        for note in kit.notes
    )
    talent = next(effect for effect in operator.talents if effect.bb.get("attack@def_dec_duration"))
    assert talent.bb["attack@def_dec_duration"] == pytest.approx(10.0)
    assert any(
        "attack@def_dec_duration 10s" in note and "7%" in note and "flat DEF cut" in note
        for note in kit.notes
    )

    result, _ = _run(
        operator,
        _enemy(
            hp=100000,
            path=[GridPosition(row=9, col=6), GridPosition(row=9, col=5)],
        ),
        seconds=0.1,
    )
    assert result.damage_by_type["phys"] == pytest.approx(514 * 1.14)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_etlchi_s3_candle_def_scale_is_documented() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_s3 = next(
        skill
        for skill in data.chess["chess_char_5_16_a"]["skills"]
        if skill["skillId"] == "skchr_etlchi_3"
    )
    assert raw_s3["bb"]["attack@def_scale"] == pytest.approx(1.0)
    assert raw_s3["bb"]["attack@max_hp_scale"] == pytest.approx(0.6)
    assert raw_s3["bb"]["attack@magic_resistance_scale"] == pytest.approx(1.0)

    operator = make_operator(data, "chess_char_5_16_a", GridPosition(row=9, col=5))
    notes = build_kit(operator).notes
    assert any(
        "attack@def_scale 1" in note
        and "attack@max_hp_scale 0.6" in note
        and "attack@magic_resistance_scale 1" in note
        for note in notes
    )


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_logos_s2_attack_cooldown_sets_the_lock_cadence() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_s2 = next(
        skill
        for skill in data.chess["chess_char_6_08_b"]["skills"]
        if skill["skillId"] == "skchr_logos_2"
    )
    assert raw_s2["bb"]["attack@cooldown"] == pytest.approx(0.5)

    s2 = skill_from_record(raw_s2)
    s2.init_sp = s2.sp_cost
    operator = _operator(
        "char_4133_logos",
        atk=100,
        interval=1.6,
        damage_type="arts",
        skills=[s2],
    )
    kit = build_kit(operator)
    assert kit.skills["skchr_logos_2"].bat_pct == pytest.approx(0.5 / 1.6 - 1.0)
    assert any("0.5s attack@cooldown" in note for note in kit.notes)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_ethan_s1_poison_reads_attack_duration() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_s1 = next(
        skill
        for skill in data.chess["chess_char_3_18_b"]["skills"]
        if skill["skillId"] == "skchr_ethan_1"
    )
    assert raw_s1["bb"]["attack@poison_damage"] == pytest.approx(70.0)
    assert raw_s1["bb"]["attack@duration"] == pytest.approx(4.0)

    s1 = skill_from_record(raw_s1)
    operator = _operator("char_355_ethan", atk=0.0, interval=1000.0, skills=[s1])
    kit = build_kit(operator)
    assert kit is not None
    assert kit.talent.on_hit_dot == Dot(
        damage=70.0,
        duration=4.0,
        interval=1.0,
        damage_type="arts",
    )
    assert any(
        "attack@poison_damage 70" in note and "attack@duration 4s" in note for note in kit.notes
    )

    result, _ = _run(operator, _enemy(hp=100000), seconds=4.5)
    assert "dot:applied" in result.applied_effects
    assert "dot:tick" in result.applied_effects
    # Four 1 s ticks of the flat 70 arts poison.
    assert result.damage_by_type["arts"] == pytest.approx(280.0)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_veen_war_talent_reads_attack_duration() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_talent = next(
        talent
        for talent in data.chess["chess_char_4_04_b"]["talents"]
        if talent["name"] == "战争技艺"
    )
    assert raw_talent["bb"]["attack@value"] == pytest.approx(90.0)
    assert raw_talent["bb"]["attack@duration"] == pytest.approx(5.0)
    assert raw_talent["bb"]["attack@max_stack_cnt"] == pytest.approx(3.0)

    operator = _operator(
        "char_4226_veen",
        atk=0.0,
        interval=1000.0,
        sub_profession="mystic",
        talents=[
            SimEffect(name="战争技艺", kind="talent", bb=raw_talent["bb"]),
        ],
    )
    kit = build_kit(operator)
    assert kit is not None
    assert kit.talent.on_hit_dot == Dot(
        damage=90.0,
        duration=5.0,
        interval=1.0,
        damage_type="arts",
    )
    assert any(
        "attack@value 90" in note
        and "attack@duration 5s" in note
        and "attack@max_stack_cnt 3" in note
        for note in kit.notes
    )

    result, _ = _run(operator, _enemy(hp=100000), seconds=5.5)
    assert "dot:applied" in result.applied_effects
    # Five 1 s ticks of the flat 90 arts mark (one stack; the cap is not modeled).
    assert result.damage_by_type["arts"] == pytest.approx(450.0)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_cuttle_s2_slow_reads_attack_duration() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_s2 = next(
        skill
        for skill in data.chess["chess_char_2_23_b"]["skills"]
        if skill["skillId"] == "skchr_cuttle_2"
    )
    assert raw_s2["bb"]["attack@duration"] == pytest.approx(4.0)

    active_s2 = skill_from_record(raw_s2).model_copy(update={"cast_at_s": 0.0})
    operator = _operator("char_218_cuttle", atk=100.0, skills=[active_s2])
    kit = build_kit(operator)
    assert kit is not None
    assert kit.skills["skchr_cuttle_2"].on_hit == (
        OnHitStatus(key="slow", duration=4.0, value=0.3),
    )

    result, _ = _run(operator, _enemy(hp=100000), seconds=0.1)
    assert "status:slow" in result.applied_effects


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_demetr_s3_target_timer_is_documented() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_s3 = next(
        skill
        for skill in data.chess["chess_char_5_13_a"]["skills"]
        if skill["skillId"] == "skchr_demetr_3"
    )
    interval_key = "attack@demetr_s3[target_timer].interval"
    stack_key = "attack@demetr_s3[target_timer].time_stack"
    assert raw_s3["bb"][interval_key] == pytest.approx(0.5)
    assert raw_s3["bb"][stack_key] == pytest.approx(2.0)

    operator = make_operator(data, "chess_char_5_13_a", GridPosition(row=9, col=5))
    operator = operator.model_copy(update={"skills": [skill_from_record(raw_s3)]})
    notes = build_kit(operator).notes
    assert any(
        f"{interval_key} 0.5s" in note
        and f"{stack_key} 2" in note
        and "1s idle re-target timer" in note
        and "move-redeploy" in note
        for note in notes
    )


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_rosesa_s2_final_duration_is_documented() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_s2 = next(
        skill
        for skill in data.chess["chess_char_2_19_a"]["skills"]
        if skill["skillId"] == "skchr_rosesa_2"
    )
    assert raw_s2["bb"]["attack@final_duration"] == pytest.approx(5.0)
    assert raw_s2["bb"]["attack@interval"] == pytest.approx(1.0)
    assert raw_s2["bb"]["attack@damage_scale"] == pytest.approx(0.8)

    operator = make_operator(data, "chess_char_2_19_a", GridPosition(row=9, col=5))
    notes = build_kit(operator).notes
    assert any(
        "attack@final_duration 5s" in note
        and "attack@interval 1s" in note
        and "damage-deferral" in note
        for note in notes
    )


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_lemuen_s3_dist_bands_and_emit_offset_are_documented() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_s3 = next(
        skill
        for skill in data.chess["chess_char_6_18_a"]["skills"]
        if skill["skillId"] == "skchr_lemuen_3"
    )
    assert raw_s3["bb"]["attack@dist_1"] == pytest.approx(0.8)
    assert raw_s3["bb"]["attack@dist_2"] == pytest.approx(1.5)
    assert raw_s3["bb"]["attack@emit_offset"] == pytest.approx(0.2)
    assert raw_s3["bb"]["attack@proj_atk_scale_2"] == pytest.approx(2.4)

    operator = make_operator(data, "chess_char_6_18_a", GridPosition(row=9, col=5))
    kit = build_kit(operator)
    assert kit.skills["skchr_lemuen_3"].zone_radius == pytest.approx(1.5)
    assert any(
        "attack@dist_1 0.8" in note
        and "attack@dist_2 1.5" in note
        and "attack@emit_offset 0.2" in note
        and "attack@proj_atk_scale_2 2.4" in note
        for note in kit.notes
    )


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_greyy2_trait_third_shockwave_hits_three_times() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw_trait = data.chess["chess_char_2_14_b"]["trait"]
    assert raw_trait["bb"]["attack@enable_third_attack"] == pytest.approx(1.0)

    operator = _operator(
        "char_1027_greyy2",
        atk=100.0,
        interval=1000.0,
        sub_profession="bombard",
        talents=[SimEffect(name="trait", kind="trait", bb=raw_trait["bb"])],
    )
    kit = build_kit(operator)
    assert kit is not None
    assert kit.talent.hits == 3
    assert any(
        "attack@enable_third_attack" in note and "shockwave count to 3" in note
        for note in kit.notes
    )

    result, _ = _run(operator, _enemy(hp=100000), seconds=0.05)
    assert result.damage_by_type["phys"] == pytest.approx(300.0)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_demetr_s3_finish_listener_duration_is_documented() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    for chess_id in ("chess_char_5_13_a", "chess_char_5_13_b"):
        raw_s3 = _real_skill(data, chess_id, "skchr_demetr_3")
        assert raw_s3["bb"]["attack@finish_listener_duration"] == pytest.approx(3.0)

    raw_s3 = _real_skill(data, "chess_char_5_13_a", "skchr_demetr_3")
    operator = make_operator(data, "chess_char_5_13_a", GridPosition(row=9, col=5))
    operator = operator.model_copy(update={"skills": [skill_from_record(raw_s3)]})
    notes = build_kit(operator).notes
    assert any(
        "attack@finish_listener_duration 3s" in note
        and "elite/leader" in note
        and "move-redeploy" in note
        for note in notes
    )


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_taraxa_fly_keys_are_animation_only() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    for chess_id in ("chess_char_3_06_a", "chess_char_3_06_b"):
        for skill_id in ("skchr_taraxa_1", "skchr_taraxa_2"):
            bb = _real_skill(data, chess_id, skill_id)["bb"]
            assert bb["attack@fly_duration"] == pytest.approx(0.5)
            assert bb["attack@fly_end_duration"] == pytest.approx(0.35)
            assert bb["attack@fly_height"] == pytest.approx(0.4)

    raw_s2 = _real_skill(data, "chess_char_3_06_a", "skchr_taraxa_2")
    operator = make_operator(data, "chess_char_3_06_a", GridPosition(row=9, col=5))
    operator = operator.model_copy(update={"skills": [skill_from_record(raw_s2)]})
    notes = build_kit(operator).notes
    assert any(
        "attack@fly_duration 0.5s" in note
        and "attack@fly_end_duration 0.35s" in note
        and "attack@fly_height 0.4" in note
        and "animation only" in note
        for note in notes
    )


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_taraxa_s2_heal_scale_2_splash_is_documented() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    for chess_id, expected in (("chess_char_3_06_a", 0.4), ("chess_char_3_06_b", 0.5)):
        raw_s2 = _real_skill(data, chess_id, "skchr_taraxa_2")
        assert raw_s2["bb"]["attack@heal_scale_2"] == pytest.approx(expected)
        assert raw_s2["bb"]["attack@splash_num"] == pytest.approx(2.0)

    raw_s2 = _real_skill(data, "chess_char_3_06_a", "skchr_taraxa_2")
    operator = make_operator(data, "chess_char_3_06_a", GridPosition(row=9, col=5))
    operator = operator.model_copy(update={"skills": [skill_from_record(raw_s2)]})
    notes = build_kit(operator).notes
    assert any(
        "attack@heal_scale_2 0.4" in note
        and "attack@splash_num 2" in note
        and "no ally splash-heal channel" in note
        for note in notes
    )


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_aosta_s2_frozen_duration_binds_targets() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    assert _real_skill(data, "chess_char_2_08_a", "skchr_aosta_2")["bb"][
        "attack@frozen_duration"
    ] == pytest.approx(1.0)
    raw_s2 = _real_skill(data, "chess_char_2_08_b", "skchr_aosta_2")
    assert raw_s2["bb"]["attack@frozen_duration"] == pytest.approx(1.2)

    active_s2 = skill_from_record(raw_s2).model_copy(update={"cast_at_s": 0.0})
    operator = _operator("char_346_aosta", atk=100.0, interval=1000.0, skills=[active_s2])
    kit = build_kit(operator)
    assert kit is not None
    assert kit.skills["skchr_aosta_2"].on_hit == (OnHitStatus(key="bind", duration=1.2),)

    result, _ = _run(operator, _enemy(hp=100000), seconds=0.1)
    assert "status:bind" in result.applied_effects


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_chnut_s2_repeat_heal_scale_is_documented() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    assert _real_skill(data, "chess_char_1_15_a", "skchr_chnut_2")["bb"][
        "attack@heal_continuously_scale"
    ] == pytest.approx(1.2)
    raw_s2 = _real_skill(data, "chess_char_1_15_b", "skchr_chnut_2")
    assert raw_s2["bb"]["attack@heal_continuously_scale"] == pytest.approx(1.35)

    operator = _operator("char_4041_chnut", skills=[skill_from_record(raw_s2)])
    notes = build_kit(operator).notes
    assert any(
        "attack@heal_continuously_scale 1.35" in note
        and "no per-target consecutive-heal tracker" in note
        for note in notes
    )


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_ctrail_height_offset_is_presentation_only() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    for chess_id in ("chess_char_2_11_a", "chess_char_2_11_b"):
        for skill_id in ("skchr_ctrail_1", "skchr_ctrail_2"):
            assert _real_skill(data, chess_id, skill_id)["bb"][
                "attack@height_offset"
            ] == pytest.approx(0.8)

    raw_s2 = _real_skill(data, "chess_char_2_11_a", "skchr_ctrail_2")
    operator = make_operator(data, "chess_char_2_11_a", GridPosition(row=9, col=5))
    operator = operator.model_copy(update={"skills": [skill_from_record(raw_s2)]})
    notes = build_kit(operator).notes
    assert any("attack@height_offset 0.8" in note and "presentation only" in note for note in notes)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_hp_ratio_heals_are_mapped_to_self_heal_ratio() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)

    for chess_id, expected in (("chess_char_1_10_a", 0.06), ("chess_char_1_10_b", 0.07)):
        raw_s2 = _real_skill(data, chess_id, "skchr_varkis_2")
        assert raw_s2["bb"]["attack@hp_ratio"] == pytest.approx(expected)
        operator = _operator("char_4166_varkis", skills=[skill_from_record(raw_s2)])
        kit = build_kit(operator)
        assert kit.skills["skchr_varkis_2"].self_heal_ratio == pytest.approx(expected)
        assert any(
            f"attack@hp_ratio {expected:g}" in note and "self_heal_ratio" in note
            for note in kit.notes
        )

    for chess_id in ("chess_char_4_21_a", "chess_char_4_21_b"):
        raw_s3 = _real_skill(data, chess_id, "skchr_hodrer_3")
        assert raw_s3["bb"]["attack@hp_ratio"] == pytest.approx(0.05)
        operator = _operator("char_4088_hodrer", skills=[skill_from_record(raw_s3)])
        kit = build_kit(operator)
        assert kit.skills["skchr_hodrer_3"].self_heal_ratio == pytest.approx(0.05)
        assert any(
            "attack@hp_ratio 0.05" in note and "once per attack" in note for note in kit.notes
        )


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_hp_ratio_self_loss_branches_are_documented() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    cases = (
        (
            "chess_char_4_10_a",
            "chess_char_4_10_b",
            "char_1023_ghost2",
            "skchr_ghost2_3",
            0.03,
            "below hers",
        ),
        (
            "chess_char_4_11_a",
            "chess_char_4_11_b",
            "char_437_mizuki",
            "skchr_mizuki_3",
            0.15,
            "fewer than 3",
        ),
        (
            "chess_char_6_02_a",
            "chess_char_6_02_b",
            "char_1040_blaze2",
            "skchr_blaze2_2",
            0.05,
            "every attack",
        ),
    )
    for chess_id, elite_id, char_id, skill_id, expected, needle in cases:
        for variant_id in (chess_id, elite_id):
            raw = _real_skill(data, variant_id, skill_id)
            assert raw["bb"]["attack@hp_ratio"] == pytest.approx(expected)
        raw = _real_skill(data, chess_id, skill_id)
        operator = _operator(char_id, atk=100.0, skills=[skill_from_record(raw)])
        notes = build_kit(operator).notes
        assert any(f"attack@hp_ratio {expected:g}" in note and needle in note for note in notes)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_attack_interval_cut_and_aim_cadences() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)

    for chess_id in ("chess_char_3_15_a", "chess_char_3_15_b"):
        assert _real_skill(data, chess_id, "skchr_brigid_2")["bb"][
            "attack@interval"
        ] == pytest.approx(0.25)
    raw_s2 = _real_skill(data, "chess_char_3_15_b", "skchr_brigid_2")
    operator = _operator("char_4177_brigid", atk=100.0, skills=[skill_from_record(raw_s2)])
    assert build_kit(operator).skills["skchr_brigid_2"].hits == 5

    for chess_id in ("chess_char_2_19_a", "chess_char_2_19_b"):
        assert _real_skill(data, chess_id, "skchr_rosesa_2")["bb"][
            "attack@interval"
        ] == pytest.approx(1.0)
    raw_s2 = _real_skill(data, "chess_char_2_19_a", "skchr_rosesa_2")
    operator = _operator("char_4163_rosesa", skills=[skill_from_record(raw_s2)])
    assert any(
        "attack@interval 1s" in note and "damage-deferral" in note
        for note in build_kit(operator).notes
    )

    for chess_id in ("chess_char_6_18_a", "chess_char_6_18_b"):
        assert _real_skill(data, chess_id, "skchr_lemuen_2")["bb"][
            "attack@interval"
        ] == pytest.approx(0.25)
    raw_s2 = _real_skill(data, "chess_char_6_18_a", "skchr_lemuen_2")
    operator = _operator("char_4193_lemuen", atk=100.0, skills=[skill_from_record(raw_s2)])
    kit = build_kit(operator)
    assert kit.skills["skchr_lemuen_2"].atk_scale == pytest.approx(3.55)
    assert any("attack@interval 0.25s" in note for note in kit.notes)


@pytest.mark.skipif(
    not _has_stronghold_data(ACT3_1_1_DATA),
    reason="Stronghold V3_1_1 data is not installed",
)
def test_real_mcnist_s1_interval_volley_is_documented() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    for chess_id in ("chess_char_6_15_a", "chess_char_6_15_b"):
        bb = _real_skill(data, chess_id, "skchr_mcnist_1")["bb"]
        assert bb["attack@times"] == pytest.approx(5.0)
        assert bb["attack@interval"] == pytest.approx(0.2)

    raw_s1 = _real_skill(data, "chess_char_6_15_a", "skchr_mcnist_1")
    operator = _operator("char_4230_mcnist", skills=[skill_from_record(raw_s1)])
    notes = build_kit(operator).notes
    assert any(
        "attack@times 5" in note and "attack@interval 0.2s" in note and "all 5 hits" in note
        for note in notes
    )
