"""Versioned knowledge entities and relations."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import Field, model_validator

from ..schemas.base import SchemaModel


class EntityKind(StrEnum):
    OPERATOR = "operator"
    BOND = "bond"
    STRATEGY = "strategy"
    EQUIPMENT = "equipment"
    ENEMY = "enemy"
    MECHANIC = "mechanic"
    OTHER = "other"


class KnowledgeEntity(SchemaModel):
    entity_id: str = Field(min_length=1)
    kind: EntityKind
    name: str = ""
    version: str = Field(min_length=1)
    tags: list[str] = Field(default_factory=list)
    data: dict[str, Any] = Field(default_factory=dict)


class KnowledgeRelation(SchemaModel):
    relation_id: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    target_id: str = Field(min_length=1)
    kind: str = Field(min_length=1)
    version: str = Field(min_length=1)
    data: dict[str, Any] = Field(default_factory=dict)


class KnowledgeBundle(SchemaModel):
    version: str = Field(min_length=1)
    entities: list[KnowledgeEntity] = Field(default_factory=list)
    relations: list[KnowledgeRelation] = Field(default_factory=list)

    @model_validator(mode="after")
    def _single_version(self) -> KnowledgeBundle:
        mismatched = [
            entity.entity_id for entity in self.entities if entity.version != self.version
        ]
        mismatched.extend(
            relation.relation_id for relation in self.relations if relation.version != self.version
        )
        if mismatched:
            raise ValueError(
                "all entities and relations must match the bundle version "
                f"{self.version!r}: {', '.join(mismatched)}"
            )
        return self


class KnowledgeGraph(SchemaModel):
    version: str
    nodes: list[KnowledgeEntity] = Field(default_factory=list)
    edges: list[KnowledgeRelation] = Field(default_factory=list)
