from __future__ import annotations

import json
from pathlib import Path

from ark_gamer.simulator.effect_coverage import effect_coverage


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
                "skills": [{"bb": {"atk": 0.5, "hp_ratio": 0.2, "future_key": 1}}],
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
    assert keys["1.atk"]["status"] == "supported"
    assert report["summary"]["supported_entries"] >= 3
    assert report["summary"]["partial_entries"] >= 2
    assert report["summary"]["unsupported_entries"] >= 1
