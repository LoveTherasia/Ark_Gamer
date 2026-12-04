"""Second batch of band economy hooks: refusals, shop preference and discounts."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.data.band_keys import SUPPORTED_BAND_BUFF_KEYS
from ark_gamer.meta.band_hooks import BandHooks
from ark_gamer.meta.economy import ShopSlot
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
    "c4": {"tier": 3, "bonds": ["gamma"], "visible": True},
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
    "gamma": {
        "bondId": "gamma",
        "activeCount": 1,
        "thresholds": [1],
        "weight": 10,
        "noStack": True,
        "buffs": [],
    },
}

ITEMS = {"i_test": {"kind": "equip", "tier": 1, "price": 2, "buffs": []}}


def _buff(key: str, bb: dict[str, Any], bb_str: dict[str, Any] | None = None) -> dict[str, Any]:
    row: dict[str, Any] = {"key": key, "bb": bb}
    if bb_str:
        row["bbStr"] = bb_str
    return row


def _skill(
    effect_id: str,
    key: str,
    bb: dict[str, Any],
    bb_str: dict[str, Any] | None = None,
    *,
    target_type: str = "NO_TARGET",
) -> dict[str, Any]:
    return {
        "effectId": effect_id,
        "type": "ACTIVE",
        "cost": 1,
        "availType": "ROUND_RESET",
        "availCount": 2,
        "unlockType": "band_skill_load",
        "unlockParam": [],
        "targetType": target_type,
        "targetFilterType": "CHAR" if target_type == "COMMON_CHESS" else None,
        "buffs": [_buff(key, bb, bb_str)],
    }


def _data(
    *,
    buffs: list[dict[str, Any]] | None = None,
    skill: dict[str, Any] | None = None,
) -> Any:
    base = load_stronghold_data(ACT3_DATA)
    band = {
        "bandId": "band_test",
        "totalHp": 20,
        "buffs": buffs or [],
        "skills": [skill] if skill else [],
    }
    return replace(
        base,
        bands={"band_test": band},
        chess=CHESS,
        bonds=BONDS,
        items=ITEMS,
    )


def _prep_match(data: Any, seed: int) -> tuple[MatchSimulator, MatchPlayer]:
    match = MatchSimulator(data, seed=seed, players=[MatchPlayer("p1")])
    player = match.player("p1")
    player.band_id = "band_test"
    match.commands.start(player.command, "band_test")
    match.start_round(1)
    player.funds = 50
    match.phase = MatchPhase.PREP
    return match, player


def _beta_only_shop(player: MatchPlayer) -> None:
    for index, slot in enumerate(player.shop.slots):
        if slot is not None and slot.kind == "chess":
            player.shop.slots[index] = ShopSlot("chess", "c2", 3)


def _alpha_slots(match: MatchSimulator, player: MatchPlayer) -> list[ShopSlot]:
    return [
        slot
        for slot in player.shop.slots
        if slot is not None
        and slot.kind == "chess"
        and "alpha" in ((match.data.chess.get(slot.item_id) or {}).get("bonds") or [])
    ]


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_shop_up_bond_refresh_hook_parses_lvlist() -> None:
    data = _data(
        buffs=[
            _buff(
                "shop_up_bond_refresh_once",
                {"cnt": 0, "price": 0},
                {"bond": "alpha", "lvlist": "2,4,6"},
            )
        ],
        skill=_skill("aceffect_test", "shop_up_bond_refresh_once", {"cnt": 0, "price": 0}),
    )
    hooks = BandHooks(data, "band_test")
    assert hooks.shop_up_bond_refresh(2) == ("alpha", 1)
    assert hooks.shop_up_bond_refresh(4) == ("alpha", 1)
    assert hooks.shop_up_bond_refresh(3) is None
    assert hooks.supported_keys == ("shop_up_bond_refresh_once",)
    assert {
        "buy_bond_char_cnt_gain_equip",
        "shop_up_bond_refresh_once",
        "skill_cost_grow_per_use",
        "skill_cost_reduce_on_buy_bond",
        "skill_gain_all_shop_char",
        "skill_refresh_shop_bond_char",
        "skill_refresh_shop_high_tier",
        "skill_remove_gain_bond_char",
        "skill_next_equip_buy_discount",
        "skill_sell_char_bond_layer",
    } <= SUPPORTED_BAND_BUFF_KEYS


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_level_up_pending_bond_refresh_applies_on_next_refresh(monkeypatch) -> None:
    data = _data(
        buffs=[
            _buff(
                "shop_up_bond_refresh_once",
                {"cnt": 0, "price": 0},
                {"bond": "alpha", "lvlist": "2,4,6"},
            )
        ]
    )
    match, player = _prep_match(data, 7)
    _beta_only_shop(player)

    assert match.level_up_shop("p1")["ok"]
    assert player.shop.level == 2
    assert player.band_bond_refreshes == 1
    assert player.band_bond_refresh_bond == "alpha"

    # Keep the refreshed shop non-alpha so the preference must do the work.
    monkeypatch.setattr(match.economy, "roll_shop", lambda *args, **kwargs: None)
    assert match.refresh_shop("p1")["ok"]
    assert _alpha_slots(match, player)
    assert player.band_bond_refreshes == 0


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_skill_refresh_shop_bond_char_prefers_bond(monkeypatch) -> None:
    data = _data(
        skill=_skill(
            "aceffect_test_refresh",
            "skill_refresh_shop_bond_char",
            {"count": 1},
            {"bond": "alpha"},
        )
    )
    match, player = _prep_match(data, 8)
    _beta_only_shop(player)
    refreshes = player.shop.refreshes_round

    view = match.command_view("p1")
    assert view is not None and view["usable"]
    monkeypatch.setattr(match.economy, "roll_shop", lambda *args, **kwargs: None)
    result = match.use_command("p1", str(view["effect_id"]), {})
    assert result["ok"], result
    assert player.shop.refreshes_round == refreshes + 1
    assert _alpha_slots(match, player)


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_skill_remove_gain_bond_char_swaps_target_for_bond_chess() -> None:
    data = _data(
        skill=_skill(
            "aceffect_test_remove",
            "skill_remove_gain_bond_char",
            {"in_shop": 0},
            {"bond": "alpha"},
            target_type="COMMON_CHESS",
        )
    )
    match, player = _prep_match(data, 9)
    uid = match.recruit_operator("p1", "c2")
    assert uid is not None
    inventory = match._inventory(player)
    before = len(inventory.all_chess())
    assert inventory.find(uid) is not None

    view = match.command_view("p1")
    assert view is not None and view["target_type"] == "COMMON_CHESS"
    result = match.use_command("p1", str(view["effect_id"]), {"uid": uid})
    assert result["ok"], result
    assert inventory.find(uid) is None
    assert uid not in player.operators
    assert len(inventory.all_chess()) == before
    granted = [
        piece
        for piece in inventory.all_chess()
        if "alpha" in ((data.chess.get(piece.piece_id) or {}).get("bonds") or [])
    ]
    assert granted


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_skill_remove_gain_bond_char_swaps_shop_slot() -> None:
    data = _data(
        skill=_skill(
            "aceffect_test_swap",
            "skill_remove_gain_bond_char",
            {"in_shop": 1},
            {"bond": "alpha"},
            target_type="SHOP_SLOT",
        )
    )
    match, player = _prep_match(data, 11)
    player.shop.slots = [ShopSlot("chess", "c2", 3)]
    player.shop_slots = [0]

    view = match.command_view("p1")
    assert view is not None and view["target_type"] == "SHOP_SLOT"
    result = match.use_command("p1", str(view["effect_id"]), {"slot": 0})
    assert result["ok"], result
    slot = player.shop.slots[0]
    assert slot is not None and slot.kind == "chess"
    assert "alpha" in ((data.chess.get(slot.item_id) or {}).get("bonds") or [])


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_skill_next_equip_buy_discount_applies_once() -> None:
    data = _data(
        skill=_skill(
            "aceffect_test_discount",
            "skill_next_equip_buy_discount",
            {"times": 1, "count": 1},
        )
    )
    match, player = _prep_match(data, 10)
    player.shop.slots = [ShopSlot("item", "i_test", 2)]

    view = match.command_view("p1")
    assert view is not None and view["usable"]
    result = match.use_command("p1", str(view["effect_id"]), {})
    assert result["ok"], result
    assert player.equip_discount_uses == 1
    assert player.equip_discount_amount == 1

    funds = player.funds
    purchase = match.buy_slot("p1", 0)
    assert purchase["ok"], purchase
    assert purchase["price"] == 1
    assert player.funds == funds - 1
    assert player.equip_discount_uses == 0
    assert player.equip_discount_amount == 0


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_buy_bond_char_count_grants_equip() -> None:
    data = _data(
        buffs=[
            _buff(
                "buy_bond_char_cnt_gain_equip",
                {"count": 3, "count2": 1},
                {"bond": "alpha"},
            )
        ]
    )
    match, player = _prep_match(data, 12)
    inventory = match._inventory(player)

    def items() -> int:
        return sum(1 for piece in inventory.all_items() if piece.piece_id == "i_test")

    for _ in range(2):
        player.shop.slots = [ShopSlot("chess", "c1", 0)]
        assert match.buy_slot("p1", 0)["ok"]
    assert items() == 0

    player.shop.slots = [ShopSlot("chess", "c2", 0)]
    assert match.buy_slot("p1", 0)["ok"]
    assert items() == 0

    player.shop.slots = [ShopSlot("chess", "c1", 0)]
    assert match.buy_slot("p1", 0)["ok"]
    assert items() == 1
    assert player.band_buy_counts["alpha"] == 3


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_skill_sell_char_bond_layer_sells_and_adds_tier_layers() -> None:
    data = _data(
        skill=_skill(
            "aceffect_test_sell",
            "skill_sell_char_bond_layer",
            {},
            target_type="COMMON_CHESS",
        )
    )
    match, player = _prep_match(data, 13)
    first = match.recruit_operator("p1", "c1")
    second = match.recruit_operator("p1", "c1")
    assert first is not None and second is not None
    inventory = match._inventory(player)
    assert inventory.move_to_board(first, "0,0")
    assert inventory.move_to_board(second, "0,1")

    view = match.command_view("p1")
    assert view is not None and view["usable"]
    result = match.use_command("p1", str(view["effect_id"]), {"uid": first})
    assert result["ok"], result
    assert inventory.find(first) is None
    assert first not in player.operators
    assert player.bond_layers["alpha"] == 1


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_skill_gain_all_shop_char_moves_every_chess_out_of_shop() -> None:
    data = _data(
        skill=_skill(
            "aceffect_test_gain_all",
            "skill_gain_all_shop_char",
            {},
        )
    )
    match, player = _prep_match(data, 14)
    player.shop.slots = [
        ShopSlot("chess", "c1", 2),
        ShopSlot("item", "i_test", 2),
        ShopSlot("chess", "c2", 3),
    ]
    inventory = match._inventory(player)
    before = len(inventory.all_chess())

    view = match.command_view("p1")
    assert view is not None and view["usable"]
    result = match.use_command("p1", str(view["effect_id"]), {})
    assert result["ok"], result
    assert len(inventory.all_chess()) == before + 2
    assert player.shop.slots[0] is None
    assert player.shop.slots[1] is not None
    assert player.shop.slots[2] is None
    assert {piece.piece_id for piece in inventory.all_chess()} >= {"c1", "c2"}


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_skill_refresh_shop_high_tier_guarantees_level_plus_one(monkeypatch) -> None:
    data = _data(
        skill=_skill(
            "aceffect_test_high_tier",
            "skill_refresh_shop_high_tier",
            {"count": 1, "lv_up": 1},
        )
    )
    match, player = _prep_match(data, 15)
    assert match.level_up_shop("p1")["ok"]
    assert player.shop.level == 2
    player.shop.slots = [ShopSlot("chess", "c1", 2), ShopSlot("chess", "c1", 2)]

    monkeypatch.setattr(match.economy, "roll_shop", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        match.pool,
        "roll",
        lambda *args, **kwargs: "c4" if kwargs.get("tier") == 3 else "c1",
    )

    view = match.command_view("p1")
    assert view is not None and view["usable"]
    result = match.use_command("p1", str(view["effect_id"]), {})
    assert result["ok"], result
    assert any(
        slot is not None
        and slot.kind == "chess"
        and (match.data.chess.get(slot.item_id) or {}).get("tier") == 3
        for slot in player.shop.slots
    )


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_skill_cost_reduce_on_buy_bond_only_matching_bond() -> None:
    data = _data(
        skill=_skill(
            "aceffect_test_cost_reduce",
            "skill_cost_reduce_on_buy_bond",
            {"count": 1},
            {"bond": "alpha"},
        )
    )
    match, player = _prep_match(data, 16)
    view = match.command_view("p1")
    assert view is not None and view["usable"]
    assert match.use_command("p1", str(view["effect_id"]), {})["ok"]
    record = player.command.records["aceffect_test_cost_reduce"]
    assert record.current_cost == 1

    player.funds = 50
    player.shop.slots = [ShopSlot("chess", "c2", 0)]
    assert match.buy_slot("p1", 0)["ok"]
    assert record.current_cost == 1

    player.shop.slots = [ShopSlot("chess", "c1", 0)]
    assert match.buy_slot("p1", 0)["ok"]
    assert record.current_cost == 0


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_skill_cost_grow_per_use_raises_command_cost() -> None:
    data = _data(
        skill=_skill(
            "aceffect_test_cost_grow",
            "skill_cost_grow_per_use",
            {"count": 2},
        )
    )
    match, player = _prep_match(data, 17)
    view = match.command_view("p1")
    assert view is not None and view["usable"]
    assert view["current_cost"] == 1
    assert match.use_command("p1", str(view["effect_id"]), {})["ok"]

    view = match.command_view("p1")
    assert view is not None
    assert view["current_cost"] == 3
    assert match.use_command("p1", str(view["effect_id"]), {})["ok"]
    assert player.command.records["aceffect_test_cost_grow"].current_cost == 5
