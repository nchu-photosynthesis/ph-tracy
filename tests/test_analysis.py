# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Tests of the stability judgement and the change detection (``phlog.analysis``).

Synthetic signals (first-order step responses with noise) are judged all at
once (``run_analysis``, as the viewer does) and a few rows at a time
(``StabilityAnalyzer``, as during recording). The traffic-light states, the
detected changes, the predicted stable value and the statistics of a selected
range are compared with the known values.
"""

import math
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phlog.analysis import (BLUE, NONE, RED, YELLOW, StabilityAnalyzer, StabilityParams,  # noqa: E402
                            range_stats, run_analysis, window_stats)


def step_signal(dt=0.1, seed=0, noise=0.002, tau=4.0, t0=1.8e9):
    """Return ``(t, y)``: a step signal with a first-order response of time constant ``tau`` and noise.

    The level goes 7.00 -> 4.00 (t=200) -> 4.05 (t=500, a small change) -> 9.00 (t=800).
    """
    t = np.arange(0, 1200, dt)
    levels = np.where(t < 200, 7.0, np.where(t < 500, 4.0, np.where(t < 800, 4.05, 9.0)))
    y = np.empty_like(t)
    y[0] = 7.0
    a = 1 - math.exp(-dt / tau)
    for i in range(1, len(t)):
        y[i] = y[i - 1] + (levels[i] - y[i - 1]) * a
    y += np.random.default_rng(seed).normal(0, noise, len(t))
    return t0 + t, y


def test_window_stats_against_polyfit():
    """``window_stats`` gives the same slope, mean, scatter and count as ``numpy.polyfit`` over each window."""
    rng = np.random.default_rng(1)
    t = 1.8e9 + np.cumsum(rng.uniform(0.05, 0.15, 30000))  # no loss of digits even with large time values
    x = 3.0 + 0.001 * (t - t[0]) + rng.normal(0, 0.01, len(t))
    x[100:110] = np.nan
    st = window_stats(t, x, 20.0)
    for i in (50, 5000, 12345, 29999):
        m = (t >= t[i] - 20.0) & (t <= t[i]) & ~np.isnan(x)
        c = np.polyfit(t[m] - t[m][0], x[m], 1)
        res = x[m] - np.polyval(c, t[m] - t[m][0])
        assert abs(st["slope"][i] - c[0]) < 1e-9
        assert abs(st["mean"][i] - x[m].mean()) < 1e-9
        assert abs(st["sd"][i] - math.sqrt((res ** 2).sum() / (m.sum() - 2))) < 1e-9
        assert st["n"][i] == m.sum()


def test_steps_detected():
    """The two large changes are detected with the right values before and after, timing, rates and states."""
    t, y = step_signal()
    p = StabilityParams(band=0.02, stable_s=30, step_th=0.1, smooth_s=1.0)
    an = run_analysis(t, y, p)
    ev = an.events
    assert len(ev) == 2, ev  # 4.00 -> 4.05 is small, so it is not counted
    e1, e2 = ev
    assert abs(e1.before - 7.0) < 0.003 and abs(e1.after - 4.0) < 0.02, e1
    assert abs(e2.before - 4.05) < 0.01 and abs(e2.after - 9.0) < 0.02, e2
    # 10 -> 90 % of a first-order response: time tau * ln 9, average rate 0.8 * delta / (tau * ln 9)
    rise = 4.0 * math.log(9)
    assert abs(e1.rise_s - rise) < 0.6, e1.rise_s
    assert abs(e1.rate_avg - 0.8 * -3.0 / rise) / (0.8 * 3.0 / rise) < 0.1
    # The maximum rate is delta / tau (the moving average lowers it a little)
    assert -3.0 / 4.0 * 1.05 < e1.rate_max < -3.0 / 4.0 * 0.8, e1.rate_max
    assert abs((e1.t10 - t[0]) - (200 + 4.0 * math.log(1 / 0.9))) < 0.5
    assert e1.t_steady > e1.t90 > e1.t10 > e1.t_depart - 5
    st = an.states
    assert st[int(150 / 0.1)] == BLUE and st[int(203 / 0.1)] == RED and st[-1] == BLUE
    assert YELLOW in st
    # Steady means "within ±band for stable_s seconds": after the change, the light turns blue
    # 30 s after the value has come within the band
    i_blue = int(np.flatnonzero(st[int(205 / 0.1):] == BLUE)[0]) + int(205 / 0.1)
    assert 200 + 20 < (t[i_blue] - t[0]) < 200 + 70, t[i_blue] - t[0]


def test_band_and_seconds():
    """A wider ±band makes the value steady sooner; a longer time makes it steady later."""
    t, y = step_signal()

    def first_blue_after(p, t_from=205.0):
        st = run_analysis(t, y, p).states
        k = int(t_from / 0.1)
        return t[int(np.flatnonzero(st[k:] == BLUE)[0]) + k] - t[0]

    base = first_blue_after(StabilityParams(band=0.02, stable_s=30))
    wide = first_blue_after(StabilityParams(band=0.1, stable_s=30))
    longer = first_blue_after(StabilityParams(band=0.02, stable_s=60))
    assert wide < base < longer and abs((longer - base) - 30.0) < 1.0, (wide, base, longer)


def test_prediction():
    """During a change, the value it will settle at (the predicted stable value) and the time constant are predicted."""
    t, y = step_signal(noise=0.001)
    p = StabilityParams(band=0.02, stable_s=30)
    an = StabilityAnalyzer(p)
    k = int((200 + 7.0) / 0.1)   # 7 s after the change began (still about 0.5 pH away from 4.0)
    an.process(t[:k], y[:k])
    assert an.exc is not None and abs(y[k - 1] - 4.0) > 0.3
    pr = an.predict(t[:k], y[:k])
    assert pr is not None and abs(pr["value"] - 4.0) < 0.05 and abs(pr["tau"] - 4.0) < 1.2, pr
    assert pr["settle_s"] > 0
    k2 = int((200 + 15.0) / 0.1)
    an.process(t[:k2], y[:k2])
    pr2 = an.predict(t[:k2], y[:k2])
    assert pr2 is not None and abs(pr2["value"] - 4.0) < 0.02, pr2
    assert StabilityAnalyzer(p).predict(t[:100], y[:100]) is None  # no prediction unless the value has left steady


def test_incremental_equals_batch():
    """Processing the data in small random pieces gives the same states and changes as processing it all at once."""
    t, y = step_signal(dt=0.2, seed=3)
    p = StabilityParams(band=0.02, stable_s=30, step_th=0.1)
    batch = run_analysis(t, y, p)
    inc = StabilityAnalyzer(p)
    rng = np.random.default_rng(5)
    n = 0
    while n < len(t):
        n = min(len(t), n + int(rng.integers(1, 7)))
        inc.process(t[:n], y[:n])
    assert np.array_equal(batch.states, inc.states)
    assert len(batch.events) == len(inc.events) == 2
    for a, b in zip(batch.events, inc.events):
        assert abs(a.before - b.before) < 1e-9 and abs(a.after - b.after) < 1e-9
        assert abs(a.rate_avg - b.rate_avg) < 1e-9


def test_slow_interval():
    """The changes are also detected in data averaged to a 5 s recording interval."""
    t, y = step_signal(dt=0.1)
    k = 50  # averages over 5 s
    n = len(t) // k * k
    ta = t[:n].reshape(-1, k)[:, -1]
    ya = y[:n].reshape(-1, k).mean(axis=1)
    p = StabilityParams(band=0.02, stable_s=60, step_th=0.1, smooth_s=1.0)
    an = run_analysis(ta, ya, p)
    assert len(an.events) == 2
    assert abs(an.events[0].after - 4.0) < 0.02


def _live(t, y, p):
    """Judge the data one row at a time, as during recording, and return the analyzer."""
    an = StabilityAnalyzer(p)
    for n in range(1, len(t) + 1):
        an.process(t[:n], y[:n])
    return an


def test_live_equals_viewer_at_slow_intervals():
    """At long recording intervals too, recording (row by row) and the viewer (all at once) judge the same."""
    rng = np.random.default_rng(7)
    for dt, stable in ((1.0, 30.0), (10.0, 30.0), (30.0, 120.0), (60.0, 300.0)):
        n = int(7200 / dt)
        t = 1.8e9 + np.arange(1, n + 1) * dt + rng.uniform(0, 0.003, n)   # the times jitter by a few ms
        y = 7.0 + rng.normal(0, 0.002, n)
        y[n // 2:] -= 1.0                                               # drops by 1 pH half-way
        p = StabilityParams(band=0.02, stable_s=stable)
        a, b = _live(t, y, p), run_analysis(t, y, p)
        assert np.array_equal(a.states, b.states), dt
        assert a.states[-1] == BLUE and not a.sparse, dt
        assert len(a.events) == len(b.events) == 1, (dt, len(a.events), len(b.events))
        assert abs(a.events[0].delta + 1.0) < 0.01


def test_too_few_points_in_window():
    """When fewer than 3 points fall within the "seconds until stable", nothing is judged (no blue light)."""
    t = 1.8e9 + np.arange(1, 61) * 60.0
    y = 7.0 + (np.arange(60) % 2) * 1.0          # jumps by 1 pH at every row
    for an in (run_analysis(t, y, StabilityParams(stable_s=30.0)), _live(t, y, StabilityParams(stable_s=30.0))):
        assert an.sparse and not an.events
        assert np.all(an.states == NONE)
    an = run_analysis(t, np.full(60, 7.0), StabilityParams(stable_s=180.0))   # judged once 3 points fit in
    assert not an.sparse and an.states[-1] == BLUE


def test_displayed_slope_uses_the_window():
    """The slope and scatter shown while recording are computed from the values in the set window (30 s)."""
    rng = np.random.default_rng(3)
    t = 1.8e9 + np.arange(1, 3001) * 0.1
    y = 7.0 + 0.01 / 60 * (t - t[0]) + rng.normal(0, 0.002, len(t))
    p = StabilityParams()
    an = StabilityAnalyzer(p)
    slopes = []
    for n in range(2, len(t) + 1, 2):
        an.process(t[:n], y[:n])
        slopes.append(an.cur["slope"] * 60)
    b = run_analysis(t, y, p)
    assert abs(an.cur["slope"] - b.cur["slope"]) < 1e-9 and abs(an.cur["sd"] - b.cur["sd"]) < 1e-9
    assert max(abs(s - 0.01) for s in slopes[-200:]) < 0.01, max(abs(s - 0.01) for s in slopes[-200:])


def test_missing_values_break_the_run():
    """After a long run of rows without a value (NaN), the judgement starts again (the earlier steady is not kept)."""
    rng = np.random.default_rng(5)
    t = 1.8e9 + np.arange(1, 4001) * 0.1
    el = t - t[0]
    y = np.where(el < 120, 7.0, 4.0) + rng.normal(0, 0.002, len(t))
    y[(el >= 120) & (el < 210)] = np.nan
    an = run_analysis(t, y, StabilityParams())
    i = int(np.searchsorted(t, t[0] + 211))
    assert an.states[i] == NONE
    assert len(an.events) == 1 and abs(an.events[0].before - 7.0) < 0.01 and abs(an.events[0].after - 4.0) < 0.01
    y2 = 7.0 + rng.normal(0, 0.002, len(t))
    y2[(el >= 120) & (el < 123)] = np.nan       # a short gap does not restart the judgement
    an = run_analysis(t, y2, StabilityParams())
    assert an.states[int(np.searchsorted(t, t[0] + 125))] == BLUE


def test_calibration_break():
    """A jump at a break (a change of calibration) is not counted as a change, in one pass or incrementally."""
    t = 1.8e9 + np.arange(0, 600, 0.1)
    y = 7.0 + np.random.default_rng(4).normal(0, 0.002, len(t))
    y[t - t[0] >= 300] += 0.12  # the jump caused by changing the calibration
    p = StabilityParams()
    assert len(run_analysis(t, y, p).events) == 1  # without a break it is counted as a change
    an = StabilityAnalyzer(p)
    an.add_break(t[0] + 300)
    an.process(t, y)
    assert len(an.events) == 0 and an.states[-1] == BLUE
    st = an.states[int(300 / 0.1):int(301.5 / 0.1)]
    assert np.all(st == 0)  # nothing is judged until the jump has left the moving average
    # The same while recording (processing a little at a time and adding the break part-way)
    inc = StabilityAnalyzer(p)
    n = 0
    while n < len(t):
        n2 = min(len(t), n + 7)
        if t[n] - t[0] < 300 <= t[n2 - 1] - t[0] + 0.1 and not inc.breaks:
            k = int(np.searchsorted(t, t[0] + 300))
            inc.process(t[:k], y[:k])
            inc.add_break(t[k - 1] + 1e-6)
        inc.process(t[:n2], y[:n2])
        n = n2
    assert len(inc.events) == 0 and np.array_equal(inc.states, an.states)


def test_noise_and_band():
    """Noise larger than ±band never becomes steady; with a wider band it does."""
    t = 1.8e9 + np.arange(0, 300, 0.1)
    y = 7.0 + np.random.default_rng(2).normal(0, 0.03, len(t))
    an = run_analysis(t, y, StabilityParams(band=0.005, stable_s=30))
    assert not np.any(an.states == BLUE)
    an = run_analysis(t, y, StabilityParams(band=0.05, stable_s=30))
    assert an.states[-1] == BLUE


def test_range_stats():
    """``range_stats`` gives the row count, slope (per minute), mean and median of the selected range."""
    t = np.arange(0, 100, 0.5)
    y = 2 * t / 60.0
    y[10] = np.nan
    info, res = range_stats(t, {"a": y}, 10, 20)
    r = res["a"]
    assert info["rows"] == 21 and r["n"] == 21
    assert abs(r["slope"] - 2.0) < 1e-9 and abs(r["mean"] - 15 * 2 / 60) < 1e-12
    assert abs(r["median"] - np.median(y[20:41])) < 1e-12


def test_speed():
    """One day of data at 0.1 s (864000 points) is judged in less than 10 s."""
    t = 1.8e9 + np.arange(0, 86400, 0.1)  # one day of data (every 0.1 s)
    y = 7.0 + np.random.default_rng(0).normal(0, 0.002, len(t))
    t1 = time.perf_counter()
    run_analysis(t, y, StabilityParams())
    dt = time.perf_counter() - t1
    print(f"  864000 points: {dt:.2f} s")
    assert dt < 10


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
