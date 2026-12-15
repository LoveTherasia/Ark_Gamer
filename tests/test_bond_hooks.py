from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.meta.bond_hooks import BondHooks
from ark_gamer.meta.bonds import BOND_LAYER_CAP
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

# V3_1_1 adds the 谢拉格 storm fields and ``ex_bond_char_cnt``; the V3_1 tree
# above is still the default for the prep-side tests.
ACT3_1_1_DATA = ACT3_DATA.parent / "act3autochess-v3_1_1"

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


def _real_data() -> object:
    return load_stronghold_data(ACT3_DATA)


def _real_data_v3_1_1() -> object:
    return load_stronghold_data(ACT3_1_1_DATA)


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


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_bond_layers_stop_at_official_cap() -> None:
    match = _match()
    _place(match, "c1")
    player = match.player("p1")
    player.bond_layers["deputShip"] = BOND_LAYER_CAP - 3

    assert match.add_bond_layers("p1", "deputShip", 10) == 3
    assert player.bond_layers["deputShip"] == BOND_LAYER_CAP
    assert match.add_bond_layers("p1", "deputShip", 10) == 0
    assert player.bond_layers["deputShip"] == BOND_LAYER_CAP


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_iberia_slow_projection_matches_official_data() -> None:
    hooks = BondHooks(_real_data(), "iberiaShip")  # type: ignore[arg-type]
    cap, duration, move = hooks.iberia_slow()
    assert cap == 20
    assert duration == pytest.approx(10.0)
    assert move == pytest.approx(-0.04)

    assert hooks.iberia_slow_multiplier(0) == pytest.approx(1.0)
    assert hooks.iberia_slow_multiplier(10) == pytest.approx(0.6)
    # ``max_stack_cnt`` clamps the debuff stacks at 20: 1 - 0.04 * 20.
    assert hooks.iberia_slow_multiplier(1_000) == pytest.approx(0.2)


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_lethania_attack_threshold_and_big_probability_projections() -> None:
    hooks = BondHooks(_real_data(), "lethaniaShip")  # type: ignore[arg-type]
    assert hooks.lethania_attack_bonus(0) == pytest.approx(0.3)
    assert hooks.lethania_attack_bonus(10) == pytest.approx(0.4)
    assert hooks.lethania_power_count() == 6
    assert hooks.lethania_summon_caps() == (10, 20)

    # ``big_prob_*`` is the big-summon roll; no summoner exists in the engine
    # yet, so this stays a projection only.
    assert hooks.lethania_big_prob(0) == pytest.approx(0.3)
    assert hooks.lethania_big_prob(100) == pytest.approx(0.4)
    assert hooks.lethania_big_prob(10_000) == pytest.approx(1.0)


@pytest.mark.skipif(not ACT3_1_1_DATA.exists(), reason="Stronghold data is not installed")
def test_kjerag_storm_projection_matches_official_data() -> None:
    data = _real_data_v3_1_1()
    hooks = BondHooks(data, "kjeragShip")  # type: ignore[arg-type]
    storm = hooks.kjerag_storm()
    assert storm is not None
    assert storm.interval == pytest.approx(25.0)
    assert storm.base_time == pytest.approx(20.0)
    assert storm.time_per_stack == pytest.approx(0.1)

    # The wind starts on the 6-member tier: first gust one interval after
    # battle start, then one every 25 s; each gust is 20 + 0.1 × layers cold.
    assert hooks.kjerag_power_count() == 6
    assert not hooks.kjerag_storm_ready(5)
    assert hooks.kjerag_storm_ready(6)
    assert storm.first_gust == pytest.approx(25.0)
    assert storm.duration(0) == pytest.approx(20.0)
    assert storm.duration(50) == pytest.approx(25.0)
    assert storm.gust_times(75) == pytest.approx((25.0, 50.0, 75.0))
    cold, freeze = storm.apply_gust(25, 100)
    assert cold == pytest.approx(55.0)
    assert freeze == pytest.approx(-1.0)
    cold, freeze = storm.apply_gust(50, 100, cold_until=cold, freeze_until=freeze)
    assert cold == pytest.approx(80.0)
    assert freeze == pytest.approx(80.0)

    # ``bondeffect_kjerag`` repeats the same three fields; a swapped effect id
    # must project the identical wind.
    effect = BondHooks(data, "kjeragShip", effect_id="bondeffect_kjerag")  # type: ignore[arg-type]
    assert effect.kjerag_storm() == storm
    assert effect.kjerag_power_count() == 6


@pytest.mark.skipif(not ACT3_1_1_DATA.exists(), reason="Stronghold data is not installed")
def test_ex_bond_char_cnt_is_a_separate_upper_tier() -> None:
    data = _real_data_v3_1_1()

    # 叙拉古's 6 is also a listed threshold, so the 6-member tier covers it.
    siracusa = BondHooks(data, "siracusaShip")  # type: ignore[arg-type]
    assert siracusa.thresholds == (3, 6)
    assert siracusa.ex_bond_count() == 6
    assert siracusa.ex_bond_reached(6)
    assert not siracusa.ex_bond_reached(5)
    assert siracusa.ex_bond_reached(5, tier=2)
    assert not siracusa.ex_bond_reached(5, tier=1)

    # 炎's act1 effect adds a 9-member tier on top of [3, 6]; 9 is not a listed
    # threshold, so only the member count can unlock it (never tier 2 at 6).
    yan = BondHooks(data, "yanShip", effect_id="bondeffect_yan")  # type: ignore[arg-type]
    assert yan.thresholds == (3, 6)
    assert yan.ex_bond_count() == 9
    assert yan.ex_bond_count() != 6
    assert yan.ex_bond_reached(9)
    assert not yan.ex_bond_reached(8)
    assert not yan.ex_bond_reached(8, tier=2)

    # This season's 炎 effect (bondeffect_yan_2) has no 9-member tier at all.
    current = BondHooks(data, "yanShip")  # type: ignore[arg-type]
    assert current.ex_bond_count() == 0
    assert not current.ex_bond_reached(9)


@pytest.mark.skipif(not ACT3_1_1_DATA.exists(), reason="Stronghold data is not installed")
def test_bond_state_ex_tier_is_runtime_visible() -> None:
    data = _real_data_v3_1_1()
    assert BondHooks(data, "yanShip").ex_bond_count() == 0
    # The upper-tier flag is exposed by BondSystem state without changing the
    # ordinary [3, 6] tier numbering.
    from ark_gamer.meta.bonds import BondSystem

    bonds = dict(data.bonds)
    bonds["yanShip"] = {**bonds["yanShip"], "effectId": "bondeffect_yan"}
    raw = replace(data, bonds=bonds)
    match = _match()
    system = BondSystem(raw, mode_id="NORMAL")  # type: ignore[arg-type]
    state = system.compute(match._inventory(match.player("p1")), count_bonus={"yanShip": 9})[
        "yanShip"
    ]
    assert state.tier == 2
    assert state.extra_active


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_iberia_and_lethania_battle_key_coverage() -> None:
    from ark_gamer.simulator.effect_coverage import effect_coverage

    report = effect_coverage(ACT3_DATA)
    statuses = {row["key"]: row["status"] for row in report["keys"]}

    # Iberia slow execution points: stack cap, refresh duration and delta.
    iberia = "act3autochess_bond_eff_iberia[enemy][speed]"
    assert statuses[f"{iberia}.max_stack_cnt"] == "supported"
    assert statuses[f"{iberia}.speed_duration"] == "supported"
    assert statuses[f"{iberia}.move_speed"] == "supported"

    # Prefixed duplicates inherit the unprefixed execution paths.
    lethania = "act3autochess_bond_eff_lethania[enemy]"
    assert statuses[f"{lethania}.atk_base"] == "supported"
    assert statuses[f"{lethania}.power_bond_char_cnt"] == "supported"
    assert statuses[f"{lethania}.atk_per_stack"] == "supported"

    # No ally summon probability roll exists, so the big-summon keys stay honest.
    assert statuses[f"{lethania}.big_prob_base"] == "unsupported"
    assert statuses[f"{lethania}.big_prob_max"] == "unsupported"
    assert statuses[f"{lethania}.big_prob_per_stack"] == "unsupported"
