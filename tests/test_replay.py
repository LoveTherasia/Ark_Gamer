from __future__ import annotations

from pathlib import Path

import pytest

from ark_gamer.data import load_stronghold_data
from ark_gamer.meta import MatchPlayer, MatchSimulator

ACT3_DATA = (
    Path(__file__).resolve().parents[1]
    / ".external"
    / "Stronghold-Protocol"
    / "data"
    / "versions"
    / "act3autochess-v3_1"
)


def _play(seed: int) -> MatchSimulator:
    data = load_stronghold_data(ACT3_DATA)
    match = MatchSimulator(
        data,
        seed=seed,
        players=[MatchPlayer("p1"), MatchPlayer("p2", is_bot=True)],
        solo=False,
    )
    match.start()
    match.confirm_info("p1")
    match.finish_band_draft()
    match.after_battle_check()
    for _ in range(8):
        match.tick(0.1)
    match.finish()
    return match


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_replay_is_deterministic_for_same_seed() -> None:
    first = _play(21)
    second = _play(21)
    assert first.replay_frames
    assert first.replay_frames == second.replay_frames
    assert first.replay_events == second.replay_events
    assert first.match_result is not None
    assert first.match_result["replay"]["replayId"] == "replay-21"


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_event_drain_tracks_cursor() -> None:
    data = load_stronghold_data(ACT3_DATA)
    match = MatchSimulator(data, seed=22, players=[MatchPlayer("p1")])
    match.start()
    match.record_event("info", player="p1")
    match.finish()
    events = match.drain_events()
    assert events[0]["kind"] == "info"
    assert events[-1]["kind"] == "result"
    assert match.drain_events(len(events)) == []
