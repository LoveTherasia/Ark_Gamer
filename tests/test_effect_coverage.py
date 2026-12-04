from __future__ import annotations

import json
from pathlib import Path

import pytest

from ark_gamer.simulator.effect_coverage import effect_coverage

ROOT = Path(__file__).resolve().parents[1]
ACT3_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data" / "versions" / "act3autochess-v3_1"


def _write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _minimal_data(tmp_path: Path) -> Path:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    for name in ("config", "items", "bonds", "bosses", "waves", "stages", "garrisons", "bands"):
        _write(data_dir / f"{name}.json", {})
    _write(
        data_dir / "chess.json",
        {
            "chess_a": {
                "skills": [
                    {
                        "bb": {
                            "atk": 0.5,
                            "hp_ratio": 0.2,
                            "min_attack_speed": 75,
                            "min_hp_ratio": 0.4,
                            "not_combat": 5,
                            "future_key": 1,
                        }
                    }
                ],
                "talents": [{"bb": {"attack_speed": 10}}],
            }
        },
    )
    _write(
        data_dir / "enemies.json",
        {
            "enemy_a": {
                "talents": {"bb": {"1.atk": 0.2, "3.hp_ratio": 0.1}},
                "skills": [{"bb": {"atk_scale": 1.5, "stun": 2}}],
            }
        },
    )
    _write(data_dir / "effects.json", {})
    _write(data_dir / "tokens.json", {})
    return data_dir


def test_effect_coverage_classifies_known_and_unknown_keys(tmp_path: Path) -> None:
    report = effect_coverage(_minimal_data(tmp_path))
    keys = {row["key"]: row for row in report["keys"]}
    assert keys["atk"]["status"] == "supported"
    assert keys["attack_speed"]["status"] == "supported"
    assert keys["hp_ratio"]["status"] == "partial"
    assert keys["min_attack_speed"]["status"] == "supported"
    assert keys["min_hp_ratio"]["status"] == "partial"
    assert keys["not_combat"]["status"] == "partial"
    assert keys["1.atk"]["status"] == "supported"
    assert report["summary"]["supported_entries"] >= 3
    assert report["summary"]["partial_entries"] >= 1
    assert report["summary"]["unsupported_entries"] >= 1


def test_at_root_is_not_applicable() -> None:
    from ark_gamer.simulator.effect_triage import effect_triage

    assert effect_triage("at_root") == "not_applicable"


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_act3_coverage_does_not_regress() -> None:
    import json

    baseline = json.loads(
        (ROOT / "docs" / "backlog" / "coverage-baseline.json").read_text(encoding="utf-8")
    )
    summary = effect_coverage(ACT3_DATA)["summary"]
    assert summary["unsupported_keys"] <= baseline["unsupported_keys"]
    assert summary["unsupported_entries"] <= baseline["unsupported_entries"]
    assert summary["supported_keys"] >= baseline["supported_keys"]
    assert summary["supported_entries"] >= baseline["supported_entries"]


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_act3_effect_coverage_keeps_every_key_visible() -> None:
    report = effect_coverage(ACT3_DATA)
    summary = report["summary"]
    assert summary["keys"] >= 1000
    assert summary["supported_keys"] >= 300
    assert summary["supported_entries"] >= 2200
    assert summary["partial_keys"] + summary["unsupported_keys"] > 0
    assert (
        summary["supported_entries"]
        + summary["partial_entries"]
        + summary["unsupported_entries"]
        + summary["not_applicable_entries"]
        == summary["entries"]
    )
    assert all(
        row["status"] in {"supported", "partial", "unsupported", "not_applicable"}
        for row in report["keys"]
    )
    assert summary["keys"] == len(report["keys"])
