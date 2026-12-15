from __future__ import annotations

import itertools
from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.schemas.common import GridPosition
from ark_gamer.simulator.battle_grid import BattleGrid
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.effects import enemy_skills, skill_from_record
from ark_gamer.simulator.scenario import (
    SimEffect,
    SimEnemy,
    SimOperator,
    SimScenario,
)
from ark_gamer.simulator.wave_scenario import build_wave_scenario

ROOT = Path(__file__).resolve().parents[1]
ACT3_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data" / "versions" / "act3autochess-v3_1"
ACT3_1_1_DATA = (
    ROOT / ".external" / "Stronghold-Protocol" / "data" / "versions" / "act3autochess-v3_1_1"
)


def _talent_effect(raw: dict) -> SimEffect:
    """Carry a real enemy ``talents.bb`` into a SimEffect for runtime tests.

    ``effects.enemy_talent_effects`` currently drops the namespaced keys used by
    this WP; scenario ingestion is tracked separately, so the regression test
    reads the V3_1_1 blackboard directly.
    """

    return SimEffect(
        source_id="enemy-talents",
        name="enemy-talents",
        kind="enemy_talent",
        bb={
            str(key): float(value)
            for key, value in (raw.get("talents") or {}).get("bb", {}).items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        },
    )


def _operator(
    *,
    atk: float,
    row: int,
    col: int,
    offsets: list[tuple[int, int]],
    skills: list,
    talents: list[SimEffect] | None = None,
    projectile: str = "none",
    interval: float = 1000.0,
    damage_type: str = "phys",
    block: int = 0,
    operator_id: str = "op",
) -> SimOperator:
    return SimOperator(
        operator_id=operator_id,
        name="op",
        hp=100000,
        atk=atk,
        defense=0,
        block=block,
        attack_interval=interval,
        position=GridPosition(row=row, col=col),
        range_tiles=[GridPosition(row=row + dr, col=col + dc) for dr, dc in offsets],
        skills=skills,
        talents=talents or [],
        projectile=projectile,
        damage_type=damage_type,
        direction="RIGHT",
    )


def _enemy(
    key: str,
    *,
    hp: float,
    path: list[tuple[int, int]],
    atk: float = 0.0,
    speed: float = 0.0,
    interval: float = 1000.0,
    damage_type: str = "phys",
    talents: list[SimEffect] | None = None,
) -> SimEnemy:
    return SimEnemy(
        enemy_id=key,
        name=key,
        hp=hp,
        atk=atk,
        defense=0,
        res=0,
        speed=speed,
        attack_interval=interval,
        count=1,
        spawn_interval_s=0.0,
        path=[GridPosition(row=row, col=col) for row, col in path],
        talents=talents or [],
        damage_type=damage_type,
    )


def _simulate(
    operators: list[SimOperator],
    enemies: list[SimEnemy],
    *,
    seconds: float,
    seed: int = 1,
):
    scenario = SimScenario(
        scenario_id="wp10-terrain-devices",
        life=10,
        max_time_s=seconds,
        operators=operators,
        enemies=enemies,
    )
    return DeterministicBattleSimulator().simulate_scenario(scenario, seed=seed)


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold 0.4.0 data is not installed")
def test_battle_grid_reads_stage_tiles_and_paths() -> None:
    data = load_stronghold_data(ACT3_DATA)
    stage = data.stages["act3autochess_m03"]
    grid = BattleGrid.from_stage(stage)
    assert grid.passable(9, 10)
    assert not grid.passable(10, 10, fly=False)
    assert grid.passable(10, 10, fly=True)
    assert grid.deployable(9, 3)
    assert not grid.deployable(0, 10)
    path = grid.path_for_route((9, 10), (9, 2))
    assert path[0] == (9, 10)
    assert path[-1] == (9, 2)
    assert all(abs(a[0] - b[0]) + abs(a[1] - b[1]) == 1 for a, b in itertools.pairwise(path))


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold 0.4.0 data is not installed")
@pytest.mark.parametrize(
    "stage_id",
    [
        "act3autochess_m01",
        "act3autochess_m02",
        "act3autochess_m03",
        "act3autochess_m04",
        "act3autochess_m05",
    ],
)
def test_official_ground_paths_are_stable_across_maps(stage_id: str) -> None:
    data = load_stronghold_data(ACT3_DATA)
    grid = BattleGrid.from_stage(data.stages[stage_id])
    assert grid.ground_paths
    for key, official in grid.ground_paths.items():
        start_text, end_text = key.split("->")
        start = tuple(int(value) for value in start_text.split(","))
        end = tuple(int(value) for value in end_text.split(","))
        expected = grid.ground_paths_with_devices.get(key, official)
        path = grid.path_for_route(start, end)  # type: ignore[arg-type]
        assert path == expected
        assert path[0] == start
        assert path[-1] == end
        assert all(
            max(abs(first[0] - second[0]), abs(first[1] - second[1])) == 1
            for first, second in itertools.pairwise(path)
        )
        assert all(grid.passable(row, col) for row, col in path)


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold 0.4.0 data is not installed")
@pytest.mark.parametrize(
    "stage_id",
    ["act3autochess_m01", "act3autochess_m02", "act3autochess_m03"],
)
def test_grid_fallback_paths_are_four_direction_and_passable(stage_id: str) -> None:
    data = load_stronghold_data(ACT3_DATA)
    grid = BattleGrid.from_stage(data.stages[stage_id])
    key, official = next(iter(grid.ground_paths.items()))
    start_text, end_text = key.split("->")
    start = tuple(int(value) for value in start_text.split(","))
    end = tuple(int(value) for value in end_text.split(","))
    path = grid.pathfind(start, end)  # type: ignore[arg-type]
    assert path[0] == start
    assert path[-1] == end
    assert all(grid.passable(row, col) for row, col in path)
    assert all(
        abs(first[0] - second[0]) + abs(first[1] - second[1]) == 1
        for first, second in itertools.pairwise(path)
    )
    assert len(official) >= 1


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold 0.4.0 data is not installed")
def test_scenario_exposes_tile_specials_and_deployable_tiles() -> None:
    scenario = build_wave_scenario(
        ACT3_DATA,
        round_number=1,
        match_seed=4,
        solo=True,
    )
    assert "infection" in scenario.tile_specials.values()
    assert scenario.tile_keys
    assert scenario.melee_deployable_tiles
    assert scenario.ranged_deployable_tiles
    assert scenario.terrain


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold 0.4.0 data is not installed")
def test_illegal_deployment_returns_an_error() -> None:
    from ark_gamer.errors import DataValidationError
    from ark_gamer.schemas.common import GridPosition
    from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
    from ark_gamer.simulator.scenario import SimOperator, SimScenario

    scenario = SimScenario(
        scenario_id="illegal-deploy",
        life=1,
        melee_deployable_tiles=["0,0"],
        require_deployable_positions=True,
        operators=[
            SimOperator(
                operator_id="op",
                name="op",
                hp=100,
                atk=1,
                position=GridPosition(row=0, col=2),
            )
        ],
    )
    with pytest.raises(DataValidationError, match="non-deployable"):
        DeterministicBattleSimulator().simulate_scenario(scenario)


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold 0.4.0 data is not installed")
def test_seeded_scenario_uses_stage_route() -> None:
    scenario = build_wave_scenario(
        ACT3_DATA,
        round_number=1,
        match_seed=1,
        solo=True,
    )
    assert any("stage=act3autochess_m03" in note for note in scenario.notes)
    assert scenario.enemies
    path = scenario.enemies[0].path
    assert path[0].key() == "9,10"
    assert all(abs(a.row - b.row) + abs(a.col - b.col) == 1 for a, b in itertools.pairwise(path))


@pytest.mark.skipif(not ACT3_1_1_DATA.exists(), reason="Stronghold V3_1_1 data is not installed")
def test_skill_projectile_range_drives_halo2_chain_jumps() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.chess["chess_char_5_18_a"]
    skill = skill_from_record(raw["skills"][0]).model_copy(update={"sp_cost": 0.0, "init_sp": 0.0})
    assert skill.bb["attack@chain.max_target"] == 3
    assert skill.bb["attack@projectile_range"] == pytest.approx(1.7)
    operator = _operator(
        atk=100,
        row=0,
        col=0,
        offsets=[(0, offset) for offset in range(1, 6)],
        skills=[skill],
        projectile="bolt",
        damage_type="arts",
    )
    enemies = [
        _enemy(
            f"chain-{col}",
            hp=100000,
            path=[(0, col), (0, col + 1)],
        )
        for col in range(1, 6)
    ]
    result = _simulate([operator], enemies, seconds=0.5)
    assert "skill:projectile-chain" in result.applied_effects
    assert "trait:chain" in result.applied_effects
    assert "projectile:operator:bolt" not in result.applied_effects
    # Main victim + three jumps; the fifth enemy is outside the 1.7-tile jump.
    assert result.damage_by_type["arts"] == pytest.approx(4 * 145.0)


@pytest.mark.skipif(not ACT3_1_1_DATA.exists(), reason="Stronghold V3_1_1 data is not installed")
def test_skill_projectile_range_drives_mcnist_splash() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.chess["chess_char_6_15_a"]
    skill = skill_from_record(raw["skills"][0]).model_copy(update={"sp_cost": 0.0, "init_sp": 0.0})
    assert skill.hit_times == 5
    assert skill.splash_radius == 0
    assert skill.bb["attack@projectile_range"] == pytest.approx(1.1)
    operator = _operator(
        atk=100,
        row=0,
        col=0,
        offsets=[(0, 1), (0, 2)],
        skills=[skill],
        projectile="arrow",
        damage_type="phys",
    )
    enemies = [
        _enemy("main", hp=100000, path=[(0, 1), (0, 2)]),
        _enemy("splash", hp=100000, path=[(0, 2), (0, 3)]),
    ]
    result = _simulate([operator], enemies, seconds=0.5)
    # 5 hits x 95% ATK on the main target; the 1.1-tile splash also hits the
    # adjacent tile once (the existing splash path is per attack, not per hit).
    assert sum(result.damage_by_type.values()) == pytest.approx(570.0)


@pytest.mark.skipif(not ACT3_1_1_DATA.exists(), reason="Stronghold V3_1_1 data is not installed")
def test_extrabomb_projectile_range_and_stun() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.chess["chess_char_4_14_a"]
    skill = skill_from_record(raw["skills"][2]).model_copy(
        update={"sp_cost": 0.0, "init_sp": 0.0, "trigger": "DEFAULT"}
    )
    assert skill.ammo == 20
    assert skill.bb["attack@extrabomb.atk_scale"] == pytest.approx(2.5)
    assert skill.bb["attack@extrabomb.projectile_range"] == pytest.approx(1.7)
    assert skill.bb["attack@extrabomb.stun"] == pytest.approx(5.0)
    operator = _operator(
        atk=100,
        row=0,
        col=0,
        offsets=[(0, 1), (0, 2)],
        skills=[skill],
        projectile="arrow",
        damage_type="phys",
    )
    enemies = [
        _enemy("main", hp=100000, path=[(0, 1), (0, 2)]),
        _enemy("bomb-splash", hp=100000, path=[(0, 2), (0, 3)]),
    ]
    result = _simulate([operator], enemies, seconds=0.5)
    assert "skill:extrabomb" in result.applied_effects
    assert "status:stun" in result.applied_effects
    # 340 main hit (ATK +240%) + two 850 bombs (250% ATK) in the 1.7 radius.
    assert sum(result.damage_by_type.values()) == pytest.approx(2040.0)


@pytest.mark.skipif(not ACT3_1_1_DATA.exists(), reason="Stronghold V3_1_1 data is not installed")
def test_boomerang_projectile_delay_time_holds_return() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.chess["chess_char_3_15_a"]
    skill = skill_from_record(raw["skills"][1]).model_copy(update={"sp_cost": 0.0, "init_sp": 0.0})
    assert skill.bb["attack@projectile_delay_time"] == pytest.approx(1.0)

    def run(seconds: float):
        operator = _operator(
            atk=1,
            row=0,
            col=0,
            offsets=[(0, 1)],
            skills=[skill],
            projectile="boomerang",
            damage_type="phys",
        )
        enemy = _enemy("target", hp=100000, path=[(0, 1), (0, 2)])
        return _simulate([operator], [enemy], seconds=seconds)

    before_delay = run(0.5)
    assert "projectile:impact:boomerang" in before_delay.applied_effects
    assert "projectile:return" not in before_delay.applied_effects
    after_delay = run(2.0)
    assert "projectile:return" in after_delay.applied_effects


@pytest.mark.skipif(not ACT3_1_1_DATA.exists(), reason="Stronghold V3_1_1 data is not installed")
def test_actoxi_death_cloud_uses_projectile_range_and_lifetime() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.enemies["enemy_9006_actoxi"]
    talent = _talent_effect(raw)
    assert talent.bb["1.projectile_range"] == pytest.approx(0.8)
    assert talent.bb["1.projectile_life_time"] == pytest.approx(8.0)
    operator = _operator(
        atk=100,
        row=0,
        col=2,
        offsets=[(0, 0), (0, 1)],
        skills=[],
    )
    operator.block = 1
    enemy = _enemy(
        "enemy_9006_actoxi",
        hp=50,
        path=[(0, 2), (0, 3)],
        atk=100,
        talents=[talent],
    )
    # Keep one enemy alive: the battle loop ends on a clear field, which would
    # otherwise skip every death-zone tick.
    dummy = _enemy("dummy", hp=100000, path=[(5, 5), (5, 6)])
    result = _simulate([operator], [enemy, dummy], seconds=3.0)
    assert "enemy:death-cloud" in result.applied_effects
    assert "enemy:death-zone-tick" in result.applied_effects
    # The killing operator stands on the death tile: 15 arts per 1 s tick.
    op_stats = next(stats for stats in result.unit_stats if stats.unit_id == "operator:op")
    assert op_stats.damage_taken >= 30.0


@pytest.mark.skipif(not ACT3_1_1_DATA.exists(), reason="Stronghold V3_1_1 data is not installed")
def test_dkmage_epdamage_chain_uses_projectile_range() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.enemies["enemy_1225_dkmage"]
    talent = _talent_effect(raw)
    assert talent.bb["epdamage.attack@projectile_range"] == pytest.approx(1.6)
    assert talent.bb["epdamage.attack@max_target"] == pytest.approx(4.0)
    operators = [
        _operator(
            atk=0,
            row=0,
            col=col,
            offsets=[(0, 0)],
            skills=[],
            operator_id=f"op-{col}",
        )
        for col in range(1, 5)
    ]
    enemy = _enemy(
        "enemy_1225_dkmage",
        hp=100000,
        path=[(0, 1), (0, 2)],
        atk=100,
        interval=1000.0,
        damage_type="arts",
        talents=[talent],
    )
    enemy.apply_way = "RANGED"
    enemy.range_radius = 2.0
    result = _simulate(operators, [enemy], seconds=0.3)
    assert "enemy:epdamage-chain" in result.applied_effects
    # 100 arts on the main target, then 0.6-decaying jumps over three others.
    assert sum(
        stats.damage_taken
        for stats in result.unit_stats
        if stats.unit_id.startswith("operator:op-")
    ) == pytest.approx(100.0 + 60.0 + 36.0 + 21.6)


@pytest.mark.skipif(not ACT3_1_1_DATA.exists(), reason="Stronghold V3_1_1 data is not installed")
def test_parrot_m0_speed_up_duration_shortens_leak_time() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.enemies["enemy_10045_parrot"]
    talent = _talent_effect(raw)
    assert talent.bb["M0SpeedUp.duration"] == pytest.approx(5.0)
    assert talent.bb["M0SpeedUp.move_speed"] == pytest.approx(3.0)

    def run(talents: list[SimEffect]):
        operator = _operator(
            atk=1,
            row=0,
            col=0,
            offsets=[(0, 1)],
            skills=[],
        )
        enemy = _enemy(
            "enemy_10045_parrot",
            hp=100000,
            path=[(0, col) for col in range(1, 13)],
            speed=0.3,
            talents=talents,
        )
        return _simulate([operator], [enemy], seconds=68.0)

    baseline = run([])
    boosted = run([talent])
    assert "enemy:speed-up:M0" not in baseline.applied_effects
    assert "enemy:speed-up:M0" in boosted.applied_effects
    # 11 path steps at 0.3 x 0.5 tiles/s need ~73 s; the 5 s x3 buff saves
    # ~10 s, so only the boosted run clears the path inside 68 s.
    assert not baseline.leaks
    assert boosted.leaks


@pytest.mark.skipif(not ACT3_1_1_DATA.exists(), reason="Stronghold V3_1_1 data is not installed")
def test_lrmzrd_max_projectile_count_orbits_and_hits() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.enemies["enemy_1431_lrmzrd"]
    skills = enemy_skills(raw)
    assert skills[0].prefab_key == "summonFireball"
    assert skills[0].bb["max_projectile_count"] == 3
    assert skills[0].atk_scale == pytest.approx(1.0)
    operator = _operator(atk=0, row=0, col=0, offsets=[(0, 0)], skills=[])
    enemy = _enemy(
        "enemy_1431_lrmzrd",
        hp=100000,
        path=[(0, 1), (0, 2)],
        atk=900,
        speed=0.0,
        damage_type="arts",
    )
    enemy.skills = skills
    # Fragments spawn at 0 / 15 / 30 s and each sweeps over the adjacent tile
    # once for 100 % ATK arts (900).
    result = _simulate([operator], [enemy], seconds=33.0)
    assert "enemy-skill:summonFireball:spawn" in result.applied_effects
    assert "enemy-skill:summonFireball:hit" in result.applied_effects
    stats = next(stats for stats in result.unit_stats if stats.unit_id == "operator:op")
    assert stats.damage_taken == pytest.approx(3 * 900.0)


@pytest.mark.skipif(not ACT3_1_1_DATA.exists(), reason="Stronghold V3_1_1 data is not installed")
def test_lrmzrd_max_projectile_count_caps_live_fragments() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.enemies["enemy_1431_lrmzrd"]
    skills = enemy_skills(raw)
    assert skills[0].bb["max_projectile_count"] == 3
    far_operator = _operator(atk=0, row=5, col=5, offsets=[(0, 0)], skills=[])
    enemy = _enemy(
        "enemy_1431_lrmzrd",
        hp=100000,
        path=[(0, 1), (0, 2)],
        atk=900,
        speed=0.0,
        damage_type="arts",
    )
    enemy.skills = skills
    # No operator touches the three live fragments, so the 45 s cast is skipped.
    result = _simulate([far_operator], [enemy], seconds=46.0)
    assert "enemy-skill:summonFireball:cap" in result.applied_effects
    assert "enemy-skill:summonFireball:hit" not in result.applied_effects


@pytest.mark.skipif(not ACT3_1_1_DATA.exists(), reason="Stronghold V3_1_1 data is not installed")
def test_lasso_uses_projectile_life_time_for_stun_and_dot() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.enemies["enemy_9033_acdeer"]
    skills = enemy_skills(raw)
    lasso = next(skill for skill in skills if skill.prefab_key == "Lasso")
    assert lasso.bb["projectile_life_time"] == pytest.approx(10.0)
    assert lasso.atk_scale == pytest.approx(0.2)
    operator = _operator(atk=0, row=0, col=0, offsets=[(0, 0)], skills=[])
    enemy = _enemy(
        "enemy_9033_acdeer",
        hp=100000,
        path=[(0, 1), (0, 2)],
        atk=800,
        speed=0.0,
        damage_type="arts",
    )
    enemy.skills = skills
    # Lasso's 40 s initial cooldown: the stun and 1 s rider last the data's
    # 10 s, i.e. ten 20 % ATK arts ticks (160 each).
    result = _simulate([operator], [enemy], seconds=52.0)
    assert "enemy-skill:Lasso" in result.applied_effects
    assert "status:stun" in result.applied_effects
    assert "dot:operator" in result.applied_effects
    stats = next(stats for stats in result.unit_stats if stats.unit_id == "operator:op")
    assert stats.damage_taken == pytest.approx(10 * 160.0)


@pytest.mark.skipif(not ACT3_1_1_DATA.exists(), reason="Stronghold V3_1_1 data is not installed")
def test_nymph_skill_plain_projectile_range_drives_splash() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.chess["chess_char_6_10_a"]
    skill = skill_from_record(raw["skills"][1]).model_copy(update={"sp_cost": 0.0, "init_sp": 0.0})
    assert skill.bb["atk_scale"] == pytest.approx(2.7)
    assert skill.bb["projectile_range"] == pytest.approx(1.5)

    def run(active_skill):
        operator = _operator(
            atk=100,
            row=0,
            col=0,
            offsets=[(0, 1), (0, 2)],
            skills=[active_skill],
            damage_type="arts",
        )
        enemies = [
            _enemy("main", hp=100000, path=[(0, 1), (0, 2)]),
            _enemy("splash", hp=100000, path=[(0, 2), (0, 3)]),
        ]
        return _simulate([operator], enemies, seconds=0.5)

    with_range = run(skill)
    without_range = run(
        skill.model_copy(
            update={
                "bb": {key: value for key, value in skill.bb.items() if key != "projectile_range"}
            }
        )
    )
    # 270 % ATK on the main target + the same damage on the 1.5-tile splash.
    assert sum(with_range.damage_by_type.values()) == pytest.approx(540.0)
    assert sum(without_range.damage_by_type.values()) == pytest.approx(270.0)


@pytest.mark.skipif(not ACT3_1_1_DATA.exists(), reason="Stronghold V3_1_1 data is not installed")
def test_acrbot_talent_projectile_range_drives_death_explosion() -> None:
    data = load_stronghold_data(ACT3_1_1_DATA)
    raw = data.chess["chess_char_5_22_a"]
    talent_raw = raw["talents"][0]["bb"]
    assert talent_raw["projectile_range"] == pytest.approx(1.7)
    assert talent_raw["atk_scale"] == pytest.approx(1.5)
    talent = SimEffect(
        source_id="talent:acrbot",
        name="荒蛮之心",
        kind="talent",
        bb={
            str(key): float(value)
            for key, value in talent_raw.items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        },
    )
    operator = _operator(
        atk=100,
        row=0,
        col=1,
        offsets=[(0, 0)],
        skills=[],
        talents=[talent],
        block=1,
    ).model_copy(update={"hp": 100})
    enemy = _enemy("killer", hp=100000, path=[(0, 1), (0, 2)], atk=1000, interval=1.0)
    result = _simulate([operator], [enemy], seconds=0.5)
    assert "talent:death-explosion" in result.applied_effects
    assert "status:stun" in result.applied_effects
    # 150 % ATK arts on the killer inside the 1.7-tile death blast.
    assert result.damage_by_type["arts"] == pytest.approx(150.0)


def test_bridge_device_metadata_is_available_to_runtime_grid() -> None:
    grid = BattleGrid.from_stage(
        {
            "id": "bridge-test",
            "rows": ["S#E"],
            "tiles": {
                "S": {"groundPassable": True, "flyPassable": True, "buildable": "NONE"},
                "#": {"groundPassable": False, "flyPassable": True, "buildable": "NONE"},
                "E": {"groundPassable": True, "flyPassable": True, "buildable": "NONE"},
            },
            "devices": [
                {
                    "role": "bridge",
                    "active": True,
                    "bb": {"bridge_duration": 6, "time_each_tile": 0.4},
                }
            ],
        }
    )
    assert grid.bridge_parameters() == pytest.approx((6.0, 0.4))
    assert grid.bridge_devices()


def test_ranged_enemy_projectile_delay_and_speed_are_live() -> None:
    talent = SimEffect(
        source_id="projectile",
        name="projectile",
        kind="enemy_talent",
        bb={
            "attack@projectile_delay_time": 0.5,
            "projectile_move_speed": 10.0,
            "projectile_life_time": 2.0,
        },
    )

    def run(seconds: float):
        operator = _operator(
            atk=0,
            row=0,
            col=0,
            offsets=[(0, 0)],
            skills=[],
        )
        enemy = _enemy(
            "ranged-projectile",
            hp=100000,
            path=[(0, 1), (0, 2)],
            atk=100,
            interval=1000.0,
            talents=[talent],
        ).model_copy(update={"apply_way": "RANGED", "range_radius": 3.0})
        return _simulate([operator], [enemy], seconds=seconds)

    before = run(0.25)
    assert sum(stats.damage_taken for stats in before.unit_stats) == pytest.approx(0.0)
    after = run(1.0)
    assert sum(stats.damage_taken for stats in after.unit_stats) > 0
