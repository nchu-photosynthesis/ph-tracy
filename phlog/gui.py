# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""The windows: the live display while recording and the viewer for saved files.

The windows run in a different process from the recording process
(:mod:`phlog.core`). If the window crashes, recording continues; when the
window is opened again, it checks that the recording process is running and
resumes drawing (recording can also be stopped from the reopened window). The
display language is switched while the windows stay open (the data, the
position of the display, the selected range and the points of a calibration in
progress are kept).

Main parts:

- :class:`DataView`: the part shared by both windows: the graphs, the traffic
  light, the Change panel, the latest values and the tabs (range statistics,
  list of changes, judgement settings, log).
- :class:`CoreClient`: the connection to the recording process.
- :class:`LiveWindow`: the recording window, with the real-time display while
  recording.
- :class:`ViewerWindow`: the viewer for saved files.
- :func:`change_language`: switches the display language of the open windows.
- :func:`main`: the entry point of the window process.

Usage (normally through :mod:`phlog.launcher`)::

    python -m phlog.gui              # recording window
    python -m phlog.gui --view FILE  # viewer
"""

import argparse
import logging
import logging.handlers
import math
import subprocess
import sys
import threading
import time
import traceback
from multiprocessing.connection import Client
from pathlib import Path

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from . import __version__
from .analysis import BLUE, STATE_NAME, YELLOW, StabilityAnalyzer, StabilityParams, range_stats
from .calcheck import DEFAULT_OPTS, calibration_needs
from .calibration import K25_THEORY
from .config import (CHANNELS, FONT_SCALE, INTERVALS_S, IPC_ADDRESS, IPC_AUTHKEY, LOG_DIR, PLOTS,
                     SIM_PORT, VIEWER_KEYS, load_settings, save_settings, stability_params)
from .i18n import DEFAULT_LANGUAGE, LANGUAGES, N_, language, set_language, tr, tr_obj, ui_fonts
from .protocol import FLAG_TEXT, read_data_file
from .widgets import (DataStore, EventTable, FitOnShow, LogView, PlotPanel, StabilitySettings, StableBox, StatsTable,
                      TrafficLight, ch_label, ch_short, ch_unit, direction_text, fmt, fmt_clock, fmt_duration,
                      fmt_rate)

#: Shorthand for the ``QtCore.Qt`` namespace.
Qt = QtCore.Qt
log = logging.getLogger("phlog.gui")

#: Channels drawn in the graphs, in the order of :data:`phlog.config.PLOTS`.
PLOT_CHANNELS = [ch for _, _, chans in PLOTS for ch in chans]

#: Channels shown in the "Latest values" box and in the range statistics.
NOW_CHANNELS = ["pH_noTC", "pH_TC", "E_mV", "T_C"]

#: Choices for the span of "Follow latest" as ``(span [s], label)``. The span ``None`` shows the whole recording.
SPANS = [(60, N_("1 min")), (300, N_("5 min")), (600, N_("10 min")), (1800, N_("30 min")), (3600, N_("1 h")),
         (6 * 3600, N_("6 h")), (24 * 3600, N_("24 h")), (None, N_("All"))]

#: Period of the timer that redraws the recording window when new rows have arrived [ms].
REFRESH_MS = 200

#: Texts of the firmware flag bits shown under the latest values (a copy of :data:`phlog.protocol.FLAG_TEXT`).
FLAG_TR = {k: v for k, v in FLAG_TEXT.items()}


def interval_label(s):
    """Return the text of a recording interval for the Interval box.

    Args:
        s: The recording interval [s].

    Returns:
        The interval in seconds when it is shorter than one minute (for example ``"0.5 s"``), otherwise in
        minutes (``"1 min"``), in the current language.
    """
    return tr("{s} s", s=f"{s:g}") if s < 60 else tr("{m} min", m=f"{s / 60:g}")


def big_font(size, bold=True):
    """Return a font for the large values in the right-hand panel.

    Args:
        size: The point size. It is multiplied by :data:`phlog.config.FONT_SCALE`.
        bold: Make the font bold.

    Returns:
        The ``QFont``.
    """
    f = QtGui.QFont()
    f.setPointSizeF(size * FONT_SCALE)
    f.setBold(bold)
    return f


def open_folder_of(path):
    """Open a folder in the file manager; if ``path`` is a file, show it selected.

    On Windows (Explorer) and macOS (Finder) an existing file is shown selected in its folder. In every other
    case the folder is opened with the default file manager: ``path`` itself when it is a folder, otherwise
    its parent folder, which is created if it does not exist. An ``OSError`` is logged and not raised.

    Args:
        path: A file or a folder.
    """
    p = Path(path)
    try:
        if p.is_file() and sys.platform == "win32":
            subprocess.Popen(["explorer", f"/select,{p}"])
        elif p.is_file() and sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(p)])
        else:
            folder = p if p.is_dir() else p.parent
            folder.mkdir(parents=True, exist_ok=True)
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(folder)))
    except OSError as e:
        log.warning("open folder %s: %s", path, e)


class PathBar(QtWidgets.QFrame):
    """Bar that shows where the data is saved, with a button that opens the folder.

    The bar shows the file being recorded, or the folder, in a read-only field between a title and the
    buttons "Open folder" and "Copy path".

    Attributes:
        path: The path shown, as a string (empty when there is none).
        title: The label in front of the path, for example "Recording to:".
        edit: The read-only field with the path.
        open_btn: The button that opens the folder (see :func:`open_folder_of`).
        copy_btn: The button that copies the path to the clipboard.
    """

    def __init__(self, parent=None):
        """Build the bar, with no path yet.

        Args:
            parent: The parent widget.
        """
        super().__init__(parent)
        self.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)
        self.setStyleSheet("PathBar{background:#f4f7fb;}")
        hl = QtWidgets.QHBoxLayout(self)
        hl.setContentsMargins(6, 2, 6, 2)
        self.title = QtWidgets.QLabel()
        self.title.setStyleSheet("font-weight:bold;")
        hl.addWidget(self.title)
        self.edit = QtWidgets.QLineEdit()
        self.edit.setReadOnly(True)
        self.edit.setStyleSheet("QLineEdit{background:white; border:1px solid #c8d2de; padding:2px 4px;}")
        hl.addWidget(self.edit, 1)
        self.open_btn = QtWidgets.QPushButton(tr("📂 Open folder"))
        self.open_btn.clicked.connect(lambda: self.path and open_folder_of(self.path))
        hl.addWidget(self.open_btn)
        self.copy_btn = QtWidgets.QPushButton(tr("Copy path"))
        self.copy_btn.clicked.connect(lambda: self.path and QtWidgets.QApplication.clipboard().setText(self.path))
        hl.addWidget(self.copy_btn)
        self.path = ""

    def set_path(self, path, title):
        """Show a path and its title.

        Args:
            path: The file or folder to show. With an empty value the field is emptied and both buttons are
                disabled.
            title: The label in front of the path.
        """
        self.path = str(path) if path else ""
        self.title.setText(title)
        self.edit.setText(self.path)
        self.edit.setCursorPosition(0)
        self.edit.setToolTip(self.path)
        self.open_btn.setEnabled(bool(self.path))
        self.copy_btn.setEnabled(bool(self.path))


# ---------------------------------------------------------------- Display part shared by both windows

class DataView(QtWidgets.QWidget):
    """The display shared by both windows: graphs, traffic light, Change panel, latest values and tabs.

    This is the part that the recording window and the viewer have in common. The graphs
    (:class:`phlog.widgets.PlotPanel`) are on the left. The right-hand panel holds, from top to bottom:

    - the Judgement panel: the quantity to judge, "Seconds until stable" and "Stable band", the traffic light
      and the judgement in words;
    - the Change panel: the value before, the rate and the value after a large change, or the predicted stable
      value while the value is changing;
    - the latest values, with the calibration in use and the line of the calibration check;
    - the tabs: range statistics, list of changes, judgement settings and the log.

    The view keeps the rows in a :class:`phlog.widgets.DataStore` and judges one channel of them with a
    :class:`phlog.analysis.StabilityAnalyzer`. All times are PC times [s since the epoch].

    Attributes:
        settings: The settings dictionary (see :mod:`phlog.config`). Choices made in the view are written into
            it.
        live: True in the recording window, False in the viewer.
        store: The rows shown (:class:`phlog.widgets.DataStore`).
        breaks: Times at which the calibration changed. The judgement starts again at each of them.
        channel: The channel that is judged, a key of :data:`phlog.config.CHANNELS`.
        analyzer: The :class:`phlog.analysis.StabilityAnalyzer` that judges ``channel``.
        dirty: True when the rows have changed and the graphs must be redrawn (see :meth:`refresh`).
        events_dirty: True when the marks of the changes on the graphs must be redrawn.
        selected_event: Index of the change selected in the list of changes, or None.
        panel: The graphs and the judgement strip (:class:`phlog.widgets.PlotPanel`).
        ch_combo: The box that chooses the quantity to judge.
        stable_box: The two judgement numbers in the Judgement panel (:class:`phlog.widgets.StableBox`).
        light: The traffic light (:class:`phlog.widgets.TrafficLight`).
        tabs: The tab widget on the right.
        stats: The "Range statistics" tab (:class:`phlog.widgets.StatsTable`).
        events: The "Changes" tab (:class:`phlog.widgets.EventTable`).
        stab: The "Judgement settings" tab (:class:`phlog.widgets.StabilitySettings`).
        log: The log tab (:class:`phlog.widgets.LogView`): the Pico 2 / recording log in the recording window,
            the notes of the file in the viewer.

    Signals:

    - ``followOff()``: emitted when a row of the list of changes is double-clicked and the graphs zoom to that
      change. The recording window then stops following the latest data.
    - ``settingsChanged()``: emitted after all rows have been judged again because the quantity to judge or a
      judgement setting was changed. The windows then save the settings.
    - ``calibrationRequested()``: emitted when the "pH calibration…" button under the latest values is pressed
      (the button exists only in the recording window).
    """

    #: Emitted when the graphs zoom to a change chosen in the list of changes.
    followOff = QtCore.Signal()
    #: Emitted after all rows have been judged again with a changed quantity or judgement setting.
    settingsChanged = QtCore.Signal()
    #: Emitted when the "pH calibration…" button under the latest values is pressed.
    calibrationRequested = QtCore.Signal()

    def __init__(self, settings, live, parent=None, store=None, breaks=None):
        """Build the view and judge the rows that ``store`` already holds.

        Args:
            settings: The settings dictionary. The graphs to show, their heights, the quantity to judge and
                the judgement settings are read from it, and changes are written back into it.
            live: True for the recording window, False for the viewer. Only the recording window has the
                command line in the log tab, the lines "Calibrated pH" and "Calibrated on", and the
                "pH calibration…" button.
            parent: The parent widget.
            store: The :class:`phlog.widgets.DataStore` to show. With None a new, empty one is made. A window
                passes its store when it is rebuilt in another language.
            breaks: Times [s since the epoch] at which the calibration changed, belonging to ``store``.
        """
        super().__init__(parent)
        self.settings = settings
        self.live = live
        self.store = store if store is not None else DataStore()
        self.breaks = []  # times at which the calibration changed (the judgement starts again there)
        self.dirty = True
        self.events_dirty = True
        self.selected_event = None
        # The quantity to judge is remembered separately for the recording window and for the viewer
        # (changing it in the viewer does not change the recording window).
        self._ch_key = "analysis_channel" if live else "viewer_channel"
        self.channel = settings.get(self._ch_key, "pH_TC")
        if self.channel not in CHANNELS:
            self.channel = "pH_TC"
        # The range whose statistics were shown last (not calculated again while it is the same).
        self._stats_key = None
        # The time from which the statistics may be calculated again (so that a heavy calculation does not
        # freeze the window).
        self._stats_next = 0.0
        self._stats_timer = QtCore.QTimer(self)
        self._stats_timer.setSingleShot(True)
        self._stats_timer.timeout.connect(self._stats_later)

        self.panel = PlotPanel(visible=settings["visible"], sizes=settings.get("plot_sizes") or None)
        self.panel.regionChanged.connect(self._region_changed)
        self.panel.visibilityChanged.connect(self._visibility_changed)
        self._save_sizes_timer = QtCore.QTimer(self)
        self._save_sizes_timer.setSingleShot(True)
        self._save_sizes_timer.timeout.connect(lambda: save_settings(self.settings))
        self.panel.sizesChanged.connect(self._sizes_changed)

        right = QtWidgets.QWidget()
        rl = QtWidgets.QVBoxLayout(right)
        rl.setContentsMargins(4, 0, 0, 0)

        # Judgement
        self.box_judge = QtWidgets.QGroupBox(tr("Judge"))
        bl = QtWidgets.QVBoxLayout(self.box_judge)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel(tr("Quantity to judge")))
        self.ch_combo = QtWidgets.QComboBox()
        for ch in CHANNELS:
            self.ch_combo.addItem(ch_label(ch), ch)
        self.ch_combo.setCurrentIndex(self.ch_combo.findData(self.channel))
        self.ch_combo.currentIndexChanged.connect(self._channel_combo)
        row.addWidget(self.ch_combo, 1)
        bl.addLayout(row)
        self.stable_box = StableBox()
        self.stable_box.changed.connect(self._stable_changed)
        bl.addWidget(self.stable_box)
        self._rerun_timer = QtCore.QTimer(self)
        self._rerun_timer.setSingleShot(True)
        self._rerun_timer.timeout.connect(self._rerun)
        self.light = TrafficLight()
        bl.addWidget(self.light)
        self.state_label = QtWidgets.QLabel("—")
        self.state_label.setFont(big_font(15))
        self.state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bl.addWidget(self.state_label)
        self.state_detail = QtWidgets.QLabel("")
        self.state_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.state_detail.setStyleSheet("color:#444;")
        bl.addWidget(self.state_detail)
        rl.addWidget(self.box_judge)

        # Change
        self.box_step = QtWidgets.QGroupBox(tr("Change (steady → large change → steady)"))
        g = QtWidgets.QGridLayout(self.box_step)
        self.step_vals = {}
        for r, (key, label) in enumerate((("before", tr("Before")), ("rate", tr("Rate")), ("after", tr("After")))):
            lab = QtWidgets.QLabel(label)
            lab.setFont(big_font(11, False))
            g.addWidget(lab, r, 0)
            v = QtWidgets.QLabel("—")
            v.setFont(big_font(15 if key != "rate" else 12.5))
            v.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            g.addWidget(v, r, 1)
            self.step_vals[key] = v
        self.step_detail = QtWidgets.QLabel(tr("No large change yet"))
        self.step_detail.setWordWrap(True)
        self.step_detail.setStyleSheet("color:#444;")
        g.addWidget(self.step_detail, 3, 0, 1, 2)
        g.setColumnStretch(1, 1)
        rl.addWidget(self.box_step)

        # Latest values
        self.box_now = QtWidgets.QGroupBox(tr("Latest values") if live else tr("Last values"))
        g = QtWidgets.QGridLayout(self.box_now)
        self.now_vals = {}
        for r, ch in enumerate(NOW_CHANNELS):
            g.addWidget(QtWidgets.QLabel(ch_label(ch)), r, 0)
            v = QtWidgets.QLabel("—")
            v.setFont(big_font(13))
            v.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            g.addWidget(v, r, 1)
            g.addWidget(QtWidgets.QLabel(ch_unit(ch)), r, 2)
            self.now_vals[ch] = v
        self.now_flag = QtWidgets.QLabel("")
        self.now_flag.setStyleSheet("color:#b00000;")
        g.addWidget(self.now_flag, len(NOW_CHANNELS), 0, 1, 3)
        r = len(NOW_CHANNELS) + 1
        # The calibration in use: the calibrated pH and the date and time (the date and time turn red once the
        # guideline number of days has passed).
        self.cal_ph = QtWidgets.QLabel("—")
        self.cal_ph.setFont(big_font(11))
        self.cal_ph.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.cal_time = QtWidgets.QLabel("—")
        self.cal_time.setFont(big_font(11))
        self.cal_time.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if live:
            g.addWidget(QtWidgets.QLabel(tr("Calibrated pH")), r, 0)
            g.addWidget(self.cal_ph, r, 1, 1, 2)
            g.addWidget(QtWidgets.QLabel(tr("Calibrated on")), r + 1, 0)
            g.addWidget(self.cal_time, r + 1, 1, 1, 2)
            r += 2
        self.cal_line = QtWidgets.QLabel("")
        self.cal_line.setWordWrap(True)
        self.cal_line.setStyleSheet("color:#1e5aa8;")
        g.addWidget(self.cal_line, r, 0, 1, 2)
        if live:
            b = QtWidgets.QPushButton(tr("pH calibration…"))
            b.clicked.connect(self.calibrationRequested.emit)
            g.addWidget(b, r, 2)
        g.setColumnStretch(1, 1)
        rl.addWidget(self.box_now)

        # Tabs
        self.tabs = QtWidgets.QTabWidget()
        self.stats = StatsTable(NOW_CHANNELS)
        self.tabs.addTab(self.stats, tr("Range statistics"))
        self.events = EventTable()
        self.tabs.addTab(self.events, tr("Changes"))
        self.stab = StabilitySettings(settings)
        self.stab.channel_key = self._ch_key
        self.stab.set_channel(self.channel)
        self.tabs.addTab(self.stab, tr("Judgement settings"))
        self.log = LogView(with_command=live)
        self.tabs.addTab(self.log, tr("Pico 2 / recording log") if live else tr("File notes"))
        rl.addWidget(self.tabs, 1)

        # The right-hand panel scrolls when it does not fit vertically (so that the window does not become taller
        # than the screen).
        right.setMinimumWidth(400)
        self.tabs.setMinimumHeight(260)
        right_scroll = QtWidgets.QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        right_scroll.setWidget(right)
        right_scroll.setMinimumWidth(420)
        split = QtWidgets.QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(self.panel)
        split.addWidget(right_scroll)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        split.setSizes([1000, 450])
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(split)

        self.stab.applied.connect(self._params_applied)
        self.events.eventActivated.connect(self._zoom_event)
        self.events.eventSelected.connect(self._select_event)
        if breaks:
            self.breaks = list(breaks)
        self.analyzer = None
        self._make_analyzer()

    # ---- State of the display (carried over when the window is rebuilt in another language) ----
    def view_state(self):
        """Return the state of the display, so that it can be restored after the window has been rebuilt.

        Returns:
            A dictionary with the X range (``"x"``), the selected range or None (``"region"``), the index of
            the open tab (``"tab"``), for each graph its Y range and whether that range is automatic
            (``"y"``), and the selected change (``"selected_event"``).
        """
        return {"x": self.panel.x_range(), "region": self.panel.region(), "tab": self.tabs.currentIndex(),
                "y": {k: (p.vb.viewRange()[1], bool(p.vb.autoRangeEnabled()[1])) for k, p in self.panel.plots.items()},
                "selected_event": self.selected_event}

    def restore_view_state(self, st, keep_x=True):
        """Restore a state returned by :meth:`view_state`.

        The selected range, the open tab and the selected change are restored. The Y range of a graph is
        restored only if it was not automatic; an automatic range stays automatic.

        Args:
            st: The state dictionary.
            keep_x: Restore the X range too. With False the X axis is left as it is (the recording window does
                this while it follows the latest data).
        """
        if st.get("region"):
            self.panel.set_region(True, st["region"])
        if keep_x and st.get("x"):
            self.panel.set_x(*st["x"])
        for k, (yr, auto) in st.get("y", {}).items():
            if not auto and k in self.panel.plots:
                self.panel.plots[k].setYRange(*yr, padding=0)
        self.tabs.setCurrentIndex(st.get("tab", 0))
        se = st.get("selected_event")
        self.selected_event = se if se is not None and se < len(self.analyzer.events) else None
        self._update_indicators()

    # ---- Items shown and the ratio of the heights (kept in settings.json) ----
    def _visibility_changed(self, key, on):
        """Save the choice when a "Show" check box above the graphs has changed.

        Args:
            key: The channel, or ``"strip"`` for the judgement strip.
            on: Whether it is shown.
        """
        self.settings["visible"][key] = bool(on)
        save_settings(self.settings)

    def _sizes_changed(self, sizes):
        """Keep the heights of the graphs; the settings are saved 0.8 s after the last change.

        Args:
            sizes: The heights as ``{graph name: height}``.
        """
        self.settings["plot_sizes"] = sizes
        self._save_sizes_timer.start(800)

    # ---- Judgement ----
    def _make_analyzer(self):
        """Make a new analyzer for the judged channel and judge all rows again.

        The judgement settings of the channel are read from the settings, and the times at which the
        calibration changed are handed to the analyzer. The list of changes, the title of the Judgement panel
        and its two numbers are brought up to date, and no change is selected any more.
        """
        p = StabilityParams.from_dict(stability_params(self.settings, self.channel))
        self.analyzer = StabilityAnalyzer(p)
        self.analyzer.breaks = sorted(self.breaks)
        if self.store.n:
            self.analyzer.process(self.store.t, self.store.col(self.channel))
        self.events.set_events(self.analyzer.events, self.channel)
        self.selected_event = None
        self.box_judge.setTitle(tr("Judgement ({ch})", ch=ch_short(self.channel)))
        self.stable_box.set_values(self.channel, p.stable_s, p.band)
        self.events_dirty = True
        self.dirty = True

    def _rerun(self):
        """Judge all rows again (showing the wait cursor), emit ``settingsChanged`` and redraw."""
        QtWidgets.QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._make_analyzer()
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.settingsChanged.emit()
        self.refresh()

    def set_channel(self, ch):
        """Change the quantity that is judged.

        The choice is written into the settings (separately for the recording window and the viewer), the
        boxes that show it are updated and all rows are judged again.

        Args:
            ch: A key of :data:`phlog.config.CHANNELS`. Nothing happens for an unknown key or for the channel
                that is already judged.
        """
        if ch == self.channel or ch not in CHANNELS:
            return
        self.channel = ch
        self.settings[self._ch_key] = ch
        self.ch_combo.blockSignals(True)
        self.ch_combo.setCurrentIndex(self.ch_combo.findData(ch))
        self.ch_combo.blockSignals(False)
        self.stab.set_channel(ch)
        self._rerun()

    def _channel_combo(self):
        """Handle a new choice in the "Quantity to judge" box of the Judgement panel."""
        self.set_channel(self.ch_combo.currentData())

    def _stable_changed(self, key, value):
        """Handle a change of "Seconds until stable" or "Stable band" in the Judgement panel.

        Only the changed item is put into the settings, and the rows are judged again (0.4 s after the last
        change). If the judgement settings tab shows the same quantity, the value is entered there too.

        Args:
            key: The changed item, ``"stable_s"`` or ``"band"``.
            value: Its new value.
        """
        self.settings["stability"][self.channel][key] = float(value)
        if self.stab.channel() == self.channel:
            self.stab.set_value(key, value)
        self._rerun_timer.start(400)

    def _params_applied(self, ch):
        """Handle "Apply" or "Defaults" in the judgement settings tab: judge all rows again.

        Args:
            ch: The quantity chosen in the tab. It becomes the judged quantity.
        """
        self.channel = ch
        self.ch_combo.blockSignals(True)
        self.ch_combo.setCurrentIndex(self.ch_combo.findData(ch))
        self.ch_combo.blockSignals(False)
        self._rerun()

    # ---- Data ----
    def load(self, data, path=None, breaks=()):
        """Show the rows of a file in place of the rows shown so far.

        All rows are judged, everything is redrawn and the graphs are set to show the whole recording.

        Args:
            data: The columns as ``{column name: array}``, as :func:`phlog.protocol.read_data_file` returns
                them under ``"data"``.
            path: The path of the file the rows come from.
            breaks: Times [s since the epoch] at which the calibration changed.
        """
        self.store.set_from(data)
        self.store.path = path
        self.breaks = list(breaks)
        self._make_analyzer()
        self._stats_key = None
        self.dirty = True
        self.refresh()
        self.update_now()
        self.panel.view_all()

    def clear(self, path=None):
        """Remove all rows, the judgement and the statistics, for example when a new file starts.

        Args:
            path: The path of the file that the rows to come belong to.
        """
        self.store.clear()
        self.store.path = path
        self.breaks = []
        self._make_analyzer()
        self.stats.clear()
        self._stats_key = None
        self.dirty = True
        self.refresh()
        self.update_now()

    def cal_break(self):
        """Note that the calibration has changed: the judgement starts again from the next row.

        This keeps the jump that the new calibration makes in the values from being counted as a change.
        """
        t = float(self.store.t[-1]) + 1e-6 if self.store.n else 0.0
        self.breaks.append(t)
        self.analyzer.add_break(t)

    def append(self, rows):
        """Add newly recorded rows and judge them.

        Changes found in the new rows are added to the list of changes. The graphs are not redrawn here but
        at the next :meth:`refresh`.

        Args:
            rows: The rows, each a sequence of numbers in the order of :data:`phlog.protocol.FIELDS`.
        """
        self.store.append(rows)
        new = self.analyzer.process(self.store.t, self.store.col(self.channel))
        if new:
            self.events.add_events(new, self.channel)
            self.selected_event = None
            self.events_dirty = True
        self.dirty = True

    def refresh(self, force=False):
        """Redraw the graphs, the judgement strip and the right-hand panel if the rows have changed.

        The marks of the changes are redrawn only when the list of changes has changed. With a range selected,
        its statistics are updated too.

        Args:
            force: Redraw even if nothing has changed.
        """
        if not (self.dirty or force):
            return
        self.dirty = False
        t = self.store.t
        self.panel.set_data(t, {ch: self.store.col(ch) for ch in PLOT_CHANNELS})
        self.panel.set_states(t, self.analyzer.states)
        if self.events_dirty:
            self.panel.set_events(self.channel, self.analyzer.events, CHANNELS[self.channel]["digits"])
            self.events_dirty = False
        self._update_indicators()
        rg = self.panel.region()
        if rg:
            self._update_stats(*rg)

    # ---- Right-hand panel ----
    def _update_indicators(self):
        """Update the traffic light, the judgement in words and the Change panel.

        Normally these show the latest judgement: the state, the steady value when the light is blue, and a
        line with the progress towards steady, the slope and the scatter, or the reason why the recording
        interval is too long to judge. In the viewer with a range selected, the traffic light shows the
        judgement at the right edge of the range instead.

        The Change panel shows the first of these that applies:

        - the change selected in the list of changes;
        - while the value is changing after it has left a steady state (in the recording window, or in the
          viewer without a selected range): the value before, the current slope and, when it can be found, the
          predicted stable value, which is also drawn on the graph;
        - the last change; in the viewer with a range selected, the last change confirmed up to the right edge
          of the range;
        - dashes, when there has been no large change yet.
        """
        an = self.analyzer
        d, u = CHANNELS[self.channel]["digits"], ch_unit(self.channel)
        t = self.store.t
        state = an.state
        at_region = False
        rg = self.panel.region()
        if not self.live and rg and len(t):
            i = int(np.searchsorted(t, rg[1], side="right")) - 1
            if 0 <= i < len(an.states):
                state = int(an.states[i])
                at_region = True
        self.light.set_state(state)
        if at_region:
            self.state_label.setText(tr(STATE_NAME[state]))
            self.state_detail.setText(tr("Judgement at the right edge of the range ({t})", t=fmt_clock(t[i])))
        else:
            if state == BLUE and an.steady_value is not None:
                self.state_label.setText(f"{tr('Steady')}  {fmt(an.steady_value, d)} {u}")
            else:
                self.state_label.setText(tr(STATE_NAME[state]))
            c = an.cur
            p = an.p
            if state == YELLOW:
                self.state_detail.setText(tr("Within ±{b} {u} for {s} / {need} s", b=f"{p.band:g}", u=u,
                                             s=f"{c['run']:.0f}", need=f"{p.stable_s:g}"))
            elif state == BLUE:
                self.state_detail.setText(tr("Within ±{b} {u} for {s} s or more (slope {sl} {u}/min)",
                                             b=f"{p.band:g}", u=u, s=f"{p.stable_s:g}",
                                             sl=fmt(c["slope"] * 60, d, sign=True)))
            elif an.sparse:
                self.state_detail.setText(tr(
                    "The recording interval ({dt} s) is too long to judge. Set \"Seconds until stable\" to {need} "
                    "s or more.",
                    dt=f"{an.dt:g}", need=f"{math.ceil(3 * an.dt):g}"))
            else:
                self.state_detail.setText(tr("Slope {sl} {u}/min    scatter σ {sd} {u}",
                                             sl=fmt(c["slope"] * 60, d, sign=True), sd=fmt(c["sd"], d + 1), u=u))

        ev = None
        if self.selected_event is not None and self.selected_event < len(an.events):
            ev = an.events[self.selected_event]
        sv = self.step_vals
        if ev is None and an.exc is not None and (self.live or not rg):
            before = an.exc["before"]
            cur = an.cur["xs"]
            sv["before"].setText(f"{fmt(before, d)} {u}")
            sv["rate"].setText(fmt_rate(an.cur["slope"], self.channel))
            dev = cur - before if cur == cur else math.nan
            text = tr("Changing (left steady state at {t}). Now {cur} {u}, {dev} {u} from before. The rate shown "
                      "is the current slope.",
                      t=fmt_clock(an.exc["t_dep"]), cur=fmt(cur, d), dev=fmt(dev, d, sign=True), u=u)
            pr = an.predict(self.store.t, self.store.col(self.channel)) if self.store.n else None
            if pr:
                sv["after"].setText(tr("Predicted {v} {u}", v=fmt(pr["value"], d), u=u))
                text += " " + tr("Predicted stable value {v} {u} (time constant {tau} s, about {s} s until within "
                                 "±{b} {u}).",
                                 v=fmt(pr["value"], d), u=u, tau=f"{pr['tau']:.1f}", b=f"{an.p.band:g}",
                                 s=f"{pr['settle_s']:.0f}")
                t_now = float(self.store.t[-1])
                self.panel.set_prediction(self.channel, an.exc["t_dep"], t_now + max(3.0 * pr["tau"], 10.0),
                                          pr["value"])
            else:
                sv["after"].setText(tr("Waiting for steady state"))
                self.panel.set_prediction(None)
            self.step_detail.setText(text)
            return
        self.panel.set_prediction(None)
        if ev is None and an.events:
            ev = an.events[-1]
            if not self.live and rg:
                before_end = [e for e in an.events if e.t_steady <= rg[1]]
                ev = before_end[-1] if before_end else None
        if ev is None:
            for v in sv.values():
                v.setText("—")
            self.step_detail.setText(tr("No large change yet"))
            return
        k = an.events.index(ev) + 1
        sv["before"].setText(f"{fmt(ev.before, d)} {u}")
        sv["after"].setText(f"{fmt(ev.after, d)} {u}")
        sv["rate"].setText(fmt_rate(ev.rate_avg, self.channel))
        self.step_detail.setText(tr(
            "Change {k}: {dir} {delta} {u}. 10→90 % time {rise} s ({t10} → {t90}), fastest rate {rmax}. Steady "
            "confirmed at {ts}.",
            k=k, dir=direction_text(ev), delta=fmt(ev.delta, d, sign=True), u=u, rise=fmt(ev.rise_s, 1),
            t10=fmt_clock(ev.t10), t90=fmt_clock(ev.t90), rmax=fmt_rate(ev.rate_max, self.channel),
            ts=fmt_clock(ev.t_steady, date=True)))

    def update_now(self):
        """Show the values of the last row in the "Latest values" box.

        The texts of the flag bits set in that row (:data:`FLAG_TR`) are shown under the values. Without rows
        every value is shown as a dash.
        """
        if not self.store.n:
            for v in self.now_vals.values():
                v.setText("—")
            self.now_flag.setText("")
            return
        for ch, v in self.now_vals.items():
            v.setText(fmt(self.store.col(ch)[-1], CHANNELS[ch]["digits"]))
        flag = int(self.store.col("flag")[-1])
        self.now_flag.setText("  ".join(tr(txt) for bit, txt in FLAG_TR.items() if flag & bit))

    def set_cal_info(self, text, warn=False):
        """Set the calibration line under the latest values.

        Args:
            text: The text to show.
            warn: Show it in bold red (calibration needed) instead of blue.
        """
        self.cal_line.setText(text)
        self.cal_line.setStyleSheet("color:#c62828; font-weight:bold;" if warn else "color:#1e5aa8;")

    def set_cal_status(self, cal, max_days, now=None):
        """Show the calibrated pH values and the date and time of the calibration.

        The date and time are shown in red when more than ``max_days`` days have passed since the calibration.
        Without a calibration (theoretical values) the box says so, with "Not calibrated yet" in red.

        Args:
            cal: The calibration in use (a calibration dictionary), or None.
            max_days: The number of days after which the date and time turn red (the limit in the calibration
                check) [d].
            now: The current time [s since the epoch]. With None the clock is read.
        """
        now = time.time() if now is None else now
        red = "color:#c62828; font-weight:bold;"
        tip = tr("Shown in red when more than {max} days (the limit in the calibration "
                 "check) have passed since the calibration", max=f"{max_days:g}")
        self.cal_time.setToolTip(tip)
        if not cal or cal.get("id") == "theory":
            self.cal_ph.setText(tr("None (theoretical values)"))
            self.cal_time.setText(tr("Not calibrated yet"))
            self.cal_time.setStyleSheet(red)
            return
        self.cal_ph.setText(cal_ph_text(cal))
        when = cal.get("time")
        if not when:
            self.cal_time.setText("—")
            self.cal_time.setStyleSheet("")
            return
        age = max(0.0, now - when)
        self.cal_time.setText(tr("{when} ({ago} ago)", when=fmt_clock(when, date=True, digits=0)[:16],
                                 ago=fmt_duration(age)))
        self.cal_time.setStyleSheet(red if age > max_days * 86400.0 else "")

    def _region_changed(self, t0, t1):
        """Handle a moved or resized selected range.

        The statistics are updated and, in the viewer, the traffic light and the Change panel, which follow the
        right edge of the range.

        Args:
            t0: Start of the range [s since the epoch].
            t1: End of the range [s since the epoch].
        """
        self._update_stats(t0, t1)
        if not self.live:
            self._update_indicators()

    def _update_stats(self, t0, t1):
        """Show the statistics of the selected range.

        Nothing is calculated again when neither the range nor the rows in it have changed.

        With the whole of a long recording selected, one calculation takes about 0.3 s. So after a calculation
        that took more than 0.02 s, the next one waits for 10 times the time that it took (changes that arrive
        in between are calculated together later).

        Args:
            t0: Start of the range [s since the epoch].
            t1: End of the range [s since the epoch].
        """
        if not self.store.n:
            return
        t = self.store.t
        key = (t0, t1, int(np.searchsorted(t, t0, side="left")), int(np.searchsorted(t, t1, side="right")))
        if key == self._stats_key:
            return
        now = time.monotonic()
        if now < self._stats_next:
            self._stats_timer.start(max(1, int((self._stats_next - now) * 1000)))
            return
        self._stats_key = key
        info, res = range_stats(t, {ch: self.store.col(ch) for ch in NOW_CHANNELS}, t0, t1)
        self.stats.show_stats(info, res)
        dur = time.monotonic() - now
        self._stats_next = time.monotonic() + (10.0 * dur if dur > 0.02 else 0.0)

    def _stats_later(self):
        """Calculate the statistics that :meth:`_update_stats` put off."""
        rg = self.panel.region()
        if rg:
            self._update_stats(*rg)

    def set_region(self, on):
        """Turn the range selection on or off.

        Turning it on opens the "Range statistics" tab; turning it off empties the statistics.

        Args:
            on: Whether the range is shown on the graphs.
        """
        self.panel.set_region(on)
        self._stats_key = None
        if on:
            self.tabs.setCurrentWidget(self.stats)
        else:
            self.stats.clear()
        self._update_indicators()

    def _zoom_event(self, k):
        """Zoom the graphs to a change (a row of the list of changes was double-clicked).

        The graphs show from the start of the period averaged for the value before to the end of the period
        averaged for the value after, with a margin of 10 % of that length on each side. ``followOff`` is
        emitted and the change is shown in the Change panel.

        Args:
            k: Index of the change.
        """
        if k >= len(self.analyzer.events):
            return
        ev = self.analyzer.events[k]
        span = ev.after_t1 - ev.before_t0
        self.selected_event = k
        self.followOff.emit()
        self.panel.show_range(ev.before_t0 - 0.1 * span, ev.after_t1 + 0.1 * span)
        self._update_indicators()

    def _select_event(self, k):
        """Show a change in the Change panel (a row of the list of changes was selected).

        Args:
            k: Index of the change.
        """
        self.selected_event = k
        self._update_indicators()


def cal_breaks(comments):
    """Pick the times at which the calibration changed out of the notes of a file.

    Args:
        comments: The notes as ``(time, text)`` pairs, as :func:`phlog.protocol.read_data_file` returns them
            under ``"comments"``. The time is in seconds since the epoch, or NaN for a note without a time.

    Returns:
        A list with the times of the notes whose text starts with ``calibration id=`` or
        ``calibration theory``. Notes without a time are left out.
    """
    return [e for e, text in comments if e == e and (text.startswith("calibration id=") or
                                                       text.startswith("calibration theory"))]


def cal_summary(cal):
    """Return a one-line summary of a calibration for the line under the latest values.

    Args:
        cal: A calibration dictionary, or None.

    Returns:
        A text with the slope as a percentage of the theoretical slope at 25 °C
        (:data:`phlog.calibration.K25_THEORY`) and the number of points. Without a calibration (None, or the
        theoretical calibration) the text says that the theoretical values are used.
    """
    if not cal or cal.get("id") == "theory":
        return tr("Calibration: theory (not calibrated yet)")
    return tr("Calibration slope {pct} % ({n} points)", n=len(cal.get("points", [])), pct=f"{cal['k25'] / K25_THEORY * 100:.1f}")


def cal_ph_text(cal):
    """Return the pH (nominal values) of the buffers used in a calibration, in ascending order.

    A buffer that was measured at different temperatures (more than one point, 3 °C or more apart) is followed
    by its temperature range.

    Args:
        cal: A calibration dictionary. Its ``"points"`` give the nominal pH (``"nominal"``, or ``"ph"`` when
            that is missing) and the temperature (``"T_used"``, or ``"T"``) of each measured buffer.

    Returns:
        The values joined with " / ", for example ``"4.01 / 6.86 (15–35 °C) / 9.18"``, or a dash when the
        calibration has no usable points.
    """
    groups = {}
    for p in cal.get("points", []):
        nom = float(p.get("nominal", p.get("ph", math.nan)))
        if nom != nom:
            continue
        t = p.get("T_used", p.get("T"))
        groups.setdefault(round(nom, 2), []).append(t if t is not None and t == t else None)
    parts = []
    for nom in sorted(groups):
        ts = [t for t in groups[nom] if t is not None]
        s = f"{nom:.2f}"
        if len(groups[nom]) > 1 and ts and max(ts) - min(ts) >= 3.0:
            s += f" ({min(ts):.0f}–{max(ts):.0f} °C)"
        parts.append(s)
    return " / ".join(parts) if parts else "—"


def build_view_toolbar(win, view, reset_x):
    """Add the View toolbar: the controls of the display (range selection and display reset).

    The quantities to show are not chosen here; they are chosen with the check boxes above the graphs.

    Args:
        win: The main window that gets the toolbar. The "Select range" action is stored as
            ``win.region_act``.
        view: The :class:`DataView` of the window.
        reset_x: A function without arguments that resets the X axis. "Reset all", "Reset X" and the X reset
            buttons of the graphs call it.

    Returns:
        The toolbar.
    """
    tb = win.addToolBar(tr("View"))
    tb.setObjectName("view_toolbar")
    tb.setMovable(False)
    win.region_act = tb.addAction(tr("Select range"))
    win.region_act.setCheckable(True)
    win.region_act.setToolTip(tr("Shows a range on the graphs and its min, max, mean, median, standard deviation "
                                 "and more. Drag the edges or the middle to move it."))
    win.region_act.toggled.connect(view.set_region)
    tb.addSeparator()
    a = tb.addAction(tr("⟲ Reset all"))
    a.setToolTip(tr("Resets both axes and goes back to following the latest data"))
    a.triggered.connect(lambda: (reset_x(), view.panel.reset_y()))
    a = tb.addAction(tr("↔ Reset X"))
    a.setToolTip(tr("Reset the X axis of all graphs (follow the latest)"))
    a.triggered.connect(reset_x)
    a = tb.addAction(tr("↕ Reset Y"))
    a.setToolTip(tr("Reset the Y axis of all graphs (auto)"))
    a.triggered.connect(lambda: view.panel.reset_y())
    view.panel.resetXRequested.connect(reset_x)
    return tb


def build_help_menu(win):
    """Add the Help menu, whose entry opens the manual in the browser (:func:`phlog.helpdoc.open_help`).

    Args:
        win: The main window that gets the menu.

    Returns:
        The menu.
    """
    m = win.menuBar().addMenu(tr("Help"))
    a = m.addAction(tr("How to use (opens in the browser)"))
    a.setShortcut(QtGui.QKeySequence.StandardKey.HelpContents)

    def show():
        from .helpdoc import open_help
        try:
            open_help()
        except OSError as e:
            QtWidgets.QMessageBox.warning(win, tr("Help"), str(e))
    a.triggered.connect(show)
    return m


def build_language_menu(win):
    """Add the Language menu, with one entry for each language in :data:`phlog.i18n.LANGUAGES`.

    The title of the menu is "Language" in every display language. Choosing an entry calls
    :func:`change_language` with ``win.settings``. The call is made from the event loop, after the menu action
    has returned.

    Args:
        win: The main window that gets the menu. It must have a ``settings`` attribute.

    Returns:
        The menu.
    """
    m = win.menuBar().addMenu("Language")
    group = QtGui.QActionGroup(m)
    for code, name in LANGUAGES:
        act = m.addAction(name)
        act.setCheckable(True)
        act.setChecked(code == language())
        act.triggered.connect(lambda _=False, c=code: QtCore.QTimer.singleShot(0, lambda: change_language(c, win.settings)))
        group.addAction(act)
    return m


def apply_app_font():
    """Set the font of the application for the current language.

    The font families are those of :func:`phlog.i18n.ui_fonts`, followed by the default family of the system.
    The size is 9.5 pt multiplied by :data:`phlog.config.FONT_SCALE`.
    """
    app = QtWidgets.QApplication.instance()
    f = QtGui.QFont(app.font())
    f.setFamilies(ui_fonts() + [QtGui.QFont().defaultFamily()])
    f.setPointSizeF(9.5 * FONT_SCALE)
    app.setFont(f)


def change_language(code, settings):
    """Switch the display language while the windows stay open.

    The language is saved in the settings, the font of the application is set for it, and the contents of the
    open windows (every visible :class:`LiveWindow` and :class:`ViewerWindow`) are built again in the new
    language with their ``retranslate`` methods.

    Args:
        code: A language code from :data:`phlog.i18n.LANGUAGES`. Nothing happens if it is the current
            language.
        settings: The settings dictionary.
    """
    if code == language():
        return
    set_language(code)
    settings["language"] = code
    save_settings(settings)
    apply_app_font()
    app = QtWidgets.QApplication.instance()
    QtWidgets.QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        for w in list(app.topLevelWidgets()):
            if isinstance(w, (LiveWindow, ViewerWindow)) and w.isVisible():
                w.retranslate()
    finally:
        QtWidgets.QApplication.restoreOverrideCursor()


def clear_window_ui(win):
    """Remove the toolbars, the menus and the status bar of a ``QMainWindow``.

    The contents themselves are not removed here; the caller replaces them with ``setCentralWidget``.

    Args:
        win: The main window.
    """
    for tb in win.findChildren(QtWidgets.QToolBar, options=Qt.FindChildOption.FindDirectChildrenOnly):
        if win.toolBarBreak(tb):
            win.removeToolBarBreak(tb)
        win.removeToolBar(tb)
        tb.deleteLater()
    win.setMenuBar(QtWidgets.QMenuBar())
    win.setStatusBar(QtWidgets.QStatusBar())


# ---------------------------------------------------------------- Communication with the recording process

class CoreClient(QtCore.QObject):
    """The window's connection to the recording process.

    A background thread connects to the recording process at :data:`phlog.config.IPC_ADDRESS`, receives its
    messages, and connects again whenever the connection is lost. When no recording process has answered for
    more than 2 s, the thread starts one with :func:`phlog.launcher.start_core` (at most once every 15 s),
    unless ``start_core_if_missing`` is False.

    Messages are dictionaries. The window sends commands (``{"cmd": ...}``) with :meth:`send`, and the
    recording process sends messages with a ``"type"`` (see :meth:`phlog.core.Core.handle`). Both signals are
    emitted from the background thread.

    Attributes:
        conn: The open connection, or None while not connected.
        lock: The lock that guards ``conn``.
        stopping: True after :meth:`close`; the background thread then ends.
        start_core_if_missing: Whether to start a recording process when none answers.

    Signals:

    - ``received(object)``: emitted for every message from the recording process. The argument is the message.
    - ``linkChanged(bool)``: emitted with True when the connection has been made, and with False when it has
      been lost (not when it was closed with :meth:`close`).
    """

    #: Emitted with each message received from the recording process.
    received = QtCore.Signal(object)
    #: Emitted with True when the connection has been made and with False when it has been lost.
    linkChanged = QtCore.Signal(bool)

    def __init__(self, start_core_if_missing=True):
        """Create the client. Nothing is connected until :meth:`start` is called.

        Args:
            start_core_if_missing: Start a recording process when none answers.
        """
        super().__init__()
        self.conn = None
        self.lock = threading.Lock()
        self.stopping = False
        self.start_core_if_missing = start_core_if_missing

    def start(self):
        """Start connecting (call this after the receivers of the signals have been connected)."""
        threading.Thread(target=self._run, name="core-client", daemon=True).start()

    def _run(self):
        """Run the background thread: connect, receive until the connection is lost, and connect again.

        While no connection can be made, a new attempt follows every 0.5 s. After connecting, ``linkChanged``
        is emitted with True and ``received`` for each message. When the connection is lost, ``linkChanged``
        is emitted with False and the next attempt follows after 0.5 s. The loop ends once ``stopping`` is
        set.
        """
        fail_since = None
        last_start = 0.0
        while not self.stopping:
            try:
                conn = Client(IPC_ADDRESS, authkey=IPC_AUTHKEY)
            except Exception:
                now = time.monotonic()
                fail_since = fail_since or now
                if self.start_core_if_missing and now - fail_since > 2.0 and now - last_start > 15.0:
                    last_start = now
                    from .launcher import start_core
                    start_core(wait=False)
                time.sleep(0.5)
                continue
            fail_since = None
            with self.lock:
                self.conn = conn
            self.linkChanged.emit(True)
            try:
                while not self.stopping:
                    self.received.emit(conn.recv())
            except Exception:
                pass
            with self.lock:
                self.conn = None
            try:
                conn.close()
            except Exception:
                pass
            if not self.stopping:
                self.linkChanged.emit(False)
                time.sleep(0.5)

    def send(self, msg):
        """Send a command to the recording process.

        Args:
            msg: The command, a dictionary with ``"cmd"`` and the arguments of that command.

        Returns:
            True if the command was sent. False if there is no connection or sending failed.
        """
        with self.lock:
            if self.conn is None:
                return False
            try:
                self.conn.send(msg)
                return True
            except Exception:
                return False

    def close(self):
        """Stop the background thread and close the connection."""
        self.stopping = True
        with self.lock:
            if self.conn is not None:
                try:
                    self.conn.close()
                except Exception:
                    pass


# ---------------------------------------------------------------- Recording window

class LiveWindow(FitOnShow, QtWidgets.QMainWindow):
    """The recording window: controls recording and shows the values as they are recorded.

    The window holds a :class:`PathBar` and a :class:`DataView`, the Recording and View toolbars, the menus and
    the status bar. Recording itself is done by the recording process (:mod:`phlog.core`). Through a
    :class:`CoreClient` the window sends it commands (start, stop, recording interval and mode, new file,
    calibration, command lines for the Pico 2) and shows the rows, the status and the notices that it sends.

    Recording continues when the window is closed or crashes. A window opened later asks the recording process
    for its state; if it is recording, the window reads the file recorded so far and then receives the later
    rows, so that no row is missing and none is shown twice. If the connection is lost while recording and the
    recording process turns out to have stopped, the window starts the recording again in a new file.

    Attributes:
        settings: The settings dictionary (see :mod:`phlog.config`).
        client: The :class:`CoreClient`.
        view: The :class:`DataView`.
        path_bar: The :class:`PathBar` under the toolbars.
        recording: True while the recording process is recording.
        status_rec: The last status received from the recording process.
        sync: How far the window is in step with the recording process: ``"none"`` (not connected),
            ``"hello"`` (connected, waiting for the state), ``"loading"`` (reading the file being recorded) or
            ``"live"`` (rows are shown as they arrive). Rows and notices of a new file are used only when
            ``"live"``.
        loaded_path: The path of the recording file whose rows are shown, or None.
        resume: The port to record from again if the recording process turns out to have stopped, set when
            the connection is lost while recording; otherwise None.
        viewers: The viewers opened from this window.
        cal_store: The calibration in use (``"active"``) and the calibration history (``"history"``), as
            received from the recording process.
        cal_needs: The result of the calibration check (:func:`phlog.calcheck.calibration_needs`), or None.
        calwin: The calibration window (:class:`phlog.calwindow.CalibrationWindow`), or None until it is first
            needed.
        last_ports: The last list of serial ports received from the recording process, or None.
        first_hello: True until the state of the recording process has been received for the first time.
        restarted: True if the launcher opened the window again after an abnormal exit.
        timer: The timer that redraws the view every :data:`REFRESH_MS`.
        ping_timer: The timer that every 5 s sends a ping and repeats the calibration check.
        port_combo: The Port box.
        interval_combo: The Interval box.
        mode_combo: The Mode box (average or decimate).
        start_btn: The button that starts or stops recording.
        follow_cb: The "Follow latest" check box.
        span_combo: The box with the span of "Follow latest".
        region_act: The "Select range" action (set by :func:`build_view_toolbar`).
    """

    def __init__(self, settings, restarted=False):
        """Build the window, start connecting to the recording process and start the timers.

        Args:
            settings: The settings dictionary (see :func:`phlog.config.load_settings`). The geometry of the
                window saved in it is restored.
            restarted: True if the launcher opened the window again after an abnormal exit (``--restarted``).
        """
        super().__init__()
        self.settings = settings
        self.recording = False
        self.status_rec = {}
        self.sync = "none"
        self.loaded_path = None
        self.resume = None
        self.viewers = []
        self.cal_store = {"active": None, "history": []}
        self.cal_needs = None
        self.calwin = None
        self.last_ports = None
        self.first_hello = True
        self.restarted = restarted
        self.resize(1550, 930)
        self.client = None
        self._build_ui()

        self.client = CoreClient()
        self.client.received.connect(self._on_msg)
        self.client.linkChanged.connect(self._on_link)
        self.client.start()

        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(REFRESH_MS)
        self.ping_timer = QtCore.QTimer(self)
        self.ping_timer.timeout.connect(self._slow_tick)
        self.ping_timer.start(5000)
        geo = settings.get("geometry")
        if geo:
            self.restoreGeometry(QtCore.QByteArray.fromBase64(geo.encode()))

    def _build_ui(self, store=None, breaks=None):
        """Build the contents of the window in the current language.

        The contents are the toolbars, the menus, the graphs, the right-hand panel and the status bar.

        Args:
            store: The :class:`phlog.widgets.DataStore` to show; None for a new, empty one. :meth:`retranslate`
                passes the rows that were shown.
            breaks: The times at which the calibration changed, belonging to ``store``.
        """
        self.setWindowTitle(f"pH-Tracy {__version__}  —  " + tr("pH logger (9618S direct)"))
        self.view = DataView(self.settings, live=True, store=store, breaks=breaks)
        self.view.followOff.connect(lambda: self.follow_cb.setChecked(False))
        self.view.settingsChanged.connect(lambda: save_settings(self.settings))
        self.view.log.command.connect(self._send_pico)
        self.view.panel.manualRange.connect(lambda: self.follow_cb.setChecked(False))
        self.view.calibrationRequested.connect(self.open_calibration)

        central = QtWidgets.QWidget()
        cl = QtWidgets.QVBoxLayout(central)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        self.path_bar = PathBar()
        cl.addWidget(self.path_bar)
        cl.addWidget(self.view, 1)
        self.setCentralWidget(central)
        self._update_path_bar()

        self._build_record_toolbar()
        self.addToolBarBreak()
        tb = build_view_toolbar(self, self.view, self.reset_x)
        self._build_follow(tb)
        self._build_menu()
        self._build_status()

    def retranslate(self):
        """Build the contents again after the language has changed.

        The data, the connection to the recording process and the state of the display are kept: the rows, the
        text of the log, the chosen port, "Follow latest", the selected range, the zoom and scroll position,
        the open tab and the selected change. A calibration window is built again too, with its measured
        points and a measurement in progress.
        """
        rec = self.recording
        vs = self.view.view_state()
        port_sel = self.port_combo.currentData()
        follow = self.follow_cb.isChecked()
        region_on = self.region_act.isChecked()
        log_text = self.view.log.text.toPlainText()
        store, breaks = self.view.store, list(self.view.breaks)
        # Take the state out of the calibration window first and detach the window (so that what is shown
        # partway through the rebuild does not stop a measurement).
        cal_state = None
        if self.calwin is not None:
            old = self.calwin
            cal_state = old.export_state()
            old.timer.stop()
            old.hide()
            old.deleteLater()
            self.calwin = None
        clear_window_ui(self)
        self._build_ui(store, breaks)
        self.view.log.text.setPlainText(log_text)
        self.view.log.text.moveCursor(QtGui.QTextCursor.MoveOperation.End)
        self._set_recording_ui(rec)
        if self.last_ports is not None:
            self._fill_ports(self.last_ports)
            i = self.port_combo.findData(port_sel)
            if i >= 0:   # also keep the choice of a port that recording has not started on yet
                self.port_combo.setCurrentIndex(i)
        if self.status_rec:
            self._apply_status(self.status_rec)
        self.follow_cb.setChecked(follow)
        if region_on:
            self.region_act.setChecked(True)
        self.view.dirty = True
        self.view.refresh()
        self.view.update_now()
        # Only while recording and following is the display moved to the latest data again. Otherwise the range
        # that was being looked at is kept.
        self.view.restore_view_state(vs, keep_x=not (follow and rec))
        if rec:
            self._apply_follow()
        self._update_cal_check()
        if cal_state is not None:
            self._ensure_calwin()
            self.calwin.import_state(cal_state)
            if cal_state["visible"]:
                self.calwin.show()

    # ---- Parts ----
    def _build_record_toolbar(self):
        """Build the Recording toolbar.

        It holds the port with "Refresh", the recording interval and the mode, the button that starts and stops
        recording, "New file", "Change folder…" and "pH calibration…".
        """
        tb = self.addToolBar(tr("Recording"))
        tb.setObjectName("record_toolbar")
        tb.setMovable(False)
        tb.addWidget(QtWidgets.QLabel(" " + tr("Port") + " "))
        self.port_combo = QtWidgets.QComboBox()
        self.port_combo.setMinimumContentsLength(22)
        self.port_combo.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        tb.addWidget(self.port_combo)
        act = tb.addAction(tr("Refresh"))
        act.setToolTip(tr("Reload the list of serial ports"))
        act.triggered.connect(lambda: self.client.send({"cmd": "ports"}))
        tb.addSeparator()
        tb.addWidget(QtWidgets.QLabel(" " + tr("Interval") + " "))
        self.interval_combo = QtWidgets.QComboBox()
        for s in INTERVALS_S:
            self.interval_combo.addItem(interval_label(s), float(s))
        tb.addWidget(self.interval_combo)
        tb.addWidget(QtWidgets.QLabel(" " + tr("Mode") + " "))
        self.mode_combo = QtWidgets.QComboBox()
        self.mode_combo.addItem(tr("Average (mean of the 0.1 s values)"), "average")
        self.mode_combo.addItem(tr("Decimate (last value of each interval)"), "decimate")
        tb.addWidget(self.mode_combo)
        self._set_rate_widgets(self.settings.get("interval_s", 0.1), self.settings.get("mode", "average"))
        self.interval_combo.currentIndexChanged.connect(self._rate_changed)
        self.mode_combo.currentIndexChanged.connect(self._rate_changed)
        tb.addSeparator()
        self.start_btn = QtWidgets.QPushButton()
        self.start_btn.setMinimumWidth(120)
        self.start_btn.clicked.connect(self._start_stop)
        tb.addWidget(self.start_btn)
        self.newfile_act = tb.addAction(tr("New file"))
        self.newfile_act.setToolTip(tr("Keep recording and write from the next row into a new file"))
        self.newfile_act.triggered.connect(lambda: self.client.send({"cmd": "new_file"}))
        self.folder_act = tb.addAction(tr("Change folder…"))
        self.folder_act.triggered.connect(self._choose_folder)
        tb.addSeparator()
        cal_btn = QtWidgets.QPushButton(tr("pH calibration…"))
        cal_btn.setStyleSheet("QPushButton{background:#1e5aa8;color:white;font-weight:bold;padding:4px 10px;}")
        cal_btn.clicked.connect(self.open_calibration)
        tb.addWidget(cal_btn)
        self._set_recording_ui(False)

    def _build_follow(self, tb):
        """Add "Follow latest", its span and "Open file (viewer)…" to the View toolbar.

        Args:
            tb: The View toolbar.
        """
        tb.addSeparator()
        self.follow_cb = QtWidgets.QCheckBox(tr("Follow latest"))
        self.follow_cb.setChecked(True)
        self.follow_cb.toggled.connect(lambda on: on and self._apply_follow())
        tb.addWidget(self.follow_cb)
        self.span_combo = QtWidgets.QComboBox()
        for s, lbl in SPANS:
            self.span_combo.addItem(tr(lbl), s)
        i = self.span_combo.findData(self.settings.get("follow_span_s", 600))
        self.span_combo.setCurrentIndex(i if i >= 0 else 2)
        self.span_combo.currentIndexChanged.connect(self._span_changed)
        tb.addWidget(self.span_combo)
        tb.addSeparator()
        act = tb.addAction(tr("Open file (viewer)…"))
        act.triggered.connect(self._open_viewer)

    def _build_menu(self):
        """Build the menus: File, View, Calibration, Language and Help."""
        m = self.menuBar().addMenu(tr("File"))
        a = m.addAction(tr("Open file (viewer)…"))
        a.setShortcut(QtGui.QKeySequence.StandardKey.Open)
        a.triggered.connect(self._open_viewer)
        a = m.addAction(tr("Open the current file in the viewer"))
        a.triggered.connect(lambda: self.loaded_path and self._open_viewer(self.loaded_path))
        a = m.addAction(tr("Open the data folder"))
        a.triggered.connect(lambda: open_folder_of(self.loaded_path or self.settings["data_dir"]))
        m.addSeparator()
        a = m.addAction(tr("Exit"))
        a.triggered.connect(self.close)
        m = self.menuBar().addMenu(tr("View"))
        self.reload_act = m.addAction(tr("On reopening, show the recording file from the start"))
        self.reload_act.setCheckable(True)
        self.reload_act.setChecked(bool(self.settings.get("reload_history", True)))
        self.reload_act.setToolTip(tr("When unchecked, only values received after reopening are shown (opens "
                                      "fast even for large files)"))
        self.reload_act.toggled.connect(lambda on: (self.settings.__setitem__("reload_history", bool(on)),
                                                    save_settings(self.settings)))
        m = self.menuBar().addMenu(tr("Calibration"))
        a = m.addAction(tr("pH calibration…"))
        a.triggered.connect(self.open_calibration)
        build_language_menu(self)
        build_help_menu(self)

    def _build_status(self):
        """Build the status bar.

        Its fields show the state of recording, the link to the Pico 2, the number of rows with the duration,
        and the PID of the recording process.
        """
        sb = self.statusBar()
        self.st_rec = QtWidgets.QLabel()
        self.st_link = QtWidgets.QLabel()
        self.st_rows = QtWidgets.QLabel()
        self.st_core = QtWidgets.QLabel()
        for w in (self.st_rec, self.st_link, self.st_rows, self.st_core):
            w.setContentsMargins(6, 0, 6, 0)
            sb.addPermanentWidget(w)
        self.st_rec.setText(tr("Connecting to the recording process…"))

    def _update_path_bar(self):
        """Show in the path bar the file being recorded, else the last file, else the data folder."""
        if self.recording and self.status_rec.get("path"):
            self.path_bar.set_path(self.status_rec["path"], tr("Recording to:"))
        elif self.status_rec.get("path"):
            self.path_bar.set_path(self.status_rec["path"], tr("Last file:"))
        else:
            self.path_bar.set_path(self.settings["data_dir"], tr("Data folder:"))

    # ---- Recording controls ----
    def _set_rate_widgets(self, interval_s, mode):
        """Set the Interval and Mode boxes without triggering :meth:`_rate_changed`.

        An interval that is not in the list selects the nearest one. The Mode box is enabled only for intervals
        longer than 0.1 s. The interval is also passed to the judgement settings tab.

        Args:
            interval_s: The recording interval [s].
            mode: ``"average"`` or ``"decimate"``; anything else selects the first mode (average).
        """
        for w in (self.interval_combo, self.mode_combo):
            w.blockSignals(True)
        i = self.interval_combo.findData(float(interval_s))
        if i < 0:
            i = min(range(len(INTERVALS_S)), key=lambda k: abs(INTERVALS_S[k] - float(interval_s)))
        self.interval_combo.setCurrentIndex(i)
        j = self.mode_combo.findData(mode)
        self.mode_combo.setCurrentIndex(j if j >= 0 else 0)
        self.mode_combo.setEnabled(self.interval_combo.currentData() > 0.1 + 1e-9)
        for w in (self.interval_combo, self.mode_combo):
            w.blockSignals(False)
        self.view.stab.set_interval(self.interval_combo.currentData())

    def _rate_changed(self):
        """Handle a change of the recording interval or the mode.

        The choice is saved in the settings and, while recording, sent to the recording process.
        """
        iv = self.interval_combo.currentData()
        mode = self.mode_combo.currentData()
        self.mode_combo.setEnabled(iv > 0.1 + 1e-9)
        self.settings["interval_s"] = iv
        self.settings["mode"] = mode
        save_settings(self.settings)
        self.view.stab.set_interval(iv)
        if self.recording:
            self.client.send({"cmd": "rate", "interval_s": iv, "mode": mode})

    def _ask(self, title, text, yes, no):
        """Ask a question in a message box with two buttons.

        Args:
            title: The title of the box.
            text: The question.
            yes: The text of the button that accepts.
            no: The text of the button that rejects.

        Returns:
            True if the ``yes`` button was pressed.
        """
        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle(title)
        box.setText(text)
        b_yes = box.addButton(yes, QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        box.addButton(no, QtWidgets.QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() is b_yes

    def _start_stop(self):
        """Handle the button that starts and stops recording.

        While recording, recording is stopped after the user has confirmed. Otherwise the chosen port is saved
        in the settings and recording starts on it.
        """
        if self.recording:
            if self._ask(tr("Stop recording"), tr("Stop recording?"), tr("Stop"), tr("Continue")):
                self.resume = None   # stopped by the user: do not resume on our own after reconnecting
                self.client.send({"cmd": "stop"})
            return
        port = self.port_combo.currentData() or "AUTO"
        self.settings["port"] = port
        save_settings(self.settings)
        self._send_start(port)

    def _send_start(self, port):
        """Tell the recording process to start recording.

        The data folder, the recording interval and the mode are sent with the command. If there is no
        connection, the status bar says so.

        Args:
            port: The name of the serial port, ``"AUTO"`` to find the Pico 2, or
                :data:`phlog.config.SIM_PORT` for the simulated Pico.
        """
        ok = self.client.send({"cmd": "start", "port": port, "folder": self.settings["data_dir"],
                               "interval_s": self.interval_combo.currentData(),
                               "mode": self.mode_combo.currentData()})
        if not ok:
            self.statusBar().showMessage(tr("Not connected to the recording process"), 5000)

    def _choose_folder(self):
        """Let the user choose the data folder and save the choice.

        While recording, the new folder is used from the next recording; the current recording keeps its file.
        """
        d = QtWidgets.QFileDialog.getExistingDirectory(self, tr("Data folder"), self.settings["data_dir"])
        if d:
            self.settings["data_dir"] = d
            save_settings(self.settings)
            self._update_path_bar()
            if self.recording:
                self.statusBar().showMessage(tr("The new folder is used from the next recording (the "
                        "current one keeps its file until stopped)"), 8000)

    def _send_pico(self, text):
        """Send a command line to the Pico 2 through the recording process and note it in the log.

        If there is no connection, the log says so instead.

        Args:
            text: The command line, for example ``show``.
        """
        if not self.client.send({"cmd": "pico", "text": text}):
            self.view.log.add(tr("[Window] Not connected to the recording process"))
        else:
            self.view.log.add(f"> {text}")

    def _set_recording_ui(self, rec):
        """Switch the controls between recording and stopped.

        The start/stop button changes its text and colour, the Port box is disabled while recording, "New file"
        is enabled only while recording, and the calibration window is told.

        Args:
            rec: True while recording.
        """
        self.recording = rec
        self.start_btn.setText(tr("■ Stop recording") if rec else tr("● Start recording"))
        self.start_btn.setStyleSheet(
            "QPushButton{background:#c62828;color:white;font-weight:bold;padding:4px 10px;}" if rec else
            "QPushButton{background:#2e7d32;color:white;font-weight:bold;padding:4px 10px;}")
        self.port_combo.setEnabled(not rec)
        self.newfile_act.setEnabled(rec)
        if self.calwin:
            self.calwin.set_recording(rec)

    # ---- Calibration ----
    def open_calibration(self):
        """Open the calibration window and bring it to the front."""
        self._ensure_calwin()
        self.calwin.show()
        self.calwin.raise_()
        self.calwin.activateWindow()

    def _ensure_calwin(self):
        """Create the calibration window if there is none yet.

        Its signals are connected to the commands for the recording process (``set_cal``, ``use_cal``,
        ``cal_option``, ``cal_flag`` and command lines for the Pico 2) and to the calibration check. The window
        is given the calibration in use with the history, the state of recording and the result of the
        calibration check.
        """
        if self.calwin is None:
            from .calwindow import CalibrationWindow
            self.calwin = CalibrationWindow(self.settings)
            self.calwin.applyCal.connect(lambda cal: self._send_cal({"cmd": "set_cal", "cal": cal}))
            self.calwin.useCal.connect(lambda cid: self._send_cal(
                {"cmd": "use_cal", "id": cid, "t_fallback": self.settings.get("cal_t_fallback", 25.0)}))
            self.calwin.optionChanged.connect(lambda t: self.client.send({"cmd": "cal_option", "t_fallback": t}))
            self.calwin.calFlag.connect(lambda cid, ex: self._send_cal({"cmd": "cal_flag", "id": cid, "exclude": ex}))
            self.calwin.picoCommand.connect(self._send_pico)
            self.calwin.checkOptionsChanged.connect(self._update_cal_check)
            self.calwin.set_store(self.cal_store)
            self.calwin.set_recording(self.recording)
            self.calwin.set_needs(self.cal_needs)

    def _send_cal(self, msg):
        """Send a calibration command to the recording process.

        If there is no connection, the calibration window is told that the calibration was not applied (it
        keeps the measured points) and a message box is shown.

        Args:
            msg: The command dictionary.
        """
        if not self.client.send(msg):
            if self.calwin:
                self.calwin.apply_failed(tr("Not connected to the recording process"))
            QtWidgets.QMessageBox.warning(self, tr("pH calibration"), tr("Not connected to the recording process"))

    def _set_cal_store(self, store):
        """Take over the calibration in use and the calibration history sent by the recording process.

        If the calibration in use has changed while rows are shown live, the judgement starts again from the
        next row (:meth:`DataView.cal_break`). The calibration window and the calibration check are updated.

        Args:
            store: A dictionary with ``"active"`` (the calibration in use) and ``"history"``.
        """
        old = self.cal_store.get("active") or {}
        new = store.get("active") or {}
        if self.sync == "live" and (old.get("id"), old.get("applied"), old.get("e0"), old.get("k25")) != \
                (new.get("id"), new.get("applied"), new.get("e0"), new.get("k25")):
            self.view.cal_break()
        self.cal_store = {"active": store.get("active"), "history": store.get("history", [])}
        if self.calwin:
            self.calwin.set_store(self.cal_store)
        self._update_cal_check()

    # ---- Calibration check (whether calibration is needed) ----
    def _sample_ranges(self):
        """Return the ranges of pH and temperature measured recently (their 5 % to 95 % values).

        The time around calibration measurements is left out: from 600 s before to 120 s after each point of
        the calibration history and of the calibration in progress, and everything from 60 s before the start
        of a measurement that is running. "Recently" is the last ``recent_hours`` hours of the rows shown
        (setting ``cal_check``, 6 h by default). The pH is the temperature-compensated pH.

        Returns:
            A dictionary with ``"ph"`` and ``"t"``, each a ``(low, high)`` pair; a quantity with fewer than 50
            values is left out. None if there are fewer than 50 rows or no quantity has enough values.
        """
        st = self.view.store
        if st.n < 50:
            return None
        hours = float((self.settings.get("cal_check") or {}).get("recent_hours", 6.0))
        # Cut out the recent part first and examine only that (marking every calibration point over the whole
        # of a long recording is slow).
        i0 = int(np.searchsorted(st.t, st.t[-1] - hours * 3600.0, side="left"))
        t = st.t[i0:]
        m = np.ones(len(t), dtype=bool)
        times = [p.get("time") for h in self.cal_store.get("history", []) for p in h.get("points", [])]
        if self.calwin:
            times += [p.get("time") for p in self.calwin.points]
            if self.calwin.meas is not None:
                m &= t < self.calwin.meas["t_start"] - 60.0
        for te in times:
            if te and t[0] - 120.0 < te < t[-1] + 600.0:
                m &= ~((t > te - 600.0) & (t < te + 120.0))
        out = {}
        for key, col in (("ph", "pH_TC"), ("t", "T_C")):
            v = st.col(col)[i0:][m]
            v = v[~np.isnan(v)]
            if len(v) >= 50:
                out[key] = (float(np.percentile(v, 5)), float(np.percentile(v, 95)))
        return out or None

    def _update_cal_check(self):
        """Run the calibration check and show its result.

        The check (:func:`phlog.calcheck.calibration_needs`) uses the calibration in use, the history, the
        favourite buffers and the recently measured ranges. The calibrated pH and the date of the calibration
        are updated. The line under the latest values shows "Calibration needed" with the first reason, or
        else the summary of the calibration and when the next calibration is due. The calibration window gets
        the result too. If the check fails, the error is logged and the result is None.
        """
        try:
            opts = dict(self.settings.get("cal_check") or {})
            self.cal_needs = calibration_needs(self.cal_store.get("active"), self.cal_store.get("history", []),
                                               self.settings.get("cal_favorites", []), time.time(),
                                               self._sample_ranges(), opts)
        except Exception:
            log.exception("calibration check")
            self.cal_needs = None
        n = self.cal_needs
        max_days = float(dict(DEFAULT_OPTS, **(self.settings.get("cal_check") or {}))["max_days"])
        self.view.set_cal_status(self.cal_store.get("active"), max_days)
        if n and n["needed"]:
            from .calwindow import render_msg
            first = render_msg(n["reasons"][0]) if n["reasons"] else ""
            more = len(n["reasons"]) - 1
            self.view.set_cal_info("⚠ " + tr("Calibration needed") + ": " + first +
                                   (tr(" (and {n} more)", n=more) if more > 0 else ""), warn=True)
        else:
            text = cal_summary(self.cal_store.get("active"))
            if n and n.get("next_due"):
                text += "  " + tr("(next calibration due in {left})", left=fmt_duration(max(0.0, n["next_due"] - time.time())))
            self.view.set_cal_info(text)
        if self.calwin:
            self.calwin.set_needs(n)

    # ---- Notices from the recording process ----
    def _on_link(self, up):
        """Handle the connection to the recording process being made or lost.

        When it is made, the window asks for the state (``hello``) and for the list of ports. When it is lost,
        the status bar and the log say so; if it was lost while recording, the window also remembers the port,
        so that it can start recording again if the recording process turns out to have stopped.

        Args:
            up: True if the connection was made, False if it was lost.
        """
        if up:
            self.sync = "hello"
            self.client.send({"cmd": "hello"})
            self.client.send({"cmd": "ports"})
        else:
            self.sync = "none"
            if self.recording:
                self.resume = self.settings.get("port") or "AUTO"
            self.st_rec.setText("<b style='color:#c62828'>" + tr("Lost the recording process. "
                    "Reconnecting…") + "</b>")
            self.view.log.add(tr("[Window] Lost the connection to the recording process"))

    def _msg_text(self, m):
        """Return the text of a notice from the recording process in the current language.

        Args:
            m: The message. A notice to translate carries ``"key"`` (the English text) and ``"args"``; text
                that is not translated, such as a reply of the Pico 2, is in ``"text"``.

        Returns:
            The text to show.
        """
        if "key" in m:
            from .calwindow import render_msg
            return render_msg({"key": m["key"], "args": m.get("args")})
        return m.get("text", "")

    def _on_msg(self, m):
        """Handle a message from the recording process.

        The ``"type"`` of the message decides what is done:

        - ``"rows"``: new rows; added to the view and passed to the calibration window (only when ``sync`` is
          ``"live"``).
        - ``"status"``: the state of recording (see :meth:`_apply_status`).
        - ``"msg"``: a notice for the log.
        - ``"file"``: a new file has started; the view is emptied and follows the latest data (only when
          ``sync`` is ``"live"``).
        - ``"hello"``: the state sent after connecting (see :meth:`_on_hello`).
        - ``"cal"``: the calibration in use and the history (see :meth:`_set_cal_store`).
        - ``"ports"``: the list of serial ports (see :meth:`_fill_ports`).
        - ``"error"``: a command failed; shown in the log and the status bar and passed to the calibration
          window.

        An exception raised while handling a message is logged and not passed on.

        Args:
            m: The message dictionary.
        """
        try:
            kind = m.get("type")
            if kind == "rows":
                if self.sync == "live":
                    self.view.append(m["rows"])
                    if self.calwin:
                        self.calwin.on_rows(m["rows"])
            elif kind == "status":
                self._apply_status(m)
            elif kind == "msg":
                self.view.log.add(self._msg_text(m), m.get("epoch"))
            elif kind == "file":
                if self.sync == "live":
                    self.loaded_path = m["path"]
                    self.view.clear(m["path"])
                    self.view.log.add(tr("[Recording] File {path}", path=m["path"]))
                    if not self.follow_cb.isChecked():
                        self.follow_cb.setChecked(True)   # follow the latest data so that the new recording is seen
            elif kind == "hello":
                self._on_hello(m)
            elif kind == "cal":
                self._set_cal_store(m)
            elif kind == "ports":
                self._fill_ports(m["ports"])
            elif kind == "error":
                text = self._msg_text(m)
                self.view.log.add(tr("[Error] {text}", text=text))
                self.statusBar().showMessage(text, 8000)
                if self.calwin:
                    # If a calibration has just been sent, tell the user and keep the measured points.
                    self.calwin.apply_failed(text)
        except Exception:
            log.exception("message %r", m.get("type"))

    def _on_hello(self, m):
        """Handle the state that the recording process sends after the window has connected.

        The log is filled with the notices kept by the recording process, and the status and the calibration
        are taken over. If the recording process is recording, the file being recorded is read and the display
        resumes (:meth:`_load_current`). Otherwise the window subscribes to the rows of the next recording; if
        the connection had been lost while recording, the recording is started again in a new file.

        Args:
            m: The message, with ``"status"``, ``"msgs"`` (the notices) and ``"cal"``.
        """
        self.view.log.text.clear()
        for x in m.get("msgs", []):
            self.view.log.add(self._msg_text(x), x.get("epoch"))
        st = m["status"]
        self._apply_status(st)
        if "cal" in m:
            self._set_cal_store(m["cal"])
        pid = st.get("core_pid")
        if st.get("recording") and st.get("path"):
            # Recording had gone on: clear the mark for resuming (so that recording is not started on its own
            # when it is stopped later).
            self.resume = None
            self.view.log.add(tr("[Window] The recording process (PID {pid}) is recording. Resuming the "
                                 "display.", pid=pid))
            self._load_current(st["path"])
        else:
            self.view.log.add(tr("[Window] Connected to the recording process (PID {pid}) (not recording).", pid=pid))
            self.client.send({"cmd": "subscribe", "path": None, "since": -1})
            self.sync = "live"
            if self.resume:
                port, self.resume = self.resume, None
                self.view.log.add(tr("[Window] The recording process had stopped; restarting the recording (new "
                                     "file)"))
                self._send_start(port)
        self.first_hello = False

    def _load_current(self, path):
        """Show the file that is being recorded and subscribe to the rows that follow it.

        The file is read from the start, and the recording process is asked for the rows after the last row
        read, so that no row is missing and none comes twice. With "On reopening, show the recording file from
        the start" unticked (setting ``reload_history``), the file is not read and only rows recorded from now
        on are shown. If the file cannot be read, the log says so and the view starts empty.

        Args:
            path: The path of the file being recorded.
        """
        self.sync = "loading"
        since = -1.0
        if not self.settings.get("reload_history", True):
            self.view.clear(path)
            self.loaded_path = path
            self.client.send({"cmd": "subscribe", "path": path, "since": 1e300})
            self.sync = "live"
            self.view.log.add(tr("[Window] Showing only values received after reopening."))
            return
        QtWidgets.QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            res = read_data_file(path)
            data = res["data"]
            if len(data["epoch"]):
                self.view.load(data, path, cal_breaks(res["comments"]))
                # The times in the file are rounded to 1 ms. Allow for a time that the rounding made smaller, so
                # that the same row is not received once more.
                since = float(data["elapsed_s"][-1]) + 6e-4
            else:
                self.view.clear(path)
        except Exception as e:
            log.exception("load %s", path)
            self.view.log.add(tr("[Window] Cannot read the recording file: {err}", err=e))
            self.view.clear(path)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.loaded_path = path
        self.client.send({"cmd": "subscribe", "path": path, "since": since})
        self.sync = "live"
        self._apply_follow()

    def _fill_ports(self, ports):
        """Fill the Port box with the serial ports found by the recording process.

        The first entry is "Auto (find Pico 2)". The port chosen before (or the one saved in the settings)
        stays selected; if it is not in the list, the first port marked as a Pico is selected, else "Auto".

        Args:
            ports: A list of dictionaries with ``"device"`` (the port name), ``"description"`` and ``"pico"``
                (True if the port is a Pico).
        """
        self.last_ports = ports
        cur = self.port_combo.currentData() or self.settings.get("port", "")
        self.port_combo.blockSignals(True)
        self.port_combo.clear()
        self.port_combo.addItem(tr("Auto (find Pico 2)"), "AUTO")
        for p in ports:
            if p["device"] == SIM_PORT:
                label = f"SIM  {tr('Simulated data (try without a Pico)')}"
            else:
                label = f"{p['device']}  {p['description']}"
            if p["pico"]:
                label += "  ← Pico"
            self.port_combo.addItem(label, p["device"])
        i = self.port_combo.findData(cur)
        if i < 0:
            i = next((k for k in range(self.port_combo.count())
                      if "← Pico" in self.port_combo.itemText(k)), 0)
        self.port_combo.setCurrentIndex(i)
        self.port_combo.blockSignals(False)

    def _apply_status(self, st):
        """Show a status sent by the recording process.

        The controls are switched between recording and stopped. While recording, the Interval and Mode boxes
        are set to the values in use, and the status bar shows whether data is arriving from the Pico 2
        (receiving, no data arriving, or not connected), the number of rows and the duration; an error of the
        recording is shown for 3 s. When stopped, the status bar shows the number of rows of the last file.
        The path bar is updated.

        Args:
            st: The status dictionary (see :meth:`phlog.core.Core.status`).
        """
        self.status_rec = st
        rec = bool(st.get("recording"))
        if rec != self.recording:
            self._set_recording_ui(rec)
        self.st_core.setText(tr("Recording process PID {pid}", pid=st.get("core_pid", "?")))
        if rec:
            self._set_rate_widgets(st.get("interval_s", 0.1), st.get("mode", "average"))
            self.st_rec.setText("<b style='color:#c62828'>" + tr("● Recording") + "</b>")
            if st.get("link"):
                self.st_link.setText("<span style='color:#2e7d32'>" + tr("Receiving ({port})", port=st.get("port_open", "")) + "</span>")
            elif st.get("connected"):
                self.st_link.setText("<b style='color:#e65100'>" + tr("No data arriving") + "</b>")
            else:
                self.st_link.setText("<b style='color:#c62828'>" + tr("Pico 2 not connected") + "</b>")
            start = st.get("start_epoch") or time.time()
            self.st_rows.setText(tr("{rows} rows  {dur}", rows=st.get("rows", 0), dur=fmt_duration(time.time() - start)))
            if st.get("error"):
                self.statusBar().showMessage(tr_obj(st["error"]), 3000)
        else:
            self.st_rec.setText(tr("Stopped"))
            self.st_link.setText("")
            self.st_rows.setText(tr("Last {rows} rows", rows=st.get("rows", 0)) if st.get("path") else "")
        self._update_path_bar()

    # ---- Display ----
    def reset_x(self):
        """Reset the X axis.

        While recording, the graphs go back to following the latest data; while stopped, they show the whole
        recording. Without data, the status bar says that there is nothing to show yet.
        """
        if not self.view.store.n:
            self.statusBar().showMessage(tr("No data to show yet"), 4000)
            return
        if self.recording:
            if self.follow_cb.isChecked():
                self._apply_follow()
            else:
                self.follow_cb.setChecked(True)
        else:
            self.view.panel.follow(None)

    def _span_changed(self):
        """Handle a new span of "Follow latest": save it, turn following on and show that span."""
        self.settings["follow_span_s"] = self.span_combo.currentData()
        save_settings(self.settings)
        self.follow_cb.setChecked(True)
        self._apply_follow()

    def _apply_follow(self):
        """Show the latest data over the chosen span, if "Follow latest" is on and there is data."""
        if self.follow_cb.isChecked() and self.view.store.n:
            self.view.panel.follow(self.span_combo.currentData())

    def _tick(self):
        """Redraw the view if rows have arrived (called every :data:`REFRESH_MS`)."""
        if self.view.dirty:
            self.view.refresh()
            self.view.update_now()
            self._apply_follow()

    def _slow_tick(self):
        """Send a ping to the recording process and repeat the calibration check (called every 5 s)."""
        self.client.send({"cmd": "ping"})
        self._update_cal_check()

    def _open_viewer(self, path=None):
        """Open a saved file in a new viewer window.

        Args:
            path: The file to open. Without one, the user is asked with a file dialog.
        """
        if not path:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(
                self, tr("Open a recorded file"), self.settings["data_dir"],
                tr("CSV / logs (*.csv *.log *.txt);;All (*)"))
        if path:
            w = ViewerWindow(self.settings, path)
            w.show()
            self.viewers = [v for v in self.viewers if v.isVisible()] + [w]

    def closeEvent(self, ev):
        """Handle the closing of the window.

        While recording, the user is asked whether to close the window only (recording continues in the
        recording process), to stop recording and close, or to cancel. When recording has been stopped or was
        not running, the recording process is told to exit if it is idle. The geometry of the window and the
        settings are saved, and the calibration window and the viewers opened from this window are closed.

        Args:
            ev: The close event. It is ignored if the user cancels.
        """
        if self.recording:
            box = QtWidgets.QMessageBox(self)
            box.setWindowTitle(tr("Exit"))
            box.setText(tr("Recording is in progress. What do you want to do?"))
            box.setInformativeText(tr("With \"Close the window only\", recording continues in the background. "
                                      "Start pH-Tracy again (start_logger) to find the recording process and resume "
                                      "the display."))
            keep = box.addButton(tr("Close the window only (keep recording)"), QtWidgets.QMessageBox.ButtonRole.AcceptRole)
            stop = box.addButton(tr("Stop recording and close"), QtWidgets.QMessageBox.ButtonRole.DestructiveRole)
            box.addButton(tr("Cancel"), QtWidgets.QMessageBox.ButtonRole.RejectRole)
            box.exec()
            clicked = box.clickedButton()
            if clicked not in (keep, stop):
                ev.ignore()
                return
            if clicked is stop:
                self.client.send({"cmd": "stop"})
                self.client.send({"cmd": "shutdown", "only_if_idle": True})
        else:
            self.client.send({"cmd": "shutdown", "only_if_idle": True})
        self.settings["geometry"] = bytes(self.saveGeometry().toBase64()).decode()
        save_settings(self.settings)
        self.timer.stop()
        QtCore.QTimer.singleShot(200, self.client.close)
        if self.calwin:
            self.calwin.close()
        for v in self.viewers:
            v.close()
        ev.accept()


# ---------------------------------------------------------------- Viewer

class ViewerWindow(FitOnShow, QtWidgets.QMainWindow):
    """The viewer: shows a saved file with the same display as the recording window.

    Range selection, the statistics, the traffic light, the list of changes and the display reset work as in
    the recording window. With a range selected, the traffic light shows the judgement at the right edge of the
    range. A file is opened with the file dialog or by dropping it onto the window; "Reload" reads the file
    again, which brings a file that is still being recorded up to now. Besides the files of this program, the
    viewer opens legacy data files written by pre-release versions and logs of the raw firmware output (see
    :func:`phlog.protocol.read_data_file`).

    Attributes:
        settings: The settings dictionary (see :mod:`phlog.config`).
        path: The path of the open file, or None.
        standalone: True if the viewer runs in a process of its own (``--view``); False if it was opened from
            the recording window.
        view: The :class:`DataView`.
        path_bar: The :class:`PathBar` under the toolbars.
        info: The label in the status bar with the number of rows, the period and the kind of file.
        region_act: The "Select range" action (set by :func:`build_view_toolbar`).
    """

    def __init__(self, settings, path=None, standalone=False):
        """Build the window and, if a file is given, open it once the event loop runs.

        Args:
            settings: The settings dictionary.
            path: A file to open, or None to start without a file.
            standalone: True if the viewer runs in a process of its own (``--view``).
        """
        super().__init__()
        self.settings = settings
        self.path = None
        self._res = None
        self.standalone = standalone
        self.resize(1550, 930)
        self.setAcceptDrops(True)
        self._build_ui()
        if path:
            QtCore.QTimer.singleShot(0, lambda: self.open(path))

    def _build_ui(self, store=None, breaks=None):
        """Build the contents of the window in the current language.

        The contents are the path bar, the view, the File toolbar ("Open…" and "Reload"), the View toolbar,
        the Language and Help menus and the status bar.

        Args:
            store: The :class:`phlog.widgets.DataStore` to show; None for a new, empty one. :meth:`retranslate`
                passes the rows that were shown.
            breaks: The times at which the calibration changed, belonging to ``store``.
        """
        self.view = DataView(self.settings, live=False, store=store, breaks=breaks)
        self.view.settingsChanged.connect(lambda: save_settings(self.settings))
        central = QtWidgets.QWidget()
        cl = QtWidgets.QVBoxLayout(central)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        self.path_bar = PathBar()
        self.path_bar.set_path("", tr("File:"))
        cl.addWidget(self.path_bar)
        cl.addWidget(self.view, 1)
        self.setCentralWidget(central)

        tb = self.addToolBar(tr("File"))
        tb.setMovable(False)
        a = tb.addAction(tr("Open…"))
        a.setShortcut(QtGui.QKeySequence.StandardKey.Open)
        a.triggered.connect(self.open_dialog)
        a = tb.addAction(tr("Reload"))
        a.setShortcut(QtGui.QKeySequence.StandardKey.Refresh)
        a.setToolTip(tr("For a file being recorded, reloads up to now"))
        a.triggered.connect(lambda: self.path and self.open(self.path))
        self.addToolBarBreak()
        build_view_toolbar(self, self.view, lambda: self.view.panel.follow(None))
        build_language_menu(self)
        build_help_menu(self)
        self.info = QtWidgets.QLabel("")
        self.statusBar().addPermanentWidget(self.info)
        self._title()

    def retranslate(self):
        """Build the contents again after the language has changed.

        The loaded data and the state of the display (the selected range, the zoom and scroll position, the
        open tab and the selected change) are kept.
        """
        vs = self.view.view_state()
        region_on = self.region_act.isChecked()
        store, breaks = self.view.store, list(self.view.breaks)
        clear_window_ui(self)
        self._build_ui(store if self._res else None, breaks)
        if self._res is not None:
            self.view.dirty = True
            self.view.refresh()
            self.view.update_now()
            self._after_load(self._res)
            if region_on:
                self.region_act.setChecked(True)
            self.view.restore_view_state(vs)

    def _title(self):
        """Set the title of the window: the name of the open file and the program version."""
        name = Path(self.path).name if self.path else tr("(no file)")
        self.setWindowTitle(tr("Viewer") + f"  {name}  —  pH-Tracy {__version__}")

    def open_dialog(self):
        """Ask the user for a file with a file dialog and open it."""
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, tr("Open a recorded file"), self.settings.get("data_dir", ""),
            tr("CSV / logs (*.csv *.log *.txt);;All (*)"))
        if path:
            self.open(path)

    def open(self, path):
        """Read a file and show it.

        The file is read with :func:`phlog.protocol.read_data_file`. A selected range stays where it was. If
        the file cannot be read, a message box says so and the window goes on showing what it showed.

        Args:
            path: The path of the file.
        """
        QtWidgets.QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            res = read_data_file(path)
        except Exception as e:
            QtWidgets.QApplication.restoreOverrideCursor()
            QtWidgets.QMessageBox.warning(self, tr("Cannot open"), f"{path}\n\n{e}")
            return
        try:
            self.path = str(path)
            self._res = res
            region = self.view.panel.region()
            data = res["data"]
            if len(data["epoch"]):
                self.view.load(data, self.path, cal_breaks(res["comments"]))
            else:
                self.view.clear(self.path)
            self.view.update_now()
            self._after_load(res)
            if region and self.region_act.isChecked():
                self.view.panel.set_region(True, region)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

    def _after_load(self, res):
        """Show the information of the loaded file in the right-hand panel and the status bar.

        The information is the notes of the file (in the log tab), the number of calibrations noted in it, the
        number of rows, the period covered and the kind of file. The recording interval of the file is passed
        to the judgement settings tab, and the path bar and the title of the window are updated.

        Args:
            res: The result of :func:`phlog.protocol.read_data_file`.
        """
        data = res["data"]
        self.view.log.text.clear()
        cal_lines = []
        for epoch, text in res["comments"]:
            self.view.log.add(text, epoch if epoch == epoch else None)
            # A note that a calibration was used (the theoretical values and the explanation in the header are
            # not counted).
            if text.startswith("calibration id="):
                cal_lines.append(text)
        meta = res["meta"]
        t = data["epoch"]
        n = len(t)
        span = (f"{fmt_clock(t[0], date=True, digits=0)} – {fmt_clock(t[-1], digits=0)} ({fmt_duration(t[-1] - t[0])})"
                if n else "")
        if res["format"] == "firmware":
            kind = tr("Firmware output (time estimated from the file's modified time; pH computed without "
                      "calibration)")
        elif res["format"] == "phlog1":
            kind = tr("Legacy file format (compensated / uncompensated pH computed without calibration)")
        else:
            mode = meta.get("mode")
            kind = tr("Interval {iv} s, {mode}", iv=meta.get("interval_s", "?"),
                      mode=tr("Mean") if mode == "average" else tr("decimate") if mode else "?")
        if res["format"] == "phlog":
            self.view.set_cal_info(tr("Calibrations in this file: {n} (listed in the log tab)", n=len(cal_lines)) if cal_lines
                                   else tr("Calibrations in this file: none"))
        else:
            self.view.set_cal_info("")
        self.path_bar.set_path(self.path, tr("File:"))
        self.info.setText(tr("{n} rows", n=n) + f"   {span}   {kind}")
        iv = float(meta.get("interval_s", "0.1")) if res["format"] == "phlog" else 0.1
        self.view.stab.set_interval(iv)
        self._title()

    def dragEnterEvent(self, ev):
        """Accept a drag that carries files.

        Args:
            ev: The drag event.
        """
        if ev.mimeData().hasUrls():
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        """Open the first of the files dropped onto the window.

        Args:
            ev: The drop event.
        """
        urls = ev.mimeData().urls()
        if urls:
            self.open(urls[0].toLocalFile())


# ---------------------------------------------------------------- Start-up

def _setup_logging():
    """Send the log to ``logs/gui.log`` and report exceptions that nothing handles.

    The log file rotates at 1 MB, with 3 old files kept. An unhandled exception is written to the log with its
    traceback, and the status bar of the first visible main window says that an internal error happened in the
    window and that recording is not affected.
    """
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(LOG_DIR / "gui.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    root = logging.getLogger()
    root.addHandler(h)
    root.setLevel(logging.INFO)

    def hook(et, e, tb):
        log.error("unhandled\n%s", "".join(traceback.format_exception(et, e, tb)))
        app = QtWidgets.QApplication.instance()
        if app:
            for w in app.topLevelWidgets():
                if isinstance(w, QtWidgets.QMainWindow) and w.isVisible():
                    w.statusBar().showMessage(tr("Internal window error (recording is not "
                            "affected; see logs/gui.log): {err}", err=e), 15000)
                    break
    sys.excepthook = hook


def main(argv=None):
    """Run the window process: the recording window, or the viewer with ``--view``.

    The settings are loaded, the display language and the font of the application are set, the window is shown
    and the Qt event loop runs until the window is closed. The settings are saved at the end. A viewer in a
    process of its own saves only the settings in :data:`phlog.config.VIEWER_KEYS`.

    Args:
        argv: The command-line arguments without the program name; ``sys.argv[1:]`` when None.
            ``--view [FILE]`` opens the viewer, with the file if one is given, in place of the recording
            window. ``--restarted`` is passed by the launcher when it opens the window again after an abnormal
            exit.

    Returns:
        The exit code of the Qt event loop.
    """
    argv = sys.argv[1:] if argv is None else argv
    ap = argparse.ArgumentParser()
    ap.add_argument("--view", nargs="?", const="", default=None, help="open as the viewer (the file name is optional)")
    ap.add_argument("--restarted", action="store_true")
    args = ap.parse_args(argv)
    _setup_logging()
    settings = load_settings()
    set_language(settings.get("language", DEFAULT_LANGUAGE))
    app = QtWidgets.QApplication(sys.argv[:1])
    app.setApplicationName("pH-Tracy")
    apply_app_font()
    if args.view is not None:
        settings["_save_only"] = VIEWER_KEYS   # do not overwrite settings saved by the logger with an old copy
        w = ViewerWindow(settings, args.view or None, standalone=True)
    else:
        w = LiveWindow(settings, restarted=args.restarted)
    w.show()
    rc = app.exec()
    save_settings(settings)
    return rc


if __name__ == "__main__":
    sys.exit(main())
