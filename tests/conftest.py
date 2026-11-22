from __future__ import annotations

import json
from pathlib import Path

import pytest

from ark_gamer.sandbox import map_stronghold_observation

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return ROOT


@pytest.fixture(scope="session")
def examples_dir(repo_root: Path) -> Path:
    return repo_root / "data" / "examples"


@pytest.fixture(scope="session")
def enemy_catalog_path(examples_dir: Path) -> Path:
    return examples_dir / "enemy_catalog.example.json"


@pytest.fixture(scope="session")
def catalog(enemy_catalog_path: Path):
    from ark_gamer.simulator.enemy_stats import load_enemy_catalog

    return load_enemy_catalog(enemy_catalog_path)


@pytest.fixture(scope="session")
def observation_path(examples_dir: Path) -> Path:
    return examples_dir / "stronghold_observation.example.json"


@pytest.fixture
def observation_data(observation_path: Path) -> dict:
    return json.loads(observation_path.read_text(encoding="utf-8"))


@pytest.fixture
def sandbox_state(observation_data: dict):
    return map_stronghold_observation(observation_data)


@pytest.fixture(scope="session")
def knowledge_seed_path(repo_root: Path) -> Path:
    return repo_root / "data" / "knowledge" / "seed.example.json"
