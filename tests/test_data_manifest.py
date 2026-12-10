from __future__ import annotations

from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.data.manifest import load_manifest, verify_manifest

ACT3_DATA = (
    Path(__file__).resolve().parents[1]
    / ".external"
    / "Stronghold-Protocol"
    / "data"
    / "versions"
    / "act3autochess-v3_1_1"
)
MANIFEST = Path(__file__).resolve().parents[1] / "docs" / "backlog" / "data-manifest.json"


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_data_manifest_matches_local_version() -> None:
    manifest = load_manifest(MANIFEST)
    assert manifest["version"] == "act3autochess@V3_1_1"
    assert manifest["commit"]
    assert verify_manifest(ACT3_DATA, manifest) == []


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_manifest_counts_core_tables() -> None:
    manifest = load_manifest(MANIFEST)
    data = load_stronghold_data(ACT3_DATA)
    files = manifest["files"]
    assert files["chess.json"]["rows"] == len(data.chess)
    assert files["enemies.json"]["rows"] == len(data.enemies)
    assert files["bands.json"]["rows"] == len(data.bands)
