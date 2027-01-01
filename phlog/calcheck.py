# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Buffer health (unusual values, degradation) and the calibration check. Both are found from the calibration history.

Main parts:

* :func:`point_deviations`, :func:`buffer_series`: the deviation δ of each buffer in each calibration.
* :func:`slope_suspects`: finds a reference buffer that has itself moved.
* :func:`analyze`, :func:`check_point`, :func:`buffer_report`, :func:`session_check`: the trend, degradation and
  health of each buffer, and whether a new value is unusual.
* :func:`e0_drift`, :func:`calibration_needs`: the calibration check, which decides whether calibration is needed
  and which buffers to measure.

Buffer deviation δ (one for each point of one calibration)
    δ = the pH this buffer reads with the electrode equation found from the points of the *other buffers* of the
    same calibration only, minus its table pH.

    * The reference buffers are the ones that change little in air (below pH 8: phthalate, phosphate and so on).
      Alkaline buffers (borate, carbonate, calcium hydroxide) absorb CO2 and their pH falls easily, so they are
      not used as the reference for other buffers.
    * When there is only one reference buffer, the slope is taken from the history (the median of the past slopes,
      without outliers).
    * Only buffers measured at about the same temperature (±3 °C) are compared (the points of a temperature
      calibration are compared temperature by temperature too).
    * When a buffer degrades, only the δ of that buffer moves.

When a reference buffer has moved (:func:`slope_suspects`)
    With three or more buffers per calibration, the slope found from the reference buffers (below pH 8) is
    watched over time. If it has changed, one of the reference buffers has moved. The one that moved is the buffer
    for which "the slope found from the rest, without that buffer" does not change (without the buffer that moved,
    the electrode slope looks as it was). That buffer is taken out of the reference, and the rest are the
    reference. When the electrode slope itself has changed, the slope changes whichever buffer is removed, so this
    case does not apply.

Record kept for each buffer (in each point)
    ``bottle`` = ``"new"`` (freshly made) or ``"same"`` (already made, same as last time). The points from a
    ``"new"`` point on are analysed as a new series of that buffer (old bottles and wrong history then have no
    effect). A calibration of the history marked ``exclude_check`` is not used for the buffer judgement.

Analysis of each buffer (the δ from the freshly made point on)
    A robust straight line (Theil–Sen) is fitted; outliers are found from the MAD of the residuals and removed,
    and the line is fitted again. Outliers are used for neither the scatter, the trend nor the baseline.

    * Baseline (the value of the new bottle) = the first value of the line.
    * Degradation = current prediction − baseline.
    * Health = 100 % × (1 − abs(degradation) ÷ replacement limit).
    * Days until the replacement limit = remainder ÷ rate of change.
    * A newly measured value 3.5σ or more (and 0.01 pH or more) away from the prediction is "unusual".
"""

import math

from .calibration import BUFFERS, K25_THEORY, buffer_info, fit, ph_pair
from .i18n import N_

#: Seconds in a day.
DAY = 86400.0

#: Smallest scatter σ assumed for the deviations of a buffer [pH].
SIGMA_FLOOR = 0.003

#: A value this many σ or more away from the fitted line is an outlier.
Z_OUT = 3.5

#: A new deviation is "unusual" only when it is also more than this far from the prediction [pH].
ANOMALY_MIN = 0.01


def msg(key, **args):
    """Build a message that the window translates and shows.

    The recording process does not know the display language, so it sends texts in this form (see
    :func:`phlog.i18n.tr_obj`).

    Args:
        key: The English text, which may contain ``str.format`` fields such as ``{days}``.
        **args: Values for the fields.

    Returns:
        The dictionary ``{"key": key, "args": args}``.
    """
    return {"key": key, "args": args}


def buffer_id(p):
    """Return the id that identifies the buffer of a calibration point in the history.

    Args:
        p: A calibration point (or any dictionary with ``key`` and ``nominal``).

    Returns:
        The key of the buffer table (for example ``"jis_4.01"``) when the point has one. Otherwise, for a buffer
        with any pH, ``"custom:"`` followed by the nominal pH with at most 3 decimals (for example
        ``"custom:7.41"``).
    """
    if p.get("key"):
        return p["key"]
    return f"custom:{float(p.get('nominal', 0.0)):.3f}".rstrip("0").rstrip(".")


def buffer_desc(bid):
    """Return the description of a buffer from its id.

    Args:
        bid: A buffer id from :func:`buffer_id`.

    Returns:
        The dictionary ``{"key", "name", "nominal"}``. For a buffer with a table these are the table key, the
        buffer name (English) and the nominal pH. For a buffer with any pH, ``key`` is None, ``name`` is empty and
        ``nominal`` is the pH taken from the id (NaN when the id holds no number).
    """
    if bid in BUFFERS:
        b = BUFFERS[bid]
        return {"key": bid, "name": b["name"], "nominal": b["nominal"]}
    try:
        nominal = float(bid.split(":", 1)[1])
    except (IndexError, ValueError):
        nominal = math.nan
    return {"key": None, "name": "", "nominal": nominal}


def _median(v):
    """Return the median of the values ``v`` (NaN when there are none)."""
    v = sorted(v)
    n = len(v)
    if n == 0:
        return math.nan
    return v[n // 2] if n % 2 else 0.5 * (v[n // 2 - 1] + v[n // 2])


def _sigma(resid, floor):
    """Return a robust estimate of the scatter σ of residuals.

    σ = 1.4826 × MAD, where MAD is the median of the absolute deviations from the median. For normally
    distributed values this equals the standard deviation.

    Args:
        resid: The residuals.
        floor: Smallest value returned. It is also returned when there are no residuals.

    Returns:
        σ, not smaller than ``floor``.
    """
    if not resid:
        return floor
    return max(1.4826 * _median([abs(r - _median(resid)) for r in resid]), floor)


def _pt_temp(p):
    """Return the temperature of a calibration point [°C].

    This is ``T_used`` (the temperature that was used for the buffer pH and the fit) or, when the point has no
    ``T_used``, ``T``. If that value is missing or NaN, 25 °C is returned.
    """
    t = p.get("T_used", p.get("T"))
    return t if t is not None and t == t else 25.0


def _multi_ph(points):
    """Return True if a slope can be found from the points: 2 or more points that span 1 pH or more."""
    phs = [p["ph"] for p in points]
    return len(phs) >= 2 and max(phs) - min(phs) >= 1.0


#: Buffers with a nominal pH of this value or higher count as alkaline (they absorb CO2 from the air).
ALKALINE_PH = 8.0

#: Largest temperature difference between buffers that are compared with each other [°C].
SAME_T = 3.0


def _alkaline(p):
    """Return True if the point is of an alkaline buffer (nominal pH, or else pH, of :data:`ALKALINE_PH` or more)."""
    return float(p.get("nominal", p.get("ph", 7.0))) >= ALKALINE_PH


def session_slope(h, suspects=()):
    """Return the slope of one calibration, found from the buffers that change little where possible.

    The slope is fitted, in this order, from:

    1. the buffers below pH 8, without the ``suspects``;
    2. when there are ``suspects``: all the other buffers, alkaline ones included.

    If neither gives a slope (the buffers must span 1 pH or more), the slope stored with the calibration is
    returned, provided its points span 1 pH or more.

    Args:
        h: A calibration of the history.
        suspects: Ids of reference buffers suspected of having moved (see :func:`slope_suspects`). They are not
            used.

    Returns:
        The slope at 25 °C, k25 [mV/pH], or None when the calibration gives no slope (one point, or one pH).
    """
    pts = h.get("points", [])
    ok = [p for p in pts if buffer_id(p) not in suspects]
    for use in ([p for p in ok if not _alkaline(p)], ok if suspects else []):
        sel = [{"ph": p["ph"], "E": p["E"], "T": _pt_temp(p)} for p in use]
        if _multi_ph(sel):
            r = fit(sel, mode=h.get("mode", "standard"))
            if r and not r["one_point"]:
                return r["k25"]
    if _multi_ph(pts):
        return h["k25"]
    return None


# ---------------------------------------------------------------- Slope from the history

def ref_slope(history, before_t=math.inf, max_n=10, suspects=()):
    """Return the median, without outliers, of the slopes k25 of the calibrations before ``before_t``.

    The slopes are those of :func:`session_slope` for the calibrations that are used for the buffer check. A slope
    more than :data:`Z_OUT` σ from the median is an outlier, where σ is 1.4826 × MAD and at least 0.2 % of the
    theoretical slope.

    Args:
        history: The calibration history.
        before_t: Only calibrations before this time (epoch [s]) are used.
        max_n: At most this many of the most recent slopes are used.
        suspects: Ids of reference buffers suspected of having moved; they are not used for the slopes.

    Returns:
        The slope at 25 °C [mV/pH], or None when no calibration gives a slope.
    """
    ks = [session_slope(h, suspects) for h in sorted(_usable(history), key=lambda h: h["time"])
          if h["time"] < before_t]
    ks = [k for k in ks if k][-max_n:]
    if not ks:
        return None
    med = _median(ks)
    sig = _sigma(ks, 0.002 * K25_THEORY)
    inl = [k for k in ks if abs(k - med) <= Z_OUT * sig]
    return _median(inl) if inl else med


# ---------------------------------------------------------------- Has a reference buffer moved?

#: The reference buffers are not examined unless there are this many calibrations made with 3 or more buffers.
SUSPECT_MIN_N = 4

#: This many of the most recent calibrations are examined.
SUSPECT_MAX_N = 20

#: When the slope has changed by less than this ratio (0.3 %), the reference buffers are taken as unchanged.
SLOPE_CHANGE_MIN = 0.003


def _session_points(h):
    """Return the points of a calibration that are compared: those within ±3 °C of its median temperature.

    Args:
        h: A calibration of the history.

    Returns:
        A list of ``{"ph", "E", "T", "id", "alk"}`` dictionaries with the buffer pH, the voltage [mV], the
        temperature [°C], the buffer id, and whether the buffer is alkaline.
    """
    pts = [{"ph": p["ph"], "E": p["E"], "T": _pt_temp(p), "id": buffer_id(p), "alk": _alkaline(p)}
           for p in h.get("points", [])]
    if not pts:
        return []
    tm = _median([p["T"] for p in pts])
    return [p for p in pts if abs(p["T"] - tm) <= SAME_T]


def _slope_of(pts):
    """Return the slope k25 [mV/pH] of a standard calibration fitted to the points (None if they give no slope)."""
    if not _multi_ph(pts):
        return None
    r = fit([{"ph": p["ph"], "E": p["E"], "T": p["T"]} for p in pts])
    return r["k25"] if r and not r["one_point"] else None


def _rel_change(series):
    """Return how much a series of slopes has changed from its first to its last value, and its scatter.

    A Theil–Sen line is fitted to the slopes against time (no trend is fitted when the series spans less than
    1 day). The change is the trend × the time span. The scatter is the robust σ of the residuals (1.4826 × MAD,
    at least 0.05 % of the median).

    Args:
        series: ``[(time (epoch [s]), slope), ...]`` in order of time.

    Returns:
        A tuple ``(change, scatter)``. Both are ratios to the median slope, and the change is an absolute value.
    """
    xs = [(t - series[0][0]) / DAY for t, _ in series]
    ys = [k for _, k in series]
    med = _median(ys)
    span = xs[-1] - xs[0]
    slope = _theil_sen(xs, ys) if span >= 1.0 else 0.0
    inter = _median([y - slope * x for x, y in zip(xs, ys)])
    sig = _sigma([y - (inter + slope * x) for x, y in zip(xs, ys)], 0.0005 * med)
    return abs(slope * span) / med, sig / med


def slope_suspects(history):
    """Find a reference buffer (below pH 8) that is suspected of having moved.

    A buffer is taken to have moved when the slope found from the reference buffers has changed with time, while
    the slope found from the rest without that buffer (alkaline buffers are used here too) has not. This needs a
    history of calibrations made with 3 or more buffers. Only the calibrations made since a reference buffer was
    last freshly made are examined.

    In detail:

    * The calibrations examined are the last :data:`SUSPECT_MAX_N` in which 3 or more buffers were measured at
      about the same temperature. At least :data:`SUSPECT_MIN_N` are needed.
    * The slope of the reference buffers counts as changed when its change from first to last is at least
      :data:`SLOPE_CHANGE_MIN` and at least 3 times its scatter (both as ratios to the median slope).
    * Each reference buffer is left out in turn. The buffer whose removal leaves the smallest change is the
      suspect, provided that change is less than half the change with all the reference buffers. Otherwise the
      slope changes whichever buffer is removed: the electrode slope itself has changed, and no buffer is
      suspected.

    Args:
        history: The calibration history.

    Returns:
        A set of buffer ids, which is empty or holds the one suspected buffer.
    """
    hist = sorted(_usable(history), key=lambda h: h["time"])
    t_new = max((h["time"] for h in hist for p in h.get("points", [])
                 if p.get("bottle") == "new" and not _alkaline(p)), default=None)
    rows = []
    for h in hist:
        if t_new is not None and h["time"] < t_new:
            continue
        pts = _session_points(h)
        if len({p["id"] for p in pts}) >= 3:
            rows.append((h["time"], pts))
    rows = rows[-SUSPECT_MAX_N:]
    if len(rows) < SUSPECT_MIN_N:
        return set()

    def series(drop):
        out = []
        for t, pts in rows:
            k = _slope_of([p for p in pts if not drop(p)])
            if k:
                out.append((t, k))
        return out

    prior = series(lambda p: p["alk"])
    if len(prior) < SUSPECT_MIN_N:
        return set()
    c0, s0 = _rel_change(prior)
    if c0 < max(SLOPE_CHANGE_MIN, 3.0 * s0):
        return set()   # the slope of the reference buffers has not changed
    best = None
    for bid in sorted({p["id"] for _, pts in rows for p in pts if not p["alk"]}):
        s = series(lambda p, b=bid: p["id"] == b)
        if len(s) < SUSPECT_MIN_N:
            continue
        c, _ = _rel_change(s)
        if best is None or c < best[0]:
            best = (c, bid)
    if best is not None and best[0] < 0.5 * c0:
        return {best[1]}
    return set()   # the slope changes whichever buffer is removed: the electrode slope has changed


# ---------------------------------------------------------------- Buffer deviation

def point_deviations(entry, k_ref, suspects=()):
    """Return the deviation δ of each point of one calibration.

    For each point, the electrode equation is fitted (:func:`phlog.calibration.fit`) to the points of the other
    buffers that were measured within ±3 °C of it. δ = the pH that the point reads with this equation (with
    temperature compensation) − its buffer pH.

    * The reference is the other buffers below pH 8 that are not in ``suspects``. They must span 1 pH or more;
      when they do not (one reference buffer, for example), they are used with the slope ``k_ref``.
    * An alkaline buffer that has no such reference is compared with all the other buffers (alkaline against
      alkaline), on the same condition.
    * Otherwise δ cannot be found: without a reference that changes little, it cannot be decided which buffer
      has moved.

    Args:
        entry: A calibration, ``{"points": [...], "mode": "standard" or "temperature"}``.
        k_ref: Slope from the history [mV/pH] (see :func:`ref_slope`), or None. It is used when the reference
            buffers give no slope.
        suspects: Ids of reference buffers suspected of having moved. They are not used as the reference for
            other buffers.

    Returns:
        A list with one element for each point, which is δ [pH], or None where δ cannot be found.
    """
    pts = entry.get("points", [])
    fp = [{"ph": p["ph"], "E": p["E"], "T": _pt_temp(p), "id": buffer_id(p), "alk": _alkaline(p)} for p in pts]
    out = []
    for p in fp:
        # Only the other buffers measured at about the same temperature (±3 °C) are compared (so that the
        # temperature behaviour of the electrode has no effect)
        others = [o for o in fp if o["id"] != p["id"] and abs(o["T"] - p["T"]) <= SAME_T]
        stable = [o for o in others if not o["alk"] and o["id"] not in suspects]
        if _multi_ph(stable) or (stable and k_ref is not None):
            ref = stable
        elif p["alk"] and others and (_multi_ph(others) or k_ref is not None):
            ref = others  # the only reference is alkaline buffers (alkaline against alkaline)
        else:
            out.append(None)  # no reference that changes little, so it cannot be decided which one has moved
            continue
        r = fit(ref, mode=entry.get("mode", "standard"), prior_k25=k_ref)
        if r is None:
            out.append(None)
            continue
        out.append(ph_pair(p["E"], p["T"], r)[1] - p["ph"])
    return out


def buffer_series(history, suspects=None):
    """Return the series of deviations of each buffer over the history.

    The calibrations that are used for the buffer check are taken in order of time. The slope from the history
    given to :func:`point_deviations` for each of them is :func:`ref_slope` of the calibrations before it.

    Args:
        history: The calibration history.
        suspects: Ids of reference buffers suspected of having moved. With None they are found with
            :func:`slope_suspects`.

    Returns:
        ``{buffer id: [{"t", "d", "cal", "T", "new"}, ...]}`` in order of time. The items are the time of the
        calibration (epoch [s]), the deviation δ [pH], the id of the calibration, the temperature of the point
        [°C], and whether the buffer was recorded as freshly made. Points whose δ cannot be found are left out.
    """
    hist = sorted(_usable(history), key=lambda h: h["time"])
    if suspects is None:
        suspects = slope_suspects(hist)
    series = {}
    for i, h in enumerate(hist):
        k_ref = ref_slope(hist[:i], suspects=suspects)
        for p, d in zip(h.get("points", []), point_deviations(h, k_ref, suspects)):
            if d is not None and d == d:
                series.setdefault(buffer_id(p), []).append({"t": h["time"], "d": d, "cal": h.get("id"),
                                                            "T": _pt_temp(p), "new": p.get("bottle") == "new"})
    return series


def bottle_times(history):
    """Return the times at which each buffer was recorded as freshly made.

    Points whose deviation could not be found are included. So are calibrations that are not used for the buffer
    check (``exclude_check``): their record "freshly made" still counts.

    Args:
        history: The calibration history.

    Returns:
        ``{buffer id: [time of the calibration (epoch [s]), ...]}``.
    """
    out = {}
    for h in history:   # the record "freshly made" counts even in a calibration not used for the check
        if not h.get("time"):
            continue
        for p in h.get("points", []):
            if p.get("bottle") == "new":
                out.setdefault(buffer_id(p), []).append(h["time"])
    return out


def opened_at(times, now=None):
    """Return the time at which a buffer was last freshly made.

    Args:
        times: The times of the buffer from :func:`bottle_times` (epoch [s]), or None.
        now: Times later than this are ignored. With None all the times are used.

    Returns:
        The latest of the times, or None when there is no record.
    """
    times = [t for t in times or [] if now is None or t <= now]
    return max(times) if times else None


def _usable(history):
    """Return the calibrations used for the buffer check: those with a time that are not marked ``exclude_check``."""
    return [h for h in history if h.get("time") and not h.get("exclude_check")]


def _theil_sen(x, y):
    """Return the Theil–Sen slope of ``y`` against ``x``: the median of the slopes of all pairs of points.

    Only pairs ``i < j`` with ``x[j] > x[i]`` are used. When there is no such pair, 0.0 is returned.
    """
    s = [(y[j] - y[i]) / (x[j] - x[i]) for i in range(len(x)) for j in range(i + 1, len(x)) if x[j] > x[i]]
    return _median(s) if s else 0.0


def analyze(series, opened_at=None, now=None, thr=0.05):
    """Analyse the deviations of one buffer: trend, scatter, outliers, degradation and health.

    Points before ``opened_at`` (the time the bottle was renewed) are not used. With x = days since the first
    point used and y = δ:

    1. A robust line is fitted. The slope is the Theil–Sen slope (0 with fewer than 4 points, or when they span
       less than 1 day), the intercept is the median of y − slope·x, and σ = 1.4826 × MAD of the residuals (at
       least :data:`SIGMA_FLOOR`).
    2. If the trend is buried in the scatter (abs(slope) × time span < 2σ), there is taken to be no trend: the
       slope is 0 and the intercept is the median of y.
    3. Points more than :data:`Z_OUT` σ from the line are outliers. The line is fitted again without them. This
       is repeated at most 3 times, and outliers are not removed when fewer than 3 points would be left.

    With the fitted line ``base + slope_day * days``:

    * prediction now = the line at the time ``now``;
    * degradation = prediction now − ``base``;
    * health = 100 % × (1 − abs(degradation) ÷ ``thr``), limited to 0–100 %;
    * days left = (``thr`` − abs(degradation)) ÷ abs(``slope_day``), not below 0.

    Args:
        series: The deviations of the buffer, from :func:`buffer_series`.
        opened_at: Time at which the buffer was last freshly made (epoch [s]). With None all points are used.
        now: Time of the current prediction (epoch [s]). With None the time of the last point is used.
        thr: Replacement limit [pH].

    Returns:
        A dictionary. It always has ``"n"`` (number of points), ``"n_out"`` (number of outliers), ``"status"``,
        ``"need"`` (number of points still needed) and ``"thr"``. With fewer than 3 points ``"status"`` is
        ``"few"``. Otherwise it is ``"ok"``, and the dictionary also has ``"t0"`` (time of the first point, epoch
        [s]), ``"base"`` (baseline: the line at ``t0`` [pH]), ``"slope_day"`` (trend [pH/day]), ``"sigma"``
        (scatter σ [pH]), ``"pred_now"`` and ``"degradation"`` [pH], ``"health"`` [%], ``"days_left"`` (None when
        there is no trend), ``"last"`` (the last point) and ``"outliers"`` (the points that are outliers).
    """
    pts = [x for x in series if opened_at is None or x["t"] >= opened_at]
    res = {"n": len(pts), "n_out": 0, "status": "few", "need": max(0, 3 - len(pts)), "thr": thr}
    if len(pts) < 3:
        return res
    t0 = pts[0]["t"]
    xs = [(p["t"] - t0) / DAY for p in pts]
    ys = [p["d"] for p in pts]
    mask = [True] * len(pts)
    slope = inter = 0.0
    sigma = SIGMA_FLOOR
    for _ in range(3):
        sx = [x for x, m in zip(xs, mask) if m]
        sy = [y for y, m in zip(ys, mask) if m]
        slope = _theil_sen(sx, sy) if len(sx) >= 4 and max(sx) - min(sx) >= 1.0 else 0.0
        inter = _median([y - slope * x for x, y in zip(sx, sy)])
        resid_in = [y - (inter + slope * x) for x, y in zip(sx, sy)]
        sigma = _sigma(resid_in, SIGMA_FLOOR)
        # If the trend is buried in the scatter, it is taken that there is no trend
        if slope and abs(slope) * (max(sx) - min(sx)) < 2.0 * sigma:
            slope = 0.0
            inter = _median(sy)
            sigma = _sigma([y - inter for y in sy], SIGMA_FLOOR)
        new = [abs(y - (inter + slope * x)) <= Z_OUT * sigma for x, y in zip(xs, ys)]
        if new == mask or sum(new) < 3:
            break
        mask = new
    now = pts[-1]["t"] if now is None else now
    now_d = (now - t0) / DAY
    pred_now = inter + slope * now_d
    deg = pred_now - inter
    health = max(0.0, min(100.0, 100.0 * (1.0 - abs(deg) / thr)))
    days_left = None
    if abs(slope) > 1e-9:
        days_left = max(0.0, (thr - abs(deg)) / abs(slope))
    res.update({
        "status": "ok", "n_out": mask.count(False), "t0": t0, "base": inter, "slope_day": slope,
        "sigma": sigma, "pred_now": pred_now, "degradation": deg, "health": health, "days_left": days_left,
        "last": pts[-1], "outliers": [p for p, m in zip(pts, mask) if not m],
    })
    return res


def check_point(an, t, d):
    """Compare a newly measured deviation with the analysis of its buffer.

    Args:
        an: The analysis of the buffer, from :func:`analyze`.
        t: Time of the new measurement (epoch [s]).
        d: The new deviation δ [pH].

    Returns:
        None when there is no analysis or it has not enough history. Otherwise a dictionary with ``"resid"``
        (δ − the prediction of the fitted line at ``t`` [pH]), ``"z"`` (``resid`` ÷ σ), ``"anomaly"`` (True when
        the value is unusual: abs(z) > :data:`Z_OUT` and abs(resid) > :data:`ANOMALY_MIN`), ``"shift"``
        (δ − baseline [pH]) and ``"health"`` (100 % × (1 − abs(shift) ÷ replacement limit), limited to 0–100 %).
    """
    if not an or an.get("status") != "ok":
        return None
    pred = an["base"] + an["slope_day"] * (t - an["t0"]) / DAY
    resid = d - pred
    z = resid / an["sigma"]
    shift = d - an["base"]
    return {"resid": resid, "z": z, "anomaly": abs(z) > Z_OUT and abs(resid) > ANOMALY_MIN,
            "health": max(0.0, min(100.0, 100.0 * (1.0 - abs(shift) / an["thr"]))), "shift": shift}


def buffer_report(history, now, thr=0.05):
    """Analyse every buffer of the history, each from the point at which it was last freshly made.

    Args:
        history: The calibration history.
        now: Current time (epoch [s]).
        thr: Replacement limit [pH].

    Returns:
        ``{buffer id: analysis}``. Each analysis is the result of :func:`analyze` with three more items, which
        are ``"series"`` (all the deviations of the buffer, from :func:`buffer_series`), ``"opened"`` (the time
        it was last freshly made, or None) and ``"ref_suspect"`` (True when it is a reference buffer suspected of
        having moved, see :func:`slope_suspects`).
    """
    suspects = slope_suspects(history)
    series = buffer_series(history, suspects)
    bt = bottle_times(history)
    return {bid: dict(analyze(s, opened_at(bt.get(bid), now), now, thr), series=s, opened=opened_at(bt.get(bid), now),
                      ref_suspect=bid in suspects)
            for bid, s in series.items()}


def session_check(points, mode, history, now, thr=0.05):
    """Compare each point measured now (not yet in the history) with the history of its buffer.

    A point with ``bottle`` = ``"new"`` (freshly made) is not compared with the trend of the old bottle. It is
    compared with the baseline of a new bottle (the usual first value) and is not reported as unusual; the
    difference is for reference only (it may come from how the buffer was made, for example).

    Args:
        points: The points measured for this calibration.
        mode: The calibration method, ``"standard"`` or ``"temperature"``.
        history: The calibration history.
        now: Current time (epoch [s]).
        thr: Replacement limit [pH].

    Returns:
        A list with one dictionary for each point. Its items are ``"d"`` (deviation δ [pH], or None when it
        cannot be found), ``"check"`` (the result of :func:`check_point`, or None when there is no δ or not
        enough history, with the changes described above for a freshly made buffer),
        ``"analysis"`` (the analysis of the buffer from :func:`buffer_report`, or None when the buffer is not in
        the history), ``"alkaline"`` (True for a buffer of pH 8 or more) and ``"new"`` (True when the buffer was
        freshly made).
    """
    suspects = slope_suspects(history)
    k_ref = ref_slope(history, now, suspects=suspects)
    devs = point_deviations({"points": points, "mode": mode}, k_ref, suspects)
    report = buffer_report(history, now, thr)
    out = []
    for p, d in zip(points, devs):
        bid = buffer_id(p)
        an = report.get(bid)
        c = check_point(an, now, d) if d is not None else None
        if c is not None and p.get("bottle") == "new":
            c = dict(c, anomaly=False, resid=d - an["base"], health=100.0)
        out.append({"d": d, "check": c, "analysis": an, "alkaline": buffer_desc(bid)["nominal"] >= 8.0,
                    "new": p.get("bottle") == "new"})
    return out


def buffer_suspect(report, bid, health_min=50.0):
    """Tell from the history whether a buffer is suspected of degradation.

    Args:
        report: The result of :func:`buffer_report`.
        bid: The buffer id.
        health_min: The buffer is suspected when its health is below this value [%].

    Returns:
        A message (see :func:`msg`) that gives the reason, or None when the buffer is not suspected or has not
        enough history.
    """
    an = (report or {}).get(bid)
    if not an or an.get("status") != "ok":
        return None
    if an["health"] < health_min:
        return msg(N_("Suspected degradation: shifted by {deg} pH since it was made (health {h} %)"),
                   deg=f"{an['degradation']:+.3f}", h=f"{an['health']:.0f}")
    return None


# ---------------------------------------------------------------- Is calibration needed?

#: Default settings of the calibration check. They are ``max_days`` (calibration validity [days]), ``drift_tol``
#: (allowed error [pH]), ``thr`` (buffer replacement limit [pH]), and ``t_margin`` [°C] and ``ph_margin`` [pH] (how
#: far the measured temperature and pH may be outside the calibrated range).
DEFAULT_OPTS = {"max_days": 7.0, "drift_tol": 0.02, "thr": 0.05, "t_margin": 5.0, "ph_margin": 0.5}


def e0_drift(history, max_n=10):
    """Return the change per day of the voltage at pH 7 (e0), found from the history.

    A Theil–Sen line is fitted to e0 against time over the most recent calibrations that are used for the buffer
    check. Values more than :data:`Z_OUT` σ from the line are outliers (σ = 1.4826 × MAD of the residuals, at
    least 0.2 mV). When 3 or more values are left, the slope is fitted again without the outliers.

    Args:
        history: The calibration history.
        max_n: At most this many of the most recent calibrations are used.

    Returns:
        The drift [mV/day], or None when it cannot be found (fewer than 3 calibrations, or calibrations that span
        less than 2 days).
    """
    hist = sorted(_usable(history), key=lambda h: h["time"])[-max_n:]
    if len(hist) < 3:
        return None
    xs = [(h["time"] - hist[0]["time"]) / DAY for h in hist]
    ys = [h["e0"] for h in hist]
    if xs[-1] - xs[0] < 2.0:
        return None
    slope = _theil_sen(xs, ys)
    inter = _median([y - slope * x for x, y in zip(xs, ys)])
    resid = [y - (inter + slope * x) for x, y in zip(xs, ys)]
    sig = _sigma(resid, 0.2)
    keep = [(x, y) for x, y, r in zip(xs, ys, resid) if abs(r) <= Z_OUT * sig]
    if len(keep) >= 3:
        slope = _theil_sen([k[0] for k in keep], [k[1] for k in keep])
    return slope


def _available(history, favorites, report):
    """Return the buffers that can be suggested: those used in the history, and the favourites.

    Args:
        history: The calibration history.
        favorites: The favourite buffers, or None.
        report: The result of :func:`buffer_report`, or None.

    Returns:
        ``{buffer id: {"nominal", "count", "last", "health"}}`` with the nominal pH, the number of points in the
        history, the time of the last use (epoch [s]; 0 when it was never used) and the health [%] (None when
        there is not enough history).
    """
    av = {}
    for h in history:
        for p in h.get("points", []):
            bid = buffer_id(p)
            a = av.setdefault(bid, {"nominal": float(p.get("nominal", p["ph"])), "count": 0, "last": 0.0})
            a["count"] += 1
            a["last"] = max(a["last"], h.get("time") or 0.0)
    for f in favorites or []:
        info = buffer_info(f)
        bid = buffer_id({"key": info["key"], "nominal": info["nominal"]})
        av.setdefault(bid, {"nominal": info["nominal"], "count": 0, "last": 0.0})
    for bid, a in av.items():
        an = (report or {}).get(bid) or {}
        a["health"] = an.get("health") if an.get("status") == "ok" else None
    return av


def _suggest_known(lo=None, hi=None):
    """Return examples of buffers with a table whose pH is ``lo`` or lower (or ``hi`` or higher).

    The examples are taken from the JIS / NIST buffers, the nearest first.

    Args:
        lo: Upper limit of the nominal pH, or None.
        hi: Lower limit of the nominal pH, or None.

    Returns:
        A list of at most 2 keys of :data:`phlog.calibration.BUFFERS`.
    """
    c = [(b["nominal"], k) for k, b in BUFFERS.items() if k.startswith("jis_")]
    if lo is not None:
        c = sorted([x for x in c if x[0] <= lo], reverse=True)
    if hi is not None:
        c = sorted([x for x in c if x[0] >= hi])
    return [k for _, k in c[:2]]


def calibration_needs(active, history, favorites, now, sample=None, opts=None):
    """Decide whether calibration is needed, and suggest the buffers to measure.

    Calibration is needed when any of these holds:

    * There is no calibration yet (the theoretical calibration is in use).
    * The calibration is older than ``max_days``.
    * The probable shift of the reading since the calibration exceeds ``drift_tol``. The shift [pH] is the drift
      of the voltage at pH 7 from :func:`e0_drift` [mV/day] × the age of the calibration [days] ÷ the slope k25
      [mV/pH].
    * The slope of the calibration is outside 95–102 % of theory (only when its points span 1 pH or more).
    * A buffer gave an unusual value (an outlier in :func:`analyze`) in the calibration in use.
    * The health of a buffer is below 50 %.
    * The measured pH range is outside the calibrated pH range by more than ``ph_margin``. With a one-point
      calibration this counts only when an end of the measured range is more than 1.5 pH from the calibrated pH.
    * The measured temperature range is outside the calibrated temperature range by more than ``t_margin``.
    * The measured temperature spans 8 °C or more, and the calibration in use is not a temperature calibration.

    The last two also make the suggested method a temperature calibration.

    The buffers are chosen from the ones in the history and the favourites: the nearest one at or below the lower
    end of the pH range, the nearest one at or above its upper end, and the one nearest pH 7 when fewer than two
    were found or when the two are more than 4 pH apart. The pH range is the measured one; when it is not known,
    the calibrated one; when there is none, pH 4–9. Where no buffer covers an end of the range, a pH range is
    given instead, with examples. The temperature range to measure at is taken from the measured temperatures.
    For a temperature calibration, the buffer nearest pH 7 is also to be measured at both ends of the measured
    temperature range (widened to 8 °C when it is narrower).

    Args:
        active: The calibration in use, or None.
        history: The calibration history.
        favorites: The favourite buffers (see :func:`phlog.calibration.buffer_info`), or None.
        now: Current time (epoch [s]).
        sample: The range measured recently, ``{"ph": (low, high), "t": (low, high)}`` [pH], [°C]. None, or a
            missing item, when it is not known.
        opts: Settings that replace those of :data:`DEFAULT_OPTS`, or None.

    Returns:
        A dictionary with these items.

        * ``"needed"``: True when calibration is needed.
        * ``"reasons"``: the reasons, a list of messages (see :func:`msg`). Where a message has the argument
          ``buf``, it is a buffer id.
        * ``"recommend"``: what to measure, a list of items of two kinds.
          ``{"kind": "buffer", "id", "t_range": (low, high) or None, "notes": [message, ...]}`` is a buffer to
          measure, with the temperature range to measure it at [°C].
          ``{"kind": "range", "ph_hi" or "ph_lo", "examples": [buffer id, ...]}`` says that a buffer of pH
          ``ph_hi`` or lower (or of pH ``ph_lo`` or higher) is needed, and that there is none in the history or
          the favourites.
        * ``"mode"``: the suggested method, ``"standard"`` or ``"temperature"``.
        * ``"next_due"``: the time at which the next calibration is due (epoch [s]): the end of the validity
          period, or the time at which the drift reaches ``drift_tol`` if that is earlier. None when there is no
          calibration.
        * ``"report"``: the result of :func:`buffer_report`.
    """
    o = dict(DEFAULT_OPTS, **(opts or {}))
    sample = sample or {}
    reasons = []
    report = buffer_report(history, now, o["thr"])
    theory = not active or active.get("id") == "theory"
    pts = [] if theory else active.get("points", [])
    next_due = None

    if theory:
        reasons.append(msg(N_("Not calibrated yet")))
    else:
        age_d = (now - (active.get("time") or now)) / DAY
        due_age = (active.get("time") or now) + o["max_days"] * DAY
        next_due = due_age
        if age_d > o["max_days"]:
            reasons.append(msg(N_("{days} days since the last calibration (limit {max} days)"),
                               days=f"{age_d:.1f}", max=f"{o['max_days']:g}"))
        rate = e0_drift(history)
        if rate:
            err = abs(rate) * age_d / active["k25"]
            due_drift = (active.get("time") or now) + o["drift_tol"] * active["k25"] / abs(rate) * DAY
            next_due = min(next_due, due_drift)
            if err > o["drift_tol"]:
                reasons.append(msg(N_("From the history, the voltage at pH 7 changes by {rate} mV per day. The "
                                      "reading has probably shifted by {err} pH since the last calibration"),
                                   rate=f"{rate:+.2f}", err=f"{err:.3f}"))
        pct = active["k25"] / K25_THEORY * 100.0
        if _multi_ph(pts) and not 95.0 <= pct <= 102.0:
            reasons.append(msg(N_("The last calibration slope was {pct} %, outside 95–102 %"), pct=f"{pct:.1f}"))
        for bid, an in report.items():
            last = an.get("last")
            if an.get("status") == "ok" and last and last.get("cal") == active.get("id") and \
                    any(x is last for x in an.get("outliers", [])):
                reasons.append(msg(N_("In the last calibration, {buf} gave an unusual value"), buf=bid))

    # Degradation of the buffers
    weak = set()
    for bid, an in report.items():
        if an.get("status") == "ok" and an["health"] < 50.0:
            weak.add(bid)
            reasons.append(msg(N_("{buf} health is {h} % (suspected degradation; making a fresh one is recommended)"),
                               buf=bid, h=f"{an['health']:.0f}"))

    # The measured range and the calibrated range
    cal_ph = (min(p["ph"] for p in pts), max(p["ph"] for p in pts)) if pts else None
    cal_t = (min(_pt_temp(p) for p in pts), max(_pt_temp(p) for p in pts)) if pts else None
    s_ph, s_t = sample.get("ph"), sample.get("t")
    if s_ph and cal_ph and (s_ph[0] < cal_ph[0] - o["ph_margin"] or s_ph[1] > cal_ph[1] + o["ph_margin"]):
        if len(pts) >= 2 or abs(s_ph[0] - cal_ph[0]) > 1.5 or abs(s_ph[1] - cal_ph[1]) > 1.5:
            reasons.append(msg(N_("The measured pH ({lo}–{hi}) is outside the calibrated range ({clo}–{chi})"),
                               lo=f"{s_ph[0]:.2f}", hi=f"{s_ph[1]:.2f}", clo=f"{cal_ph[0]:.2f}", chi=f"{cal_ph[1]:.2f}"))
    temp_needed = False
    if s_t and cal_t and (s_t[0] < cal_t[0] - o["t_margin"] or s_t[1] > cal_t[1] + o["t_margin"]):
        temp_needed = True
        reasons.append(msg(N_("The measuring temperature ({lo}–{hi} °C) is far from the calibration temperature "
                              "({clo}–{chi} °C)"),
                           lo=f"{s_t[0]:.1f}", hi=f"{s_t[1]:.1f}", clo=f"{cal_t[0]:.1f}", chi=f"{cal_t[1]:.1f}"))
    if s_t and s_t[1] - s_t[0] >= 8.0 and not (active or {}).get("mode") == "temperature":
        if not temp_needed:
            reasons.append(msg(N_("The measuring temperature varies by {span} °C. A temperature calibration "
                                  "makes it more accurate"),
                               span=f"{s_t[1] - s_t[0]:.1f}"))
        temp_needed = True

    # Buffers to measure
    av = _available(history, favorites, report)
    lo, hi = (s_ph if s_ph else (cal_ph if cal_ph else (4.0, 9.0)))
    rec = []
    below = sorted([(a["nominal"], bid) for bid, a in av.items() if a["nominal"] <= lo + 0.05], reverse=True)
    above = sorted([(a["nominal"], bid) for bid, a in av.items() if a["nominal"] >= hi - 0.05])
    chosen = []
    if below:
        chosen.append(below[0][1])
    else:
        rec.append({"kind": "range", "ph_hi": round(lo, 1), "examples": _suggest_known(lo=lo)})
    if above:
        if not chosen or above[0][1] != chosen[0]:
            chosen.append(above[0][1])
    else:
        rec.append({"kind": "range", "ph_lo": round(hi, 1), "examples": _suggest_known(hi=hi)})
    near7 = sorted([(abs(a["nominal"] - 7.0), bid) for bid, a in av.items()])
    if near7 and near7[0][1] not in chosen and (len(chosen) < 2 or
                                                 av[chosen[-1]]["nominal"] - av[chosen[0]]["nominal"] > 4.0):
        chosen.append(near7[0][1])
    chosen = sorted(set(chosen), key=lambda b: av[b]["nominal"])

    def t_range_around(t):
        # the range t ± 2 °C, with both ends rounded to whole degrees
        return (math.floor(t - 2.0 + 0.5), math.floor(t + 2.0 + 0.5))

    if s_t:
        t_main = t_range_around(0.5 * (s_t[0] + s_t[1])) if s_t[1] - s_t[0] < 6.0 else (round(s_t[0]) - 1, round(s_t[1]) + 1)
    else:
        t_main = None
    for bid in chosen:
        notes = []
        if bid in weak:
            notes.append(msg(N_("Suspected degradation. Use a freshly made buffer")))
        rec.append({"kind": "buffer", "id": bid, "t_range": t_main, "notes": notes})
    mode = "standard"
    if temp_needed and s_t:
        mode = "temperature"
        base = near7[0][1] if near7 else (chosen[0] if chosen else None)
        if base:
            # Both ends of the measured temperature range (when it is narrower than 8 °C, it is widened to 8 °C
            # about its middle)
            span = max(s_t[1] - s_t[0], 8.0)
            mid = 0.5 * (s_t[0] + s_t[1])
            for rng in (t_range_around(mid - span / 2), t_range_around(mid + span / 2)):
                rec.append({"kind": "buffer", "id": base, "t_range": rng,
                            "notes": [msg(N_("Measure at another temperature for the temperature calibration"))]})
    return {"needed": bool(reasons), "reasons": reasons, "recommend": rec, "mode": mode, "next_due": next_due,
            "report": report}
