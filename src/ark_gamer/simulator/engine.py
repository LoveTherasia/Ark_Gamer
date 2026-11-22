"""Battle simulator boundary.

Phase 0/1 only defines the contract. The calibrated deterministic simulator is
intentionally not faked here: returning a plausible but uncalibrated battle
result would poison the training feedback loop.
"""

from __future__ import annotations

from typing import Protocol

from ..errors import SimulatorNotAvailableError
from ..schemas.simulation import Fidelity, SimulationResult
from ..schemas.state import GameState


class BattleSimulator(Protocol):
    version: str
    fidelity: Fidelity

    def simulate(self, state: GameState, *, seed: int = 0) -> SimulationResult:
        """Return one deterministic battle result for the current state."""


class PlaceholderSimulator:
    """Explicit failure until the phase-1 simulator is calibrated."""

    version = "0.0.0-placeholder"
    fidelity = Fidelity.PLACEHOLDER

    def simulate(self, state: GameState, *, seed: int = 0) -> SimulationResult:
        raise SimulatorNotAvailableError(
            "战斗模拟器尚未实现（阶段 1）。当前仓库只提供 schema、敌人属性计算与决策骨架；"
            "模拟器必须先与 stronghold-mcp 训练房真实结算校准后才能接入训练闭环。"
        )
