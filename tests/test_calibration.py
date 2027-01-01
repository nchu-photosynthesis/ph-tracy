# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Tests of the buffer tables, the calibration fit and the pH calculation (``phlog.calibration``).

Model electrodes with a known voltage at pH 7, slope and temperature
coefficients give the voltages of the calibration points. The fit must find
those values again, and must fall back safely when the points cannot determine
a parameter. Reading a ``calibration.json`` with bad entries is tested too.
"""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phlog.calibration import (BUFFER_SETS, BUFFERS, K25_THEORY, THEORY, active_cal, buffer_info,  # noqa: E402
                               buffer_ph, fit, load_store, ph_arrays, ph_pair)


def electrode(ph, t, e0=4.0, slope=0.975):
    """Return the voltage [mV] of a model electrode that follows the Nernst equation, at ``ph`` and ``t`` [°C]."""
    return e0 - K25_THEORY * slope * (t + 273.15) / 298.15 * (ph - 7.0)


def test_tables_sane():
    """The buffer tables are in order of temperature and agree with the nominal pH; the sets use known keys."""
    for key, b in BUFFERS.items():
        temps = [t for t, _ in b["table"]]
        assert temps == sorted(temps), key
        ph25 = dict(b["table"]).get(25)
        assert ph25 is not None and abs(ph25 - b["nominal"]) < 0.006, (key, ph25)
    for s in BUFFER_SETS:
        assert all(k in BUFFERS for k in s["keys"])


def test_buffer_ph_interpolation():
    """``buffer_ph`` interpolates in the table, reports a temperature outside it, and keeps a custom buffer constant."""
    info = buffer_info({"key": "jis_9.18"})
    assert buffer_ph(info, 25.0) == (9.180, True)
    ph, ok = buffer_ph(info, 22.5)
    assert ok and abs(ph - (9.225 + 9.180) / 2) < 1e-12
    ph, ok = buffer_ph(info, 70.0)
    assert not ok and ph == 8.962
    custom = buffer_info({"nominal": 5.5, "name": "x"})
    assert buffer_ph(custom, 40.0) == (5.5, True)


def test_fit_recovers_electrode():
    """A three-point fit finds the voltage at pH 7 and the slope; ``ph_pair`` then gives the right pH."""
    pts = []
    for key, t in (("jis_4.01", 20.0), ("jis_6.86", 25.0), ("jis_9.18", 30.0)):
        ph, _ = buffer_ph(buffer_info({"key": key}), t)
        pts.append({"ph": ph, "E": electrode(ph, t), "T": t})
    r = fit(pts)
    assert abs(r["e0"] - 4.0) < 1e-9 and abs(r["slope_pct"] - 97.5) < 1e-9 and r["max_res"] < 1e-9
    cal = {"e0": r["e0"], "k25": r["k25"], "t_fallback": 25.0}
    ntc, tc = ph_pair(electrode(5.0, 35.0), 35.0, cal)
    assert abs(tc - 5.0) < 1e-9
    # Without temperature compensation the slope at 25 °C is used as it is: at 35 °C, (pH - 7) appears
    # (308.15 / 298.15) times as large
    assert abs((ntc - 7.0) - (5.0 - 7.0) * 308.15 / 298.15) < 1e-9


def test_one_point():
    """A one-point calibration fits only the voltage at pH 7 and keeps the theoretical slope; no points give None."""
    r = fit([{"ph": 6.865, "E": electrode(6.865, 25.0), "T": 25.0}])
    assert r["one_point"] and r["k25"] == K25_THEORY
    cal = {"e0": r["e0"], "k25": r["k25"]}
    assert abs(ph_pair(electrode(6.865, 25.0), 25.0, cal)[1] - 6.865) < 1e-12
    assert fit([]) is None


def test_theory_and_nan():
    """With the theoretical calibration, a missing temperature still gives a pH and a missing voltage gives NaN."""
    ntc, tc = ph_pair(0.0, float("nan"), THEORY)
    assert ntc == 7.0 and tc == 7.0
    assert all(math.isnan(v) for v in ph_pair(float("nan"), 25.0, THEORY))
    a, b = ph_arrays([59.16, 0.0], [25.0, float("nan")], THEORY)
    assert abs(a[0] - 6.0) < 1e-12 and abs(b[0] - 6.0) < 1e-12 and b[1] == 7.0


def electrode_t(ph, t, e0=3.0, slope=0.98, e0_t=0.10, kt_ratio=1.0):
    """Return the voltage [mV] of a model electrode whose voltage at pH 7 also moves with temperature.

    ``kt_ratio`` is the temperature coefficient of the slope, as a ratio to its theoretical value.
    """
    k25 = K25_THEORY * slope
    return e0 + e0_t * (t - 25.0) - (k25 + kt_ratio * k25 / 298.15 * (t - 25.0)) * (ph - 7.0)


def plan_points(plan, offsets=None, **kw):
    """Return the calibration points for ``plan``, a list of ``(buffer key, temperature [°C])``.

    The voltages come from :func:`electrode_t` (``kw`` is passed to it); ``offsets`` adds an error [mV] to each point.
    """
    pts = []
    for i, (key, t) in enumerate(plan):
        info = buffer_info({"key": key})
        ph, _ = buffer_ph(info, t)
        pts.append({"ph": ph, "nominal": info["nominal"], "T": t,
                    "E": electrode_t(ph, t, **kw) + (offsets[i] if offsets else 0.0)})
    return pts


def worst_error(r, **kw):
    """Return the largest pH error of the fit result ``r`` at four test points (pH 4 to 10, 15 and 35 °C)."""
    cal = dict(r, t_fallback=25.0)
    return max(abs(ph_pair(electrode_t(ph, t, **kw), t, cal)[1] - ph)
               for ph, t in ((4.0, 35.0), (10.0, 15.0), (7.0, 35.0), (4.0, 15.0)))


def test_temperature_fit_keeps_nernst_when_slope_coefficient_is_not_measurable():
    """Changing the temperature of only one buffer cannot measure the temperature coefficient of the slope.

    Small measurement errors must not throw the result far off.
    """
    plan = [("jis_4.01", 25), ("jis_6.86", 25), ("jis_9.18", 25), ("jis_6.86", 20), ("jis_6.86", 30)]
    r = fit(plan_points(plan, (0.10, -0.10, 0.05, 0.10, -0.05)), "temperature")
    assert r["mode"] == "temperature" and abs(r["kt_pct"] - 100.0) < 1e-9
    assert abs(r["e0_t"] - 0.10) < 0.03 and worst_error(r) < 0.01, worst_error(r)


def test_temperature_fit_measures_slope_coefficient_with_two_buffers():
    """Two buffers measured at several temperatures give the temperature coefficient of the slope."""
    plan = [(k, t) for k in ("jis_4.01", "jis_9.18") for t in (15, 25, 35)] + [("jis_6.86", 25)]
    r = fit(plan_points(plan, kt_ratio=1.10), "temperature")
    assert abs(r["kt_pct"] - 110.0) < 0.5 and worst_error(r, kt_ratio=1.10) < 1e-3
    # A measured value that is too far from theory is not used
    r = fit(plan_points(plan, kt_ratio=1.60), "temperature")
    assert abs(r["kt_pct"] - 100.0) < 1e-9
    assert any("too far from theory" in n["key"] for n in r["notes"])


def test_temperature_fit_falls_back_when_points_cannot_separate_ph_and_temperature():
    """When pH and temperature change together in the points, a standard calibration is used, with a note."""
    for plan in ([("jis_4.01", 20), ("jis_6.86", 26)],
                 [("jis_4.01", 20), ("jis_6.86", 25), ("jis_9.18", 30)]):
        r = fit(plan_points(plan, e0_t=0.0), "temperature")
        assert r["mode"] == "standard" and abs(r["slope_pct"] - 98.0) < 1e-6 and abs(r["e0"] - 3.0) < 1e-6, r
        assert r["e0_t"] == 0.0 and any("standard calibration was used" in n["key"] for n in r["notes"])


def test_close_buffers_do_not_give_a_slope():
    """Two buffers less than 1 pH apart (6.86 and 7.00) are not used to find the slope."""
    pts = plan_points([("jis_6.86", 25), ("us_7.00", 25)], (0.2, -0.2), e0_t=0.0)
    r = fit(pts)
    assert r["one_point"] and r["k25"] == K25_THEORY and abs(r["e0"] - 3.0) < 0.3
    assert fit(pts, prior_k25=57.0)["k25"] == 57.0
    assert not fit(plan_points([("jis_4.01", 25), ("jis_6.86", 25)], e0_t=0.0))["one_point"]


def test_store_file_with_bad_entries(tmp_path=None):
    """A ``calibration.json`` edited by hand into the wrong shape does not crash; only the usable entries are kept."""
    import json
    import tempfile
    path = Path(tmp_path or tempfile.mkdtemp()) / "calibration.json"
    good = {"id": "a", "time": 1.8e9, "e0": 3.0, "k25": 58.0,
            "points": [{"ph": 4.008, "nominal": 4.01, "E": 176.0, "T": None}, {"ph": 6.865, "E": "x"}, "junk"]}
    path.write_text(json.dumps({"active": [1, 2], "history": [good, {"id": "b", "time": 1.8e9}, 5, {"e0": 1.0, "k25": -3}]}),
                    encoding="utf-8")
    s = load_store(path)
    assert s["active"] is None and active_cal(s)["id"] == "theory"
    assert [h["id"] for h in s["history"]] == ["a"]
    pts = s["history"][0]["points"]
    assert len(pts) == 1 and pts[0]["T_used"] == 25.0 and pts[0]["T"] != pts[0]["T"]
    path.write_text(json.dumps({"active": good}), encoding="utf-8")     # "active" is read even without "history"
    s = load_store(path)
    assert s["history"] == [] and active_cal(s)["k25"] == 58.0
    path.write_text("{not json", encoding="utf-8")
    assert load_store(path) == {"active": None, "history": []}


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
