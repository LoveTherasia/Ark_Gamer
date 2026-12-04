from __future__ import annotations

from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.simulator.effects import enemy_death_effects, enemy_skills

DATA = (
    Path(__file__).resolve().parents[1]
    / ".external"
    / "Stronghold-Protocol"
    / "data"
    / "versions"
    / "act3autochess-v3_1"
)


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_onfire_prefab_has_no_direct_combat_blackboard() -> None:
    """卷心籽's onfire skill is an ignite marker, not an arts nuke.

    The actual explosion is the conditional ``boom.atk_scale`` death effect.
    Ignite is not modeled, so the skill itself stays a documented partial /
    visual entry and must not be turned into unconditional arts damage.
    """

    data = load_stronghold_data(DATA)
    raw = data.enemies["enemy_10065_ftzlc"]
    skills = enemy_skills(raw)
    assert len(skills) == 1
    assert skills[0].prefab_key == "onfire"
    assert not skills[0].bb
    assert skills[0].damage == 0.0
    assert not (raw.get("skills") or [])[0].get("bb")


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_onfire_boom_stays_the_generic_physical_approximation() -> None:
    data = load_stronghold_data(DATA)
    raw = data.enemies["enemy_10065_ftzlc"]
    stats = raw.get("stats") or {}
    explosion, _zone, _spawns = enemy_death_effects(
        raw,
        attack=float(stats.get("atk") or 0.0) * 2.0,
    )
    assert explosion is not None
    assert explosion.damage > 0
    # Ignite is unmodeled; the engine keeps the generic physical death boom
    # instead of claiming the conditional arts version.
    assert explosion.damage_type == "phys"
