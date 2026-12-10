from __future__ import annotations

import json
from pathlib import Path

import pytest

from ark_gamer.data.versions import (
    detect_version,
    find_version_candidates,
    normalize_sub_version,
    resolve_data_dir,
    resolve_mode_id,
    version_sort_key,
)
from ark_gamer.errors import DataValidationError


def _write(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _config(season: str, modes: dict[str, object]) -> dict[str, object]:
    return {"season": season, "modes": modes}


def test_detects_act2_final_subversion_and_default_mode(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    _write(
        data_dir / "config.json",
        _config(
            "act2autochess",
            {"mode_single_normal": {"type": "SINGLE", "difficulty": "NORMAL"}},
        ),
    )

    version = detect_version(data_dir)
    assert version.version_id == "act2autochess@V2_2"
    assert version.family == "covenant"
    assert version.default_mode_id == "mode_single_normal"


def test_detects_act3_from_path_and_uses_regulation_default(tmp_path: Path) -> None:
    data_dir = tmp_path / "act3autochess-v3_1"
    _write(
        data_dir / "config.json",
        {
            **_config(
                "act3autochess",
                {
                    "mode_single_1": {"type": "SINGLE", "difficulty": "FUNNY", "sortId": 11},
                    "mode_single_5": {"type": "SINGLE", "difficulty": "NORMAL", "sortId": 15},
                },
            ),
            # 0.4.0 writes the full id here, not just V3_1.
            "version": {"id": "act3autochess@V3_1"},
        },
    )

    version = detect_version(data_dir)
    assert version.version_id == "act3autochess@V3_1"
    assert version.family == "regulation"
    assert version.default_mode_id == "mode_single_5"
    assert detect_version(data_dir, version_id="V3_1").version_id == "act3autochess@V3_1"


def test_detects_three_part_subversion_and_sorts_after_base(tmp_path: Path) -> None:
    data_dir = tmp_path / "act3autochess-v3_1_1"
    _write(
        data_dir / "config.json",
        {
            **_config(
                "act3autochess",
                {"mode_single_5": {"type": "SINGLE", "difficulty": "NORMAL"}},
            ),
            "version": {"id": "act3autochess@V3_1_1"},
        },
    )

    assert normalize_sub_version("3_1_1") == "V3_1_1"
    assert normalize_sub_version("v3-1-1") == "V3_1_1"
    assert normalize_sub_version("V3_1_1") == "V3_1_1"
    assert version_sort_key("act3autochess@V3_1_1") > version_sort_key("act3autochess@V3_1")
    version = detect_version(data_dir)
    assert version.version_id == "act3autochess@V3_1_1"
    assert version.sub_version == "V3_1_1"
    assert detect_version(data_dir, version_id="V3_1_1").version_id == ("act3autochess@V3_1_1")


def test_legacy_mode_alias_maps_to_version_default(tmp_path: Path) -> None:
    data_dir = tmp_path / "act3autochess-v3_1"
    config = _config(
        "act3autochess",
        {
            "mode_single_5": {"type": "SINGLE", "difficulty": "NORMAL", "sortId": 15},
            "mode_multi_normal": {"type": "MULTI", "difficulty": "NORMAL", "sortId": 101},
        },
    )
    _write(data_dir / "config.json", config)
    version = detect_version(data_dir)
    assert resolve_mode_id(config, "mode_single_normal", version=version) == "mode_single_5"
    assert resolve_mode_id(config, difficulty="normal", players=1, version=version) == (
        "mode_single_5"
    )
    assert resolve_mode_id(config, difficulty="normal", players=2, version=version) == (
        "mode_multi_normal"
    )
    with pytest.raises(DataValidationError, match="unknown mode"):
        resolve_mode_id(config, "missing", version=version)


def test_resolves_newest_local_version_and_explicit_version(tmp_path: Path) -> None:
    act2 = tmp_path / "data" / "versions" / "act2autochess-v2_2"
    act3 = tmp_path / "data" / "versions" / "act3autochess-v3_1"
    act3_patch = tmp_path / "data" / "versions" / "act3autochess-v3_1_1"
    _write(
        act2 / "config.json",
        _config(
            "act2autochess",
            {"mode_single_normal": {"type": "SINGLE", "difficulty": "NORMAL"}},
        ),
    )
    _write(
        act3 / "config.json",
        _config(
            "act3autochess",
            {"mode_single_5": {"type": "SINGLE", "difficulty": "NORMAL"}},
        ),
    )
    _write(
        act3_patch / "config.json",
        {
            **_config(
                "act3autochess",
                {"mode_single_5": {"type": "SINGLE", "difficulty": "NORMAL"}},
            ),
            "version": {"id": "act3autochess@V3_1_1"},
        },
    )

    candidates = find_version_candidates(tmp_path)
    assert [item.version.version_id for item in candidates] == [
        "act3autochess@V3_1_1",
        "act3autochess@V3_1",
        "act2autochess@V2_2",
    ]
    assert resolve_data_dir(root=tmp_path) == act3_patch
    assert resolve_data_dir(version_id="act3autochess@V3_1", root=tmp_path) == act3
    assert resolve_data_dir(version_id="act3autochess", root=tmp_path) == act3_patch
    assert resolve_data_dir(version_id="act2autochess", root=tmp_path) == act2


def test_explicit_data_dir_rejects_version_mismatch(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    _write(
        data_dir / "config.json",
        _config(
            "act3autochess",
            {"mode_single_5": {"type": "SINGLE", "difficulty": "NORMAL"}},
        ),
    )
    with pytest.raises(DataValidationError, match="requested version"):
        resolve_data_dir(data_dir, version_id="act2autochess@V2_2")
