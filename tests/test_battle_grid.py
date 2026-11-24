from __future__ import annotations

import itertools
from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.simulator.battle_grid import BattleGrid
from ark_gamer.simulator.wave_scenario import build_wave_scenario

ROOT = Path(__file__).resolve().parents[1]
ACT3_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data" / "versions" / "act3autochess-v3_1"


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
