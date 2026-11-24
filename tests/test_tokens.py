from __future__ import annotations

from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.evaluation import result_reward
from ark_gamer.simulator.scenario import (
    SimEffect,
    SimEnemy,
    SimOperator,
    SimScenario,
    SimSkill,
    SimTokenPlacement,
    SimTokenSpawn,
)
from ark_gamer.simulator.token_spawns import build_start_tokens, build_token_spawns

ROOT = Path(__file__).resolve().parents[1]
ACT3_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data" / "versions" / "act3autochess-v3_1"


def _has_data() -> bool:
    return (ACT3_DATA / "config.json").is_file() and (ACT3_DATA / "chess.json").is_file()


def test_skill_spawns_token_and_token_attacks() -> None:
    operator = SimOperator(
        operator_id="summoner",
        name="summoner",
        hp=1000,
        atk=0,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        range_offsets=[(0, 1), (0, 2)],
        skills=[
            SimSkill(
                skill_id="spawn",
                name="spawn",
                duration=5,
                sp_cost=0,
                init_sp=1,
                sp_type="INCREASE_WITH_TIME",
            )
        ],
        token_spawns=[
            SimTokenSpawn(
                token_id="token_test",
                name="token",
                trigger="skill_start",
                skill_id="spawn",
                duration=2,
                spawn_mode="adjacent",
                hp=100,
                atk=100,
                block=0,
                attack_interval=0.5,
                range_offsets=[(0, 0)],
                damage_type="phys",
            )
        ],
    )
    enemy = SimEnemy(
        enemy_id="enemy",
        hp=10000,
        atk=0,
        speed=0,
        count=1,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
    )
    scenario = SimScenario(
        scenario_id="token",
        operators=[operator],
        enemies=[enemy],
        max_time_s=0.6,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "token:spawn:token_test" in result.applied_effects
    assert result.damage_by_type["phys"] > 0


def test_token_skill_scales_damage_and_stuns() -> None:
    operator = SimOperator(
        operator_id="summoner",
        name="summoner",
        hp=1000,
        atk=0,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        range_offsets=[(0, 1)],
        skills=[
            SimSkill(
                skill_id="spawn",
                name="spawn",
                duration=5,
                sp_cost=0,
                init_sp=1,
                sp_type="INCREASE_WITH_TIME",
            )
        ],
        token_spawns=[
            SimTokenSpawn(
                token_id="token_test",
                name="token",
                trigger="skill_start",
                skill_id="spawn",
                duration=2,
                spawn_mode="adjacent",
                hp=100,
                atk=100,
                block=0,
                attack_interval=0.5,
                range_offsets=[(0, 0)],
                skill_atk_scale=2.0,
                skill_stun=1.0,
            )
        ],
    )
    scenario = SimScenario(
        scenario_id="token-skill",
        operators=[operator],
        enemies=[
            SimEnemy(
                enemy_id="enemy",
                hp=10000,
                atk=0,
                speed=0,
                count=1,
                path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
            )
        ],
        max_time_s=0.6,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.damage_by_type["phys"] >= 200
    assert "status:stun" in result.applied_effects


def test_token_on_deploy_effect() -> None:
    operator = SimOperator(
        operator_id="summoner",
        name="summoner",
        hp=1000,
        atk=100,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        range_offsets=[(0, 0)],
        start_tokens=[
            SimTokenSpawn(
                token_id="token_test",
                name="token",
                trigger="battle_start",
                spawn_mode="adjacent",
                hp=100,
                atk=0,
                block=0,
                attack_interval=1,
                on_deploy_damage=0.5,
                on_deploy_stun=1.0,
                on_deploy_radius=1.5,
            )
        ],
    )
    scenario = SimScenario(
        scenario_id="token-deploy-effect",
        auto_deploy_summons=True,
        operators=[operator],
        enemies=[
            SimEnemy(
                enemy_id="enemy",
                hp=10000,
                atk=0,
                speed=0,
                count=1,
                path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
            )
        ],
        max_time_s=0.1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "token:deploy-effect" in result.applied_effects
    assert result.damage_by_type["phys"] == pytest.approx(50.0)
    assert "status:stun" in result.applied_effects


def test_trap_token_explodes_on_enemy_proximity() -> None:
    operator = SimOperator(
        operator_id="w",
        name="w",
        hp=1000,
        atk=100,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        range_offsets=[(0, 0)],
        skills=[
            SimSkill(
                skill_id="mine",
                name="mine",
                duration=120,
                sp_cost=0,
                init_sp=1,
                sp_type="INCREASE_WITH_TIME",
                trigger="SP_FULL",
            )
        ],
        token_spawns=[
            SimTokenSpawn(
                token_id="token_mine",
                name="mine",
                trigger="skill_start",
                skill_id="mine",
                duration=120,
                spawn_mode="adjacent",
                hp=100,
                atk=0,
                block=0,
                attack_interval=10,
                no_attack=True,
                trap_radius=0.7,
                trap_explode_radius=1.5,
                trap_damage_scale=2.2,
                trap_stun=1.6,
            )
        ],
    )
    scenario = SimScenario(
        scenario_id="trap",
        operators=[operator],
        enemies=[
            SimEnemy(
                enemy_id="enemy",
                hp=10000,
                atk=0,
                speed=0,
                count=1,
                path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
            )
        ],
        max_time_s=0.1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "token:trap:token_mine" in result.applied_effects
    assert result.damage_by_type["phys"] == pytest.approx(220.0)
    assert "status:stun" in result.applied_effects


def test_token_aura_buffs_ally_attack() -> None:
    operator = SimOperator(
        operator_id="ally",
        name="ally",
        hp=1000,
        atk=100,
        block=0,
        attack_interval=0.5,
        position=GridPosition(row=0, col=1),
        range_offsets=[(0, 1)],
    )
    aura = SimOperator(
        operator_id="aura",
        name="aura",
        hp=1000,
        atk=0,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=0),
        start_tokens=[
            SimTokenSpawn(
                token_id="token_aura",
                name="aura",
                trigger="battle_start",
                spawn_mode="adjacent",
                hp=100,
                atk=0,
                block=0,
                attack_interval=10,
                aura_atk_pct=0.2,
                aura_radius=3.0,
            )
        ],
    )
    scenario = SimScenario(
        scenario_id="aura",
        auto_deploy_summons=True,
        operators=[operator, aura],
        enemies=[
            SimEnemy(
                enemy_id="enemy",
                hp=10000,
                atk=0,
                speed=0,
                count=1,
                path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
            )
        ],
        max_time_s=0.1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.damage_by_type["phys"] == pytest.approx(120.0)


def test_token_stats_count_damage_and_kills() -> None:
    operator = SimOperator(
        operator_id="summoner",
        name="summoner",
        hp=1000,
        atk=0,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        skills=[
            SimSkill(
                skill_id="spawn",
                name="spawn",
                duration=5,
                sp_cost=0,
                init_sp=1,
                sp_type="INCREASE_WITH_TIME",
                trigger="SP_FULL",
            )
        ],
        token_spawns=[
            SimTokenSpawn(
                token_id="token_stats",
                name="stats",
                trigger="skill_start",
                skill_id="spawn",
                duration=2,
                spawn_mode="adjacent",
                hp=100,
                atk=100,
                block=0,
                attack_interval=0.5,
                range_offsets=[(0, 0)],
            )
        ],
    )
    scenario = SimScenario(
        scenario_id="token-stats",
        operators=[operator],
        enemies=[
            SimEnemy(
                enemy_id="enemy",
                hp=100,
                atk=0,
                speed=0,
                count=1,
                path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
            )
        ],
        max_time_s=0.2,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    stats = next(stat for stat in result.token_stats if stat.token_id == "token_stats")
    assert stats.deployed == 1
    assert stats.damage > 0
    assert stats.kills == 1


def test_token_expires_after_duration() -> None:
    operator = SimOperator(
        operator_id="summoner",
        name="summoner",
        hp=1000,
        atk=0,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        range_offsets=[(0, 1)],
        skills=[
            SimSkill(
                skill_id="spawn",
                name="spawn",
                duration=5,
                sp_cost=0,
                init_sp=1,
                sp_type="INCREASE_WITH_TIME",
            )
        ],
        token_spawns=[
            SimTokenSpawn(
                token_id="token_test",
                name="token",
                trigger="skill_start",
                skill_id="spawn",
                duration=1,
                spawn_mode="adjacent",
                hp=100,
                atk=0,
                block=0,
                attack_interval=1,
            )
        ],
    )
    scenario = SimScenario(
        scenario_id="token-expire",
        auto_deploy_summons=True,
        operators=[operator],
        enemies=[
            SimEnemy(
                enemy_id="enemy",
                hp=10000,
                atk=0,
                speed=0,
                count=1,
                path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
            )
        ],
        max_time_s=1.2,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "token:expire:token_test" in result.applied_effects


def test_summon_ready_area_waits_for_player_placement() -> None:
    operator = SimOperator(
        operator_id="owner",
        name="owner",
        hp=1000,
        atk=0,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        start_tokens=[
            SimTokenSpawn(
                token_id="token_ready",
                name="ready",
                trigger="battle_start",
                spawn_mode="adjacent",
                hp=100,
                atk=0,
                block=0,
                attack_interval=1,
            )
        ],
    )
    enemy = SimEnemy(
        enemy_id="enemy",
        hp=10000,
        atk=0,
        speed=0,
        count=1,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
    )
    scenario = SimScenario(
        scenario_id="summon-ready",
        operators=[operator],
        enemies=[enemy],
        max_time_s=0.1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "summon:ready:token_ready" in result.applied_effects
    assert "token:spawn:token_ready" not in result.applied_effects

    scenario = SimScenario(
        scenario_id="summon-placed",
        operators=[operator],
        enemies=[enemy],
        max_time_s=0.1,
        summon_placements=[
            SimTokenPlacement(
                owner_operator_id="owner",
                token_id="token_ready",
                position=GridPosition(row=0, col=2),
            )
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "summon:deploy:token_ready" in result.applied_effects
    assert "token:spawn:token_ready" in result.applied_effects


@pytest.mark.skipif(not _has_data(), reason="Stronghold 0.4.0 data is not installed")
def test_act3_token_spawn_rules() -> None:
    data = load_stronghold_data(ACT3_DATA)
    cases = [
        ("char_2015_dusk", "skchr_dusk_3", "token_10015_dusk_drgn", "attack"),
        ("char_4016_kazema", "skchr_kazema_2", "token_10022_kazema_shadow", "skill_start"),
        ("char_1014_nearl2", "skchr_nearl2_3", "token_10019_nearl2_sword", "skill_start"),
        ("char_391_rosmon", "skchr_rosmon_3", "token_10012_rosmon_shield", "skill_start"),
        ("char_484_robrta", "skchr_robrta_2", "token_10018_robrta_mach", "skill_end"),
        ("char_4046_ebnhlz", "skchr_ebnhlz_2", "token_10024_ebnhlz_rcube", "skill_start"),
    ]
    for char_id, skill_id, token_id, trigger in cases:
        spawns = build_token_spawns(data.tokens, char_id, skill_id)
        assert spawns, (char_id, skill_id)
        assert spawns[0].token_id == token_id
        assert spawns[0].trigger == trigger
        assert spawns[0].hp > 0
    shadow = build_token_spawns(data.tokens, "char_4046_ebnhlz", "skchr_ebnhlz_2")[0]
    assert shadow.count_from_energy
    assert shadow.trap_damage_scale == pytest.approx(1.7)


def test_token_dodge_and_shield_passives() -> None:
    operator = SimOperator(
        operator_id="owner",
        name="owner",
        hp=1000,
        atk=0,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        range_offsets=[(0, 0)],
        start_tokens=[
            SimTokenSpawn(
                token_id="token_dodge",
                name="dodge",
                trigger="battle_start",
                spawn_mode="adjacent",
                hp=1000,
                atk=0,
                block=1,
                attack_interval=1,
                dodge=1.0,
            )
        ],
    )
    enemy = SimEnemy(
        enemy_id="enemy",
        hp=10000,
        atk=100,
        speed=0,
        count=1,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
    )
    scenario = SimScenario(
        scenario_id="token-dodge",
        auto_deploy_summons=True,
        operators=[operator],
        enemies=[enemy],
        max_time_s=0.1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "dodge:all" in result.applied_effects

    shielded = operator.model_copy(deep=True)
    shielded.start_tokens[0] = shielded.start_tokens[0].model_copy(
        update={"dodge": 0.0, "shield_ratio": 1.0, "shield_duration": 10.0}
    )
    scenario = SimScenario(
        scenario_id="token-shield",
        auto_deploy_summons=True,
        operators=[shielded],
        enemies=[
            SimEnemy(
                enemy_id="enemy",
                hp=10000,
                atk=500,
                speed=0,
                count=1,
                path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
            )
        ],
        max_time_s=0.1,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "shield:absorb" in result.applied_effects


def test_token_hp_drain_removes_token() -> None:
    operator = SimOperator(
        operator_id="owner",
        name="owner",
        hp=1000,
        atk=0,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        start_tokens=[
            SimTokenSpawn(
                token_id="token_drain",
                name="drain",
                trigger="battle_start",
                spawn_mode="adjacent",
                hp=100,
                atk=0,
                block=0,
                attack_interval=1,
                hp_drain_ratio=1.0,
            )
        ],
    )
    scenario = SimScenario(
        scenario_id="token-drain",
        auto_deploy_summons=True,
        operators=[operator],
        enemies=[
            SimEnemy(
                enemy_id="enemy",
                hp=10000,
                atk=0,
                speed=0,
                count=1,
                path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
            )
        ],
        max_time_s=1.2,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "token:expire:token_drain" in result.applied_effects


def test_token_redeploys_after_respawn_time() -> None:
    operator = SimOperator(
        operator_id="owner",
        name="owner",
        hp=1000,
        atk=0,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        start_tokens=[
            SimTokenSpawn(
                token_id="token_respawn",
                name="respawn",
                trigger="battle_start",
                spawn_mode="adjacent",
                duration=0.1,
                hp=100,
                atk=0,
                block=0,
                attack_interval=1,
                respawn_time=0.5,
                auto_respawn=True,
            )
        ],
    )
    scenario = SimScenario(
        scenario_id="token-respawn",
        auto_deploy_summons=True,
        operators=[operator],
        enemies=[
            SimEnemy(
                enemy_id="enemy",
                hp=10000,
                atk=0,
                speed=0,
                count=1,
                path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
            )
        ],
        max_time_s=0.8,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "token:expire:token_respawn" in result.applied_effects
    assert "token:respawn:token_respawn" in result.applied_effects


def test_operator_lost_warning_is_diagnostic_only() -> None:
    operator = SimOperator(
        operator_id="op",
        name="op",
        hp=100,
        atk=0,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        equipment=[
            SimEffect(
                name="self-damage",
                kind="equipment",
                bb={"self_damage_per_sec": 1000},
            )
        ],
    )
    scenario = SimScenario(
        scenario_id="warning-reward",
        operators=[operator],
        enemies=[
            SimEnemy(
                enemy_id="enemy",
                hp=10000,
                atk=0,
                speed=0,
                count=1,
                path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
            )
        ],
        max_time_s=0.2,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert any("operator lost" in warning for warning in result.warnings)
    assert result_reward(result) == result_reward(result.model_copy(update={"warnings": []}))


@pytest.mark.skipif(not _has_data(), reason="Stronghold 0.4.0 data is not installed")
def test_act3_token_passives() -> None:
    data = load_stronghold_data(ACT3_DATA)
    phantom = build_start_tokens(data.tokens, data.chess["chess_char_4_22_a"])
    bird = next(spawn for spawn in phantom if spawn.token_id == "token_10003_cgbird_bird")
    assert bird.dodge == pytest.approx(0.3)
    assert bird.hp_drain_ratio == pytest.approx(0.03)
    assert bird.taunt == 1
    assert bird.respawn_time == pytest.approx(20.0)
    assert bird.auto_respawn

    machine = build_start_tokens(data.tokens, data.chess["chess_char_6_15_a"])
    structure = next(spawn for spawn in machine if spawn.token_id == "token_10069_mcnist_mcgraf")
    assert structure.shield_ratio == pytest.approx(0.4)
    assert structure.duration == pytest.approx(30.0)
    assert structure.respawn_time == pytest.approx(40.0)
    assert structure.auto_respawn

    platforms = build_start_tokens(data.tokens, data.chess["chess_char_4_15_a"])
    support = next(spawn for spawn in platforms if spawn.token_id == "token_10027_ironmn_pile1")
    assert support.aura_atk_pct == pytest.approx(0.12)


def test_complex_token_stack_and_death_spawn() -> None:
    wolf_spawn = SimTokenSpawn(
        token_id="wolf",
        name="wolf",
        trigger="battle_start",
        spawn_mode="adjacent",
        hp=100,
        atk=10,
        block=1,
        attack_interval=1.0,
        range_offsets=[(0, 0)],
        token_role="wolf_pack",
        stack_max=3,
        stack_interval=0.1,
        stack_block=1,
        fatal_stack_loss=True,
    )
    operator = SimOperator(
        operator_id="vigil",
        name="vigil",
        hp=1000,
        atk=0,
        block=1,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        start_tokens=[wolf_spawn],
    )
    scenario = SimScenario(
        scenario_id="wolf-stack",
        life=10,
        max_time_s=0.35,
        auto_deploy_summons=True,
        operators=[operator],
        enemies=[
            SimEnemy(
                enemy_id="dummy",
                hp=10000,
                atk=0,
                speed=0,
                count=1,
                path=[GridPosition(row=5, col=5), GridPosition(row=5, col=6)],
            )
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, seed=1)
    assert "token:stack" in result.applied_effects

    wreck = SimTokenSpawn(
        token_id="cart_wreck",
        name="wreck",
        trigger="death_spawn",
        spawn_mode="adjacent",
        hp=10,
        atk=0,
        block=1,
        attack_interval=1.0,
        range_offsets=[(0, 0)],
        no_attack=True,
        duration=17,
    )
    cart_spawn = SimTokenSpawn(
        token_id="cart",
        name="cart",
        trigger="battle_start",
        spawn_mode="adjacent",
        hp=1,
        atk=0,
        block=1,
        attack_interval=1.0,
        range_offsets=[(0, 0)],
        token_role="cart",
        death_spawns=[wreck],
    )
    cart_owner = SimOperator(
        operator_id="mitm",
        name="mitm",
        hp=1000,
        atk=0,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        start_tokens=[cart_spawn],
    )
    enemy = SimEnemy(
        enemy_id="enemy",
        hp=10000,
        atk=1000,
        speed=0,
        count=1,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=3)],
    )
    cart_scenario = SimScenario(
        scenario_id="cart-death",
        life=10,
        max_time_s=0.3,
        auto_deploy_summons=True,
        operators=[cart_owner],
        enemies=[enemy],
    )
    cart_result = DeterministicBattleSimulator().simulate_scenario(cart_scenario, seed=1)
    assert "token:death-spawn" in cart_result.applied_effects


@pytest.mark.skipif(not _has_data(), reason="Stronghold 0.4.0 data is not installed")
def test_act3_predeployed_placeable_tokens() -> None:
    data = load_stronghold_data(ACT3_DATA)
    cases = {
        "chess_char_4_22_a": "token_10003_cgbird_bird",
        "chess_char_4_15_a": "token_10027_ironmn_pile1",
        "chess_char_6_03_a": "token_10017_skadi2_dedant",
        "chess_char_3_14_a": "token_10028_vigil_wolf",
        "chess_char_6_19_a": "token_10030_mlyss_wtrman",
        "chess_char_4_14_a": "token_10032_jesca2_jckshd",
        "chess_char_3_19_a": "token_10018_robrta_mach",
        "chess_char_6_15_a": "token_10069_mcnist_mcgraf",
        "chess_char_4_17_a": "token_10008_cqbw_box",
        "chess_char_4_05_a": "token_10009_weedy_cannon",
        "chess_char_2_17_a": "token_10037_mitm_trshrb",
        "chess_char_5_20_a": "token_10050_monstr_prosts",
    }
    for chess_id, token_id in cases.items():
        spawns = build_start_tokens(data.tokens, data.chess[chess_id])
        assert any(spawn.token_id == token_id for spawn in spawns), chess_id
        assert all(spawn.trigger == "battle_start" for spawn in spawns)
        assert all(spawn.placeable for spawn in spawns)

    w_box = next(
        spawn
        for spawn in build_start_tokens(data.tokens, data.chess["chess_char_4_17_a"])
        if spawn.token_id == "token_10008_cqbw_box"
    )
    assert w_box.no_attack
    assert w_box.trap_damage_scale == pytest.approx(2.2)

    wolf = next(
        spawn
        for spawn in build_start_tokens(data.tokens, data.chess["chess_char_3_14_a"])
        if spawn.token_id == "token_10028_vigil_wolf"
    )
    assert wolf.token_role == "wolf_pack"
    assert wolf.stack_max == 3
    assert wolf.stack_interval == pytest.approx(25.0)
    assert wolf.fatal_stack_loss
    assert wolf.block == 1

    water = next(
        spawn
        for spawn in build_start_tokens(data.tokens, data.chess["chess_char_6_19_a"])
        if spawn.token_id == "token_10030_mlyss_wtrman"
    )
    assert water.token_role == "water_copy"
    assert water.copy_owner_stats
    assert water.copy_stat_scale == pytest.approx(0.9)

    seaborn = next(
        spawn
        for spawn in build_start_tokens(data.tokens, data.chess["chess_char_6_03_a"])
        if spawn.token_id == "token_10017_skadi2_dedant"
    )
    assert seaborn.token_role == "countdown"
    assert seaborn.duration == pytest.approx(25.0)
    assert seaborn.untargetable

    cart = next(
        spawn
        for spawn in build_start_tokens(data.tokens, data.chess["chess_char_2_17_a"])
        if spawn.token_id == "token_10037_mitm_trshrb"
    )
    assert cart.token_role == "cart"
    assert cart.death_spawns
    assert cart.death_spawns[0].no_attack
    assert cart.death_spawns[0].block == 1

    construct = next(
        spawn
        for spawn in build_start_tokens(data.tokens, data.chess["chess_char_5_20_a"])
        if spawn.token_id == "token_10050_monstr_prosts"
    )
    assert construct.token_role == "reconstruction"
    assert construct.hp_drain_ratio > 0


def test_start_tokens_respect_deploy_limit_and_owner_death() -> None:
    operator = SimOperator(
        operator_id="owner",
        name="owner",
        hp=100,
        atk=0,
        block=1,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        range_offsets=[(0, 1), (0, 2)],
        start_tokens=[
            SimTokenSpawn(
                token_id="token_start",
                name="start",
                trigger="battle_start",
                count=3,
                deploy_limit=2,
                spawn_mode="adjacent",
                hp=100,
                atk=0,
                block=0,
                attack_interval=1,
            )
        ],
    )
    enemy = SimEnemy(
        enemy_id="enemy",
        hp=10000,
        atk=1000,
        speed=0,
        count=1,
        path=[GridPosition(row=0, col=1), GridPosition(row=0, col=2)],
    )
    scenario = SimScenario(
        scenario_id="start-tokens",
        auto_deploy_summons=True,
        operators=[operator],
        enemies=[enemy],
        max_time_s=0.1,
    )
    from ark_gamer.simulator.hooks import HookBus

    bus = HookBus()
    spawned: list[str] = []
    bus.on(
        "spawn",
        lambda event: (
            spawned.append(event["unit"].spec.token_id)
            if getattr(getattr(event.get("unit"), "spec", None), "is_token", False)
            else None
        ),
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert spawned.count("token_start") == 2
    assert "token:expire:token_start" in result.applied_effects


def test_water_copy_token_splits_and_steals() -> None:
    token = SimTokenSpawn(
        token_id="water_copy",
        name="copy",
        trigger="battle_start",
        spawn_mode="adjacent",
        hp=100,
        atk=10,
        block=0,
        attack_interval=0.5,
        range_offsets=[(0, 1)],
        duration=10,
        split_every=1,
        split_duration=1,
        steal_atk=5,
        steal_atk_max=10,
        steal_def=5,
        steal_def_max=10,
    )
    owner = SimOperator(
        operator_id="owner",
        name="owner",
        hp=1000,
        atk=0,
        block=0,
        attack_interval=100,
        position=GridPosition(row=0, col=1),
        start_tokens=[token],
    )
    enemy = SimEnemy(
        enemy_id="enemy",
        hp=10000,
        atk=100,
        speed=0,
        count=1,
        path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)],
    )
    scenario = SimScenario(
        scenario_id="water-copy",
        life=5,
        max_time_s=0.2,
        auto_deploy_summons=True,
        operators=[owner],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "token:steal" in result.applied_effects
    assert "token:split" in result.applied_effects


def test_act3_token_cost_is_parsed() -> None:
    if not _has_data():
        pytest.skip("Stronghold data is not installed")
    data = load_stronghold_data(ACT3_DATA)
    spawns = build_start_tokens(data.tokens, data.chess["chess_char_6_19_a"])
    assert spawns
    assert all(spawn.deploy_cost >= 0 for spawn in spawns)
