# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""pH calibration: buffer tables, the calibration fit, the pH calculation and the calibration history file.

Main parts:

* :data:`BUFFERS`, :data:`BUFFER_SETS`, :func:`buffer_info`, :func:`buffer_ph`: the buffer tables (the change of
  the buffer pH with temperature). For a buffer with a table, the pH at the measured temperature is taken from the
  table by linear interpolation.
* :func:`ph_pair`, :func:`ph_arrays`: the pH calculation.
* :func:`fit`: the calibration fit (standard calibration and temperature calibration).
* :func:`load_store`, :func:`save_store`, :func:`active_cal`: the calibration history file.

pH calculation
    The electrode model is (τ = T − 25 °C)::

        E = E0 + c1·τ − (k25 + kT·τ)·(pH − 7)

        pH with temperature compensation    = 7 − (E − E0 − c1·τ) / (k25 + kT·τ)    T is the measured temperature
        pH without temperature compensation = 7 − (E − E0) / k25                    electrode taken at 25 °C (τ = 0)

    * E0 (``e0``): voltage at pH 7 and 25 °C (asymmetry potential) [mV].
    * k25 (``k25``): slope at 25 °C [mV/pH] (59.16 in theory).
    * c1 (``e0_t``): temperature coefficient of the voltage at pH 7 [mV/K] (0 for an ideal electrode).
    * kT (``k_t``): temperature coefficient of the slope [mV/pH/K] (k25 / 298.15 for an ideal electrode).

    With c1 = 0 and kT = k25 / 298.15 this is the Nernst equation with the isopotential point at pH 7::

        E = E0 − k25 × (T + 273.15) / 298.15 × (pH − 7)
        pH with temperature compensation = 7 − (E − E0) / (k25 × (T + 273.15) / 298.15)

Calibration fit
    * 1 point: the slope is kept (the slope given by the caller, otherwise the theoretical slope) and only E0 is
      fitted.
    * 2 or more points: E0 and k25 are found by least squares from (buffer pH at T, E, T) of each point.
    * Temperature calibration: c1 is fitted too and, when the points allow it, kT (see :func:`fit`).
"""

import json
import math
import os
import time

from .i18n import N_

#: Theoretical slope of the electrode at 25 °C [mV/pH].
K25_THEORY = 59.16

#: pH at which the electrode equation is centred. The voltage at pH 7 is E0, and an ideal electrode has its
#: isopotential point there.
ISO_PH = 7.0

#: Buffer tables, as ``{key: {"name": English name, "nominal": pH at 25 °C, "table": [(temperature [°C], pH), ...]}}``.
#:
#: The JIS Z 8802 / NIST standard solutions have the NIST (Bates) values. The US 7.00 and the DIN 19267 tables are
#: typical manufacturer values and can differ by 0.01–0.02 between manufacturers. When the table on the label of
#: the bottle differs, use the values of the label.
BUFFERS = {
    "jis_1.68": {"name": N_("Oxalate"), "nominal": 1.68, "table": [
        (0, 1.666), (5, 1.668), (10, 1.670), (15, 1.672), (20, 1.675), (25, 1.679), (30, 1.683),
        (35, 1.688), (40, 1.694), (45, 1.700), (50, 1.707), (55, 1.715), (60, 1.723)]},
    "jis_4.01": {"name": N_("Phthalate"), "nominal": 4.01, "table": [
        (0, 4.003), (5, 3.999), (10, 3.998), (15, 3.999), (20, 4.002), (25, 4.008), (30, 4.015),
        (35, 4.024), (40, 4.035), (45, 4.047), (50, 4.060), (55, 4.075), (60, 4.091)]},
    "jis_6.86": {"name": N_("Neutral phosphate"), "nominal": 6.86, "table": [
        (0, 6.984), (5, 6.951), (10, 6.923), (15, 6.900), (20, 6.881), (25, 6.865), (30, 6.853),
        (35, 6.844), (40, 6.838), (45, 6.834), (50, 6.833), (55, 6.834), (60, 6.836)]},
    "jis_9.18": {"name": N_("Borate"), "nominal": 9.18, "table": [
        (0, 9.464), (5, 9.395), (10, 9.332), (15, 9.276), (20, 9.225), (25, 9.180), (30, 9.139),
        (35, 9.102), (40, 9.068), (45, 9.038), (50, 9.011), (55, 8.985), (60, 8.962)]},
    "jis_10.01": {"name": N_("Carbonate"), "nominal": 10.01, "table": [
        (0, 10.317), (5, 10.245), (10, 10.179), (15, 10.118), (20, 10.062), (25, 10.012), (30, 9.966),
        (35, 9.925), (40, 9.889), (45, 9.856), (50, 9.828)]},
    "jis_12.45": {"name": N_("Calcium hydroxide"), "nominal": 12.45, "table": [
        (0, 13.423), (5, 13.207), (10, 13.003), (15, 12.810), (20, 12.627), (25, 12.454), (30, 12.289),
        (35, 12.133), (40, 11.984), (45, 11.841), (50, 11.705), (55, 11.574), (60, 11.449)]},
    "us_7.00": {"name": N_("Phosphate (technical)"), "nominal": 7.00, "table": [
        (0, 7.12), (5, 7.09), (10, 7.06), (15, 7.04), (20, 7.02), (25, 7.00), (30, 6.99),
        (35, 6.98), (40, 6.97), (45, 6.97), (50, 6.97)]},
    "din_1.09": {"name": N_("DIN 19267 pH 1.09"), "nominal": 1.09, "table": [
        (5, 1.08), (10, 1.09), (15, 1.09), (20, 1.09), (25, 1.09), (30, 1.10), (35, 1.10),
        (40, 1.10), (45, 1.10), (50, 1.11)]},
    "din_4.65": {"name": N_("DIN 19267 pH 4.65"), "nominal": 4.65, "table": [
        (5, 4.67), (10, 4.66), (15, 4.66), (20, 4.65), (25, 4.65), (30, 4.65), (35, 4.65),
        (40, 4.66), (45, 4.67), (50, 4.68)]},
    "din_6.79": {"name": N_("DIN 19267 pH 6.79"), "nominal": 6.79, "table": [
        (5, 6.87), (10, 6.84), (15, 6.82), (20, 6.80), (25, 6.79), (30, 6.78), (35, 6.77),
        (40, 6.76), (45, 6.76), (50, 6.76)]},
    "din_9.23": {"name": N_("DIN 19267 pH 9.23"), "nominal": 9.23, "table": [
        (5, 9.43), (10, 9.37), (15, 9.32), (20, 9.27), (25, 9.23), (30, 9.18), (35, 9.13),
        (40, 9.09), (45, 9.04), (50, 9.00)]},
    "din_12.75": {"name": N_("DIN 19267 pH 12.75"), "nominal": 12.75, "table": [
        (5, 13.63), (10, 13.37), (15, 13.16), (20, 12.96), (25, 12.75), (30, 12.61), (35, 12.45),
        (40, 12.29), (45, 12.09), (50, 11.98)]},
}

#: Standard sets of buffers that can be loaded as favourites. Each is
#: ``{"id": id of the set, "name": English name, "keys": keys of BUFFERS}``.
BUFFER_SETS = [
    {"id": "jis3", "name": N_("JIS / NIST, 3 points (4.01, 6.86, 9.18)"),
     "keys": ["jis_4.01", "jis_6.86", "jis_9.18"]},
    {"id": "jis_all", "name": N_("JIS / NIST, all 6 (1.68–12.45)"),
     "keys": ["jis_1.68", "jis_4.01", "jis_6.86", "jis_9.18", "jis_10.01", "jis_12.45"]},
    {"id": "us3", "name": N_("US, 3 points (4.01, 7.00, 10.01)"),
     "keys": ["jis_4.01", "us_7.00", "jis_10.01"]},
    {"id": "din19267", "name": N_("DIN 19267 (1.09, 4.65, 6.79, 9.23, 12.75)"),
     "keys": ["din_1.09", "din_4.65", "din_6.79", "din_9.23", "din_12.75"]},
]


def buffer_info(fav):
    """Return the description of the buffer of a favourite.

    Args:
        fav: A favourite: ``{"key": key of BUFFERS}`` for a buffer with a table, or
            ``{"nominal": pH, "name": name}`` for a buffer with any pH.

    Returns:
        The dictionary ``{"key", "name", "nominal", "table"}``. For a buffer with any pH (no key, or a key that is
        not in :data:`BUFFERS`), ``key`` and ``table`` are None.
    """
    if fav.get("key") in BUFFERS:
        b = BUFFERS[fav["key"]]
        return {"key": fav["key"], "name": b["name"], "nominal": b["nominal"], "table": b["table"]}
    return {"key": None, "name": fav.get("name") or "", "nominal": float(fav["nominal"]), "table": None}


def buffer_ph(info, t_c):
    """Return the pH of a buffer at a temperature.

    The table of the buffer is interpolated linearly. Outside the table, the value at the nearest end of the table
    is returned.

    Args:
        info: The buffer, from :func:`buffer_info`.
        t_c: Temperature [°C]; None or NaN when there is none.

    Returns:
        A tuple ``(pH, in_range)``, where ``in_range`` tells whether the temperature is inside the table. A buffer
        without a table gives ``(nominal pH, True)``. A buffer with a table gives ``(nominal pH, False)`` when
        there is no temperature.
    """
    table = info.get("table")
    if not table or t_c is None or t_c != t_c:
        return info["nominal"], table is None
    if t_c <= table[0][0]:
        return table[0][1], t_c >= table[0][0] - 1e-9
    if t_c >= table[-1][0]:
        return table[-1][1], t_c <= table[-1][0] + 1e-9
    for (t0, p0), (t1, p1) in zip(table, table[1:]):
        if t0 <= t_c <= t1:
            return p0 + (p1 - p0) * (t_c - t0) / (t1 - t0), True
    return info["nominal"], False


# ---------------------------------------------------------------- Calculation
#
# Electrode model (τ = T − 25 °C):
#     E = c0 + c1·τ − (c2 + c3·τ)·(pH − 7)
#     c0 = e0   : voltage at 25 °C and pH 7 [mV]
#     c1 = e0_t : temperature coefficient of the voltage at pH 7 [mV/K] (0 for an ideal electrode)
#     c2 = k25  : slope at 25 °C [mV/pH]
#     c3 = k_t  : temperature coefficient of the slope [mV/pH/K] (k25 / 298.15 for an ideal electrode)
# A standard calibration takes c1 = 0 and c3 = k25 / 298.15 (as in the Nernst equation, isopotential point at
# pH 7) and finds c0 and c2. A temperature calibration (buffers are also measured at other temperatures) finds c1
# too and, when there is enough data, c3.

#: The theoretical calibration, which is used before any calibration. It has E0 = 0 mV and the theoretical slope.
THEORY = {"id": "theory", "time": None, "e0": 0.0, "k25": K25_THEORY, "points": [], "t_fallback": 25.0,
          "mode": "standard"}

#: Temperature span needed for a temperature calibration [°C].
MIN_T_SPAN = 5.0

#: pH span needed to fit the slope.
MIN_PH_SPAN = 1.0

#: Number of points needed for a temperature calibration (it fits the three values c0, c1 and k25).
MIN_N_TEMP = 4

#: In a temperature calibration, how many times larger the error of the slope may become than in a standard
#: calibration with the same points.
MAX_INFLATION = 4.0

#: Range in which the measured temperature coefficient of the slope is used, as a ratio to the theoretical value.
KT_RANGE = (0.8, 1.2)

# The range of calibrations that the recording process accepts (the same as in core._set_cal; the window also
# checks it before it sends a calibration).

#: Range of the slope k25 that the recording process accepts [mV/pH]; the limits themselves are refused.
K25_LIMITS = (20.0, 90.0)

#: Range of the temperature coefficient of the slope (k_t) that the recording process accepts [mV/pH/K]; the limits
#: themselves are refused.
KT_LIMITS = (0.0, 1.0)


def coeffs(cal):
    """Return the four coefficients of the electrode model of a calibration.

    The model is E = c0 + c1·τ − (c2 + c3·τ)·(pH − 7), with τ = T − 25 °C.

    Args:
        cal: A calibration with ``"e0"`` and ``"k25"``, and optionally ``"e0_t"`` and ``"k_t"``.

    Returns:
        The tuple ``(c0, c1, c2, c3)``, which is e0 [mV], e0_t [mV/K], k25 [mV/pH] and k_t [mV/pH/K]. A missing
        ``e0_t`` is 0, and a missing ``k_t`` is the Nernst value k25 / 298.15.
    """
    k25 = float(cal["k25"])
    return (float(cal["e0"]), float(cal.get("e0_t", 0.0) or 0.0), k25,
            float(cal["k_t"]) if cal.get("k_t") is not None else k25 / 298.15)


def slope_at(k25, t_c):
    """Return the Nernst slope at a temperature, k25 × (T + 273.15) / 298.15.

    Args:
        k25: Slope at 25 °C [mV/pH].
        t_c: Temperature [°C].

    Returns:
        The slope at ``t_c`` [mV/pH].
    """
    return k25 * (t_c + 273.15) / 298.15


def ph_pair(e_mv, t_c, cal):
    """Compute the pH from the electrode voltage, without and with temperature compensation.

    With τ = T − 25 °C and the coefficients of :func:`coeffs`::

        pH without temperature compensation = 7 − (E − c0) / c2                     electrode taken at 25 °C (τ = 0)
        pH with temperature compensation    = 7 − (E − c0 − c1·τ) / (c2 + c3·τ)

    Args:
        e_mv: Electrode voltage [mV].
        t_c: Temperature [°C]. When it is NaN (no temperature), the compensated pH is computed at the temperature
            ``cal["t_fallback"]`` (25 °C if the calibration has none).
        cal: The calibration.

    Returns:
        The tuple ``(pH without compensation, pH with compensation)``. Both are NaN when the voltage is NaN.
    """
    if e_mv != e_mv:
        return math.nan, math.nan
    c0, c1, c2, c3 = coeffs(cal)
    t_use = t_c if t_c == t_c else float(cal.get("t_fallback", 25.0))
    tau = t_use - 25.0
    return ISO_PH - (e_mv - c0) / c2, ISO_PH - (e_mv - c0 - c1 * tau) / (c2 + c3 * tau)


def ph_arrays(e, t, cal):
    """Compute the pH of arrays of values: the array version of :func:`ph_pair`.

    It is used when the viewer reads files without the two pH columns (legacy data files and logs of the raw
    firmware output).

    Args:
        e: Electrode voltages [mV].
        t: Temperatures [°C]. Where one is NaN, ``cal["t_fallback"]`` (25 °C if the calibration has none) is used.
        cal: The calibration.

    Returns:
        The tuple ``(pH without compensation, pH with compensation)`` of numpy arrays.
    """
    import numpy as np
    c0, c1, c2, c3 = coeffs(cal)
    e = np.asarray(e, dtype=float)
    t = np.asarray(t, dtype=float)
    tau = np.where(np.isnan(t), float(cal.get("t_fallback", 25.0)), t) - 25.0
    return ISO_PH - (e - c0) / c2, ISO_PH - (e - c0 - c1 * tau) / (c2 + c3 * tau)


def _lstsq(rows, ys):
    """Solve a linear least-squares problem.

    Args:
        rows: The design matrix, one row for each point.
        ys: The value of each point.

    Returns:
        A tuple ``(solution, condition)`` of the coefficients as a list of floats, and the condition number of the
        design matrix (infinite when there are fewer points than coefficients).
    """
    import numpy as np
    a = np.asarray(rows, dtype=float)
    y = np.asarray(ys, dtype=float)
    sol, *_ = np.linalg.lstsq(a, y, rcond=None)
    cond = np.linalg.cond(a) if a.shape[0] >= a.shape[1] else math.inf
    return [float(v) for v in sol], float(cond)


def _slope_inflation(rows3):
    """Return how many times larger the error of the slope is in a temperature calibration than in a standard one.

    The slope from a temperature calibration (which fits c0, c1 and k25) is compared with the slope from a
    standard calibration with the same points. When temperature and pH change together in all the points, the
    temperature coefficient of the voltage at pH 7 cannot be told from the slope, and this value becomes large.

    With the design matrix A (the rows) and x its third column (the one of the slope), the variance of the fitted
    slope is σ² × D in the temperature calibration, where D is the third diagonal element of the inverse of
    ``A.T @ A``, and σ² ÷ Sxx in the standard calibration, where Sxx = Σ(x − mean(x))². The value returned is
    sqrt(D × Sxx), the ratio of the two standard errors.

    Args:
        rows3: The rows ``[1, T - 25, -(pH - 7) * (T + 273.15) / 298.15]`` of the points.

    Returns:
        The ratio of the standard errors, or infinity when it cannot be computed (the points do not determine the
        three values).
    """
    import numpy as np
    a = np.asarray(rows3, dtype=float)
    x = a[:, 2]
    sxx = float(((x - x.mean()) ** 2).sum())
    try:
        inv = np.linalg.inv(a.T @ a)
    except np.linalg.LinAlgError:
        return math.inf
    v = float(inv[2, 2]) * sxx
    return math.sqrt(v) if v > 0 and math.isfinite(v) else math.inf


def _buffer_groups(pts):
    """Group the points of the same buffer.

    The points are sorted by nominal pH (by pH, where a point has no nominal pH). A point belongs to the current
    group when its value is within 0.5 of the first point of that group.

    Args:
        pts: The points, each with ``"ph"`` and ``"T"`` and optionally ``"nominal"``.

    Returns:
        A list ``[{"ph": mean pH, "t_span": temperature span [°C], "n": number of points}, ...]``, one item for
        each group.
    """
    groups = []
    for p in sorted(pts, key=lambda p: float(p.get("nominal", p["ph"]))):
        g = float(p.get("nominal", p["ph"]))
        if groups and g - groups[-1]["g0"] <= 0.5:
            groups[-1]["pts"].append(p)
        else:
            groups.append({"g0": g, "pts": [p]})
    out = []
    for g in groups:
        ts = [p["T"] for p in g["pts"]]
        out.append({"ph": sum(p["ph"] for p in g["pts"]) / len(g["pts"]), "t_span": max(ts) - min(ts),
                    "n": len(g["pts"])})
    return out


def kt_identifiable(pts):
    """Tell whether the points can give the temperature coefficient of the slope.

    This needs two buffers that differ by 1 pH or more, each measured at different temperatures (over
    :data:`MIN_T_SPAN` or more). With only one buffer measured at different temperatures, the temperature
    coefficient of the voltage at pH 7 cannot be told from the temperature coefficient of the slope.

    Args:
        pts: The points, each with ``"ph"`` and ``"T"`` and optionally ``"nominal"``.

    Returns:
        True when the points are sufficient.
    """
    wide = [g for g in _buffer_groups(pts) if g["t_span"] >= MIN_T_SPAN]
    return len(wide) >= 2 and max(g["ph"] for g in wide) - min(g["ph"] for g in wide) >= MIN_PH_SPAN


def fit(points, mode="standard", prior_k25=None):
    """Compute a calibration from the measured points.

    The electrode model is E = c0 + c1·τ − (k25 + kT·τ)·(pH − 7) with τ = T − 25 °C (see the module docstring).
    Points whose voltage is NaN are left out, and a point without a temperature (NaN) is taken at 25 °C.

    **Standard calibration** (c1 = 0, kT = k25 / 298.15). With x = −(pH − 7) × (T + 273.15) / 298.15, the line
    E = c0 + k25·x is fitted by least squares. The slope is not fitted with one point, or when the buffers span
    less than :data:`MIN_PH_SPAN`; then k25 is ``prior_k25`` (the theoretical slope when it is None) and only c0
    is fitted, c0 = mean(E) − k25 × mean(x).

    **Temperature calibration** (``mode="temperature"``). It needs temperatures that span :data:`MIN_T_SPAN` or
    more; otherwise a standard calibration is made.

    * One buffer only (pH span below :data:`MIN_PH_SPAN`): k25 is ``prior_k25`` (or theory), and c0 and c1 are
      fitted to E + k25 × (T + 273.15) / 298.15 × (pH − 7) = c0 + c1·τ.
    * Two or more buffers: c0, c1 and k25 are fitted to E = c0 + c1·τ + k25·x. This needs :data:`MIN_N_TEMP` or
      more points, and an error of the slope that is not more than :data:`MAX_INFLATION` times that of a standard
      calibration with the same points; otherwise a standard calibration is made. (When temperature and pH change
      together in all the points, c1 cannot be told from the slope.)
    * With 5 or more points that can give kT (see :func:`kt_identifiable`), all four values are fitted to
      E = c0 + c1·τ − k25·(pH − 7) − kT·τ·(pH − 7). This result is used only when the fit is well conditioned
      (condition number below 2000), k25 > 0, and the ratio of kT to the theoretical value k25 / 298.15 is within
      :data:`KT_RANGE`. Otherwise the three-value fit with the theoretical kT is kept.

    Args:
        points: The points, ``[{"ph": buffer pH at the measured temperature, "E": voltage [mV],
            "T": temperature [°C]}, ...]``.
        mode: ``"standard"`` or ``"temperature"`` (temperature calibration).
        prior_k25: Slope [mV/pH] to use when the slope cannot be fitted (one point, or one pH). With None the
            theoretical slope is used.

    Returns:
        None when there is no point. Otherwise a dictionary with these items.

        * ``"e0"`` [mV], ``"e0_t"`` [mV/K], ``"k25"`` [mV/pH], ``"k_t"`` [mV/pH/K]: the coefficients c0, c1, k25
          and kT.
        * ``"mode"``: the method that was used, ``"standard"`` or ``"temperature"``.
        * ``"slope_pct"``: k25 as a percentage of the theoretical slope.
        * ``"kt_pct"``: kT as a percentage of k25 / 298.15.
        * ``"iso_ph"``: the isopotential pH, 7 + c1 / kT.
        * ``"n"``: number of points used.
        * ``"one_point"``: True when the slope was not fitted.
        * ``"residuals"``: for each point, the compensated pH it reads with this calibration − its buffer pH.
        * ``"max_res"``: the largest absolute residual [pH].
        * ``"notes"``: a list of messages ``{"key": English text, "args": {...}}`` about what was done; the
          window translates them.
        * ``"t_range"``, ``"ph_range"``: ``(lowest, highest)`` temperature [°C] and buffer pH of the points.
        * ``"t_span"``: the temperature span of the points [°C].
    """
    pts = [dict(p, T=p["T"] if p["T"] == p["T"] else 25.0) for p in points if p["E"] == p["E"]]
    n = len(pts)
    if n == 0:
        return None
    k_prior = float(prior_k25) if prior_k25 else K25_THEORY
    phs = [p["ph"] for p in pts]
    ts = [p["T"] for p in pts]
    ph_span = max(phs) - min(phs)
    t_span = max(ts) - min(ts)
    notes = []
    used = "standard"
    c1 = 0.0
    c3 = None
    if mode == "temperature" and t_span < MIN_T_SPAN:
        notes.append({"key": N_("The temperature range is only {span} °C, so a standard calibration was made (a "
                                "temperature calibration needs {need} °C or more)"),
                      "args": {"span": f"{t_span:.1f}", "need": f"{MIN_T_SPAN:g}"}})
    if mode == "temperature" and t_span >= MIN_T_SPAN:
        used = "temperature"
        if ph_span < MIN_PH_SPAN:
            # One buffer measured at different temperatures: the slope is that of the previous calibration (or
            # theory), and c0 and c1 are fitted
            k25 = k_prior
            rows = [[1.0, p["T"] - 25.0] for p in pts]
            ys = [p["E"] + k25 * (p["T"] + 273.15) / 298.15 * (p["ph"] - ISO_PH) for p in pts]
            (c0, c1), _ = _lstsq(rows, ys)
            notes.append({"key": N_("Only one buffer, so the slope of the last calibration (or "
                                    "theory) was used, and the voltage at pH 7 and its temperature coefficient "
                                    "were fitted"), "args": {}})
            one_point = True
        else:
            rows3 = [[1.0, p["T"] - 25.0, -(p["ph"] - ISO_PH) * (p["T"] + 273.15) / 298.15] for p in pts]
            infl = _slope_inflation(rows3) if n >= MIN_N_TEMP else math.inf
            if n < MIN_N_TEMP or infl > MAX_INFLATION:
                # Too few points, or temperature and pH change together in all of them: a temperature calibration
                # would not determine the slope
                used = "standard"
                notes.append({"key": N_("Temperature calibration needs {need} or more points in which "
                                        "temperature and pH change separately (for example, 2–3 buffers at 25 °C "
                                        "and one buffer at other temperatures). The standard calibration was used"),
                              "args": {"need": MIN_N_TEMP}})
            else:
                (c0, c1, k25), _ = _lstsq(rows3, [p["E"] for p in pts])
                one_point = False
                if n >= 5 and kt_identifiable(pts):
                    rows4 = [[1.0, p["T"] - 25.0, -(p["ph"] - ISO_PH), -(p["T"] - 25.0) * (p["ph"] - ISO_PH)]
                             for p in pts]
                    (d0, d1, d2, d3), cond = _lstsq(rows4, [p["E"] for p in pts])
                    ratio = d3 / (d2 / 298.15) if d2 > 0 else math.nan
                    if cond < 2000 and d2 > 0 and KT_RANGE[0] <= ratio <= KT_RANGE[1]:
                        c0, c1, k25, c3 = d0, d1, d2, d3
                        notes.append({"key": N_("The slope's temperature coefficient was fitted too"), "args": {}})
                    else:
                        notes.append({"key": N_("The measured temperature coefficient of the slope ({pct} % of "
                                "theory) is too far from theory, so the theoretical value was used"),
                                      "args": {"pct": f"{ratio * 100:.0f}" if ratio == ratio else "?"}})
                elif c3 is None:
                    notes.append({"key": N_("The slope's temperature coefficient is the theoretical "
                                            "one (Nernst)"), "args": {}})
    if used == "standard":
        xs = [-(p["ph"] - ISO_PH) * (p["T"] + 273.15) / 298.15 for p in pts]
        es = [p["E"] for p in pts]
        mx, me = sum(xs) / n, sum(es) / n
        sxx = sum((x - mx) ** 2 for x in xs)
        one_point = n == 1 or ph_span < MIN_PH_SPAN or sxx < 1e-6
        if one_point:
            k25 = k_prior
            if n > 1 and ph_span >= 0.05:
                notes.append({"key": N_("The buffers differ by only {span} pH, so the slope is not fitted (a "
                                        "difference of {need} or more is needed)"),
                              "args": {"span": f"{ph_span:.2f}", "need": f"{MIN_PH_SPAN:g}"}})
            if prior_k25:
                notes.append({"key": N_("1-point calibration: the slope of the last calibration is "
                                        "kept; only the voltage at pH 7 is adjusted"), "args": {}})
            else:
                notes.append({"key": N_("1-point calibration: the slope stays at theory (100 %); "
                                        "only the voltage at pH 7 is adjusted"), "args": {}})
        else:
            k25 = sum((x - mx) * (e - me) for x, e in zip(xs, es)) / sxx
        c0 = me - k25 * mx
    k_t = c3 if c3 is not None else k25 / 298.15
    cal = {"e0": c0, "e0_t": c1, "k25": k25, "k_t": k_t, "t_fallback": 25.0}
    res = [ph_pair(p["E"], p["T"], cal)[1] - p["ph"] for p in pts]
    iso = ISO_PH + c1 / k_t if k_t > 0 and abs(c1) > 1e-12 else ISO_PH
    return {"e0": c0, "e0_t": c1, "k25": k25, "k_t": k_t, "mode": used,
            "slope_pct": k25 / K25_THEORY * 100.0, "kt_pct": k_t / (k25 / 298.15) * 100.0, "iso_ph": iso,
            "n": n, "one_point": one_point, "residuals": res, "max_res": max(abs(r) for r in res),
            "notes": notes, "t_range": (min(ts), max(ts)), "ph_range": (min(phs), max(phs)),
            "t_span": t_span}


# ---------------------------------------------------------------- History file (only the recording process writes it)

def _num(v):
    """Return True if ``v`` is a finite number (an ``int`` or a ``float``, but not a ``bool``)."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def clean_cal(c):
    """Check one saved calibration.

    A calibration is usable when it is a dictionary with numbers for ``e0`` and ``k25`` and with ``k25`` > 0. Of
    the items ``e0_t``, ``k_t``, ``t_fallback``, ``time`` and ``applied``, those that are not numbers are removed.
    Only the points with complete numbers are kept: a point needs a number for ``E`` and for ``ph`` or
    ``nominal``. A missing ``ph`` or ``nominal`` is taken from the other. A ``T`` that is not a number becomes
    NaN, and a ``T_used`` that is not a number becomes ``T``, or 25 °C when there is no ``T`` either.

    Args:
        c: The calibration as read from the file.

    Returns:
        A cleaned copy of the calibration, or None when it is not usable.
    """
    if not isinstance(c, dict) or not (_num(c.get("e0")) and _num(c.get("k25")) and c["k25"] > 0):
        return None
    c = dict(c)
    for k in ("e0_t", "k_t", "t_fallback", "time", "applied"):
        if k in c and c[k] is not None and not _num(c[k]):
            del c[k]
    pts = []
    for p in c.get("points") if isinstance(c.get("points"), list) else []:
        if isinstance(p, dict) and _num(p.get("E")) and (_num(p.get("ph")) or _num(p.get("nominal"))):
            p = dict(p)
            p.setdefault("ph", p.get("nominal"))
            p.setdefault("nominal", p["ph"])
            for k in ("T", "T_used"):
                if not _num(p.get(k)):
                    p[k] = math.nan if k == "T" else (p["T"] if _num(p.get("T")) else 25.0)
            pts.append(p)
    c["points"] = pts
    return c


def load_store(path):
    """Read the calibration history file.

    Parts whose form is wrong (for example after the file was edited by hand) are skipped; they do not make the
    program fail. Each calibration is checked with :func:`clean_cal`, and a calibration of the history also needs
    a number for ``time``.

    Args:
        path: Path of the file (``calibration.json``).

    Returns:
        The dictionary ``{"active": calibration in use or None, "history": [calibration, ...]}``. When the file
        cannot be read, ``active`` is None and ``history`` is empty. When the calibration in use is the theoretical
        one, ``active`` is a copy of :data:`THEORY` with the saved ``t_fallback``.
    """
    try:
        with open(path, encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        return {"active": None, "history": []}
    if not isinstance(s, dict):
        return {"active": None, "history": []}
    raw = s.get("history") if isinstance(s.get("history"), list) else []
    hist = [c for c in (clean_cal(h) for h in raw) if c is not None and _num(c.get("time"))]
    active = s.get("active")
    if isinstance(active, dict) and active.get("id") == "theory":
        active = dict(THEORY, t_fallback=active["t_fallback"] if _num(active.get("t_fallback")) else 25.0)
    else:
        active = clean_cal(active)
    return {"active": active, "history": hist}


def save_store(path, store):
    """Write the calibration history file.

    The data is written to ``<path>.tmp`` first, and that file then replaces the old one, so that a failure while
    writing does not damage the existing file.

    Args:
        path: Path of the file (``calibration.json``).
        store: The dictionary ``{"active", "history"}`` to save, as JSON in UTF-8.
    """
    tmp = str(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(store, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def active_cal(store):
    """Return the calibration in use.

    Args:
        store: The dictionary from :func:`load_store`.

    Returns:
        ``store["active"]`` when it has numbers for ``e0`` and ``k25`` and ``k25`` > 0. Otherwise a copy of
        :data:`THEORY`.
    """
    a = store.get("active")
    if isinstance(a, dict) and all(_num(a.get(k)) for k in ("e0", "k25")) and a["k25"] > 0:
        return a
    return dict(THEORY)


def new_cal_id(epoch=None):
    """Return the id of a new calibration: its local date and time as ``YYYYMMDD_HHMMSS``.

    Args:
        epoch: Time of the calibration (epoch [s]). With None the current time is used.

    Returns:
        The id as a string.
    """
    return time.strftime("%Y%m%d_%H%M%S", time.localtime(epoch or time.time()))


def describe(cal):
    """Return a one-line description of a calibration for the notes of the CSV file.

    The line is in English whatever the display language, for example ``calibration id=20261220_140012
    mode=standard e0=+3.999 e0_t=+0.0000 k25=57.681 k_t=0.19346 slope=97.50% points=3 t_fallback=25``.

    Args:
        cal: The calibration.

    Returns:
        The description as one line of text.
    """
    if cal.get("id") == "theory":
        return f"calibration theory e0=0 k25={K25_THEORY} t_fallback={cal.get('t_fallback', 25.0):g}"
    c0, c1, c2, c3 = coeffs(cal)
    return (f"calibration id={cal.get('id')} mode={cal.get('mode', 'standard')} e0={c0:+.3f} e0_t={c1:+.4f} "
            f"k25={c2:.3f} k_t={c3:.5f} slope={c2 / K25_THEORY * 100:.2f}% points={len(cal.get('points', []))} "
            f"t_fallback={cal.get('t_fallback', 25.0):g}")
