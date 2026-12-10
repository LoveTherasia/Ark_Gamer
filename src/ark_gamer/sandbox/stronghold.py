"""Stronghold observation mapping and action translation.

Verified against yuzelingsha/stronghold-mcp on 2026-11-22:

* observation tool: ``stronghold_observe`` (``detail="full"``)
* action tool: ``stronghold_action`` with ``{type, fields, waitForReply}``
* action wire format: ``g.buy {slot}``, ``g.move {uid, to, dir}``,
  ``g.ready {ready}``, ...

The mapper is deliberately tolerant about optional fields, but it never invents
values that affect a decision. Missing information is recorded in
``GameState.missing_fields`` and lowers confidence.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from ..errors import DataValidationError, StrongholdActionError, StrongholdError
from ..schemas.action import (
    Action,
    BuyAction,
    DeployAction,
    EndPreparationAction,
    EquipAction,
    LevelUpAction,
    MoveAction,
    RefreshAction,
    RetreatAction,
    SellAction,
)
from ..schemas.common import (
    BoardSpec,
    DeployableTiles,
    Direction,
    GridPosition,
    Phase,
    PlayerState,
    SourceKind,
    StrategyState,
)
from ..schemas.state import (
    BondState,
    EquipmentState,
    GameState,
    PieceState,
    ShopOffer,
    WaveEnemy,
    WaveSpec,
)
from ..simulator.enemy_generator import seed_from_battle_id

DEFAULT_STRONGHOLD_BOARD = BoardSpec.from_inclusive_region(9, 12, 2, 10)


class ToolTransport(Protocol):
    async def call_tool(self, name: str, arguments: Mapping[str, Any]) -> Any: ...

    async def list_tools(self) -> list[str]: ...

    async def close(self) -> None: ...


@dataclass(frozen=True)
class StrongholdToolNames:
    connect: str = "stronghold_connect"
    disconnect: str = "stronghold_disconnect"
    observe: str = "stronghold_observe"
    action: str = "stronghold_action"
    protocol: str = "stronghold_protocol"
    state: str = "stronghold_state"


@dataclass(frozen=True)
class WireAction:
    type: str
    fields: dict[str, Any] = field(default_factory=dict)

    def as_tool_arguments(self) -> dict[str, Any]:
        return {"type": self.type, "fields": self.fields, "waitForReply": True}


class StrongholdAdapter:
    """Small async adapter around an MCP transport.

    The transport is injected so the mapper and action translation stay testable
    without a live game server.
    """

    def __init__(
        self,
        transport: ToolTransport,
        *,
        tools: StrongholdToolNames | None = None,
        include_raw: bool = False,
    ) -> None:
        self.transport = transport
        self.tools = tools or StrongholdToolNames()
        self.include_raw = include_raw

    async def connect(self, name: str | None = None) -> Any:
        arguments: dict[str, Any] = {}
        if name:
            arguments["name"] = name
        return _ensure_ok(await self.transport.call_tool(self.tools.connect, arguments))

    async def disconnect(self) -> Any:
        return _ensure_ok(await self.transport.call_tool(self.tools.disconnect, {}))

    async def observe(self, *, detail: str = "full", resync: bool = True) -> GameState:
        arguments: dict[str, Any] = {"detail": detail}
        if resync:
            arguments["resync"] = True
        result = await self.transport.call_tool(self.tools.observe, arguments)
        raw = _unwrap_tool_result(result)
        return map_stronghold_observation(raw, include_raw=self.include_raw)

    async def act(self, action: Action) -> Any:
        wire = to_stronghold_action(action)
        result = await self.transport.call_tool(self.tools.action, wire.as_tool_arguments())
        return _ensure_ok(_unwrap_tool_result(result))

    async def protocol(self) -> Any:
        return _ensure_ok(await self.transport.call_tool(self.tools.protocol, {}))

    async def list_tools(self) -> list[str]:
        return await self.transport.list_tools()


def to_stronghold_action(action: Action) -> WireAction:
    """Translate the unified action into stronghold-mcp's wire action."""

    if isinstance(action, BuyAction):
        return WireAction("g.buy", {"slot": action.slot})
    if isinstance(action, SellAction):
        _require_uid(action.piece_uid, "sell")
        return WireAction("g.sell", {"uid": action.piece_uid})
    if isinstance(action, RefreshAction):
        return WireAction("g.refresh", {})
    if isinstance(action, LevelUpAction):
        return WireAction("g.levelUp", {})
    if isinstance(action, EquipAction):
        _require_uid(action.item_uid, "equip.item_uid")
        _require_uid(action.target_uid, "equip.target_uid")
        return WireAction(
            "g.equip",
            {"itemUid": action.item_uid, "targetUid": action.target_uid},
        )
    if isinstance(action, (DeployAction, MoveAction)):
        _require_uid(action.piece_uid, action.kind)
        if action.direction is Direction.UNKNOWN:
            raise StrongholdActionError(f"{action.kind} requires a cardinal direction")
        return WireAction(
            "g.move",
            {
                "uid": action.piece_uid,
                "to": {
                    "area": "board",
                    "row": action.position.row,
                    "col": action.position.col,
                },
                "dir": action.direction.value.upper(),
            },
        )
    if isinstance(action, RetreatAction):
        _require_uid(action.piece_uid, "retreat")
        if action.hand_index is None:
            raise StrongholdActionError("retreat needs a hand_index for stronghold")
        return WireAction(
            "g.move",
            {
                "uid": action.piece_uid,
                "to": {"area": "hand", "idx": action.hand_index},
            },
        )
    if isinstance(action, EndPreparationAction):
        return WireAction("g.ready", {"ready": True})
    raise StrongholdActionError(f"unsupported action: {type(action).__name__}")


def _require_uid(uid: int | None, label: str) -> None:
    if uid is None:
        raise StrongholdActionError(
            f"{label} needs a sandbox piece/item uid; map the latest observation first"
        )


def map_stronghold_observation(
    raw: Mapping[str, Any],
    *,
    include_raw: bool = False,
    source: SourceKind = SourceKind.SANDBOX,
) -> GameState:
    obs = _unwrap_tool_result(raw)
    if not isinstance(obs, Mapping):
        raise StrongholdError("stronghold observation is not an object")
    if "unchanged" in obs:
        raise StrongholdError(
            "incremental observations are not supported by the unified mapper; "
            "request a full observation (detail='full', no since)"
        )
    if isinstance(obs.get("observation"), Mapping):
        obs = obs["observation"]  # tolerate a thin wrapper

    me = _as_dict(obs.get("me"))
    missing: list[str] = []

    field = _as_dict(obs.get("field"))
    board = _parse_board(field, missing)
    deployable = _map_deployable(field)
    hand = [
        piece
        for piece in (
            _map_piece(item, deployed=False, missing=missing) for item in _as_list(obs.get("hand"))
        )
        if piece is not None
    ]
    board_pieces = [
        piece
        for piece in (
            _map_piece(item, deployed=True, missing=missing) for item in _as_list(obs.get("board"))
        )
        if piece is not None
    ]

    player_id = _first_str(me, ("playerId", "player_id", "id"))
    life = _first_int(me, ("lp", "hp", "life"))
    players = _map_players(obs.get("players"), player_id)
    if life is None:
        self_player = next((player for player in players if player.is_self), None)
        life = self_player.hp if self_player else None

    gold = _first_int(me, ("funds", "gold", "money"))
    if gold is None:
        gold = 0
        missing.append("me.funds")

    phase = _parse_phase(obs.get("phase"))
    if phase is Phase.UNKNOWN:
        missing.append("phase")

    shop = _map_shop(obs.get("shop"), missing)
    bonds = _map_bonds(obs.get("bonds"), missing)
    inventory = [*_as_list(obs.get("hand")), *_as_list(obs.get("temp"))]
    equipment = _map_equipment(
        obs.get("items") or obs.get("equipment") or me.get("items"),
        hand + board_pieces,
        raw_inventory=inventory,
    )
    waves = _map_waves(obs.get("next_enemies"), _first_int(obs, ("round",), 0) or 0)
    setup = _as_dict(obs.get("setup"))
    strategy = _map_strategy(
        obs.get("band") or obs.get("strategy") or setup.get("band") or me.get("band")
    )

    if not field:
        missing.append("field")
    elif not deployable.all_tiles():
        missing.append("field.deploy_tiles")
    if "bonds" not in obs:
        missing.append("bonds")
    if "shop" not in obs:
        missing.append("shop")

    deploy_count = _first_int(me, ("deploy_count", "deployCount"))
    if deploy_count is None:
        deploy_count = len(board_pieces)
    deploy_limit = _first_int(me, ("deploy_cap", "deployCap", "deploy_limit", "deployLimit"))

    confidence = max(0.3, 1.0 - 0.05 * len(set(missing)))
    room = _as_dict(obs.get("room"))
    room_version = _first_str(room, ("version", "dataVersion", "data_version"))
    room_id = _first_str(room, ("roomId", "room_id", "id", "code"))
    mode_id = (
        _first_str(room, ("modeId", "mode_id", "mode"))
        or _first_str(setup, ("modeId", "mode_id", "mode"))
        or _first_str(obs, ("modeId", "mode_id", "mode"))
        or ""
    )
    if room and not room_version:
        missing.append("room.version")
    data_version = (
        room_version
        or _first_str(setup, ("dataVersion", "data_version", "version"))
        or _first_str(obs, ("data_version", "dataVersion"))
        or "unknown"
    )
    battle = _as_dict(obs.get("battle"))
    last_result = _as_dict(battle.get("lastResult"))
    battle_id = _first_str(last_result, ("battleId", "battle_id"))
    match_seed: int | None = None
    if battle_id:
        try:
            match_seed = seed_from_battle_id(battle_id)
        except DataValidationError:
            match_seed = None

    return GameState(
        data_version=data_version,
        room_id=room_id or "",
        room_version=room_version or "",
        mode_id=mode_id,
        battle_id=battle_id or "",
        match_seed=match_seed,
        source=source,
        phase=phase,
        round=_first_int(obs, ("round",), 0) or 0,
        seconds_left=_first_float(obs, ("seconds_left", "secondsLeft")),
        gold=gold,
        level=_first_int(me, ("level",), 1) or 1,
        life=life,
        max_life=_first_int(me, ("max_lp", "maxLp", "max_life")),
        deploy_count=deploy_count,
        deploy_limit=deploy_limit,
        refresh_cost=_first_int(me, ("refresh_price", "refreshPrice")),
        level_up_cost=_first_int(me, ("upgrade_price", "upgradePrice")),
        max_level=_first_int(me, ("max_level", "maxLevel")),
        free_refreshes=_first_int(me, ("free_refreshes", "freeRefreshes")),
        can_ready=(me.get("can_ready") if isinstance(me.get("can_ready"), bool) else None),
        hand_free=_first_int(obs, ("hand_free",)),
        board=board,
        deployable=deployable,
        shop=shop,
        hand=hand,
        board_pieces=board_pieces,
        bonds=bonds,
        equipment=equipment,
        strategy=strategy,
        players=players,
        waves=waves,
        current_wave=0,
        observed_at=datetime.now(UTC),
        revision=_first_int(obs, ("rev", "revision")),
        confidence=confidence,
        missing_fields=sorted(set(missing)),
        raw=dict(obs) if include_raw else {},
    )


def _parse_board(field_value: Any, missing: list[str]) -> BoardSpec:
    field = _as_dict(field_value)
    region = field.get("region")
    if isinstance(region, (list, tuple)) and len(region) == 4:
        try:
            return BoardSpec.from_inclusive_region(*(int(value) for value in region))
        except (TypeError, ValueError):
            missing.append("field.region")
    if isinstance(region, Mapping):
        values = [region.get(key) for key in ("r0", "r1", "c0", "c1")]
        if all(value is not None for value in values):
            try:
                return BoardSpec.from_inclusive_region(*(int(value) for value in values))
            except (TypeError, ValueError):
                missing.append("field.region")
        row_bounds = region.get("rows")
        col_bounds = region.get("cols")
        if (
            isinstance(row_bounds, (list, tuple))
            and isinstance(col_bounds, (list, tuple))
            and len(row_bounds) == 2
            and len(col_bounds) == 2
        ):
            try:
                return BoardSpec.from_inclusive_region(
                    int(row_bounds[0]),
                    int(row_bounds[1]),
                    int(col_bounds[0]),
                    int(col_bounds[1]),
                )
            except (TypeError, ValueError):
                missing.append("field.region")
        try:
            return BoardSpec(
                rows=int(region["rows"]),
                cols=int(region["cols"]),
                row_offset=int(region.get("row_offset", 0)),
                col_offset=int(region.get("col_offset", 0)),
            )
        except (KeyError, TypeError, ValueError):
            missing.append("field.region")
    if field.get("rows") is not None and field.get("cols") is not None:
        try:
            return BoardSpec(
                rows=int(field["rows"]),
                cols=int(field["cols"]),
                row_offset=int(field.get("row_offset", field.get("rowOffset", 0))),
                col_offset=int(field.get("col_offset", field.get("colOffset", 0))),
            )
        except (TypeError, ValueError):
            missing.append("field.region")

    tiles = _as_list(
        field.get("deploy_tiles")
        or field.get("deployTiles")
        or field.get("deploy_melee")
        or field.get("deployMelee")
    )
    positions = [
        position for position in (_parse_position({"tile": tile}) for tile in tiles) if position
    ]
    if positions:
        return BoardSpec.from_inclusive_region(
            min(position.row for position in positions),
            max(position.row for position in positions),
            min(position.col for position in positions),
            max(position.col for position in positions),
        )
    if field_value:
        missing.append("field.region")
    return DEFAULT_STRONGHOLD_BOARD


def _map_deployable(field: Mapping[str, Any]) -> DeployableTiles:
    melee = _parse_tiles(field.get("deploy_melee") or field.get("deployMelee"))
    ranged_only = _parse_tiles(field.get("deploy_ranged_only") or field.get("deployRangedOnly"))
    return DeployableTiles(melee=melee, ranged_only=ranged_only)


def _parse_tiles(raw: Any) -> list[GridPosition]:
    result: list[GridPosition] = []
    for entry in _as_list(raw):
        position = _parse_position(entry if isinstance(entry, Mapping) else {"tile": entry})
        if position is not None:
            result.append(position)
    return result


def _map_piece(
    item: Any,
    *,
    deployed: bool,
    missing: list[str],
) -> PieceState | None:
    data = _as_dict(item)
    if not data:
        return None
    kind = (_first_str(data, ("kind",)) or "chess").lower()
    if kind != "chess":
        return None
    uid = _first_int(data, ("uid", "pieceUid", "piece_uid"))
    operator_id = _first_str(
        data, ("id", "operatorId", "operator_id", "chessId", "chess")
    ) or _first_str(data, ("name",))
    if not operator_id:
        missing.append("piece.operator_id")
        return None

    position = _parse_position(data)
    direction_value = data.get("dir") or data.get("direction")
    direction = _parse_direction(direction_value) if deployed else None
    if deployed and direction is None:
        direction = Direction.UNKNOWN
        missing.append("board.direction")
    if deployed and position is None:
        missing.append("board.position")
        return None

    position_type = _first_str(
        data, ("pos", "position", "positionType", "position_type", "posType")
    )
    position_type = position_type.upper() if position_type else None

    tags = _string_list(data.get("tags"))
    for key in ("class", "profession", "prof", "branch"):
        value = data.get(key)
        if isinstance(value, str) and value:
            tags.append(value)
    if position_type:
        tags.append(position_type)
    for value in _string_list(data.get("bonds")):
        tags.append(value)

    equipment_ids: list[str] = []
    for entry in _as_list(data.get("items")):
        if isinstance(entry, str):
            equipment_ids.append(entry)
        elif isinstance(entry, Mapping):
            item_id = _first_str(entry, ("id", "itemId", "equipmentId", "equipment_id"))
            if item_id:
                equipment_ids.append(item_id)

    golden = bool(data.get("golden", False))
    elite = _first_int(data, ("elite", "eliteLevel", "elite_level"), 0) or 0
    if golden and elite < 1:
        elite = 1

    return PieceState(
        uid=uid,
        slot=_first_int(data, ("slot",)),
        kind=kind,
        operator_id=operator_id,
        name=_first_str(data, ("name",)) or operator_id,
        cost=_first_int(data, ("cost", "price"), 0) or 0,
        rarity=_first_int(data, ("tier", "rarity", "grade", "stars")),
        elite=elite,
        golden=golden,
        position_type=position_type,
        tags=sorted(set(tags)),
        equipment_ids=equipment_ids,
        position=position if deployed else None,
        direction=direction,
    )


def _map_shop(raw: Any, missing: list[str]) -> list[ShopOffer]:
    offers: list[ShopOffer] = []
    for index, entry in enumerate(_as_list(raw)):
        data = _as_dict(entry)
        if not data or data.get("empty"):
            continue
        operator_id = _first_str(
            data, ("id", "operatorId", "operator_id", "chessId", "chess")
        ) or _first_str(data, ("name",))
        if not operator_id:
            missing.append("shop.operator_id")
            continue
        cost = _first_int(data, ("price", "cost"), 0)
        if cost is None:
            cost = 0
            missing.append("shop.cost")
        tags = _string_list(data.get("tags"))
        for key in ("class", "profession", "prof", "pos"):
            value = data.get(key)
            if isinstance(value, str) and value:
                tags.append(value)
        tags.extend(_string_list(data.get("bonds")))
        offers.append(
            ShopOffer(
                slot=_first_int(data, ("slot",), index) or index,
                kind=(_first_str(data, ("kind",)) or "chess").lower(),
                operator_id=operator_id,
                name=_first_str(data, ("name",)) or operator_id,
                cost=max(0, cost),
                rarity=_first_int(data, ("tier", "rarity", "grade", "stars")),
                tags=sorted(set(tags)),
                available=not bool(data.get("sold", False)) and bool(data.get("available", True)),
            )
        )
    return offers


def _map_bonds(raw: Any, missing: list[str]) -> list[BondState]:
    bonds: list[BondState] = []
    for entry in _as_list(raw):
        data = _as_dict(entry)
        if not data:
            continue
        bond_id = _first_str(data, ("id", "bondId", "bond_id"))
        if not bond_id:
            missing.append("bonds.bond_id")
            continue
        layers = _first_int(data, ("layers", "layer", "stacks"), 0)
        if layers is None:
            layers = 0
            missing.append("bonds.layers")
        bonds.append(
            BondState(
                bond_id=bond_id,
                name=_first_str(data, ("bond", "name")) or bond_id,
                layers=max(0, layers),
                count=_first_int(data, ("count", "members")),
                active=(data.get("active") if isinstance(data.get("active"), bool) else None),
                thresholds=[
                    value
                    for value in (
                        _threshold_value(item)
                        for item in _as_list(
                            data.get("thresholds") or data.get("levels") or data.get("tiers")
                        )
                    )
                    if value is not None
                ],
                disabled=bool(
                    data.get("disabled")
                    or data.get("disabled_this_match")
                    or data.get("banned")
                    or data.get("off")
                ),
                tags=_string_list(data.get("tags")),
            )
        )
    return bonds


def _map_equipment(
    raw: Any,
    pieces: list[PieceState],
    *,
    raw_inventory: list[Any] | None = None,
) -> list[EquipmentState]:
    equipment: list[EquipmentState] = []
    seen: set[tuple[int | None, str, int | None]] = set()
    entries = list(raw.values()) if isinstance(raw, Mapping) else _as_list(raw)
    for entry in raw_inventory or []:
        data = _as_dict(entry)
        if data.get("kind") == "item":
            entries.append(data)
    for entry in entries:
        data = _as_dict(entry)
        if not data or data.get("empty"):
            continue
        equipment_id = _first_str(data, ("id", "itemId", "equipmentId", "equipment_id"))
        if not equipment_id:
            continue
        item_uid = _first_int(data, ("uid", "itemUid", "item_uid"))
        holder_uid = _first_int(data, ("holderUid", "holder_uid", "targetUid"))
        key = (item_uid, equipment_id, holder_uid)
        if key in seen:
            continue
        seen.add(key)
        holder_operator_id = _first_str(data, ("holderOperatorId", "holder_operator_id"))
        if holder_operator_id is None and holder_uid is not None:
            holder = next((piece for piece in pieces if piece.uid == holder_uid), None)
            holder_operator_id = holder.operator_id if holder else None
        equipment.append(
            EquipmentState(
                item_uid=item_uid,
                equipment_id=equipment_id,
                name=_first_str(data, ("name",)) or equipment_id,
                holder_uid=holder_uid,
                holder_operator_id=holder_operator_id,
                tags=_string_list(data.get("tags")),
                description=_first_str(data, ("description", "desc", "descText")) or "",
            )
        )

    for piece in pieces:
        for item_id in piece.equipment_ids:
            key = (None, item_id, piece.uid)
            if key in seen:
                continue
            seen.add(key)
            equipment.append(
                EquipmentState(
                    equipment_id=item_id,
                    name=item_id,
                    holder_uid=piece.uid,
                    holder_operator_id=piece.operator_id,
                )
            )
    return equipment


def _map_players(raw: Any, self_player_id: str | None) -> list[PlayerState]:
    players: list[PlayerState] = []
    for entry in _as_list(raw):
        data = _as_dict(entry)
        if not data:
            continue
        player_id = _first_str(data, ("playerId", "player_id", "id")) or ""
        players.append(
            PlayerState(
                player_id=player_id,
                name=_first_str(data, ("name",)) or "",
                seat=_first_int(data, ("seat", "seatIndex")),
                hp=_first_int(data, ("hp", "lp", "life")),
                level=_first_int(data, ("level",)),
                board_count=_first_int(data, ("boardCount", "board_count", "board")),
                ready=data.get("ready") if isinstance(data.get("ready"), bool) else None,
                is_self=bool(player_id and self_player_id and player_id == self_player_id),
                is_bot=bool(data.get("bot", data.get("isBot", False))),
                online=(
                    data.get("connected")
                    if isinstance(data.get("connected"), bool)
                    else (data.get("online") if isinstance(data.get("online"), bool) else None)
                ),
                main_bonds=_string_list(data.get("mainBonds") or data.get("bonds")),
            )
        )
    return players


def _map_waves(raw: Any, round_number: int) -> list[WaveSpec]:
    if raw is None:
        return []
    entries = raw if isinstance(raw, list) else [raw]
    enemies: list[WaveEnemy] = []
    wave_number = round_number + 1
    for entry in entries:
        data = _as_dict(entry)
        if not data:
            continue
        nested = data.get("actions") or data.get("enemies") or data.get("spawns")
        if isinstance(nested, list):
            wave_number = _first_int(data, ("wave", "round"), wave_number) or wave_number
            source = nested
        else:
            source = [data]
        for action in source:
            enemy = _map_wave_enemy(action)
            if enemy is not None:
                enemies.append(enemy)
    if not enemies:
        return []
    return [WaveSpec(wave=wave_number, enemies=enemies)]


def _map_wave_enemy(raw: Any) -> WaveEnemy | None:
    data = _as_dict(raw)
    if not data:
        return None
    enemy_id = _first_str(data, ("id", "enemyId", "enemy_id", "key", "name"))
    if not enemy_id:
        return None
    return WaveEnemy(
        enemy_id=enemy_id,
        name=_first_str(data, ("name",)) or enemy_id,
        count=max(1, _first_int(data, ("count", "num", "n"), 1) or 1),
        spawn_at_s=_first_float(data, ("at_s", "t", "time", "spawn_at_s", "spawnAt")),
        elite=bool(data.get("elite", False)),
        flying=bool(data.get("fly", data.get("flying", False))),
        is_boss=bool(data.get("boss", data.get("isBoss", False))),
        bounty=bool(data.get("bounty", False)),
        path_id=_first_str(data, ("path", "pathId", "path_id")),
        base_hp=_first_float(data, ("hp", "base_hp")),
        base_atk=_first_float(data, ("atk", "base_atk")),
        effective_hp=_first_float(data, ("hp_now", "effective_hp")),
        effective_atk=_first_float(data, ("atk_now", "effective_atk")),
        defense=_first_float(data, ("def", "defense")),
        res=_first_float(data, ("res",)),
        motion=_first_str(data, ("motion",)),
        block=_first_int(data, ("block", "blockCnt")),
        boss_lp=_first_int(data, ("boss_lp", "bossLp")),
        gate=_first_str(data, ("gate",)),
    )


def _map_strategy(raw: Any) -> StrategyState | None:
    if raw is None:
        return None
    if isinstance(raw, str):
        return StrategyState(strategy_id=raw, name=raw)
    data = _as_dict(raw)
    if not data:
        return None
    strategy_id = _first_str(data, ("id", "strategyId", "strategy_id", "bandId"))
    if not strategy_id:
        return None
    return StrategyState(
        strategy_id=strategy_id,
        name=_first_str(data, ("name",)) or strategy_id,
        tags=_string_list(data.get("tags")),
        description=_first_str(data, ("description", "desc")) or "",
    )


def _threshold_value(value: Any) -> int | None:
    if isinstance(value, Mapping):
        return _first_int(value, ("layers", "threshold", "value", "level"))
    return _first_int({"value": value}, ("value",))


def _parse_phase(value: Any) -> Phase:
    text = str(value or "").upper()
    if not text:
        return Phase.UNKNOWN
    if any(token in text for token in ("INFO", "BAND", "CHECK")):
        return Phase.UNKNOWN
    if "PREP" in text:
        return Phase.PREPARATION
    if "COMBAT" in text or "BATTLE" in text:
        return Phase.COMBAT
    if "RESULT" in text or "SETTLE" in text:
        return Phase.SETTLEMENT
    return Phase.UNKNOWN


def _parse_direction(value: Any) -> Direction | None:
    if isinstance(value, Direction):
        return value
    text = str(value or "").strip().lower()
    if not text:
        return None
    try:
        return Direction(text)
    except ValueError:
        return None


def _parse_position(data: Mapping[str, Any]) -> GridPosition | None:
    row = _first_int(data, ("row", "r"))
    col = _first_int(data, ("col", "c"))
    if row is not None and col is not None:
        return GridPosition(row=max(0, row), col=max(0, col))

    for key in ("position", "pos"):
        value = data.get(key)
        if isinstance(value, Mapping):
            nested = _parse_position(value)
            if nested is not None:
                return nested
        if isinstance(value, (list, tuple)) and len(value) == 2:
            try:
                return GridPosition(row=max(0, int(value[0])), col=max(0, int(value[1])))
            except (TypeError, ValueError):
                pass
        if isinstance(value, str) and "," in value:
            try:
                row_text, col_text = value.split(",", 1)
                return GridPosition(row=max(0, int(row_text)), col=max(0, int(col_text)))
            except ValueError:
                pass

    tile = data.get("tile")
    if isinstance(tile, Mapping):
        nested = _parse_position(tile)
        if nested is not None:
            return nested
    if isinstance(tile, (list, tuple)) and len(tile) == 2:
        try:
            return GridPosition(row=max(0, int(tile[0])), col=max(0, int(tile[1])))
        except (TypeError, ValueError):
            return None
    if isinstance(tile, str) and "," in tile:
        try:
            row_text, col_text = tile.split(",", 1)
            return GridPosition(row=max(0, int(row_text)), col=max(0, int(col_text)))
        except ValueError:
            return None
    return None


def _unwrap_tool_result(value: Any) -> Any:
    if isinstance(value, Mapping):
        if "structuredContent" in value:
            structured = value["structuredContent"]
            if structured is not None:
                return structured
        if "structured_content" in value:
            structured = value["structured_content"]
            if structured is not None:
                return structured
        content = value.get("content")
        if isinstance(content, list):
            for item in content:
                if isinstance(item, Mapping) and item.get("type") == "text":
                    return _parse_json_text(item.get("text", ""))
        return dict(value)
    if isinstance(value, str):
        return _parse_json_text(value)
    return value


def _parse_json_text(text: str) -> Any:
    import json

    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return text


def _ensure_ok(value: Any) -> Any:
    if isinstance(value, Mapping):
        if value.get("ok") is False:
            message = value.get("error") or value.get("msg") or "unknown stronghold error"
            raise StrongholdActionError(str(message))
        if value.get("error") and value.get("ok") is not True:
            raise StrongholdActionError(str(value["error"]))
    return value


def _as_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _as_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return []


def _first_str(
    data: Mapping[str, Any],
    keys: tuple[str, ...],
) -> str | None:
    for key in keys:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _first_int(
    data: Mapping[str, Any],
    keys: tuple[str, ...],
    default: int | None = None,
) -> int | None:
    for key in keys:
        value = data.get(key)
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, (int, float)):
            return int(value)
        if isinstance(value, str) and value.strip().lstrip("-").isdigit():
            return int(value)
    return default


def _first_float(
    data: Mapping[str, Any],
    keys: tuple[str, ...],
    default: float | None = None,
) -> float | None:
    for key in keys:
        value = data.get(key)
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                pass
    return default


def _string_list(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, (list, tuple)):
        result: list[str] = []
        for item in value:
            if isinstance(item, str) and item:
                result.append(item)
            elif isinstance(item, Mapping):
                item_id = _first_str(item, ("id", "name", "key", "bondId"))
                if item_id:
                    result.append(item_id)
        return result
    return []
