"""Bond membership, activation, layers and grey/ban rules."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..data.stronghold_data import StrongholdData
from .inventory import Inventory, Piece
from .pool import base_chess_id, is_golden

# Official per-bond layer cap: the client's ``MAX_GARRISON_STACK`` is 999 and
# every gain is clamped to the room left (0 at the cap, never lowered).  This
# is the bond-layer cap; the ``max_stack_cnt`` of the Iberia enemy slow is a
# battle debuff cap and is unrelated.
BOND_LAYER_CAP = 999


@dataclass
class BondState:
    bond_id: str
    count: int = 0
    active: bool = False
    tier: int = 0
    layers: int = 0
    off: bool = False
    harmony: int = 0
    extra_active: bool = False


def _thresholds(raw: dict[str, Any]) -> list[int]:
    thresholds = raw.get("thresholds")
    if isinstance(thresholds, list):
        values = sorted(int(value) for value in thresholds if isinstance(value, (int, float)))
        if values:
            return values
    active_count = raw.get("activeCount")
    return [int(active_count)] if isinstance(active_count, (int, float)) else [2]


def _tier(raw: dict[str, Any], count: int) -> int:
    thresholds = _thresholds(raw)
    if raw.get("thresholdTemplate") == "count_threshold_downward":
        maximum = raw.get("maxCount")
        if isinstance(maximum, (int, float)) and thresholds[0] <= count <= int(maximum):
            return 1
        return 0
    return sum(1 for threshold in thresholds if count >= threshold)


def _extra_count(data: StrongholdData, bond_id: str) -> int:
    """Return the optional upper-tier member threshold for one bond."""

    raw = data.bonds.get(bond_id) or {}
    candidates: list[dict[str, Any]] = [raw]
    effect_id = raw.get("effectId")
    effect = data.effects.get(str(effect_id)) if effect_id else None
    if isinstance(effect, dict):
        candidates.append(effect)
    for record in candidates:
        for buff in record.get("buffs") or []:
            if not isinstance(buff, dict):
                continue
            for values in (buff.get("bb"), buff.get("bbStr")):
                if isinstance(values, dict) and "ex_bond_char_cnt" in values:
                    try:
                        return max(0, int(values["ex_bond_char_cnt"]))
                    except (TypeError, ValueError):
                        continue
        params = record.get("params")
        if isinstance(params, dict) and "ex_bond_char_cnt" in params:
            try:
                return max(0, int(params["ex_bond_char_cnt"]))
            except (TypeError, ValueError):
                continue
    return 0


def _piece_bonds(data: StrongholdData, piece: Piece) -> list[str]:
    raw = data.chess.get(piece.piece_id) or {}
    bonds = [str(bond) for bond in raw.get("bonds") or []]
    for item_id in piece.items:
        item = data.items.get(item_id) or {}
        bond = item.get("giveBondId") if isinstance(item, dict) else None
        if isinstance(bond, str) and bond not in bonds:
            bonds.append(bond)
    return bonds


class BondSystem:
    def __init__(
        self,
        data: StrongholdData,
        *,
        mode_id: str,
        inactive_bonds: set[str] | None = None,
    ) -> None:
        self.data = data
        self.mode_id = mode_id
        mode = (data.config.get("modes") or {}).get(mode_id) or {}
        self.mode = mode
        self.inactive = set(inactive_bonds or mode.get("inactiveBondIds") or [])
        self.bond_ids = sorted(
            str(key)
            for key, raw in data.bonds.items()
            if isinstance(raw, dict) and raw.get("weight", 1) != 0
        )

    def draw_disabled(
        self,
        rng: Any,
        *,
        solo: bool,
        difficulty: str | None = None,
    ) -> dict[str, Any]:
        """Draw the match's disabled bonds; solo returns two core groups."""

        inactive = set(self.inactive)
        eligible = [
            bond_id
            for bond_id in self.bond_ids
            if bond_id not in inactive and isinstance(self.data.bonds.get(bond_id), dict)
        ]
        core = [
            bond_id for bond_id in eligible if (self.data.bonds.get(bond_id) or {}).get("isCore")
        ]
        addon = [bond_id for bond_id in eligible if bond_id not in core]
        bans = (self.data.config.get("bans") or {}).get(
            difficulty or str(self.mode.get("difficulty") or "NORMAL")
        ) or {}
        n_core = int(bans.get("core") or 0)
        n_addon = int(bans.get("addon") or 0)
        groups: list[list[str]] = []
        if solo and len(core) >= 2:
            shuffled = list(core)
            rng.shuffle(shuffled)
            half = len(shuffled) // 2
            groups = [shuffled[:half], shuffled[half : half * 2]]
            drawn = list(addon)
            rng.shuffle(drawn)
            drawn = drawn[:n_addon]
        else:
            shuffled_core = list(core)
            rng.shuffle(shuffled_core)
            shuffled_addon = list(addon)
            rng.shuffle(shuffled_addon)
            drawn = shuffled_core[:n_core] + shuffled_addon[:n_addon]
        return {
            "drawn": sorted(drawn),
            "groups": groups,
            "inactive": sorted(inactive),
            "banned": sorted(self.banned_chess(set(drawn) | inactive)),
        }

    def compute(
        self,
        inventory: Inventory,
        layers: dict[str, int] | None = None,
        *,
        include_hand: bool = True,
        count_bonus: dict[str, int] | None = None,
    ) -> dict[str, BondState]:
        layers = layers or {}
        bonus = count_bonus or {}
        board = [piece for piece in inventory.board.values() if piece.is_chess]
        hand = [piece for piece in inventory.hand if piece is not None and piece.is_chess]
        board_members: dict[str, set[str]] = {}
        hand_members: dict[str, set[str]] = {}
        board_variants: dict[str, set[str]] = {}
        golden_on_board = 0
        for piece in board:
            base = base_chess_id(self.data, piece.piece_id)
            golden = is_golden(self.data, piece.piece_id)
            if golden:
                golden_on_board += 1
            for bond in _piece_bonds(self.data, piece):
                board_members.setdefault(bond, set()).add(base)
                board_variants.setdefault(bond, set()).add(f"{base}|{int(golden)}")
        for piece in hand:
            base = base_chess_id(self.data, piece.piece_id)
            for bond in _piece_bonds(self.data, piece):
                hand_members.setdefault(bond, set()).add(base)
        result: dict[str, BondState] = {}
        for bond_id in self.bond_ids:
            raw = self.data.bonds.get(bond_id) or {}
            if bond_id in self.inactive:
                count = len(board_members.get(bond_id, set()))
                if include_hand and raw.get("countMode") == "BOARD_AND_DECK":
                    count = len(
                        board_members.get(bond_id, set()) | hand_members.get(bond_id, set())
                    )
                if count:
                    result[bond_id] = BondState(
                        bond_id=bond_id,
                        count=count,
                        layers=int(layers.get(bond_id, 0)),
                        off=True,
                    )
                continue
            count_mode = str(raw.get("countMode") or "BOARD")
            if (
                count_mode == "BOARD_ALL_CHESS"
                or raw.get("thresholdTemplate") == "count_threshold_upward_golden"
            ):
                count = golden_on_board
            elif count_mode == "BOARD_AND_DECK":
                count = len(
                    board_members.get(bond_id, set())
                    | (hand_members.get(bond_id, set()) if include_hand else set())
                )
            else:
                count = len(board_members.get(bond_id, set()))
            count = max(0, count + int(bonus.get(bond_id, 0)))
            if bond_id == "deputShip":
                variants = len(board_variants.get(bond_id, set())) + int(bonus.get(bond_id, 0))
                thresholds = _thresholds(raw)
                tier = 1 if count > 0 else 0
                for index, threshold in enumerate(thresholds[1:], start=1):
                    if variants >= threshold:
                        tier = index + 1
            else:
                tier = _tier(raw, count)
            result[bond_id] = BondState(
                bond_id=bond_id,
                count=count,
                active=tier >= 1,
                tier=tier,
                layers=int(layers.get(bond_id, 0)),
                extra_active=(
                    _extra_count(self.data, bond_id) > 0
                    and count >= _extra_count(self.data, bond_id)
                ),
            )
        # 调和: +1 to core bonds with a real board member while 调和 itself is active.
        harmony = result.get("maniShip")
        if harmony is not None and harmony.active:
            for bond_id, state in result.items():
                raw = self.data.bonds.get(bond_id) or {}
                if bond_id == "maniShip" or not raw.get("isCore"):
                    continue
                if board_members.get(bond_id):
                    state.count += 1
                    state.harmony = 1
                    state.tier = _tier(raw, state.count)
                    state.active = state.tier >= 1
        return result

    def add_layers(
        self,
        layers: dict[str, int],
        bond_id: str,
        count: int,
        *,
        require_active: bool = False,
        active: bool = False,
        cap: int = BOND_LAYER_CAP,
    ) -> int:
        if require_active and not active:
            return 0
        if bond_id not in self.data.bonds or count <= 0:
            return 0
        before = int(layers.get(bond_id, 0))
        # ``cap <= 0`` means unlimited, matching the reference helper.
        limit = cap if cap > 0 else before + int(count)
        room = max(0, limit - before)
        added = min(room, int(count))
        if added:
            layers[bond_id] = before + added
        return added

    def banned_chess(self, disabled_bonds: set[str]) -> set[str]:
        banned: set[str] = set()
        for chess_id, raw in self.data.chess.items():
            if not isinstance(raw, dict) or not raw.get("visible"):
                continue
            bonds = [str(bond) for bond in raw.get("bonds") or []]
            if bonds and all(bond in disabled_bonds for bond in bonds):
                banned.add(chess_id)
        return banned
