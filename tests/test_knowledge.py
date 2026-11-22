from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from ark_gamer.knowledge import (
    EntityKind,
    KnowledgeBundle,
    KnowledgeEntity,
    KnowledgeStore,
)


def _bundle(path: Path) -> KnowledgeBundle:
    return KnowledgeBundle.model_validate_json(path.read_text(encoding="utf-8"))


def test_import_search_and_version_filter(tmp_path: Path, knowledge_seed_path: Path) -> None:
    store = KnowledgeStore(tmp_path / "knowledge.db")
    bundle = _bundle(knowledge_seed_path)
    stats = store.import_bundle(bundle)
    assert stats.entities == 7
    assert stats.relations == 5
    assert store.latest_version() == "example-2026-11"

    results = store.search("先锋")
    assert len(results) == 1
    assert results[0].entity_id == "operator.example.vanguard"
    assert results[0].kind is EntityKind.OPERATOR

    assert store.search("先锋", version="older-version") == []
    assert store.get("operator.example.vanguard") is not None
    assert store.get("missing") is None
    assert store.versions() == ["example-2026-11"]


def test_reimport_is_idempotent(tmp_path: Path, knowledge_seed_path: Path) -> None:
    store = KnowledgeStore(tmp_path / "knowledge.db")
    bundle = _bundle(knowledge_seed_path)
    store.import_bundle(bundle)
    store.import_bundle(bundle)
    results = store.search("operator.example.vanguard", limit=10)
    assert len(results) == 1


def test_relation_subgraph(tmp_path: Path, knowledge_seed_path: Path) -> None:
    store = KnowledgeStore(tmp_path / "knowledge.db")
    store.import_bundle(_bundle(knowledge_seed_path))

    graph = store.neighbors("operator.example.vanguard", depth=1)
    node_ids = {node.entity_id for node in graph.nodes}
    assert "operator.example.vanguard" in node_ids
    assert "bond.example.assault" in node_ids
    assert "equipment.example.blade" in node_ids
    assert len(graph.edges) >= 3

    deeper = store.neighbors("operator.example.vanguard", depth=2)
    assert len(deeper.nodes) > len(graph.nodes)


def test_bundle_version_mismatch_rejected(knowledge_seed_path: Path) -> None:
    bundle = _bundle(knowledge_seed_path)
    entity = KnowledgeEntity(
        entity_id="x",
        kind=EntityKind.OTHER,
        name="x",
        version="different",
    )
    with pytest.raises(ValidationError, match="bundle version"):
        KnowledgeBundle(version=bundle.version, entities=[entity])


def test_empty_store_has_no_version(tmp_path: Path) -> None:
    store = KnowledgeStore(tmp_path / "empty.db")
    assert store.latest_version() is None
    assert store.search("anything") == []


def test_seed_is_valid_json(knowledge_seed_path: Path) -> None:
    payload = json.loads(knowledge_seed_path.read_text(encoding="utf-8"))
    assert payload["version"] == "example-2026-11"
