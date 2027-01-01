# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Screen parts: the data store, the graphs, the traffic light, the tables and the judgement settings.

These parts are shared by the recording window and the viewer (:mod:`phlog.gui`); the calibration window
(:mod:`phlog.calwindow`) uses some of them too.

Main parts:

- Formatting: :func:`ch_label`, :func:`ch_short`, :func:`ch_unit`, :func:`fmt`, :func:`fmt_clock`,
  :func:`fmt_duration`, :func:`fmt_rate` and :func:`small_button`.
- Window size: :func:`fit_to_screen` and :class:`FitOnShow` keep a window inside the screen.
- :class:`DataStore`: the container of the recorded rows.
- :class:`TrafficLight`: the traffic light that shows the judgement (red, yellow, blue).
- :class:`PlotPanel`: the stacked graphs with the judgement strip; :class:`SelRegion` is the selected range.
- :class:`StatsTable`: the statistics of the selected range.
- :class:`EventTable`: the list of changes.
- :class:`StabilitySettings` and :class:`StableBox`: the judgement settings.
- :class:`LogView`: the log, with the command line to the Pico 2.

A *quantity* (channel) is named by its key in :data:`phlog.config.CHANNELS`, for example ``"pH_TC"`` or
``"E_mV"``. Times are epoch seconds unless stated otherwise.
"""

import math
import time
from datetime import datetime

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

from .analysis import BLUE, NONE, RED, STAT_ROWS, YELLOW
from .config import CHANNELS, FONT_SCALE, PLOTS, STABILITY_DEFAULTS
from .i18n import N_, tr
from .protocol import F, FIELDS, NFIELDS

#: Shorthand for ``QtCore.Qt``.
Qt = QtCore.Qt
# pyqtgraph options for all graphs: white background, dark axes and text, no antialiasing.
pg.setConfigOptions(background="w", foreground="#222", antialias=False)

#: Colour of each lamp of the traffic light, by judgement state.
LIGHT_COLOR = {BLUE: "#1e88e5", YELLOW: "#fbc02d", RED: "#e53935"}
#: Colour of each judgement state in the judgement strip, as ``(red, green, blue, alpha)``.
STRIP_BRUSH = {RED: (229, 57, 53, 200), YELLOW: (251, 192, 45, 220), BLUE: (30, 136, 229, 220)}


# ---------------------------------------------------------------- Formatting

def ch_label(ch):
    """Return the full label of a quantity in the display language.

    Args:
        ch: Key of the quantity in :data:`phlog.config.CHANNELS`.

    Returns:
        The translated label, for example ``"pH (temp. compensated)"``.
    """
    return tr(CHANNELS[ch]["label"])


def ch_short(ch):
    """Return the short label of a quantity in the display language.

    Args:
        ch: Key of the quantity in :data:`phlog.config.CHANNELS`.

    Returns:
        The translated short label, for example ``"pH comp."``.
    """
    return tr(CHANNELS[ch]["short"])


def ch_unit(ch):
    """Return the unit of a quantity.

    Args:
        ch: Key of the quantity in :data:`phlog.config.CHANNELS`.

    Returns:
        The unit as text, for example ``"pH"`` or ``"mV"``. It is not translated.
    """
    return CHANNELS[ch]["unit"]


def fmt(v, digits=4, sign=False):
    """Format a number with a fixed number of decimals.

    Args:
        v: The value, or None.
        digits: Number of decimals.
        sign: Always write the sign (``+`` or ``-``).

    Returns:
        The formatted text, or ``"—"`` (a dash) when ``v`` is None, NaN or infinite.
    """
    if v is None or v != v or (isinstance(v, float) and math.isinf(v)):
        return "—"
    return f"{v:+.{digits}f}" if sign else f"{v:.{digits}f}"


def fmt_clock(epoch, date=False, digits=1):
    """Format a time as local clock time.

    Args:
        epoch: Time as epoch seconds [s], or None.
        date: Put the date in front: ``YYYY-MM-DD HH:MM:SS`` instead of ``HH:MM:SS``.
        digits: Number of decimals of the seconds (0 for whole seconds). The fraction is cut off, not rounded.

    Returns:
        The formatted text, for example ``"14:03:27.4"``, or ``"—"`` (a dash) when ``epoch`` is None or NaN.
    """
    if epoch is None or epoch != epoch:
        return "—"
    dt = datetime.fromtimestamp(epoch)
    s = dt.strftime("%Y-%m-%d %H:%M:%S" if date else "%H:%M:%S")
    if digits:
        s += f".{int(dt.microsecond / 10 ** (6 - digits)):0{digits}d}"
    return s


def fmt_duration(s):
    """Format a length of time in units that suit its size, in the display language.

    ============== ====================
    Length         Form
    ============== ====================
    under 1 min    ``12.3 s``
    under 1 h      ``4 min 05.2 s``
    under 2 days   ``3 h 12 min``
    2 days or more ``5 d 7 h``
    ============== ====================

    Args:
        s: Length of time [s], or None.

    Returns:
        The formatted text, or ``"—"`` (a dash) when ``s`` is None or NaN.
    """
    if s is None or s != s:
        return "—"
    s = float(s)
    if s < 60:
        return tr("{s} s", s=f"{s:.1f}")
    if s < 3600:
        return tr("{m} min {s} s", m=int(s // 60), s=f"{s % 60:04.1f}")
    if s < 86400 * 2:
        return tr("{h} h {m} min", h=int(s // 3600), m=int(s % 3600 // 60))
    return tr("{d} d {h} h", d=int(s // 86400), h=int(s % 86400 // 3600))


def fmt_rate(r, ch):
    """Format a rate of change per second and per minute, with the sign.

    The value per second has the number of decimals of the quantity (``digits`` in
    :data:`phlog.config.CHANNELS`); the value per minute has one fewer, but at least one.

    Args:
        r: Rate of change [unit/s], or None.
        ch: Key of the quantity; it gives the unit and the number of decimals.

    Returns:
        The formatted text, for example ``"+0.0012 pH/s (+0.072 pH/min)"``, or ``"—"`` (a dash) when ``r`` is
        None or NaN.
    """
    if r is None or r != r:
        return "—"
    d, u = CHANNELS[ch]["digits"], ch_unit(ch)
    return tr("{a} {u}/s ({b} {u}/min)", a=f"{r:+.{d}f}", b=f"{r * 60:+.{max(d - 1, 1)}f}", u=u)


def small_button(text, tip="", slot=None):
    """Create a small tool button.

    Args:
        text: Text on the button.
        tip: Tool tip.
        slot: Callable connected to the ``clicked`` signal, or None.

    Returns:
        The new ``QToolButton``.
    """
    b = QtWidgets.QToolButton()
    b.setText(text)
    b.setToolTip(tip)
    b.setAutoRaise(False)
    if slot:
        b.clicked.connect(slot)
    return b


# ---------------------------------------------------------------- Window size

def fit_to_screen(win):
    """Correct the size and position of a window so that it does not extend beyond the screen.

    The screen here is the available area, which leaves out the taskbar. A window that is larger than this
    area is shrunk (including its frame, but not below 200 x 200 pixels), and a window that is partly outside
    is moved inside. A maximised or full-screen window is left alone.

    Args:
        win: The top-level window (a ``QWidget``).
    """
    scr = win.screen() or QtGui.QGuiApplication.primaryScreen()
    if scr is None:
        return
    if win.isMaximized() or win.isFullScreen():
        return   # a maximised or full-screen window is already fitted to the screen by the operating system
    avail = scr.availableGeometry()
    fg = win.frameGeometry()
    dw, dh = fg.width() - win.width(), fg.height() - win.height()
    w = min(fg.width(), avail.width())
    h = min(fg.height(), avail.height())
    if (w, h) != (fg.width(), fg.height()):
        win.resize(max(200, w - dw), max(200, h - dh))
        fg = win.frameGeometry()
    x = min(max(fg.x(), avail.left()), avail.right() - fg.width() + 1)
    y = min(max(fg.y(), avail.top()), avail.bottom() - fg.height() + 1)
    if (x, y) != (fg.x(), fg.y()):
        win.move(x, y)


class FitOnShow:
    """Mixin that fits a window into the screen the first time it is shown.

    Inherit it together with ``QMainWindow`` or another widget class, with the mixin first::

        class LiveWindow(FitOnShow, QtWidgets.QMainWindow):
            ...
    """

    def showEvent(self, ev):
        """Qt event handler: on the first show, call :func:`fit_to_screen` for this window.

        The call is made through a zero-length timer, so it runs after the show event has been handled.

        Args:
            ev: The ``QShowEvent``.
        """
        super().showEvent(ev)
        if not getattr(self, "_fitted", False):
            self._fitted = True
            QtCore.QTimer.singleShot(0, lambda: fit_to_screen(self))



# ---------------------------------------------------------------- Data store

class DataStore:
    """The recorded rows, held as one contiguous array per column.

    The columns are in the order of :data:`phlog.protocol.FIELDS`. The array is enlarged as needed when rows
    are appended.

    Attributes:
        a: Float array of shape ``(NFIELDS, capacity)``; ``a[i, :n]`` holds the values of column ``i``. The
            part beyond ``n`` is unused space.
        n: Number of rows held.
        path: Path of the data file that the rows belong to, or None. The store does not use it; the owner
            of the store sets it.
    """

    def __init__(self):
        """Create an empty store."""
        self.a = np.empty((NFIELDS, 0))
        self.n = 0
        self.path = None

    def clear(self):
        """Remove all rows. The allocated array is kept for reuse."""
        self.n = 0

    def _grow(self, need):
        """Enlarge the array so that it can hold at least ``need`` rows, keeping the rows held.

        The new capacity is the largest of ``need``, twice the present capacity and 8192 rows.

        Args:
            need: Number of rows that must fit.
        """
        cap = max(need, 2 * self.a.shape[1], 8192)
        new = np.empty((NFIELDS, cap))
        new[:, : self.n] = self.a[:, : self.n]
        self.a = new

    def append(self, rows):
        """Append rows at the end.

        Args:
            rows: Sequence of rows, each with one value per name in :data:`phlog.protocol.FIELDS`, in that
                order. Input that is empty or does not have this shape is ignored.
        """
        arr = np.asarray(rows, dtype=float)
        if arr.ndim != 2 or arr.shape[1] != NFIELDS or len(arr) == 0:
            return
        k = len(arr)
        if self.n + k > self.a.shape[1]:
            self._grow(self.n + k)
        self.a[:, self.n: self.n + k] = arr.T
        self.n += k

    def set_from(self, data):
        """Replace the contents with whole columns, for example those read from a data file.

        Args:
            data: Mapping from each name in :data:`phlog.protocol.FIELDS` to its values. All columns must
                have the length of ``data["epoch"]``.
        """
        n = len(data["epoch"])
        self.a = np.empty((NFIELDS, max(n, 8192)))
        for i, name in enumerate(FIELDS):
            self.a[i, :n] = data[name]
        self.n = n

    def col(self, name):
        """Return one column.

        Args:
            name: A name in :data:`phlog.protocol.FIELDS`, for example ``"pH_TC"``.

        Returns:
            The ``n`` values of the column, as a view of the array (not a copy).
        """
        return self.a[F[name], : self.n]

    @property
    def t(self):
        """The time of each row, which is the first column (``epoch``) [s], as a view of the array."""
        return self.a[0, : self.n]


# ---------------------------------------------------------------- Traffic light

class TrafficLight(QtWidgets.QWidget):
    """Traffic light that shows the judgement: blue for steady, yellow for stable, red for unstable.

    The lamps are in the same order as on a Japanese horizontal traffic signal: blue, yellow, red from the
    left. The lamp of the current state is lit; with :data:`phlog.analysis.NONE` all lamps are off.

    Attributes:
        state: The state shown: :data:`~phlog.analysis.BLUE`, :data:`~phlog.analysis.YELLOW`,
            :data:`~phlog.analysis.RED` or :data:`~phlog.analysis.NONE`.
    """

    #: Judgement states of the lamps, from left to right.
    ORDER = (BLUE, YELLOW, RED)

    def __init__(self, parent=None, height=74):
        """Create the traffic light with all lamps off.

        Args:
            parent: Parent widget.
            height: Height of the widget [pixels]. The minimum width is 2.8 times the height.
        """
        super().__init__(parent)
        self.state = NONE
        self._h = height
        self.setMinimumSize(int(height * 2.8), height)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)

    def set_state(self, s):
        """Set the state to show, and repaint if it has changed.

        Args:
            s: :data:`~phlog.analysis.BLUE`, :data:`~phlog.analysis.YELLOW`, :data:`~phlog.analysis.RED`, or
                :data:`~phlog.analysis.NONE` for all lamps off.
        """
        if s != self.state:
            self.state = s
            self.update()

    def sizeHint(self):
        """Return the preferred size: 3.5 times the height wide, and the height given to ``__init__``."""
        return QtCore.QSize(int(self._h * 3.5), self._h)

    def paintEvent(self, ev):
        """Qt event handler: paint the housing and the three lamps.

        The lamp of the current state is painted bright, with a highlight; the other lamps are painted dark,
        in a dull shade of their colour.

        Args:
            ev: The ``QPaintEvent``.
        """
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        d = min(h * 0.74, (w - 12) / 4.2)
        gap = d * 0.3
        bw = 3 * d + 4 * gap
        x0 = (w - bw) / 2
        housing = QtCore.QRectF(x0, (h - d - 2 * gap) / 2, bw, d + 2 * gap)
        p.setPen(QtGui.QPen(QtGui.QColor("#222"), 1.5))
        p.setBrush(QtGui.QColor("#3a3d42"))
        p.drawRoundedRect(housing, d * 0.25, d * 0.25)
        for k, s in enumerate(self.ORDER):
            cx = x0 + gap + d / 2 + k * (d + gap)
            cy = h / 2
            rect = QtCore.QRectF(cx - d / 2, cy - d / 2, d, d)
            col = QtGui.QColor(LIGHT_COLOR[s])
            if s == self.state:
                g = QtGui.QRadialGradient(cx - d * 0.15, cy - d * 0.15, d * 0.7)
                g.setColorAt(0.0, col.lighter(160))
                g.setColorAt(0.6, col)
                g.setColorAt(1.0, col.darker(130))
                p.setBrush(QtGui.QBrush(g))
                p.setPen(QtGui.QPen(col.darker(150), 1.5))
            else:
                p.setBrush(QtGui.QColor.fromHsv(col.hsvHue(), int(col.hsvSaturation() * 0.35), 70))
                p.setPen(QtGui.QPen(QtGui.QColor("#202020"), 1))
            p.drawEllipse(rect)
        p.end()


# ---------------------------------------------------------------- Graphs

class SelRegion(pg.LinearRegionItem):
    """The range of the range selection, drawn on a graph.

    The mouse pointer is a hand inside the range (a closed hand while the range is dragged) and a left-right
    arrow on its edges.
    """

    def __init__(self, values):
        """Create the range.

        Args:
            values: The two edges of the range on the time axis, ``(t0, t1)`` [s].
        """
        super().__init__(values=values, brush=pg.mkBrush(255, 165, 0, 40), pen=pg.mkPen("#e67e22", width=2),
                         hoverBrush=pg.mkBrush(255, 165, 0, 70))
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        for line in self.lines:
            line.setCursor(Qt.CursorShape.SizeHorCursor)
            line.setHoverPen(pg.mkPen("#d35400", width=4))

    def mouseDragEvent(self, ev):
        """pyqtgraph event handler: show the closed hand while the range is dragged with the left button.

        Args:
            ev: The mouse drag event of pyqtgraph.
        """
        if ev.button() == Qt.MouseButton.LeftButton:
            if ev.isStart():
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
            elif ev.isFinish():
                self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().mouseDragEvent(ev)


class PlotPanel(QtWidgets.QWidget):
    """Graphs stacked vertically, with a common time axis, and the judgement strip.

    - The height ratio of the graphs can be changed by dragging the borders between them (``QSplitter``). The
      graphs grow and shrink with the window.
    - The "Show" check boxes at the top choose the quantities and the judgement strip to show. The graphs that
      are shown share the height among themselves.
    - The judgement strip (with the time scale) is fixed at the bottom. When the strip is hidden, the lowest
      graph shows the time scale.
    - Each graph has reset buttons for its X axis and its Y axis.

    The graphs are those of :data:`phlog.config.PLOTS`. Each has a key (for example ``"ph"``) and draws one or
    more quantities. In the names below, a *graph key* is such a key, and ``"strip"`` stands for the judgement
    strip.

    Signals:

    - ``regionChanged(t0, t1)``: the selected range was shown or moved. The arguments are its start and its end
      [s], with ``t0 <= t1``.
    - ``manualRange()``: the user moved the X axis with the mouse (drag or zoom). The recording window turns off
      "Follow latest" on it.
    - ``resetXRequested()``: the "↔ X" button of a graph was pressed.
    - ``visibilityChanged(key, on)``: a quantity or the judgement strip was shown or hidden. ``key`` is the key
      of the quantity or ``"strip"``; ``on`` tells whether it is shown now.
    - ``sizesChanged(sizes)``: the heights of the graphs were changed by dragging a border or with "Equal
      heights". ``sizes`` maps each graph key to its height [pixels].

    Attributes:
        visible: Maps each quantity key and ``"strip"`` to whether it is shown.
        t: Time of each row of the data shown [s].
        ys: Maps each quantity key to its values, one per row.
        region_on: Whether the range selection is on.
        plot_of: Maps each quantity key to the key of the graph that draws it.
        checks: Maps each quantity key and ``"strip"`` to its "Show" check box.
        readout: Label above the graphs with the time and the values under the mouse pointer.
        splitter: The ``QSplitter`` that holds the graphs.
        views: Maps each graph key to its ``pg.PlotWidget``.
        plots: Maps each graph key to its ``pg.PlotItem``.
        curves: Maps each quantity key to its curve.
        regions: Maps each graph key to its :class:`SelRegion`; empty while the range selection is off.
        vlines: Maps each graph key to the vertical line that follows the mouse pointer.
        marks: Maps each graph key to the items that mark the changes: ``"line"`` (values before and after),
            ``"pts"`` (10 % and 90 % points) and ``"texts"`` (labels).
        btns: Maps each graph key to the proxy widget that holds its reset buttons.
        legends: Maps the key of each graph that draws more than one quantity to its legend.
        master: The plot item whose X axis the other graphs and the strip follow.
        strip_view: The ``pg.PlotWidget`` of the judgement strip.
        strip: The ``pg.PlotItem`` of the judgement strip.
        strip_bars: Maps each judgement state (red, yellow, blue) to the bars of that colour in the strip.
    """

    #: Signal ``(t0, t1)``. The selected range was shown or moved; start and end [s].
    regionChanged = QtCore.Signal(float, float)
    #: Signal ``()``. The user moved the X axis with the mouse.
    manualRange = QtCore.Signal()
    #: Signal ``()``. The "↔ X" button of a graph was pressed.
    resetXRequested = QtCore.Signal()
    #: Signal ``(key, on)``. The quantity (or ``"strip"``), and whether it is shown.
    visibilityChanged = QtCore.Signal(str, bool)
    #: Signal ``(sizes)``. Graph key -> height [pixels].
    sizesChanged = QtCore.Signal(dict)

    def __init__(self, parent=None, visible=None, sizes=None):
        """Build the graphs, the "Show" check boxes and the judgement strip.

        Args:
            parent: Parent widget.
            visible: Mapping from quantity key or ``"strip"`` to whether it is shown. Everything not named is
                shown; unknown keys are ignored.
            sizes: Mapping from graph key to height [pixels], as returned by :meth:`sizes`, or None to leave
                the heights as they are.
        """
        super().__init__(parent)
        self.visible = {ch: True for ch in CHANNELS}
        self.visible["strip"] = True
        self.visible.update({k: bool(v) for k, v in (visible or {}).items() if k in self.visible})
        self.t = np.zeros(0)
        self.ys = {}
        self.region_on = False
        self._sync = False
        self.plot_of = {}  # quantity -> key of its graph

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)

        bar = QtWidgets.QHBoxLayout()
        bar.setContentsMargins(4, 0, 4, 0)
        bar.addWidget(QtWidgets.QLabel(tr("Show:")))
        self.checks = {}
        for key in [ch for _, _, chans in PLOTS for ch in chans] + ["strip"]:
            cb = QtWidgets.QCheckBox(ch_short(key) if key != "strip" else tr("Judgement strip"))
            cb.setChecked(self.visible[key])
            cb.toggled.connect(lambda on, k=key: self.set_visible(k, on))
            bar.addWidget(cb)
            self.checks[key] = cb
        bar.addStretch(1)
        b = QtWidgets.QPushButton(tr("Equal heights"))
        b.setToolTip(tr("Drag the borders between the graphs to change their height ratio. This button makes "
                        "them equal again."))
        b.clicked.connect(self.equalize)
        bar.addWidget(b)
        lay.addLayout(bar)

        self.readout = QtWidgets.QLabel(" ")
        self.readout.setTextFormat(Qt.TextFormat.PlainText)
        self.readout.setStyleSheet("color:#333; padding:2px 6px;")
        # Long text must not change the width of the graphs (if it did, the graphs would shift sideways when
        # the mouse moves).
        self.readout.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Fixed)
        self.readout.setMinimumWidth(1)
        lay.addWidget(self.readout)
        self.splitter = QtWidgets.QSplitter(Qt.Orientation.Vertical)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(7)
        self.splitter.setStyleSheet("QSplitter::handle{background:#dfe5ec;} QSplitter::handle:hover{background:#b9c6d6;}")
        self.splitter.splitterMoved.connect(lambda *a: self.sizesChanged.emit(self.sizes()))
        lay.addWidget(self.splitter, 1)

        self.views, self.plots, self.curves, self.regions, self.vlines, self.marks, self.btns = {}, {}, {}, {}, {}, {}, {}
        self.legends = {}
        self.master = None
        for key, label, chans in PLOTS:
            view = pg.PlotWidget(axisItems={"bottom": pg.DateAxisItem()})
            view.setMinimumHeight(70)
            p = view.getPlotItem()
            p.showGrid(x=True, y=True, alpha=0.25)
            p.setLabel("left", tr(label))
            p.getAxis("left").setWidth(78)
            p.hideButtons()
            p.vb.setAutoVisible(y=True)
            if len(chans) > 1:
                self.legends[key] = p.addLegend(offset=(8, 4), labelTextSize="8pt")
            for ch in chans:
                info = CHANNELS[ch]
                curve = p.plot(pen=pg.mkPen(info["color"], width=1.4 if ch == chans[0] else 1.0))
                curve.setDownsampling(auto=True, method="peak")
                curve.setClipToView(True)
                self.curves[ch] = curve
                self.plot_of[ch] = key
            if self.master is None:
                self.master = p
            else:
                p.setXLink(self.master)
            p.vb.sigRangeChangedManually.connect(self._on_manual)
            vl = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen((90, 90, 90), width=1, style=Qt.PenStyle.DashLine))
            vl.hide()
            p.addItem(vl, ignoreBounds=True)
            mk_line = pg.PlotDataItem(pen=pg.mkPen("#e67e22", width=2, style=Qt.PenStyle.DashLine))
            mk_pts = pg.ScatterPlotItem(size=8, pen=pg.mkPen("#e67e22"), brush=pg.mkBrush(255, 255, 255))
            p.addItem(mk_line, ignoreBounds=True)
            p.addItem(mk_pts, ignoreBounds=True)
            self.marks[key] = {"line": mk_line, "pts": mk_pts, "texts": []}
            self.views[key], self.plots[key], self.vlines[key] = view, p, vl
            self._add_buttons(key, p)
            self.splitter.addWidget(view)
            view.scene().sigMouseMoved.connect(lambda pos, k=key: self._mouse_moved(self.plots[k], pos))

        self.strip_view = pg.PlotWidget(axisItems={"bottom": pg.DateAxisItem()})
        self.strip_view.setFixedHeight(58)
        self.strip = self.strip_view.getPlotItem()
        self.strip.setXLink(self.master)
        self.strip.getAxis("left").setWidth(78)
        self.strip.getAxis("left").setTicks([[(0.5, tr("Judge"))]])
        self.strip.setMouseEnabled(x=True, y=False)
        self.strip.setYRange(0, 1, padding=0)
        self.strip.hideButtons()
        self.strip.vb.sigRangeChangedManually.connect(self._on_manual)
        self.strip_bars = {}
        for s, brush in STRIP_BRUSH.items():
            bar = pg.BarGraphItem(x0=[0.0], x1=[0.0], y0=0.0, height=1.0, brush=pg.mkBrush(*brush), pen=pg.mkPen(None))
            self.strip.addItem(bar)
            self.strip_bars[s] = bar
        lay.addWidget(self.strip_view)
        self.strip_view.scene().sigMouseMoved.connect(lambda pos: self._mouse_moved(self.strip, pos))
        self._relayout()
        if sizes:
            self.set_sizes(sizes)

    # ---- Reset buttons of each graph ----
    def _add_buttons(self, key, p):
        """Put the "↔ X" and "↕ Y" reset buttons on a graph.

        "↔ X" emits :attr:`resetXRequested`; "↕ Y" resets the Y axis of this graph (:meth:`reset_y`). The
        buttons sit inside the plot item and are kept at the top right of the graph by :meth:`_place_buttons`.

        Args:
            key: Graph key.
            p: The ``pg.PlotItem`` of the graph.
        """
        w = QtWidgets.QWidget()
        w.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        hl = QtWidgets.QHBoxLayout(w)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(2)
        style = ("QToolButton{background:rgba(255,255,255,215);border:1px solid #9aa;border-radius:3px;"
                 f"padding:0px 5px;font-size:{8 * FONT_SCALE:g}pt;}} QToolButton:hover{{background:#e8f0ff;}}")
        bx = small_button(tr("↔ X"), tr("Reset the X axis (back to following the latest)"), self.resetXRequested.emit)
        by = small_button(tr("↕ Y"), tr("Reset the Y axis of this graph (auto)"), lambda _=False, k=key: self.reset_y(k))
        for b in (bx, by):
            b.setStyleSheet(style)
            hl.addWidget(b)
        proxy = QtWidgets.QGraphicsProxyWidget(p)
        proxy.setWidget(w)
        proxy.setZValue(1000)
        self.btns[key] = proxy
        p.vb.sigResized.connect(lambda *a, k=key: self._place_buttons(k))

    def _place_buttons(self, key):
        """Move the reset buttons of a graph to the top right corner of its plotting area.

        Args:
            key: Graph key.
        """
        p, proxy = self.plots[key], self.btns[key]
        r = p.vb.geometry()
        proxy.setPos(r.right() - proxy.size().width() - 3, r.top() + 3)

    # ---- Layout ----
    def _plot_shown(self, key):
        """Return whether a graph is shown, that is, whether at least one of its quantities is shown.

        Args:
            key: Graph key.
        """
        return any(self.visible[ch] for k, _, chans in PLOTS if k == key for ch in chans)

    def _relayout(self):
        """Apply :attr:`visible` to the curves, the legends, the graphs and the judgement strip.

        A graph is hidden when none of its quantities is shown. The first graph that is shown (the judgement
        strip, when no graph is shown) becomes the master of the X axis (see :meth:`_set_master`), and the time
        scale is put on the judgement strip or, when the strip is hidden, on the lowest graph that is shown.
        """
        shown = []
        for key, _, chans in PLOTS:
            for ch in chans:
                self.curves[ch].setVisible(self.visible[ch])
            if key in self.legends:  # the legend lists only the quantities that are shown
                lg = self.legends[key]
                lg.clear()
                for ch in chans:
                    if self.visible[ch]:
                        lg.addItem(self.curves[ch], ch_label(ch))
            on = self._plot_shown(key)
            self.views[key].setVisible(on)
            if on:
                shown.append(key)
        self.strip_view.setVisible(self.visible["strip"])
        self._set_master(self.plots[shown[0]] if shown else (self.strip if self.visible["strip"] else None))
        # Time scale: on the judgement strip if it is shown, otherwise on the lowest graph
        for key in self.plots:
            last = bool(not self.visible["strip"] and shown and key == shown[-1])
            ax = self.plots[key].getAxis("bottom")
            ax.setStyle(showValues=last)
            ax.setHeight(None if last else 6)

    def _set_master(self, new):
        """Make a graph that is shown the master to which the X axes are aligned.

        The other graphs follow the X axis of the master. If the master is hidden, they follow it with the
        width it had when it was hidden, and the X axis is displaced (the latest data goes off the screen).

        The X range shown is kept across the change.

        Args:
            new: The plot item that becomes the master. Nothing is done when it is None or already the master.
        """
        if new is None or new is self.master:
            return
        xr = self.master.vb.viewRange()[0]
        new.setXLink(None)
        self.master = new
        for p in list(self.plots.values()) + [self.strip]:
            if p is not new:
                p.setXLink(new)
        self.set_x(xr[0], xr[1])

    def set_visible(self, key, on):
        """Show or hide a quantity or the judgement strip.

        The "Show" check box is set to match, the layout is updated and :attr:`visibilityChanged` is emitted.
        Nothing happens when the key is unknown or the state does not change.

        Args:
            key: Key of the quantity, or ``"strip"`` for the judgement strip.
            on: True to show, False to hide.
        """
        if key in self.visible and self.visible[key] != bool(on):
            self.visible[key] = bool(on)
            if key in self.checks and self.checks[key].isChecked() != bool(on):
                self.checks[key].blockSignals(True)
                self.checks[key].setChecked(bool(on))
                self.checks[key].blockSignals(False)
            self._relayout()
            self.visibilityChanged.emit(key, bool(on))

    # ---- Height ratio ----
    def sizes(self):
        """Return the heights of the graphs.

        Returns:
            A dict that maps each graph key to its height in the splitter [pixels].
        """
        return {key: int(h) for key, h in zip([k for k, _, _ in PLOTS], self.splitter.sizes())}

    def set_sizes(self, sizes):
        """Set the heights of the graphs.

        Args:
            sizes: Mapping from graph key to height [pixels]. A graph that is not named gets 100; a value
                below 1 counts as 1.
        """
        keys = [k for k, _, _ in PLOTS]
        self.splitter.setSizes([max(1, int(sizes.get(k, 100))) for k in keys])

    def equalize(self):
        """Give the graphs that are shown equal heights, and emit :attr:`sizesChanged`."""
        keys = [k for k, _, _ in PLOTS]
        total = sum(self.splitter.sizes()) or 300 * len(keys)
        n = max(1, sum(1 for k in keys if self.views[k].isVisible()))
        self.splitter.setSizes([total // n if self.views[k].isVisible() else 0 for k in keys])
        self.sizesChanged.emit(self.sizes())

    # ---- Data ----
    def set_data(self, t, ys):
        """Set the data that the curves draw.

        Values that are not finite (NaN) leave a gap in the curve. If the range selection was turned on while
        there was no data, the range is shown now, once there are two rows or more.

        Args:
            t: Time of each row [s].
            ys: Mapping from quantity key to its values, one per row. The curve of a quantity that is missing,
                or whose length differs from that of ``t``, is emptied.
        """
        self.t = t
        if getattr(self, "_region_wait", False) and len(t) >= 2:
            self.set_region(True)
        self.ys = ys
        for ch, c in self.curves.items():
            y = ys.get(ch)
            if y is None or len(y) != len(t):
                c.setData([], [])
            else:
                c.setData(t, y, connect="finite")

    def set_states(self, t, states):
        """Draw the judgement over time on the judgement strip.

        Consecutive rows with the same state become one bar in the colour of the state (see
        :data:`STRIP_BRUSH`). A bar runs from the first row of its state to the first row of the next state;
        the last bar ends at the last row. Rows with :data:`phlog.analysis.NONE` are left blank.

        Args:
            t: Time of each row [s].
            states: Judgement state of each row (:data:`~phlog.analysis.RED`, :data:`~phlog.analysis.YELLOW`,
                :data:`~phlog.analysis.BLUE` or :data:`~phlog.analysis.NONE`). If the lengths of ``t`` and
                ``states`` differ, only the rows that both have are used.
        """
        n = min(len(t), len(states))
        if n == 0:
            for bar in self.strip_bars.values():
                bar.setOpts(x0=[0.0], x1=[0.0])
            return
        st = np.asarray(states[:n])
        tt = t[:n]
        cp = np.flatnonzero(np.diff(st)) + 1
        starts = np.concatenate(([0], cp))
        ends = np.concatenate((cp, [n]))
        x0 = tt[starts]
        x1 = np.where(ends < n, tt[np.minimum(ends, n - 1)], tt[-1])
        sv = st[starts]
        for s, bar in self.strip_bars.items():
            m = sv == s
            if m.any():
                bar.setOpts(x0=x0[m], x1=x1[m])
            else:
                bar.setOpts(x0=[0.0], x1=[0.0])

    def set_events(self, ch, events, digits=4):
        """Mark the changes on the graph of the judged quantity.

        The marks on all graphs are removed first. Then, on the graph of ``ch``:

        - for each of the last 300 changes, an orange dashed line at the value before (from the start of the
          period averaged for it to the time the value left the steady state) and one at the value after (over
          the period averaged for it), and circles at the 10 % and 90 % points of the change;
        - for each of the last 60 changes, a label with the direction (▲ or ▼) and the size of the change.

        Args:
            ch: Key of the quantity whose graph gets the marks. With None or an unknown key the marks are only
                removed.
            events: The changes, as a list of :class:`phlog.analysis.StepEvent`.
            digits: Number of decimals of the size of the change in the labels.
        """
        for key, mk in self.marks.items():
            mk["line"].setData([], [])
            mk["pts"].setData([], [])
            for ti in mk["texts"]:
                self.plots[key].removeItem(ti)
            mk["texts"] = []
        key = self.plot_of.get(ch)
        if key is None or not events:
            return
        mk = self.marks[key]
        xs, ys, px, py = [], [], [], []
        for ev in events[-300:]:
            xs += [ev.before_t0, ev.t_depart, np.nan, ev.after_t0, ev.after_t1, np.nan]
            ys += [ev.before, ev.before, np.nan, ev.after, ev.after, np.nan]
            for f, tq in ((0.1, ev.t10), (0.9, ev.t90)):
                if tq == tq:
                    px.append(tq)
                    py.append(ev.before + f * ev.delta)
        mk["line"].setData(np.array(xs), np.array(ys), connect="finite")
        mk["pts"].setData(px, py)
        for ev in events[-60:]:
            arrow = "▲" if ev.delta > 0 else "▼"
            ti = pg.TextItem(f"{arrow}{ev.delta:+.{digits}f}", color="#b35400", anchor=(0, 1 if ev.delta > 0 else 0))
            ti.setPos(ev.after_t1, ev.after)
            self.plots[key].addItem(ti, ignoreBounds=True)
            mk["texts"].append(ti)

    def set_prediction(self, ch, t0=None, t1=None, value=None):
        """Draw the predicted stable value as a dotted line (erase it when ``ch`` is None).

        Args:
            ch: Key of the quantity whose graph gets the line, or None to erase the line.
            t0: Time at which the line starts [s].
            t1: Time at which the line ends [s].
            value: The predicted stable value. With None or NaN the line is erased.
        """
        if not hasattr(self, "_pred"):
            self._pred = {}
            for key, p in self.plots.items():
                item = pg.PlotDataItem(pen=pg.mkPen("#8e44ad", width=2, style=Qt.PenStyle.DotLine))
                p.addItem(item)
                self._pred[key] = item
        key = self.plot_of.get(ch) if ch else None
        for k, item in self._pred.items():
            if k == key and value is not None and value == value:
                item.setData([t0, t1], [value, value])
            else:
                item.setData([], [])

    # ---- View range ----
    def follow(self, span):
        """Show the latest ``span`` seconds (the whole data when ``span`` is None).

        When the data is shorter than ``span``, the view starts at the beginning of the data. A margin of 1 %
        of the time shown (1 s at least) is left to the right of the latest row.

        Args:
            span: Length of time to show [s], or None for the whole data.

        Returns:
            True if the range was set, False if there is no data.
        """
        if len(self.t) == 0:
            return False
        first, last = float(self.t[0]), float(self.t[-1])
        x0 = first if span is None else max(first, last - span)
        self.set_x(x0, last + max(1.0, (last - x0) * 0.01))
        return True

    def set_x(self, t0, t1, padding=0.0):
        """Set the range of the X axis from the program.

        The resulting range is remembered, to tell it apart from a range that was moved with the mouse (see
        :meth:`_on_manual`).

        Args:
            t0: Start of the range [s].
            t1: End of the range [s].
            padding: Margin added on both sides, as a fraction of the range.
        """
        self.master.setXRange(t0, t1, padding=padding)
        self._x_ref = tuple(self.master.vb.viewRange()[0])

    def view_all(self):
        """Show the whole data: the whole time range, and the Y axes on automatic."""
        self.follow(None)
        self.reset_y()

    def reset_y(self, key=None):
        """Put the Y axis back on automatic, scaled to the data in the time range shown.

        Args:
            key: Graph key, or None for all graphs.
        """
        for k, p in self.plots.items():
            if key is None or k == key:
                p.vb.enableAutoRange(axis=pg.ViewBox.YAxis)
                p.vb.setAutoVisible(y=True)

    def show_range(self, t0, t1):
        """Show a time range, with a margin of 2 % on both sides, and put the Y axes back on automatic.

        Args:
            t0: Start of the range [s].
            t1: End of the range [s].
        """
        self.set_x(t0, t1, padding=0.02)
        self.reset_y()

    def x_range(self):
        """Return the range of the X axis that is shown, as ``[t0, t1]`` [s]."""
        return self.master.vb.viewRange()[0]

    def _on_manual(self, *a):
        """Handle a view range that was moved with the mouse.

        :attr:`manualRange` is emitted only when the X axis has moved (an operation on the Y axis alone must
        not turn off following the latest data).

        Args:
            *a: Arguments of the pyqtgraph signal (not used).
        """
        xr = tuple(self.master.vb.viewRange()[0])
        ref = getattr(self, "_x_ref", None)
        self._x_ref = xr
        if ref is not None:
            tol = 1e-9 * max(1.0, abs(xr[1] - xr[0]))
            if abs(xr[0] - ref[0]) <= tol and abs(xr[1] - ref[1]) <= tol:
                return
        self.manualRange.emit()

    # ---- Range selection ----
    def set_region(self, on, rng=None):
        """Turn the range selection on or off.

        When it is turned on, the range is drawn on every graph and :attr:`regionChanged` is emitted. When it
        is turned off, the range is removed from the graphs.

        Args:
            on: True to show the range, False to remove it.
            rng: The range to select, ``(t0, t1)`` [s]. With None, the range is put on the middle of the data
                in view: from 30 % to 70 % of the part of the X range shown that has data (of the whole data,
                when the X range shown has none). If there is no data yet, the range is shown once data has
                arrived (see :meth:`set_data`).
        """
        self.region_on = bool(on)
        self._region_wait = False
        if on:
            if rng is None:
                if len(self.t) == 0:
                    self._region_wait = True   # no data yet: show the range when the first data arrives
                    return
                x0, x1 = self.x_range()
                x0, x1 = max(x0, float(self.t[0])), min(x1, float(self.t[-1]))
                if x1 <= x0:                   # no data in the range shown: put it in the middle of the whole data
                    x0, x1 = float(self.t[0]), float(self.t[-1])
                w = x1 - x0
                rng = (x0 + 0.3 * w, x0 + 0.7 * w)
            for key, p in self.plots.items():
                if key not in self.regions:
                    r = SelRegion(rng)
                    r.setZValue(-5)
                    r.sigRegionChanged.connect(self._region_moved)
                    p.addItem(r, ignoreBounds=True)
                    self.regions[key] = r
                else:
                    self.regions[key].setRegion(rng)
            self.regionChanged.emit(*sorted(rng))
        else:
            for key, r in self.regions.items():
                self.plots[key].removeItem(r)
            self.regions = {}

    def region(self):
        """Return the selected range.

        Returns:
            ``(t0, t1)`` [s] with ``t0 <= t1``, or None when the range selection is off or no range is shown.
        """
        if not self.region_on or not self.regions:
            return None
        return tuple(sorted(next(iter(self.regions.values())).getRegion()))

    def _region_moved(self, src):
        """Copy a range that the user moved on one graph to the other graphs, and emit :attr:`regionChanged`.

        Args:
            src: The :class:`SelRegion` that was moved.
        """
        if self._sync:
            return
        self._sync = True
        rng = src.getRegion()
        for r in self.regions.values():
            if r is not src:
                r.setRegion(rng)
        self._sync = False
        self.regionChanged.emit(*sorted(rng))

    # ---- Mouse ----
    def _mouse_moved(self, p, pos):
        """Follow the mouse pointer with the vertical lines and the readout.

        A vertical line is put at the time under the pointer on every graph, and :attr:`readout` shows the
        time of the nearest row and the values of the quantities that are shown. The lines are hidden when
        there is no data or the pointer is outside the plotting area.

        Args:
            p: The plot item (a graph or the judgement strip) whose scene reported the movement.
            pos: Position of the pointer in scene coordinates.
        """
        if len(self.t) == 0 or not p.vb.sceneBoundingRect().contains(pos):
            for vl in self.vlines.values():
                vl.hide()
            return
        x = p.vb.mapSceneToView(pos).x()
        for vl in self.vlines.values():
            vl.setPos(x)
            vl.show()
        i = int(np.clip(np.searchsorted(self.t, x), 0, len(self.t) - 1))
        if i > 0 and abs(self.t[i - 1] - x) < abs(self.t[i] - x):
            i -= 1
        parts = [fmt_clock(self.t[i], date=True)]
        for ch in CHANNELS:
            if self.visible[ch] and ch in self.ys and len(self.ys[ch]) > i:
                parts.append(f"{ch_label(ch)} {fmt(self.ys[ch][i], CHANNELS[ch]['digits'])} {ch_unit(ch)}")
        self.readout.setText("   ".join(parts))


# ---------------------------------------------------------------- Statistics table

class StatsTable(QtWidgets.QWidget):
    """Table of the statistics of the selected range (the "Range statistics" tab).

    There is one column per quantity and one row per statistic of :data:`phlog.analysis.STAT_ROWS`. A line
    above the table tells the range, and a button copies the table to the clipboard.

    Attributes:
        channels: Keys of the quantities, in the order of the columns.
        info: Label above the table: the range, or a hint when no range is selected.
        table: The ``QTableWidget``.
    """

    def __init__(self, channels, parent=None):
        """Build the empty table.

        Args:
            channels: Keys of the quantities to show, one column each.
            parent: Parent widget.
        """
        super().__init__(parent)
        self.channels = list(channels)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.info = QtWidgets.QLabel()
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        self.table = QtWidgets.QTableWidget(len(STAT_ROWS), len(self.channels))
        self.table.setHorizontalHeaderLabels([f"{ch_short(c)}\n[{ch_unit(c)}]" for c in self.channels])
        self.table.setVerticalHeaderLabels([tr(lbl) for _, lbl in STAT_ROWS])
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.table, 1)
        row = QtWidgets.QHBoxLayout()
        b = QtWidgets.QPushButton(tr("Copy table (for Excel)"))
        b.clicked.connect(self.copy)
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        self._last = None
        self.clear()

    def clear(self):
        """Empty the table and show the hint that tells how to select a range."""
        self.table.clearContents()
        self.info.setText(tr("Choose a range with \"Select range\" above the graphs to see statistics here."))
        self._last = None

    def show_stats(self, info, res):
        """Show the statistics of a range, as returned by :func:`phlog.analysis.range_stats`.

        The values have the number of decimals of the quantity; the standard deviation and the standard error
        have one more, the slope has a sign, and the number of points is a whole number. The cells of the
        minimum and the maximum have the time of that value as a tool tip.

        Args:
            info: The range: a dict with ``"t0"`` and ``"t1"`` (start and end [s]) and ``"rows"`` (number of
                rows in the range).
            res: Mapping from quantity key to a dict of its statistics, by the keys of
                :data:`phlog.analysis.STAT_ROWS` (and ``"t_min"``, ``"t_max"`` for the times of the minimum and
                the maximum). A statistic that is missing or NaN is shown as a dash.
        """
        self._last = (info, res)
        dur = info["t1"] - info["t0"]
        self.info.setText(tr("Range {t0} – {t1} ({dur}, {rows} rows)", t0=fmt_clock(info["t0"], date=True),
                             t1=fmt_clock(info["t1"]), dur=fmt_duration(dur), rows=info["rows"]))
        for c, ch in enumerate(self.channels):
            r = res.get(ch, {})
            d = CHANNELS[ch]["digits"]
            for k, (key, _) in enumerate(STAT_ROWS):
                v = r.get(key, math.nan)
                if key == "n":
                    s = str(int(v)) if v == v else "—"
                elif key in ("sd", "sem"):
                    s = fmt(v, d + 1)
                elif key == "slope":
                    s = fmt(v, d, sign=True)
                else:
                    s = fmt(v, d)
                it = QtWidgets.QTableWidgetItem(s)
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if key in ("min", "max") and f"t_{key}" in r:
                    it.setToolTip(fmt_clock(r[f"t_{key}"], date=True))
                self.table.setItem(k, c, it)

    def copy(self):
        """Copy the statistics shown to the clipboard as tab-separated text, for pasting into a spreadsheet.

        The first line gives the range (start, end and length [s]), the second the quantities with their
        units, and then there is one line per statistic. The values are written with full precision, not as
        rounded in the table; a value that is NaN is left empty. Nothing is copied when no statistics are
        shown.
        """
        if not self._last:
            return
        info, res = self._last
        lines = [f"{tr('Range')}\t{fmt_clock(info['t0'], date=True)}\t{fmt_clock(info['t1'], date=True)}\t{info['t1'] - info['t0']:.1f} s",
                 "\t" + "\t".join(f"{ch_label(c)} [{ch_unit(c)}]" for c in self.channels)]
        for key, lbl in STAT_ROWS:
            vals = []
            for ch in self.channels:
                v = res.get(ch, {}).get(key, math.nan)
                vals.append("" if v != v else (str(int(v)) if key == "n" else repr(float(v))))
            lines.append(tr(lbl) + "\t" + "\t".join(vals))
        QtWidgets.QApplication.clipboard().setText("\n".join(lines))


# ---------------------------------------------------------------- List of changes

#: Column headings of the list of changes (in English; translated with :func:`phlog.i18n.tr` when shown).
EVENT_COLS = [N_("No."), N_("Steady confirmed"), N_("Direction"), N_("Before"), N_("After"), N_("Change"),
              N_("Rate (10→90 %)"), N_("Fastest rate"), N_("10→90 % time"), N_("10 % reached"), N_("90 % reached")]


def direction_text(ev):
    """Return the direction of a change as text in the display language.

    Args:
        ev: The change (:class:`phlog.analysis.StepEvent`).

    Returns:
        The translation of ``"rise"`` when the value went up, otherwise that of ``"fall"``.
    """
    return tr("rise") if ev.delta > 0 else tr("fall")


class EventTable(QtWidgets.QWidget):
    """The list of changes (the "Changes" tab).

    Each row is one large change from a steady state to the next (:class:`phlog.analysis.StepEvent`): its
    number, the time the new steady state was confirmed, the direction, the values before and after, the size
    of the change, the mean rate from 10 % to 90 %, the fastest rate, the 10→90 % time, and the times at which
    10 % and 90 % were reached. The list can be copied to the clipboard or saved as CSV.

    Signals:

    - ``eventActivated(row)``: a row was double-clicked. ``row`` is the index of the change in
      :attr:`events`. The window zooms the graph to that change.
    - ``eventSelected(row)``: a row was selected. ``row`` is the index of the selected change.

    Attributes:
        table: The ``QTableWidget``.
        events: The changes listed, in the order of the rows.
        ch: Key of the judged quantity; it gives the unit and the number of decimals.
    """

    #: Signal ``(row)``. A row was double-clicked; index of the change.
    eventActivated = QtCore.Signal(int)
    #: Signal ``(row)``. A row was selected; index of the change.
    eventSelected = QtCore.Signal(int)

    def __init__(self, parent=None):
        """Build the empty list.

        Args:
            parent: Parent widget.
        """
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.table = QtWidgets.QTableWidget(0, len(EVENT_COLS))
        self.table.setHorizontalHeaderLabels([tr(c) for c in EVENT_COLS])
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.table.cellDoubleClicked.connect(lambda r, c: self.eventActivated.emit(r))
        self.table.itemSelectionChanged.connect(self._sel)
        lay.addWidget(self.table, 1)
        lay.addWidget(QtWidgets.QLabel(tr("Double-click a row to zoom the graph to that change.")))
        row = QtWidgets.QHBoxLayout()
        b = QtWidgets.QPushButton(tr("Copy list"))
        b.clicked.connect(self.copy)
        row.addWidget(b)
        b = QtWidgets.QPushButton(tr("Save as CSV…"))
        b.clicked.connect(self.save_csv)
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        self.events = []
        self.ch = "pH_TC"

    def _sel(self):
        """Emit :attr:`eventSelected` with the selected row when the selection changes to a row."""
        rows = {i.row() for i in self.table.selectedItems()}
        if rows:
            self.eventSelected.emit(min(rows))

    def set_events(self, events, ch):
        """Replace the whole list.

        Args:
            events: The changes, as a sequence of :class:`phlog.analysis.StepEvent`.
            ch: Key of the judged quantity.
        """
        self.events = list(events)
        self.ch = ch
        self.table.setRowCount(0)
        for ev in self.events:
            self._add_row(ev)

    def add_events(self, events, ch):
        """Add new changes at the end of the list, and scroll to the last row.

        Args:
            events: The new changes, as a sequence of :class:`phlog.analysis.StepEvent`.
            ch: Key of the judged quantity.
        """
        self.ch = ch
        for ev in events:
            self.events.append(ev)
            self._add_row(ev)
        self.table.scrollToBottom()

    def _cells(self, k, ev):
        """Return the texts of one row of the table, in the order of :data:`EVENT_COLS`.

        Args:
            k: Index of the row (the number shown is ``k + 1``).
            ev: The change.

        Returns:
            A list of strings, one per column, with units and rounded for display.
        """
        d, u = CHANNELS[self.ch]["digits"], ch_unit(self.ch)
        return [str(k + 1), fmt_clock(ev.t_steady, date=True), direction_text(ev),
                f"{fmt(ev.before, d)} {u}", f"{fmt(ev.after, d)} {u}", f"{fmt(ev.delta, d, sign=True)} {u}",
                fmt_rate(ev.rate_avg, self.ch), fmt_rate(ev.rate_max, self.ch),
                tr("{s} s", s=fmt(ev.rise_s, 1)), fmt_clock(ev.t10), fmt_clock(ev.t90)]

    def _add_row(self, ev):
        """Append one row to the table for a change (numbers are right-aligned).

        Args:
            ev: The change.
        """
        k = self.table.rowCount()
        self.table.insertRow(k)
        for c, s in enumerate(self._cells(k, ev)):
            it = QtWidgets.QTableWidgetItem(s)
            if c >= 3:
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(k, c, it)

    def _rows_text(self, sep):
        """Return the list as text, one line per change, for copying and for the CSV file.

        The first line holds the column headings, with the units in square brackets. Besides the columns of
        the table there is a last column with the time at which the value left the steady state. Numbers are
        written with full precision and without units; times include the date. A value that is NaN is left
        empty.

        Args:
            sep: Separator between the columns (a tab or a comma).

        Returns:
            The text; every line ends with a newline.
        """
        u = ch_unit(self.ch)
        head = [tr("No."), tr("Steady confirmed"), tr("Direction"), f"{tr('Before')} [{u}]", f"{tr('After')} [{u}]",
                f"{tr('Change')} [{u}]", f"{tr('Rate (10→90 %)')} [{u}/s]", f"{tr('Fastest rate')} [{u}/s]",
                f"{tr('10→90 % time')} [s]", tr("10 % reached"), tr("90 % reached"), tr("Left steady state")]
        lines = [sep.join(head)]
        for k, ev in enumerate(self.events):
            vals = [str(k + 1), fmt_clock(ev.t_steady, True), direction_text(ev), repr(ev.before), repr(ev.after),
                    repr(ev.delta), repr(ev.rate_avg), repr(ev.rate_max), repr(ev.rise_s),
                    fmt_clock(ev.t10, True), fmt_clock(ev.t90, True), fmt_clock(ev.t_depart, True)]
            lines.append(sep.join(v.replace("nan", "") for v in vals))
        return "\n".join(lines) + "\n"

    def copy(self):
        """Copy the list to the clipboard as tab-separated text, for pasting into a spreadsheet."""
        QtWidgets.QApplication.clipboard().setText(self._rows_text("\t"))

    def save_csv(self):
        """Ask for a file name and save the list as a CSV file (UTF-8 with a byte order mark)."""
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, tr("Save the list of changes"), "steps.csv", "CSV (*.csv)")
        if path:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                f.write(self._rows_text(","))


# ---------------------------------------------------------------- Judgement settings

#: Fields of the "Judgement settings" tab, as ``(key, label, unit, decimals, minimum, maximum, tool tip)``.
#: The keys are those of :data:`phlog.config.STABILITY_DEFAULTS`. ``unit`` is ``"s"`` for a time in seconds and
#: empty for a value in the unit of the judged quantity. Label and tool tip are in English and are translated
#: with :func:`phlog.i18n.tr` when shown.
PARAM_SPECS = [
    ("stable_s", N_("Time until stable"), "s", 0, 1.0, 36000.0,
     N_("When the value stays within the stable band for this many seconds, it is called steady (blue)")),
    ("band", N_("Stable band (±)"), "", 5, 0.00001, 1e6, N_("While the value is within this band (±), it is called "
            "stable (yellow)")),
    ("step_th", N_("Change counted as large"), "", 5, 0.0, 1e6, N_("A change of the steady value by this much or more is "
            "recorded as a change")),
    ("smooth_s", N_("Moving average before the band check"), "s", 1, 0.0, 600.0,
     N_("The value is averaged before the band check so that noise does not leave the band. Also used to find "
        "the change times and rate")),
    ("window_s", N_("Period for the slope and scatter display"), "s", 1, 2.0, 3600.0, N_("A straight line is fitted to the values of "
            "this recent period to show the slope and scatter")),
]


class StabilitySettings(QtWidgets.QWidget):
    """The judgement settings of one quantity (the "Judgement settings" tab).

    The tab has the quantity to judge and the fields of :data:`PARAM_SPECS`: the time until stable, the stable
    band, the change counted as large, the moving average before the band check, and the period for the slope
    and scatter display. The settings are kept per quantity in ``settings["stability"][ch]``. "Apply" writes
    the fields into the settings dict and emits :attr:`applied`; "Defaults" first puts back the values of
    :data:`phlog.config.STABILITY_DEFAULTS`. The widget changes only the dict; it does not save it to the
    settings file.

    Signals:

    - ``applied(ch)``: the settings of a quantity were applied ("Apply" or "Defaults"). ``ch`` is the key of
      the quantity. The window then judges all data again.

    Attributes:
        settings: The settings dict of the program, changed in place.
        channel_key: Name of the setting that remembers the quantity to judge. It is ``"analysis_channel"``;
            the viewer sets another name, so that it remembers its quantity separately.
        ch_combo: Combo box of the quantity to judge.
        spins: Maps each key of :data:`PARAM_SPECS` to ``(spin box, unit)``.
        confirm_label: Line that states the condition for steady with the values in the fields.
        hint: Warning shown when too few rows fit in the time until stable.
        interval_s: Recording interval [s], used for that warning.
    """

    #: Signal ``(ch)``. The settings were applied; key of the quantity.
    applied = QtCore.Signal(str)

    def __init__(self, settings, parent=None):
        """Build the tab and show the settings of the quantity named by ``settings["analysis_channel"]``.

        Args:
            settings: The settings dict of the program. It must hold ``"stability"`` (the judgement settings of
                each quantity); ``"analysis_channel"`` is the quantity shown first (``"pH_TC"`` if absent).
            parent: Parent widget.
        """
        super().__init__(parent)
        self.settings = settings
        # Name of the setting that remembers the quantity to judge (the viewer uses another).
        self.channel_key = "analysis_channel"
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        form = QtWidgets.QFormLayout()
        self.ch_combo = QtWidgets.QComboBox()
        for ch in CHANNELS:
            self.ch_combo.addItem(f"{ch_label(ch)} [{ch_unit(ch)}]", ch)
        self.ch_combo.currentIndexChanged.connect(self._load)
        form.addRow(tr("Quantity to judge"), self.ch_combo)
        self.spins = {}
        for key, label, unit, dec, lo, hi, tip in PARAM_SPECS:
            sp = QtWidgets.QDoubleSpinBox()
            sp.setDecimals(dec)
            sp.setRange(lo, hi)
            sp.setToolTip(tr(tip))
            sp.setKeyboardTracking(False)
            if key in ("stable_s", "band"):
                sp.valueChanged.connect(self._check)
            self.spins[key] = (sp, unit)
            form.addRow(tr(label), sp)
        lay.addLayout(form)
        self.confirm_label = QtWidgets.QLabel()
        self.confirm_label.setStyleSheet("color:#1e5aa8;")
        lay.addWidget(self.confirm_label)
        self.hint = QtWidgets.QLabel("")
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color:#a05000;")
        lay.addWidget(self.hint)
        row = QtWidgets.QHBoxLayout()
        b = QtWidgets.QPushButton(tr("Apply (judge all data again)"))
        b.clicked.connect(self._apply)
        row.addWidget(b)
        b = QtWidgets.QPushButton(tr("Defaults"))
        b.clicked.connect(self._defaults)
        row.addWidget(b)
        lay.addLayout(row)
        expl = QtWidgets.QLabel(tr(
            "Blue: the value stayed within the stable band (±) for the time until stable (steady)\nYellow: the "
            "value is within the stable band, but not yet for that long (stable)\nRed: the value has left the "
            "stable band (changing)\nAfter a large change from blue back to blue, the values before and after and "
            "the rate are shown. While the value is changing, the value it will settle at (predicted stable value) "
            "is shown too."))
        expl.setWordWrap(True)
        expl.setStyleSheet("color:#444;")
        lay.addWidget(expl)
        lay.addStretch(1)
        self.interval_s = 0.1
        self.set_channel(settings.get("analysis_channel", "pH_TC"))

    def set_channel(self, ch):
        """Choose the quantity whose settings are shown, and load its settings into the fields.

        Args:
            ch: Key of the quantity. With an unknown key the quantity shown stays as it is.
        """
        i = self.ch_combo.findData(ch)
        if i >= 0:
            self.ch_combo.setCurrentIndex(i)
        self._load()

    def channel(self):
        """Return the key of the quantity chosen in the tab."""
        return self.ch_combo.currentData()

    def set_interval(self, interval_s):
        """Tell the tab the recording interval, for the warning about too few rows in the time until stable.

        Args:
            interval_s: Recording interval [s].
        """
        self.interval_s = interval_s
        self._check()

    def _load(self):
        """Put the stored settings of the chosen quantity into the fields.

        The fields also get their unit as a suffix (``s``, or the unit of the quantity), and the stable band
        gets the prefix ``±``. Entries that have not been applied are overwritten.
        """
        ch = self.channel()
        p = self.settings["stability"][ch]
        unit = ch_unit(ch)
        for key, (sp, u) in self.spins.items():
            sp.blockSignals(True)
            sp.setValue(float(p[key]))
            if u == "s":
                sp.setSuffix(" s")
            else:
                sp.setSuffix(f" {unit}")
            if key == "band":
                sp.setPrefix("± ")
            sp.blockSignals(False)
        self._check()

    def values(self):
        """Return the values in the fields.

        Returns:
            A dict that maps each key of :data:`PARAM_SPECS` to the value in its field.
        """
        return {key: sp.value() for key, (sp, _) in self.spins.items()}

    def _check(self, *a):
        """Update the line that states the condition for steady, and the warning below it.

        The warning is shown when the time until stable holds fewer than 5 recording intervals.

        Args:
            *a: Arguments of the Qt signal (not used).
        """
        v = self.values()
        u = ch_unit(self.channel())
        self.confirm_label.setText(tr("Steady (blue) after {s} s within ±{b} {u}", b=f"{v['band']:g}", u=u,
                                      s=f"{v['stable_s']:g}"))
        n = v["stable_s"] / max(self.interval_s, 1e-9)
        self.hint.setText(tr("Only {n} points in the time until stable. Make it at least 5 times the interval.",
                             n=f"{n:.1f}") if n < 5 else "")

    def set_value(self, key, value):
        """Put one item that was changed in the Judgement panel into this tab as well.

        Entries in the other fields that have not been applied yet are kept.

        Args:
            key: Key of the item, ``"stable_s"`` or ``"band"`` (any key of :data:`PARAM_SPECS`; an unknown key
                is ignored).
            value: The new value.
        """
        if key in self.spins:
            sp = self.spins[key][0]
            sp.blockSignals(True)
            sp.setValue(float(value))
            sp.blockSignals(False)
            self._check()

    def _apply(self):
        """Apply the fields: store them in the settings of the chosen quantity and emit :attr:`applied`.

        The chosen quantity is also stored as the quantity to judge, under :attr:`channel_key`.
        """
        ch = self.channel()
        self.settings["stability"][ch] = self.values()
        self.settings[self.channel_key] = ch
        self._check()
        self.applied.emit(ch)

    def _defaults(self):
        """Put back the default settings of the chosen quantity and apply them."""
        ch = self.channel()
        self.settings["stability"][ch] = dict(STABILITY_DEFAULTS[ch])
        self._load()
        self._apply()


class StableBox(QtWidgets.QWidget):
    """The criteria of the traffic light: the seconds until stable and the stable band (±).

    These two fields are in the Judgement panel, next to the traffic light.

    Signals:

    - ``changed(key, value)``: the user changed a field. ``key`` is the item changed (``"stable_s"`` or
      ``"band"``) and ``value`` its new value.

    Attributes:
        sec: Spin box of the seconds until stable [s].
        band: Spin box of the stable band, in the unit of the judged quantity.
    """

    #: Signal ``(key, value)``. The item changed (``"stable_s"`` or ``"band"``) and its value.
    changed = QtCore.Signal(str, float)

    def __init__(self, parent=None):
        """Build the two fields.

        Args:
            parent: Parent widget.
        """
        super().__init__(parent)
        g = QtWidgets.QGridLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.addWidget(QtWidgets.QLabel(tr("Seconds until stable")), 0, 0)
        self.sec = QtWidgets.QDoubleSpinBox()
        self.sec.setRange(1.0, 36000.0)
        self.sec.setDecimals(0)
        self.sec.setSuffix(tr(" s"))
        self.sec.setKeyboardTracking(False)
        self.sec.setToolTip(tr("When the value stays within the stable band for this many seconds, it is called "
                               "steady (blue)"))
        g.addWidget(self.sec, 0, 1)
        g.addWidget(QtWidgets.QLabel(tr("Stable band")), 1, 0)
        self.band = QtWidgets.QDoubleSpinBox()
        self.band.setRange(0.0001, 1e6)
        self.band.setKeyboardTracking(False)
        self.band.setPrefix("± ")
        self.band.setToolTip(tr("While the value is within this band (±), it is called stable (yellow)"))
        g.addWidget(self.band, 1, 1)
        g.setColumnStretch(1, 1)
        self.sec.valueChanged.connect(lambda v: self.changed.emit("stable_s", float(v)))
        self.band.valueChanged.connect(lambda v: self.changed.emit("band", float(v)))

    def set_values(self, ch, stable_s, band):
        """Show the criteria of a quantity, without emitting :attr:`changed`.

        The stable band gets the number of decimals and the unit of the quantity; its smallest value is one
        unit of the last decimal.

        Args:
            ch: Key of the judged quantity.
            stable_s: Seconds until stable [s].
            band: Stable band, in the unit of the quantity.
        """
        d = CHANNELS[ch]["digits"]
        for w in (self.sec, self.band):
            w.blockSignals(True)
        self.band.setDecimals(d)                 # set the decimals first (the range is rounded to the decimals)
        self.band.setRange(10 ** (-d), 1e6)
        self.band.setSingleStep(5 * 10 ** (-max(1, d - 1)))
        self.band.setSuffix(f" {ch_unit(ch)}")
        self.sec.setValue(float(stable_s))
        self.band.setValue(float(band))
        for w in (self.sec, self.band):
            w.blockSignals(False)


# ---------------------------------------------------------------- Log

class LogView(QtWidgets.QWidget):
    """Log of lines with their time, and optionally a command line to the Pico 2.

    The recording window uses it with the command line, as the "Pico 2 / recording log" tab; the viewer uses
    it without, as the "File notes" tab. With the command line there are also buttons that send ``show`` and
    ``help``. The log keeps the latest 5000 lines.

    Signals:

    - ``command(text)``: a command for the Pico 2 was entered (Return or "Send") or one of the command buttons
      was pressed. ``text`` is the command.

    Attributes:
        text: The read-only text box that holds the log.
        edit: The field in which a command is typed. It exists only with the command line.
    """

    #: Signal ``(text)``. A command to send to the Pico 2.
    command = QtCore.Signal(str)

    def __init__(self, with_command=True, parent=None):
        """Build the log view.

        Args:
            with_command: Add the command line to the Pico 2 and its buttons.
            parent: Parent widget.
        """
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.text = QtWidgets.QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setMaximumBlockCount(5000)
        self.text.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont))
        lay.addWidget(self.text, 1)
        if with_command:
            row = QtWidgets.QHBoxLayout()
            self.edit = QtWidgets.QLineEdit()
            self.edit.setPlaceholderText(tr("Command to Pico 2 (e.g. show, th 1 23.4)"))
            self.edit.returnPressed.connect(self._send)
            row.addWidget(self.edit, 1)
            b = QtWidgets.QPushButton(tr("Send"))
            b.clicked.connect(self._send)
            row.addWidget(b)
            lay.addLayout(row)
            row = QtWidgets.QHBoxLayout()
            for cmd in ("show", "help"):
                b = QtWidgets.QPushButton(cmd)
                b.clicked.connect(lambda _=False, c=cmd: self.command.emit(c))
                row.addWidget(b)
            row.addStretch(1)
            lay.addLayout(row)
            note = QtWidgets.QLabel(tr("Calibrate pH in the \"pH calibration\" window (computed on the PC). The "
                                       "thermistor calibration (th) is done in the Pico 2."))
            note.setWordWrap(True)
            note.setStyleSheet("color:#555;")
            lay.addWidget(note)

    def _send(self):
        """Emit :attr:`command` with the text typed (without surrounding spaces) and empty the field.

        Nothing is sent when the field is empty.
        """
        s = self.edit.text().strip()
        if s:
            self.command.emit(s)
            self.edit.clear()

    def add(self, text, epoch=None):
        """Append a line to the log, with its clock time (``HH:MM:SS``) in front.

        Args:
            text: The line.
            epoch: Time of the line as epoch seconds [s], or None for the present time.
        """
        stamp = fmt_clock(epoch if epoch is not None else time.time(), digits=0)
        self.text.appendPlainText(f"{stamp}  {text}")
