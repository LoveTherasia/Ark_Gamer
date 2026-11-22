"""Local settings loaded from environment variables and `.env`."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration.

    All variables use the ``ARK_GAMER_`` prefix. List values (for example
    ``ARK_GAMER_STRONGHOLD_ARGS``) are parsed as JSON arrays.
    """

    model_config = SettingsConfigDict(
        env_prefix="ARK_GAMER_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ark-gamer"
    log_level: str = "INFO"

    data_dir: Path = Field(default=Path("data"))
    knowledge_db: Path = Field(default=Path("data/knowledge/knowledge.db"))

    # Generated Stronghold-Protocol data.  When unset, the loader auto-detects
    # the newest local/external data set (act3autochess@V3_1 over act2 V2_2).
    stronghold_data_dir: Path | None = None
    stronghold_version: str | None = None
    stronghold_versions_dir: Path = Field(default=Path("data/versions"))
    activity_table: Path | None = None

    stronghold_command: str = "node"
    stronghold_args: list[str] = Field(default_factory=list)
    stronghold_timeout_s: float = Field(default=30.0, gt=0)

    @property
    def examples_dir(self) -> Path:
        return self.data_dir / "examples"

    @property
    def captures_dir(self) -> Path:
        return self.data_dir / "captures"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
