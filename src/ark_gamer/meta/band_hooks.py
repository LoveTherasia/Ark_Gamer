"""Passive strategy (band) hooks of ``act3autochess@V3_1``.

Ported from the bundled Stronghold-Protocol 0.4.0 reference implementation
(``server/sim/content/bands/meta.js``).  The class only decides *what* should
happen; ``MatchSimulator`` owns the pool, RNG and inventory to execute it.

Every hook is data-driven by the band's official buff key and its ``bb``
numbers, and unknown keys stay visible through :attr:`unsupported_keys` so the
coverage report cannot silently claim them.

WP09 audit notes for keys that intentionally stay partial/unsupported:

- ``cnt``: the only band occurrences are ``auto_chess_change_map`` (a golden
  chess-count selector for the char_605/char_613 replacement map) and a zero
  placeholder in ``shop_up_bond_refresh_once``; neither is a generic count that
  the prep hooks could consume.
- ``atk_per_cnt`` / ``max_hp_per_cnt`` / ``atk_1..3`` / ``max_hp_1..3`` /
  ``value_1..3``: all come from ``env_gbuff_new_with_verify`` (band_ioleta,
  band_amiya), a battle-start environment buff executed by the simulator, not
  by these prep/economy hooks.
- ``add_count`` / ``use_count``: band_dance's ``skill_mark_pos_grow_use_cnt``
  stores only zeros; its real escalating use count is carried by the
  ``aceffect_band_107..110`` unlock chain (``availCount`` 1..4), which is
  already handled by :class:`ark_gamer.meta.bands.BandCommandSystem`.
- ``round`` / ``coin``: every prep/economy buff reads them (``income``,
  ``round_start_grants``, ``prep_start_grants``, ``refresh_coin``).  ``coin`` is
  always a funds amount, never equipment gold.  ``round`` is either the exact
  trigger round (``give_coin_in_round``: 老鲤 pays 15 in round 3,
  ``preparation_start_gain_chess_from_round``) or the every-N period
  (``n_round_refresh_cnt_gain_coin``, ``preparation_start_gain_chess_every_n_round``).
  The remaining partial occurrences belong to enemy-replacement / enemy
  position-effect kits (``round_start_all_player_change_enemy_2``,
  ``skill_add_pos_effect_enemy``) that need battle-side support.
- ``mingold`` / ``maxgold``: only 小贾斯汀's command row
  ``skill_gain_gold_cd_by_gold`` (``aceffect_band_80``, 私募基金): the funds
  interval ``[mingold, maxgold]`` of the random payout, whose cooldown equals
  the rolled funds.  :meth:`BandHooks.command_gold` consumes the pair; it is
  not equipment gold.
- ``skill_target_chess`` / ``minweight`` / ``maxweight``: active-skill target
  selectors and enemy-replacement weight bounds, not prep/economy numbers.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from ..data.band_keys import SUPPORTED_BAND_BUFF_KEYS
from ..data.stronghold_data import StrongholdData
from ..simulator.enemy_generator import Rng
from .inventory import Inventory, Piece


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class BandGrant:
    """One prep grant resolved by the match.

    ``bond`` rolls a chess of the bond, ``chess_pool`` rolls a chess from a
    named choice pool, and ``item`` rolls one normal shop-tier equipment.
    """

    kind: Literal["chess", "bond", "chess_pool", "item"]
    chess_id: str = ""
    item_id: str = ""
    bond: str = ""
    pool: str = ""
    count: int = 1
    max_tier: int | None = None


@dataclass(frozen=True)
class BandIncome:
    income: int
    applied: tuple[str, ...] = ()


@dataclass(frozen=True)
class BandLayerGrant:
    bond_id: str
    layers: int


@dataclass(frozen=True)
class BandCommandGold:
    """小贾斯汀's 私募基金 payout: the rolled funds and their cooldown."""

    gold: int
    cooldown: int


class BandHooks:
    """Prep/economy hooks of one strategy, parsed from ``data/bands.json``."""

    def __init__(self, data: StrongholdData, band_id: str) -> None:
        self.data = data
        self.band_id = band_id
        raw = data.bands.get(band_id)
        rows: list[tuple[str, dict[str, Any]]] = []
        if isinstance(raw, dict):
            for buff in raw.get("buffs") or []:
                if not isinstance(buff, dict):
                    continue
                merged: dict[str, Any] = {}
                bb = buff.get("bb")
                if isinstance(bb, dict):
                    merged.update(bb)
                # Official text fields (chess/bond/pool/lvlist/tag) live in bbStr
                # while the numeric blackboard stays in bb.
                strings = buff.get("bbStr")
                if isinstance(strings, dict):
                    merged.update(strings)
                rows.append((str(buff.get("key") or ""), merged))
        self.rows = tuple(rows)

    # ------------------------------------------------------------------ metadata
    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(key for key, _ in self.rows)

    @property
    def supported_keys(self) -> tuple[str, ...]:
        return tuple(sorted({key for key in self.keys if key in SUPPORTED_BAND_BUFF_KEYS}))

    @property
    def unsupported_keys(self) -> tuple[str, ...]:
        return tuple(sorted({key for key in self.keys if key not in SUPPORTED_BAND_BUFF_KEYS}))

    def _buffs(self, key: str) -> list[dict[str, Any]]:
        return [bb for name, bb in self.rows if name == key]

    def chess_has_bond(self, chess_id: str, bond: str) -> bool:
        raw = self.data.chess.get(chess_id)
        if not isinstance(raw, dict) or not bond:
            return False
        return bond in (raw.get("bonds") or [])

    def _any_buff(self, keys: tuple[str, ...]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for key in keys:
            rows.extend(self._buffs(key))
        return rows

    # ------------------------------------------------------------------ income
    def income(
        self,
        *,
        round_number: int,
        base_income: int,
        funds: float,
    ) -> BandIncome:
        """Round income with 老鲤's override and 坎诺特's carry-over interest."""

        income = int(base_income)
        applied: list[str] = []
        for bb in self._buffs("give_coin_in_round"):
            if round_number != _int(bb.get("round"), -1):
                continue
            income = max(0, _int(bb.get("coin"), 0))
            applied.append("give_coin_in_round")
        for bb in self._buffs("coin_carry_over"):
            capital = _int(bb.get("capital"), 0)
            if capital <= 0 or funds + 1e-9 < capital:
                continue
            bonus = (_int(funds // capital, 0)) * _int(bb.get("interest"), 0)
            maximum = _float(bb.get("max"), float("inf"))
            bonus = int(min(float(bonus), maximum))
            if bonus > 0:
                income += int(bonus)
                applied.append("coin_carry_over")
        return BandIncome(income=income, applied=tuple(applied))

    # ------------------------------------------------------------------ grants
    def round_start_grants(self, round_number: int, *, shop_level: int) -> list[BandGrant]:
        """哈洛德's recurring bond chess at the start of a round."""

        grants: list[BandGrant] = []
        for bb in self._buffs("gain_bond_char_per_round"):
            first = _int(bb.get("round"), 1)
            every = max(1, _int(bb.get("preround"), 1))
            if round_number < first or (round_number - first) % every != 0:
                continue
            bond = str(bb.get("bond") or "")
            if not bond:
                continue
            grants.append(
                BandGrant(
                    kind="bond",
                    bond=bond,
                    count=max(1, _int(bb.get("count"), 1)),
                    max_tier=shop_level,
                )
            )
        return grants

    @staticmethod
    def _fixed_grant(bb: dict[str, Any]) -> BandGrant | None:
        """Build a fixed grant for ``gain_chess_from_round`` style buffs.

        ``bbStr.type`` selects the reward kind.  ``equip`` rows point at an
        ``items.json`` id (杰西卡's 寻呼模块, 方's gear, ...), so they must go
        through the equipment path; treating them as chess produced pieces
        whose id only exists in the item table.  The match's item grant still
        rolls one shop-tier item because ``BandGrant`` has no fixed-item slot
        yet (that wiring lives in ``meta/match.py``).
        """

        reward_id = str(bb.get("chess") or bb.get("chess_id") or "")
        if not reward_id:
            return None
        count = max(1, _int(bb.get("count"), 1))
        if str(bb.get("type") or "") == "equip":
            return BandGrant(kind="item", item_id=reward_id, count=count)
        return BandGrant(kind="chess", chess_id=reward_id, count=count)

    def prep_start_grants(self, round_number: int) -> list[BandGrant]:
        """Fixed chess/equipment grants when the prep phase of a round starts."""

        grants: list[BandGrant] = []
        for bb in self._buffs("preparation_start_gain_chess_from_round"):
            if round_number != _int(bb.get("round"), -1):
                continue
            grant = self._fixed_grant(bb)
            if grant is not None:
                grants.append(grant)
        for bb in self._buffs("preparation_start_gain_chess_every_n_round"):
            every = _int(bb.get("round"), 0)
            if every <= 0 or round_number % every != 0:
                continue
            grant = self._fixed_grant(bb)
            if grant is not None:
                grants.append(grant)
        for bb in self._buffs("prep_start_gain_chess_from_pool_in_round"):
            if round_number != _int(bb.get("round"), -1):
                continue
            pool = str(bb.get("pool") or "")
            if not pool:
                continue
            grants.append(
                BandGrant(
                    kind="chess_pool",
                    pool=pool,
                    count=max(1, _int(bb.get("count"), 1)),
                )
            )
        for bb in self._buffs("prep_start_random_equip_in_round"):
            if round_number != _int(bb.get("round"), -1):
                continue
            grants.append(BandGrant(kind="item"))
        return grants

    def refresh_grants(
        self,
        *,
        refreshes_this_round: int,
        shop_level: int,
        used_this_round: int,
    ) -> list[BandGrant]:
        """贾维's bond chess every ``refresh_count`` manual refreshes."""

        grants: list[BandGrant] = []
        for bb in self._buffs("refresh_shop_count_gain_coin_bond_char_chess"):
            every = _int(bb.get("refresh_count"), 0)
            if every <= 0 or refreshes_this_round % every != 0:
                continue
            maximum = _int(bb.get("max_count"), 10**9)
            if used_this_round >= maximum:
                continue
            bond = str(bb.get("bond") or "")
            if bond:
                grants.append(BandGrant(kind="bond", bond=bond, max_tier=shop_level))
        return grants

    def buy_pending_funds(self, chess_id: str, *, used_this_round: int) -> int:
        """玛恩纳's next-round funds for buying a bond chess."""

        total = 0
        for bb in self._any_buff(
            ("round_start_gain_coin_by_bond_char_chess_buy", "buy_bond_char_gain_coin")
        ):
            if not self.chess_has_bond(chess_id, str(bb.get("bond") or "")):
                continue
            count = max(1, _int(bb.get("count"), 1))
            maximum = _int(bb.get("max_count"), 10**9)
            total += max(0, min(count, maximum - used_this_round - total))
        return total

    def buy_price(self, chess_id: str, base_price: int) -> int | None:
        """休露丝's first bond-chess price of the round; ``None`` when not applicable."""

        for bb in self._any_buff(
            ("first_buy_in_round_char_price_change", "round_buy_bond_char_price")
        ):
            if not self.chess_has_bond(chess_id, str(bb.get("bond") or "")):
                continue
            return max(0, min(base_price, _int(bb.get("price"), 1)))
        return None

    def refresh_coin(self, round_number: int, *, refreshes_this_round: int) -> int:
        """裁度's coin for the first ``refresh_count`` refreshes of matching rounds."""

        total = 0
        for bb in self._buffs("n_round_refresh_cnt_gain_coin"):
            every = _int(bb.get("round"), 0)
            if every <= 0 or round_number % every != 0:
                continue
            if refreshes_this_round <= _int(bb.get("refresh_count"), 0):
                total += max(0, _int(bb.get("coin"), 0))
        return total

    def shop_up_discount(self, chess_id: str) -> tuple[int, int]:
        """``(needed gains, coin discount)`` for 娜仁图亚's upgrade rebate."""

        for bb in self._buffs("gain_bond_cnt_shop_up_discount"):
            if self.chess_has_bond(chess_id, str(bb.get("bond") or "")):
                return max(1, _int(bb.get("count"), 1)), max(0, _int(bb.get("value"), 0))
        return 0, 0

    def buy_bond_equip_rule(self, chess_id: str) -> tuple[str, int, int] | None:
        """洛洛's repeated bond purchase reward: ``(bond, purchases, items)``."""

        for bb in self._buffs("buy_bond_char_cnt_gain_equip"):
            bond = str(bb.get("bond") or "")
            if not bond or not self.chess_has_bond(chess_id, bond):
                continue
            return (
                bond,
                max(1, _int(bb.get("count"), 1)),
                max(1, _int(bb.get("count2"), 1)),
            )
        return None

    def shop_up_bond_refresh(self, shop_level: int) -> tuple[str, int] | None:
        """佩佩's special refresh after levelling to a listed shop level.

        Returns ``(bond, count)`` — the next manual refresh presents at least
        ``count`` chess of ``bond`` — or ``None`` when the level is not listed.
        """

        for bb in self._buffs("shop_up_bond_refresh_once"):
            levels = {
                _int(value, -1)
                for value in str(bb.get("lvlist") or "").replace(" ", "").split(",")
                if value
            }
            if shop_level not in levels:
                continue
            bond = str(bb.get("bond") or "")
            if not bond:
                continue
            return bond, max(1, _int(bb.get("count"), 1))
        return None

    # ------------------------------------------------------------------ commands
    def command_gold_range(self) -> tuple[int, int] | None:
        """``(mingold, maxgold)`` of ``skill_gain_gold_cd_by_gold``, or ``None``.

        小贾斯汀's 私募基金 (``aceffect_band_80``) rolls its payout from this
        funds interval; the pair is not equipment gold.  A negative or reversed
        blackboard is normalised so the roll always stays inside the range.
        """

        for bb in self._buffs("skill_gain_gold_cd_by_gold"):
            low = max(0, _int(bb.get("mingold"), 0))
            high = max(low, _int(bb.get("maxgold"), low))
            return low, high
        return None

    def command_gold(self, rng: Rng) -> BandCommandGold | None:
        """Roll the command payout; its cooldown equals the rolled funds.

        Official ``aceffect_band_80``: 「点击使用：随机获得1-6资金（冷却回合数
        等同于获得资金）」.  The cooldown therefore follows the result, not a
        fixed ``maxgold`` bound.  Bands without the row return ``None``.
        """

        bounds = self.command_gold_range()
        if bounds is None:
            return None
        low, high = bounds
        gold = low + rng.int(high - low + 1)
        return BandCommandGold(gold=gold, cooldown=gold)

    # ------------------------------------------------------------------ layers
    def round_start_layers(
        self,
        round_number: int,
        *,
        active_bonds: Mapping[str, bool],
    ) -> list[BandLayerGrant]:
        """余's layer grant at the configured round start."""

        grants: list[BandLayerGrant] = []
        active = [bond_id for bond_id, is_active in active_bonds.items() if is_active]
        for bb in self._buffs("round_start_bond_check_gain_layer"):
            if round_number != _int(bb.get("round"), -1):
                continue
            count = (
                _int(bb.get("count1"), 0)
                if len(active) == _int(bb.get("factioncount"), 1)
                else _int(bb.get("count2"), 0)
            )
            for bond_id in active:
                raw = self.data.bonds.get(bond_id) or {}
                if not isinstance(raw, dict) or raw.get("noStack"):
                    continue
                grants.append(BandLayerGrant(bond_id=bond_id, layers=count))
        return grants

    def prep_end_layers(self, inventory: Inventory, rng: Rng) -> list[BandLayerGrant]:
        """华法琳's one random operator per distinct board tier gains layers."""

        grants: list[BandLayerGrant] = []
        for bb in self._buffs("prep_finish_char_bond_add_layer"):
            layers = _int(bb.get("layer"), 0)
            if layers <= 0:
                continue
            by_tier: dict[int, list[Piece]] = {}
            for piece in inventory.board.values():
                if not piece.is_chess:
                    continue
                raw = self.data.chess.get(piece.piece_id) or {}
                tier = _int(raw.get("tier"), 1) if isinstance(raw, dict) else 1
                by_tier.setdefault(tier, []).append(piece)
            for tier in sorted(by_tier):
                piece = rng.pick(by_tier[tier])
                if piece is None:
                    continue
                raw = self.data.chess.get(piece.piece_id) or {}
                for bond_id in (raw.get("bonds") or []) if isinstance(raw, dict) else []:
                    grants.append(BandLayerGrant(bond_id=str(bond_id), layers=layers))
        return grants
