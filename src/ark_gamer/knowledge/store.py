"""SQLite-backed versioned knowledge store.

The first version keeps a simple entity/relation table rather than a graph
database. Version is a required filter on every read path: advice from an old
season must never leak into a current match.
"""

from __future__ import annotations

import json
import sqlite3
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..schemas.base import SchemaModel
from .models import (
    EntityKind,
    KnowledgeBundle,
    KnowledgeEntity,
    KnowledgeGraph,
    KnowledgeRelation,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS entities (
    entity_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    version TEXT NOT NULL,
    tags_json TEXT NOT NULL,
    data_json TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (entity_id, version)
);

CREATE INDEX IF NOT EXISTS idx_entities_version_kind
    ON entities(version, kind);

CREATE TABLE IF NOT EXISTS relations (
    relation_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    target_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    version TEXT NOT NULL,
    data_json TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (relation_id, version)
);

CREATE INDEX IF NOT EXISTS idx_relations_version
    ON relations(version);
CREATE INDEX IF NOT EXISTS idx_relations_source
    ON relations(version, source_id);
CREATE INDEX IF NOT EXISTS idx_relations_target
    ON relations(version, target_id);
"""


@dataclass(frozen=True)
class ImportStats:
    version: str
    entities: int
    relations: int


class KnowledgeStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def import_bundle(self, bundle: KnowledgeBundle) -> ImportStats:
        self.initialize()
        now = datetime.now(UTC).isoformat()
        with self._connect() as connection:
            for entity in bundle.entities:
                connection.execute(
                    """
                    INSERT INTO entities
                        (entity_id, kind, name, version, tags_json, data_json, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(entity_id, version) DO UPDATE SET
                        kind=excluded.kind,
                        name=excluded.name,
                        tags_json=excluded.tags_json,
                        data_json=excluded.data_json,
                        updated_at=excluded.updated_at
                    """,
                    (
                        entity.entity_id,
                        entity.kind.value,
                        entity.name,
                        entity.version,
                        _dump(entity.tags),
                        _dump(entity.data),
                        now,
                    ),
                )
            for relation in bundle.relations:
                connection.execute(
                    """
                    INSERT INTO relations
                        (relation_id, source_id, target_id, kind, version,
                         data_json, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(relation_id, version) DO UPDATE SET
                        source_id=excluded.source_id,
                        target_id=excluded.target_id,
                        kind=excluded.kind,
                        data_json=excluded.data_json,
                        updated_at=excluded.updated_at
                    """,
                    (
                        relation.relation_id,
                        relation.source_id,
                        relation.target_id,
                        relation.kind,
                        relation.version,
                        _dump(relation.data),
                        now,
                    ),
                )
            current_latest = self._latest_version(connection)
            latest = max(
                filter(None, (current_latest, bundle.version)),
                default=bundle.version,
            )
            connection.execute(
                """
                INSERT INTO meta(key, value) VALUES('latest_version', ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value
                """,
                (latest,),
            )
        return ImportStats(
            version=bundle.version,
            entities=len(bundle.entities),
            relations=len(bundle.relations),
        )

    def versions(self) -> list[str]:
        self.initialize()
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT DISTINCT version FROM entities ORDER BY version DESC"
            ).fetchall()
        return [str(row["version"]) for row in rows]

    def latest_version(self) -> str | None:
        self.initialize()
        with self._connect() as connection:
            return self._latest_version(connection)

    @staticmethod
    def _latest_version(connection: sqlite3.Connection) -> str | None:
        row = connection.execute("SELECT value FROM meta WHERE key='latest_version'").fetchone()
        if row is not None:
            return str(row["value"])
        row = connection.execute("SELECT MAX(version) AS version FROM entities").fetchone()
        return str(row["version"]) if row and row["version"] is not None else None

    def search(
        self,
        query: str,
        *,
        version: str | None = None,
        kind: EntityKind | None = None,
        limit: int = 20,
    ) -> list[KnowledgeEntity]:
        self.initialize()
        resolved_version = version or self.latest_version()
        if resolved_version is None:
            return []
        pattern = f"%{query.strip()}%"
        sql = (
            "SELECT * FROM entities WHERE version = ? "
            "AND (name LIKE ? OR entity_id LIKE ? OR tags_json LIKE ? OR data_json LIKE ?)"
        )
        params: list[Any] = [resolved_version, pattern, pattern, pattern, pattern]
        if kind is not None:
            sql += " AND kind = ?"
            params.append(kind.value)
        sql += " ORDER BY name, entity_id LIMIT ?"
        params.append(limit)
        with self._connect() as connection:
            rows = connection.execute(sql, params).fetchall()
        return [_entity_from_row(row) for row in rows]

    def get(self, entity_id: str, *, version: str | None = None) -> KnowledgeEntity | None:
        self.initialize()
        resolved_version = version or self.latest_version()
        if resolved_version is None:
            return None
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM entities WHERE entity_id = ? AND version = ?",
                (entity_id, resolved_version),
            ).fetchone()
        return _entity_from_row(row) if row is not None else None

    def neighbors(
        self,
        entity_id: str,
        *,
        version: str | None = None,
        depth: int = 1,
    ) -> KnowledgeGraph:
        if depth < 1:
            raise ValueError("depth must be >= 1")
        self.initialize()
        resolved_version = version or self.latest_version()
        if resolved_version is None:
            return KnowledgeGraph(version="")
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM relations WHERE version = ?", (resolved_version,)
            ).fetchall()
            entity_rows = connection.execute(
                "SELECT * FROM entities WHERE version = ?", (resolved_version,)
            ).fetchall()

        relations = [_relation_from_row(row) for row in rows]
        entities = {entity.entity_id: entity for entity in map(_entity_from_row, entity_rows)}
        adjacency: dict[str, list[tuple[str, KnowledgeRelation]]] = {}
        for relation in relations:
            adjacency.setdefault(relation.source_id, []).append((relation.target_id, relation))
            adjacency.setdefault(relation.target_id, []).append((relation.source_id, relation))

        visited = {entity_id}
        selected_edges: dict[str, KnowledgeRelation] = {}
        queue: deque[tuple[str, int]] = deque([(entity_id, 0)])
        while queue:
            current, current_depth = queue.popleft()
            if current_depth >= depth:
                continue
            for neighbor, relation in adjacency.get(current, []):
                selected_edges[relation.relation_id] = relation
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append((neighbor, current_depth + 1))

        return KnowledgeGraph(
            version=resolved_version,
            nodes=[entities[node_id] for node_id in sorted(visited) if node_id in entities],
            edges=sorted(selected_edges.values(), key=lambda edge: edge.relation_id),
        )


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _entity_from_row(row: sqlite3.Row) -> KnowledgeEntity:
    return KnowledgeEntity(
        entity_id=row["entity_id"],
        kind=EntityKind(row["kind"]),
        name=row["name"],
        version=row["version"],
        tags=json.loads(row["tags_json"]),
        data=json.loads(row["data_json"]),
    )


def _relation_from_row(row: sqlite3.Row) -> KnowledgeRelation:
    return KnowledgeRelation(
        relation_id=row["relation_id"],
        source_id=row["source_id"],
        target_id=row["target_id"],
        kind=row["kind"],
        version=row["version"],
        data=json.loads(row["data_json"]),
    )


class KnowledgeStats(SchemaModel):
    version: str
    entity_count: int
    relation_count: int
