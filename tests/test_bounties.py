from __future__ import annotations

from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.simulator.enemy_generator import (
    Bounty,
    build_generated_wave,
    setup_match_waves,
)
from ark_gamer.simulator.wave_scenario import build_wave_scenario

ACT3_DATA = (
    Path(__file__).resolve().parents[1]
    / ".external"
    / "Stronghold-Protocol"
    / "data"
    / "versions"
    / "act3autochess-v3_1"
)


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_bounty_inserts_into_host_action_and_sets_coin() -> None:
    data = load_stronghold_data(ACT3_DATA)
    setup = setup_match_waves(data, 1, mode_id="mode_single_9", solo=True)
    base = build_generated_wave(data, setup, 1)
    assert base.spawns
    bounty = Bounty(
        bounty_id="b1",
        enemy_key="enemy_1041_lazerd_2",
        count=2,
        coin=3,
        payout="kill",
        owner="p1",
        rounds=2,
    )
    generated = build_generated_wave(data, setup, 1, (bounty,))
    bounty_spawns = [spawn for spawn in generated.spawns if spawn.bounty_id == "b1"]
    assert bounty_spawns
    assert sum(spawn.count for spawn in bounty_spawns) == 2
    assert all(spawn.bounty_owner == "p1" for spawn in bounty_spawns)
    assert all(spawn.bounty_coin == 3 for spawn in bounty_spawns)
    assert all(spawn.time >= 0 for spawn in bounty_spawns)


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_perfect_bounty_pays_no_kill_coin() -> None:
    data = load_stronghold_data(ACT3_DATA)
    setup = setup_match_waves(data, 1, mode_id="mode_single_9", solo=True)
    bounty = Bounty(
        bounty_id="b2",
        enemy_key="enemy_1041_lazerd_2",
        count=1,
        coin=5,
        payout="perfect",
        owner="p1",
    )
    generated = build_generated_wave(data, setup, 1, (bounty,))
    spawn = next(item for item in generated.spawns if item.bounty_id == "b2")
    assert spawn.bounty_coin == 0


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_wave_scenario_accepts_bounties() -> None:
    scenario = build_wave_scenario(
        ACT3_DATA,
        wave_id="",
        match_seed=1,
        round_number=1,
        mode_id="mode_single_9",
        solo=True,
        bounties=(
            Bounty(
                bounty_id="b3",
                enemy_key="enemy_1041_lazerd_2",
                count=1,
                coin=2,
                payout="kill",
                owner="p1",
            ),
        ),
    )
    assert any(enemy.enemy_id == "enemy_1041_lazerd_2" for enemy in scenario.enemies)
