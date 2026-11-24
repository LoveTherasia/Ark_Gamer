"""Regulation strategy (band) draft state and command chains."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..data.stronghold_data import StrongholdData


@dataclass
class CommandRecord:
    current_cost: float
    used: int = 0
    round: int = 0
    ready_round: int = 0
    total_used: int = 0


@dataclass
class BandCommandState:
    band_id: str = ""
    current_effect_id: str | None = None
    records: dict[str, CommandRecord] = field(default_factory=dict)
    swapped: bool = False
    marks: list[dict[str, Any]] = field(default_factory=list)


def skill_rows(data: StrongholdData) -> list[dict[str, Any]]:
    """Every strategy command row (74 in act3autochess@V3_1)."""

    rows: list[dict[str, Any]] = []
    for raw in data.bands.values():
        if not isinstance(raw, dict):
            continue
        for row in raw.get("skills") or []:
            if isinstance(row, dict):
                rows.append(row)
    return rows


def band_allowed(data: StrongholdData, band_id: str, mode_id: str) -> bool:
    raw = data.bands.get(band_id)
    if not isinstance(raw, dict):
        return False
    allowed = raw.get("modeTypeList")
    if isinstance(allowed, list) and allowed and mode_id not in allowed:
        return False
    return mode_id not in (raw.get("inactiveModeIds") or [])


def band_ids(data: StrongholdData, mode_id: str) -> list[str]:
    rows = [
        (str(raw.get("sortId") or index), str(raw.get("bandId") or band_id))
        for index, (band_id, raw) in enumerate(data.bands.items())
        if isinstance(raw, dict) and band_allowed(data, str(raw.get("bandId") or band_id), mode_id)
    ]
    return [band_id for _, band_id in sorted(rows)]


def start_lp(data: StrongholdData, band_id: str) -> int:
    raw = data.bands.get(band_id)
    if not isinstance(raw, dict):
        return 0
    return max(0, int(raw.get("totalHp") or 0))


class BandCommandSystem:
    """Per-player command chain with unlock, stock, cooldown and target checks."""

    def __init__(self, data: StrongholdData) -> None:
        self.data = data
        self.rows = skill_rows(data)
        self.by_effect = {
            str(row.get("effectId")): row
            for row in self.rows
            if isinstance(row.get("effectId"), str)
        }

    def start(self, state: BandCommandState, band_id: str) -> None:
        raw = self.data.bands.get(band_id)
        skills = raw.get("skills") if isinstance(raw, dict) else None
        state.band_id = band_id
        state.records.clear()
        state.current_effect_id = None
        if not isinstance(skills, list) or not skills:
            return
        first = next((row for row in skills if isinstance(row, dict)), None)
        if first is not None:
            self.activate(state, first)

    def activate(self, state: BandCommandState, row: dict[str, Any]) -> None:
        effect_id = str(row.get("effectId") or "")
        if not effect_id:
            return
        state.current_effect_id = effect_id
        record = state.records.get(effect_id)
        if record is None:
            state.records[effect_id] = CommandRecord(current_cost=float(row.get("cost") or 0))

    def sync(
        self,
        state: BandCommandState,
        *,
        round_number: int,
        shop_level: int,
        gold: float,
        bond_counts: dict[str, int],
    ) -> None:
        for _ in range(74):
            row = self.by_effect.get(state.current_effect_id or "")
            if row is None:
                return
            next_id = row.get("next")
            if not isinstance(next_id, str):
                return
            unlock_type = str(row.get("unlockType") or "")
            params = row.get("unlockParam") or []
            first = params[0] if len(params) > 0 else 0
            second = params[1] if len(params) > 1 else 0
            if unlock_type == "band_skill_load_by_round":
                unlocked = round_number >= int(first)
            elif unlock_type == "band_skill_load_by_shop_lv":
                unlocked = shop_level >= int(first)
            elif unlock_type == "band_skill_load_by_coin_cost":
                unlocked = gold >= float(first)
            elif unlock_type == "band_skill_load_by_bond_act_count":
                unlocked = bond_counts.get(str(first), 0) >= int(second)
            else:
                unlocked = False
            if not unlocked:
                return
            next_row = self.by_effect.get(next_id)
            if next_row is None:
                return
            old = state.records.get(str(row.get("effectId")))
            self.activate(state, next_row)
            if old is not None and old.round == round_number:
                state.records[next_id].used = old.used

    def begin_prep(self, state: BandCommandState, round_number: int) -> None:
        for record in state.records.values():
            if record.round != round_number:
                record.round = round_number
                record.used = 0
        state.marks = [
            mark
            for mark in state.marks
            if mark.get("persistent") or mark.get("round") == round_number
        ]

    def view(
        self,
        state: BandCommandState,
        *,
        round_number: int,
        funds: float,
        special_recruit: bool = False,
    ) -> dict[str, Any] | None:
        row = self.by_effect.get(state.current_effect_id or "")
        if row is None:
            return None
        record = state.records.get(state.current_effect_id or "")
        if record is None:
            record = CommandRecord(current_cost=float(row.get("cost") or 0))
            state.records[state.current_effect_id or ""] = record
        used = record.used if record.round == round_number else 0
        avail_type = str(row.get("availType") or "DEFAULT")
        avail_count = int(row.get("availCount") or 0)
        uses_left = (
            max(0, avail_count - record.total_used)
            if avail_type == "ALL_LIMIT"
            else max(0, avail_count - used)
            if avail_type == "ROUND_RESET"
            else None
        )
        cooldown = max(0, record.ready_round - round_number)
        skill_type = str(row.get("type") or "NONE")
        reason: str | None = None
        if skill_type == "NONE":
            reason = "locked"
        elif skill_type != "ACTIVE":
            reason = "passive"
        elif cooldown > 0:
            reason = "cooldown"
        elif uses_left == 0:
            reason = "exhausted"
        elif bool(row.get("unusableAtSpecialRecruit")) and special_recruit:
            reason = "specialRecruit"
        elif funds + 1e-9 < record.current_cost:
            reason = "funds"
        return {
            "effect_id": state.current_effect_id,
            "type": skill_type,
            "base_cost": float(row.get("cost") or 0),
            "current_cost": record.current_cost,
            "avail_type": avail_type,
            "uses_left": uses_left,
            "cooldown": cooldown,
            "reason": reason,
            "usable": reason is None,
            "target_type": str(row.get("targetType") or ""),
            "target_filter": str(row.get("targetFilterType") or ""),
            "desc": str(row.get("desc") or ""),
            "targets": self.targets(state, row),
        }

    def targets(
        self,
        state: BandCommandState,
        row: dict[str, Any],
    ) -> list[dict[str, Any]]:
        if str(row.get("type") or "") != "ACTIVE":
            return []
        target_type = str(row.get("targetType") or "NO_TARGET")
        if target_type == "NO_TARGET":
            return [{}]
        return []

    def use(
        self,
        state: BandCommandState,
        *,
        effect_id: str,
        target: dict[str, Any] | None,
        round_number: int,
        funds: float,
        phase: str,
        owned_uids: set[int] | None = None,
        shop_slots: list[int] | None = None,
        deployable_tiles: set[tuple[int, int]] | None = None,
    ) -> dict[str, Any]:
        """Validate and commit one command. Returns ``{ok, reason, cost}``."""

        if phase != "PREP":
            return {"ok": False, "reason": "phase", "cost": 0.0}
        row = self.by_effect.get(effect_id)
        if row is None or effect_id != state.current_effect_id:
            return {"ok": False, "reason": "bad_target", "cost": 0.0}
        view = self.view(
            state,
            round_number=round_number,
            funds=funds,
        )
        if view is None or not view["usable"]:
            return {
                "ok": False,
                "reason": (view or {}).get("reason") or "unusable",
                "cost": 0.0,
            }
        target = target or {}
        target_type = str(row.get("targetType") or "NO_TARGET")
        valid = False
        if target_type == "NO_TARGET":
            valid = target == {}
        elif target_type == "COMMON_CHESS":
            uid = target.get("uid")
            valid = (
                isinstance(uid, int)
                and owned_uids is not None
                and uid in owned_uids
                and set(target) == {"uid"}
            )
        elif target_type == "SHOP_SLOT":
            slot = target.get("slot")
            valid = (
                isinstance(slot, int)
                and shop_slots is not None
                and slot in shop_slots
                and set(target) == {"slot"}
            )
        elif target_type == "MAP_TILE":
            row_value = target.get("row")
            col_value = target.get("col")
            valid = (
                isinstance(row_value, int)
                and isinstance(col_value, int)
                and set(target) == {"row", "col"}
                and deployable_tiles is not None
                and (row_value, col_value) in deployable_tiles
            )
        if not valid:
            return {"ok": False, "reason": "bad_target", "cost": 0.0}
        record = state.records[effect_id]
        cost = record.current_cost
        if funds + 1e-9 < cost:
            return {"ok": False, "reason": "funds", "cost": 0.0}
        record.used = (record.used if record.round == round_number else 0) + 1
        record.round = round_number
        record.total_used += 1
        if str(row.get("availType") or "") == "COOLDOWN":
            record.ready_round = round_number + int(row.get("availCount") or 0)
        for buff in row.get("buffs") or []:
            if not isinstance(buff, dict):
                continue
            key = str(buff.get("key") or "")
            if key in {
                "skill_cost_round_grow_reset_on_use",
                "skill_cost_reduce_on_buy_bond",
            }:
                record.current_cost = float(row.get("cost") or 0)
            elif key == "skill_cost_grow_per_use":
                raw_params = buff.get("bb")
                params: dict[str, Any] = raw_params if isinstance(raw_params, dict) else {}
                record.current_cost += float(params.get("count") or 0)
        if target_type == "MAP_TILE":
            state.marks.append(
                {
                    "round": round_number,
                    "row": target["row"],
                    "col": target["col"],
                    "effect_id": effect_id,
                    "persistent": "enemy_" in effect_id,
                }
            )
        return {"ok": True, "reason": None, "cost": cost}
