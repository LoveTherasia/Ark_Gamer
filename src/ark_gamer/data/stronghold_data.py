"""Load the real Stronghold-Protocol data files into project schemas.

The game's `enemies.json` carries base stats; `config.json` carries a per-mode,
per-round `enemyScale` table. This module keeps that distinction explicit:
base values are not treated as effective values.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..errors import DataValidationError
from ..knowledge.models import (
    EntityKind,
    KnowledgeBundle,
    KnowledgeEntity,
    KnowledgeRelation,
)
from ..schemas.enemy import (
    EnemyBaseStats,
    EnemyCatalog,
    EnemyDefinition,
    ScalingProfile,
    StatMultipliers,
)


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DataValidationError(f"missing Stronghold data file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise DataValidationError(f"invalid JSON in {path}: {exc}") from exc


@dataclass(frozen=True)
class StrongholdData:
    root: Path
    config: dict[str, Any]
    chess: dict[str, Any]
    enemies: dict[str, Any]
    items: dict[str, Any]
    bonds: dict[str, Any]
    bosses: dict[str, Any]
    waves: dict[str, Any]
    stages: dict[str, Any]
    garrisons: dict[str, Any]
    bands: dict[str, Any]
    effects: dict[str, Any]
    tokens: dict[str, Any]

    def summary(self) -> dict[str, int]:
        return {
            "chess": len(self.chess),
            "enemies": len(self.enemies),
            "items": len(self.items),
            "bonds": len(self.bonds),
            "bosses": len(self.bosses),
            "waves": len(self.waves),
            "stages": len(self.stages),
            "garrisons": len(self.garrisons),
            "bands": len(self.bands),
            "effects": len(self.effects),
            "tokens": len(self.tokens),
        }


def load_stronghold_data(data_dir: str | Path) -> StrongholdData:
    root = Path(data_dir)
    values = {
        name: _read_json(root / f"{name}.json")
        for name in (
            "config",
            "chess",
            "enemies",
            "items",
            "bonds",
            "bosses",
            "waves",
            "stages",
            "garrisons",
            "bands",
        )
    }
    # Effects/tokens are present in the full 0.3.3 dataset but older fixtures
    # only cover the core combat files. Treat them as optional supplements.
    for name in ("effects", "tokens"):
        path = root / f"{name}.json"
        values[name] = _read_json(path) if path.exists() else {}
    for name, value in values.items():
        if not isinstance(value, dict):
            raise DataValidationError(f"{name}.json must contain a JSON object")
    return StrongholdData(root=root, **values)


def load_enemy_catalog_from_stronghold(
    data_dir: str | Path,
    mode_id: str = "mode_single_normal",
    *,
    data_version: str = "stronghold-0.3.3",
) -> EnemyCatalog:
    """Build an `EnemyCatalog` from a Stronghold-Protocol `data/` directory."""

    root = Path(data_dir)
    config = _read_json(root / "config.json")
    enemies = _read_json(root / "enemies.json")
    if not isinstance(config, dict) or not isinstance(enemies, dict):
        raise DataValidationError("Stronghold config/enemies must be JSON objects")

    modes = config.get("modes")
    if not isinstance(modes, dict) or mode_id not in modes:
        known = ", ".join(sorted(modes)[:8]) if isinstance(modes, dict) else "none"
        raise DataValidationError(f"unknown mode {mode_id!r}; known: {known}")
    mode = modes[mode_id]
    if not isinstance(mode, dict):
        raise DataValidationError(f"mode {mode_id!r} is not an object")

    rounds: dict[int, StatMultipliers] = {}
    for round_key, row in (mode.get("enemyScale") or {}).items():
        if not isinstance(row, dict):
            continue
        try:
            round_number = int(round_key)
        except (TypeError, ValueError):
            continue
        rounds[round_number] = StatMultipliers(
            hp=float(row.get("hp", 1.0)),
            atk=float(row.get("atk", 1.0)),
            move_speed=float(row.get("speed", 1.0)),
        )

    definitions: list[EnemyDefinition] = []
    for enemy_id, raw in enemies.items():
        if not isinstance(raw, dict):
            continue
        stats = raw.get("stats")
        if not isinstance(stats, dict) or stats.get("maxHp") is None:
            continue
        try:
            base = EnemyBaseStats(
                hp=float(stats["maxHp"]),
                atk=float(stats.get("atk", 0)),
                defense=float(stats.get("def", 0)),
                res=min(100.0, max(0.0, float(stats.get("res", 0)))),
                attack_interval=float(stats.get("bat", 1.0)),
                move_speed=float(stats.get("moveSpeed", 1.0)),
                block=int(stats.get("blockCnt", 0)),
                weight=int(stats.get("massLevel", 0)),
                tags=[tag for tag in raw.get("tags", []) if isinstance(tag, str)],
            )
        except (TypeError, ValueError):
            continue
        definitions.append(
            EnemyDefinition(
                enemy_id=str(enemy_id),
                name=str(raw.get("name") or enemy_id),
                base=base,
                tags=[tag for tag in raw.get("tags", []) if isinstance(tag, str)],
                notes=f"Stronghold data; rank={raw.get('rank')}",
            )
        )

    if not definitions:
        raise DataValidationError(f"no usable enemies in {root / 'enemies.json'}")

    profile = ScalingProfile(
        profile_id=f"stronghold-{mode_id}",
        data_version=data_version,
        rounds=rounds,
    )
    return EnemyCatalog(
        data_version=data_version,
        profile=profile,
        enemies=definitions,
    )


def knowledge_bundle_from_stronghold(
    data_dir: str | Path,
    *,
    version: str = "stronghold-0.3.3",
) -> KnowledgeBundle:
    """Load every major Stronghold record into the versioned knowledge schema."""

    data = load_stronghold_data(data_dir)
    entities: list[KnowledgeEntity] = []
    relations: list[KnowledgeRelation] = []
    entity_ids: set[str] = set()
    relation_ids: set[str] = set()

    def add_entity(
        entity_id: str,
        kind: EntityKind,
        name: str,
        raw: dict[str, Any],
        tags: list[str] | None = None,
    ) -> None:
        if entity_id in entity_ids:
            return
        entity_ids.add(entity_id)
        entities.append(
            KnowledgeEntity(
                entity_id=entity_id,
                kind=kind,
                name=name or entity_id,
                version=version,
                tags=sorted({tag for tag in (tags or []) if tag}),
                data=raw,
            )
        )

    def add_relation(
        relation_id: str,
        source_id: str,
        target_id: str,
        kind: str,
    ) -> None:
        if relation_id in relation_ids:
            return
        relation_ids.add(relation_id)
        relations.append(
            KnowledgeRelation(
                relation_id=relation_id,
                source_id=source_id,
                target_id=target_id,
                kind=kind,
                version=version,
            )
        )

    for chess_id, raw in data.chess.items():
        if not isinstance(raw, dict):
            continue
        tags = [str(tag) for tag in raw.get("bonds") or []]
        for key in ("profession", "position", "subProfessionName", "nationId"):
            value = raw.get(key)
            if isinstance(value, str):
                tags.append(value)
        add_entity(
            str(raw.get("chessId") or chess_id),
            EntityKind.OPERATOR,
            str(raw.get("name") or chess_id),
            raw,
            tags,
        )
        for bond_id in raw.get("bonds") or []:
            add_relation(
                f"rel:{chess_id}:bond:{bond_id}",
                str(raw.get("chessId") or chess_id),
                str(bond_id),
                "contributes_to_bond",
            )
        for index, skill in enumerate(raw.get("skills") or []):
            if not isinstance(skill, dict) or not skill.get("skillId"):
                continue
            skill_id = str(skill["skillId"])
            add_entity(
                skill_id,
                EntityKind.MECHANIC,
                str(skill.get("name") or skill_id),
                skill,
                ["skill", str(skill.get("skillType") or "")],
            )
            add_relation(
                f"rel:{chess_id}:skill:{skill_id}:{index}",
                str(raw.get("chessId") or chess_id),
                skill_id,
                "has_skill",
            )
        for token_id in raw.get("tokens") or []:
            if isinstance(token_id, str):
                add_relation(
                    f"rel:{chess_id}:token:{token_id}",
                    str(raw.get("chessId") or chess_id),
                    f"token:{token_id}",
                    "has_token",
                )
        for garrison_id in raw.get("garrisonIds") or []:
            add_relation(
                f"rel:{chess_id}:garrison:{garrison_id}",
                str(raw.get("chessId") or chess_id),
                str(garrison_id),
                "has_garrison",
            )

    for bond_id, raw in data.bonds.items():
        if not isinstance(raw, dict):
            continue
        add_entity(
            str(bond_id),
            EntityKind.BOND,
            str(raw.get("name") or bond_id),
            raw,
            [str(tag) for tag in raw.get("tags") or []],
        )
        effect_id = raw.get("effectId")
        if isinstance(effect_id, str):
            add_relation(
                f"rel:bond:{bond_id}:effect:{effect_id}",
                str(bond_id),
                f"effect:{effect_id}",
                "has_effect",
            )

    for item_id, raw in data.items.items():
        if not isinstance(raw, dict):
            continue
        item_key = str(raw.get("itemId") or item_id)
        add_entity(
            item_key,
            EntityKind.EQUIPMENT,
            str(raw.get("name") or item_id),
            raw,
            [str(tag) for tag in raw.get("tags") or []],
        )
        effect_id = raw.get("effectId")
        if isinstance(effect_id, str):
            add_relation(
                f"rel:item:{item_id}:effect:{effect_id}",
                item_key,
                f"effect:{effect_id}",
                "has_effect",
            )
        for field, kind in (("giveBondId", "grants_bond"), ("requiresBondId", "requires_bond")):
            bond_id = raw.get(field)
            if isinstance(bond_id, str):
                add_relation(
                    f"rel:item:{item_id}:{kind}:{bond_id}",
                    item_key,
                    bond_id,
                    kind,
                )

    for enemy_id, raw in data.enemies.items():
        if not isinstance(raw, dict):
            continue
        add_entity(
            str(raw.get("key") or enemy_id),
            EntityKind.ENEMY,
            str(raw.get("name") or enemy_id),
            raw,
            [str(tag) for tag in raw.get("tags") or []],
        )

    for boss_id, raw in data.bosses.items():
        if not isinstance(raw, dict):
            continue
        entity_id = f"boss:{boss_id}"
        add_entity(
            entity_id,
            EntityKind.ENEMY,
            str(raw.get("name") or boss_id),
            raw,
            ["boss"],
        )
        enemy_key = raw.get("enemyKey")
        if isinstance(enemy_key, str):
            add_relation(
                f"rel:{boss_id}:enemy:{enemy_key}",
                entity_id,
                enemy_key,
                "uses_enemy",
            )

    for wave_id, raw in data.waves.items():
        if not isinstance(raw, dict):
            continue
        add_entity(wave_id, EntityKind.MECHANIC, wave_id, raw, ["wave", str(raw.get("kind") or "")])
        spawned: set[str] = set()
        for spawn in raw.get("spawns") or []:
            if isinstance(spawn, dict) and isinstance(spawn.get("key"), str):
                spawned.add(spawn["key"])
        for groups in (raw.get("branches") or {}).values():
            for group in groups or []:
                for spawn in group or []:
                    if isinstance(spawn, dict) and isinstance(spawn.get("key"), str):
                        spawned.add(spawn["key"])
        for enemy_key in sorted(spawned):
            add_relation(
                f"rel:{wave_id}:spawn:{enemy_key}",
                wave_id,
                enemy_key,
                "spawns_enemy",
            )
        wave_boss_id = raw.get("bossId")
        if isinstance(wave_boss_id, str):
            add_relation(
                f"rel:{wave_id}:boss:{wave_boss_id}",
                wave_id,
                f"boss:{wave_boss_id}",
                "summons_boss",
            )

    for stage_id, raw in data.stages.items():
        if isinstance(raw, dict):
            add_entity(
                f"stage:{stage_id}",
                EntityKind.MECHANIC,
                str(raw.get("name") or stage_id),
                raw,
                ["stage"],
            )

    for band_id, raw in data.bands.items():
        if not isinstance(raw, dict):
            continue
        add_entity(
            str(raw.get("bandId") or band_id),
            EntityKind.STRATEGY,
            str(raw.get("name") or band_id),
            raw,
            [str(tag) for tag in raw.get("tags") or []],
        )
        for bond_id in raw.get("bondIds") or []:
            add_relation(
                f"rel:band:{band_id}:bond:{bond_id}",
                str(raw.get("bandId") or band_id),
                str(bond_id),
                "strategy_synergy",
            )
        effect_id = raw.get("effectId")
        if isinstance(effect_id, str):
            add_relation(
                f"rel:band:{band_id}:effect:{effect_id}",
                str(raw.get("bandId") or band_id),
                f"effect:{effect_id}",
                "has_effect",
            )

    for effect_id, raw in data.effects.items():
        if not isinstance(raw, dict):
            continue
        add_entity(
            f"effect:{raw.get('effectId') or effect_id}",
            EntityKind.MECHANIC,
            str(raw.get("name") or effect_id),
            raw,
            ["effect", str(raw.get("effectType") or "")],
        )

    for garrison_id, raw in data.garrisons.items():
        if not isinstance(raw, dict):
            continue
        add_entity(
            str(raw.get("garrisonId") or garrison_id),
            EntityKind.MECHANIC,
            str(raw.get("desc") or garrison_id),
            raw,
            ["garrison", str(raw.get("eventType") or "")],
        )
        for owner in raw.get("owners") or []:
            add_relation(
                f"rel:garrison:{garrison_id}:owner:{owner}",
                str(raw.get("garrisonId") or garrison_id),
                str(owner),
                "available_to",
            )

    for token_id, raw in data.tokens.items():
        if not isinstance(raw, dict):
            continue
        add_entity(
            f"token:{raw.get('tokenId') or token_id}",
            EntityKind.OTHER,
            str(raw.get("name") or token_id),
            raw,
            ["token", str(raw.get("kind") or "")],
        )

    # Drop relations whose target was not loaded (e.g. a future content set).
    relations = [
        relation
        for relation in relations
        if relation.source_id in entity_ids and relation.target_id in entity_ids
    ]
    return KnowledgeBundle(version=version, entities=entities, relations=relations)
