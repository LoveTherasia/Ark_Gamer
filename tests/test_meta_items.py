from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.data.item_keys import SUPPORTED_ITEM_BUFF_KEYS
from ark_gamer.meta.match import MatchPhase, MatchPlayer, MatchSimulator

ACT3_DATA = (
    Path(__file__).resolve().parents[1]
    / ".external"
    / "Stronghold-Protocol"
    / "data"
    / "versions"
    / "act3autochess-v3_1"
)

CHESS = {
    "c1": {"tier": 1, "bonds": ["alpha"], "visible": True},
    "c2": {"tier": 2, "bonds": ["beta"], "visible": True},
    "c3": {"tier": 2, "bonds": ["alpha"], "visible": True},
}

BONDS = {
    "alpha": {"bondId": "alpha", "activeCount": 1, "thresholds": [1], "weight": 10, "buffs": []},
    "beta": {
        "bondId": "beta",
        "activeCount": 1,
        "thresholds": [1],
        "weight": 10,
        "noStack": True,
        "buffs": [],
    },
}

ITEMS = {
    "i_next": {
        "kind": "consume_on_equip",
        "tier": 1,
        "buffs": [{"key": "use_equip_next_gold", "bb": {"count": 2}}],
    },
    "i_shop": {
        "kind": "consume_on_equip",
        "tier": 1,
        "buffs": [{"key": "use_equip_take_shop", "bb": {"count": 1}}],
    },
    "i_bond": {
        "kind": "consume_on_equip",
        "tier": 1,
        "buffs": [{"key": "equip_destory_first_bond_char", "bb": {"count": 1}}],
    },
    "i_coin": {
        "kind": "consume_on_equip",
        "tier": 1,
        "buffs": [{"key": "gain_coin_when_round_start", "bb": {"count": 1}}],
    },
    "i_prep": {
        "kind": "equip",
        "tier": 2,
        "buffs": [{"key": "prep_end_act_bond", "bb": {"count": 2}}],
    },
}


def _match(seed: int = 1) -> MatchSimulator:
    base = load_stronghold_data(ACT3_DATA)
    data = replace(base, chess=CHESS, bonds=BONDS, items=ITEMS)
    return MatchSimulator(data, seed=seed, players=[MatchPlayer("p1")])  # type: ignore[arg-type]


def _give(match: MatchSimulator, item_id: str):
    assert match.add_item("p1", item_id)
    inventory = match._inventory(match.player("p1"))
    return next(piece for piece in inventory.all_items() if piece.piece_id == item_id)


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_item_keys_are_registered() -> None:
    assert {
        "use_equip_next_gold",
        "use_equip_take_shop",
        "equip_destory_first_bond_char",
        "gain_coin_when_round_start",
        "prep_end_act_bond",
    } <= SUPPORTED_ITEM_BUFF_KEYS


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_next_gold_and_round_start_coin() -> None:
    match = _match(1)
    player = match.player("p1")
    operator = match.recruit_operator("p1", "c1")
    assert operator is not None

    item = _give(match, "i_next")
    result = match.equip_item("p1", item.uid, operator)
    assert result["ok"] and result["consumed"]
    assert player.pending_funds == 2

    player.funds = 0
    match.start_round(2)
    assert player.funds == match.economy.income(2) + 2
    assert player.pending_funds == 0

    item = _give(match, "i_coin")
    result = match.equip_item("p1", item.uid, operator)
    assert result["ok"] and result["consumed"]
    assert player.item_round_coins == 1
    before = player.funds
    match.start_round(3)
    assert player.funds == before + match.economy.income(3) + 1


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_take_shop_moves_chess_to_inventory() -> None:
    match = _match(2)
    player = match.player("p1")
    match.start_round(1)
    operator = match.recruit_operator("p1", "c1")
    assert operator is not None
    inventory = match._inventory(player)

    chess_slots = [slot for slot in player.shop.slots if slot is not None and slot.kind == "chess"]
    assert chess_slots
    taken_id = chess_slots[0].item_id
    before = len(inventory.all_chess())

    item = _give(match, "i_shop")
    result = match.equip_item("p1", item.uid, operator)
    assert result["ok"] and result["consumed"]
    assert sum(1 for slot in player.shop.slots if slot is not None and slot.kind == "chess") == (
        len(chess_slots) - 1
    )
    assert any(piece.piece_id == taken_id for piece in inventory.all_chess())
    assert len(inventory.all_chess()) == before + 1


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_first_bond_char_grant_on_equip() -> None:
    match = _match(3)
    player = match.player("p1")
    operator = match.recruit_operator("p1", "c1")
    assert operator is not None
    inventory = match._inventory(player)
    before = len(inventory.all_chess())

    item = _give(match, "i_bond")
    result = match.equip_item("p1", item.uid, operator)
    assert result["ok"] and result["consumed"]
    granted = [
        piece
        for piece in inventory.all_chess()
        if "alpha" in (match.data.chess.get(piece.piece_id) or {}).get("bonds", [])
    ]
    assert len(inventory.all_chess()) == before + 1
    assert len(granted) >= 2


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_prep_end_act_bond_adds_layers_to_active_bond() -> None:
    match = _match(4)
    player = match.player("p1")
    operator = match.recruit_operator("p1", "c1")
    assert operator is not None
    inventory = match._inventory(player)
    piece = inventory.find(operator)
    assert piece is not None
    assert inventory.move_to_board(operator, "0,0")

    item = _give(match, "i_prep")
    result = match.equip_item("p1", item.uid, operator)
    assert result["ok"] and not result["consumed"]
    assert "i_prep" in piece.items

    match.phase = MatchPhase.PREP
    match.round = 1
    match.end_prep()
    assert player.bond_layers["alpha"] == 2
