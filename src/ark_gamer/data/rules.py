"""0.4.0/规程 version rules and schema checks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .stronghold_data import StrongholdData


@dataclass(frozen=True)
class VersionRules:
    equip_hand: bool = False
    bond_draw: str = ""
    raw: dict[str, Any] | None = None


def version_rules(config: dict[str, Any]) -> VersionRules:
    version = config.get("version")
    rules = version.get("rules") if isinstance(version, dict) else None
    rules = rules if isinstance(rules, dict) else {}
    return VersionRules(
        equip_hand=bool(rules.get("equipHand")),
        bond_draw=str(rules.get("bondDraw") or ""),
        raw=dict(rules),
    )


def skill_command_rows(data: StrongholdData) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for band in data.bands.values():
        if not isinstance(band, dict):
            continue
        rows.extend(row for row in band.get("skills") or [] if isinstance(row, dict))
    return rows


def validate_effect_schema(data: StrongholdData) -> list[str]:
    """Return effect records that cannot be represented by the current schema."""

    problems: list[str] = []
    for effect_id, raw in data.effects.items():
        if not isinstance(raw, dict):
            problems.append(f"{effect_id}: not an object")
            continue
        if not isinstance(raw.get("effectType"), str):
            problems.append(f"{effect_id}: missing effectType")
        buffs = raw.get("buffs")
        if buffs is not None and not isinstance(buffs, list):
            problems.append(f"{effect_id}: buffs is not a list")
            continue
        for index, buff in enumerate(buffs or []):
            if not isinstance(buff, dict):
                problems.append(f"{effect_id}[{index}]: buff is not an object")
            elif not isinstance(buff.get("key"), str):
                problems.append(f"{effect_id}[{index}]: missing buff key")
    return problems
