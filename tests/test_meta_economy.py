from __future__ import annotations

from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.meta import MatchPhase, MatchPlayer, MatchSimulator
from ark_gamer.meta.bonds import BondSystem
from ark_gamer.meta.inventory import Inventory
from ark_gamer.meta.loadout import Roster
from ark_gamer.meta.rooms import RoomManager

ACT3_DATA = (
    Path(__file__).resolve().parents[1]
    / ".external"
    / "Stronghold-Protocol"
    / "data"
    / "versions"
    / "act3autochess-v3_1"
)


def _match(seed: int = 1) -> MatchSimulator:
    data = load_stronghold_data(ACT3_DATA)
    match = MatchSimulator(data, seed=seed, players=[MatchPlayer("p1")])
    match.start()
    match.confirm_info("p1")
    match.finish_band_draft()
    match.after_battle_check()
    return match


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_round_start_income_shop_and_buy() -> None:
    match = _match(1)
    player = match.player("p1")
    assert player.funds == 4
    player.pending_funds = 3
    match.start_round(2)
    assert player.funds == 4 + 3 + 5
    assert len(player.shop.slots) == 4
    assert sum(1 for slot in player.shop.slots if slot and slot.kind == "chess") == 3
    chess_slot = next(
        index
        for index, slot in enumerate(player.shop.slots)
        if slot is not None and slot.kind == "chess"
    )
    before = player.funds
    result = match.buy_slot("p1", chess_slot)
    assert result["ok"], result
    assert player.funds == before - result["price"]
    assert player.inventory is not None
    assert player.inventory.hand_count == 1
    assert player.shop.slots[chess_slot].sold  # type: ignore[union-attr]


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_refresh_freeze_level_and_sell() -> None:
    match = _match(2)
    player = match.player("p1")
    player.funds = 50
    free = match.refresh_shop("p1")
    assert free["ok"] and free["free"] is False
    assert match.freeze_shop("p1") is True
    assert player.shop.frozen
    level = match.level_up_shop("p1")
    assert level["ok"] and player.shop.level == 2
    chess_slot = next(
        index
        for index, slot in enumerate(player.shop.slots)
        if slot is not None and slot.kind == "chess"
    )
    bought = match.buy_slot("p1", chess_slot)
    assert bought["ok"]
    uid = bought["piece"].uid
    before = player.funds
    sold = match.sell_piece("p1", uid)
    assert sold["ok"] and player.funds == before + sold["gain"]


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_three_chess_merge_and_two_item_merge() -> None:
    data = load_stronghold_data(ACT3_DATA)
    match = MatchSimulator(data, seed=3, players=[MatchPlayer("p1")])
    chess_id = next(
        str(chess_id)
        for chess_id, raw in data.chess.items()
        if isinstance(raw, dict)
        and raw.get("visible")
        and not raw.get("isGolden")
        and raw.get("upgradeChessId")
    )
    assert match.add_chess("p1", chess_id)
    assert match.add_chess("p1", chess_id)
    assert match.add_chess("p1", chess_id)
    inventory = match.player("p1").inventory
    assert inventory is not None
    assert any(piece.golden for piece in inventory.all_chess())
    item_id = next(
        str(item_id)
        for item_id, raw in data.items.items()
        if isinstance(raw, dict)
        and raw.get("mergeable")
        and not raw.get("isGolden")
        and raw.get("upgradeChessId")
    )
    assert match.add_item("p1", item_id)
    assert match.add_item("p1", item_id)
    assert any(piece.piece_id.endswith("_b") for piece in inventory.all_items())


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_consume_on_equip_and_roster_selection() -> None:
    data = load_stronghold_data(ACT3_DATA)
    match = MatchSimulator(data, seed=4, players=[MatchPlayer("p1")])
    player = match.player("p1")
    chess_id = next(
        str(chess_id)
        for chess_id, raw in data.chess.items()
        if isinstance(raw, dict) and raw.get("visible") and raw.get("skills")
    )
    uid = match.recruit_operator("p1", chess_id)
    assert uid is not None
    raw = data.chess[chess_id]
    assert match.select_skill("p1", uid, str(raw["skills"][0]["skillId"]))
    assert match.add_item("p1", "chess_item_1_03_e_a")
    item = next(
        piece
        for piece in player.inventory.all_items()  # type: ignore[union-attr]
        if piece.piece_id == "chess_item_1_03_e_a"
    )
    before = player.funds
    result = match.equip_item("p1", item.uid, uid)
    assert result["ok"] and result["consumed"]
    assert player.funds > before
    assert not player.inventory.find(item.uid)  # type: ignore[union-attr]


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_bond_counts_and_bans() -> None:
    data = load_stronghold_data(ACT3_DATA)
    bond_id, members = next(
        (bond_id, members)
        for bond_id, raw in data.bonds.items()
        if isinstance(raw, dict)
        for members in [
            [
                chess_id
                for chess_id, chess in data.chess.items()
                if isinstance(chess, dict)
                and chess.get("visible")
                and not chess.get("isGolden")
                and bond_id in (chess.get("bonds") or [])
            ]
        ]
        if len(members) >= 2
    )
    inventory = Inventory(data)
    for chess_id in members[:2]:
        piece = inventory.add_chess(chess_id)
        assert piece is not None
        assert inventory.move_to_board(piece.uid, f"0,{piece.uid}")
    system = BondSystem(data, mode_id="mode_single_5")
    state = system.compute(inventory)
    assert state[bond_id].count >= 2
    assert bond_id in state
    assert system.banned_chess({bond_id})


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_inventory_temp_deadline() -> None:
    data = load_stronghold_data(ACT3_DATA)
    inventory = Inventory(data, hand_size=1, equipment_size=1)
    assert inventory.add_item("chess_item_1_03_e_a", allow_temp=False)
    assert inventory.add_item("chess_item_1_04_e_a", allow_temp=False)
    assert inventory.add_item("chess_item_2_02_e_a", allow_temp=True, due_at=5.0)
    assert inventory.temp
    assert inventory.expire_temp(4.0) == []
    assert inventory.expire_temp(5.0)


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_roster_bring_limits_and_progress() -> None:
    data = load_stronghold_data(ACT3_DATA)
    roster = Roster(data)
    chess_ids = [
        str(chess_id)
        for chess_id, raw in data.chess.items()
        if isinstance(raw, dict) and raw.get("visible")
    ][:2]
    first = roster.add(chess_ids[0])
    second = roster.add(chess_ids[1])
    assert roster.set_progress(first.uid, level=60, potential=3)
    assert roster.can_bring(first.uid)
    assert roster.bring_set([first.uid, second.uid], tier_caps={1: 1})


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_match_result_and_replay_frames() -> None:
    match = _match(5)
    for _ in range(3):
        match.tick(0.1)
    match.finish()
    assert match.phase is MatchPhase.RESULT
    assert match.match_result is not None
    assert match.match_result["seed"] == 5
    assert match.match_result["players"]
    assert match.match_result["replay"]["frames"] or match.replay_frames
    assert match.result


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_room_lifecycle_and_version_vote() -> None:
    manager = RoomManager()
    room = manager.create("host", version="act3autochess@V3_1", mode_id="mode_single_5")
    assert manager.join(room.room_id, "p2")
    assert manager.join_spectator(room.room_id, "watcher")
    assert room.set_ready("host")
    assert room.set_ready("p2")
    assert room.vote_version("host", "act3autochess@V3_1")
    assert room.vote_version("p2", "act3autochess@V3_1")
    assert room.version == "act3autochess@V3_1"
    assert room.can_start()
    assert room.start(now=1.0)
    assert room.status == "PLAYING"
    assert "watcher" in room.to_public()["spectators"]
