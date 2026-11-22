"""Sandbox integration: stronghold-mcp observation/action adapter."""

from __future__ import annotations

from .mcp_transport import McpToolTransport
from .stronghold import (
    DEFAULT_STRONGHOLD_BOARD,
    StrongholdAdapter,
    StrongholdToolNames,
    ToolTransport,
    WireAction,
    map_stronghold_observation,
    to_stronghold_action,
)

__all__ = [
    "DEFAULT_STRONGHOLD_BOARD",
    "McpToolTransport",
    "StrongholdAdapter",
    "StrongholdToolNames",
    "ToolTransport",
    "WireAction",
    "map_stronghold_observation",
    "to_stronghold_action",
]
