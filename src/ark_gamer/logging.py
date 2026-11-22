"""Logging setup shared by the CLI and future services."""

from __future__ import annotations

import logging

from rich.logging import RichHandler

from .config import get_settings


def configure_logging(level: str | int | None = None) -> None:
    """Configure the root logger once, with Rich output when available."""

    resolved = level if level is not None else get_settings().log_level
    logging.basicConfig(
        level=resolved,
        format="%(message)s",
        datefmt="%H:%M:%S",
        handlers=[RichHandler(rich_tracebacks=True, markup=False)],
        force=True,
    )


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
