"""Project-wide exception types."""

from __future__ import annotations


class ArkGamerError(Exception):
    """Base class for expected, user-facing failures."""


class ConfigurationError(ArkGamerError):
    """The local configuration is incomplete or invalid."""


class DataValidationError(ArkGamerError):
    """An input document does not satisfy the project schema."""


class UnknownScalingKeyError(ArkGamerError):
    """A difficulty, mode, or player count is missing from a scaling profile."""


class SimulatorNotAvailableError(ArkGamerError):
    """The requested simulator is not implemented (or not calibrated) yet."""


class StrongholdError(ArkGamerError):
    """Base class for sandbox / stronghold-mcp integration failures."""


class StrongholdTransportError(StrongholdError):
    """The MCP transport could not be started or called."""


class StrongholdActionError(StrongholdError):
    """The game rejected an action, or the action lacks a sandbox identifier."""


class PcPlatformError(ArkGamerError):
    """A Windows-only operation was requested on another platform."""


class CaptureUnavailableError(ArkGamerError):
    """A screen-capture backend is missing or failed to initialize."""


class VisionUnavailableError(ArkGamerError):
    """A vision-anchor backend is missing or not implemented yet."""
