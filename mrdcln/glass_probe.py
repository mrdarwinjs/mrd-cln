"""First-run performance check for the glass effect.

Acrylic can make the window laggy on weak machines. On the first run with glass
on, the App runs this probe for about 2.5 s: it measures how late a 16 ms `after()`
tick arrives (the UI loop's responsiveness) and how long a few full redraws take.
The probe never blocks: each tick is scheduled with `after()`.

The decision (`is_laggy`) is a pure function, so it is tested with fake timings.
"""
from __future__ import annotations

import statistics
import time
from typing import Callable, Optional, Sequence

TICK_MS = 16            # target UI tick
DURATION_MS = 2500      # how long the probe samples the UI
REDRAW_TICKS = (5, 15, 25)   # tick indexes at which a full redraw is timed
MIN_TICKS = 20          # fewer samples than this: not enough evidence, call it fine
MEDIAN_LIMIT_MS = 40.0  # median tick interval above this = laggy (target is 16 ms)
P90_LIMIT_MS = 80.0     # 90th percentile above this = laggy (stutter)
REDRAW_LIMIT_MS = 400.0 # median full redraw slower than this = laggy (one slow warm-up redraw is normal)


def _p90(values: Sequence[float]) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, int(round(0.9 * (len(s) - 1))))]


def is_laggy(tick_gaps_ms: Sequence[float], redraw_ms: Sequence[float]) -> bool:
    """True when the window is too slow to keep the glass effect on."""
    if len(tick_gaps_ms) < MIN_TICKS:
        return False
    if statistics.median(tick_gaps_ms) > MEDIAN_LIMIT_MS:
        return True
    if _p90(tick_gaps_ms) > P90_LIMIT_MS:
        return True
    return bool(redraw_ms) and statistics.median(redraw_ms) > REDRAW_LIMIT_MS


class Probe:
    """Non-blocking sampler. `schedule(ms, fn)` is `widget.after`; `redraw()` repaints the UI."""

    def __init__(self, schedule: Callable[[int, Callable[[], None]], object],
                 redraw: Callable[[], None],
                 on_done: Callable[[bool], None],
                 clock: Callable[[], float] = time.perf_counter,
                 duration_ms: int = DURATION_MS, tick_ms: int = TICK_MS) -> None:
        self._schedule = schedule
        self._redraw = redraw
        self._on_done = on_done
        self._clock = clock
        self._duration = duration_ms / 1000.0
        self._tick_ms = tick_ms
        self.gaps: list[float] = []
        self.redraws: list[float] = []
        self.laggy: Optional[bool] = None
        self._last: Optional[float] = None
        self._start = 0.0
        self._n = 0

    def start(self) -> None:
        self._start = self._clock()
        self._last = None
        self._schedule(self._tick_ms, self._tick)

    def _tick(self) -> None:
        now = self._clock()
        if self._last is not None:
            self.gaps.append((now - self._last) * 1000.0)
        self._last = now
        if self._n in REDRAW_TICKS:
            t0 = self._clock()
            self._redraw()
            self.redraws.append((self._clock() - t0) * 1000.0)
        self._n += 1
        if now - self._start >= self._duration:
            self.laggy = is_laggy(self.gaps, self.redraws)
            self._on_done(self.laggy)
            return
        self._schedule(self._tick_ms, self._tick)
