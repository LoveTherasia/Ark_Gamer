"""Multiplayer room, seats, ready checks, version vote and spectators."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Seat:
    player_id: str
    name: str = ""
    is_bot: bool = False
    ready: bool = False
    connected: bool = True
    spectator: bool = False
    last_seen: float = 0.0


@dataclass
class Room:
    room_id: str
    host_id: str
    version: str = "act3autochess@V3_1"
    mode_id: str = "mode_single_5"
    seed: int = 1
    status: str = "LOBBY"
    max_seats: int = 4
    seats: list[Seat] = field(default_factory=list)
    spectators: list[str] = field(default_factory=list)
    version_votes: dict[str, str] = field(default_factory=dict)
    started_at: float = 0.0

    def seat(self, player_id: str) -> Seat | None:
        return next((seat for seat in self.seats if seat.player_id == player_id), None)

    def add_seat(
        self,
        player_id: str,
        *,
        name: str = "",
        is_bot: bool = False,
        spectator: bool = False,
    ) -> bool:
        if self.status != "LOBBY":
            return False
        if spectator:
            if player_id not in self.spectators:
                self.spectators.append(player_id)
            return True
        if self.seat(player_id) is not None:
            return True
        if len(self.seats) >= self.max_seats:
            return False
        self.seats.append(Seat(player_id, name=name, is_bot=is_bot))
        return True

    def remove_seat(self, player_id: str) -> bool:
        seat = self.seat(player_id)
        if seat is None:
            return False
        if player_id == self.host_id and self.status != "LOBBY":
            return False
        self.seats.remove(seat)
        self.version_votes.pop(player_id, None)
        if player_id == self.host_id and self.seats:
            self.host_id = self.seats[0].player_id
        return True

    def set_ready(self, player_id: str, ready: bool = True) -> bool:
        seat = self.seat(player_id)
        if seat is None or self.status != "LOBBY":
            return False
        seat.ready = ready
        return True

    def vote_version(self, player_id: str, version: str) -> bool:
        if self.seat(player_id) is None or self.status != "LOBBY":
            return False
        self.version_votes[player_id] = version
        counts: dict[str, int] = {}
        for value in self.version_votes.values():
            counts[value] = counts.get(value, 0) + 1
        winner = max(counts, key=lambda value: (counts[value], value))
        if counts[winner] > len(self.seats) / 2:
            self.version = winner
        return True

    def can_start(self) -> bool:
        return (
            self.status == "LOBBY"
            and bool(self.seats)
            and all(seat.ready or seat.is_bot for seat in self.seats)
        )

    def start(self, now: float = 0.0) -> bool:
        if not self.can_start():
            return False
        self.status = "PLAYING"
        self.started_at = now
        return True

    def finish(self) -> None:
        if self.status == "PLAYING":
            self.status = "RESULT"

    def reconnect(self, player_id: str, now: float) -> bool:
        seat = self.seat(player_id)
        if seat is None:
            return False
        if now - seat.last_seen > 600:
            return False
        seat.connected = True
        return True

    def to_public(self) -> dict[str, Any]:
        return {
            "roomId": self.room_id,
            "hostId": self.host_id,
            "version": self.version,
            "mode": self.mode_id,
            "seed": self.seed,
            "status": self.status,
            "seats": [
                {
                    "playerId": seat.player_id,
                    "name": seat.name,
                    "isBot": seat.is_bot,
                    "ready": seat.ready,
                    "connected": seat.connected,
                }
                for seat in self.seats
            ],
            "spectators": list(self.spectators),
        }


class RoomManager:
    def __init__(self) -> None:
        self.rooms: dict[str, Room] = {}
        self._next_id = 1

    def create(
        self,
        host_id: str,
        *,
        version: str = "act3autochess@V3_1",
        mode_id: str = "mode_single_5",
        seed: int = 1,
        max_seats: int = 4,
    ) -> Room:
        room = Room(
            room_id=f"room-{self._next_id}",
            host_id=host_id,
            version=version,
            mode_id=mode_id,
            seed=seed,
            max_seats=max_seats,
        )
        self._next_id += 1
        room.add_seat(host_id, name=host_id)
        self.rooms[room.room_id] = room
        return room

    def get(self, room_id: str) -> Room | None:
        return self.rooms.get(room_id)

    def join(self, room_id: str, player_id: str, name: str = "") -> bool:
        room = self.rooms.get(room_id)
        return room.add_seat(player_id, name=name) if room is not None else False

    def join_spectator(self, room_id: str, player_id: str) -> bool:
        room = self.rooms.get(room_id)
        return room.add_seat(player_id, spectator=True) if room is not None else False
