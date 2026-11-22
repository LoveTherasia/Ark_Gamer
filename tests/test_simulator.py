from __future__ import annotations

import pytest

from ark_gamer.errors import SimulatorNotAvailableError
from ark_gamer.simulator.engine import PlaceholderSimulator
from ark_gamer.simulator.reference import NodeReferenceSimulator


def test_placeholder_simulator_fails_explicitly(sandbox_state) -> None:
    with pytest.raises(SimulatorNotAvailableError, match="阶段 1"):
        PlaceholderSimulator().simulate(sandbox_state)


def test_node_reference_bridge_is_not_faked(tmp_path, sandbox_state) -> None:
    simulator = NodeReferenceSimulator(tmp_path)
    with pytest.raises(SimulatorNotAvailableError, match="Node"):
        simulator.simulate(sandbox_state)
