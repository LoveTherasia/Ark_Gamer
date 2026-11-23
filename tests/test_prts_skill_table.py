from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ACT3_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data" / "versions" / "act3autochess-v3_1"
PRTS_SKILLS = ROOT / ".external" / "prts-skill-table.json"


def _sp_type(value: object) -> str:
    # PRTS keeps the numeric enum value 8 for ON_DEPLOY; the generated chess
    # record uses the readable string.
    if value == 8:
        return "ON_DEPLOY"
    return str(value)


@pytest.mark.skipif(
    not ACT3_DATA.exists() or not PRTS_SKILLS.exists(),
    reason="Stronghold 0.4.0 data / PRTS skill table is not installed",
)
def test_act3_skill_metadata_matches_prts_skill_table() -> None:
    chess = json.loads((ACT3_DATA / "chess.json").read_text(encoding="utf-8"))
    prts = json.loads(PRTS_SKILLS.read_text(encoding="utf-8"))
    checked = 0
    mismatches: list[str] = []
    for record in chess.values():
        if not isinstance(record, dict):
            continue
        for skill in record.get("skills") or []:
            if not isinstance(skill, dict):
                continue
            skill_id = str(skill.get("skillId") or "")
            table = prts.get(skill_id)
            if not isinstance(table, dict):
                continue
            levels = table.get("levels") or []
            if not isinstance(levels, list) or not levels:
                continue
            level = min(len(levels), max(1, int(skill.get("level") or 1))) - 1
            reference = levels[level]
            sp = reference.get("spData") or {}
            expected = {
                "maxChargeTime": sp.get("maxChargeTime"),
                "rangeId": reference.get("rangeId"),
                "durationType": reference.get("durationType"),
                "prefabId": reference.get("prefabId"),
                "spType": _sp_type(sp.get("spType")),
                "spCost": sp.get("spCost"),
                "initSp": sp.get("initSp"),
                "duration": reference.get("duration"),
            }
            actual = {
                "maxChargeTime": skill.get("maxChargeTime"),
                "rangeId": skill.get("rangeId"),
                "durationType": skill.get("durationType"),
                "prefabId": skill.get("prefabId"),
                "spType": _sp_type(skill.get("spType")),
                "spCost": skill.get("spCost"),
                "initSp": skill.get("initSp"),
                "duration": skill.get("duration"),
            }
            checked += 1
            for field, wanted in expected.items():
                if actual[field] != wanted:
                    mismatches.append(
                        f"{record.get('name')} {skill_id} L{level + 1} "
                        f"{field}: {actual[field]!r} != {wanted!r}"
                    )
    assert checked > 500
    assert mismatches == [], "\n".join(mismatches[:20])
