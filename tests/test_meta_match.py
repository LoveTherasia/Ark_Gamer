from __future__ import annotations

from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.meta import MatchPhase, MatchPlayer, MatchSimulator
from ark_gamer.meta.bands import skill_rows

ACT3_DATA = (
    Path(__file__).resolve().parents[1]
    / ".external"
    / "Stronghold-Protocol"
    / "data"
    / "versions"
    / "act3autochess-v3_1"
)


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_match_phase_flow_and_timers() -> None:
    data = load_stronghold_data(ACT3_DATA)
    match = MatchSimulator(
        data,
        seed=3,
        players=[MatchPlayer("p1"), MatchPlayer("p2")],
        solo=False,
    )
    match.start()
    assert match.phase is MatchPhase.INFO_CHECK
    assert match.confirm_info("p1")
    assert match.phase is MatchPhase.INFO_CHECK
    assert match.confirm_info("p2")
    assert match.phase is MatchPhase.BAND_DRAFT
    assert match.deadline > 0
    current = match._current_band_player()
    assert current is not None
    default = match._default_band(current.player_id)
    assert match.pick_band(current.player_id, default)
    other = match._current_band_player()
    assert other is not None
    match.tick(100)
    assert match.phase is MatchPhase.BATTLE_CHECK
    match.after_battle_check()
    assert match.phase is MatchPhase.ROUND_START
    assert match.round == 1
    match.tick(10)
    assert match.phase is MatchPhase.PREP
    assert match.set_ready("p1")
    assert match.set_ready("p2")
    assert match.phase is MatchPhase.COMBAT


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_band_command_rows_and_stock() -> None:
    data = load_stronghold_data(ACT3_DATA)
    rows = skill_rows(data)
    assert len(rows) == 74
    match = MatchSimulator(data, seed=4, players=[MatchPlayer("p1")])
    match.start()
    match.confirm_info("p1")
    assert match.pick_band("p1", "band_price")
    match.finish_band_draft()
    match.enter_prep()
    player = match.player("p1")
    player.funds = 999
    player.operators[1] = "chess_char_1_1_a"
    view = match.command_view("p1")
    assert view is not None
    assert view["effect_id"] == "aceffect_band_73"
    assert view["usable"]
    assert match.use_command("p1", "aceffect_band_73", {})["ok"]
    after = match.command_view("p1")
    assert after is not None
    assert after["reason"] == "exhausted"


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_band_command_cost_and_target_validation() -> None:
    data = load_stronghold_data(ACT3_DATA)
    match = MatchSimulator(data, seed=11, players=[MatchPlayer("p1")])
    match.start()
    match.confirm_info("p1")
    assert match.pick_band("p1", "band_evolve")
    match.finish_band_draft()
    match.enter_prep()
    player = match.player("p1")
    player.funds = 0
    player.operators[7] = "chess_char_1_1_a"
    view = match.command_view("p1")
    assert view is not None
    assert view["target_type"] == "COMMON_CHESS"
    assert not match.use_command("p1", "aceffect_band_102", {"uid": 7})["ok"]
    player.funds = 1
    assert not match.use_command("p1", "aceffect_band_102", {"uid": 99})["ok"]
    assert match.use_command("p1", "aceffect_band_102", {"uid": 7})["ok"]
    player.funds = 1
    assert not match.use_command("p1", "aceffect_band_102", {"uid": 7})["ok"]


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_sp_draft_cards_and_pick() -> None:
    data = load_stronghold_data(ACT3_DATA)
    match = MatchSimulator(
        data,
        seed=5,
        players=[MatchPlayer("p1"), MatchPlayer("p2", is_bot=True)],
        solo=False,
    )
    match.start()
    match.confirm_info("p1")
    match.finish_band_draft()
    match.after_battle_check()
    match.start_round(6)
    match.after_round_start()
    assert match.phase is MatchPhase.SP_DRAFT
    assert match.sp_draft is not None
    assert 1 <= len(match.sp_draft.cards) <= 6
    current = match._sp_turn_player()
    assert current is not None
    available = [card.idx for card in match.sp_draft.cards if card.idx not in match.sp_taken]
    assert match.pick_sp_card(current.player_id, available[0])
    assert available[0] in match.sp_taken


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_bounty_shop_and_tactic_drafts() -> None:
    data = load_stronghold_data(ACT3_DATA)
    match = MatchSimulator(data, seed=6, players=[MatchPlayer("p1")])
    match.round = 3
    initial = match.make_bounty_draft()
    assert len(initial) == 3
    assert all("enemyKey" in card for card in initial)
    match.round = 9
    boss = match.make_bounty_draft()
    assert len(boss) == 3
    match.round = 11
    hunter = match.make_bounty_draft()
    assert len(hunter) == 3
    shop = match.make_shop_draft(6)
    assert len(shop) == 6
    tactic = match.make_tactic_draft(6)
    assert len(tactic) == 6
    assert all(card.get("kind") == "ally" for card in tactic)


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_multi_round_bounty_last_two_battles() -> None:
    data = load_stronghold_data(ACT3_DATA)
    match = MatchSimulator(data, seed=7, players=[MatchPlayer("p1")])
    card = {
        "enemyKey": "enemy_1041_lazerd_2",
        "count": 2,
        "coin": 2,
        "payout": "kill",
        "rounds": 99,
        "multiRound": True,
    }
    assert match.add_bounty("p1", card)
    bounty = match.player("p1").bounties[-1]
    assert bounty.rounds == 2
    match.player("p1").lp = 10
    match.phase = MatchPhase.PREP
    match.enter_settle()
    assert match.player("p1").bounties[-1].rounds == 1
    match.enter_settle()
    assert not match.player("p1").bounties


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_team_tactic_effect_reaches_teammates() -> None:
    data = load_stronghold_data(ACT3_DATA)
    match = MatchSimulator(
        data,
        seed=8,
        players=[MatchPlayer("p1"), MatchPlayer("p2")],
        solo=False,
    )
    p1 = match.player("p1")
    p2 = match.player("p2")
    match._apply_choice_effect("allybuff_select_3", [p1, p2])
    assert p1.funds >= 1
    assert p2.funds >= 1


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_personal_bounty_choice() -> None:
    data = load_stronghold_data(ACT3_DATA)
    match = MatchSimulator(data, seed=9, players=[MatchPlayer("p1")])
    match.phase = MatchPhase.PREP
    cards = [
        {
            "enemyKey": "enemy_1041_lazerd_2",
            "count": 1,
            "coin": 2,
            "payout": "kill",
            "rounds": 1,
        },
        {
            "enemyKey": "enemy_1041_lazerd_2",
            "count": 2,
            "coin": 2,
            "payout": "kill",
            "rounds": 1,
        },
    ]
    assert match.offer_bounty_choice("p1", cards)
    pending = match.player("p1").personal_choice
    assert pending is not None
    assert match.pick_personal_choice("p1", 0, str(pending["id"]))
    assert match.player("p1").bounties


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_bot_seat_and_disconnect_auto_ready() -> None:
    data = load_stronghold_data(ACT3_DATA)
    match = MatchSimulator(
        data,
        seed=13,
        players=[MatchPlayer("p1"), MatchPlayer("bot", is_bot=True)],
        solo=False,
    )
    match.start()
    assert match.player("bot").info_ready
    match.confirm_info("p1")
    assert match.phase is MatchPhase.BAND_DRAFT
    bot = match.player("bot")
    assert bot.band_id
    match.set_connected("p1", False, now=1.0)
    assert match.takeover("p1")
    match.enter_prep()
    match._auto_disconnected()
    assert match.player("p1").ready
    assert not match.set_connected("p1", True, now=700.0)
    assert not match.player("p1").connected
    match.set_connected("p1", False, now=800.0)
    assert match.set_connected("p1", True, now=900.0)


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_boss_round_shared_pool_and_hidden_core() -> None:
    data = load_stronghold_data(ACT3_DATA)
    match = MatchSimulator(data, seed=12, players=[MatchPlayer("p1")])
    match.start()
    match.confirm_info("p1")
    match.finish_band_draft()
    match.after_battle_check()
    player = match.player("p1")
    player.lp = 28
    match.start_round(match.boss_round)
    assert match.phase in {MatchPhase.FINAL_ASSAULT, MatchPhase.HIDDEN_CORE}
    assert match.boss_max > 0
    assert match.boss_pairs
    match.after_round_start()
    assert match.phase is MatchPhase.PREP
    match.set_ready("p1")
    assert match.phase is MatchPhase.COMBAT
    applied = match.resolve_boss_damage("p1", match.boss_hp)
    assert applied > 0
    assert match.boss_hp == 0
    match.resolve_combat([])
    assert match.phase is MatchPhase.SETTLE
    match.after_settle()
    assert match.phase in {MatchPhase.RESULT, MatchPhase.HIDDEN_CORE}


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_match_from_room_and_disabled_bonds() -> None:
    data = load_stronghold_data(ACT3_DATA)
    from ark_gamer.meta.rooms import RoomManager

    manager = RoomManager()
    room = manager.create("host", version="act3autochess@V3_1")
    assert manager.join(room.room_id, "p2")
    assert room.set_ready("host") and room.set_ready("p2") and room.start()
    match = MatchSimulator.from_room(data, room)
    assert [player.player_id for player in match.players] == ["host", "p2"]
    draw = match.draw_disabled_bonds()
    assert "drawn" in draw
    assert match.disabled_bonds == set(draw["drawn"])
    if match.bond_groups:
        assert match.pick_bond_group(0)
        assert match.disabled_bonds == set(match.bond_groups[0])
