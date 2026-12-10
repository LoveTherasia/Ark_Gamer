from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

import pytest

from ark_gamer.errors import StrongholdActionError, StrongholdError
from ark_gamer.sandbox.stronghold import (
    StrongholdAdapter,
    map_stronghold_observation,
    to_stronghold_action,
)
from ark_gamer.schemas.action import (
    BuyAction,
    DeployAction,
    EndPreparationAction,
    EquipAction,
    RetreatAction,
    SellAction,
)
from ark_gamer.schemas.common import Direction, GridPosition, Phase
from ark_gamer.schemas.state import GameState


class FakeTransport:
    def __init__(self, observation: Mapping[str, Any]) -> None:
        self.observation = dict(observation)
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call_tool(self, name: str, arguments: Mapping[str, Any]) -> Any:
        self.calls.append((name, dict(arguments)))
        if name == "stronghold_observe":
            return self.observation
        if name == "stronghold_action":
            return {"ok": True, "accepted": arguments["type"]}
        return {"ok": True}

    async def list_tools(self) -> list[str]:
        return ["stronghold_observe", "stronghold_action"]

    async def close(self) -> None:
        return None


def test_maps_full_observation(sandbox_state: GameState) -> None:
    assert sandbox_state.phase is Phase.PREPARATION
    assert sandbox_state.round == 5
    assert sandbox_state.gold == 7
    assert sandbox_state.level == 4
    assert sandbox_state.life == 12
    assert sandbox_state.deploy_count == 1
    assert sandbox_state.deploy_limit == 4
    assert sandbox_state.refresh_cost == 2
    assert sandbox_state.level_up_cost == 8
    assert sandbox_state.max_level == 10
    assert sandbox_state.board.rows == 4
    assert sandbox_state.board.cols == 9
    assert sandbox_state.board.row_offset == 9
    assert sandbox_state.board.col_offset == 2
    assert len(sandbox_state.deployable.melee) == 8
    assert len(sandbox_state.deployable.ranged_only) == 2
    assert len(sandbox_state.hand) == 2
    assert all(piece.kind == "chess" for piece in sandbox_state.hand)
    assert sandbox_state.hand[0].slot == 0
    assert sandbox_state.hand_free == 7
    assert sandbox_state.can_ready is True
    assert len(sandbox_state.board_pieces) == 1
    assert sandbox_state.board_pieces[0].direction is Direction.RIGHT
    assert len(sandbox_state.shop) == 2
    assert sandbox_state.shop[0].rarity == 2
    assert sandbox_state.shop[0].kind == "chess"
    assert len(sandbox_state.bonds) == 2
    assert [bond.bond_id for bond in sandbox_state.active_bonds] == ["bond.example.assault"]
    assert len(sandbox_state.equipment) == 1
    assert sandbox_state.equipment[0].equipment_id == "item.example.blade"
    assert sandbox_state.equipment[0].holder_uid is None
    assert sandbox_state.strategy is not None
    assert sandbox_state.strategy.strategy_id == "band.example.tempo"
    assert sandbox_state.waves[0].wave == 6
    assert sandbox_state.waves[0].enemies[0].count == 3
    assert sandbox_state.waves[0].enemies[0].spawn_at_s == 2
    assert sandbox_state.waves[0].enemies[0].effective_hp == 750
    assert sandbox_state.waves[0].enemies[0].effective_atk == 70
    assert sandbox_state.players[0].online is True
    assert sandbox_state.missing_fields == []
    assert sandbox_state.confidence == 1.0


def test_mapper_rejects_incremental_observation() -> None:
    with pytest.raises(StrongholdError, match="incremental"):
        map_stronghold_observation({"phase": "PREP", "unchanged": ["board"]})


def test_mapper_accepts_structured_content_wrapper(observation_data: dict) -> None:
    state = map_stronghold_observation({"structuredContent": observation_data})
    assert state.gold == 7


def test_maps_room_version_mode_and_seed(observation_data: dict) -> None:
    data = dict(observation_data)
    data["room"] = {
        "roomId": "room-1",
        "version": "act3autochess@V3_1",
        "modeId": "mode_single_5",
    }
    data["battle"] = {"lastResult": {"battleId": "1ksvgob-1.1.1.n:test"}}
    state = map_stronghold_observation(data)
    assert state.room_id == "room-1"
    assert state.room_version == "act3autochess@V3_1"
    assert state.mode_id == "mode_single_5"
    assert state.battle_id == "1ksvgob-1.1.1.n:test"
    assert state.match_seed == 3434603051
    assert state.data_version == "act3autochess@V3_1"


def test_maps_room_code_as_room_id(observation_data: dict) -> None:
    data = dict(observation_data)
    data["room"] = {
        "code": "NQMM",
        "version": "act3autochess@V3_1",
        "modeId": "mode_single_5",
    }
    state = map_stronghold_observation(data)
    assert state.room_id == "NQMM"


def test_empty_shop_and_bonds_are_present_not_missing(observation_data: dict) -> None:
    data = dict(observation_data)
    data["shop"] = []
    data["bonds"] = []
    state = map_stronghold_observation(data)
    assert state.shop == []
    assert state.bonds == []
    assert "shop" not in state.missing_fields
    assert "bonds" not in state.missing_fields


def test_action_translation_buy_and_ready() -> None:
    wire = to_stronghold_action(BuyAction(slot=0, operator_id="op"))
    assert wire.type == "g.buy"
    assert wire.fields == {"slot": 0}

    wire = to_stronghold_action(EndPreparationAction())
    assert wire.type == "g.ready"
    assert wire.fields == {"ready": True}


def test_action_translation_deploy_and_retreat() -> None:
    deploy = DeployAction(
        operator_id="op",
        piece_uid=201,
        position=GridPosition(row=9, col=2),
        direction=Direction.UP,
    )
    wire = to_stronghold_action(deploy)
    assert wire.type == "g.move"
    assert wire.fields["uid"] == 201
    assert wire.fields["dir"] == "UP"
    assert wire.fields["to"] == {"area": "board", "row": 9, "col": 2}

    retreat = RetreatAction(piece_uid=203, hand_index=0)
    wire = to_stronghold_action(retreat)
    assert wire.type == "g.move"
    assert wire.fields == {"uid": 203, "to": {"area": "hand", "idx": 0}}

    with pytest.raises(StrongholdActionError, match="hand_index"):
        to_stronghold_action(RetreatAction(piece_uid=203))


def test_action_translation_equip() -> None:
    wire = to_stronghold_action(
        EquipAction(
            equipment_id="item.example.blade",
            operator_id="chess.example.defender",
            item_uid=301,
            target_uid=203,
        )
    )
    assert wire.type == "g.equip"
    assert wire.fields == {"itemUid": 301, "targetUid": 203}


def test_action_translation_requires_uid() -> None:
    with pytest.raises(StrongholdActionError, match="uid"):
        to_stronghold_action(SellAction(operator_id="op"))


def test_adapter_observe_and_act(observation_data: dict) -> None:
    transport = FakeTransport(observation_data)
    adapter = StrongholdAdapter(transport)

    async def run() -> GameState:
        state = await adapter.observe()
        response = await adapter.act(BuyAction(slot=0))
        assert response["ok"] is True
        return state

    state = asyncio.run(run())
    assert state.gold == 7
    observe_call, action_call = transport.calls
    assert observe_call == ("stronghold_observe", {"detail": "full", "resync": True})
    assert action_call[0] == "stronghold_action"
    assert action_call[1]["type"] == "g.buy"
    assert action_call[1]["fields"] == {"slot": 0}
    assert action_call[1]["waitForReply"] is True
