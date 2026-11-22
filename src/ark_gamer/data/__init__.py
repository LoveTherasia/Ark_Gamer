"""Data-source loaders for external game data."""

from __future__ import annotations

from .source_audit import (
    AuditFinding,
    SourceAuditReport,
    audit_stronghold_data,
)
from .stronghold_data import (
    StrongholdData,
    knowledge_bundle_from_stronghold,
    load_enemy_catalog_from_stronghold,
    load_stronghold_data,
)
from .update_check import (
    OfficialVersion,
    UpdateFinding,
    UpdateReport,
    check_for_updates,
    parse_activity_table,
)
from .versions import (
    GameVersion,
    VersionCandidate,
    detect_version,
    find_version_candidates,
    resolve_data_dir,
    resolve_mode_id,
)

__all__ = [
    "AuditFinding",
    "GameVersion",
    "OfficialVersion",
    "SourceAuditReport",
    "StrongholdData",
    "UpdateFinding",
    "UpdateReport",
    "VersionCandidate",
    "audit_stronghold_data",
    "check_for_updates",
    "detect_version",
    "find_version_candidates",
    "knowledge_bundle_from_stronghold",
    "load_enemy_catalog_from_stronghold",
    "load_stronghold_data",
    "parse_activity_table",
    "resolve_data_dir",
    "resolve_mode_id",
]
