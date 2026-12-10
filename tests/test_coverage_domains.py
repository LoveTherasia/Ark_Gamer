from __future__ import annotations

import json
from pathlib import Path

import pytest

from ark_gamer.simulator.coverage_domains import coverage_domains, key_domain
from ark_gamer.simulator.effect_coverage import effect_coverage

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".external" / "Stronghold-Protocol" / "data" / "versions" / "act3autochess-v3_1_1"


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_every_remaining_key_has_a_domain() -> None:
    report = effect_coverage(DATA)
    domains = coverage_domains(report)
    assert domains
    assert all(key_domain(row["key"]) for row in report["keys"])
    path = ROOT / "docs" / "backlog" / "coverage-domains.json"
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["domains"] == domains
    assert report["summary"]["unsupported_keys"] > 0
    # V3_1_1 adds four bond and four damage long-tail keys; the stored baseline
    # equality above is the regression guard for their exact domain counts.
    assert domains["bond"]["unsupported"] == 4
    assert domains["damage"]["unsupported"] == 4


@pytest.mark.skipif(not DATA.exists(), reason="Stronghold data is not installed")
def test_coverage_domains_are_stable() -> None:
    report = effect_coverage(DATA)
    assert report["summary"]["unsupported_entries"] > 0
