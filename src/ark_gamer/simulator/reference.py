"""Optional bridge to the upstream JavaScript battle simulator.

`stronghold-mcp` owns the authoritative client-side simulator. The project plan
allows a Node subprocess as a reference implementation, but the bridge is not
implemented in the v0.1 scaffold.
"""

from __future__ import annotations

from pathlib import Path

from ..errors import SimulatorNotAvailableError
from ..schemas.simulation import Fidelity, SimulationResult
from ..schemas.state import GameState


class NodeReferenceSimulator:
    """Placeholder for a future Node subprocess bridge."""

    version = "0.0.0-node-bridge"
    fidelity = Fidelity.PLACEHOLDER

    def __init__(self, mcp_root: str | Path, *, timeout_s: float = 60.0) -> None:
        self.mcp_root = Path(mcp_root)
        self.timeout_s = timeout_s

    def simulate(self, state: GameState, *, seed: int = 0) -> SimulationResult:
        raise SimulatorNotAvailableError(
            "Node 参考模拟桥尚未实现（阶段 1）。需要先固定 stronghold-mcp / "
            "Stronghold-Protocol 的版本与战斗 spec 格式。"
        )
