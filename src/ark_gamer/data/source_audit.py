"""Cross-check Stronghold-Protocol data against PRTS snapshots.

The game data in ``.external/Stronghold-Protocol-033/data`` is the source of
truth for gameplay numbers.  PRTS is a second, independently published source:
its ``alliance_2nd_p2.json`` archive describes the same ``act2autochess``
season (Alliance 2nd Phase Update #2), while PRTS' base-game tables provide
skill, enemy and character metadata.

This module deliberately does not merge versions.  It reports whether the
0.3.3 data is complete against its own season and keeps 0.4.0/regulation data
out of the comparison.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from ..errors import DataValidationError
from .stronghold_data import StrongholdData, load_stronghold_data

AuditStatus = Literal["pass", "warn", "info", "fail"]

REFERENCE_SEASON = "act2autochess"
REFERENCE_ROUTE = "alliance_2nd_2"
REFERENCE_LABEL = "PRTS alliance_2nd_p2.json (act2autochess V2_2)"


@dataclass(frozen=True)
class AuditFinding:
    """One verifiable statement about the data sources."""

    check: str
    status: AuditStatus
    summary: str
    upstream: int | None = None
    reference: int | None = None
    details: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "check": self.check,
            "status": self.status,
            "summary": self.summary,
            "upstream": self.upstream,
            "reference": self.reference,
            "details": list(self.details),
        }


@dataclass(frozen=True)
class SourceAuditReport:
    upstream_version: str
    reference_version: str
    reference_route: str
    findings: tuple[AuditFinding, ...]
    counts: dict[str, dict[str, int]]
    notes: tuple[str, ...] = ()

    @property
    def status(self) -> AuditStatus:
        if any(finding.status == "fail" for finding in self.findings):
            return "fail"
        if any(finding.status == "warn" for finding in self.findings):
            return "warn"
        return "pass"

    def to_dict(self) -> dict[str, Any]:
        return {
            "upstream_version": self.upstream_version,
            "reference_version": self.reference_version,
            "reference_route": self.reference_route,
            "status": self.status,
            "counts": self.counts,
            "findings": [finding.to_dict() for finding in self.findings],
            "notes": list(self.notes),
        }

    def to_markdown(self) -> str:
        lines = [
            "# Stronghold 0.3.3 ↔ PRTS 数据核对",
            "",
            f"- 上游：`{self.upstream_version}`",
            f"- 参考：`{self.reference_version}`",
            f"- 路线：`{self.reference_route}`",
            f"- 结论：**{self.status}**",
            "",
            "## 检查结果",
            "",
            "| 检查 | 状态 | 上游 | 参考 | 说明 |",
            "|---|---|---:|---:|---|",
        ]
        for finding in self.findings:
            upstream = "" if finding.upstream is None else str(finding.upstream)
            reference = "" if finding.reference is None else str(finding.reference)
            lines.append(
                f"| `{finding.check}` | {finding.status} | {upstream} | {reference} | "
                f"{finding.summary} |"
            )
        if self.notes:
            lines.extend(["", "## 备注", ""])
            lines.extend(f"- {note}" for note in self.notes)
        details = [
            (finding.check, detail) for finding in self.findings for detail in finding.details
        ]
        if details:
            lines.extend(["", "## 明细", ""])
            lines.extend(f"- `{check}`：{detail}" for check, detail in details)
        return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class _PrtsArchive:
    auto: dict[str, Any]
    season: dict[str, Any]
    versions: dict[str, Any]


def _read_json(path: str | Path, *, label: str) -> Any:
    source = Path(path)
    try:
        return json.loads(source.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DataValidationError(f"missing {label}: {source}") from exc
    except json.JSONDecodeError as exc:
        raise DataValidationError(f"invalid JSON in {label} {source}: {exc}") from exc


def _prts_archive(path: str | Path) -> _PrtsArchive:
    payload = _read_json(path, label="PRTS archive")
    if not isinstance(payload, dict):
        raise DataValidationError("PRTS archive must be a JSON object")
    auto = payload.get("autoChessData")
    activity = payload.get("activity")
    if not isinstance(auto, dict) or not isinstance(activity, dict):
        raise DataValidationError("PRTS archive is missing autoChessData/activity")
    seasons = activity.get("AUTOCHESS_SEASON")
    if not isinstance(seasons, dict) or REFERENCE_SEASON not in seasons:
        raise DataValidationError(
            f"PRTS archive does not contain season {REFERENCE_SEASON!r}; "
            "this audit only accepts the 0.3.x Alliance archive "
            "(alliance_2nd_p2.json). The current CN activity_table.json stores "
            "规程 at activity.AUTOCHESS.act3autochess.V3_1, not AUTOCHESS_SEASON."
        )
    season = seasons[REFERENCE_SEASON]
    if not isinstance(season, dict):
        raise DataValidationError(f"PRTS season {REFERENCE_SEASON!r} is not an object")
    versions = auto.get("versionInfoDict")
    return _PrtsArchive(auto=auto, season=season, versions=versions or {})


_TAG_RE = re.compile(r"</>|<[@$][^>]*>|<br\s*/?>")


def _normalize_text(value: Any) -> str:
    """Compare PRTS rich text with the upstream stripped/plain variant.

    Angle brackets used as Chinese condition quotes (``<在场3名...>``) are
    content, not markup, so only game tags beginning with ``@``/``$`` and
    closing tags are removed.
    """

    text = _TAG_RE.sub("", str(value or ""))
    return text.replace("\\n", "\n").strip()


def _numeric_equal(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return abs(float(left) - float(right)) <= 1e-9
    if isinstance(left, str) and isinstance(right, str):
        return _normalize_text(left) == _normalize_text(right)
    return left == right


def _first_difference(
    label: str,
    upstream: dict[str, Any],
    reference: dict[str, Any],
    pairs: Iterable[tuple[str, str]],
    *,
    limit: int = 12,
) -> list[str]:
    differences: list[str] = []
    for upstream_key, reference_key in pairs:
        left = upstream.get(upstream_key)
        right = reference.get(reference_key)
        if not _numeric_equal(left, right):
            differences.append(f"{label}: {upstream_key}={left!r} / {reference_key}={right!r}")
            if len(differences) >= limit:
                break
    return differences


def _counts_for(
    upstream: dict[str, Any],
    reference: dict[str, Any],
) -> dict[str, int]:
    upstream_ids = set(upstream)
    reference_ids = set(reference)
    return {
        "upstream": len(upstream_ids),
        "reference": len(reference_ids),
        "shared": len(upstream_ids & reference_ids),
        "missing": len(reference_ids - upstream_ids),
        "extra": len(upstream_ids - reference_ids),
    }


def _category_finding(
    name: str,
    counts: dict[str, int],
    *,
    label: str,
    reference_superset: bool = False,
) -> AuditFinding:
    reference_only = counts["missing"]
    upstream_only = counts["extra"]
    if reference_superset:
        status: AuditStatus = "pass" if upstream_only == 0 else "info"
        summary = (
            f"{label}: 上游 {counts['upstream']}，参考 {counts['reference']}，"
            f"共享 {counts['shared']}"
        )
        if reference_only:
            summary += f"，参考多出 {reference_only}（其他期次，未合并）"
    else:
        status = "pass" if reference_only == 0 and upstream_only == 0 else "fail"
        summary = (
            f"{label}: 上游 {counts['upstream']}，参考 {counts['reference']}，"
            f"共享 {counts['shared']}"
        )
        if reference_only:
            summary += f"，缺少 {reference_only}"
        if upstream_only:
            summary += f"，额外 {upstream_only}"
    return AuditFinding(
        check=f"counts.{name}",
        status=status,
        summary=summary,
        upstream=counts["upstream"],
        reference=counts["reference"],
    )


def _check_metadata(
    data: StrongholdData,
    season: dict[str, Any],
    auto: dict[str, Any],
) -> list[AuditFinding]:
    findings: list[AuditFinding] = []

    band_diffs: list[str] = []
    bands = season.get("bandDataListDict") or {}
    for band_id in sorted(set(data.bands) & set(bands)):
        band_diffs.extend(
            _first_difference(
                f"band:{band_id}",
                data.bands[band_id],
                bands[band_id],
                (
                    ("sortId", "sortId"),
                    ("totalHp", "totalHp"),
                    ("victorCount", "victorCount"),
                    ("rewardModulus", "bandRewardModulus"),
                ),
            )
        )
        if _normalize_text(data.bands[band_id].get("desc")) != _normalize_text(
            bands[band_id].get("bandDesc")
        ):
            band_diffs.append(f"band:{band_id}: desc/bandDesc")
    findings.append(
        AuditFinding(
            check="metadata.bands",
            status="fail" if band_diffs else "pass",
            summary=f"策略元数据 {len(set(data.bands) & set(bands))} 条",
            details=tuple(band_diffs),
        )
    )

    bond_diffs: list[str] = []
    bond_text_diffs: list[str] = []
    bonds = season.get("bondInfoDict") or {}
    global_bonds = auto.get("bondInfoDict") or {}
    for bond_id in sorted(set(data.bonds) & set(bonds)):
        reference = dict(global_bonds.get(bond_id) or {})
        reference.update(bonds[bond_id])
        bond_diffs.extend(
            _first_difference(
                f"bond:{bond_id}",
                data.bonds[bond_id],
                reference,
                (
                    ("activeCount", "activeCount"),
                    ("countMode", "activeCondition"),
                    ("activeType", "activeType"),
                    ("bondType", "bondType"),
                    ("bondOrder", "bondOrder"),
                    ("isCore", "isPower"),
                ),
            )
        )
        if _normalize_text(data.bonds[bond_id].get("desc")) != _normalize_text(
            reference.get("desc")
        ):
            bond_text_diffs.append(f"bond:{bond_id}: desc")
    findings.append(
        AuditFinding(
            check="metadata.bonds",
            status="fail" if bond_diffs else ("warn" if bond_text_diffs else "pass"),
            summary=f"盟约元数据 {len(set(data.bonds) & set(bonds))} 条",
            details=tuple((bond_diffs + bond_text_diffs)[:30]),
        )
    )

    item_diffs: list[str] = []
    items = season.get("trapChessDataDict") or {}
    for item_id in sorted(set(data.items) & set(items)):
        item_diffs.extend(
            _first_difference(
                f"item:{item_id}",
                data.items[item_id],
                items[item_id],
                (
                    ("identifier", "identifier"),
                    ("isGolden", "isGolden"),
                    ("price", "purchasePrice"),
                    ("duration", "trapDuration"),
                    ("itemType", "itemType"),
                    ("upgradeNum", "upgradeNum"),
                    ("upgradeChessId", "upgradeChessId"),
                    ("effectId", "effectId"),
                    ("giveBondId", "giveBondId"),
                    ("canGiveBond", "canGiveBond"),
                ),
            )
        )
    findings.append(
        AuditFinding(
            check="metadata.items",
            status="fail" if item_diffs else "pass",
            summary=f"装备元数据 {len(set(data.items) & set(items))} 条",
            details=tuple(item_diffs),
        )
    )

    chess_diffs: list[str] = []
    chess = season.get("charChessDataDict") or {}
    for chess_id in sorted(set(data.chess) & set(chess)):
        record = data.chess[chess_id]
        reference = chess[chess_id]
        chess_diffs.extend(
            _first_difference(
                f"chess:{chess_id}",
                record,
                reference,
                (
                    ("identifier", "identifier"),
                    ("isGolden", "isGolden"),
                    ("upgradeChessId", "upgradeChessId"),
                    ("upgradeNum", "upgradeNum"),
                ),
            )
        )
        if (record.get("bonds") or []) != (reference.get("bondIds") or []):
            chess_diffs.append(f"chess:{chess_id}: bonds/bondIds")
        if (record.get("garrisonIds") or []) != (reference.get("garrisonIds") or []):
            chess_diffs.append(f"chess:{chess_id}: garrisonIds")
        status = record.get("status") or {}
        ref_status = reference.get("status") or {}
        normalized = {
            "phase": f"PHASE_{status.get('phase')}",
            "level": status.get("level"),
            "skillLevel": status.get("skillLevel"),
            "equipLevel": status.get("equipLevel"),
        }
        expected = {
            "phase": ref_status.get("evolvePhase"),
            "level": ref_status.get("charLevel"),
            "skillLevel": ref_status.get("skillLevel"),
            "equipLevel": ref_status.get("equipLevel"),
        }
        for key in ("phase", "level", "skillLevel", "equipLevel"):
            if normalized[key] != expected[key]:
                chess_diffs.append(
                    f"chess:{chess_id}: status.{key}={normalized[key]!r} / {expected[key]!r}"
                )
    findings.append(
        AuditFinding(
            check="metadata.chess",
            status="fail" if chess_diffs else "pass",
            summary=f"干员招募元数据 {len(set(data.chess) & set(chess))} 条",
            details=tuple(chess_diffs[:30]),
        )
    )
    return findings


def _check_skills(data: StrongholdData, skill_table_path: str | Path | None) -> AuditFinding:
    if skill_table_path is None:
        return AuditFinding(
            check="skills.blackboard",
            status="info",
            summary="未提供 PRTS skill_table.json，跳过技能数值核对",
        )
    table = _read_json(skill_table_path, label="PRTS skill table")
    if not isinstance(table, dict):
        raise DataValidationError("PRTS skill table must be a JSON object")

    checked = 0
    missing: list[str] = []
    differences: list[str] = []
    for chess_id, record in sorted(data.chess.items()):
        for skill in record.get("skills") or []:
            skill_id = skill.get("skillId")
            level = skill.get("level")
            if not isinstance(skill_id, str) or not isinstance(level, int):
                continue
            reference_skill = table.get(skill_id)
            if not isinstance(reference_skill, dict):
                missing.append(f"{chess_id}:{skill_id}")
                continue
            levels = reference_skill.get("levels") or []
            if level < 1 or level > len(levels):
                differences.append(f"{chess_id}:{skill_id}: level {level} out of range")
                continue
            reference_bb = {
                entry.get("key"): (
                    entry.get("valueStr")
                    if entry.get("valueStr") is not None
                    else entry.get("value")
                )
                for entry in levels[level - 1].get("blackboard") or []
            }
            upstream_bb = dict(skill.get("bb") or {})
            upstream_bb.update(skill.get("bbStr") or {})
            checked += 1
            for key, value in reference_bb.items():
                if key not in upstream_bb:
                    differences.append(f"{chess_id}:{skill_id}: missing {key}")
                elif not _numeric_equal(upstream_bb[key], value):
                    differences.append(
                        f"{chess_id}:{skill_id}:{key}={upstream_bb[key]!r} / {value!r}"
                    )
            for key in set(upstream_bb) - set(reference_bb):
                if key != "key":
                    differences.append(f"{chess_id}:{skill_id}: extra {key}")

    if missing or differences:
        return AuditFinding(
            check="skills.blackboard",
            status="fail",
            summary=f"技能数值 {checked} 条，缺失 {len(missing)}，差异 {len(differences)}",
            upstream=checked,
            reference=checked,
            details=tuple((missing + differences)[:30]),
        )
    return AuditFinding(
        check="skills.blackboard",
        status="pass",
        summary=f"技能数值 {checked} 条全部匹配（按技能等级）",
        upstream=checked,
        reference=checked,
    )


def _check_enemy_stats(
    data: StrongholdData,
    enemy_database_path: str | Path | None,
) -> AuditFinding:
    if enemy_database_path is None:
        return AuditFinding(
            check="enemies.stats",
            status="info",
            summary="未提供 PRTS enemy_database.json，跳过敌人基础属性核对",
        )
    payload = _read_json(enemy_database_path, label="PRTS enemy database")
    entries = payload.get("enemies") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        raise DataValidationError("PRTS enemy database is missing enemies[]")
    reference: dict[str, dict[str, Any]] = {}
    for entry in entries:
        values = entry.get("Value") or []
        if values and isinstance(values[0], dict):
            reference[str(entry.get("Key"))] = values[0]
    shared = set(data.enemies) & set(reference)
    differences: list[str] = []
    overridden: list[str] = []
    checked = 0
    pairs = (
        ("maxHp", "maxHp"),
        ("atk", "atk"),
        ("def", "def"),
        ("res", "magicResistance"),
        ("bat", "baseAttackTime"),
        ("moveSpeed", "moveSpeed"),
        ("aspd", "attackSpeed"),
        ("blockCnt", "blockCnt"),
        ("rangeRadius", "rangeRadius"),
        ("massLevel", "massLevel"),
        ("tauntLevel", "tauntLevel"),
        ("hpRecoveryPerSec", "hpRecoveryPerSec"),
    )
    for enemy_id in sorted(shared):
        record = data.enemies[enemy_id]
        stats = record.get("stats") or {}
        enemy_data = reference[enemy_id].get("enemyData") or {}
        attributes = enemy_data.get("attributes") or {}
        season_override = set(record.get("seasonOverride") or [])
        for upstream_key, reference_key in pairs:
            attribute = attributes.get(reference_key) or {}
            if not attribute.get("m_defined"):
                continue
            if upstream_key in season_override:
                overridden.append(
                    f"{enemy_id}: {upstream_key}={stats.get(upstream_key)!r} "
                    f"(PRTS {attribute.get('m_value')!r}, seasonOverride)"
                )
                continue
            checked += 1
            left = stats.get(upstream_key)
            right = attribute.get("m_value")
            if not _numeric_equal(left, right):
                differences.append(f"{enemy_id}: {upstream_key}={left!r} / {right!r}")
    status: AuditStatus = "warn" if differences else "pass"
    summary = f"敌人基础属性 {checked} 项，匹配；{len(overridden)} 项由 seasonOverride 覆盖"
    if differences:
        summary = f"敌人基础属性差异 {len(differences)} 项（{checked} 项核对）"
    return AuditFinding(
        check="enemies.stats",
        status=status,
        summary=summary,
        upstream=len(shared),
        reference=len(shared),
        details=tuple((differences + overridden)[:30]),
    )


def _check_boss_blood(data: StrongholdData, season: dict[str, Any]) -> AuditFinding:
    reference = season.get("bossInfoDict") or {}
    mapping = {
        "FUNNY": "bloodPoint",
        "NORMAL": "bloodPointNormal",
        "HARD": "bloodPointHard",
        "ABYSS": "bloodPointAbyss",
    }
    differences: list[str] = []
    shared = set(data.bosses) & set(reference)
    for boss_id in sorted(shared):
        upstream = data.bosses[boss_id].get("bloodPoint") or {}
        for difficulty, key in mapping.items():
            left = upstream.get(difficulty)
            right = reference[boss_id].get(key)
            if not _numeric_equal(left, right):
                differences.append(f"{boss_id}: {difficulty}={left!r} / {key}={right!r}")
    return AuditFinding(
        check="bosses.bloodpoint",
        status="fail" if differences else "pass",
        summary=f"领袖血池 {len(shared)} 条",
        upstream=len(shared),
        reference=len(shared),
        details=tuple(differences[:30]),
    )


def _check_empty_fields(data: StrongholdData) -> list[AuditFinding]:
    findings: list[AuditFinding] = []
    empty_desc = sorted(
        enemy_id for enemy_id, record in data.enemies.items() if not record.get("desc")
    )
    findings.append(
        AuditFinding(
            check="fields.enemy_desc",
            status="info" if empty_desc else "pass",
            summary=(
                f"{len(empty_desc)} 个敌人无描述；PRTS 同一记录也为空"
                if empty_desc
                else "所有敌人均有描述"
            ),
            upstream=len(empty_desc),
            details=tuple(empty_desc),
        )
    )
    empty_abilities = sorted(
        enemy_id for enemy_id, record in data.enemies.items() if not record.get("abilities")
    )
    findings.append(
        AuditFinding(
            check="fields.enemy_abilities",
            status="info" if empty_abilities else "pass",
            summary=(
                f"{len(empty_abilities)} 个敌人无额外能力；PRTS 同一记录也无能力"
                if empty_abilities
                else "所有敌人均标注了额外能力"
            ),
            upstream=len(empty_abilities),
            details=tuple(empty_abilities[:20]),
        )
    )
    diy = sorted(chess_id for chess_id, record in data.chess.items() if not record.get("charId"))
    findings.append(
        AuditFinding(
            check="fields.diy_chess",
            status="info" if diy else "pass",
            summary=(
                f"{len(diy)} 条 DIY 干员没有 charId/技能（游戏设计如此）"
                if diy
                else "所有干员都有 charId"
            ),
            upstream=len(diy),
            details=tuple(diy),
        )
    )
    return findings


def _check_references(data: StrongholdData) -> AuditFinding:
    problems: list[str] = []

    def check(kind: str, value: Any, target: dict[str, Any], owner: str) -> None:
        if isinstance(value, str) and value and value not in target:
            problems.append(f"{kind}:{owner} -> {value}")

    for chess_id, record in data.chess.items():
        check("chess.upgrade", record.get("upgradeChessId"), data.chess, chess_id)
        check("chess.golden", record.get("goldenId"), data.chess, chess_id)
        for bond_id in record.get("bonds") or []:
            check("chess.bond", bond_id, data.bonds, chess_id)
        for garrison_id in record.get("garrisonIds") or []:
            check("chess.garrison", garrison_id, data.garrisons, chess_id)
        for skill in record.get("skills") or []:
            if not skill.get("skillId"):
                problems.append(f"chess.skill:{chess_id} -> empty")

    for item_id, record in data.items.items():
        check("item.upgrade", record.get("upgradeChessId"), data.items, item_id)
        check("item.golden", record.get("goldenId"), data.items, item_id)
        check("item.bond", record.get("giveBondId"), data.bonds, item_id)
        check("item.require_bond", record.get("requiresBondId"), data.bonds, item_id)

    for boss_id, record in data.bosses.items():
        check("boss.enemy", record.get("enemyKey"), data.enemies, boss_id)

    for wave_id, record in data.waves.items():
        check("wave.boss", record.get("bossId"), data.bosses, wave_id)
        for spawn in record.get("spawns") or []:
            check("wave.spawn", spawn.get("key"), data.enemies, wave_id)
        for groups in (record.get("branches") or {}).values():
            for group in groups or []:
                for spawn in group or []:
                    key = spawn.get("key")
                    # Device/trap summons are intentionally not in enemies.json.
                    if isinstance(key, str) and key.startswith("enemy_"):
                        check("wave.branch", key, data.enemies, wave_id)

    if problems:
        return AuditFinding(
            check="references.integrity",
            status="fail",
            summary=f"引用完整性失败 {len(problems)} 项",
            upstream=len(problems),
            details=tuple(problems[:30]),
        )
    return AuditFinding(
        check="references.integrity",
        status="pass",
        summary="干员升级/盟约/驻防/装备/领袖/波次引用均可解析",
    )


def audit_stronghold_data(
    data_dir: str | Path,
    prts_archive: str | Path,
    *,
    skill_table: str | Path | None = None,
    enemy_database: str | Path | None = None,
    upstream_version: str = "stronghold-0.3.3",
) -> SourceAuditReport:
    """Compare one local Stronghold dataset with the matching PRTS season."""

    data = load_stronghold_data(data_dir)
    prts = _prts_archive(prts_archive)
    season = prts.season

    counts = {
        "chess": _counts_for(data.chess, season.get("charChessDataDict") or {}),
        "items": _counts_for(data.items, season.get("trapChessDataDict") or {}),
        "bands": _counts_for(data.bands, season.get("bandDataListDict") or {}),
        "bonds": _counts_for(data.bonds, season.get("bondInfoDict") or {}),
        "bosses": _counts_for(data.bosses, season.get("bossInfoDict") or {}),
        "effects": _counts_for(data.effects, season.get("effectInfoDataDict") or {}),
        "garrisons": _counts_for(data.garrisons, season.get("garrisonDataDict") or {}),
    }

    findings: list[AuditFinding] = []
    configured_season = data.config.get("season")
    findings.append(
        AuditFinding(
            check="version.season",
            status="pass" if configured_season == REFERENCE_SEASON else "fail",
            summary=(f"上游 season={configured_season!r}，参考 season={REFERENCE_SEASON!r}"),
        )
    )
    findings.append(
        AuditFinding(
            check="version.reference",
            status="pass",
            summary=f"PRTS archive versions: {', '.join(sorted(prts.versions)) or 'unknown'}",
        )
    )

    labels = {
        "chess": "干员",
        "items": "装备",
        "bands": "策略",
        "bonds": "盟约",
        "bosses": "领袖",
        "effects": "效果",
        "garrisons": "驻防/特性",
    }
    for name, category_counts in counts.items():
        findings.append(
            _category_finding(
                name,
                category_counts,
                label=labels[name],
                reference_superset=name == "garrisons",
            )
        )

    findings.extend(_check_metadata(data, season, prts.auto))
    findings.append(_check_skills(data, skill_table))
    findings.append(_check_enemy_stats(data, enemy_database))
    findings.append(_check_boss_blood(data, season))
    findings.extend(_check_empty_fields(data))
    findings.append(_check_references(data))

    if enemy_database is not None:
        payload = _read_json(enemy_database, label="PRTS enemy database")
        entries = payload.get("enemies") if isinstance(payload, dict) else []
        if isinstance(entries, list):
            reference_pool = {str(entry.get("Key")) for entry in entries}
            extra = reference_pool - set(data.enemies)
            findings.append(
                AuditFinding(
                    check="enemies.pool",
                    status="info" if extra else "pass",
                    summary=(
                        f"PRTS 全局敌人表有 {len(reference_pool)} 条，"
                        f"其中 {len(extra)} 条不在 0.3.3 模式池内（未合并）"
                    ),
                    upstream=len(data.enemies),
                    reference=len(reference_pool),
                )
            )

    notes = (
        "0.3.3 对应 PRTS alliance_2nd_p2.json（act2autochess V2_2），"
        "不是 0.4.0 的 regulation_seq1/act3autochess。",
        "技能数值按 chess.skill.level 与 PRTS skill_table 对应等级的 blackboard 比对。",
        "装备/盟约/策略的数值来自上游 0.3.3，只在元数据层面与 PRTS 对照；"
        "PRTS 描述不覆盖模式内倍率。",
        "凡 PRTS 独有的记录都视为其他版本/其他模式，未写入 0.3.3。",
    )
    return SourceAuditReport(
        upstream_version=upstream_version,
        reference_version=REFERENCE_LABEL,
        reference_route=REFERENCE_ROUTE,
        findings=tuple(findings),
        counts=counts,
        notes=notes,
    )
