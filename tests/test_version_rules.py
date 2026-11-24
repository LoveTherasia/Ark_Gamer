from __future__ import annotations

from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.data.rules import skill_command_rows, validate_effect_schema, version_rules
from ark_gamer.meta import MatchPlayer, MatchSimulator

ACT3_DATA = (
    Path(__file__).resolve().parents[1]
    / ".external"
    / "Stronghold-Protocol"
    / "data"
    / "versions"
    / "act3autochess-v3_1"
)


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_regulation_rules_and_band_rows() -> None:
    data = load_stronghold_data(ACT3_DATA)
    rules = version_rules(data.config)
    assert rules.equip_hand is True
    assert rules.bond_draw == "regulation"
    assert len(data.bands) == 61
    rows = skill_command_rows(data)
    assert len(rows) == 74
    assert all("effectId" in row for row in rows)


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_effect_schema_is_representable() -> None:
    data = load_stronghold_data(ACT3_DATA)
    problems = validate_effect_schema(data)
    assert problems == []


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_equip_hand_rule_controls_inventory_row() -> None:
    data = load_stronghold_data(ACT3_DATA)
    match = MatchSimulator(data, seed=1, players=[MatchPlayer("p1")])
    player = match.player("p1")
    assert player.inventory is not None
    assert len(player.inventory.equipment) == 5
    assert match.rules.equip_hand
