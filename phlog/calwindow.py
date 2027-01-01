# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""pH calibration window (tabs: Calibration, Buffers, History, Temperature / settings).

The window is :class:`CalibrationWindow`. It belongs to the window process (:mod:`phlog.gui`), which passes it the
recorded rows, the calibration store and the calibration check, and forwards its signals to the recording process.

- Pressing a favourite buffer button starts a measurement with that buffer. When the voltage is stable (it stays
  within the ± band of the "Voltage E" judgement settings for the set number of seconds, and its slope is small
  too), the value is taken automatically. "Accept now" takes the value by hand.
- A buffer with any pH can be used as well (the user chooses whether to add it to the favourites).
- A well-known set of buffers can be loaded into the favourites in one step. For a buffer with a table, the pH at
  the temperature of the measurement is used.
- "Use this calibration" sends the calibration to the recording process. The recording process saves it in the
  history and uses it for the pH calculation from the next row.
- Calibration method: standard (one temperature) or temperature calibration (buffers at other temperatures are
  measured too, and the temperature coefficient of the voltage at pH 7 is fitted as well).
- Buffer health: the deviation and the degradation of each buffer are found from the history, and a value that
  differs from the usual one is reported (:mod:`phlog.calcheck`).
- Calibration check: whether calibration is needed, and the buffers to measure (with temperature ranges), are
  shown at the top of the window.
- The "Temperature / settings" tab holds the thermistor calibration (commands to the Pico 2), the temperature
  used when the thermistor gives no value, and the settings of the calibration check.

The module-level functions format buffer names (:func:`fav_title`, :func:`buf_label`), translate messages
(:func:`render_msg`) and convert a buffer id into a favourite (:func:`fav_of`).
"""

import math
import time

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from .analysis import BLUE, YELLOW, NONE, StabilityAnalyzer, StabilityParams
from .calcheck import buffer_desc, buffer_id, buffer_report, buffer_suspect, session_check
from .calibration import (BUFFER_SETS, BUFFERS, K25_LIMITS, K25_THEORY, KT_LIMITS, THEORY, buffer_info, buffer_ph,
                          fit)
from .config import DEFAULTS, FONT_SCALE, stability_params, save_settings
from .i18n import tr, tr_obj
from .protocol import F
from .widgets import FitOnShow, TrafficLight, fmt, fmt_clock, fmt_duration

#: Short name for the ``QtCore.Qt`` namespace.
Qt = QtCore.Qt


def big(size, bold=True):
    """Return a font of the given size for the large labels of the window.

    Args:
        size: Point size. It is multiplied by :data:`phlog.config.FONT_SCALE`, so that the text has the same size
            on every platform.
        bold: Make the font bold.

    Returns:
        The ``QFont``.
    """
    f = QtGui.QFont()
    f.setPointSizeF(size * FONT_SCALE)
    f.setBold(bold)
    return f


def fav_title(info):
    """Return the title of a buffer, for example ``pH 4.01  Phthalate``.

    Args:
        info: A dictionary with ``"nominal"`` (the nominal pH of the buffer) and ``"name"`` (its English name, or
            an empty string), such as the one returned by :func:`phlog.calibration.buffer_info`.

    Returns:
        ``pH`` and the nominal pH with two decimals, followed by the name in the display language when there is
        one.
    """
    name = tr(info["name"]) if info["name"] else ""
    return f"pH {info['nominal']:.2f}" + (f"  {name}" if name else "")


def buf_label(bid):
    """Return the title of the buffer with the given id.

    Args:
        bid: A buffer id as made by :func:`phlog.calcheck.buffer_id`: the key of a buffer with a table, or
            ``custom:<pH>`` for a buffer with any pH.

    Returns:
        The title, as :func:`fav_title` gives it.
    """
    return fav_title(buffer_desc(bid))


def render_msg(m):
    """Translate a message from the recording process or from the calibration check.

    The ``buf`` argument of a message is a buffer id; it is replaced with the title of the buffer.

    Args:
        m: A message ``{"key": English text, "args": {...}}``, or any other object.

    Returns:
        The message in the display language with its fields filled in. An object that is not a message is
        converted with ``str()``.
    """
    if isinstance(m, dict) and "key" in m:
        args = dict(m.get("args") or {})
        if isinstance(args.get("buf"), str):
            args["buf"] = buf_label(args["buf"])
        return tr_obj({"key": m["key"], "args": args})
    return str(m)


def fav_of(bid):
    """Return the favourite that stands for the buffer with the given id.

    Args:
        bid: A buffer id as made by :func:`phlog.calcheck.buffer_id`.

    Returns:
        ``{"key": key}`` for a buffer with a table, otherwise ``{"nominal": pH, "name": ""}``. This is the form
        that :meth:`CalibrationWindow.start_measure` and :func:`phlog.calibration.buffer_info` take.
    """
    d = buffer_desc(bid)
    return {"key": d["key"]} if d["key"] else {"nominal": d["nominal"], "name": ""}


class CalibrationWindow(FitOnShow, QtWidgets.QWidget):
    """The pH calibration window.

    The top of the window shows the current values, the calibration in use and the calibration check. Below are
    four tabs: Calibration (method, favourite buffer buttons, buffer with any pH, the measurement, the table of
    points and the fit result), Buffers (buffer status, the standard sets, the order of the favourites), History
    (earlier calibrations) and Temperature / settings (thermistor calibration, the temperature used when there is
    none, the calibration check settings).

    The window does not talk to the recording process itself. The main window calls :meth:`set_recording`,
    :meth:`set_store`, :meth:`set_needs`, :meth:`on_rows` and :meth:`apply_failed`, and connects the signals
    below to the commands for the recording process.

    Attributes:
        settings: The settings dictionary (shared with the main window). The window reads and writes the keys
            ``cal_favorites``, ``cal_mode``, ``cal_t_fallback``, ``cal_check``, ``cal_on_top`` and
            ``cal_geometry``, and reads the "Voltage E" judgement settings.
        store: The calibration store ``{"active": calibration in use, "history": [calibrations]}`` as last
            received from the recording process.
        needs: The last calibration check passed to :meth:`set_needs`, or None.
        recording: True while recording is in progress.
        cur: The latest values: ``"t"`` (time of the row, epoch [s]), ``"E"`` (voltage [mV]), ``"T"``
            (temperature [°C]), ``"ntc"`` and ``"tc"`` (pH without and with temperature compensation). NaN when
            there is no value.
        last_row_mono: ``time.monotonic()`` when the last row arrived [s].
        points: The points measured for this calibration. Each is a dictionary with ``"key"``, ``"name"``,
            ``"nominal"`` (the buffer), ``"ph"`` (buffer pH at the temperature used), ``"E"`` (mean voltage
            [mV]), ``"T"`` (mean temperature [°C], NaN when there was none), ``"T_used"`` (temperature used for
            the buffer pH and the fit [°C]), ``"sd"`` (scatter of the voltage [mV]), ``"n"`` (number of values
            averaged), ``"time"`` (epoch [s]), ``"auto"`` (taken automatically), ``"in_range"`` (the temperature
            was inside the buffer table), ``"bottle"`` (``"new"`` for freshly made, ``"same"`` for already made,
            same as last time) and, when the point was kept although the value was unusual, ``"suspect"``.
        meas: The measurement in progress, or None. A dictionary with ``"info"`` (the buffer), ``"t_start"``
            (epoch [s] from which rows are collected), ``"mono"`` (``time.monotonic()`` at the start), the lists
            ``"t"``, ``"E"`` and ``"T"`` of the rows collected, ``"an"`` (the
            :class:`~phlog.analysis.StabilityAnalyzer` of the voltage), ``"params"`` (its
            :class:`~phlog.analysis.StabilityParams`) and ``"t_range"`` (the temperature range to measure at, or
            None).
        timer: A ``QTimer`` that calls the periodic update every 0.5 s.

    Signals:

    - ``applyCal(dict)``: emitted when the user presses "Use this calibration" and confirms any warning. The
      argument is the new calibration: ``"e0"``, ``"k25"``, ``"e0_t"``, ``"k_t"``, ``"mode"``, ``"slope_pct"``,
      ``"points"`` (each with its ``"residual"``), ``"t_fallback"`` and ``"time"``.
    - ``useCal(str)``: emitted when the user chooses to use an earlier calibration again. The argument is the id
      of the calibration in the history, or ``"theory"`` for "Back to theory (no calibration)".
    - ``optionChanged(float)``: emitted when the temperature used when the thermistor gives no value is changed.
      The argument is the new temperature [°C].
    - ``calFlag(str, bool)``: emitted when the user presses "Use / don't use for the buffer check". The arguments
      are the id of the calibration in the history and whether to leave it out of the buffer check.
    - ``picoCommand(str)``: emitted with a command line to send to the Pico 2 (``th 1 <temperature>``,
      ``th 2 <temperature>`` or ``show``).
    - ``checkOptionsChanged()``: emitted when a setting of the calibration check is changed (the new value is
      already saved in ``settings``).
    """

    #: Emitted with the new calibration when the user presses "Use this calibration".
    applyCal = QtCore.Signal(dict)
    #: Emitted with the id of a calibration in the history (or ``"theory"``) to use it again.
    useCal = QtCore.Signal(str)
    #: Emitted with the temperature [°C] to use when the thermistor gives no value.
    optionChanged = QtCore.Signal(float)
    #: Emitted with the id of a calibration in the history and whether to leave it out of the buffer check.
    calFlag = QtCore.Signal(str, bool)
    #: Emitted with a command line to send to the Pico 2.
    picoCommand = QtCore.Signal(str)
    #: Emitted when a setting of the calibration check has changed.
    checkOptionsChanged = QtCore.Signal()

    def __init__(self, settings, parent=None):
        """Build the window and restore its saved position and size.

        Args:
            settings: The settings dictionary. It is kept (not copied), changed when the user changes an option,
                and saved with :func:`phlog.config.save_settings`.
            parent: The parent widget, or None. The window is a separate top-level window either way.
        """
        super().__init__(parent, Qt.WindowType.Window)
        self.settings = settings
        self.setWindowTitle(tr("pH calibration"))
        self.resize(680, 860)
        self.store = {"active": dict(THEORY), "history": []}
        self.needs = None
        self.recording = False
        self.cur = {"t": math.nan, "E": math.nan, "T": math.nan, "ntc": math.nan, "tc": math.nan}
        self.last_row_mono = 0.0
        self.points = []
        self._pending = None      # calibration sent to the recording process; waiting for it to confirm receipt
        self.meas = None
        self._fav_refresh = 0.0

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self._build_readings())
        self.active_label = QtWidgets.QLabel()
        self.active_label.setWordWrap(True)
        self.active_label.setStyleSheet("padding:4px; background:#eef4fb; border:1px solid #c5d6ea;")
        lay.addWidget(self.active_label)
        lay.addWidget(self._build_need_box())
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self._scroll(self._build_cal_tab()), tr("Calibration"))
        self.tabs.addTab(self._scroll(self._build_buffer_tab()), tr("Buffers"))
        self.tabs.addTab(self._build_history_tab(), tr("History"))
        self.tabs.addTab(self._scroll(self._build_temp_tab()), tr("Temperature / settings"))
        lay.addWidget(self.tabs, 1)
        row = QtWidgets.QHBoxLayout()
        self.on_top = QtWidgets.QCheckBox(tr("Always on top"))
        self.on_top.setChecked(bool(settings.get("cal_on_top")))
        self.on_top.toggled.connect(self._set_on_top)
        row.addWidget(self.on_top)
        row.addStretch(1)
        lay.addLayout(row)
        self._set_on_top(self.on_top.isChecked(), save=False)

        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(500)
        self._rebuild_favorites()
        self._refresh_points()
        self._refresh_active()
        self._refresh_history()
        self._refresh_status()
        geo = settings.get("cal_geometry")
        if geo:
            self.restoreGeometry(QtCore.QByteArray.fromBase64(geo.encode()))

    # ------------------------------------------------------------ Parts of the window
    @staticmethod
    def _scroll(w):
        """Wrap a widget in a frameless scroll area that resizes it to the available width.

        Args:
            w: The widget (the page of a tab).

        Returns:
            The ``QScrollArea`` that holds ``w``.
        """
        sa = QtWidgets.QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        sa.setWidget(w)
        return sa

    def _build_readings(self):
        """Build the "Current values" box: pH without and with temperature compensation, voltage, temperature.

        Creates ``read_vals`` (the value label of each quantity, by the keys of ``cur``) and ``read_note`` (the
        red line for notes such as "No data arriving").

        Returns:
            The group box.
        """
        box = QtWidgets.QGroupBox(tr("Current values"))
        g = QtWidgets.QGridLayout(box)
        self.read_vals = {}
        items = [("ntc", tr("pH (no temp. compensation)"), ""), ("tc", tr("pH (temp. compensated)"), ""),
                 ("E", tr("Voltage"), "mV"), ("T", tr("Temperature"), "°C")]
        for c, (key, label, unit) in enumerate(items):
            lab = QtWidgets.QLabel(label)
            lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
            g.addWidget(lab, 0, c)
            v = QtWidgets.QLabel("—")
            v.setFont(big(16))
            v.setAlignment(Qt.AlignmentFlag.AlignCenter)
            g.addWidget(v, 1, c)
            u = QtWidgets.QLabel(unit or "pH")
            u.setAlignment(Qt.AlignmentFlag.AlignCenter)
            u.setStyleSheet("color:#666;")
            g.addWidget(u, 2, c)
            self.read_vals[key] = v
        self.read_note = QtWidgets.QLabel("")
        self.read_note.setStyleSheet("color:#b00000;")
        g.addWidget(self.read_note, 3, 0, 1, 4)
        return box

    def _build_need_box(self):
        """Build the "Calibration check" box, which :meth:`set_needs` fills in.

        Creates ``need_title`` (the verdict), ``need_reasons`` (the reasons) and ``need_grid`` (the buttons of
        the buffers to measure).

        Returns:
            The group box.
        """
        box = QtWidgets.QGroupBox(tr("Calibration check"))
        vl = QtWidgets.QVBoxLayout(box)
        self.need_title = QtWidgets.QLabel("—")
        self.need_title.setFont(big(11.5))
        self.need_title.setWordWrap(True)
        vl.addWidget(self.need_title)
        self.need_reasons = QtWidgets.QLabel("")
        self.need_reasons.setWordWrap(True)
        self.need_reasons.setStyleSheet("color:#333;")
        vl.addWidget(self.need_reasons)
        self.need_grid = QtWidgets.QGridLayout()
        vl.addLayout(self.need_grid)
        return box

    def _build_cal_tab(self):
        """Build the Calibration tab.

        From top to bottom: the calibration method (standard or temperature calibration), the favourite buffer
        buttons with the choice of a set to load, the buffer with any pH, the measurement (traffic light,
        progress bar, "This buffer is" freshly made or already made, "Accept now" and "Cancel"), and the table of
        measured points with the fit result and the "Use this calibration" button.

        Returns:
            The page widget.
        """
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)

        box = QtWidgets.QGroupBox(tr("Calibration method"))
        ml = QtWidgets.QVBoxLayout(box)
        row = QtWidgets.QHBoxLayout()
        self.mode_std = QtWidgets.QRadioButton(tr("Standard (one temperature)"))
        self.mode_temp = QtWidgets.QRadioButton(tr("Temperature calibration (also measure buffers at other "
                "temperatures)"))
        (self.mode_temp if self.settings.get("cal_mode") == "temperature" else self.mode_std).setChecked(True)
        self.mode_std.toggled.connect(self._mode_changed)
        row.addWidget(self.mode_std)
        row.addWidget(self.mode_temp)
        row.addStretch(1)
        ml.addLayout(row)
        note = QtWidgets.QLabel(tr(
            "In a temperature calibration, the same buffer can be measured several times at different "
            "temperatures (3 °C or more apart counts as another point). A range of 5 °C or more is needed. The "
            "temperature coefficient of the voltage at pH 7 (the isopotential point) is fitted too, so temperature "
            "compensation is more accurate when the measuring temperature changes a lot."))
        note.setWordWrap(True)
        note.setStyleSheet("color:#555;")
        ml.addWidget(note)
        lay.addWidget(box)

        box = QtWidgets.QGroupBox(tr("Favourite buffers (put the electrode in the buffer, then press)"))
        bl = QtWidgets.QVBoxLayout(box)
        self.fav_grid = QtWidgets.QGridLayout()
        bl.addLayout(self.fav_grid)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel(tr("Set")))
        self.set_combo = QtWidgets.QComboBox()
        for s in BUFFER_SETS:
            self.set_combo.addItem(tr(s["name"]), s["id"])
        row.addWidget(self.set_combo, 1)
        b = QtWidgets.QPushButton(tr("Load as favourites"))
        b.setToolTip(tr("Replaces the favourites with the buffers of this set"))
        b.clicked.connect(lambda: self.load_set(self.set_combo.currentData(), replace=True))
        row.addWidget(b)
        bl.addLayout(row)
        lay.addWidget(box)

        box = QtWidgets.QGroupBox(tr("Buffer with any pH"))
        hl = QtWidgets.QGridLayout(box)
        hl.addWidget(QtWidgets.QLabel(tr("pH")), 0, 0)
        self.custom_ph = QtWidgets.QDoubleSpinBox()
        self.custom_ph.setRange(0.0, 14.0)
        self.custom_ph.setDecimals(3)
        self.custom_ph.setSingleStep(0.01)
        self.custom_ph.setValue(7.0)
        hl.addWidget(self.custom_ph, 0, 1)
        self.custom_name = QtWidgets.QLineEdit()
        self.custom_name.setPlaceholderText(tr("Name (optional)"))
        hl.addWidget(self.custom_name, 0, 2)
        self.custom_fav = QtWidgets.QCheckBox(tr("Add to favourites"))
        hl.addWidget(self.custom_fav, 1, 0, 1, 2)
        b = QtWidgets.QPushButton(tr("Start measuring this buffer"))
        b.clicked.connect(self._start_custom)
        hl.addWidget(b, 1, 2)
        note = QtWidgets.QLabel(tr("A custom pH is not corrected for temperature. Enter the value at the "
                                   "measuring temperature."))
        note.setWordWrap(True)
        note.setStyleSheet("color:#555;")
        hl.addWidget(note, 2, 0, 1, 3)
        lay.addWidget(box)

        box = QtWidgets.QGroupBox(tr("Measurement"))
        ml = QtWidgets.QVBoxLayout(box)
        top = QtWidgets.QHBoxLayout()
        self.meas_light = TrafficLight(height=44)
        self.meas_light.setSizePolicy(QtWidgets.QSizePolicy.Policy.Fixed, QtWidgets.QSizePolicy.Policy.Fixed)
        self.meas_light.setFixedSize(150, 44)
        top.addWidget(self.meas_light)
        self.meas_title = QtWidgets.QLabel(tr("Press a buffer button to start measuring here."))
        self.meas_title.setFont(big(11))
        self.meas_title.setWordWrap(True)
        top.addWidget(self.meas_title, 1)
        ml.addLayout(top)
        self.meas_bar = QtWidgets.QProgressBar()
        self.meas_bar.setRange(0, 1000)
        self.meas_bar.setTextVisible(True)
        self.meas_bar.setFormat("")
        ml.addWidget(self.meas_bar)
        self.meas_detail = QtWidgets.QLabel("")
        self.meas_detail.setWordWrap(True)
        self.meas_detail.setStyleSheet("color:#333;")
        ml.addWidget(self.meas_detail)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel(tr("This buffer is")))
        self.bottle_same = QtWidgets.QRadioButton(tr("Already made (same as last time)"))
        self.bottle_new = QtWidgets.QRadioButton(tr("Freshly made"))
        self.bottle_same.setChecked(True)
        self.bottle_same.setToolTip(tr("Treated as a continuation of the last time in the degradation check"))
        self.bottle_new.setToolTip(tr("The degradation check restarts from this point (old bottles and wrong "
                                      "history no longer matter)"))
        row.addWidget(self.bottle_same)
        row.addWidget(self.bottle_new)
        row.addStretch(1)
        ml.addLayout(row)
        row = QtWidgets.QHBoxLayout()
        self.btn_take = QtWidgets.QPushButton(tr("Accept now"))
        self.btn_take.setToolTip(tr("Takes the recent value (mean over the judgement window) without waiting for "
                                    "stability"))
        self.btn_take.clicked.connect(lambda: self.capture(auto=False))
        row.addWidget(self.btn_take)
        self.btn_cancel = QtWidgets.QPushButton(tr("Cancel"))
        self.btn_cancel.clicked.connect(self.cancel_measure)
        row.addWidget(self.btn_cancel)
        row.addStretch(1)
        ml.addLayout(row)
        lay.addWidget(box)

        box = QtWidgets.QGroupBox(tr("This calibration (measured points)"))
        pl = QtWidgets.QVBoxLayout(box)
        self.pt_table = QtWidgets.QTableWidget(0, 8)
        self.pt_table.setHorizontalHeaderLabels([tr("Buffers"), tr("Buffer pH"), tr("Voltage [mV]"), tr("Temp. [°C]"),
                                                 tr("Scatter [mV]"), tr("Error [pH]"), tr("Time"),
                                                 tr("Buffer status")])
        self.pt_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.pt_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.pt_table.verticalHeader().hide()
        self.pt_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.pt_table.setMinimumHeight(130)
        self.pt_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.pt_table.customContextMenuRequested.connect(self._point_menu)
        self.pt_table.setToolTip(tr("Right-click to switch between freshly made and already made (same as last "
                                    "time)"))
        pl.addWidget(self.pt_table)
        row = QtWidgets.QHBoxLayout()
        b = QtWidgets.QPushButton(tr("Delete selected point"))
        b.clicked.connect(self._delete_point)
        row.addWidget(b)
        b = QtWidgets.QPushButton(tr("Delete all"))
        b.clicked.connect(self._clear_points)
        row.addWidget(b)
        row.addStretch(1)
        pl.addLayout(row)
        self.result = QtWidgets.QLabel("")
        self.result.setWordWrap(True)
        self.result.setFont(big(10.5, False))
        pl.addWidget(self.result)
        self.btn_apply = QtWidgets.QPushButton(tr("Use this calibration (save and apply to recording)"))
        self.btn_apply.setStyleSheet("QPushButton{background:#1e5aa8;color:white;font-weight:bold;padding:6px;}"
                                     "QPushButton:disabled{background:#9db3cf;}")
        self.btn_apply.clicked.connect(self._apply)
        pl.addWidget(self.btn_apply)
        lay.addWidget(box)
        lay.addStretch(1)
        self._set_measuring_ui(False)
        return w

    def _build_buffer_tab(self):
        """Build the Buffers tab.

        From top to bottom: the buffer status table (filled in by :meth:`_refresh_status`), one table for each
        set in :data:`phlog.calibration.BUFFER_SETS` (pH at 25 °C, pH at the current temperature, the temperature
        range of the table; the tooltip of a name shows the whole table) with buttons to make the set the
        favourites or to add it to them, and the list for the order of the favourites.

        Returns:
            The page widget.
        """
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        note = QtWidgets.QLabel(tr(
            "For buffers with a table, the pH at the measuring temperature is taken from the table (the tables "
            "below show the value at the current temperature). The tables are typical values. If the table on the "
            "bottle differs, enter the bottle's value as a custom pH."))
        note.setWordWrap(True)
        note.setStyleSheet("color:#444;")
        lay.addWidget(note)

        box = QtWidgets.QGroupBox(tr("Buffer status (from the history)"))
        sl = QtWidgets.QVBoxLayout(box)
        self.status_table = QtWidgets.QTableWidget(0, 9)
        self.status_table.setHorizontalHeaderLabels([
            tr("Buffers"), tr("Made on"), tr("Count"), tr("Outliers"), tr("Last deviation [pH]"),
            tr("Degradation [pH]"), tr("Rate [pH/week]"), tr("Until replacement"), tr("Health")])
        self.status_table.verticalHeader().hide()
        self.status_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.status_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.status_table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.status_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.status_table.setMinimumHeight(150)
        sl.addWidget(self.status_table)
        expl = QtWidgets.QLabel(tr(
            "Deviation: the pH this buffer reads with the electrode equation from the other buffers of the same "
            "calibration (those below pH 8, which change little in air), minus the table pH. Degradation: how the "
            "deviation has changed since the buffer was made (the trend is fitted without outliers). Health = 100 "
            "% × (1 − |degradation| ÷ replacement limit). Alkaline buffers absorb CO2 and shift low. When you make "
            "a fresh buffer, choose \"Freshly made\" when you measure it."))
        expl.setWordWrap(True)
        expl.setStyleSheet("color:#555;")
        sl.addWidget(expl)
        lay.addWidget(box)
        self.set_tables = []
        for s in BUFFER_SETS:
            box = QtWidgets.QGroupBox(tr(s["name"]))
            bl = QtWidgets.QVBoxLayout(box)
            t = QtWidgets.QTableWidget(len(s["keys"]), 4)
            t.setHorizontalHeaderLabels([tr("Buffers"), tr("pH at 25 °C"), tr("pH at current temp."), tr("Table range")])
            t.verticalHeader().hide()
            t.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
            t.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
            t.setFixedHeight(28 + 26 * len(s["keys"]))
            for r, key in enumerate(s["keys"]):
                b = BUFFERS[key]
                t.setItem(r, 0, QtWidgets.QTableWidgetItem(tr(b["name"])))
                t.setItem(r, 1, QtWidgets.QTableWidgetItem(f"{b['nominal']:.2f}"))
                t.setItem(r, 3, QtWidgets.QTableWidgetItem(f"{b['table'][0][0]}–{b['table'][-1][0]} °C"))
                t.item(r, 0).setToolTip("\n".join(f"{tc:>3} °C  {ph:.3f}" for tc, ph in b["table"]))
            bl.addWidget(t)
            self.set_tables.append((s, t))
            row = QtWidgets.QHBoxLayout()
            b1 = QtWidgets.QPushButton(tr("Make favourites (replace)"))
            b1.clicked.connect(lambda _=False, sid=s["id"]: self.load_set(sid, replace=True))
            row.addWidget(b1)
            b2 = QtWidgets.QPushButton(tr("Add to favourites"))
            b2.clicked.connect(lambda _=False, sid=s["id"]: self.load_set(sid, replace=False))
            row.addWidget(b2)
            row.addStretch(1)
            bl.addLayout(row)
            lay.addWidget(box)

        box = QtWidgets.QGroupBox(tr("Favourites order"))
        fl = QtWidgets.QHBoxLayout(box)
        self.fav_list = QtWidgets.QListWidget()
        self.fav_list.setMinimumHeight(120)
        fl.addWidget(self.fav_list, 1)
        col = QtWidgets.QVBoxLayout()
        for text, slot in ((tr("Up"), lambda: self._move_fav(-1)), (tr("Down"), lambda: self._move_fav(1)),
                           (tr("Remove"), self._remove_fav)):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(slot)
            col.addWidget(b)
        col.addStretch(1)
        fl.addLayout(col)
        lay.addWidget(box)

        lay.addStretch(1)
        return w

    def _build_temp_tab(self):
        """Build the "Temperature / settings" tab.

        From top to bottom: the thermistor calibration (the thermometer reading and the buttons that send
        ``th 1``, ``th 2`` and ``show`` to the Pico 2 through :attr:`picoCommand`), the temperature to use when
        the thermistor gives no value, and the settings of the calibration check (calibration validity [days],
        allowed error [pH], buffer replacement limit [pH], period used for the measuring range [h]).

        Returns:
            The page widget.
        """
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)

        box = QtWidgets.QGroupBox(tr("Thermistor calibration (how temperature is measured; saved in the Pico 2)"))
        bl = QtWidgets.QVBoxLayout(box)
        expl = QtWidgets.QLabel(tr(
            "Put a thermometer and the electrode in the same water. When the reading is "
            "steady, enter the thermometer value and send it. Done at two temperatures 10 °C or more apart, the "
            "Pico 2 fits and saves the thermistor R25 and B. It uses the Pico 2's mean of the last 3 s. Replies "
            "appear in the log of the recording window."))
        expl.setWordWrap(True)
        bl.addWidget(expl)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel(tr("Thermometer reading")))
        self.th_temp = QtWidgets.QDoubleSpinBox()
        self.th_temp.setRange(-5.0, 100.0)
        self.th_temp.setDecimals(2)
        self.th_temp.setSuffix(" °C")
        self.th_temp.setValue(25.0)
        row.addWidget(self.th_temp)
        for label, n in ((tr("Send as 1st point (th 1)"), 1), (tr("Send as 2nd point (th 2)"), 2)):
            b = QtWidgets.QPushButton(label)
            b.clicked.connect(lambda _=False, k=n: self.picoCommand.emit(f"th {k} {self.th_temp.value():.2f}"))
            row.addWidget(b)
        b = QtWidgets.QPushButton(tr("Show the Pico 2 settings (show)"))
        b.clicked.connect(lambda: self.picoCommand.emit("show"))
        row.addWidget(b)
        row.addStretch(1)
        bl.addLayout(row)
        lay.addWidget(box)

        box = QtWidgets.QGroupBox(tr("When there is no temperature"))
        tl = QtWidgets.QHBoxLayout(box)
        tl.addWidget(QtWidgets.QLabel(tr("Temperature to use when the thermistor gives no value")))
        self.t_fallback = QtWidgets.QDoubleSpinBox()
        self.t_fallback.setRange(-10.0, 100.0)
        self.t_fallback.setDecimals(1)
        self.t_fallback.setSuffix(" °C")
        self.t_fallback.setValue(float(self.settings.get("cal_t_fallback", 25.0)))
        self.t_fallback.setKeyboardTracking(False)
        self.t_fallback.valueChanged.connect(self._fallback_changed)
        tl.addWidget(self.t_fallback)
        tl.addStretch(1)
        lay.addWidget(box)

        box = QtWidgets.QGroupBox(tr("Calibration check settings"))
        form = QtWidgets.QFormLayout(box)
        opts = self.check_opts()
        self.opt_spins = {}
        for key, label, suffix, dec, lo, hi in (
                ("max_days", tr("Calibration validity"), tr(" days"), 1, 0.1, 365.0),
                ("drift_tol", tr("Allowed error (from the predicted voltage drift)"), " pH", 3, 0.001, 1.0),
                ("thr", tr("Buffer replacement limit (degradation)"), " pH", 3, 0.005, 1.0),
                ("recent_hours", tr("Period used for the measuring range"), tr(" h"), 1, 0.1, 240.0)):
            sp = QtWidgets.QDoubleSpinBox()
            sp.setRange(lo, hi)
            sp.setDecimals(dec)
            sp.setSuffix(suffix)
            sp.setValue(float(opts[key]))
            sp.setKeyboardTracking(False)
            sp.valueChanged.connect(lambda v, k=key: self._opt_changed(k, v))
            form.addRow(label, sp)
            self.opt_spins[key] = sp
        expl = QtWidgets.QLabel(tr(
            "\"Calibration needed\" appears when: not calibrated yet; the validity period has passed; the drift "
            "of the voltage at pH 7 found from the history probably exceeds the allowed error; the last slope was "
            "outside 95–102 %; a buffer gave an unusual value; a buffer has degraded; the recently measured pH or "
            "temperature is outside the calibrated range."))
        expl.setWordWrap(True)
        expl.setStyleSheet("color:#555;")
        form.addRow(expl)
        lay.addWidget(box)
        lay.addStretch(1)
        return w

    def check_opts(self):
        """Return the settings of the calibration check.

        Returns:
            A new dictionary with the defaults (``DEFAULTS["cal_check"]`` of :mod:`phlog.config`) overridden by
            the saved settings: ``"max_days"`` (calibration validity [days]), ``"drift_tol"`` (allowed error
            [pH]), ``"thr"`` (buffer replacement limit [pH]) and ``"recent_hours"`` (period used for the
            measuring range [h]).
        """
        o = dict(DEFAULTS["cal_check"])
        o.update(self.settings.get("cal_check") or {})
        return o

    def _opt_changed(self, key, v):
        """Save a changed setting of the calibration check and refresh what depends on it.

        Refreshes the buffer status and the table of points, and emits :attr:`checkOptionsChanged`.

        Args:
            key: The name of the setting (a key of :meth:`check_opts`).
            v: The new value.
        """
        self.settings.setdefault("cal_check", dict(DEFAULTS["cal_check"]))[key] = float(v)
        save_settings(self.settings)
        self._refresh_status()
        self._refresh_points()
        self.checkOptionsChanged.emit()

    def _build_history_tab(self):
        """Build the History tab.

        From top to bottom: the table of calibrations (newest first), the details of the selected calibration,
        and the buttons "Use this calibration again", "Back to theory (no calibration)", "Use / don't use for the
        buffer check" and "Save history as CSV…".

        Returns:
            The page widget.
        """
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        self.hist_table = QtWidgets.QTableWidget(0, 9)
        self.hist_table.setHorizontalHeaderLabels([tr("Calibrated"), tr("Age"), tr("Points"), tr("Buffers"),
                                                   tr("Slope [%]"), tr("E at pH 7 [mV]"), tr("Temp. [°C]"), tr("In use"),
                                                   tr("Buffer check")])
        self.hist_table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.hist_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.hist_table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.hist_table.verticalHeader().hide()
        self.hist_table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.hist_table.itemSelectionChanged.connect(self._hist_selected)
        lay.addWidget(self.hist_table, 2)
        self.hist_detail = QtWidgets.QPlainTextEdit()
        self.hist_detail.setReadOnly(True)
        self.hist_detail.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont))
        lay.addWidget(self.hist_detail, 1)
        row = QtWidgets.QHBoxLayout()
        b = QtWidgets.QPushButton(tr("Use this calibration again"))
        b.clicked.connect(self._use_selected)
        row.addWidget(b)
        b = QtWidgets.QPushButton(tr("Back to theory (no calibration)"))
        b.clicked.connect(self._use_theory)
        row.addWidget(b)
        b = QtWidgets.QPushButton(tr("Use / don't use for the buffer check"))
        b.setToolTip(tr("Removes a wrong calibration (for example, one made with a contaminated buffer) from the "
                        "buffer degradation check. It stays in the history."))
        b.clicked.connect(self._toggle_exclude)
        row.addWidget(b)
        b = QtWidgets.QPushButton(tr("Save history as CSV…"))
        b.clicked.connect(self._save_history_csv)
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        return w

    # ------------------------------------------------------------ Input from outside
    def set_recording(self, rec):
        """Tell the window whether recording is in progress.

        Calibration needs live values. When recording stops during a measurement, the measurement is cancelled
        and a message says so.

        Args:
            rec: True while recording.
        """
        self.recording = bool(rec)
        if not rec and self.meas:
            self.cancel_measure()
            self.meas_title.setText(tr("Recording stopped, so the measurement was cancelled."))

    def set_store(self, store):
        """Take the calibration store received from the recording process and refresh the window.

        If a calibration sent with :attr:`applyCal` is waiting for confirmation and the calibration in use now
        has its time, the recording process has accepted it: the measured points are cleared and a message says
        that pH is computed with it from the next row.

        Args:
            store: ``{"active": calibration in use, "history": [calibrations]}``. A missing or empty ``"active"``
                means the theoretical calibration (:data:`phlog.calibration.THEORY`).
        """
        self.store = {"active": store.get("active") or dict(THEORY), "history": list(store.get("history") or [])}
        applied = self._pending is not None and self.store["active"].get("time") == self._pending["time"]
        if applied:   # the calibration that was sent is in use: clear the measured points
            self._pending = None
            self.points = []
        self._refresh_active()
        self._refresh_history()
        self._refresh_status()
        self._refresh_points()
        if applied:
            self.result.setText(tr("The recording process accepted the calibration. pH is computed with it from "
                                   "the next row."))

    def set_needs(self, needs):
        """Show the calibration check (the return value of :func:`phlog.calcheck.calibration_needs`).

        The title says "Calibration needed" (red) or "Calibration is fine" (green, with the time until the next
        calibration is due), followed by the reasons. When calibration is needed, the buffers to measure are
        shown as buttons, three to a row, each with its temperature range and notes; pressing one starts the
        measurement of that buffer. The heading of the buttons is marked "[temperature calibration]" when the
        check suggests one. A pH range that no buffer in the history covers is shown as a line of text with
        examples of buffers.

        Args:
            needs: The calibration check: ``"needed"``, ``"reasons"`` (messages), ``"recommend"`` (items of kind
                ``"buffer"`` or ``"range"``), ``"mode"`` (``"standard"`` or ``"temperature"``) and
                ``"next_due"`` (epoch [s] or None). With None, the buttons are removed and the title and the
                reasons are left as they are.
        """
        self.needs = needs
        while self.need_grid.count():
            it = self.need_grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        if not needs:
            return
        if needs["needed"]:
            self.need_title.setText("⚠ " + tr("Calibration needed"))
            self.need_title.setStyleSheet("color:#c62828;")
        else:
            due = needs.get("next_due")
            self.need_title.setText(tr("Calibration is fine") + ("" if not due else "  " + tr(
                "(next calibration due in {left})", left=fmt_duration(max(0.0, due - time.time())))))
            self.need_title.setStyleSheet("color:#2e7d32;")
        self.need_reasons.setText("\n".join("• " + render_msg(r) for r in needs["reasons"]))
        if not needs["needed"]:
            return
        lab = QtWidgets.QLabel(tr("Buffers to measure (press a button to start measuring that buffer)") +
                               ("  " + tr("[temperature calibration]") if needs.get("mode") == "temperature" else ""))
        lab.setStyleSheet("font-weight:bold;")
        self.need_grid.addWidget(lab, 0, 0, 1, 3)
        k = 0
        for item in needs["recommend"]:
            if item["kind"] == "buffer":
                text = buf_label(item["id"])
                if item.get("t_range"):
                    text += "\n" + tr("at {lo}–{hi} °C", lo=item["t_range"][0], hi=item["t_range"][1])
                for n in item.get("notes", []):
                    text += "\n" + render_msg(n)
                b = QtWidgets.QPushButton(text)
                b.setMinimumHeight(48)
                b.clicked.connect(lambda _=False, it=item: self._start_recommended(it))
                self.need_grid.addWidget(b, 1 + k // 3, k % 3)
                k += 1
        row = 2 + (k - 1) // 3 if k else 1
        for item in needs["recommend"]:
            if item["kind"] == "range":
                ex = tr(", ").join(buf_label(x) for x in item.get("examples", []))
                if "ph_hi" in item:
                    text = tr("A buffer of pH {v} or lower is needed (none in the history). For example: {ex}", v=item["ph_hi"], ex=ex or "—")
                else:
                    text = tr("A buffer of pH {v} or higher is needed (none in the history). For example: {ex}", v=item["ph_lo"], ex=ex or "—")
                lab = QtWidgets.QLabel("• " + text)
                lab.setWordWrap(True)
                lab.setStyleSheet("color:#a05000;")
                self.need_grid.addWidget(lab, row, 0, 1, 3)
                row += 1

    def _start_recommended(self, item):
        """Start measuring a buffer suggested by the calibration check.

        When the check suggests a temperature calibration and the buffer has a temperature range, the
        calibration method is switched to temperature calibration first.

        Args:
            item: An item of kind ``"buffer"`` from the calibration check: ``"id"`` (buffer id) and ``"t_range"``
                (the temperature range to measure at as ``(low, high)`` [°C], or None).
        """
        if self.needs and self.needs.get("mode") == "temperature" and item.get("t_range"):
            self.mode_temp.setChecked(True)
        self.start_measure(fav_of(item["id"]), t_range=item.get("t_range"))

    def on_rows(self, rows):
        """Take newly recorded rows.

        The last row becomes the current values. During a measurement, the rows from its start on are added to
        it, the stability of the voltage is judged and the progress is shown; when the traffic light is blue and
        the slope is small enough (:meth:`_drift_ok`), the value is taken automatically. At most every 2 s, the
        favourite buttons and the tables of the sets are updated to the current temperature.

        Args:
            rows: A list of rows; each row is a sequence indexed by :data:`phlog.protocol.F`.
        """
        if not rows:
            return
        r = rows[-1]
        self.cur = {"t": r[F["epoch"]], "E": r[F["E_mV"]], "T": r[F["T_C"]],
                    "ntc": r[F["pH_noTC"]], "tc": r[F["pH_TC"]]}
        self.last_row_mono = time.monotonic()
        self._show_readings()
        if self.meas is not None:
            m = self.meas
            for row in rows:
                if row[F["epoch"]] >= m["t_start"]:
                    m["t"].append(row[F["epoch"]])
                    m["E"].append(row[F["E_mV"]])
                    m["T"].append(row[F["T_C"]])
            if m["t"]:
                m["an"].process(np.asarray(m["t"]), np.asarray(m["E"]))
                self._show_measure()
                if m["an"].state == BLUE and self._drift_ok(m):
                    self.capture(auto=True)
        if time.monotonic() - self._fav_refresh > 2.0:
            self._fav_refresh = time.monotonic()
            self._refresh_fav_labels()
            self._refresh_set_tables()

    # ------------------------------------------------------------ Display
    def _show_readings(self):
        """Show the current values, and a note when there is no temperature."""
        c = self.cur
        self.read_vals["ntc"].setText(fmt(c["ntc"], 3))
        self.read_vals["tc"].setText(fmt(c["tc"], 3))
        self.read_vals["E"].setText(fmt(c["E"], 2))
        self.read_vals["T"].setText(fmt(c["T"], 2))
        notes = []
        if c["T"] != c["T"]:
            notes.append(tr("No temperature ({t} °C is used for compensation)", t=f"{self.t_fallback.value():g}"))
        self.read_note.setText("  ".join(notes))

    def _tick(self):
        """Update the window every 0.5 s (called by ``timer``).

        Shows a note when not recording, or when no row has arrived for more than 3 s. Updates the progress of a
        measurement and the age of the calibration in use. A calibration that was sent to the recording process
        and has had no answer for more than 5 s is reported as not applied (:meth:`apply_failed`).
        """
        if not self.recording:
            self.read_note.setText(tr("Not recording. Start recording to see the current values here."))
        elif time.monotonic() - self.last_row_mono > 3.0:
            self.read_note.setText(tr("No data arriving"))
        if self.meas is not None:
            self._show_measure()
        if self._pending is not None and time.monotonic() - self._pending["mono"] > 5.0:
            self.apply_failed(tr("No answer from the recording process"))
        self._refresh_active_age()

    def _refresh_active(self):
        """Compose the line "Calibration in use" from the store and show it.

        For a calibration it gives the date and time, the number of points, the slope as a percentage of theory
        and the voltage at pH 7 [mV]; before any calibration it says that theory is used.
        """
        a = self.store["active"]
        if not a or a.get("id") == "theory":
            self._active_text = tr("Calibration in use: theory (slope 100 %, 0 mV at pH 7). Not calibrated yet.")
            self._active_time = None
        else:
            n = len(a.get("points", []))
            self._active_text = tr("Calibration in use: {when} ({n} points, slope {pct} %, {e0} mV at pH 7)",
                                   when=fmt_clock(a.get("time"), date=True, digits=0), n=n,
                                   pct=f"{a['k25'] / K25_THEORY * 100:.1f}", e0=f"{a['e0']:+.2f}")
            self._active_time = a.get("time")
        self._refresh_active_age()

    def _refresh_active_age(self):
        """Show the line "Calibration in use" with how long ago the calibration was made."""
        text = self._active_text
        if self._active_time:
            text += "  " + tr("— {ago} ago", ago=fmt_duration(time.time() - self._active_time))
        self.active_label.setText(text)

    # ------------------------------------------------------------ Favourites
    def favorites(self):
        """Return the favourite buffers.

        Returns:
            The list kept in ``settings["cal_favorites"]`` (the list itself, not a copy; it is created empty if
            missing). Each favourite is ``{"key": key}`` for a buffer with a table, or
            ``{"nominal": pH, "name": name}`` for a buffer with any pH.
        """
        return self.settings.setdefault("cal_favorites", [])

    def _rebuild_favorites(self):
        """Make the favourite buffer buttons (three to a row) and the list of the favourites order again.

        Pressing a button starts the measurement of that buffer; right-clicking it opens a menu to remove it.
        """
        while self.fav_grid.count():
            it = self.fav_grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.fav_buttons = []
        favs = self.favorites()
        if not favs:
            lab = QtWidgets.QLabel(tr("No favourites. Load a set or add a custom pH."))
            lab.setWordWrap(True)
            self.fav_grid.addWidget(lab, 0, 0)
        for k, fav in enumerate(favs):
            b = QtWidgets.QPushButton()
            b.setMinimumHeight(64)
            b.setStyleSheet(f"QPushButton{{font-size:{10.5 * FONT_SCALE:g}pt; padding:4px;}}")
            b.clicked.connect(lambda _=False, f=fav: self.start_measure(f))
            b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda pos, i=k, btn=b: self._fav_menu(i, btn, pos))
            self.fav_grid.addWidget(b, k // 3, k % 3)
            self.fav_buttons.append((b, fav))
        self._refresh_fav_labels()
        self.fav_list.clear()
        for fav in favs:
            self.fav_list.addItem(fav_title(buffer_info(fav)))

    def _temp_for_buffer(self):
        """Return the temperature at which to show the buffer pH [°C].

        Returns:
            The current temperature, or the temperature to use when the thermistor gives no value.
        """
        t = self.cur["T"]
        return t if t == t else self.t_fallback.value()

    def _refresh_fav_labels(self):
        """Write the text of the favourite buffer buttons.

        Each button shows the nominal pH, the name, and the pH at the current temperature ("no temp. correction"
        for a buffer without a table, "(outside table)" when the temperature is outside the table).
        """
        t = self._temp_for_buffer()
        for b, fav in getattr(self, "fav_buttons", []):
            info = buffer_info(fav)
            ph, ok = buffer_ph(info, t)
            line3 = (tr("pH {ph} at {t} °C", t=f"{t:.1f}", ph=f"{ph:.3f}") if info["table"]
                     else tr("no temp. correction"))
            if info["table"] and not ok:
                line3 += " " + tr("(outside table)")
            name = tr(info["name"]) if info["name"] else ""
            b.setText(f"pH {info['nominal']:.2f}\n{name}\n{line3}")

    def _refresh_set_tables(self):
        """Update the column "pH at current temp." in the tables of the sets (``*`` marks outside the table)."""
        t = self._temp_for_buffer()
        for s, table in self.set_tables:
            for r, key in enumerate(s["keys"]):
                ph, ok = buffer_ph(buffer_info({"key": key}), t)
                it = QtWidgets.QTableWidgetItem(f"{ph:.3f}  ({t:.1f} °C)" + ("" if ok else " *"))
                table.setItem(r, 2, it)

    def _fav_menu(self, i, btn, pos):
        """Show the right-click menu of a favourite buffer button ("Remove from favourites").

        Args:
            i: Index of the favourite in :meth:`favorites`.
            btn: The button.
            pos: Position of the click in the coordinates of the button.
        """
        menu = QtWidgets.QMenu(self)
        act = menu.addAction(tr("Remove from favourites"))
        if menu.exec(btn.mapToGlobal(pos)) is act:
            del self.favorites()[i]
            self._save_favs()

    def _save_favs(self):
        """Save the settings and make the favourite buttons again."""
        save_settings(self.settings)
        self._rebuild_favorites()

    def load_set(self, set_id, replace):
        """Load a set of buffers into the favourites and save them.

        Args:
            set_id: The ``"id"`` of a set in :data:`phlog.calibration.BUFFER_SETS`. An unknown id does nothing.
            replace: True replaces the favourites with the buffers of the set. False adds the buffers of the set
                that are not among the favourites yet.
        """
        s = next((x for x in BUFFER_SETS if x["id"] == set_id), None)
        if not s:
            return
        favs = self.favorites()
        if replace:
            favs.clear()
        have = {f.get("key") for f in favs}
        for key in s["keys"]:
            if key not in have:
                favs.append({"key": key})
        self._save_favs()

    def _move_fav(self, d):
        """Move the favourite selected in the order list.

        Args:
            d: Number of places to move: -1 for up, 1 for down.
        """
        i = self.fav_list.currentRow()
        favs = self.favorites()
        j = i + d
        if 0 <= i < len(favs) and 0 <= j < len(favs):
            favs[i], favs[j] = favs[j], favs[i]
            self._save_favs()
            self.fav_list.setCurrentRow(j)

    def _remove_fav(self):
        """Remove the favourite selected in the order list."""
        i = self.fav_list.currentRow()
        favs = self.favorites()
        if 0 <= i < len(favs):
            del favs[i]
            self._save_favs()

    def _start_custom(self):
        """Start measuring the buffer with any pH entered by the user.

        With "Add to favourites" ticked, the buffer is also added to the favourites, unless a buffer with the
        same pH and name is already there.
        """
        fav = {"nominal": round(self.custom_ph.value(), 3), "name": self.custom_name.text().strip()}
        if self.custom_fav.isChecked():
            favs = self.favorites()
            if not any(f.get("key") is None and abs(float(f.get("nominal", -1)) - fav["nominal"]) < 1e-9
                       and f.get("name", "") == fav["name"] for f in favs):
                favs.append(dict(fav))
                self._save_favs()
        self.start_measure(fav)

    def _fallback_changed(self, v):
        """Save the temperature to use when the thermistor gives no value, and emit :attr:`optionChanged`.

        Args:
            v: The new temperature [°C].
        """
        self.settings["cal_t_fallback"] = float(v)
        save_settings(self.settings)
        self.optionChanged.emit(float(v))
        self._refresh_fav_labels()

    # ------------------------------------------------------------ Measurement
    def _set_measuring_ui(self, on):
        """Enable or disable the "Accept now" and "Cancel" buttons.

        Args:
            on: True while a measurement is in progress.
        """
        self.btn_take.setEnabled(on)
        self.btn_cancel.setEnabled(on)

    def start_measure(self, fav, t_range=None):
        """Start measuring a buffer.

        Recording must be in progress; otherwise a message asks the user to start recording first. If the
        history suggests that the buffer has degraded (:func:`phlog.calcheck.buffer_suspect`), the user is asked
        whether to use it as freshly made, to use it as already made, or not to use it; with "Don't use" nothing
        changes and a measurement already in progress goes on. "This buffer is" is preset to "Freshly made" for
        a buffer that the buffer status from the history does not list yet, otherwise to "Already made (same as
        last time)"; an answer to the question above takes precedence.

        The measurement collects the rows from the time of the latest row on, and judges the stability of the
        voltage with the "Voltage E" judgement settings. A measurement in progress is replaced.

        Args:
            fav: The buffer as a favourite: ``{"key": key}`` or ``{"nominal": pH, "name": name}``.
            t_range: The temperature range to measure at as ``(low, high)`` [°C], shown in the title, or None.
        """
        if not self.recording:
            QtWidgets.QMessageBox.information(self, tr("pH calibration"), tr("Start recording first (calibration needs "
                    "live values)."))
            return
        info = buffer_info(fav)
        bid = buffer_id({"key": info["key"], "nominal": info["nominal"]})
        report = self._report()
        want_new = bid not in report
        sus = buffer_suspect(report, bid)
        if sus is not None:
            choice = self._ask_bottle(fav_title(info), render_msg(sus))
            if choice is None:
                return   # don't use: a measurement in progress goes on as it is (the bottle choice stays too)
            want_new = choice == "new"
        (self.bottle_new if want_new else self.bottle_same).setChecked(True)
        params = StabilityParams.from_dict(stability_params(self.settings, "E_mV"))
        self.meas = {"info": info, "t_start": self.cur["t"] if self.cur["t"] == self.cur["t"] else time.time(),
                     "mono": time.monotonic(), "t": [], "E": [], "T": [],
                     "an": StabilityAnalyzer(params), "params": params, "t_range": t_range}
        self._set_measuring_ui(True)
        self.meas_title.setText(tr("Measuring {buf}. The value is taken automatically when "
                                   "the voltage is stable.", buf=fav_title(info)) +
                                (("  " + tr("(measure at {lo}–{hi} °C)", lo=t_range[0], hi=t_range[1]))
                                 if t_range else ""))
        self.meas_light.set_state(NONE)
        self.meas_bar.setValue(0)
        self.meas_detail.setText(tr("Waiting for enough data…"))
        self.tabs.setCurrentIndex(0)

    def cancel_measure(self):
        """Cancel the measurement in progress and reset its display. The measured points are kept."""
        self.meas = None
        self._set_measuring_ui(False)
        self.meas_light.set_state(NONE)
        self.meas_bar.setValue(0)
        self.meas_bar.setFormat("")
        self.meas_title.setText(tr("Measurement cancelled."))
        self.meas_detail.setText("")

    def _show_measure(self):
        """Show the progress of the measurement.

        Sets the traffic light, the bar (how long the voltage has stayed within the band, out of the seconds
        needed) and the progress line: elapsed time [s], the band [mV], the slope [mV/min] and the largest slope
        at which the value is taken. When the recording interval is too long for the judgement, the line says
        that the automatic capture does not work. When the light is blue but the slope is still too large, it
        says that the measurement is waiting for the slope to become small.
        """
        m = self.meas
        if m is None:
            return
        an, p = m["an"], m["params"]
        elapsed = time.monotonic() - m["mono"]
        need = p.stable_s
        stable = 0.0
        if an.state in (YELLOW, BLUE) and an.run_start is not None and m["t"]:
            stable = m["t"][-1] - an.run_start
        self.meas_light.set_state(an.state)
        self.meas_bar.setValue(int(1000 * min(1.0, stable / need)) if need > 0 else 1000)
        self.meas_bar.setFormat(tr("Stable {s} / {need} s", s=f"{stable:.0f}", need=f"{need:.0f}"))
        if an.sparse:
            self.meas_detail.setText(tr(
                "The recording interval ({dt} s) is too long for automatic capture. Shorten the interval or press "
                "\"Accept now\".",
                dt=f"{an.dt:g}"))
            return
        drift = self._drift(m)
        limit = self._drift_limit(p) * 60.0
        text = tr("Elapsed {el} s   within ±{b} mV for {s} s (taken at {need} s)   slope {sl} mV/min (taken at "
                  "±{lim} or less)",
                  el=f"{elapsed:.0f}", b=f"{p.band:g}", s=f"{stable:.0f}", need=f"{need:g}",
                  sl=fmt(drift * 60 if drift == drift else math.nan, 2, sign=True), lim=f"{limit:.2g}")
        if an.state == BLUE and not self._drift_ok(m):
            text += "\n" + tr("Within the band, but still drifting slowly. Waiting for the slope to become small…")
        self.meas_detail.setText(text)

    # Conditions for the automatic capture, and the value that is taken:
    #   1. The voltage has stayed within ±band for stable_s seconds (the traffic light is blue).
    #   2. The slope over the last half of that time (stable_s / 2 seconds) is band ÷ (4 × stable_s) or less
    #      (default: 0.5 mV/min). This keeps a slowly responding electrode from being captured while it is
    #      still moving slowly.
    #   The value is the mean of the last half (the first half still holds values on the way to the final one).
    @staticmethod
    def _drift_limit(p):
        """Return the largest slope at which the value may be taken [mV/s].

        Args:
            p: The :class:`~phlog.analysis.StabilityParams` of the voltage.

        Returns:
            ``band / (4 × stable_s)``, or infinity when ``stable_s`` is not positive.
        """
        return p.band / (4.0 * p.stable_s) if p.stable_s > 0 else math.inf

    def _capture_start(self, m):
        """Return the index of the first point of the span used for the capture.

        The span is the last half of the run in which the voltage has stayed within the band: the last
        ``stable_s / 2`` seconds, but not from before the start of the run. When the recording interval is long
        and that leaves fewer than 3 points, the whole run is used.

        Args:
            m: The measurement (:attr:`meas`); it must hold at least one row.

        Returns:
            The index into ``m["t"]``.
        """
        t = np.asarray(m["t"])
        an, p = m["an"], m["params"]
        t0 = t[-1] - 0.5 * p.stable_s
        if an.run_start is not None:
            t0 = max(t0, an.run_start)
        i0 = int(np.searchsorted(t, t0))
        if len(t) - i0 < 3 and an.run_start is not None:   # long interval, few points: the whole run within the band
            i0 = int(np.searchsorted(t, an.run_start))
        return i0

    def _drift(self, m):
        """Return the slope of the voltage over the span used for the capture [mV/s].

        Args:
            m: The measurement (:attr:`meas`).

        Returns:
            The slope of a straight line fitted to the span, or NaN when the span has fewer than 3 values.
        """
        if not m["t"]:
            return math.nan
        i0 = self._capture_start(m)
        t = np.asarray(m["t"][i0:])
        e = np.asarray(m["E"][i0:])
        ok = ~np.isnan(e)
        if ok.sum() < 3 or t[ok][-1] - t[ok][0] <= 0:
            return math.nan
        return float(np.polyfit(t[ok] - t[ok][0], e[ok], 1)[0])

    def _drift_ok(self, m):
        """Check whether the slope is small enough for the automatic capture.

        Args:
            m: The measurement (:attr:`meas`).

        Returns:
            True if the slope (:meth:`_drift`) is within :meth:`_drift_limit`, or cannot be found (NaN).
        """
        d = self._drift(m)
        return d != d or abs(d) <= self._drift_limit(m["params"])

    def capture(self, auto):
        """Take the value of the measurement in progress as a point of this calibration.

        The voltage and the temperature are averaged over the last half of the stable run (automatic capture),
        or over the last ``window_s`` seconds of the "Voltage E" judgement settings ("Accept now"). The buffer pH
        is taken at the mean temperature, or at the temperature to use when there is none. Nothing happens when
        no measurement is in progress or that span holds no voltage value.

        The new point replaces the earlier points of the same buffer. In a temperature calibration it replaces
        only the one point nearest in temperature, and only if that is less than 3 °C away. The measurement
        ends, the window beeps and the table of points is refreshed.

        If the buffer was marked "Already made (same as last time)" and the value differs from the usual value of
        that buffer, the user is asked what to do: "Use (freshly made)" marks the point as freshly made, "Use
        (already made, same as last time)" keeps it and marks it as used despite suspected degradation, and
        "Don't use" removes it.

        Args:
            auto: True for the automatic capture, False for "Accept now".
        """
        m = self.meas
        if m is None or not m["t"]:
            return
        t = np.asarray(m["t"])
        e = np.asarray(m["E"])
        tt = np.asarray(m["T"])
        if auto:
            i0 = self._capture_start(m)
        else:
            i0 = int(np.searchsorted(t, t[-1] - m["params"].window_s))
        seg_e = e[i0:][~np.isnan(e[i0:])]
        seg_t = tt[i0:][~np.isnan(tt[i0:])]
        if len(seg_e) == 0:
            return
        e_mean = float(seg_e.mean())
        t_mean = float(seg_t.mean()) if len(seg_t) else math.nan
        t_used = t_mean if t_mean == t_mean else self.t_fallback.value()
        ph, in_range = buffer_ph(m["info"], t_used)
        info = m["info"]
        point = {"key": info["key"], "name": info["name"], "nominal": info["nominal"], "ph": ph,
                 "E": e_mean, "T": t_mean, "T_used": t_used, "sd": float(seg_e.std(ddof=1)) if len(seg_e) > 1 else 0.0,
                 "n": int(len(seg_e)), "time": float(t[-1]), "auto": bool(auto), "in_range": bool(in_range),
                 "bottle": "new" if self.bottle_new.isChecked() else "same"}
        # Replace the earlier points of the same buffer. In a temperature calibration, replace only the one point
        # nearest in temperature (within 3 °C).
        same = [p for p in self.points
                if p["key"] == point["key"] and abs(p["nominal"] - point["nominal"]) < 1e-9]
        if self.mode() == "temperature":
            near = [p for p in same if abs(p["T_used"] - point["T_used"]) < 3.0]
            drop = [min(near, key=lambda p: abs(p["T_used"] - point["T_used"]))] if near else []
        else:
            drop = same
        self.points = [p for p in self.points if not any(p is d for d in drop)]
        self.points.append(point)
        self.meas = None
        self._set_measuring_ui(False)
        self.meas_light.set_state(BLUE if auto else NONE)
        self.meas_bar.setValue(1000 if auto else self.meas_bar.value())
        self.meas_title.setText(tr("{buf} taken ({how}). Rinse the electrode and go to the next buffer.",
                                   buf=fav_title(info), how=tr("automatic") if auto else tr("manual")))
        QtWidgets.QApplication.beep()
        self._refresh_points()
        # If the value taken is away from the usual value of that buffer, ask how to use it.
        if point["bottle"] == "same":
            status = self._session_status()
            k = self.points.index(point)
            st = status[k] if k < len(status) else None
            if st and st["check"] and st["check"]["anomaly"]:
                text, _ = self._status_text(st)
                choice = self._ask_bottle(fav_title(info), text)
                if choice is None:
                    self.points.remove(point)
                    self.meas_title.setText(tr("{buf} was not used.", buf=fav_title(info)))
                elif choice == "new":
                    point["bottle"] = "new"
                else:
                    point["suspect"] = True
                self._refresh_points()

    def _ask_bottle(self, name, reason):
        """Ask what to do with a buffer when degradation is suspected.

        The choices are "Use (freshly made)", "Use (already made, same as last time)" and "Don't use" (the
        default button).

        Args:
            name: The title of the buffer.
            reason: The reason for the suspicion, already translated.

        Returns:
            ``"new"``, ``"same"``, or None for "Don't use".
        """
        box = QtWidgets.QMessageBox(self)
        box.setIcon(QtWidgets.QMessageBox.Icon.Warning)
        box.setWindowTitle(tr("Suspected degradation"))
        box.setText(tr("{buf} may be degraded.", buf=name))
        box.setInformativeText(reason + "\n\n" + tr(
            "The history may also be wrong. If the buffer is freshly made, the degradation check restarts from "
            "here."))
        b_new = box.addButton(tr("Use (freshly made)"), QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        b_same = box.addButton(tr("Use (already made, same as last time)"), QtWidgets.QMessageBox.ButtonRole.AcceptRole)
        b_no = box.addButton(tr("Don't use"), QtWidgets.QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(b_no)
        box.exec()
        c = box.clickedButton()
        return "new" if c is b_new else ("same" if c is b_same else None)

    # ------------------------------------------------------------ Points and result
    def _fit_points(self):
        """Return the measured points in the form that :func:`phlog.calibration.fit` takes.

        Returns:
            A list of ``{"ph": buffer pH, "E": voltage [mV], "T": temperature used [°C]}``.
        """
        return [{"ph": p["ph"], "E": p["E"], "T": p["T_used"]} for p in self.points]

    def mode(self):
        """Return the calibration method selected in the window.

        Returns:
            ``"standard"`` (one temperature) or ``"temperature"`` (temperature calibration).
        """
        return "temperature" if self.mode_temp.isChecked() else "standard"

    def _mode_changed(self, *a):
        """Save the calibration method and compute the result again.

        Args:
            *a: Arguments of the Qt signal (not used).
        """
        self.settings["cal_mode"] = self.mode()
        save_settings(self.settings)
        self._refresh_points()

    def _prior_k25(self):
        """Return the slope to keep when the points cannot give one.

        Returns:
            The slope at 25 °C of the calibration in use [mV/pH], or None when no calibration is in use (theory).
        """
        a = self.store.get("active") or {}
        return a.get("k25") if a.get("id") not in (None, "theory") else None

    def _fit(self):
        """Compute the calibration from the measured points.

        Returns:
            The result of :func:`phlog.calibration.fit` for the selected method, or None when there is no point.
        """
        return fit(self._fit_points(), mode=self.mode(), prior_k25=self._prior_k25())

    def _report(self):
        """Return the analysis of each buffer from the history.

        Returns:
            The result of :func:`phlog.calcheck.buffer_report` (buffer id to analysis), computed with the buffer
            replacement limit of the settings. An empty dictionary if the analysis fails.
        """
        try:
            return buffer_report(self.store["history"], time.time(), self.check_opts()["thr"])
        except Exception:
            return {}

    def _session_status(self):
        """Compare each measured point with the history of its buffer.

        Returns:
            The result of :func:`phlog.calcheck.session_check`, which is one dictionary (or None) for each point
            in the order of :attr:`points`. An empty list when there is no point; a list of None if the check
            fails.
        """
        if not self.points:
            return []
        try:
            return session_check(self.points, self.mode(), self.store["history"], time.time(),
                                 self.check_opts()["thr"])
        except Exception:
            return [None] * len(self.points)

    def _refresh_status(self):
        """Fill in the buffer status table of the Buffers tab from the history.

        One row for each buffer, in order of nominal pH: the date it was made, the number of calibrations and of
        outliers, the last deviation [pH], the degradation [pH], the rate [pH/week], the time until the
        replacement limit, and the health [%] (red below 50 %). A buffer without enough history shows how many
        more calibrations are needed instead.
        """
        report = self._report()
        rows = sorted(report.items(), key=lambda kv: buffer_desc(kv[0])["nominal"])
        self.status_table.setRowCount(len(rows))
        for r, (bid, an) in enumerate(rows):
            ok = an.get("status") == "ok"
            last = an["series"][-1]["d"] if an.get("series") else math.nan
            left = an.get("days_left") if ok else None
            cells = [buf_label(bid), fmt_clock(an["opened"], date=True, digits=0) if an.get("opened") else "—",
                     str(an["n"]), str(an.get("n_out", 0)), fmt(last, 3, sign=True),
                     fmt(an["degradation"], 3, sign=True) if ok else "—",
                     fmt(an["slope_day"] * 7, 4, sign=True) if ok else "—",
                     (tr("about {d} days", d=f"{left:.0f}") if left is not None else tr("not progressing")) if ok else "—",
                     (f"{an['health']:.0f} %" if ok else tr("Not enough history ({n} more)", n=an.get("need", 3)))]
            for c, s in enumerate(cells):
                it = QtWidgets.QTableWidgetItem(s)
                if c >= 2:
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if c == 8 and ok and an["health"] < 50:
                    it.setForeground(QtGui.QColor("#c62828"))
                self.status_table.setItem(r, c, it)

    def _point_menu(self, pos):
        """Show the right-click menu of a measured point.

        The menu switches the point between "Freshly made" and "Already made (same as last time)", or deletes
        the point.

        Args:
            pos: Position of the click in the coordinates of the table's viewport.
        """
        r = self.pt_table.rowAt(pos.y())
        if not 0 <= r < len(self.points):
            return
        p = self.points[r]
        menu = QtWidgets.QMenu(self)
        a_new = menu.addAction(tr("Freshly made"))
        a_new.setCheckable(True)
        a_new.setChecked(p.get("bottle") == "new")
        a_same = menu.addAction(tr("Already made (same as last time)"))
        a_same.setCheckable(True)
        a_same.setChecked(p.get("bottle") != "new")
        menu.addSeparator()
        a_del = menu.addAction(tr("Delete this point"))
        act = menu.exec(self.pt_table.viewport().mapToGlobal(pos))
        if act is a_new:
            p["bottle"] = "new"
        elif act is a_same:
            p["bottle"] = "same"
        elif act is a_del:
            del self.points[r]
        self._refresh_points()

    @staticmethod
    def _status_text(st):
        """Return the text of the "Buffer status" column for a measured point.

        Args:
            st: The entry of :meth:`_session_status` for the point, or None.

        Returns:
            ``(text, bad)``. The text is a dash when there is no entry, a note when there are not enough other
            buffers to compare with or not enough history, "Unusual" with the difference from the prediction
            [pH] (and "possibly absorbed CO2" for an alkaline buffer that reads low), or else the health [%].
            ``bad`` is True for an unusual value or a health below 50 %; the text is then shown in red.
        """
        if not st:
            return "—", False
        c, an = st["check"], st["analysis"]
        if st["d"] is None:
            return tr("(not enough other buffers to compare)"), False
        if c is None:
            need = (an or {}).get("need", 3)
            return tr("Not enough history ({n} more)", n=need), False
        if c["anomaly"]:
            text = "⚠ " + tr("Unusual ({d} pH from the prediction)", d=f"{c['resid']:+.3f}")
            if st["alkaline"] and c["resid"] < 0:
                text += " " + tr("possibly absorbed CO2")
            return text, True
        return tr("Health {h} %", h=f"{c['health']:.0f}"), c["health"] < 50

    def _refresh_points(self):
        """Fill in the table of measured points and show the result of the fit.

        Each row gives the buffer, the buffer pH (``*`` when the temperature was outside the buffer table), the
        voltage [mV], the temperature [°C], the scatter [mV], the error of the fit [pH], the time and the buffer
        status. Below the table, the result gives the notes of the fit, the slope [mV/pH at 25 °C, and % of
        theory], the voltage at pH 7 [mV], for a temperature calibration the temperature coefficients, the
        temperature range and the largest error. Warnings follow: a slope outside 95–102 %, a voltage at pH 7
        beyond ±30 mV, points outside the buffer table, and buffers that gave an unusual value. "Use this
        calibration" is enabled only when there is a result.
        """
        res = self._fit()
        status = self._session_status()
        self.pt_table.setRowCount(len(self.points))
        for r, p in enumerate(self.points):
            name = fav_title({"name": p["name"], "nominal": p["nominal"]}) + \
                ("  " + tr("(freshly made)") if p.get("bottle") == "new" else "")
            cells = [name, f"{p['ph']:.3f}" + ("" if p.get("in_range", True) else " *"), f"{p['E']:.2f}",
                     fmt(p["T"], 2), f"{p['sd']:.3f}",
                     fmt(res["residuals"][r], 3, sign=True) if res else "—",
                     fmt_clock(p["time"], digits=0) + ("" if p["auto"] else " " + tr("(manual)"))]
            st_text, st_bad = self._status_text(status[r] if r < len(status) else None)
            cells.append(st_text)
            for c, s in enumerate(cells):
                it = QtWidgets.QTableWidgetItem(s)
                if c in (1, 2, 3, 4, 5):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if c == 7 and st_bad:
                    it.setForeground(QtGui.QColor("#c62828"))
                self.pt_table.setItem(r, c, it)
        self.btn_apply.setEnabled(res is not None)
        if res is None:
            self.result.setText(tr("Measure one or more buffers to see the result here."))
            return
        lines = [render_msg(n) for n in res["notes"]]
        lines.append(tr("Slope {k} mV/pH (at 25 °C, {pct} % of theory)", k=f"{res['k25']:.2f}",
                        pct=f"{res['slope_pct']:.1f}"))
        lines.append(tr("Voltage at pH 7 (asymmetry potential) {e0} mV", e0=f"{res['e0']:+.2f}"))
        if res["mode"] == "temperature":
            lines.append(tr("Temperature coefficient of the voltage at pH 7: {c1} mV/K (isopotential point pH {iso})",
                            c1=f"{res['e0_t']:+.3f}", iso=f"{res['iso_ph']:.2f}"))
            lines.append(tr("Temperature coefficient of the slope: {kt} % of theory", kt=f"{res['kt_pct']:.1f}"))
        lines.append(tr("Temperature {lo}–{hi} °C", lo=f"{res['t_range'][0]:.1f}", hi=f"{res['t_range'][1]:.1f}"))
        if not res["one_point"]:
            lines.append(tr("Largest error {m} pH", m=f"{res['max_res']:.3f}"))
        warn = []
        if not res["one_point"] and not (95.0 <= res["slope_pct"] <= 102.0):
            warn.append(tr("The slope is outside 95–102 %. Check the electrode and the buffers."))
        if abs(res["e0"]) > 30.0:
            warn.append(tr("The voltage at pH 7 is beyond ±30 mV."))
        if any(not p.get("in_range", True) for p in self.points):
            warn.append(tr("Points marked * are outside the temperature range of the buffer table (the end value "
                           "was used)."))
        for p, st in zip(self.points, status):
            if st and st["check"] and st["check"]["anomaly"]:
                warn.append(tr("{buf} gave an unusual value. Measuring again with a freshly made buffer is "
                               "recommended.",
                               buf=fav_title({"name": p["name"], "nominal": p["nominal"]})))
        text = "\n".join(lines)
        if warn:
            text += "\n" + "\n".join("⚠ " + w for w in warn)
        self.result.setText(text)

    def _delete_point(self):
        """Delete the points selected in the table."""
        rows = sorted({i.row() for i in self.pt_table.selectedItems()}, reverse=True)
        for r in rows:
            if 0 <= r < len(self.points):
                del self.points[r]
        self._refresh_points()

    def _clear_points(self):
        """Delete all measured points."""
        self.points = []
        self._refresh_points()

    def _apply(self):
        """Send the calibration to the recording process ("Use this calibration").

        The user is asked to confirm when a buffer gave an unusual value, and when the slope was fitted and is
        outside 90–105 % of theory. A calibration outside the range the recording process accepts
        (:data:`phlog.calibration.K25_LIMITS`, :data:`phlog.calibration.KT_LIMITS`) is refused with a message.
        Otherwise :attr:`applyCal` is emitted with the calibration.

        The measured points are kept until :meth:`set_store` shows that the recording process accepted the
        calibration; :meth:`apply_failed` or 5 s without an answer ends the wait.
        """
        res = self._fit()
        if res is None:
            return
        status = self._session_status()
        if any(st and st["check"] and st["check"]["anomaly"] for st in status):
            box = QtWidgets.QMessageBox(self)
            box.setWindowTitle(tr("pH calibration"))
            box.setText(tr("A buffer gave an unusual value. Use this calibration?"))
            yes = box.addButton(tr("Use"), QtWidgets.QMessageBox.ButtonRole.AcceptRole)
            box.addButton(tr("Cancel"), QtWidgets.QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is not yes:
                return
        if not res["one_point"] and not (90.0 <= res["slope_pct"] <= 105.0):
            box = QtWidgets.QMessageBox(self)
            box.setWindowTitle(tr("pH calibration"))
            box.setText(tr("The slope is {pct} % of theory. Use this calibration?", pct=f"{res['slope_pct']:.1f}"))
            yes = box.addButton(tr("Use"), QtWidgets.QMessageBox.ButtonRole.AcceptRole)
            box.addButton(tr("Cancel"), QtWidgets.QMessageBox.ButtonRole.RejectRole)
            box.exec()
            if box.clickedButton() is not yes:
                return
        if not (K25_LIMITS[0] < res["k25"] < K25_LIMITS[1] and KT_LIMITS[0] < res["k_t"] < KT_LIMITS[1]):
            QtWidgets.QMessageBox.warning(self, tr("pH calibration"), tr(
                "This calibration cannot be used (slope {k} mV/pH is outside the usable range {lo}–{hi}). Check "
                "the measured points.",
                k=f"{res['k25']:.1f}", lo=f"{K25_LIMITS[0]:g}", hi=f"{K25_LIMITS[1]:g}"))
            return
        cal = {"e0": res["e0"], "k25": res["k25"], "e0_t": res["e0_t"], "k_t": res["k_t"], "mode": res["mode"],
               "slope_pct": res["slope_pct"],
               "points": [dict(p, residual=r) for p, r in zip(self.points, res["residuals"])],
               "t_fallback": self.t_fallback.value(), "time": time.time()}
        # The measured points are not cleared until the recording process is known to have received the
        # calibration (checked in set_store).
        self._pending = {"time": cal["time"], "mono": time.monotonic()}
        self.result.setText(tr("Calibration sent to the recording process. Waiting for confirmation…"))
        self.applyCal.emit(cal)

    def apply_failed(self, reason):
        """Report that the calibration that was sent has not been applied.

        Called when the recording process is not connected, when it refused the calibration, and when it has not
        answered. The measured points are kept. Nothing happens when no calibration is waiting for confirmation.

        Args:
            reason: The reason, already translated; it is shown in the result line.
        """
        if self._pending is None:
            return
        self._pending = None
        self.result.setText("⚠ " + tr("The calibration was not applied: {err} (the measured points "
                                      "are kept)", err=reason))

    # ------------------------------------------------------------ History
    def _refresh_history(self):
        """Fill in the table of the History tab, newest calibration first.

        Each row gives the date and time, the age, the number of points, the nominal pH of the buffers, the
        slope [% of theory], the voltage at pH 7 [mV], the temperature or temperature range [°C], a mark for the
        calibration in use, and whether the calibration is used for the buffer check. Every cell carries the id
        of its calibration.
        """
        hist = self.store["history"]
        active_id = (self.store.get("active") or {}).get("id")
        self.hist_table.setRowCount(len(hist))
        for r, h in enumerate(reversed(hist)):
            pts = h.get("points", [])
            temps = [p.get("T_used", p.get("T")) for p in pts if p.get("T_used", p.get("T")) == p.get("T_used", p.get("T"))]
            cells = [fmt_clock(h.get("time"), date=True, digits=0),
                     tr("{ago} ago", ago=fmt_duration(time.time() - h["time"])) if h.get("time") else "—",
                     str(len(pts)),
                     ", ".join(f"{p.get('nominal', 0):.2f}" for p in pts),
                     f"{h['k25'] / K25_THEORY * 100:.1f}", f"{h['e0']:+.2f}",
                     (f"{min(temps):.1f}–{max(temps):.1f}" if temps and max(temps) - min(temps) >= 0.05
                      else (f"{temps[0]:.1f}" if temps else "—")),
                     "●" if h.get("id") == active_id else "",
                     tr("Not used") if h.get("exclude_check") else tr("Use")]
            for c, s in enumerate(cells):
                it = QtWidgets.QTableWidgetItem(s)
                it.setData(Qt.ItemDataRole.UserRole, h.get("id"))
                if c in (2, 4, 5, 6):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.hist_table.setItem(r, c, it)
        if not hist:
            self.hist_detail.setPlainText(tr("No calibration history yet."))

    def _selected_hist(self):
        """Return the calibration selected in the history table.

        Returns:
            The calibration (a dictionary from the history), or None when no row is selected.
        """
        items = self.hist_table.selectedItems()
        if not items:
            return None
        cid = items[0].data(Qt.ItemDataRole.UserRole)
        return next((h for h in self.store["history"] if h.get("id") == cid), None)

    def _hist_selected(self):
        """Show the details of the calibration selected in the history table.

        The details give the date and time, the slope, the voltage at pH 7, the temperature used when there was
        none, for a temperature calibration the temperature coefficient at pH 7, a note when the calibration is
        not used for the buffer check, and one line for each point: buffer, buffer pH, voltage, temperature,
        scatter, error, whether the buffer was freshly made or the same as last time, and whether it was used
        despite suspected degradation. If the calibration was used again later, the time is given too.
        """
        h = self._selected_hist()
        if not h:
            return
        lines = [tr("Calibrated: {t}", t=fmt_clock(h.get("time"), date=True, digits=0)),
                 tr("Slope: {k} mV/pH ({pct} %)   voltage at pH 7: {e0} mV",
                    k=f"{h['k25']:.3f}", pct=f"{h['k25'] / K25_THEORY * 100:.2f}", e0=f"{h['e0']:+.3f}"),
                 tr("Temperature used when none: {t} °C", t=f"{h.get('t_fallback', 25.0):g}"), ""]
        if h.get("mode") == "temperature":
            lines.insert(2, tr("Temperature calibration: temperature coefficient at pH 7 {c1} mV/K", c1=f"{h.get('e0_t', 0.0):+.3f}"))
        if h.get("exclude_check"):
            lines.insert(2, tr("This calibration is not used for the buffer check"))
        lines.append(tr("Buffer            pH(T)    E mV      T °C     scatter mV   error pH"))
        for p in h.get("points", []):
            name = fav_title({"name": p.get("name", ""), "nominal": p.get("nominal", 0.0)})
            lines.append(f"{name[:18]:<18}{p.get('ph', math.nan):7.3f}  {p.get('E', math.nan):9.2f}  "
                         f"{p.get('T', math.nan):7.2f}  {p.get('sd', math.nan):10.3f}  "
                         f"{p.get('residual', math.nan):+7.3f}  "
                         + (tr("freshly made") if p.get("bottle") == "new" else tr("same as last time"))
                         + ("  " + tr("(used despite suspected degradation)") if p.get("suspect") else ""))
        if h.get("applied"):
            lines += ["", tr("Used again: {t}", t=fmt_clock(h["applied"], date=True, digits=0))]
        self.hist_detail.setPlainText("\n".join(lines))

    def _use_selected(self):
        """Ask for the selected calibration to be used again (emits :attr:`useCal` with its id)."""
        h = self._selected_hist()
        if h:
            self.useCal.emit(h["id"])

    def _use_theory(self):
        """Ask to go back to theory, with no calibration (emits :attr:`useCal` with ``"theory"``)."""
        self.useCal.emit("theory")

    def _toggle_exclude(self):
        """Switch whether the selected calibration is used for the buffer check (emits :attr:`calFlag`)."""
        h = self._selected_hist()
        if h:
            self.calFlag.emit(h["id"], not h.get("exclude_check", False))

    def _save_history_csv(self):
        """Ask for a file name and save the calibration history as CSV.

        One line for each calibration: time, id, method, number of points, nominal pH of the buffers, slope
        [mV/pH at 25 °C, and % of theory], voltage at pH 7 [mV] and its temperature coefficient [mV/K], the
        temperature used when there was none [°C], the pH, voltage [mV], temperature [°C] and bottle of each
        point (separated by spaces), and whether the calibration is left out of the buffer check. The file is
        UTF-8 with a byte order mark. A message is shown if the file cannot be written.
        """
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, tr("Save calibration history"), "calibration_history.csv", "CSV (*.csv)")
        if not path:
            return
        lines = ["time,id,mode,points,buffers,slope_mV_per_pH_25C,slope_pct,e0_mV,e0_t_mV_per_K,t_fallback_C,"
                 "point_pH,point_E_mV,point_T_C,point_bottle,excluded_from_buffer_check\n"]
        for h in self.store["history"]:
            pts = h.get("points", [])
            lines.append(",".join([
                fmt_clock(h.get("time"), date=True, digits=0), str(h.get("id")), h.get("mode", "standard"),
                str(len(pts)),
                " ".join(f"{p.get('nominal', 0):.3f}" for p in pts),
                f"{h['k25']:.4f}", f"{h['k25'] / K25_THEORY * 100:.3f}", f"{h['e0']:.4f}",
                f"{h.get('e0_t', 0.0) or 0.0:.5f}",
                f"{h.get('t_fallback', 25.0):g}",
                " ".join(f"{p.get('ph', 0):.4f}" for p in pts),
                " ".join(f"{p.get('E', 0):.4f}" for p in pts),
                " ".join(f"{p.get('T', math.nan):.3f}" for p in pts),
                " ".join(p.get("bottle", "same") for p in pts),
                "yes" if h.get("exclude_check") else "no"]) + "\n")
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                f.writelines(lines)
        except OSError as e:   # for example, a file that is still open in Excel
            QtWidgets.QMessageBox.warning(self, tr("Save calibration history"), tr("Cannot write the file: {err}", err=e))

    # ------------------------------------------------------------ Window
    def _set_on_top(self, on, save=True):
        """Keep the window in front of the other windows, or stop doing so ("Always on top").

        Changing the window flag hides the window, so it is shown again if it was visible.

        Args:
            on: True to keep the window on top.
            save: Save the choice in the settings.
        """
        vis = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, bool(on))
        if vis:
            self.show()
        if save:
            self.settings["cal_on_top"] = bool(on)
            save_settings(self.settings)

    def closeEvent(self, ev):
        """Save the position and size of the window in the settings when it is closed.

        Args:
            ev: The Qt close event.
        """
        self.settings["cal_geometry"] = bytes(self.saveGeometry().toBase64()).decode()
        save_settings(self.settings)
        super().closeEvent(ev)

    def busy(self):
        """Check whether a calibration is being made.

        Returns:
            True if a measurement is in progress or there are measured points.
        """
        return self.meas is not None or bool(self.points)

    # ---- State carried over when the window is built again after the language is changed ----
    def export_state(self):
        """Return the state to carry over to a new window.

        When the display language is changed, the main window builds the calibration window again and passes
        this state to :meth:`import_state` of the new one, so that a calibration in progress is not lost.

        Returns:
            A dictionary with ``"points"`` (the measured points), ``"meas"`` (the measurement in progress, or
            None), ``"pending"`` (the calibration waiting for confirmation, or None), ``"mode"`` (the calibration
            method), ``"tab"`` (index of the current tab), ``"visible"`` (whether the window is shown),
            ``"geometry"`` (position and size as a ``QByteArray``), ``"bottle_new"`` (whether "Freshly made" is
            selected), ``"th_temp"`` (the thermometer reading entered [°C]) and ``"custom"`` (pH, name and
            "Add to favourites" of the buffer with any pH).
        """
        return {"points": self.points, "meas": self.meas, "pending": self._pending, "mode": self.mode(),
                "tab": self.tabs.currentIndex(),
                "visible": self.isVisible(), "geometry": self.saveGeometry(),
                "bottle_new": self.bottle_new.isChecked(), "th_temp": self.th_temp.value(),
                "custom": (self.custom_ph.value(), self.custom_name.text(), self.custom_fav.isChecked())}

    def import_state(self, st):
        """Restore the state of an earlier window.

        Restores the measured points, the calibration waiting for confirmation, the calibration method, the
        entries of the window, the measurement in progress (which goes on with the rows that arrive next), the
        current tab, and the position and size. Whether to show the window is left to the caller.

        Args:
            st: The dictionary returned by :meth:`export_state`.
        """
        self.points = list(st["points"])
        self._pending = st.get("pending")
        (self.mode_temp if st["mode"] == "temperature" else self.mode_std).setChecked(True)
        (self.bottle_new if st["bottle_new"] else self.bottle_same).setChecked(True)
        self.th_temp.setValue(st["th_temp"])
        ph, name, fav = st["custom"]
        self.custom_ph.setValue(ph)
        self.custom_name.setText(name)
        self.custom_fav.setChecked(fav)
        self.meas = st["meas"]
        if self.meas is not None:
            m = self.meas
            self._set_measuring_ui(True)
            rng = m.get("t_range")
            self.meas_title.setText(tr("Measuring {buf}. The value is taken "
                                       "automatically when the voltage is stable.", buf=fav_title(m["info"])) +
                                    (("  " + tr("(measure at {lo}–{hi} °C)", lo=rng[0], hi=rng[1])) if rng else ""))
            self._show_measure()
        self._refresh_points()
        self.tabs.setCurrentIndex(st["tab"])
        self.restoreGeometry(st["geometry"])
