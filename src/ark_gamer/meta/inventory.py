"""Hand, bench, equipment and overflow inventory."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from ..data.stronghold_data import StrongholdData
from .pool import base_chess_id, is_golden, merge_chess_id

PieceKind = Literal["chess", "item", "token"]


@dataclass
class Piece:
    uid: int
    kind: PieceKind
    piece_id: str
    golden: bool = False
    items: list[str] = field(default_factory=list)
    location: str = "hand"
    slot: int = 0

    @property
    def is_chess(self) -> bool:
        return self.kind == "chess"


class Inventory:
    """A player's hand (10), equipment row (5), board and overflow temp."""

    def __init__(
        self,
        data: StrongholdData,
        *,
        hand_size: int = 10,
        equipment_size: int = 5,
        board_size: int = 8,
    ) -> None:
        self.data = data
        self.hand: list[Piece | None] = [None] * max(0, hand_size)
        self.equipment: list[Piece | None] = [None] * max(0, equipment_size)
        self.temp: list[Piece] = []
        self.temp_deadline: float | None = None
        self.board: dict[str, Piece] = {}
        self.board_size = max(1, board_size)
        self._uid = 1

    @property
    def hand_count(self) -> int:
        return sum(1 for piece in self.hand if piece is not None)

    @property
    def equipment_count(self) -> int:
        return sum(1 for piece in self.equipment if piece is not None)

    @property
    def hand_full(self) -> bool:
        return all(piece is not None for piece in self.hand)

    def _next_uid(self) -> int:
        uid = self._uid
        self._uid += 1
        return uid

    def _free_slot(self, row: list[Piece | None]) -> int | None:
        for index, piece in enumerate(row):
            if piece is None:
                return index
        return None

    def add_chess(self, chess_id: str, *, allow_temp: bool = False) -> Piece | None:
        golden = is_golden(self.data, chess_id)
        piece = Piece(
            uid=self._next_uid(),
            kind="chess",
            piece_id=chess_id,
            golden=golden,
        )
        slot = self._free_slot(self.hand)
        if slot is None:
            if allow_temp:
                piece.location = "temp"
                self.temp.append(piece)
                return piece
            return None
        piece.slot = slot
        self.hand[slot] = piece
        if not golden:
            merged = self._try_merge(piece)
            if merged is not None:
                return merged
        return piece

    def _try_merge(self, piece: Piece) -> Piece | None:
        base = base_chess_id(self.data, piece.piece_id)
        same = [
            item
            for item in self.hand
            if item is not None
            and item.is_chess
            and not item.golden
            and base_chess_id(self.data, item.piece_id) == base
        ]
        if len(same) < 3:
            return None
        golden_id = merge_chess_id(self.data, piece.piece_id)
        if golden_id is None:
            return None
        first_slot = min(item.slot for item in same)
        for item in same:
            self.hand[item.slot] = None
        merged = Piece(
            uid=self._next_uid(),
            kind="chess",
            piece_id=golden_id,
            golden=True,
            location="hand",
            slot=first_slot,
        )
        self.hand[first_slot] = merged
        return merged

    def add_item(
        self,
        item_id: str,
        *,
        allow_temp: bool = True,
        due_at: float | None = None,
    ) -> Piece | None:
        piece = Piece(uid=self._next_uid(), kind="item", piece_id=item_id)
        slot = self._free_slot(self.equipment)
        if slot is not None:
            piece.slot = slot
            piece.location = "equipment"
            self.equipment[slot] = piece
            return piece
        slot = self._free_slot(self.hand)
        if slot is not None:
            piece.slot = slot
            self.hand[slot] = piece
            return piece
        if allow_temp:
            piece.location = "temp"
            self.temp.append(piece)
            if due_at is not None:
                self.temp_deadline = max(self.temp_deadline or 0.0, due_at)
            return piece
        return None

    def find(self, uid: int) -> Piece | None:
        for piece in self.hand:
            if piece is not None and piece.uid == uid:
                return piece
        for piece in self.equipment:
            if piece is not None and piece.uid == uid:
                return piece
        for piece in self.temp:
            if piece.uid == uid:
                return piece
        for piece in self.board.values():
            if piece.uid == uid:
                return piece
        return None

    def remove(self, uid: int) -> Piece | None:
        piece = self.find(uid)
        if piece is None:
            return None
        if piece.location == "hand":
            self.hand[piece.slot] = None
        elif piece.location == "equipment":
            self.equipment[piece.slot] = None
        elif piece.location == "temp":
            self.temp = [item for item in self.temp if item.uid != uid]
        elif piece.location == "board":
            board_key = next(
                (key for key, item in self.board.items() if item.uid == uid),
                "",
            )
            self.board.pop(board_key, None)
        return piece

    def move_to_board(self, uid: int, tile_key: str) -> bool:
        if len(self.board) >= self.board_size or tile_key in self.board:
            return False
        piece = self.find(uid)
        if piece is None or not piece.is_chess:
            return False
        self.remove(uid)
        piece.location = "board"
        self.board[tile_key] = piece
        return True

    def move_to_hand(self, uid: int) -> bool:
        piece = self.find(uid)
        if piece is None:
            return False
        slot = self._free_slot(self.hand)
        if slot is None:
            return False
        self.remove(uid)
        piece.location = "hand"
        piece.slot = slot
        self.hand[slot] = piece
        return True

    def equip(self, item_uid: int, operator_uid: int) -> bool:
        item = self.find(item_uid)
        operator = self.find(operator_uid)
        if item is None or operator is None or item.kind != "item" or not operator.is_chess:
            return False
        if len(operator.items) >= 1:
            return False
        self.remove(item_uid)
        operator.items.append(item.piece_id)
        return True

    def unequip(self, operator_uid: int, item_id: str) -> bool:
        operator = self.find(operator_uid)
        if operator is None or item_id not in operator.items:
            return False
        operator.items.remove(item_id)
        return self.add_item(item_id, allow_temp=True) is not None

    def clear_temp_due(self) -> list[Piece]:
        due = list(self.temp)
        self.temp.clear()
        self.temp_deadline = None
        return due

    def expire_temp(self, now: float) -> list[Piece]:
        if self.temp_deadline is None or now + 1e-9 < self.temp_deadline:
            return []
        return self.clear_temp_due()

    def all_chess(self) -> list[Piece]:
        result = [piece for piece in self.hand if piece is not None and piece.is_chess]
        result.extend(piece for piece in self.board.values() if piece.is_chess)
        return result

    def all_items(self) -> list[Piece]:
        result = [piece for piece in self.equipment if piece is not None and piece.kind == "item"]
        result.extend(piece for piece in self.hand if piece is not None and piece.kind == "item")
        result.extend(piece for piece in self.temp if piece.kind == "item")
        return result
