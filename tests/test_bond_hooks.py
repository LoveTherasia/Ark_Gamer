from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.meta.bond_hooks import BondHooks
from ark_gamer.meta.match import MatchPlayer, MatchSimulator
from ark_gamer.meta.pool import chess_tier

ACT3_DATA = (
    Path(__file__).resolve().parents[1]
    / ".external"
    / "Stronghold-Protocol"
    / "data"
    / "versions"
    / "act3autochess-v3_1"
)

CHESS = {
    "c1": {"tier": 1, "bonds": ["deputShip"], "visible": True},
    "c2": {"tier": 2, "bonds": ["visiShip"], "visible": True},
    "c3": {"tier": 2, "bonds": ["miraShip"], "visible": True},
}

BONDS = {
    "deputShip": {
        "bondId": "deputShip",
        "activeCount": 1,
        "thresholds": [1, 3],
        "weight": 10,
        "countMode": "BOARD",
        "noStack": False,
        "buffs": [
            {
                "key": "bond_activated_add_layer",
                "bb": {"layer": 2, "more_layer": 4, "count": 3},
            }
        ],
    },
    "visiShip": {
        "bondId": "visiShip",
        "activeCount": 1,
        "thresholds": [1],
        "weight": 10,
        "countMode": "BOARD",
        "noStack": False,
        "buffs": [
            {"key": "bond_layer_gain_coin", "bb": {"layer": 10, "count": 2}},
            {
                "key": "bond_goods_disc_tier2",
                "bb": {"discount": 1},
                "bbStr": {"layer_list": "80,150", "bond": "visiShip"},
            },
        ],
    },
    "miraShip": {
        "bondId": "miraShip",
        "activeCount": 1,
        "thresholds": [1],
        "weight": 10,
        "countMode": "BOARD",
        "noStack": False,
        "buffs": [
            {
                "key": "bond_refresh_shop_next_free",
                "bb": {"baseprob": 1.0, "prob": 0.0, "probk": 0.25},
            },
            {"key": "bond_layer_shop_same_tier", "bb": {"layer": 100}},
        ],
    },
}


def _data() -> object:
    base = load_stronghold_data(ACT3_DATA)
    return replace(base, chess=CHESS, bonds=BONDS)


def _match(seed: int = 1) -> MatchSimulator:
    return MatchSimulator(_data(), seed=seed, players=[MatchPlayer("p1")])  # type: ignore[arg-type]


def _place(match: MatchSimulator, chess_id: str, tile: str = "0,0") -> None:
    player = match.player("p1")
    inventory = match._inventory(player)
    piece = inventory.add_chess(chess_id)
    assert piece is not None
    assert inventory.move_to_board(piece.uid, tile)


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_bond_hooks_read_official_buffs() -> None:
    data = _data()
    deput = BondHooks(data, "deputShip")  # type: ignore[arg-type]
    assert deput.activated_layers(1) == 2
    assert deput.activated_layers(2) == 4

    visi = BondHooks(data, "visiShip")  # type: ignore[arg-type]
    assert visi.layer_coin() == (10, 2)
    assert visi.discount_tiers() == [80, 150]
    assert visi.discount_amount() == 1

    mira = BondHooks(data, "miraShip")  # type: ignore[arg-type]
    assert mira.mira_free_chance(0) == pytest.approx(1.0)
    assert mira.mira_force_tier_layer() == 100


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_bond_layer_coin_and_discount_latch() -> None:
    match = _match()
    _place(match, "c2")
    player = match.player("p1")
    player.funds = 0

    match.add_bond_layers("p1", "visiShip", 10, require_active=True)
    assert player.funds == 2
    assert player.bond_layer_coins["visiShip"] == 1

    match.add_bond_layers("p1", "visiShip", 10)
    assert player.funds == 4

    match.add_bond_layers("p1", "visiShip", 60)
    assert player.bond_discount_tier["visiShip"] == 1
    assert match._bond_price_discount(player, "c2") == 1
    assert match._bond_price_discount(player, "c1") == 0


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_deput_adds_layers_to_active_bonds() -> None:
    match = _match()
    _place(match, "c1", "0,0")
    _place(match, "c2", "0,1")
    player = match.player("p1")
    match.add_bond_layers("p1", "deputShip", 1, require_active=True)
    match.add_bond_layers("p1", "visiShip", 1, require_active=True)

    before = player.bond_layers["visiShip"]
    match._apply_deput_layers(player)
    assert player.bond_layers["visiShip"] == before + 2
    assert player.bond_layers["deputShip"] == 3


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_mira_grants_free_refresh_and_forces_shop_tier() -> None:
    match = _match()
    _place(match, "c3")
    player = match.player("p1")
    match.add_bond_layers("p1", "miraShip", 100, require_active=True)
    player.funds = 50

    result = match.refresh_shop("p1")
    assert result["ok"]
    assert player.shop.free_refreshes == 1
    chess_slot = next(
        slot for slot in player.shop.slots if slot is not None and slot.kind == "chess"
    )
    assert chess_tier(match.data, chess_slot.item_id) == player.shop.level
