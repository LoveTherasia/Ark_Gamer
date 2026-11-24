"""Owned operators, skill/module selection, potential, level and DIY roster."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..data.stronghold_data import StrongholdData
from .pool import base_chess_id, chess_tier


@dataclass
class OwnedOperator:
    uid: int
    chess_id: str
    char_id: str = ""
    name: str = ""
    skill_id: str = ""
    module_id: str = ""
    potential: int = 0
    level: int = 1
    phase: int = 0
    skills: list[str] = field(default_factory=list)
    modules: list[str] = field(default_factory=list)
    bonds: list[str] = field(default_factory=list)
    equipment: list[str] = field(default_factory=list)
    golden: bool = False


class Roster:
    """A player's owned operators and the legal bring rules."""

    def __init__(self, data: StrongholdData) -> None:
        self.data = data
        self.operators: dict[int, OwnedOperator] = {}
        self._uid = 1

    def add(self, chess_id: str) -> OwnedOperator:
        raw = self.data.chess.get(chess_id) or {}
        raw_backup = raw.get("backup")
        backup: dict[str, Any] = raw_backup if isinstance(raw_backup, dict) else {}
        skills = [
            str(skill.get("skillId"))
            for skill in raw.get("skills") or []
            if isinstance(skill, dict) and skill.get("skillId")
        ]
        skill_index = int(backup.get("skillIndex") or 0)
        if 0 <= skill_index < len(skills):
            default_skill = skills[skill_index]
        elif skills:
            default_skill = skills[0]
        else:
            default_skill = ""
        modules = []
        module = raw.get("module")
        if isinstance(module, dict):
            module_id = module.get("uniEquipId") or module.get("moduleId")
            if isinstance(module_id, str):
                modules.append(module_id)
        operator = OwnedOperator(
            uid=self._uid,
            chess_id=chess_id,
            char_id=str(raw.get("charId") or ""),
            name=str(raw.get("name") or chess_id),
            skill_id=default_skill,
            module_id=str(backup.get("uniEquipId") or (modules[0] if modules else "")),
            potential=int(backup.get("potRank") or 0),
            level=int((raw.get("status") or {}).get("level") or 1),
            phase=int((raw.get("status") or {}).get("phase") or 0),
            skills=skills,
            modules=modules,
            bonds=[str(bond) for bond in raw.get("bonds") or []],
            golden=bool(raw.get("isGolden")),
        )
        self._uid += 1
        self.operators[operator.uid] = operator
        return operator

    def select_skill(self, uid: int, skill_id: str) -> bool:
        operator = self.operators.get(uid)
        if operator is None or skill_id not in operator.skills:
            return False
        operator.skill_id = skill_id
        return True

    def select_module(self, uid: int, module_id: str) -> bool:
        operator = self.operators.get(uid)
        if operator is None or (operator.modules and module_id not in operator.modules):
            return False
        operator.module_id = module_id
        return True

    def set_progress(
        self,
        uid: int,
        *,
        level: int | None = None,
        potential: int | None = None,
    ) -> bool:
        operator = self.operators.get(uid)
        if operator is None:
            return False
        if level is not None:
            operator.level = max(1, int(level))
        if potential is not None:
            operator.potential = max(0, min(6, int(potential)))
        return True

    def can_bring(
        self,
        uid: int,
        *,
        disabled_bonds: set[str] | None = None,
        tier_caps: dict[int, int] | None = None,
        brought: list[int] | None = None,
    ) -> bool:
        operator = self.operators.get(uid)
        if operator is None:
            return False
        disabled = disabled_bonds or set()
        if operator.bonds and all(bond in disabled for bond in operator.bonds):
            return False
        if tier_caps is None:
            return True
        tier = chess_tier(self.data, operator.chess_id)
        limit = tier_caps.get(tier)
        if limit is None:
            return True
        count = 0
        for other_uid in brought or []:
            other = self.operators.get(other_uid)
            if other is not None and chess_tier(self.data, other.chess_id) == tier:
                count += 1
        return count < limit

    def bring_set(
        self,
        uids: list[int],
        *,
        disabled_bonds: set[str] | None = None,
        tier_caps: dict[int, int] | None = None,
    ) -> list[int]:
        accepted: list[int] = []
        for uid in uids:
            if self.can_bring(
                uid,
                disabled_bonds=disabled_bonds,
                tier_caps=tier_caps,
                brought=accepted,
            ):
                accepted.append(uid)
        return accepted

    def bond_members(self) -> dict[str, set[str]]:
        result: dict[str, set[str]] = {}
        for operator in self.operators.values():
            base = base_chess_id(self.data, operator.chess_id)
            for bond in operator.bonds:
                result.setdefault(bond, set()).add(base)
        return result
