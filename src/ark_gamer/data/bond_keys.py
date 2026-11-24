"""Bond buff keys executed by the Python match (prep side).

Reference: the bundled Stronghold-Protocol 0.4.0 server
(``server/sim/content/bonds/addon/meta.js``).  Combat-side bond buffs stay in
``simulator.effects``; battle-only keys are not listed here.
"""

from __future__ import annotations

SUPPORTED_BOND_BUFF_KEYS = frozenset(
    {
        "bond_activated_add_layer",
        "bond_goods_disc_tier2",
        "bond_layer_gain_coin",
        "bond_layer_shop_same_tier",
        "bond_refresh_shop_next_free",
    }
)

# The official comment documents this field as unused ("probk has no known
# meaning"), so its presence is recorded but must not be reported as executed.
UNUSED_BOND_KEYS = frozenset({"probk"})
