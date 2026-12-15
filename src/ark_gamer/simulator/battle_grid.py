"""Battle-grid terrain and route paths.

The official data carries each stage's tile map plus precomputed ground paths
(``groundPaths`` / ``groundPathsWithDevices``).  This module exposes those as a
small grid object and provides a 4-direction SPFA-style fallback for routes the
data does not precompute.

It is intentionally independent of the battle loop: route expansion and tests
can use it before the engine grows continuous positions.

Enemy ``BuildBridge`` metadata is retained on the grid so callers can apply
the same temporary-passability and cadence rules as the deterministic runtime.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass
from typing import Any

from ..errors import DataValidationError


@dataclass(frozen=True)
class BattleTile:
    glyph: str
    tile_key: str
    height: str
    buildable: str
    ground_passable: bool
    fly_passable: bool
    special: Any = None
    bb: dict[str, Any] | None = None


@dataclass(frozen=True)
class BattleGrid:
    stage_id: str
    rows: tuple[str, ...]
    tiles: dict[str, BattleTile]
    ground_paths: dict[str, tuple[tuple[int, int], ...]]
    ground_paths_with_devices: dict[str, tuple[tuple[int, int], ...]]
    devices: tuple[dict[str, Any], ...] = ()

    @classmethod
    def from_stage(cls, stage: dict[str, Any]) -> BattleGrid:
        rows = stage.get("rows")
        raw_tiles = stage.get("tiles")
        if not isinstance(rows, list) or not isinstance(raw_tiles, dict):
            raise DataValidationError("stage is missing rows/tiles")
        tiles = {
            str(glyph): BattleTile(
                glyph=str(glyph),
                tile_key=str(raw.get("tileKey") or ""),
                height=str(raw.get("height") or ""),
                buildable=str(raw.get("buildable") or "NONE").upper(),
                ground_passable=bool(raw.get("groundPassable")),
                fly_passable=bool(raw.get("flyPassable")),
                special=raw.get("special"),
                bb=raw.get("bb") if isinstance(raw.get("bb"), dict) else {},
            )
            for glyph, raw in raw_tiles.items()
            if isinstance(raw, dict)
        }

        def paths(name: str) -> dict[str, tuple[tuple[int, int], ...]]:
            value = stage.get(name)
            if not isinstance(value, dict):
                return {}
            result: dict[str, tuple[tuple[int, int], ...]] = {}
            for key, path in value.items():
                if not isinstance(path, list):
                    continue
                points = tuple(
                    (int(point[0]), int(point[1]))
                    for point in path
                    if isinstance(point, (list, tuple)) and len(point) >= 2
                )
                if points:
                    result[str(key)] = points
            return result

        devices = tuple(device for device in stage.get("devices") or [] if isinstance(device, dict))
        return cls(
            stage_id=str(stage.get("id") or ""),
            rows=tuple(str(row) for row in rows),
            tiles=tiles,
            ground_paths=paths("groundPaths"),
            ground_paths_with_devices=paths("groundPathsWithDevices"),
            devices=devices,
        )

    @property
    def height(self) -> int:
        return len(self.rows)

    @property
    def width(self) -> int:
        return len(self.rows[0]) if self.rows else 0

    def glyph_at(self, row: int, col: int) -> str:
        if row < 0 or row >= self.height or col < 0 or col >= self.width:
            return "#"
        return self.rows[row][col]

    def tile_at(self, row: int, col: int) -> BattleTile:
        glyph = self.glyph_at(row, col)
        return self.tiles.get(glyph) or BattleTile(
            glyph=glyph,
            tile_key="unknown",
            height="HIGH",
            buildable="NONE",
            ground_passable=False,
            fly_passable=False,
        )

    def passable(self, row: int, col: int, *, fly: bool = False) -> bool:
        tile = self.tile_at(row, col)
        return tile.fly_passable if fly else tile.ground_passable

    def deployable(self, row: int, col: int, *, ranged: bool = False) -> bool:
        buildable = self.tile_at(row, col).buildable
        if buildable == "ALL":
            return True
        if buildable == "RANGED":
            return ranged
        if buildable == "MELEE":
            return not ranged
        return False

    def crates(self) -> set[tuple[int, int]]:
        result: set[tuple[int, int]] = set()
        for device in self.devices:
            if device.get("hidden") or device.get("active") is False:
                continue
            if str(device.get("role") or "") != "crate":
                continue
            pos = device.get("pos")
            if isinstance(pos, list) and len(pos) >= 2:
                result.add((int(pos[0]), int(pos[1])))
        return result

    def bridge_devices(self) -> tuple[dict[str, Any], ...]:
        """Return active bridge devices without confusing them with crates."""

        return tuple(
            device
            for device in self.devices
            if not device.get("hidden")
            and device.get("active", True) is not False
            and str(device.get("role") or "").lower() in {"bridge", "buildbridge"}
        )

    def bridge_parameters(self) -> tuple[float, float]:
        """Return ``(duration, time_each_tile)`` from active bridge records."""

        duration = 0.0
        cadence = 0.0
        for device in self.bridge_devices():
            bb = device.get("bb")
            if not isinstance(bb, dict):
                continue
            duration = max(duration, float(bb.get("bridge_duration") or 0.0))
            cadence = max(cadence, float(bb.get("time_each_tile") or 0.0))
        return duration, cadence

    def path_for_route(
        self,
        start: tuple[int, int],
        end: tuple[int, int],
        *,
        fly: bool = False,
    ) -> tuple[tuple[int, int], ...]:
        if fly:
            return (start, end)
        key = f"{start[0]},{start[1]}->{end[0]},{end[1]}"
        official = self.ground_paths_with_devices.get(key) or self.ground_paths.get(key)
        if official:
            return official
        return self.pathfind(start, end)

    def pathfind(
        self,
        start: tuple[int, int],
        end: tuple[int, int],
        *,
        fly: bool = False,
    ) -> tuple[tuple[int, int], ...]:
        """4-direction cost path; crates cost 1000 like the official grid."""

        if start == end:
            return (start,)
        if not self.passable(*start, fly=fly) or not self.passable(*end, fly=fly):
            raise DataValidationError(f"route endpoint is not passable: {start} -> {end}")
        crates = set() if fly else self.crates()
        # Reverse search from the destination, like the official flow field.
        distance: dict[tuple[int, int], int] = {end: 0}
        previous: dict[tuple[int, int], tuple[int, int] | None] = {end: None}
        queue: list[tuple[int, tuple[int, int]]] = [(0, end)]
        while queue:
            cost, point = heapq.heappop(queue)
            if cost != distance.get(point):
                continue
            if point == start:
                break
            row, col = point
            for next_row, next_col in (
                (row + 1, col),
                (row, col + 1),
                (row - 1, col),
                (row, col - 1),
            ):
                if not self.passable(next_row, next_col, fly=fly):
                    continue
                step = 1000 if (next_row, next_col) in crates else 1
                candidate = cost + step
                next_point = (next_row, next_col)
                if candidate < distance.get(next_point, 1 << 30):
                    distance[next_point] = candidate
                    previous[next_point] = point
                    heapq.heappush(queue, (candidate, next_point))
        if start not in distance:
            raise DataValidationError(f"no route from {start} to {end}")
        path: list[tuple[int, int]] = []
        cursor: tuple[int, int] | None = start
        while cursor is not None:
            path.append(cursor)
            cursor = previous[cursor]
        return tuple(path)
