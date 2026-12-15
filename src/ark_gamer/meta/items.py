"""Equipment use, consume-on-equip, return and item merge."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..data.stronghold_data import StrongholdData
from ..simulator.enemy_generator import Rng
from .inventory import Inventory, Piece
from .pool import SharedPool, base_chess_id

#: Blackboard keys that cap how many layers a stacking effect reaches.
#:
#: 0.4.2 applies the equipment caps in battle
#: (``server/sim/content/items/battle.js``) and the garrison cap in the
#: prep-end handler (``server/sim/content/garrisons/meta.js``).  This meta
#: layer owns the cap arithmetic; the battle engine still applies the
#: equipment layers itself, so both keys stay partial until that path reads
#: them:
#:
#: * ``atk_speed_layer_max`` — 灵巧涡轮手套 (``chess_item_2_10``): after a
#:   deployment, one ``attack_speed`` layer per second, at most ``20`` layers.
#:   Taking damage (not 流失) clears the layers and a new deployment restarts
#:   from zero, so the cap is 20 × +2 ASPD (+3 for the golden glove).
#: * ``max_layer`` — 佣兵名牌 (``chess_item_5_08``): ``atk``/``hp`` scale with
#:   the player's active bonds, at most ``8`` bonds counted, so the cap is
#:   8 × +6% (+12% golden).  Garrisons ``garrison_91``/``garrison_236`` reuse
#:   the key to cap the bond layers a round's refreshes add: 8/16 layers for
#:   叙拉古 and 4/8 for 奇迹.
#:
#: ``layer_max`` (乌萨斯呼吸器's per-deployment cell stacks) is already read
#: by the combat engine, so it is not part of this meta-side pair.
LAYER_CAP_KEYS = ("atk_speed_layer_max", "max_layer")


def layer_caps(raw: dict[str, Any]) -> dict[str, int]:
    """Return the layer caps one item or garrison record declares.

    Item records keep the cap inside ``buffs[*].bb`` (mirrored in ``params``);
    garrison records keep it in the top-level ``bb``.  Both shapes are read so
    the same helper answers how high an effect may stack.  Only positive
    numbers are recorded and floats are floored, like the 0.4.2 guards.
    """

    blackboards: list[Any] = [raw.get("bb"), raw.get("params")]
    for buff in raw.get("buffs") or []:
        if isinstance(buff, dict):
            blackboards.append(buff.get("bb"))
    caps: dict[str, int] = {}
    for bb in blackboards:
        if not isinstance(bb, dict):
            continue
        for key in LAYER_CAP_KEYS:
            value = bb.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            cap = int(value)
            if cap > 0:
                caps[key] = max(caps.get(key, 0), cap)
    return caps


def capped_layers(layers: int, cap: int | None) -> int:
    """Clamp an accumulated layer count to ``cap``.

    ``None`` (or a non-positive cap) means the effect is uncapped.
    """

    count = max(0, int(layers))
    if cap is None or cap <= 0:
        return count
    return min(count, cap)


def _item_blackboard(raw: dict[str, Any]) -> dict[str, Any]:
    """Merge numeric item parameters in the same order as the battle data."""

    merged: dict[str, Any] = {}
    params = raw.get("params")
    if isinstance(params, dict):
        merged.update(params)
    for buff in raw.get("buffs") or []:
        if isinstance(buff, dict) and isinstance(buff.get("bb"), dict):
            merged.update(buff["bb"])
    return merged


class EquipmentSystem:
    def __init__(self, data: StrongholdData) -> None:
        self.data = data

    def equip(
        self,
        player: Any,
        inventory: Inventory,
        item_uid: int,
        operator_uid: int,
        *,
        rng: Rng | None = None,
        pool: SharedPool | None = None,
        refresh_bond: Callable[[Any, str, int], None] | None = None,
    ) -> dict[str, Any]:
        item = inventory.find(item_uid)
        operator = inventory.find(operator_uid)
        if item is None or operator is None or item.kind != "item" or not operator.is_chess:
            return {"ok": False, "reason": "bad_target"}
        raw = self.data.items.get(item.piece_id) or {}
        kind = str(raw.get("kind") or "")
        if kind == "consume_on_equip":
            inventory.remove(item_uid)
            self._apply_consume(
                player,
                inventory,
                operator,
                raw,
                rng=rng,
                pool=pool,
                item_uid=item_uid,
                refresh_bond=refresh_bond,
            )
            return {"ok": True, "reason": None, "consumed": True}
        if not inventory.equip(item_uid, operator_uid):
            return {"ok": False, "reason": "equip_full"}
        return {"ok": True, "reason": None, "consumed": False}

    def _apply_consume(
        self,
        player: Any,
        inventory: Inventory,
        operator: Piece,
        raw: dict[str, Any],
        *,
        rng: Rng | None = None,
        pool: SharedPool | None = None,
        item_uid: int = 0,
        refresh_bond: Callable[[Any, str, int], None] | None = None,
    ) -> None:
        for buff in raw.get("buffs") or []:
            if not isinstance(buff, dict):
                continue
            key = str(buff.get("key") or "")
            raw_bb = buff.get("bb")
            bb: dict[str, Any] = raw_bb if isinstance(raw_bb, dict) else {}
            if key == "equip_destory_gain_random_coin":
                minimum = int(bb.get("min") or 1)
                maximum = int(bb.get("max") or minimum)
                player.funds += max(minimum, min(maximum, minimum))
            elif key == "equip_destory_gain_coin":
                values = getattr(player, "item_growth", None)
                amount = int(bb.get("value") or 0)
                if isinstance(values, dict):
                    amount = int(values.pop(item_uid, amount))
                player.funds += max(0, amount)
            elif key == "equip_use_main_bond":
                if refresh_bond is None:
                    continue
                raw_chess = self.data.chess.get(operator.piece_id) or {}
                bonds = [str(bond) for bond in raw_chess.get("bonds") or []]
                if bonds:
                    refresh_bond(player, bonds[0], max(1, int(bb.get("count") or 1)))
            elif key == "use_equip_reward_same_tier":
                self._reward_same_tier(player, inventory, operator, rng=rng, pool=pool)
            elif key == "use_equip_bond_layer":
                layers = int(bb.get("layer") or 0)
                raw_chess = self.data.chess.get(operator.piece_id) or {}
                for bond in raw_chess.get("bonds") or []:
                    player.bond_layers[str(bond)] = player.bond_layers.get(str(bond), 0) + layers
            elif key == "use_equip_next_gold":
                count = max(0, int(bb.get("count") or 0))
                player.pending_funds = float(getattr(player, "pending_funds", 0.0) or 0.0) + count
            elif key == "gain_coin_when_round_start":
                count = max(0, int(bb.get("count") or 0))
                player.item_round_coins = int(getattr(player, "item_round_coins", 0) or 0) + count
            elif key == "use_equip_take_shop":
                self._take_shop_chess(player, inventory, max(1, int(bb.get("count") or 1)), rng)
            elif key == "use_equip_spe_goods_first_bond":
                self._special_first_bond(player, inventory, operator, bb, rng=rng, pool=pool)
            elif key == "use_equip_spe_goods_equip":
                self._special_equip(player, inventory, bb, rng=rng)
            elif key == "equip_tier_recr_gift":
                self._tier_recruit_gift(player, inventory, operator, bb, rng=rng, pool=pool)
            elif key == "equip_use_deploy":
                limit = max(0, int(bb.get("count") or 0))
                if limit:
                    inventory.board_size = max(inventory.board_size, limit)
            elif key == "equip_destory_first_bond_char":
                self._grant_first_bond(player, inventory, operator, bb, rng=rng, pool=pool)

    @staticmethod
    def _special_shop_counts(bb: dict[str, Any]) -> tuple[int, int]:
        """Return ``(options, picks)`` for the special-shop item handlers.

        The 4-cost 寻呼模块/促销券 spell the option count as ``option_count``
        plus ``select_count``, while 信标 uses ``refresh_cnt``/``choice_cnt``.
        Both pairs mean the same thing: show N candidates and take K for free.
        """

        options = int(bb.get("option_count", bb.get("refresh_cnt", 0)) or 0)
        picks = int(bb.get("select_count", bb.get("choice_cnt", 1)) or 1)
        options = max(0, min(10, options))
        picks = max(0, min(options, picks))
        return options, picks

    @staticmethod
    def _shop_level(player: Any) -> int:
        shop = getattr(player, "shop", None)
        return max(1, int(getattr(shop, "level", 1) or 1))

    def _special_first_bond(
        self,
        player: Any,
        inventory: Inventory,
        operator: Piece,
        bb: dict[str, Any],
        *,
        rng: Rng | None,
        pool: SharedPool | None,
    ) -> None:
        """``use_equip_spe_goods_first_bond``: free pick from first-bond chess."""

        if rng is None or pool is None:
            return
        raw_chess = self.data.chess.get(operator.piece_id) or {}
        bonds = [str(bond) for bond in raw_chess.get("bonds") or []]
        if not bonds:
            return
        bond = bonds[0]
        level = self._shop_level(player)
        options, picks = self._special_shop_counts(bb)
        if not options or not picks:
            return

        def matches(chess_id: str, _entry: dict[str, int]) -> bool:
            row = self.data.chess.get(chess_id) or {}
            return bond in (row.get("bonds") or []) and int(row.get("tier") or 1) <= level

        candidates: list[str] = []
        for _ in range(options):
            chosen = pool.roll(rng, max_tier=level, filter_fn=matches)
            if chosen is None:
                break
            if chosen not in candidates:
                candidates.append(str(chosen))
        for chess_id in candidates[:picks]:
            self._grant_chess(inventory, pool, chess_id)

    def _special_equip(
        self,
        player: Any,
        inventory: Inventory,
        bb: dict[str, Any],
        *,
        rng: Rng | None,
    ) -> None:
        """``use_equip_spe_goods_equip``: free pick from shop-tier items."""

        if rng is None:
            return
        options, picks = self._special_shop_counts(bb)
        if not options or not picks:
            return
        level = self._shop_level(player)
        pool_ids = [
            str(item_id)
            for item_id, raw in self.data.items.items()
            if isinstance(raw, dict)
            and int(raw.get("tier") or 1) <= level
            and not raw.get("shopExcluded")
            and not raw.get("hideInShop")
        ]
        candidates: list[str] = []
        for _ in range(options):
            available = [item_id for item_id in pool_ids if item_id not in candidates]
            if not available:
                break
            chosen = rng.pick(available)
            if chosen is None:
                break
            candidates.append(str(chosen))
        for item_id in candidates[:picks]:
            inventory.add_item(item_id, allow_temp=True)

    def _tier_recruit_gift(
        self,
        player: Any,
        inventory: Inventory,
        operator: Piece,
        bb: dict[str, Any],
        *,
        rng: Rng | None,
        pool: SharedPool | None,
    ) -> None:
        """``equip_tier_recr_gift``: destroy both pieces, pick a same-tier chess."""

        if rng is None or pool is None:
            return
        raw_chess = self.data.chess.get(operator.piece_id) or {}
        tier = max(1, min(6, int(raw_chess.get("tier") or 1)))
        level = self._shop_level(player)
        options, picks = self._special_shop_counts(bb)
        candidates: list[str] = []
        if tier <= level and options and picks:

            def matches(chess_id: str, _entry: dict[str, int]) -> bool:
                row = self.data.chess.get(chess_id) or {}
                return int(row.get("tier") or 1) == tier

            for _ in range(options):
                chosen = pool.roll(rng, tier=tier, filter_fn=matches)
                if chosen is None:
                    break
                if chosen not in candidates:
                    candidates.append(str(chosen))
        # The item is consumed by ``equip``; 信标 also destroys the target.
        inventory.remove(operator.uid)
        for chess_id in candidates[:picks]:
            self._grant_chess(inventory, pool, chess_id)

    def _take_shop_chess(
        self,
        player: Any,
        inventory: Inventory,
        count: int,
        rng: Rng | None,
    ) -> None:
        shop = getattr(player, "shop", None)
        slots = getattr(shop, "slots", None)
        if not isinstance(slots, list):
            return
        for _ in range(min(10, count)):
            indices = [
                index
                for index, slot in enumerate(slots)
                if slot is not None and slot.kind == "chess" and not slot.sold
            ]
            if not indices:
                return
            index = rng.pick(indices) if rng is not None else indices[0]
            slot = slots[index]
            if slot is None:
                continue
            inventory.add_chess(slot.item_id, allow_temp=True)
            slots[index] = None

    def _grant_first_bond(
        self,
        player: Any,
        inventory: Inventory,
        operator: Piece,
        bb: dict[str, Any],
        *,
        rng: Rng | None,
        pool: SharedPool | None,
    ) -> None:
        if rng is None or pool is None:
            return
        raw_chess = self.data.chess.get(operator.piece_id) or {}
        bonds = [str(bond) for bond in raw_chess.get("bonds") or []]
        if not bonds:
            return
        bond = bonds[0]
        shop = getattr(player, "shop", None)
        level = int(getattr(shop, "level", 1) or 1)

        def matches(chess_id: str, _entry: dict[str, int]) -> bool:
            row = self.data.chess.get(chess_id) or {}
            return bond in (row.get("bonds") or [])

        for _ in range(min(10, max(1, int(bb.get("count") or 1)))):
            chosen = pool.roll(rng, max_tier=level, filter_fn=matches)
            if chosen is None:
                return
            piece = inventory.add_chess(str(chosen), allow_temp=True)
            if piece is not None:
                pool.take(str(chosen), 3 if piece.golden else 1, overdraw=True)

    def _reward_same_tier(
        self,
        player: Any,
        inventory: Inventory,
        operator: Piece,
        *,
        rng: Rng | None,
        pool: SharedPool | None,
    ) -> None:
        """``use_equip_reward_same_tier``: duplicate the carrier or roll its tier."""

        if rng is None or pool is None:
            return
        raw = self.data.chess.get(operator.piece_id) or {}
        base = base_chess_id(self.data, operator.piece_id)
        tier = max(1, min(6, int(raw.get("tier") or 1)))
        copies = sum(
            1
            for piece in inventory.all_chess()
            if not piece.golden and base_chess_id(self.data, piece.piece_id) == base
        )
        if copies >= 2:
            self._grant_chess(inventory, pool, base)
            return

        def matches(chess_id: str, _entry: dict[str, int]) -> bool:
            row = self.data.chess.get(chess_id) or {}
            return not row.get("isGolden") and int(row.get("tier") or 1) == tier

        chosen = pool.roll(rng, max_tier=tier, filter_fn=matches)
        if chosen is not None:
            self._grant_chess(inventory, pool, str(chosen))

    @staticmethod
    def _grant_chess(inventory: Inventory, pool: SharedPool, chess_id: str) -> None:
        piece = inventory.add_chess(chess_id, allow_temp=True)
        if piece is not None:
            pool.take(chess_id, 3 if piece.golden else 1, overdraw=True)

    def grow_held_values(self, player: Any, inventory: Inventory) -> dict[int, int]:
        """Advance ``equip_destory_gain_coin`` passbooks held for another round."""

        values = getattr(player, "item_growth", None)
        if not isinstance(values, dict):
            values = {}
            player.item_growth = values
        for item in inventory.all_items():
            raw = self.data.items.get(item.piece_id) or {}
            for buff in raw.get("buffs") or []:
                if not isinstance(buff, dict):
                    continue
                if str(buff.get("key") or "") != "equip_destory_gain_coin":
                    continue
                params = buff.get("bb")
                bb: dict[str, Any] = params if isinstance(params, dict) else {}
                delta = int(bb.get("delta") or 0)
                if delta <= 0:
                    continue
                start = int(bb.get("value") or 0)
                values[item.uid] = values.get(item.uid, start) + delta
        return values

    def layer_caps(self, item_id: str) -> dict[str, int]:
        """Layer caps declared by item ``item_id`` (empty when uncapped)."""

        raw = self.data.items.get(item_id) or {}
        return layer_caps(raw)

    def stack_layers(self, item_id: str, key: str, layers: int) -> int:
        """Clamp ``layers`` of ``key`` to the cap item ``item_id`` declares."""

        return capped_layers(layers, self.layer_caps(item_id).get(key))

    def runtime_buffs(
        self,
        item_id: str,
        *,
        active_bonds: int = 0,
        elapsed_seconds: float = 0.0,
        took_damage: bool = False,
    ) -> dict[str, float]:
        """Return the battle values currently supplied by a stacking item.

        The meta simulator does not run the frame-level battle loop, but it
        does own the item state which is handed to that loop.  Keeping the
        state calculation here prevents the two official layer rules from
        being reduced to coverage metadata:

        * the turbine glove gains one layer per second after deployment and
          loses all layers when its carrier takes damage;
        * the mercenary tag counts active bonds, with at most ``max_layer``.

        Non-stacking numeric item fields are returned unchanged.  Layer
        control fields are deliberately omitted from the result.
        """

        raw = self.data.items.get(item_id) or {}
        bb = _item_blackboard(raw)
        result: dict[str, float] = {
            key: float(value)
            for key, value in bb.items()
            if key not in LAYER_CAP_KEYS
            and key not in {"key"}
            and isinstance(value, (int, float))
            and not isinstance(value, bool)
        }
        if "atk_speed_layer_max" in self.layer_caps(item_id):
            layers = 0 if took_damage else max(0, int(elapsed_seconds))
            layers = self.stack_layers(item_id, "atk_speed_layer_max", layers)
            attack_speed = float(bb.get("attack_speed") or 0.0)
            result["attack_speed"] = attack_speed * layers
        elif "max_layer" in self.layer_caps(item_id):
            layers = self.stack_layers(item_id, "max_layer", active_bonds)
            for key in ("atk", "hp"):
                if key in bb and isinstance(bb[key], (int, float)):
                    result[key] = float(bb[key]) * layers
        return result

    def garrison_refresh_layers(self, garrison_id: str, refreshes: int) -> int:
        """Calculate capped bond layers granted by a garrison this round."""

        raw = self.data.garrisons.get(garrison_id) or {}
        bb = raw.get("bb")
        if not isinstance(bb, dict):
            return 0
        multiplier = bb.get("multiplier")
        if not isinstance(multiplier, (int, float)) or isinstance(multiplier, bool):
            return 0
        return capped_layers(
            max(0, int(refreshes)) * int(multiplier),
            layer_caps(raw).get("max_layer"),
        )

    def prep_end_layers(self, player: Any, inventory: Inventory) -> list[tuple[str, int]]:
        """Equipped ``prep_end_act_bond`` items add layers to the carrier's active bonds."""

        grants: list[tuple[str, int]] = []
        for chess in inventory.all_chess():
            bonds = [
                str(bond)
                for bond in ((self.data.chess.get(chess.piece_id) or {}).get("bonds") or [])
            ]
            if not bonds:
                continue
            for item_id in chess.items:
                raw = self.data.items.get(item_id) or {}
                if not isinstance(raw, dict) or raw.get("kind") == "consume_on_equip":
                    continue
                for buff in raw.get("buffs") or []:
                    if not isinstance(buff, dict):
                        continue
                    if str(buff.get("key") or "") != "prep_end_act_bond":
                        continue
                    params = buff.get("bb")
                    count = int((params or {}).get("count") or 1) if isinstance(params, dict) else 1
                    for bond in bonds:
                        grants.append((bond, max(1, count)))
        return grants

    def unequip(
        self,
        inventory: Inventory,
        operator_uid: int,
        item_id: str,
    ) -> bool:
        return inventory.unequip(operator_uid, item_id)

    def merge(self, inventory: Inventory) -> Piece | None:
        groups: dict[str, list[Piece]] = {}
        for item in inventory.all_items():
            if item in inventory.temp:
                continue
            raw = self.data.items.get(item.piece_id) or {}
            if not raw.get("mergeable") or raw.get("isGolden"):
                continue
            base = str(raw.get("baseId") or item.piece_id)
            groups.setdefault(base, []).append(item)
        for items in groups.values():
            if len(items) < 2:
                continue
            first = items[0]
            raw = self.data.items.get(first.piece_id) or {}
            golden_id = raw.get("upgradeChessId") or raw.get("goldenId")
            if not isinstance(golden_id, str) or golden_id not in self.data.items:
                continue
            for item in items[:2]:
                inventory.remove(item.uid)
            return inventory.add_item(golden_id, allow_temp=True)
        return None
