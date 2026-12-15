from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from ark_gamer.data import StrongholdData, load_stronghold_data
from ark_gamer.meta.band_hooks import BandCommandGold, BandHooks
from ark_gamer.meta.inventory import Inventory
from ark_gamer.meta.match import MatchPhase, MatchPlayer, MatchSimulator
from ark_gamer.simulator.enemy_generator import Rng

ACT3_DATA = (
    Path(__file__).resolve().parents[1]
    / ".external"
    / "Stronghold-Protocol"
    / "data"
    / "versions"
    / "act3autochess-v3_1"
)

ACT3_V3_1_1_DATA = (
    Path(__file__).resolve().parents[1]
    / ".external"
    / "Stronghold-Protocol"
    / "data"
    / "versions"
    / "act3autochess-v3_1_1"
)

CHESS = {
    "c1": {"tier": 1, "bonds": ["alpha"], "visible": True},
    "c2": {"tier": 2, "bonds": ["beta"], "visible": True},
    "c3": {"tier": 2, "bonds": ["alpha"], "visible": True},
}


def _data(buff_rows: list[tuple]) -> object:
    base = load_stronghold_data(ACT3_DATA)
    buffs: list[dict] = []
    for row in buff_rows:
        key, bb = row[0], row[1]
        buff: dict = {"key": key, "bb": bb}
        if len(row) > 2:
            buff["bbStr"] = row[2]
        buffs.append(buff)
    band = {"band_test": {"bandId": "band_test", "buffs": buffs}}
    return replace(
        base,
        bands=band,
        chess=CHESS,
        bonds={"alpha": {}, "beta": {"noStack": True}},
    )


def _hooks(buff_rows: list[tuple]) -> BandHooks:
    return BandHooks(_data(buff_rows), "band_test")


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_band_income_override_and_carry_over() -> None:
    hooks = _hooks(
        [
            ("give_coin_in_round", {"round": 3, "coin": 15}),
            ("coin_carry_over", {"capital": 10, "interest": 2, "max": 5}),
        ]
    )
    assert hooks.income(round_number=3, base_income=5, funds=0).income == 15
    assert hooks.income(round_number=2, base_income=5, funds=30).income == 10
    assert hooks.income(round_number=2, base_income=5, funds=9).income == 5
    assert "give_coin_in_round" in hooks.income(round_number=3, base_income=5, funds=0).applied


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_band_round_and_prep_grants() -> None:
    hooks = _hooks(
        [
            ("gain_bond_char_per_round", {"round": 2, "preround": 3, "bond": "alpha"}),
            ("preparation_start_gain_chess_from_round", {"round": 3, "chess": "c1"}),
            ("preparation_start_gain_chess_every_n_round", {"round": 2, "chess": "c2"}),
        ]
    )
    assert hooks.round_start_grants(2, shop_level=4)[0].bond == "alpha"
    assert hooks.round_start_grants(2, shop_level=4)[0].max_tier == 4
    assert hooks.round_start_grants(3, shop_level=4) == []
    assert hooks.round_start_grants(5, shop_level=4)[0].bond == "alpha"
    prep = hooks.prep_start_grants(3)
    assert [grant.chess_id for grant in prep] == ["c1"]
    assert [grant.chess_id for grant in hooks.prep_start_grants(4)] == ["c2"]
    assert hooks.prep_start_grants(5) == []


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_band_refresh_buy_and_price_hooks() -> None:
    hooks = _hooks(
        [
            (
                "refresh_shop_count_gain_coin_bond_char_chess",
                {"refresh_count": 2, "bond": "alpha", "max_count": 1},
            ),
            (
                "round_start_gain_coin_by_bond_char_chess_buy",
                {"count": 2, "max_count": 3, "bond": "alpha"},
            ),
            ("first_buy_in_round_char_price_change", {"price": 1, "bond": "alpha"}),
        ]
    )
    assert hooks.refresh_grants(refreshes_this_round=2, shop_level=3, used_this_round=0)
    assert hooks.refresh_grants(refreshes_this_round=3, shop_level=3, used_this_round=0) == []
    assert hooks.refresh_grants(refreshes_this_round=2, shop_level=3, used_this_round=1) == []
    assert hooks.buy_pending_funds("c1", used_this_round=0) == 2
    assert hooks.buy_pending_funds("c1", used_this_round=2) == 1
    assert hooks.buy_pending_funds("c2", used_this_round=0) == 0
    assert hooks.buy_price("c1", 3) == 1
    assert hooks.buy_price("c2", 3) is None


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_band_layer_grants() -> None:
    hooks = _hooks(
        [
            (
                "round_start_bond_check_gain_layer",
                {"round": 8, "factioncount": 1, "count1": 36, "count2": 12},
            ),
            ("prep_finish_char_bond_add_layer", {"layer": 2}),
        ]
    )
    grants = hooks.round_start_layers(8, active_bonds={"alpha": True})
    assert [(grant.bond_id, grant.layers) for grant in grants] == [("alpha", 36)]
    grants = hooks.round_start_layers(8, active_bonds={"alpha": True, "beta": True})
    assert [(grant.bond_id, grant.layers) for grant in grants] == [("alpha", 12)]

    data = _data([("prep_finish_char_bond_add_layer", {"layer": 2})])
    inventory = Inventory(data)  # type: ignore[arg-type]
    first = inventory.add_chess("c1")
    second = inventory.add_chess("c2")
    assert first is not None and second is not None
    assert inventory.move_to_board(first.uid, "0,0")
    assert inventory.move_to_board(second.uid, "0,1")
    prep = BandHooks(data, "band_test").prep_end_layers(inventory, Rng(1))  # type: ignore[arg-type]
    assert [(grant.bond_id, grant.layers) for grant in prep] == [("alpha", 2), ("beta", 2)]


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_match_applies_band_income_and_refresh_grant() -> None:
    data = _data(
        [
            ("give_coin_in_round", {"round": 2, "coin": 9}),
            ("refresh_shop_count_gain_coin_bond_char_chess", {"refresh_count": 1, "bond": "alpha"}),
        ]
    )
    match = MatchSimulator(data, seed=1, players=[MatchPlayer("p1")])  # type: ignore[arg-type]
    player = match.player("p1")
    player.band_id = "band_test"
    match.start_round(2)
    assert player.funds == 9
    player.funds = 50
    assert match.refresh_shop("p1")["ok"]
    assert player.inventory is not None
    assert player.inventory.hand_count == 1


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_band_prep_pool_item_refresh_coin_and_discount() -> None:
    from ark_gamer.data.band_keys import SUPPORTED_BAND_BUFF_KEYS

    hooks = _hooks(
        [
            (
                "prep_start_gain_chess_from_pool_in_round",
                {"round": 3, "count": 1},
                {"type": "char", "pool": "pool_chess_shop_2_reward"},
            ),
            ("prep_start_random_equip_in_round", {"round": 4}),
            ("n_round_refresh_cnt_gain_coin", {"round": 2, "refresh_count": 1, "coin": 1}),
            ("gain_bond_cnt_shop_up_discount", {"count": 3, "value": 3}, {"bond": "alpha"}),
        ]
    )
    prep = hooks.prep_start_grants(3)
    assert [(grant.kind, grant.pool) for grant in prep] == [
        ("chess_pool", "pool_chess_shop_2_reward")
    ]
    assert [grant.kind for grant in hooks.prep_start_grants(4)] == ["item"]
    assert hooks.prep_start_grants(5) == []

    assert hooks.refresh_coin(3, refreshes_this_round=1) == 0
    assert hooks.refresh_coin(4, refreshes_this_round=1) == 1
    assert hooks.refresh_coin(4, refreshes_this_round=2) == 0

    assert hooks.shop_up_discount("c1") == (3, 3)
    assert hooks.shop_up_discount("c2") == (0, 0)
    assert {
        "prep_start_gain_chess_from_pool_in_round",
        "prep_start_random_equip_in_round",
        "n_round_refresh_cnt_gain_coin",
        "gain_bond_cnt_shop_up_discount",
        "skill_gain_bond_char",
    } <= SUPPORTED_BAND_BUFF_KEYS


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_match_applies_prep_item_refresh_coin_and_upgrade_discount() -> None:
    data = _data(
        [
            ("prep_start_random_equip_in_round", {"round": 1}),
            ("n_round_refresh_cnt_gain_coin", {"round": 3, "refresh_count": 1, "coin": 1}),
            ("gain_bond_cnt_shop_up_discount", {"count": 2, "value": 3}, {"bond": "alpha"}),
        ]
    )
    match = MatchSimulator(data, seed=2, players=[MatchPlayer("p1")])  # type: ignore[arg-type]
    player = match.player("p1")
    player.band_id = "band_test"
    player.shop.level = 1
    player.shop.upgrade_price = 10
    match.round = 1
    match.phase = MatchPhase.PREP
    match.enter_prep()
    assert player.inventory is not None
    assert player.inventory.equipment_count + player.inventory.hand_count >= 1

    assert match.add_chess("p1", "c1")
    assert player.shop.upgrade_price == 10
    assert match.add_chess("p1", "c1")
    assert player.shop.upgrade_price == 7

    player.funds = 10
    match.round = 3
    price = match.economy.refresh_price
    result = match.refresh_shop("p1")
    assert result["ok"]
    assert player.funds == 10 - int(result["price"]) + 1
    assert price >= 0


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_band_skill_gain_bond_char_grants_on_use() -> None:
    data = load_stronghold_data(ACT3_DATA)
    match = MatchSimulator(data, seed=3, players=[MatchPlayer("p1")])
    match.start()
    match.confirm_info("p1")
    assert match.pick_band("p1", "band_kazimier")
    match.finish_band_draft()
    match.enter_prep()
    player = match.player("p1")
    player.funds = 999
    view = match.command_view("p1")
    assert view is not None
    effect_id = str(view["effect_id"])
    inventory = match._inventory(player)
    before = len(inventory.all_chess())
    result = match.use_command("p1", effect_id, {})
    assert result["ok"], result
    granted = [
        piece
        for piece in inventory.all_chess()
        if "kazimierzShip" in (data.chess.get(piece.piece_id) or {}).get("bonds", [])
    ]
    assert granted
    assert len(inventory.all_chess()) > before


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_band_prep_start_grants_split_equip_and_chess() -> None:
    hooks = _hooks(
        [
            (
                "preparation_start_gain_chess_from_round",
                {"round": 4, "count": 1},
                {"type": "equip", "chess": "chess_item_4_01_e_a"},
            ),
            (
                "preparation_start_gain_chess_from_round",
                {"round": 5, "count": 1},
                {"type": "char", "chess": "c1"},
            ),
            (
                "preparation_start_gain_chess_every_n_round",
                {"round": 3, "count": 1},
                {"type": "equip", "chess": "chess_item_5_02_e_a"},
            ),
        ]
    )
    assert [(grant.kind, grant.chess_id) for grant in hooks.prep_start_grants(4)] == [("item", "")]
    assert [(grant.kind, grant.chess_id) for grant in hooks.prep_start_grants(5)] == [
        ("chess", "c1")
    ]
    # Every third round grants the equipment row, not a fake chess id.
    assert [(grant.kind, grant.chess_id) for grant in hooks.prep_start_grants(6)] == [("item", "")]


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_match_prep_equip_grant_adds_item_not_chess() -> None:
    data = _data(
        [
            (
                "preparation_start_gain_chess_from_round",
                {"round": 1, "count": 1},
                {"type": "equip", "chess": "chess_item_4_01_e_a"},
            )
        ]
    )
    match = MatchSimulator(data, seed=21, players=[MatchPlayer("p1")])  # type: ignore[arg-type]
    player = match.player("p1")
    player.band_id = "band_test"
    match.round = 1
    match.phase = MatchPhase.PREP
    match.enter_prep()
    inventory = match._inventory(player)
    assert inventory.equipment_count + inventory.hand_count >= 1
    assert inventory.all_chess() == []
    assert all(piece.piece_id in data.items for piece in inventory.all_items())


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_match_round_equip_grant_keeps_fixed_item_and_count() -> None:
    data = _data(
        [
            (
                "preparation_start_gain_chess_from_round",
                {"round": 1, "count": 2},
                {"type": "equip", "chess": "item_fixed"},
            )
        ]
    )
    data = replace(data, items={"item_fixed": {"tier": 1, "price": 1}})
    match = MatchSimulator(data, seed=22, players=[MatchPlayer("p1")])  # type: ignore[arg-type]
    player = match.player("p1")
    player.band_id = "band_test"
    match.round = 1
    match.phase = MatchPhase.PREP
    match.enter_prep()
    inventory = match._inventory(player)
    assert [piece.piece_id for piece in inventory.all_items()] == ["item_fixed", "item_fixed"]


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_wp09_kit_buff_families_stay_unsupported() -> None:
    hooks = _hooks(
        [
            ("env_gbuff_new_with_verify", {"atk_per_cnt": 0.1, "max_hp_per_cnt": 0.1}),
            ("skill_mark_pos_grow_use_cnt", {"use_count": 0, "add_count": 0}),
            (
                "round_start_all_player_change_enemy_2",
                {"round": 5, "minweight": 0.6, "maxweight": 0.99},
            ),
        ]
    )
    assert hooks.supported_keys == ()
    assert set(hooks.unsupported_keys) == {
        "env_gbuff_new_with_verify",
        "skill_mark_pos_grow_use_cnt",
        "round_start_all_player_change_enemy_2",
    }


@pytest.mark.skipif(not ACT3_V3_1_1_DATA.exists(), reason="Stronghold V3_1_1 data is not installed")
def test_v3_1_1_band_lmlee_round_gates_coin_income() -> None:
    data = load_stronghold_data(ACT3_V3_1_1_DATA)
    hooks = BandHooks(data, "band_lmlee")

    # 得闲饮茶: rounds 1 and 2 bank the income (coin 0), round 3 pays 15.
    assert hooks.income(round_number=1, base_income=5, funds=0).income == 0
    assert hooks.income(round_number=2, base_income=5, funds=0).income == 0
    income = hooks.income(round_number=3, base_income=5, funds=0)
    assert income.income == 15
    assert income.applied == ("give_coin_in_round",)
    assert hooks.income(round_number=4, base_income=5, funds=0).income == 5

    # The same round gates the tier-2/tier-4 pool grants.
    grants = hooks.prep_start_grants(3)
    assert [(grant.kind, grant.pool) for grant in grants] == [
        ("chess_pool", "pool_chess_shop_2_reward"),
        ("chess_pool", "pool_chess_shop_4_reward"),
    ]
    assert hooks.prep_start_grants(2) == []


@pytest.mark.skipif(not ACT3_V3_1_1_DATA.exists(), reason="Stronghold V3_1_1 data is not installed")
def test_v3_1_1_round_gates_jesica_smith_and_fang_grants() -> None:
    data = load_stronghold_data(ACT3_V3_1_1_DATA)

    jesica = BandHooks(data, "band_jesica")
    assert jesica.prep_start_grants(3) == []
    assert [grant.kind for grant in jesica.prep_start_grants(4)] == ["item"]
    assert [grant.kind for grant in jesica.prep_start_grants(7)] == ["item"]
    assert jesica.prep_start_grants(5) == []

    fang = BandHooks(data, "band_fang")
    assert [grant.kind for grant in fang.prep_start_grants(8)] == ["item"]
    assert fang.prep_start_grants(9) == []
    assert [grant.kind for grant in fang.prep_start_grants(14)] == ["item"]

    smith = BandHooks(data, "band_smith")
    assert [grant.kind for grant in smith.prep_start_grants(3)] == ["item"]
    assert [grant.kind for grant in smith.prep_start_grants(6)] == ["item"]
    assert smith.prep_start_grants(2) == []
    assert smith.prep_start_grants(7) == []


@pytest.mark.skipif(not ACT3_V3_1_1_DATA.exists(), reason="Stronghold V3_1_1 data is not installed")
def test_v3_1_1_band_siracusa_round_period_pays_refresh_coin() -> None:
    data = load_stronghold_data(ACT3_V3_1_1_DATA)
    hooks = BandHooks(data, "band_siracusa")

    # round=1 is the every-N period: the first refresh of any round pays 1 coin.
    assert hooks.refresh_coin(1, refreshes_this_round=1) == 1
    assert hooks.refresh_coin(2, refreshes_this_round=1) == 1
    assert hooks.refresh_coin(2, refreshes_this_round=2) == 0


@pytest.mark.skipif(not ACT3_V3_1_1_DATA.exists(), reason="Stronghold V3_1_1 data is not installed")
def test_v3_1_1_band_fund_mingold_maxgold_drive_gold_and_cooldown() -> None:
    data = load_stronghold_data(ACT3_V3_1_1_DATA)
    hooks = BandHooks(data, "band_fund")
    assert hooks.command_gold_range() == (1, 6)

    rng = Rng(20261211)
    rolls = [hooks.command_gold(rng) for _ in range(200)]
    assert all(roll is not None for roll in rolls)
    paid = [roll for roll in rolls if roll is not None]
    assert {roll.gold for roll in paid} == set(range(1, 7))
    assert all(roll.cooldown == roll.gold for roll in paid)

    # A fixed interval proves the cooldown follows the rolled funds, not maxgold.
    fixed = replace(
        data,
        bands={
            "band_fund": {
                "bandId": "band_fund",
                "buffs": [
                    {
                        "key": "skill_gain_gold_cd_by_gold",
                        "bb": {"mingold": 4, "maxgold": 4},
                    }
                ],
            }
        },
    )
    assert BandHooks(fixed, "band_fund").command_gold(Rng(1)) == BandCommandGold(gold=4, cooldown=4)

    # Bands without the command row never pay from this pair.
    lmlee = BandHooks(data, "band_lmlee")
    assert lmlee.command_gold_range() is None
    assert lmlee.command_gold(Rng(1)) is None


def _fund_match(seed: int = 7) -> tuple[StrongholdData, MatchSimulator, MatchPlayer]:
    data = load_stronghold_data(ACT3_V3_1_1_DATA)
    match = MatchSimulator(data, seed=seed, players=[MatchPlayer("p1")])
    match.start()
    assert match.confirm_info("p1")
    assert match.pick_band("p1", "band_fund")
    match.finish_band_draft()
    match.enter_prep()
    player = match.player("p1")
    player.funds = 10
    return data, match, player


def _expected_fund_roll(data: StrongholdData, match: MatchSimulator) -> BandCommandGold:
    hooks = BandHooks(data, "band_fund")
    roll = hooks.command_gold(Rng(match._shop_rng.state()))
    assert roll is not None
    return roll


@pytest.mark.skipif(not ACT3_V3_1_1_DATA.exists(), reason="Stronghold V3_1_1 data is not installed")
def test_v3_1_1_band_fund_command_pays_once_and_sets_gold_cooldown() -> None:
    data, match, player = _fund_match()
    hooks = BandHooks(data, "band_fund")
    assert hooks.supported_keys == ("skill_gain_gold_cd_by_gold",)
    assert hooks.unsupported_keys == ()
    assert hooks.command_gold_range() == (1, 6)

    expected = _expected_fund_roll(data, match)
    assert 1 <= expected.gold <= 6
    view = match.command_view("p1")
    assert view is not None
    assert view["effect_id"] == "aceffect_band_80"
    assert view["usable"]
    assert view["current_cost"] == 0

    before = player.funds
    result = match.use_command("p1", "aceffect_band_80", {})
    assert result["ok"], result
    assert result["cost"] == 0
    # Exactly one payout: the rolled funds, with no duplicate cost bookkeeping.
    assert player.funds == before + expected.gold

    record = player.command.records["aceffect_band_80"]
    assert record.ready_round == match.round + expected.gold
    after = match.command_view("p1")
    assert after is not None
    assert after["cooldown"] == expected.gold
    assert after["reason"] == "cooldown"
    assert not after["usable"]

    # The round gate opens exactly when the rolled-fund cooldown reaches zero.
    match.round = record.ready_round - 1
    still = match.command_view("p1")
    assert still is not None and still["reason"] == "cooldown"
    assert still["cooldown"] == 1
    match.round = record.ready_round
    ready = match.command_view("p1")
    assert ready is not None
    assert ready["cooldown"] == 0
    assert ready["usable"]


@pytest.mark.skipif(not ACT3_V3_1_1_DATA.exists(), reason="Stronghold V3_1_1 data is not installed")
def test_v3_1_1_band_fund_command_rolls_every_value_between_one_and_six() -> None:
    data, match, player = _fund_match(seed=13)
    record = player.command.records["aceffect_band_80"]
    paid: list[int] = []
    for _ in range(60):
        record.ready_round = 0
        expected = _expected_fund_roll(data, match)
        before = player.funds
        result = match.use_command("p1", "aceffect_band_80", {})
        assert result["ok"], result
        assert player.funds == before + expected.gold
        assert record.ready_round == match.round + expected.gold
        paid.append(expected.gold)
    assert set(paid) == set(range(1, 7))
