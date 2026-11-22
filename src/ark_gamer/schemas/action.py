"""Unified preparation-phase action space."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, Any, Literal, TypeAlias

from pydantic import Field, TypeAdapter, model_validator

from .base import SchemaModel
from .common import Direction, GridPosition


class ActionBase(SchemaModel):
    note: str | None = None


class BuyAction(ActionBase):
    kind: Literal["buy"] = "buy"
    slot: int = Field(ge=0)
    operator_id: str = ""


class SellAction(ActionBase):
    kind: Literal["sell"] = "sell"
    operator_id: str = ""
    piece_uid: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _needs_identifier(self) -> SellAction:
        if not self.operator_id and self.piece_uid is None:
            raise ValueError("sell needs operator_id or piece_uid")
        return self


class RefreshAction(ActionBase):
    kind: Literal["refresh"] = "refresh"


class LevelUpAction(ActionBase):
    kind: Literal["level_up"] = "level_up"


class EquipAction(ActionBase):
    kind: Literal["equip"] = "equip"
    equipment_id: str = ""
    operator_id: str = ""
    item_uid: int | None = Field(default=None, ge=0)
    target_uid: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _needs_both_sides(self) -> EquipAction:
        if not self.equipment_id and self.item_uid is None:
            raise ValueError("equip needs equipment_id or item_uid")
        if not self.operator_id and self.target_uid is None:
            raise ValueError("equip needs operator_id or target_uid")
        return self


class DeployAction(ActionBase):
    kind: Literal["deploy"] = "deploy"
    operator_id: str = ""
    piece_uid: int | None = Field(default=None, ge=0)
    position: GridPosition
    direction: Direction

    @model_validator(mode="after")
    def _needs_identifier(self) -> DeployAction:
        if not self.operator_id and self.piece_uid is None:
            raise ValueError("deploy needs operator_id or piece_uid")
        return self


class RetreatAction(ActionBase):
    kind: Literal["retreat"] = "retreat"
    operator_id: str = ""
    piece_uid: int | None = Field(default=None, ge=0)
    hand_index: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _needs_identifier(self) -> RetreatAction:
        if not self.operator_id and self.piece_uid is None:
            raise ValueError("retreat needs operator_id or piece_uid")
        return self


class MoveAction(ActionBase):
    kind: Literal["move"] = "move"
    operator_id: str = ""
    piece_uid: int | None = Field(default=None, ge=0)
    position: GridPosition
    direction: Direction

    @model_validator(mode="after")
    def _needs_identifier(self) -> MoveAction:
        if not self.operator_id and self.piece_uid is None:
            raise ValueError("move needs operator_id or piece_uid")
        return self


class EndPreparationAction(ActionBase):
    kind: Literal["end_preparation"] = "end_preparation"


Action: TypeAlias = Annotated[
    BuyAction
    | SellAction
    | RefreshAction
    | LevelUpAction
    | EquipAction
    | DeployAction
    | RetreatAction
    | MoveAction
    | EndPreparationAction,
    Field(discriminator="kind"),
]

ACTION_ADAPTER: TypeAdapter[Action] = TypeAdapter(Action)

ACTION_MODELS: dict[str, type[ActionBase]] = {
    "buy": BuyAction,
    "sell": SellAction,
    "refresh": RefreshAction,
    "level_up": LevelUpAction,
    "equip": EquipAction,
    "deploy": DeployAction,
    "retreat": RetreatAction,
    "move": MoveAction,
    "end_preparation": EndPreparationAction,
}


def parse_action(data: Mapping[str, Any]) -> Action:
    """Validate a dictionary into the correct action model."""

    return ACTION_ADAPTER.validate_python(dict(data))


def action_to_dict(action: Action) -> dict[str, Any]:
    return action.model_dump(mode="json", exclude_none=True)
