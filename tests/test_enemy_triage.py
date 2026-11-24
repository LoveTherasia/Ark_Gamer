from __future__ import annotations

import json
from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.simulator.effects import enemy_skills

ROOT = Path(__file__).resolve().parents[1]
ACT3_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data" / "versions" / "act3autochess-v3_1"
TRIAGE = ROOT / "docs" / "backlog" / "enemy-skill-triage.json"


def test_enemy_skill_triage_covers_every_remaining_record() -> None:
    rows = json.loads(TRIAGE.read_text(encoding="utf-8"))
    assert len(rows) == 96
    assert all(row["disposition"] for row in rows)
    assert all(row["reason"] for row in rows)
    assert {row["disposition"] for row in rows} <= {
        "implemented_generic",
        "implemented_existing",
        "not_applicable",
    }
    assert not any(row["disposition"] == "long_tail" for row in rows)


def test_enemy_prefab_maps_multi_target_and_aoe() -> None:
    record = {
        "skills": [
            {
                "skillId": "aoeAttack",
                "prefabKey": "aoeAttack",
                "bb": {"times": 1, "max_target": 1, "range_radius": 2},
            },
            {
                "skillId": "triple",
                "prefabKey": "TripleAttack",
                "bb": {},
            },
            {
                "skillId": "two",
                "prefabKey": "attackTwoTarget",
                "bb": {},
            },
        ]
    }
    skills = enemy_skills(record)
    assert skills[0].aoe_radius == 2
    assert skills[0].max_targets >= 3
    assert skills[1].hit_times == 3
    assert skills[2].max_targets == 2


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_real_enemy_aoe_records_are_parsed() -> None:
    data = load_stronghold_data(ACT3_DATA)
    matches = [
        skill
        for enemy in data.enemies.values()
        if isinstance(enemy, dict)
        for skill in enemy_skills(enemy)
        if skill.aoe_radius > 0
    ]
    assert matches
