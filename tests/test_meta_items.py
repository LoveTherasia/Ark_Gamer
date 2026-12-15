from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.data.item_keys import SUPPORTED_ITEM_BUFF_KEYS
from ark_gamer.meta.economy import ShopSlot
from ark_gamer.meta.items import EquipmentSystem, capped_layers, layer_caps
from ark_gamer.meta.match import MatchPhase, MatchPlayer, MatchSimulator

ACT3_DATA = (
    Path(__file__).resolve().parents[1]
    / ".external"
    / "Stronghold-Protocol"
    / "data"
    / "versions"
    / "act3autochess-v3_1"
)
ACT3_DATA_V3_1_1 = ACT3_DATA.parent / "act3autochess-v3_1_1"

CHESS = {
    "c1": {"tier": 1, "bonds": ["alpha"], "visible": True},
    "c2": {"tier": 2, "bonds": ["beta"], "visible": True},
    "c3": {"tier": 2, "bonds": ["alpha"], "visible": True},
    "c4": {"tier": 1, "bonds": ["beta"], "visible": True},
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
    "i_grow": {
        "kind": "consume_on_equip",
        "tier": 1,
        "buffs": [{"key": "equip_destory_gain_coin", "bb": {"value": 0, "n": 1, "delta": 1}}],
    },
    "i_main": {
        "kind": "consume_on_equip",
        "tier": 1,
        "buffs": [{"key": "equip_use_main_bond", "bb": {}}],
    },
    "i_reward": {
        "kind": "consume_on_equip",
        "tier": 1,
        "buffs": [{"key": "use_equip_reward_same_tier", "bb": {}}],
    },
    "i_deploy": {
        "kind": "consume_on_equip",
        "tier": 1,
        "buffs": [{"key": "equip_use_deploy", "bb": {"count": 9}}],
    },
    "i_special_first": {
        "kind": "consume_on_equip",
        "tier": 4,
        "buffs": [
            {
                "key": "use_equip_spe_goods_first_bond",
                "bb": {"option_count": 3, "select_count": 1},
            }
        ],
    },
    "i_special_equip": {
        "kind": "consume_on_equip",
        "tier": 4,
        "buffs": [
            {
                "key": "use_equip_spe_goods_equip",
                "bb": {"option_count": 3, "select_count": 1},
            }
        ],
    },
    "i_tier_gift": {
        "kind": "consume_on_equip",
        "tier": 5,
        "buffs": [
            {
                "key": "equip_tier_recr_gift",
                "bb": {"refresh_cnt": 2, "choice_cnt": 1},
            }
        ],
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
        "equip_destory_gain_coin",
        "equip_use_deploy",
        "equip_use_main_bond",
        "gain_coin_when_round_start",
        "prep_end_act_bond",
        "use_equip_reward_same_tier",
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


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_gain_coin_item_grows_while_held() -> None:
    match = _match(5)
    player = match.player("p1")
    operator = match.recruit_operator("p1", "c1")
    assert operator is not None

    item = _give(match, "i_grow")
    match.start_round(1)
    assert player.item_growth[item.uid] == 1
    match.start_round(2)
    assert player.item_growth[item.uid] == 2

    before = player.funds
    result = match.equip_item("p1", item.uid, operator)
    assert result["ok"] and result["consumed"]
    assert player.funds == before + 2
    assert item.uid not in player.item_growth


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_main_bond_item_refreshes_shop_with_first_bond() -> None:
    match = _match(6)
    player = match.player("p1")
    operator = match.recruit_operator("p1", "c1")
    assert operator is not None
    player.shop.slots = [ShopSlot("chess", "c2", 3) for _ in range(3)]

    item = _give(match, "i_main")
    result = match.equip_item("p1", item.uid, operator)
    assert result["ok"] and result["consumed"]
    bond_slots = [
        slot
        for slot in player.shop.slots
        if slot is not None
        and slot.kind == "chess"
        and "alpha" in ((match.data.chess.get(slot.item_id) or {}).get("bonds") or [])
    ]
    assert bond_slots


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_reward_same_tier_item_duplicates_when_two_copies_owned() -> None:
    match = _match(7)
    player = match.player("p1")
    first = match.recruit_operator("p1", "c1")
    second = match.recruit_operator("p1", "c1")
    assert first is not None and second is not None
    inventory = match._inventory(player)
    before = sum(1 for piece in inventory.all_chess() if piece.piece_id == "c1")

    item = _give(match, "i_reward")
    result = match.equip_item("p1", item.uid, first)
    assert result["ok"] and result["consumed"]
    after = sum(1 for piece in inventory.all_chess() if piece.piece_id == "c1")
    assert after == before + 1


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_reward_same_tier_item_rolls_tier_when_single_copy(monkeypatch) -> None:
    match = _match(8)
    player = match.player("p1")
    operator = match.recruit_operator("p1", "c1")
    assert operator is not None
    inventory = match._inventory(player)
    monkeypatch.setattr(match.pool, "roll", lambda *args, **kwargs: "c4")

    item = _give(match, "i_reward")
    result = match.equip_item("p1", item.uid, operator)
    assert result["ok"] and result["consumed"]
    assert any(piece.piece_id == "c4" for piece in inventory.all_chess())


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_use_equip_deploy_raises_board_size() -> None:
    match = _match(9)
    player = match.player("p1")
    operator = match.recruit_operator("p1", "c1")
    assert operator is not None
    inventory = match._inventory(player)
    assert inventory.board_size == 8

    item = _give(match, "i_deploy")
    result = match.equip_item("p1", item.uid, operator)
    assert result["ok"] and result["consumed"]
    assert inventory.board_size == 9


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_special_first_bond_item_grants_first_bond_chess() -> None:
    match = _match(10)
    player = match.player("p1")
    operator = match.recruit_operator("p1", "c1")
    assert operator is not None
    inventory = match._inventory(player)
    before = len(inventory.all_chess())

    item = _give(match, "i_special_first")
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
def test_special_equip_item_grants_shop_tier_equipment(monkeypatch) -> None:
    match = _match(11)
    player = match.player("p1")
    operator = match.recruit_operator("p1", "c1")
    assert operator is not None
    inventory = match._inventory(player)
    monkeypatch.setattr(match._shop_rng, "pick", lambda values: "i_coin")

    item = _give(match, "i_special_equip")
    result = match.equip_item("p1", item.uid, operator)
    assert result["ok"] and result["consumed"]
    assert any(piece.piece_id == "i_coin" for piece in inventory.all_items())


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_tier_recruit_gift_destroys_target_and_grants_same_tier(monkeypatch) -> None:
    match = _match(12)
    player = match.player("p1")
    player.shop.level = 2
    operator = match.recruit_operator("p1", "c3")
    assert operator is not None
    inventory = match._inventory(player)
    monkeypatch.setattr(match.pool, "roll", lambda *args, **kwargs: "c3")

    item = _give(match, "i_tier_gift")
    result = match.equip_item("p1", item.uid, operator)
    assert result["ok"] and result["consumed"]
    assert inventory.find(operator) is None
    assert any(piece.piece_id == "c3" for piece in inventory.all_chess())


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_act3_special_shop_items_match_executed_keys() -> None:
    data = load_stronghold_data(ACT3_DATA)
    first_bond = data.items["chess_item_4_01_e_a"]["buffs"][0]
    assert first_bond["key"] == "use_equip_spe_goods_first_bond"
    assert first_bond["bb"] == {"option_count": 3, "select_count": 1}

    equip = data.items["chess_item_4_15_e_a"]["buffs"][0]
    assert equip["key"] == "use_equip_spe_goods_equip"
    assert equip["bb"] == {"option_count": 3, "select_count": 1}

    tier_gift = data.items["chess_item_5_02_e_a"]["buffs"][0]
    assert tier_gift["key"] == "equip_tier_recr_gift"
    assert tier_gift["bb"] == {"refresh_cnt": 2, "choice_cnt": 1}


@pytest.mark.skipif(not ACT3_DATA_V3_1_1.exists(), reason="Stronghold data is not installed")
def test_equipment_layer_caps_read_v3_1_1_items() -> None:
    data = load_stronghold_data(ACT3_DATA_V3_1_1)
    equipment = EquipmentSystem(data)

    # 灵巧涡轮手套: 部署后每秒 +2/+3 攻速，最多 20 层，受击清空。
    assert equipment.layer_caps("chess_item_2_10_e_a") == {"atk_speed_layer_max": 20}
    assert equipment.layer_caps("chess_item_2_10_e_b") == {"atk_speed_layer_max": 20}
    # 佣兵名牌: 每个激活盟约 +6%/+12% 攻防，最多计 8 个盟约。
    assert equipment.layer_caps("chess_item_5_08_e_a") == {"max_layer": 8}
    assert equipment.layer_caps("chess_item_5_08_e_b") == {"max_layer": 8}
    # 不叠层的普通装备不声明层数上限。
    assert equipment.layer_caps("chess_item_1_01_e_a") == {}


@pytest.mark.skipif(not ACT3_DATA_V3_1_1.exists(), reason="Stronghold data is not installed")
def test_equipment_layer_caps_clamp_real_v3_1_1_stacks() -> None:
    data = load_stronghold_data(ACT3_DATA_V3_1_1)
    equipment = EquipmentSystem(data)

    glove = data.items["chess_item_2_10_e_a"]["buffs"][0]["bb"]
    assert glove["attack_speed"] == 2
    assert [
        equipment.stack_layers("chess_item_2_10_e_a", "atk_speed_layer_max", layers)
        for layers in (0, 1, 19, 20, 21, 60)
    ] == [0, 1, 19, 20, 20, 20]
    # 20 层封顶后攻速加成为 +40；金色每层 +3，封顶 +60。
    assert equipment.stack_layers("chess_item_2_10_e_a", "atk_speed_layer_max", 60) * 2 == 40
    golden_glove = data.items["chess_item_2_10_e_b"]["buffs"][0]["bb"]
    assert golden_glove["attack_speed"] == 3
    assert equipment.stack_layers("chess_item_2_10_e_b", "atk_speed_layer_max", 60) * 3 == 60

    tag = data.items["chess_item_5_08_e_a"]["buffs"][0]["bb"]
    assert (tag["atk"], tag["hp"]) == (0.06, 0.06)
    layers = equipment.stack_layers("chess_item_5_08_e_a", "max_layer", 12)
    assert layers == 8
    # 12 种激活盟约只按 8 层结算：+48% 攻击力/生命上限。
    assert tag["atk"] * layers == pytest.approx(0.48)
    golden_tag = data.items["chess_item_5_08_e_b"]["buffs"][0]["bb"]
    assert (golden_tag["atk"], golden_tag["hp"]) == (0.12, 0.12)
    assert golden_tag["atk"] * equipment.stack_layers(
        "chess_item_5_08_e_b", "max_layer", 12
    ) == pytest.approx(0.96)


@pytest.mark.skipif(not ACT3_DATA_V3_1_1.exists(), reason="Stronghold data is not installed")
def test_max_layer_caps_garrison_refresh_layers() -> None:
    data = load_stronghold_data(ACT3_DATA_V3_1_1)
    # 休整期结束时: 本回合每次刷新 +multiplier 层，每回合至多 max_layer 层。
    expected = {
        "garrison_91_a": (2, 8),
        "garrison_91_b": (4, 16),
        "garrison_236_a": (1, 4),
        "garrison_236_b": (2, 8),
    }
    for garrison_id, (multiplier, cap) in expected.items():
        raw = data.garrisons[garrison_id]
        assert raw["bb"]["multiplier"] == multiplier
        assert layer_caps(raw) == {"max_layer": cap}
        # 本回合刷新 5 次：5 × multiplier 层，封顶到 max_layer。
        assert capped_layers(5 * multiplier, layer_caps(raw)["max_layer"]) == min(
            5 * multiplier, cap
        )


@pytest.mark.skipif(not ACT3_DATA_V3_1_1.exists(), reason="Stronghold data is not installed")
def test_layer_cap_items_equip_as_passive_equipment() -> None:
    match = MatchSimulator(
        load_stronghold_data(ACT3_DATA_V3_1_1),
        seed=13,
        players=[MatchPlayer("p1")],
    )
    player = match.player("p1")
    operator = match.recruit_operator("p1", "chess_char_1_01_a")
    assert operator is not None

    glove = _give(match, "chess_item_2_10_e_a")
    result = match.equip_item("p1", glove.uid, operator)
    assert result["ok"] and not result["consumed"]
    piece = match._inventory(player).find(operator)
    assert piece is not None and "chess_item_2_10_e_a" in piece.items
    assert match.items.layer_caps("chess_item_2_10_e_a") == {"atk_speed_layer_max": 20}


@pytest.mark.skipif(not ACT3_DATA_V3_1_1.exists(), reason="Stronghold data is not installed")
def test_stacking_items_produce_runtime_buffs_and_reset_on_damage() -> None:
    data = load_stronghold_data(ACT3_DATA_V3_1_1)
    equipment = EquipmentSystem(data)

    # One layer per second, then the official 20-layer cap.
    assert equipment.runtime_buffs("chess_item_2_10_e_a", elapsed_seconds=3.9)["attack_speed"] == 6
    assert equipment.runtime_buffs("chess_item_2_10_e_a", elapsed_seconds=60)["attack_speed"] == 40
    assert equipment.runtime_buffs("chess_item_2_10_e_b", elapsed_seconds=60)["attack_speed"] == 60
    assert (
        equipment.runtime_buffs("chess_item_2_10_e_a", elapsed_seconds=10, took_damage=True)[
            "attack_speed"
        ]
        == 0
    )

    # The tag scales from active bonds, not from an unbounded raw count.
    buffs = equipment.runtime_buffs("chess_item_5_08_e_a", active_bonds=12)
    assert buffs["atk"] == pytest.approx(0.48)
    assert buffs["hp"] == pytest.approx(0.48)
    golden = equipment.runtime_buffs("chess_item_5_08_e_b", active_bonds=12)
    assert golden["atk"] == pytest.approx(0.96)
    assert golden["hp"] == pytest.approx(0.96)


@pytest.mark.skipif(not ACT3_DATA_V3_1_1.exists(), reason="Stronghold data is not installed")
def test_garrison_refresh_layers_apply_multiplier_and_cap() -> None:
    data = load_stronghold_data(ACT3_DATA_V3_1_1)
    equipment = EquipmentSystem(data)

    assert equipment.garrison_refresh_layers("garrison_91_a", 5) == 8
    assert equipment.garrison_refresh_layers("garrison_91_b", 5) == 16
    assert equipment.garrison_refresh_layers("garrison_236_a", 5) == 4
    assert equipment.garrison_refresh_layers("garrison_236_b", 5) == 8
    assert equipment.garrison_refresh_layers("missing", 5) == 0
