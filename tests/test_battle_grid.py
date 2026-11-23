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
