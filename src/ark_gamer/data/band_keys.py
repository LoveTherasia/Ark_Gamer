"""Strategy (band) buff keys executed by the Python match.

The reference implementation is the bundled Stronghold-Protocol 0.4.0 server
(``server/sim/content/bands/meta.js``).  Only prep/economy hooks are listed
here; battle-side strategy buffs stay in ``simulator.effects``.
"""

from __future__ import annotations

SUPPORTED_BAND_BUFF_KEYS = frozenset(
    {
        "coin_carry_over",
        "first_buy_in_round_char_price_change",
        "gain_bond_char_per_round",
        "give_coin_in_round",
        "preparation_start_gain_chess_every_n_round",
        "preparation_start_gain_chess_from_round",
        "prep_finish_char_bond_add_layer",
        "refresh_shop_count_gain_coin_bond_char_chess",
        "round_buy_bond_char_price",
        "round_start_bond_check_gain_layer",
        "round_start_gain_coin_by_bond_char_chess_buy",
        "buy_bond_char_gain_coin",
    }
)
