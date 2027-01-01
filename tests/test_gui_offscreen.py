# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Tests of the windows (``phlog.gui``), run without showing them (the Qt ``offscreen`` platform).

The viewer opens data made with the simulated Pico and must read the changes in
it. Other tests cover the mouse pointer over the selected range, switching the
language with the window open, the calibration rows of the latest values, and
the time axis when the pH graphs are hidden.
"""

import os
import sys
import tempfile
import time
from pathlib import Path

_TMP = tempfile.mkdtemp()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["PHLOG_SETTINGS"] = os.path.join(_TMP, "settings.json")
os.environ["PHLOG_CAL_PATH"] = os.path.join(_TMP, "calibration.json")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6 import QtWidgets  # noqa: E402

from phlog import gui, simpico  # noqa: E402
from phlog.calibration import THEORY, buffer_info, buffer_ph  # noqa: E402
from phlog.config import load_settings  # noqa: E402
from phlog.i18n import set_language, tr  # noqa: E402
from phlog.protocol import Resampler, format_header, format_row, make_row, parse_pico_line  # noqa: E402

K = 59.16


def make_sample(path, seconds=1300, n=1):
    """Write a data file of ``seconds`` of simulated Pico data ending now, as averages over ``n`` lines."""
    sim = simpico.SimPico(speed=1)
    start = time.time() - seconds
    rs = Resampler(n, "average")
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        f.write(format_header(start, "SIM", n / 10, "average", "1.00"))
        for i in range(1, int(seconds * 10) + 1):
            _, s = parse_pico_line(sim._line(i).decode())
            for o in rs.push(s, start + s.t):
                f.write(format_row(make_row(o, start, THEORY)))


def uncal(ph_true):
    """Return the pH read without calibration (theoretical values) when the true pH is ``ph_true``.

    The simulated electrode gives +4 mV at pH 7 and has a slope of 97.5 %.
    """
    return 7.0 - simpico.SIM_E0 / K + simpico.SIM_SLOPE * (ph_true - 7.0)


def test_viewer():
    """The viewer opens in every language, finds the four changes, and gives the statistics of a selected range."""
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    path = Path(_TMP) / "sample.csv"
    make_sample(path)
    settings = load_settings()
    for lang in ("en", "zh_TW", "ja"):  # the window can be built in every language
        set_language(lang)
        w = gui.ViewerWindow(settings, None)
        w.open(str(path))
        app.processEvents()
        if lang != "ja":
            w.close()
    ev = w.view.analyzer.events
    assert len(ev) == 4, ev  # 7.00 -> 4.01, 4.01 -> 6.86, 6.86 -> 9.18, 9.18 -> 6.86
    p401 = buffer_ph(buffer_info({"key": "jis_4.01"}), 25.0)[0]
    p686 = buffer_ph(buffer_info({"key": "jis_6.86"}), 25.0)[0]
    assert abs(ev[0].before - uncal(7.0)) < 0.003 and abs(ev[0].after - uncal(p401)) < 0.003
    assert abs(ev[1].after - uncal(p686)) < 0.003
    w.region_act.setChecked(True)
    w.view.panel.set_region(True, (ev[0].after_t0, ev[0].after_t1))
    app.processEvents()
    info, res = w.view.stats._last
    assert abs(res["pH_TC"]["mean"] - uncal(p401)) < 0.003 and res["pH_TC"]["n"] > 100
    assert w.view.step_vals["after"].text().startswith(f"{ev[0].after:.4f}")
    w.view.panel.reset_y()
    w.close()


def test_region_cursors():
    """The pointer over the selected range: a hand inside, left-right arrows at the edges, a closed hand in a drag."""
    from PySide6 import QtCore, QtTest
    Qt = QtCore.Qt
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    path = Path(_TMP) / "sample2.csv"
    make_sample(path, seconds=200)
    set_language("ja")
    w = gui.ViewerWindow(load_settings(), None)
    w.resize(1400, 900)
    w.show()
    w.open(str(path))
    app.processEvents()
    w.region_act.setChecked(True)
    app.processEvents()
    panel = w.view.panel
    view = panel.views["ph"]
    r = panel.regions["ph"]
    x0, x1 = r.getRegion()
    p = panel.plots["ph"]
    y = sum(p.vb.viewRange()[1]) / 2

    def vpos(x):
        sp = p.vb.mapViewToScene(QtCore.QPointF(x, y))
        return view.mapFromScene(sp)

    def cursor_at(x):
        QtTest.QTest.mouseMove(view.viewport(), vpos(x))
        app.processEvents()
        return view.viewport().cursor().shape()

    assert cursor_at((x0 + x1) / 2) == Qt.CursorShape.OpenHandCursor
    assert cursor_at(x0) == Qt.CursorShape.SizeHorCursor
    assert cursor_at(x1) == Qt.CursorShape.SizeHorCursor
    assert cursor_at(x0 - (x1 - x0) / 2) == Qt.CursorShape.ArrowCursor  # outside the range (inside the graph)
    # Move the range by dragging (moves with the button held down are sent directly as events)
    from PySide6 import QtGui
    vp = view.viewport()

    def send(kind, pos, button, buttons):
        pf = QtCore.QPointF(pos)
        ev = QtGui.QMouseEvent(kind, pf, pf, vp.mapToGlobal(pf), button, buttons, Qt.KeyboardModifier.NoModifier)
        QtWidgets.QApplication.sendEvent(vp, ev)
        app.processEvents()

    left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    mid = vpos((x0 + x1) / 2)
    send(QtCore.QEvent.Type.MouseMove, mid, none, none)  # as a real mouse does, move onto the place first
    send(QtCore.QEvent.Type.MouseButtonPress, mid, left, left)
    for k in range(1, 8):
        send(QtCore.QEvent.Type.MouseMove, mid + QtCore.QPoint(10 * k, 0), none, left)
    dragging = r.cursor().shape()
    send(QtCore.QEvent.Type.MouseButtonRelease, mid + QtCore.QPoint(70, 0), left, none)
    nx0, nx1 = r.getRegion()
    assert nx0 > x0 and abs((nx1 - nx0) - (x1 - x0)) < 1e-6 * abs(x1), (x0, nx0)  # to the right, same width
    assert dragging == Qt.CursorShape.ClosedHandCursor and r.cursor().shape() == Qt.CursorShape.OpenHandCursor
    w.close()


def test_language_in_place():
    """Switching the language with the window open keeps the data, the displayed position and the selected range."""
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    path = Path(_TMP) / "sample3.csv"
    make_sample(path, seconds=1300)
    settings = load_settings()
    set_language("ja")
    w = gui.ViewerWindow(settings, None, standalone=True)
    w.resize(1400, 900)
    w.show()
    w.open(str(path))
    app.processEvents()
    ev = w.view.analyzer.events
    w.view.panel.show_range(ev[0].before_t0, ev[0].after_t1)
    w.region_act.setChecked(True)
    w.view.panel.set_region(True, (ev[0].after_t0, ev[0].after_t1))
    w.view.tabs.setCurrentIndex(1)
    app.processEvents()
    store = w.view.store
    xr = w.view.panel.x_range()
    title_ja = w.windowTitle()
    gui.change_language("en", settings)
    app.processEvents()
    assert w.windowTitle() != title_ja and w.windowTitle().startswith("Viewer")
    assert w.view.store is store and len(w.view.analyzer.events) == len(ev)
    assert w.view.panel.region() == (ev[0].after_t0, ev[0].after_t1) and w.region_act.isChecked()
    assert all(abs(a - b) < 1e-3 for a, b in zip(w.view.panel.x_range(), xr))
    assert w.view.tabs.currentIndex() == 1 and w.view.tabs.tabText(1) == "Changes"
    menus = [a.text() for a in w.menuBar().actions()]
    assert "Language" in menus and "Help" in menus
    info, res = w.view.stats._last
    assert res["pH_TC"]["n"] > 100  # the statistics of the selected range are shown again too
    gui.change_language("ja", settings)
    app.processEvents()
    assert w.view.tabs.tabText(1) == tr("Changes") != "Changes"
    w.close()


def test_calibration_rows():
    """The latest values panel shows the calibrated pH and the date and time of the calibration.

    The date and time turn red once the calibration is older than the given number of days (the calibration validity).
    """
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    set_language("en")
    settings = load_settings()
    view = gui.DataView(settings, live=True)
    now = time.time()
    view.set_cal_status(None, 7.0, now)
    assert view.cal_time.text() == "Not calibrated yet" and "c62828" in view.cal_time.styleSheet()

    def pt(nom, t):
        return {"key": None, "nominal": nom, "ph": nom, "T_used": t, "T": t, "E": 0.0}

    cal = {"id": "c1", "time": now - 2 * 86400, "k25": 59.0,
           "points": [pt(9.18, 25.0), pt(4.01, 25.1), pt(6.86, 15.0), pt(6.86, 25.0), pt(6.86, 35.0)]}
    view.set_cal_status(cal, 7.0, now)
    assert view.cal_ph.text() == "4.01 / 6.86 (15–35 °C) / 9.18", view.cal_ph.text()
    assert "2 d" in view.cal_time.text() or "48" in view.cal_time.text(), view.cal_time.text()
    assert view.cal_time.styleSheet() == ""
    cal["time"] = now - 8 * 86400
    view.set_cal_status(cal, 7.0, now)
    assert "c62828" in view.cal_time.styleSheet()
    assert view.cal_time.text().startswith(time.strftime("%Y-%m-%d", time.localtime(cal["time"])))
    app.processEvents()
    view.close()


def test_time_axis_with_ph_graphs_hidden():
    """With both pH graphs hidden, the time axes of the remaining graphs stay aligned.

    An operation on the vertical axis alone is not counted as "moved".
    """
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    set_language("ja")
    path = os.path.join(_TMP, "pH_hidden.csv")
    make_sample(path, seconds=900)
    settings = load_settings()
    w = gui.ViewerWindow(settings, path)
    w.resize(1500, 900)
    w.show()
    for _ in range(20):
        app.processEvents()
    panel = w.view.panel
    panel.set_visible("pH_TC", False)
    panel.set_visible("pH_noTC", False)
    app.processEvents()
    w.resize(1100, 900)
    for _ in range(5):
        app.processEvents()
    assert panel.master is panel.plots["e"]
    t = w.view.store.t
    panel.follow(300.0)
    app.processEvents()
    want = panel.x_range()
    for key in ("e", "t"):
        got = panel.plots[key].vb.viewRange()[0]
        assert abs(got[0] - want[0]) < 0.5 and abs(got[1] - want[1]) < 0.5, (key, got, want)
    assert want[0] <= t[-1] <= want[1]
    moved = []
    panel.manualRange.connect(lambda: moved.append(1))
    panel.plots["e"].vb.setYRange(0, 10)
    panel._on_manual()
    assert not moved                              # the vertical axis only
    x0, x1 = panel.x_range()
    panel.master.vb.setXRange(x0 - 30, x1 - 30, padding=0)
    panel._on_manual()
    assert moved == [1]                           # the horizontal axis was moved
    panel.set_visible("pH_TC", True)
    app.processEvents()
    assert panel.master is panel.plots["ph"]
    got = panel.plots["t"].vb.viewRange()[0]
    assert abs(got[0] - (x0 - 30)) < 0.5 and abs(got[1] - (x1 - 30)) < 0.5
    w.close()


if __name__ == "__main__":
    test_time_axis_with_ph_graphs_hidden()
    print("ok test_time_axis_with_ph_graphs_hidden")
    test_calibration_rows()
    print("ok test_calibration_rows")
    test_viewer()
    print("ok test_viewer")
    test_language_in_place()
    print("ok test_language_in_place")
    test_region_cursors()
    print("ok test_region_cursors")
