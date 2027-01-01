# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Stability judgement (traffic light), detection of large changes, predicted stable value, range statistics.

Main parts:

* :class:`StabilityParams`: the settings of the judgement. They can be set for each quantity; the defaults are
  :data:`phlog.config.STABILITY_DEFAULTS`.
* :func:`window_stats`: mean, slope and scatter over a moving time window.
* :class:`StabilityAnalyzer`: the judgement, the detection of large changes (:class:`StepEvent`) and the predicted
  stable value (:meth:`StabilityAnalyzer.predict`).
* :func:`run_analysis`: judges all the data at once, as the viewer does.
* :func:`range_stats`: the statistics of a selected time range.

Judgement
    The value is smoothed with a moving average of about 1 s (``smooth_s``), and the smoothed value is checked
    against a band of ± ``band``. The time for which the value has stayed within the band (largest − smallest of
    the recent values ≤ 2 × ``band``) is the *stable time*.

    * Blue (steady): the stable time is ``stable_s`` seconds or more (the value stayed within ± ``band`` for
      ``stable_s`` seconds).
    * Yellow (stable): the value is within the band, but not yet for ``stable_s`` seconds (it has been within the
      band for a few seconds or more).
    * Red (unstable): the value has just left the band (it is changing).
    * Off: not enough data (start of recording, a gap in the data, just after the calibration changed). The light
      is also off when fewer than 3 points fit in ``stable_s`` seconds (long recording interval), because there
      are no points to compare.

Large changes
    When the state leaves blue (steady) and later becomes blue again, and the steady values before and after
    differ by ``step_th`` or more, one change is counted.

    * Value before = mean of the last ``stable_s`` seconds (which were within the band) just before leaving.
    * Value after = mean of the last ``stable_s`` / 2 seconds at the time the new steady state is confirmed (this
      leaves out the values of the approach).
    * Rate = mean rate from 10 % to 90 % of the change (0.8 Δ ÷ time). The fastest rate is found too.

Predicted stable value (while the value is changing)
    The electrode response is treated as first order, dx/dt = (x∞ − x) / τ. A straight line is fitted to the
    relation between the value and its slope after the value left the steady state. This gives x∞ (the value it
    settles at) and τ (the time constant). No prediction is given when the fit is poor.
"""

import collections
import math
from dataclasses import dataclass, fields

import numpy as np

from .i18n import N_

#: Traffic light states. In this order, off (not enough data), red (unstable), yellow (stable) and blue (steady).
NONE, RED, YELLOW, BLUE = 0, 1, 2, 3

#: The judgement is not made unless this many points fit in ``stable_s`` seconds.
MIN_POINTS = 3

#: Number of the most recent rows used to estimate the recording interval.
DT_LOOKBACK = 50

#: Name of each traffic light state (English; translated when it is shown).
STATE_NAME = {NONE: N_("No data"), RED: N_("Unstable"), YELLOW: N_("Stable"), BLUE: N_("Steady")}


@dataclass
class StabilityParams:
    """Settings of the stability judgement for one quantity.

    ``band`` and ``step_th`` are in the unit of the judged quantity (pH, mV, °C or Ω). The defaults here are those
    for pH; the defaults of every quantity are in :data:`phlog.config.STABILITY_DEFAULTS`.
    """

    #: Stable band. The value is stable while it stays within ± this value.
    band: float = 0.02
    #: The value is steady when it has stayed within the band for this many seconds [s].
    stable_s: float = 30.0
    #: Change that counts as a large change (difference between the steady values before and after).
    step_th: float = 0.1
    #: Length of the moving average applied to the value before the band check [s].
    smooth_s: float = 1.0
    #: Period used for the slope and the scatter that are displayed [s].
    window_s: float = 30.0

    @classmethod
    def from_dict(cls, d):
        """Create the settings from a dictionary.

        Args:
            d: Dictionary with field names as keys. Keys that are not fields are ignored, missing fields keep
                their defaults, and the values are converted to ``float``.

        Returns:
            The :class:`StabilityParams`.
        """
        names = {f.name for f in fields(cls)}
        return cls(**{k: float(v) for k, v in d.items() if k in names})

    @property
    def yellow_s(self):
        """Time within the band before the light turns yellow [s].

        It is one third of ``stable_s``, but at most 5 s.
        """
        return min(5.0, self.stable_s / 3.0)


def window_stats(t, x, W, fit=True):
    """Compute the statistics of a moving time window that ends at each point.

    For each point ``i``, the statistics are taken over the points whose time is in ``[t[i] - W, t[i]]``; points
    whose ``x`` is NaN are left out. The slope is that of the least-squares line of ``x`` against ``t``.

    The sums come from cumulative sums whose reference (time origin and mean value) is taken again every 8192
    points, so that no significant digits are lost in long recordings.

    Args:
        t: Times [s] in ascending order.
        x: Values, one for each time. NaN marks a missing value.
        W: Length of the window [s].
        fit: If False, the line is not fitted, and ``slope`` and ``sd`` are left as NaN.

    Returns:
        A dictionary of arrays, each with one element for each point.

        * ``n``: number of points in the window (not counting NaN).
        * ``mean``: mean of the values (NaN when the window holds no value).
        * ``slope``: slope of the line [unit/s] (NaN with fewer than 3 points).
        * ``sd``: standard deviation of the values from the line, ``sqrt(RSS / (n - 2))`` with RSS the residual
          sum of squares (NaN with fewer than 3 points).
        * ``span``: ``t[i]`` minus the time of the first point of the window [s].
    """
    t = np.asarray(t, dtype=float)
    x = np.asarray(x, dtype=float)
    N = len(t)
    out = {k: np.full(N, np.nan) for k in ("mean", "slope", "sd", "span")}
    out["n"] = np.zeros(N)
    if N == 0:
        return out
    starts = np.searchsorted(t, t - W, side="left")
    valid = ~np.isnan(x)
    CH = 8192
    for a in range(0, N, CH):
        b = min(N, a + CH)
        a0 = int(starts[a])
        tt = t[a0:b] - t[a0]
        v = valid[a0:b]
        xr = x[a0:b]
        ref = float(xr[v].mean()) if v.any() else 0.0
        xx = np.where(v, xr - ref, 0.0)
        tv = np.where(v, tt, 0.0)
        w = v.astype(float)

        def cs(y):
            c = np.empty(len(y) + 1)
            c[0] = 0.0
            np.cumsum(y, out=c[1:])
            return c

        lo = starts[a:b] - a0
        hi = np.arange(a - a0 + 1, b - a0 + 1)
        C1 = cs(w)
        Cx = cs(xx)
        n = C1[hi] - C1[lo]
        Sx = Cx[hi] - Cx[lo]
        with np.errstate(all="ignore"):
            mx = Sx / n
            out["mean"][a:b] = np.where(n > 0, mx + ref, np.nan)
            out["n"][a:b] = n
            out["span"][a:b] = t[a:b] - t[starts[a:b]]
            if fit:
                Ct = cs(tv)
                Ctt = cs(tv * tt)
                Ctx = cs(tv * xx)
                Cxx = cs(xx * xx)
                St = Ct[hi] - Ct[lo]
                Stt = Ctt[hi] - Ctt[lo]
                Stx = Ctx[hi] - Ctx[lo]
                Sxx = Cxx[hi] - Cxx[lo]
                mt = St / n
                sxx = Stt - St * mt
                sxy = Stx - St * mx
                syy = Sxx - Sx * mx
                ok = (n >= 3) & (sxx > 0)
                slope = np.where(ok, sxy / sxx, np.nan)
                rss = np.maximum(syy - slope * sxy, 0.0)
                out["slope"][a:b] = slope
                out["sd"][a:b] = np.where(ok, np.sqrt(rss / (n - 2)), np.nan)
    return out


@dataclass
class StepEvent:
    """One large change: the value left a steady state and settled at another one.

    The times are on the time axis given to :meth:`StabilityAnalyzer.process` [s]. A time or a rate that could not
    be found is NaN. The times of 10 %, 50 % and 90 % and the rates are found from the smoothed values (moving
    average of ``smooth_s`` seconds), with the delay of the moving average taken out.
    """

    #: Steady value before the change.
    before: float
    #: Steady value after the change.
    after: float
    #: Size of the change, ``after - before``.
    delta: float
    #: Time at which the value was judged to have left the steady state.
    t_depart: float
    #: Time at which 10 % of the change was reached.
    t10: float
    #: Time at which 50 % of the change was reached.
    t50: float
    #: Time at which 90 % of the change was reached.
    t90: float
    #: Time at which the new steady state was confirmed.
    t_steady: float
    #: Mean rate from 10 % to 90 % of the change, ``0.8 * delta / (t90 - t10)`` [unit/s], with sign.
    rate_avg: float
    #: Fastest rate [unit/s], with sign.
    rate_max: float
    #: Time of the fastest rate.
    t_rate_max: float
    #: Start of the period whose mean is the value before.
    before_t0: float
    #: End of the period whose mean is the value before.
    before_t1: float
    #: Start of the period whose mean is the value after.
    after_t0: float
    #: End of the period whose mean is the value after.
    after_t1: float

    @property
    def direction(self):
        """Direction of the change, ``"rise"`` or ``"fall"``."""
        return "rise" if self.delta > 0 else "fall"

    @property
    def rise_s(self):
        """Time from 10 % to 90 % of the change [s]."""
        return self.t90 - self.t10


def _nanmean(a):
    """Return the mean of the array ``a`` without its NaN elements (NaN when nothing is left)."""
    a = a[~np.isnan(a)]
    return float(a.mean()) if len(a) else math.nan


class StabilityAnalyzer:
    """Judges the data in order from the first point.

    While recording, only the points added since the last call are processed; the viewer processes the whole file
    at once. The method is described in the module docstring.

    Attributes:
        p: The settings (:class:`StabilityParams`).
        n_done: Number of points judged so far.
        state: State at the last judged point: :data:`NONE`, :data:`RED`, :data:`YELLOW` or :data:`BLUE`.
        events: The large changes found so far (list of :class:`StepEvent`).
        breaks: Times from which the judgement starts again (for example the time the calibration changed), in
            ascending order.
        dt: Estimated recording interval [s] (NaN until it has been estimated).
        sparse: True when the recording interval is too long for the judgement (fewer than :data:`MIN_POINTS`
            points fit in ``stable_s`` seconds).
        cur: Values at the last point, for display: ``"slope"`` [unit/s], ``"sd"`` and ``"mean"`` of the last
            ``window_s`` seconds (see :func:`window_stats`), ``"xs"`` (the smoothed value), ``"t"`` (the time)
            and ``"run"`` (how long the value has been within the band [s]).
        run_start: Time at which the current period within the band began, or None.
        steady_value: The steady value while the state is blue, otherwise None.
        last_steady: The steady value before the value last left the steady state, or None.
        exc: Information kept from the time the value leaves the steady state until the next steady state,
            otherwise None. A dictionary with ``"before"`` (the value before), ``"b_t0"`` and ``"b_t1"`` (the
            period whose mean it is), ``"t_dep"`` (the time the value left) and ``"peak"`` (the largest deviation
            of the smoothed value from ``"before"`` so far, with sign).
    """

    def __init__(self, params):
        """Create an analyzer with nothing judged yet.

        Args:
            params: The settings (:class:`StabilityParams`).
        """
        self.p = params
        self.reset()

    def reset(self):
        """Forget everything judged so far, including the changes found and the breaks."""
        self.n_done = 0
        self.state = NONE
        self._states = np.zeros(4096, dtype=np.int8)
        self.events = []
        self.breaks = []         # the judgement starts again at these times (for example a change of calibration)
        self._t_done = -math.inf
        self.dt = math.nan           # estimated recording interval [s]
        self.sparse = False          # the interval is too long for the judgement
        self._restart()
        self.cur = {"slope": math.nan, "sd": math.nan, "mean": math.nan, "xs": math.nan, "t": math.nan,
                    "run": 0.0}

    def _restart(self):
        """Start the judgement again (start of recording, a gap in the data, a change of calibration).

        The recent points, the current period within the band, the steady values and the information about a
        change in progress are cleared. The changes already found are kept.
        """
        # recent points within the band, (t, smoothed value, raw value), up to stable_s seconds
        self._win = collections.deque()
        self._qmax = collections.deque()  # candidates for the largest value in _win, (t, value)
        self._qmin = collections.deque()
        self._win_raw = 0.0
        self._win_n = 0
        self.run_start = None             # start of the current period within the band
        self._run_sum = 0.0
        self._run_n = 0
        self._prev_t = None
        self._last_t = None
        self._data_start = None
        self._skip_until = -math.inf
        self.steady_value = None
        self.last_steady = None
        self.exc = None                   # information kept after the value has left the steady state

    def add_break(self, t):
        """Add a time from which the judgement starts again, for example the time the calibration changed.

        At that time :meth:`process` starts the judgement again, and does not judge the points of the next
        2 × ``smooth_s`` seconds (the light is off), until the jump has left the moving average. A jump of the
        value there is therefore not counted as a change. Only breaks later than the last point already judged
        have an effect.

        Args:
            t: The time [s], on the time axis of the data.
        """
        self.breaks.append(float(t))
        self.breaks.sort()

    @property
    def states(self):
        """State of each point judged so far (array of :data:`NONE`, :data:`RED`, :data:`YELLOW`, :data:`BLUE`)."""
        return self._states[: self.n_done]

    def _pop_left(self):
        """Remove the oldest point from the window, and update the sum of the window and the max/min candidates."""
        t0, _, raw = self._win.popleft()
        if raw == raw:
            self._win_raw -= raw
            self._win_n -= 1
        if self._qmax and self._qmax[0][0] <= t0:
            self._qmax.popleft()
        if self._qmin and self._qmin[0][0] <= t0:
            self._qmin.popleft()

    def process(self, t, x):
        """Judge the points that have not been judged yet, and return the new large changes.

        ``t`` and ``x`` hold all the data from the first point (arrays that grow from call to call); the points
        from index :attr:`n_done` on are new.

        * The recording interval is estimated as the median interval of the new rows and the :data:`DT_LOOKBACK`
          rows before them.
        * A gap in the data of more than 10 s (or 20 intervals, if that is longer) starts the judgement again, and
          so does a time that long in which the rows had no value (NaN). The information about a change in
          progress is kept across the gap, and a gap during the steady state counts as leaving it, so a change
          across the gap can still be counted.
        * A point at which there is no value within the last ``smooth_s`` seconds (the smoothed value is NaN) gets
          the state of the point before it.
        * The state of each point is stored in :attr:`states`, and :attr:`state`, :attr:`cur`,
          :attr:`steady_value` and :attr:`exc` are updated.

        Args:
            t: Times of all points [s], in ascending order.
            x: Values of all points; NaN where there is no value.

        Returns:
            A list of the :class:`StepEvent` found in this call (empty when there is none). They are also appended
            to :attr:`events`.
        """
        N = len(t)
        i0 = self.n_done
        if N <= i0:
            return []
        p = self.p
        k0 = int(np.searchsorted(t, t[i0] - 2.0 * p.smooth_s, side="left"))
        tt = np.asarray(t[k0:N], dtype=float)
        xx = np.asarray(x[k0:N], dtype=float)
        x_s = window_stats(tt, xx, p.smooth_s, fit=False)["mean"].tolist()
        tl = tt.tolist()
        xl = xx.tolist()
        if len(self._states) < N:
            new = np.zeros(max(N, 2 * len(self._states)), dtype=np.int8)
            new[: self.n_done] = self._states[: self.n_done]
            self._states = new
        # The recording interval is estimated from the recent rows (the new ones and the DT_LOOKBACK rows before
        # them). While recording, the rows arrive one at a time, so the new rows alone do not give the interval.
        j0 = max(0, i0 - DT_LOOKBACK)
        d_recent = np.diff(np.asarray(t[j0:N], dtype=float))
        if len(d_recent):
            self.dt = float(np.median(d_recent))
        dt_med = self.dt if self.dt == self.dt else 0.1
        gap = max(10.0, 20.0 * dt_med)
        # Unless MIN_POINTS points fit in stable_s seconds, there is nothing to compare for the band check
        self.sparse = sparse = p.stable_s < (MIN_POINTS - 0.5) * dt_med
        band2 = 2.0 * p.band
        stable_s, yellow_s = p.stable_s, p.yellow_s
        events = []
        state = self.state
        states = self._states
        brk = [b for b in self.breaks if b > self._t_done]
        nb = brk.pop(0) if brk else None
        win, qmax, qmin = self._win, self._qmax, self._qmin

        for i in range(i0, N):
            l = i - k0
            ti = tl[l]
            while nb is not None and ti >= nb:
                self._restart()
                win, qmax, qmin = self._win, self._qmax, self._qmin
                state = NONE
                self._skip_until = nb + 2.0 * p.smooth_s  # no judgement until the jump has left the moving average
                nb = brk.pop(0) if brk else None
            v = x_s[l]
            raw = xl[l]
            if self._prev_t is not None and ti - self._prev_t > gap:  # gap in the data
                if state == BLUE:
                    self._leave_blue(self._prev_t, ti)
                exc = self.exc
                self._restart()
                win, qmax, qmin = self._win, self._qmax, self._qmin
                self.exc = exc
                state = NONE
            self._prev_t = ti
            if ti < self._skip_until or v != v:
                if v != v:
                    states[i] = state
                else:
                    states[i] = NONE
                continue
            if self._last_t is not None and ti - self._last_t > gap:
                # Rows arrived, but for this long they had no value (NaN): handled like a gap in the data
                if state == BLUE:
                    self._leave_blue(self._last_t, ti)
                exc = self.exc
                self._restart()
                win, qmax, qmin = self._win, self._qmax, self._qmin
                self.exc = exc
                self._prev_t = ti
                state = NONE
            if self._data_start is None:
                self._data_start = ti
            # Mean of the window before this point is added (the points of the last stable_s seconds, which were
            # within the band): this is the value before, if the value leaves the steady state now
            pre_mean = self._win_raw / self._win_n if self._win_n else math.nan
            pre_t0 = win[0][0] if win else ti
            # Add the point
            win.append((ti, v, raw))
            if raw == raw:
                self._win_raw += raw
                self._win_n += 1
            while qmax and qmax[-1][1] <= v:
                qmax.pop()
            qmax.append((ti, v))
            while qmin and qmin[-1][1] >= v:
                qmin.pop()
            qmin.append((ti, v))
            # Points older than stable_s seconds leave the window (the period within the band goes on)
            while ti - win[0][0] > stable_s:
                self._pop_left()
            # If the values are out of the band, move the start forward until they fit (the period was broken)
            broke = False
            while qmax[0][1] - qmin[0][1] > band2:
                self._pop_left()
                broke = True
            if broke or self.run_start is None:
                self.run_start = win[0][0]
                self._run_sum, self._run_n = self._win_raw, self._win_n
            else:
                if raw == raw:
                    self._run_sum += raw
                    self._run_n += 1
            run = ti - self.run_start
            if sparse or ti - self._data_start < yellow_s:
                new = NONE
            elif run >= stable_s - 1e-9:
                new = BLUE
            elif run >= yellow_s:
                new = YELLOW
            else:
                new = RED
            run_mean = self._run_sum / self._run_n if self._run_n else math.nan
            if state == BLUE and new != BLUE:
                # Left the steady state: the value before is the mean of the last stable_s seconds before leaving
                before = pre_mean if pre_mean == pre_mean else self.steady_value
                last = self._last_t if self._last_t is not None else ti  # time of the last point before leaving
                self.exc = {"before": before, "b_t0": pre_t0, "b_t1": last, "t_dep": ti, "peak": 0.0}
                self.last_steady = before
                self.steady_value = None
            elif new == BLUE and state != BLUE:
                # New steady state: the mean of the later half of the period (the first half still holds values of
                # the approach)
                after = self._recent_mean(ti - 0.5 * stable_s)
                self.steady_value = after
                if self.exc is not None:
                    if abs(after - self.exc["before"]) >= p.step_th:
                        events.append(self._make_event(t, x, i, ti, after))
                    self.exc = None
            elif new == BLUE:
                self.steady_value = self._win_raw / self._win_n if self._win_n else run_mean
            state = new
            if self.exc is not None:
                dev = v - self.exc["before"]
                if abs(dev) > abs(self.exc["peak"]):
                    self.exc["peak"] = dev
            states[i] = state
            self._last_t = ti

        self.state = state
        self.n_done = N
        self._t_done = tl[N - 1 - k0]
        # Slope and scatter for display (the last window_s seconds). They are taken from the whole data, because tt
        # reaches back only a little before the new points.
        a = int(np.searchsorted(t, tl[-1] - p.window_s, side="left"))
        st = window_stats(np.asarray(t[a:N], dtype=float), np.asarray(x[a:N], dtype=float), p.window_s)
        self.cur = {"slope": float(st["slope"][-1]), "sd": float(st["sd"][-1]), "mean": float(st["mean"][-1]),
                    "xs": x_s[-1], "t": tl[-1],
                    "run": (tl[-1] - self.run_start) if self.run_start is not None else 0.0}
        self.events.extend(events)
        return events

    def _recent_mean(self, t_from):
        """Return the mean of the raw values in the window from time ``t_from`` on.

        If there is no value from ``t_from`` on, the mean of the whole window is returned (NaN when the window
        holds no value).
        """
        vals = [raw for (tw, _, raw) in self._win if tw >= t_from and raw == raw]
        if vals:
            return sum(vals) / len(vals)
        return self._win_raw / self._win_n if self._win_n else math.nan

    def _leave_blue(self, t_last, ti):
        """Record that the steady state ended at a gap in the data.

        The value before is the mean of the raw values of the whole current period within the band (the steady
        value, if that period holds no value). It is stored in :attr:`exc` and :attr:`last_steady`.

        Args:
            t_last: Time of the last point before the gap [s].
            ti: Time of the first point after the gap [s]; it becomes the time of leaving.
        """
        before = self._run_sum / self._run_n if self._run_n else self.steady_value
        self.exc = {"before": before, "b_t0": self.run_start, "b_t1": t_last, "t_dep": ti, "peak": 0.0}
        self.last_steady = before
        self.steady_value = None

    def _make_event(self, t, x, i, ti, after):
        """Build the :class:`StepEvent` of the change that has just reached its new steady state.

        The values from ``smooth_s`` seconds before the end of the "before" period up to point ``i`` are smoothed
        with the moving average of ``smooth_s`` seconds. Each smoothed value is given the time of the centre of
        its window, which takes out the delay of the moving average. With ``frac = (smoothed - before) / delta``:

        * ``t10``, ``t50`` and ``t90`` are the first times at which ``frac`` reaches 0.1, 0.5 and 0.9, each searched
          from the one before and interpolated linearly between the two points around the crossing;
        * ``rate_avg = 0.8 * delta / (t90 - t10)``;
        * ``rate_max`` is the gradient of the smoothed values that is largest in the direction of the change, and
          ``t_rate_max`` is its time.

        Args:
            t: Times of all points [s].
            x: Values of all points.
            i: Index of the point at which the new steady state was confirmed.
            ti: Time of that point [s].
            after: The steady value after the change.

        Returns:
            The :class:`StepEvent`.
        """
        p = self.p
        exc = self.exc
        before = exc["before"]
        d = after - before
        a = int(np.searchsorted(t, exc["b_t1"] - p.smooth_s, side="left"))
        ts = np.asarray(t[a: i + 1], dtype=float)
        sm = window_stats(ts, np.asarray(x[a: i + 1], dtype=float), p.smooth_s, fit=False)
        xs = sm["mean"]
        tc = ts - 0.5 * np.nan_to_num(sm["span"])   # take out the delay of the moving average (time of the centre)
        start = int(np.searchsorted(ts, exc["b_t1"], side="left"))
        with np.errstate(invalid="ignore"):
            frac = (xs - before) / d

        def cross(level, k_from):
            hit = np.flatnonzero(frac[k_from:] >= level)
            if len(hit) == 0:
                return math.nan, k_from
            k = k_from + int(hit[0])
            if k > 0 and frac[k - 1] == frac[k - 1] and frac[k - 1] < level:
                f0, f1 = frac[k - 1], frac[k]
                return float(tc[k - 1] + (level - f0) / (f1 - f0) * (tc[k] - tc[k - 1])), k
            return float(tc[k]), k

        t10, k10 = cross(0.1, start)
        t50, k50 = cross(0.5, k10)
        t90, _ = cross(0.9, k50)
        rate_avg = 0.8 * d / (t90 - t10) if t90 > t10 else math.nan
        rate_max, t_rate_max = math.nan, math.nan
        seg_x, seg_t = xs[start:], tc[start:]
        ok = ~np.isnan(seg_x)
        if ok.sum() >= 2:
            sx, stt = seg_x[ok], seg_t[ok]
            keep = np.concatenate(([True], np.diff(stt) > 0))
            sx, stt = sx[keep], stt[keep]
            if len(sx) >= 2:
                g = np.gradient(sx, stt)
                k = int(np.nanargmax(g * math.copysign(1.0, d)))
                rate_max, t_rate_max = float(g[k]), float(stt[k])
        return StepEvent(
            before=before, after=after, delta=d, t_depart=exc["t_dep"],
            t10=t10, t50=t50, t90=t90, t_steady=ti, rate_avg=rate_avg,
            rate_max=rate_max, t_rate_max=t_rate_max,
            before_t0=exc["b_t0"], before_t1=exc["b_t1"], after_t0=ti - 0.5 * p.stable_s, after_t1=ti,
        )

    # ---- Predicted stable value ----
    def predict(self, t, x, max_s=120.0):
        """Predict the value at which the reading will settle, while it is changing.

        The response is treated as first order, dx/dt = (x∞ − x) / τ. The straight line dx/dt = a + b·x is fitted
        by least squares to the smoothed value and its slope after the value left the steady state (the last
        ``max_s`` seconds at most). If b < 0, then τ = −1/b and x∞ = −a/b.

        * The value is smoothed with the moving average of ``smooth_s`` seconds. The value and the slope of each
          point are then both taken from one window of 2 s (or 5 recording intervals, if that is longer), so that
          their times agree.
        * Only the points from the fastest change on (largest absolute slope) are fitted; before it is the onset of
          the change, which is not first order.
        * The time until the value is expected within the band is τ × ln(d / ``band``), where d is the distance of
          the current smoothed value from x∞. It is 0 when d is not larger than ``band``.

        No prediction is given (None) when:

        * the value is not changing (:attr:`exc` is None), or there are fewer than 10 points or less than 3 s of
          data since the value left the steady state;
        * there are fewer than 15 points or less than 2 s of data from the fastest change on, or the value does
          not change there;
        * b is not negative, R² of the fit is below 0.8, or τ is outside 0.2–7200 s;
        * x∞ is further from the current value than 10 times the range of the fitted values (or 10 × ``band``, if
          that is larger).

        Args:
            t: Times of all points [s].
            x: Values of all points.
            max_s: Longest period before the last point that is used [s].

        Returns:
            None, or a dictionary with ``"value"`` (x∞), ``"tau"`` (τ [s]), ``"settle_s"`` (time until the value
            is expected within the band [s]) and ``"r2"`` (R² of the fit).
        """
        if self.exc is None or len(t) < 10:
            return None
        p = self.p
        t1 = float(t[-1])
        t0 = max(float(self.exc["t_dep"]), t1 - max_s)
        a = int(np.searchsorted(t, t0 - p.smooth_s, side="left"))
        ts = np.asarray(t[a:], dtype=float)
        xs_raw = np.asarray(x[a:], dtype=float)
        if len(ts) < 10 or ts[-1] - t0 < 3.0:
            return None
        sm = window_stats(ts, xs_raw, p.smooth_s, fit=False)["mean"]
        dt = float(np.median(np.diff(ts)))
        # The value and the slope are taken from the same window (so that their times do not differ)
        st = window_stats(ts, sm, max(2.0, 5.0 * dt))
        m = (ts >= t0) & ~np.isnan(st["mean"]) & ~np.isnan(st["slope"])
        xv, gv = st["mean"][m], st["slope"][m]
        if len(xv) < 10:
            return None
        # The response is first order only after the point of fastest change (before it is the onset of the change)
        k = int(np.argmax(np.abs(gv)))
        tv = ts[m][k:]
        xv, gv = xv[k:], gv[k:]
        # Predict only when 2 s (and 15 points) or more have passed since the point of fastest change (until then
        # the fit is not stable)
        if len(xv) < 15 or tv[-1] - tv[0] < 2.0 or np.ptp(xv) < 1e-12:
            return None
        sm = sm[m][k:]
        xm, gm = xv.mean(), gv.mean()
        sxx = ((xv - xm) ** 2).sum()
        b = ((xv - xm) * (gv - gm)).sum() / sxx
        if not b < 0:
            return None
        a_ = gm - b * xm
        resid = gv - (a_ + b * xv)
        sst = ((gv - gm) ** 2).sum()
        r2 = 1.0 - (resid ** 2).sum() / sst if sst > 0 else 0.0
        tau = -1.0 / b
        x_inf = -a_ / b
        x_now = float(sm[-1])
        if r2 < 0.8 or not 0.2 <= tau <= 7200.0 or abs(x_inf - x_now) > 10.0 * max(np.ptp(xv), p.band):
            return None
        dist = abs(x_inf - x_now)
        settle = tau * math.log(dist / p.band) if dist > p.band else 0.0
        return {"value": float(x_inf), "tau": float(tau), "settle_s": float(settle), "r2": float(r2)}


def run_analysis(t, x, params):
    """Judge all the data at once, as the viewer does.

    No breaks are set here. A caller that needs them (see :meth:`StabilityAnalyzer.add_break`) creates the
    :class:`StabilityAnalyzer` itself and adds the breaks before it calls :meth:`StabilityAnalyzer.process`.

    Args:
        t: Times of all points [s], in ascending order.
        x: Values of all points; NaN where there is no value.
        params: The settings (:class:`StabilityParams`).

    Returns:
        The :class:`StabilityAnalyzer` after it has processed the data. Its ``states`` and ``events`` hold the
        result.
    """
    an = StabilityAnalyzer(params)
    an.process(np.asarray(t, dtype=float), np.asarray(x, dtype=float))
    return an


# ---------------------------------------------------------------- Range statistics

#: Rows of the range statistics, as ``(key in the result of range_stats, English label)``.
STAT_ROWS = [
    ("n", N_("Points")), ("mean", N_("Mean")), ("median", N_("Median")), ("sd", N_("Std. deviation")),
    ("min", N_("Min")), ("max", N_("Max")), ("pp", N_("Range (max − min)")),
    ("sem", N_("Std. error of mean")), ("slope", N_("Slope (/min)")),
]


def range_stats(t, cols, t0, t1):
    """Compute the statistics of the time range from ``t0`` to ``t1`` (both ends included).

    Args:
        t: Times of all rows [s], in ascending order.
        cols: The quantities, as ``{name: array of values}``. NaN values are left out.
        t0: One end of the range [s].
        t1: The other end of the range [s]. The two ends may be given in either order.

    Returns:
        A tuple ``(info, res)``.

        ``info`` describes the range: ``{"t0", "t1", "rows"}`` (the ends in ascending order, and the number of
        rows in the range).

        ``res`` is ``{name: {statistic: value}}`` with the statistics of :data:`STAT_ROWS`: ``"n"`` (number of
        values), ``"mean"``, ``"median"``, ``"sd"`` (sample standard deviation), ``"min"``, ``"max"``, ``"pp"``
        (max − min), ``"sem"`` (standard error of the mean, sd / √n) and ``"slope"`` (slope of the least-squares
        line, per minute). When there is a value, ``"t_min"`` and ``"t_max"`` (the times of the smallest and the
        largest value) are added. A statistic that cannot be computed is NaN.
    """
    t = np.asarray(t, dtype=float)
    if t1 < t0:
        t0, t1 = t1, t0
    a = int(np.searchsorted(t, t0, side="left"))
    b = int(np.searchsorted(t, t1, side="right"))
    info = {"t0": t0, "t1": t1, "rows": b - a}
    res = {}
    ts = t[a:b]
    for name, y in cols.items():
        seg = np.asarray(y[a:b], dtype=float)
        m = ~np.isnan(seg)
        v = seg[m]
        n = len(v)
        r = {k: math.nan for k, _ in STAT_ROWS}
        r["n"] = n
        if n:
            r["mean"] = float(v.mean())
            r["median"] = float(np.median(v))
            r["min"] = float(v.min())
            r["max"] = float(v.max())
            r["pp"] = r["max"] - r["min"]
            r["t_min"] = float(ts[m][int(np.argmin(v))])
            r["t_max"] = float(ts[m][int(np.argmax(v))])
        if n >= 2:
            r["sd"] = float(v.std(ddof=1))
            r["sem"] = r["sd"] / math.sqrt(n)
            tv = ts[m] - ts[m][0]
            if tv[-1] > 0:
                r["slope"] = float(np.polyfit(tv, v, 1)[0] * 60.0)
        res[name] = r
    return info, res
