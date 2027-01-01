# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Tests of buffer health and the calibration check (``phlog.calcheck``).

They cover the detection of degraded and unusual buffers, and the judgement of
whether a calibration is needed. They are checked with calibration histories
that imitate an electrode and its buffers.
"""

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phlog.calcheck import (DAY, bottle_times, buffer_id, buffer_report, buffer_series, buffer_suspect,  # noqa: E402
                            calibration_needs, ref_slope, session_check, slope_suspects)
from phlog.calibration import K25_THEORY, buffer_info, buffer_ph, fit  # noqa: E402

T0 = 1.8e9


def electrode_e(ph, t, e0=3.0, slope=0.98, e0_t=0.0):
    """Return the voltage [mV] of a model electrode at ``ph`` and temperature ``t`` [°C].

    ``e0`` is the voltage at pH 7 at 25 °C [mV], ``slope`` the slope as a fraction of theory, and
    ``e0_t`` the temperature coefficient of the voltage at pH 7 [mV/K].
    """
    k = K25_THEORY * slope * (t + 273.15) / 298.15
    return e0 + e0_t * (t - 25.0) - k * (ph - 7.0)


def make_history(days=30, keys=("jis_4.01", "jis_6.86", "jis_9.18"), bias=None, noise=0.001, seed=1,
                 e0_rate=0.0, outlier_day=None, new_on=None, slope_loss=0.0):
    """Return a history of calibrations made every day with three points.

    ``bias(day, key)`` gives the deviation of the true pH of a buffer (its degradation).
    """
    rng = random.Random(seed)
    hist = []
    for d in range(days):
        t_cal = T0 + d * DAY
        pts = []
        for key in keys:
            temp = 25.0 + rng.uniform(-1, 1)
            ph_table, _ = buffer_ph(buffer_info({"key": key}), temp)
            true_ph = ph_table + (bias(d, key) if bias else 0.0)
            if outlier_day is not None and d == outlier_day and key == "jis_6.86":
                true_ph += 0.08  # a buffer that was contaminated on one occasion only
            e = electrode_e(true_ph, temp, e0=3.0 + e0_rate * d) + rng.gauss(0, noise * 59)
            if slope_loss:  # the electrode slope becomes smaller day by day (ageing of the electrode)
                e = 3.0 + e0_rate * d + (e - 3.0 - e0_rate * d) * (1.0 - slope_loss * d / days)
            pts.append({"key": key, "nominal": buffer_info({"key": key})["nominal"], "ph": ph_table,
                        "E": e, "T": temp, "T_used": temp,
                        "bottle": "new" if new_on and new_on(d, key) else "same"})
        r = fit(pts)
        hist.append({"id": f"c{d}", "time": t_cal, "e0": r["e0"], "k25": r["k25"], "points": pts, "mode": "standard"})
    return hist


def test_drifting_reference_buffer_is_named():
    """When a reference buffer (4.01 or 6.86) drifts, the drifting buffer is named instead of blaming 9.18."""
    now = T0 + 30 * DAY
    for bad, other in (("jis_6.86", "jis_4.01"), ("jis_4.01", "jis_6.86")):
        hist = make_history(days=30, noise=0.0005, bias=lambda d, k, b=bad: 0.002 * max(0, d - 10) if k == b else 0.0)
        assert slope_suspects(hist) == {bad}
        rep = buffer_report(hist, now)
        assert rep[bad]["status"] == "ok" and rep[bad]["health"] < 30 and rep[bad]["ref_suspect"], rep[bad]
        assert 0.03 < rep[bad]["degradation"] < 0.06
        assert rep["jis_9.18"]["health"] > 90, rep["jis_9.18"]["health"]
        assert other not in rep                      # the remaining buffer is not judged: nothing to compare it with
    # When 9.18 drifts, when nothing drifts, and when the electrode slope changes, the reference buffers
    # are not suspected
    assert slope_suspects(make_history(days=30, noise=0.0005, bias=lambda d, k: -0.003 * d if k == "jis_9.18" else 0.0)) == set()
    assert slope_suspects(make_history(days=30, noise=0.002)) == set()
    aged = make_history(days=30, noise=0.0005, slope_loss=0.015)
    assert slope_suspects(aged) == set()
    rep = buffer_report(aged, now)
    assert all(rep[k]["health"] > 90 for k in ("jis_4.01", "jis_6.86", "jis_9.18")), {k: rep[k]["health"] for k in rep}


def test_new_bottle_mark_survives_exclusion():
    """The "Freshly made" record is kept even for a calibration that was removed from the buffer check."""
    hist = make_history(days=10, new_on=lambda d, k: d == 5 and k == "jis_9.18")
    assert bottle_times(hist)["jis_9.18"] == [T0 + 5 * DAY]
    hist[5]["exclude_check"] = True
    assert bottle_times(hist)["jis_9.18"] == [T0 + 5 * DAY]
    assert buffer_report(hist, T0 + 10 * DAY)["jis_9.18"]["opened"] == T0 + 5 * DAY


def test_custom_buffer_id_keeps_three_decimals():
    """The id of a custom buffer keeps three decimals of its nominal pH; a buffer with a key uses the key."""
    assert buffer_id({"nominal": 6.865}) == "custom:6.865"
    assert buffer_id({"nominal": 5.5}) == "custom:5.5"
    assert buffer_id({"key": "jis_4.01", "nominal": 4.01}) == "jis_4.01"


def test_ref_slope_and_series():
    """``ref_slope`` finds the electrode slope from the history; ``buffer_series`` gives small deviations per buffer."""
    hist = make_history(10)
    k = ref_slope(hist)
    assert abs(k / K25_THEORY - 0.98) < 0.002
    s = buffer_series(hist)
    assert set(s) == {"jis_4.01", "jis_6.86", "jis_9.18"}
    assert all(abs(x["d"]) < 0.01 for v in s.values() for x in v)


def test_co2_degradation_detected_and_predicted():
    """A borate buffer that absorbs CO2 is found degraded, and the days left until replacement are predicted."""
    # The borate buffer 9.18 goes down by 0.002 pH per day from day 10 (it absorbs CO2)
    def bias(d, key):
        return -0.002 * max(0, d - 10) if key == "jis_9.18" else 0.0
    hist = make_history(30, bias=bias, noise=0.0008, new_on=lambda d, k: d == 10 and k == "jis_9.18")
    now = hist[-1]["time"]
    rep = buffer_report(hist, now)
    assert rep["jis_9.18"]["opened"] == T0 + 10 * DAY
    an = rep["jis_9.18"]
    assert an["status"] == "ok"
    # With three-point calibrations, the deviation of the degraded borate, seen from the other two points,
    # is about -0.002 pH/day
    assert -0.0026 < an["slope_day"] < -0.0014, an["slope_day"]
    assert an["degradation"] < -0.025 and an["health"] < 50
    assert an["days_left"] is not None and an["days_left"] < 15
    ok = rep["jis_4.01"]
    assert ok["health"] > 70, ok
    # A point recorded as "Freshly made" on the first day (when the history has no slope yet) also counts
    # as the day the buffer was made
    hist[0]["points"][0]["bottle"] = "new"
    assert buffer_report(hist, now)["jis_4.01"]["opened"] == T0
    assert buffer_suspect(rep, "jis_9.18") is not None and buffer_suspect(rep, "jis_4.01") is None
    # Calibrations in the history can be removed from the check (a wrong history)
    for h in hist[20:]:
        h["exclude_check"] = True
    rep2 = buffer_report(hist, now)
    assert rep2["jis_9.18"]["n"] == 10


def test_outlier_excluded():
    """A buffer contaminated once is reported as an outlier and does not change the trend or the health."""
    hist = make_history(20, outlier_day=12, noise=0.0008)
    an = buffer_report(hist, hist[-1]["time"])["jis_6.86"]
    assert an["n_out"] >= 1 and abs(an["slope_day"]) < 1e-3 and an["health"] > 80
    assert any(o["cal"] == "c12" for o in an["outliers"])


def test_session_anomaly():
    """A buffer that reads unusually in the calibration being made is flagged, unless it is freshly made."""
    hist = make_history(15, noise=0.0008)
    now = hist[-1]["time"] + DAY
    pts = []
    for key, shift in (("jis_4.01", 0.0), ("jis_6.86", 0.0), ("jis_9.18", -0.04)):  # 9.18 has absorbed CO2
        ph_table, _ = buffer_ph(buffer_info({"key": key}), 25.0)
        pts.append({"key": key, "nominal": buffer_info({"key": key})["nominal"], "ph": ph_table,
                    "E": electrode_e(ph_table + shift, 25.0), "T": 25.0, "T_used": 25.0})
    res = session_check(pts, "standard", hist, now)
    flags = [r["check"]["anomaly"] for r in res]
    assert flags[2] and res[2]["check"]["resid"] < -0.02 and res[2]["alkaline"]
    # A calibration with only two points can also be judged, using the slope from the history
    res2 = session_check([pts[1], pts[2]], "standard", hist, now)
    assert res2[1]["check"]["anomaly"]
    # A point recorded as "Freshly made" is not compared with the old bottle
    pts[2]["bottle"] = "new"
    res3 = session_check(pts, "standard", hist, now)
    assert res3[2]["new"] and not res3[2]["check"]["anomaly"]


def test_temperature_session_no_false_alarm():
    """A temperature calibration at 15 °C and 35 °C does not make any buffer "Unusual"."""
    # Calibrating an electrode whose isopotential point is not at pH 7 at 15 °C and at 35 °C does not
    # make a buffer "Unusual"
    hist = make_history(12, noise=0.0008)
    now = hist[-1]["time"] + DAY
    pts = []
    for temp in (15.0, 35.0):
        for key in ("jis_6.86", "jis_4.01", "jis_9.18"):
            ph, _ = buffer_ph(buffer_info({"key": key}), temp)
            pts.append({"key": key, "nominal": buffer_info({"key": key})["nominal"], "ph": ph,
                        "E": electrode_e(ph, temp, e0_t=0.12), "T": temp, "T_used": temp})
            res = session_check(pts, "temperature", hist, now)
            assert not any(r["check"] and r["check"]["anomaly"] for r in res), (temp, key, res)


def test_needs():
    """``calibration_needs`` says whether a calibration is needed, with the reasons and the buffers to measure."""
    hist = make_history(10)
    act = dict(hist[-1])
    now = act["time"] + 0.5 * DAY
    favs = [{"key": "jis_4.01"}, {"key": "jis_6.86"}, {"key": "jis_9.18"}]
    r = calibration_needs(act, hist, favs, now, sample={"ph": (5.0, 6.5), "t": (24.0, 26.0)})
    assert not r["needed"], r["reasons"]
    r = calibration_needs(act, hist, favs, act["time"] + 9 * DAY)
    assert r["needed"] and any("days since the last calibration" in x["key"] for x in r["reasons"])
    # The pH being measured is outside the calibrated range -> buffers that bracket the range are
    # recommended, with an instruction for the pH range that the history does not cover
    r = calibration_needs(act, hist, favs, now, sample={"ph": (2.5, 3.5), "t": (24.0, 26.0)})
    assert r["needed"]
    kinds = [(x["kind"], x.get("id"), x.get("ph_hi")) for x in r["recommend"]]
    assert ("range", None, 2.5) in kinds and any(k == ("buffer", "jis_4.01", None) for k in kinds), kinds
    assert "jis_1.68" in [x for it in r["recommend"] if it["kind"] == "range" for x in it["examples"]]
    # The temperature is far from that of the calibration -> temperature calibration: the buffers are
    # recommended with temperature ranges
    r = calibration_needs(act, hist, favs, now, sample={"ph": (5.0, 6.5), "t": (33.0, 38.0)})
    assert r["needed"] and r["mode"] == "temperature"
    temps = [it["t_range"] for it in r["recommend"] if it["kind"] == "buffer" and it["notes"]]
    assert len(temps) == 2 and temps[0][1] <= 34 and temps[1][0] >= 37, temps
    assert (temps[1][0] + temps[1][1]) / 2 - (temps[0][0] + temps[0][1]) / 2 >= 8, temps
    # Still the theoretical values (never calibrated)
    r = calibration_needs({"id": "theory", "e0": 0, "k25": K25_THEORY}, [], favs, now)
    assert r["needed"] and len([x for x in r["recommend"] if x["kind"] == "buffer"]) >= 2


def test_e0_drift_reason():
    """A drifting voltage at pH 7 is given as a reason, and it brings the next calibration forward."""
    hist = make_history(10, e0_rate=0.6)  # the voltage at pH 7 moves by 0.6 mV per day
    act = dict(hist[-1])
    r = calibration_needs(act, hist, [], act["time"] + 3 * DAY)
    assert any("per day" in x["key"] for x in r["reasons"]), r["reasons"]
    assert r["next_due"] < act["time"] + 3 * DAY


def test_temperature_fit():
    """A temperature calibration finds the temperature coefficient of the voltage at pH 7 and the slope.

    With points at one temperature only, the fit falls back to a standard calibration and adds a note.
    """
    # An electrode whose isopotential point is not at pH 7 (the voltage at pH 7 moves by 0.12 mV/K) is
    # calibrated at several temperatures
    pts = []
    for key in ("jis_4.01", "jis_6.86", "jis_9.18"):
        for temp in (15.0, 25.0, 35.0):
            ph, _ = buffer_ph(buffer_info({"key": key}), temp)
            pts.append({"ph": ph, "E": electrode_e(ph, temp, e0_t=0.12), "T": temp})
    r = fit(pts, mode="temperature")
    assert r["mode"] == "temperature" and abs(r["e0_t"] - 0.12) < 1e-6 and abs(r["slope_pct"] - 98.0) < 1e-6
    assert r["max_res"] < 1e-6 and abs(r["iso_ph"] - (7 + 0.12 / r["k_t"])) < 1e-9
    std = fit(pts, mode="standard")
    assert std["max_res"] > 0.01  # a standard calibration cannot remove all of the effect of temperature
    one = fit([p for p in pts if abs(p["ph"] - 6.86) < 0.2], mode="temperature", prior_k25=K25_THEORY * 0.98)
    assert one["mode"] == "temperature" and abs(one["e0_t"] - 0.12) < 1e-6
    narrow = fit([p for p in pts if p["T"] == 25.0], mode="temperature")
    assert narrow["mode"] == "standard" and narrow["notes"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
