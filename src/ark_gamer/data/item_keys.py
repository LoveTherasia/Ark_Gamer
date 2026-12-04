"""Item buff keys executed by the Python meta match.

The equipment dispatcher in :mod:`ark_gamer.meta.items` executes these keys.
Battle-side item buffs stay in ``simulator.effects``; only prep/meta effects are
listed here.  Keep this set in sync with ``simulator.effect_coverage`` so the
coverage report can mark the matching blackboard entries as supported.
"""

from __future__ import annotations

SUPPORTED_ITEM_BUFF_KEYS = frozenset(
    {
        "equip_destory_first_bond_char",
        "equip_destory_gain_coin",
        "equip_destory_gain_random_coin",
        "equip_tier_recr_gift",
        "equip_use_deploy",
        "equip_use_main_bond",
        "gain_coin_when_round_start",
        "prep_end_act_bond",
        "use_equip_bond_layer",
        "use_equip_next_gold",
        "use_equip_reward_same_tier",
        "use_equip_spe_goods_equip",
        "use_equip_spe_goods_first_bond",
        "use_equip_take_shop",
    }
)
