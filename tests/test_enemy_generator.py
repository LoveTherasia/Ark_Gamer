from __future__ import annotations

import json
from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.errors import DataValidationError
from ark_gamer.simulator.enemy_generator import (
    Rng,
    build_generated_wave,
    derive_seed,
    seed_from_battle_id,
    setup_match_waves,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
ACT2_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data"
ACT3_DATA = ACT2_DATA / "versions" / "act3autochess-v3_1"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _assert_setup(actual, expected: dict) -> None:
    assert actual.stage_id == expected["stageId"]
    assert list(actual.factions) == expected["factions"]
    assert actual.boss_id == expected["bossId"]
    assert actual.hidden_boss_id == expected["hiddenBossId"]
    assert list(actual.type_slots) == expected["typeSlots"]
    assert list(actual.picks[1:]) == expected["picks"]


def _assert_waves(data, setup, expected: dict) -> None:
    for round_number in range(1, 16):
        actual = build_generated_wave(data, setup, round_number)
        wanted = expected["waves"][str(round_number)]
        assert actual.template_id == wanted["templateId"]
        assert [
            (
                spawn.enemy_key,
                spawn.count,
                spawn.time,
                round(spawn.interval, 6),
                spawn.route_index,
            )
            for spawn in actual.spawns
        ] == [
            (
                spawn["key"],
                spawn["count"],
                spawn["time"],
                round(spawn["interval"], 6),
                spawn["routeIndex"],
            )
            for spawn in wanted["spawns"]
        ]


def test_rng_matches_js_mulberry32() -> None:
    rng = Rng(derive_seed(42, "setup"))
    assert rng.state() == 3522010303
    assert [round(rng.next(), 12) for _ in range(5)] == [
        0.636305791326,
        0.437669357518,
        0.554926188663,
        0.979235875653,
        0.195192969637,
    ]


def test_seed_from_battle_id() -> None:
    assert seed_from_battle_id("1ksvgob-1.1.1.n:p_ec28c05bfb") == 3434603051
    assert seed_from_battle_id("1ksvgob.3.1") == 3434603051
    with pytest.raises(DataValidationError, match="base36"):
        seed_from_battle_id("not_base36!.1.1")


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold 0.4.0 data is not installed")
def test_act3_seed1_matches_upstream_generator() -> None:
    data = load_stronghold_data(ACT3_DATA)
    setup = setup_match_waves(data, 1, mode_id="mode_single_5", solo=True)
    expected = _fixture("upstream_act3_seed1.json")
    _assert_setup(setup, expected)
    _assert_waves(data, setup, expected)


@pytest.mark.skipif(not ACT2_DATA.exists(), reason="Stronghold 0.4.0 data is not installed")
def test_act2_seed42_matches_upstream_generator() -> None:
    data = load_stronghold_data(ACT2_DATA)
    setup = setup_match_waves(data, 42, mode_id="mode_single_normal", solo=True)
    expected = _fixture("upstream_act2_seed42.json")
    _assert_setup(setup, expected)
    _assert_waves(data, setup, expected)


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold 0.4.0 data is not installed")
def test_seeded_scenario_selects_the_generated_boss_wave() -> None:
    from ark_gamer.simulator.wave_scenario import build_wave_scenario

    scenario = build_wave_scenario(
        ACT3_DATA,
        round_number=14,
        match_seed=1,
        solo=True,
    )
    assert "act3autochess_h07_03_s" in scenario.scenario_id
    assert any("match_seed=1" in note for note in scenario.notes)
    assert scenario.enemies
