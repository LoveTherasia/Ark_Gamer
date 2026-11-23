"""Frame-time helpers for the 30 Hz deterministic battle clock.

The official simulation advances one frame at a time.  A non-integer frame
count for an interval/duration ends on the frame that crosses zero
(``ceil(30 * seconds)``); an exact frame count stays exact.
"""

from __future__ import annotations

import math

TICKS_PER_SECOND = 30
TICK_SECONDS = 1.0 / TICKS_PER_SECOND


def ticks_for_seconds(seconds: float) -> int:
    """Number of frames covering ``seconds`` (ceil, exact counts unchanged)."""

    if seconds <= 0:
        return 0
    return math.ceil(seconds * TICKS_PER_SECOND - 1e-9)


def frame_seconds(seconds: float) -> float:
    """Snap a duration/interval to a whole number of 30 Hz frames."""

    return ticks_for_seconds(seconds) * TICK_SECONDS
