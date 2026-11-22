from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from ark_gamer.cli import app
from ark_gamer.data import audit_stronghold_data

runner = CliRunner()


def _write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _fixture(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    _write(data_dir / "config.json", {"season": "act2autochess", "modes": {}})
    _write(
        data_dir / "chess.json",
        {
            "chess_a": {
                "chessId": "chess_a",
                "charId": "char_a",
                "name": "测试干员",
                "bonds": ["bond_a"],
                "garrisonIds": ["garrison_a"],
                "upgradeChessId": None,
                "goldenId": None,
                "identifier": 0,
                "isGolden": False,
                "upgradeNum": 1,
                "status": {"phase": 1, "level": 55, "skillLevel": 4, "equipLevel": 0},
                "skills": [
                    {
                        "skillId": "skill_a",
                        "name": "测试技能",
                        "level": 4,
                        "bb": {"atk": 1.05},
                    }
                ],
            }
        },
    )
    _write(
        data_dir / "items.json",
        {
            "item_a": {
                "id": "item_a",
                "name": "测试装备",
                "identifier": 1,
                "price": 1,
                "duration": -1,
                "itemType": "EQUIP",
                "isGolden": False,
                "upgradeNum": 1,
                "upgradeChessId": None,
                "goldenId": None,
                "effectId": "eff_a",
                "giveBondId": "bond_a",
                "canGiveBond": True,
            }
        },
    )
    _write(
        data_dir / "bonds.json",
        {
            "bond_a": {
                "name": "测试盟约",
                "desc": "测试",
                "activeCount": 3,
                "countMode": "BOARD",
                "activeType": "BATTLE",
                "bondType": "SEASON",
                "bondOrder": 2,
                "isCore": True,
            }
        },
    )
    _write(
        data_dir / "bands.json",
        {
            "band_a": {
                "bandId": "band_a",
                "name": "测试策略",
                "sortId": 1,
                "totalHp": 28,
                "victorCount": 3,
                "rewardModulus": 1,
                "desc": "测试",
                "bondIds": ["bond_a"],
            }
        },
    )
    _write(
        data_dir / "bosses.json",
        {
            "boss_a": {
                "name": "测试领袖",
                "enemyKey": "enemy_a",
                "bloodPoint": {
                    "FUNNY": 100,
                    "NORMAL": 200,
                    "HARD": 300,
                    "ABYSS": 400,
                },
            }
        },
    )
    _write(
        data_dir / "enemies.json",
        {
            "enemy_a": {
                "key": "enemy_a",
                "name": "测试敌人",
                "desc": "测试敌人描述",
                "abilities": [{"text": "测试能力"}],
                "stats": {
                    "maxHp": 100,
                    "atk": 10,
                    "def": 5,
                    "res": 0,
                    "bat": 1.0,
                    "moveSpeed": 1.0,
                    "aspd": 100,
                    "blockCnt": 1,
                    "rangeRadius": 0,
                    "massLevel": 1,
                    "tauntLevel": 0,
                    "hpRecoveryPerSec": 0,
                },
            }
        },
    )
    _write(data_dir / "waves.json", {"wave_a": {"id": "wave_a", "spawns": [{"key": "enemy_a"}]}})
    _write(data_dir / "stages.json", {"stage_a": {"id": "stage_a", "name": "测试关卡"}})
    _write(
        data_dir / "garrisons.json",
        {"garrison_a": {"garrisonId": "garrison_a", "desc": "测试"}},
    )
    _write(data_dir / "effects.json", {"eff_a": {"effectId": "eff_a", "name": "测试效果"}})
    _write(data_dir / "tokens.json", {})

    archive = tmp_path / "alliance.json"
    _write(
        archive,
        {
            "autoChessData": {
                "versionInfoDict": {"V2_2": {"activityId": "act2autochess"}},
                "bondInfoDict": {
                    "bond_a": {
                        "bondId": "bond_a",
                        "name": "测试盟约",
                        "bondType": "SEASON",
                        "bondOrder": 2,
                        "isPower": True,
                    }
                },
            },
            "activity": {
                "AUTOCHESS_SEASON": {
                    "act2autochess": {
                        "charChessDataDict": {
                            "chess_a": {
                                "chessId": "chess_a",
                                "identifier": 0,
                                "isGolden": False,
                                "upgradeChessId": None,
                                "upgradeNum": 1,
                                "bondIds": ["bond_a"],
                                "garrisonIds": ["garrison_a"],
                                "status": {
                                    "evolvePhase": "PHASE_1",
                                    "charLevel": 55,
                                    "skillLevel": 4,
                                    "equipLevel": 0,
                                },
                            }
                        },
                        "trapChessDataDict": {
                            "item_a": {
                                "chessId": "item_a",
                                "identifier": 1,
                                "price": 1,
                                "purchasePrice": 1,
                                "duration": -1,
                                "trapDuration": -1,
                                "itemType": "EQUIP",
                                "isGolden": False,
                                "upgradeNum": 1,
                                "upgradeChessId": None,
                                "effectId": "eff_a",
                                "giveBondId": "bond_a",
                                "canGiveBond": True,
                            }
                        },
                        "bandDataListDict": {
                            "band_a": {
                                "bandId": "band_a",
                                "sortId": 1,
                                "totalHp": 28,
                                "victorCount": 3,
                                "bandRewardModulus": 1,
                                "bandDesc": "测试",
                            }
                        },
                        "bondInfoDict": {
                            "bond_a": {
                                "bondId": "bond_a",
                                "activeCount": 3,
                                "activeCondition": "BOARD",
                                "activeType": "BATTLE",
                                "desc": "测试",
                            }
                        },
                        "bossInfoDict": {
                            "boss_a": {
                                "bloodPoint": 100,
                                "bloodPointNormal": 200,
                                "bloodPointHard": 300,
                                "bloodPointAbyss": 400,
                            }
                        },
                        "effectInfoDataDict": {"eff_a": {"effectId": "eff_a"}},
                        "garrisonDataDict": {"garrison_a": {"garrisonId": "garrison_a"}},
                    }
                }
            },
        },
    )
    skill_table = tmp_path / "skill_table.json"
    _write(
        skill_table,
        {
            "skill_a": {
                "levels": [
                    {"blackboard": [{"key": "atk", "value": 1.0}]},
                    {"blackboard": [{"key": "atk", "value": 1.01}]},
                    {"blackboard": [{"key": "atk", "value": 1.02}]},
                    {"blackboard": [{"key": "atk", "value": 1.05}]},
                ]
            }
        },
    )
    enemy_database = tmp_path / "enemy_database.json"
    _write(
        enemy_database,
        {
            "enemies": [
                {
                    "Key": "enemy_a",
                    "Value": [
                        {
                            "enemyData": {
                                "attributes": {
                                    "maxHp": {"m_defined": True, "m_value": 100},
                                    "atk": {"m_defined": True, "m_value": 10},
                                    "def": {"m_defined": True, "m_value": 5},
                                    "magicResistance": {"m_defined": True, "m_value": 0},
                                    "baseAttackTime": {"m_defined": True, "m_value": 1.0},
                                    "moveSpeed": {"m_defined": True, "m_value": 1.0},
                                    "attackSpeed": {"m_defined": True, "m_value": 100},
                                    "blockCnt": {"m_defined": True, "m_value": 1},
                                    "rangeRadius": {"m_defined": True, "m_value": 0},
                                    "massLevel": {"m_defined": True, "m_value": 1},
                                    "tauntLevel": {"m_defined": True, "m_value": 0},
                                    "hpRecoveryPerSec": {"m_defined": True, "m_value": 0},
                                }
                            }
                        }
                    ],
                }
            ]
        },
    )
    return data_dir, archive, skill_table, enemy_database


def test_audit_matches_matching_reference(tmp_path: Path) -> None:
    data_dir, archive, skill_table, enemy_database = _fixture(tmp_path)
    report = audit_stronghold_data(
        data_dir,
        archive,
        skill_table=skill_table,
        enemy_database=enemy_database,
    )
    assert report.status == "pass"
    by_check = {finding.check: finding for finding in report.findings}
    assert by_check["skills.blackboard"].status == "pass"
    assert by_check["enemies.stats"].status == "pass"
    assert by_check["counts.chess"].status == "pass"


def test_audit_detects_skill_mismatch(tmp_path: Path) -> None:
    data_dir, archive, skill_table, enemy_database = _fixture(tmp_path)
    chess = json.loads((data_dir / "chess.json").read_text(encoding="utf-8"))
    chess["chess_a"]["skills"][0]["bb"]["atk"] = 1.06
    _write(data_dir / "chess.json", chess)
    report = audit_stronghold_data(
        data_dir,
        archive,
        skill_table=skill_table,
        enemy_database=enemy_database,
    )
    assert report.status == "fail"
    by_check = {finding.check: finding for finding in report.findings}
    assert by_check["skills.blackboard"].status == "fail"


def test_audit_detects_missing_reference_record(tmp_path: Path) -> None:
    data_dir, archive, skill_table, enemy_database = _fixture(tmp_path)
    payload = json.loads(archive.read_text(encoding="utf-8"))
    season = payload["activity"]["AUTOCHESS_SEASON"]["act2autochess"]
    season["charChessDataDict"]["chess_missing"] = {}
    _write(archive, payload)
    report = audit_stronghold_data(
        data_dir,
        archive,
        skill_table=skill_table,
        enemy_database=enemy_database,
    )
    by_check = {finding.check: finding for finding in report.findings}
    assert by_check["counts.chess"].status == "fail"


def test_audit_honors_season_override(tmp_path: Path) -> None:
    data_dir, archive, skill_table, enemy_database = _fixture(tmp_path)
    enemies = json.loads((data_dir / "enemies.json").read_text(encoding="utf-8"))
    enemies["enemy_a"]["stats"]["atk"] = 999
    enemies["enemy_a"]["seasonOverride"] = ["atk"]
    _write(data_dir / "enemies.json", enemies)
    report = audit_stronghold_data(
        data_dir,
        archive,
        skill_table=skill_table,
        enemy_database=enemy_database,
    )
    by_check = {finding.check: finding for finding in report.findings}
    assert by_check["enemies.stats"].status == "pass"


def test_audit_cli_writes_report(tmp_path: Path) -> None:
    data_dir, archive, skill_table, enemy_database = _fixture(tmp_path)
    report_path = tmp_path / "report.md"
    json_path = tmp_path / "report.json"
    result = runner.invoke(
        app,
        [
            "data",
            "audit-prts",
            "--data-dir",
            str(data_dir),
            "--prts-archive",
            str(archive),
            "--skill-table",
            str(skill_table),
            "--enemy-database",
            str(enemy_database),
            "--report",
            str(report_path),
            "--json-report",
            str(json_path),
        ],
    )
    assert result.exit_code == 0, result.output
    assert report_path.exists()
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["status"] == "pass"
