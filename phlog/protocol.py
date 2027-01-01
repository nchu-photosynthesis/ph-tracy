# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Pico 2 line parsing, averaging and decimation, time stamps, and the data file format.

This module holds what the recording process and the viewer share about the
data: reading the lines the Pico 2 sends, converting them to the recording
interval (average or decimate), putting PC time stamps on them, and the
format and the reading of the CSV data files.

The Pico 2 sends one of the following lines every 0.1 s (lines that start
with ``#`` are notes)::

    t_s,E_mV,T_C,n_E,n_T,flag,Rth_ohm          current format
    t_s,E_mV,T_C,pH,n_pH,n_T,flag,Rth_ohm      legacy format

The current format carries the electrode voltage and the temperature; the pH
is calculated on the PC. The legacy firmware line format has a pH column,
which is not used.

The data file of the logger is a CSV with one row per recording interval::

    datetime,elapsed_s,pico_t_s,pH_noTC,pH_TC,E_mV,T_C,n_E,n_T,flag,Rth_ohm,n_avg

``pH_noTC`` and ``pH_TC`` are the pH calculated with the PC calibration,
without and with temperature compensation. Where there is no value (NaN) the
field is left empty, so that it does not become 0 in an Excel chart. Legacy
data files written by pre-release versions (those with the columns ``pH``,
``pH_fw`` and ``n_pH``) can also be read.

Main parts:

- :func:`parse_pico_line` and :class:`PicoSample`: one line of the Pico 2.
- :class:`TimeBase`: Pico time to PC time.
- :class:`Resampler`: 0.1 s lines to rows of the recording interval.
- :func:`make_row`, :func:`format_row`, :func:`format_header` and
  :func:`format_comment`: the content of the data file.
- :func:`read_data_file`: reading a data file or a saved firmware output.
"""

import io
import math
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

#: Not-a-number, which stands for a value that is missing.
NAN = float("nan")

#: Column names of the data file, in the order they are written.
CSV_COLUMNS = ("datetime", "elapsed_s", "pico_t_s", "pH_noTC", "pH_TC", "E_mV", "T_C",
               "n_E", "n_T", "flag", "Rth_ohm", "n_avg")

#: Order of the values in one row as it is handled internally (a tuple of floats).
FIELDS = ("epoch", "elapsed_s", "pico_t_s", "pH_noTC", "pH_TC", "E_mV", "T_C",
          "n_E", "n_T", "flag", "Rth_ohm", "n_avg")

#: Position of each field in a row, by name. For example ``row[F["E_mV"]]`` is the electrode voltage.
F = {name: i for i, name in enumerate(FIELDS)}

#: Number of values in one row.
NFIELDS = len(FIELDS)

#: Firmware flag meaning that the excitation voltage was measured in this window.
FLAG_EXC = 1

#: Firmware flag meaning that the temperature could not be determined.
FLAG_T_BAD = 2

#: Firmware flag meaning that there is no value from the ADC for pH.
FLAG_PH_BAD = 4

#: Firmware flag meaning that a command was processed.
FLAG_BUSY = 8

def N_(text):
    """Mark ``text`` as translatable without translating it.

    The text is translated by the window when it is shown.

    Args:
        text: The English text.

    Returns:
        ``text`` unchanged.
    """
    return text


#: Text shown for the firmware flags that report a problem or an event (translated when shown).
FLAG_TEXT = {FLAG_T_BAD: N_("No temperature"), FLAG_PH_BAD: N_("No pH"), FLAG_BUSY: N_("Command handled")}


@dataclass
class PicoSample:
    """One data line of the Pico 2."""

    #: Pico time ``t_s`` of the line [s].
    t: float
    #: Electrode voltage [mV].
    E: float
    #: Temperature [°C].
    T: float
    #: pH of the legacy firmware line format. It is NaN in the current format and is not used.
    pH: float
    #: Number of conversions of the ADC for the electrode (``n_E``).
    n_ph: int
    #: Number of conversions of the ADC for the temperature (``n_T``).
    n_t: int
    #: Firmware flags, the sum of the ``FLAG_*`` values that apply.
    flag: int
    #: Thermistor resistance [Ω]. NaN when the field is empty.
    R: float

    @property
    def index(self):
        """Time in units of 0.1 s (the number of the Pico window)."""
        return int(round(self.t * 10.0))


def parse_pico_line(line):
    """Parse one line sent by the Pico 2.

    A data line has 7 comma-separated fields in the current format
    (``t_s,E_mV,T_C,n_E,n_T,flag,Rth_ohm``), or 8 in the legacy firmware line
    format, which has a pH column (``t_s,E_mV,T_C,pH,n_pH,n_T,flag,Rth_ohm``).
    An empty last field (``Rth_ohm``) gives NaN.

    Args:
        line: One line of text. White space and NUL characters at its ends
            are ignored.

    Returns:
        ``None`` for an empty line, otherwise a tuple ``(kind, value)`` as listed below.

        - ``("data", PicoSample)``: a data line.
        - ``("msg", text)``: a line that starts with ``#``.
        - ``("junk", text)``: anything else, that is a wrong number of fields,
          a field that is not a number, or a time that is negative or not
          finite.
    """
    s = line.strip().strip("\x00")
    if not s:
        return None
    if s.startswith("#"):
        return ("msg", s)
    parts = s.split(",")
    try:
        if len(parts) == 7:    # current format
            smp = PicoSample(t=float(parts[0]), E=float(parts[1]), T=float(parts[2]), pH=NAN,
                             n_ph=int(parts[3]), n_t=int(parts[4]), flag=int(parts[5]),
                             R=float(parts[6]) if parts[6] else NAN)
        elif len(parts) == 8:  # legacy format (with a pH column)
            smp = PicoSample(t=float(parts[0]), E=float(parts[1]), T=float(parts[2]), pH=float(parts[3]),
                             n_ph=int(parts[4]), n_t=int(parts[5]), flag=int(parts[6]),
                             R=float(parts[7]) if parts[7] else NAN)
        else:
            return ("junk", s)
    except ValueError:
        return ("junk", s)
    if not math.isfinite(smp.t) or smp.t < 0:
        return ("junk", s)
    return ("data", smp)


class TimeBase:
    """Converts the Pico time ``t_s`` to PC time (epoch seconds).

    The USB delay can only add to the difference (PC time − ``t_s``), so the
    small side of that difference is followed. When the Pico has restarted
    (``t_s`` went back) or the PC clock has moved by a large amount, the two
    clocks are matched again.

    Attributes:
        off: The difference PC time − ``t_s`` in use [s], or None before the
            first line.
        last_t: ``t_s`` of the previous line [s], or None before the first line.
        high: Number of lines in a row whose difference was more than 2 s
            above :attr:`off`.
    """

    def __init__(self):
        """Create a time base that has not matched the clocks yet."""
        self.off = None
        self.last_t = None
        self.high = 0

    def reset(self):
        """Forget the match of the clocks; the next line makes it again."""
        self.off = None
        self.last_t = None
        self.high = 0

    def epoch(self, t_s, pc_now):
        """Return the PC time of a line and update the match of the clocks.

        The difference ``d = pc_now - t_s`` is compared with :attr:`off`:

        - ``off`` is set to ``d`` for the first line, when ``t_s`` has gone
          back (the Pico restarted), and when ``d`` is more than 1 s below
          ``off``.
        - A ``d`` below ``off`` replaces it (the line arrived with less delay).
        - A ``d`` up to 2 s above ``off`` moves ``off`` towards it by 0.05 % of
          the excess. This slowly follows a Pico clock that runs slow.
        - A ``d`` more than 2 s above ``off`` is a temporary delay, or the PC
          clock has moved forward: ``off`` is kept, and it is set to ``d``
          only when more than 50 such lines have come in a row.

        Args:
            t_s: Pico time of the line [s].
            pc_now: PC time at which the line was received, in epoch seconds [s].

        Returns:
            The PC time of the line in epoch seconds [s], that is ``off + t_s``.
        """
        d = pc_now - t_s
        if self.off is None or (self.last_t is not None and t_s < self.last_t - 1e-6) or d < self.off - 1.0:
            self.off = d
            self.high = 0
        elif d < self.off:
            self.off = d
            self.high = 0
        else:
            excess = d - self.off
            if excess > 2.0:  # a temporary delay, or the PC clock has moved forward
                self.high += 1
                if self.high > 50:
                    self.off = d
                    self.high = 0
            else:
                self.high = 0
                self.off += 0.0005 * excess  # slowly follow the amount by which the Pico clock runs slow
        self.last_t = t_s
        return self.off + t_s


class Resampler:
    """Combines the lines sent every 0.1 s into one row per recording interval of ``n`` lines.

    - ``mode = "average"``: the mean of the lines in the interval (NaN is left
      out). ``n_E`` and ``n_T`` are sums and ``flag`` is the logical OR.
    - ``mode = "decimate"``: the last line of the interval is used as it is.

    The intervals are aligned with the Pico time: an interval ends with the
    line whose ``t_s`` is a multiple of ``n`` × 0.1 s.

    Each output is a tuple
    ``(epoch, pico_t_s, E, T, pH, n_E, n_T, flag, R, n_avg)``. ``epoch`` and
    ``pico_t_s`` are those of the last line of the interval. ``pH`` has a
    value only for the legacy firmware line format, which has a pH column.
    ``n_avg`` is the number of lines in the interval (1 when decimating).

    Attributes:
        n: Number of lines in one recording interval.
        mode: ``"average"`` or ``"decimate"``.
        last_idx: :attr:`PicoSample.index` of the last line added, or None.
        group: Number of the interval being collected, or None.
        cnt: Number of lines in the interval being collected.
    """

    #: The ways of combining the lines of an interval.
    MODES = ("average", "decimate")

    def __init__(self, n=1, mode="average"):
        """Create a resampler.

        Args:
            n: Number of lines in one recording interval. Values below 1 are
                taken as 1.
            mode: ``"average"`` or ``"decimate"``. Anything else is taken as
                ``"average"``.
        """
        self.n = max(1, int(n))
        self.mode = mode if mode in self.MODES else "average"
        self.last_idx = None
        self._clear()

    def _clear(self):
        """Start collecting a new, empty interval."""
        self.group = None
        self.cnt = 0
        self.sums = [0.0, 0.0, 0.0, 0.0]  # E, T, pH, R
        self.cnts = [0, 0, 0, 0]
        self.nph = 0
        self.nt = 0
        self.flag = 0
        self.last = None

    def configure(self, n, mode):
        """Change the interval and the mode.

        The interval collected so far is closed at once and returned.

        Args:
            n: Number of lines in one recording interval (at least 1).
            mode: ``"average"`` or ``"decimate"``; anything else is taken as
                ``"average"``.

        Returns:
            A list with the output of the interval that was closed, or an
            empty list when no line was waiting.
        """
        out = self.flush()
        self.n = max(1, int(n))
        self.mode = mode if mode in self.MODES else "average"
        return out

    def flush(self):
        """Close the interval collected so far.

        Returns:
            A list with the output of that interval, or an empty list when no
            line was waiting.
        """
        out = [self._emit()] if self.cnt else []
        self._clear()
        return out

    def push(self, smp, epoch):
        """Add one line.

        The interval being collected is closed first when the line belongs to
        another interval or when the Pico has restarted (its time did not go
        forward). The interval is closed after the line when the line is the
        last of its interval.

        Args:
            smp: The line, a :class:`PicoSample`.
            epoch: PC time of the line in epoch seconds [s].

        Returns:
            A list of the outputs of the intervals that were closed. It
            holds no, one or two outputs.
        """
        idx = smp.index
        g = -(-idx // self.n)  # round up
        out = []
        if self.cnt and (g != self.group or (self.last_idx is not None and idx <= self.last_idx)):
            out += self.flush()  # the interval has changed, or the Pico has restarted
        if self.cnt == 0:
            self.group = g
        self.cnt += 1
        for k, v in enumerate((smp.E, smp.T, smp.pH, smp.R)):
            if v == v:  # not NaN
                self.sums[k] += v
                self.cnts[k] += 1
        self.nph += smp.n_ph
        self.nt += smp.n_t
        self.flag |= smp.flag
        self.last = (smp, epoch)
        self.last_idx = idx
        if idx % self.n == 0:
            out += self.flush()
        return out

    def _emit(self):
        """Return the output tuple of the interval collected so far.

        When decimating, it is the last line as it is with ``n_avg`` 1. When
        averaging, a value that was NaN in every line of the interval is NaN.
        """
        smp, epoch = self.last
        if self.mode == "decimate":
            return (epoch, smp.t, smp.E, smp.T, smp.pH, smp.n_ph, smp.n_t, smp.flag, smp.R, 1)
        m = [s / c if c else NAN for s, c in zip(self.sums, self.cnts)]
        return (epoch, smp.t, m[0], m[1], m[2], self.nph, self.nt, self.flag, m[3], self.cnt)


# ---------------------------------------------------------------- CSV format

def _num(v, digits):
    """Format a number with ``digits`` decimal places; NaN gives an empty string."""
    return "" if v != v else f"{v:.{digits}f}"


def fmt_time(epoch):
    """Format a PC time as the local date and time, to the millisecond.

    Args:
        epoch: PC time in epoch seconds [s].

    Returns:
        The text ``YYYY-MM-DD HH:MM:SS.mmm``. The milliseconds are cut off,
        not rounded.
    """
    dt = datetime.fromtimestamp(epoch)
    return dt.strftime("%Y-%m-%d %H:%M:%S.") + f"{dt.microsecond // 1000:03d}"


def format_row(r):
    """Format one row as a line of the data file.

    The values are written with these decimal places: ``elapsed_s`` 3,
    ``pico_t_s`` 1, the two pH and ``E_mV`` 4, ``T_C`` 3, ``Rth_ohm`` 1. The
    counts and the flag are whole numbers. A NaN in a pH, ``E_mV``, ``T_C`` or
    ``Rth_ohm`` gives an empty field.

    Args:
        r: The row, a tuple in the order of :data:`FIELDS`.

    Returns:
        The line in the order of :data:`CSV_COLUMNS`, ending with a line feed.
    """
    return ",".join((
        fmt_time(r[0]), f"{r[1]:.3f}", f"{r[2]:.1f}",
        _num(r[3], 4), _num(r[4], 4), _num(r[5], 4), _num(r[6], 3),
        str(int(r[7])), str(int(r[8])), str(int(r[9])),
        _num(r[10], 1), str(int(r[11])),
    )) + "\n"


def make_row(out, start_epoch, cal):
    """Make a row in the order of :data:`FIELDS` from an output of :class:`Resampler`.

    The time since the start of recording and the pH from the calibration
    (without and with temperature compensation) are added to the output. The
    pH of the legacy firmware line format is dropped.

    Args:
        out: An output tuple of :class:`Resampler`.
        start_epoch: PC time of the start of recording in epoch seconds [s];
            ``elapsed_s`` is counted from it.
        cal: The calibration in use, as taken by
            :func:`phlog.calibration.ph_pair`.

    Returns:
        The row, a tuple in the order of :data:`FIELDS`.
    """
    from .calibration import ph_pair
    epoch, pico_t, e, t, _ph_fw, ne, nt, flag, r, navg = out
    ntc, tc = ph_pair(e, t, cal)
    return (epoch, epoch - start_epoch, pico_t, ntc, tc, e, t, ne, nt, flag, r, navg)


def format_header(start_epoch, port, interval_s, mode, version, cal_text=""):
    """Return the head of a data file: the note lines and the line of column names.

    The notes give the program version, the start time (as text and as
    ``start_epoch=``), the port, the recording interval, the mode and, when
    given, the calibration. :func:`read_data_file` reads the ``name=value``
    pairs back as ``meta``.

    Args:
        start_epoch: PC time of the start of the file in epoch seconds [s].
        port: Name of the serial port.
        interval_s: Recording interval [s].
        mode: ``"average"`` or ``"decimate"``.
        version: Version of the program.
        cal_text: Description of the calibration in use (from
            :func:`phlog.calibration.describe`), or an empty string for no
            such line.

    Returns:
        The text of the head, each line ending with a line feed.
    """
    return (
        f"# pH-Tracy {version}  9618S direct logger (Pico 2)\n"
        f"# start={fmt_time(start_epoch)} start_epoch={start_epoch:.3f}\n"
        f"# port={port} interval_s={interval_s:g} mode={mode}\n"
        + (f"# {cal_text}\n" if cal_text else "")
        + "# pH_noTC / pH_TC: pH from the PC calibration without / with temperature compensation\n"
        + ",".join(CSV_COLUMNS) + "\n"
    )


def format_comment(epoch, text):
    """Return a note line of the data file, ``# time | text``.

    Args:
        epoch: PC time of the note in epoch seconds [s].
        text: The note. Line breaks in it are replaced by spaces.

    Returns:
        The line, ending with a line feed.
    """
    text = text.replace("\r", " ").replace("\n", " ")
    return f"# {fmt_time(epoch)} | {text}\n"


# ---------------------------------------------------------------- reading CSV

# A "name=value" pair in a note line of the head of the file.
_KV = re.compile(r"(\w+)=(\S+)")
# A note line with a time: "# YYYY-MM-DD HH:MM:SS.mmm | text".
_COMMENT_T = re.compile(r"^#\s*(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d(?:\.\d+)?)\s*\|\s*(.*)$")
# The comma in front of an empty field (another comma or the end of the line follows it).
_EMPTY = re.compile(r",(?=,|$)", re.M)


def _parse_dt(s):
    """Convert ``YYYY-MM-DD HH:MM:SS`` (with or without a fraction) of local time to epoch seconds.

    Returns NaN when the text cannot be read.
    """
    for f in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, f).timestamp()
        except ValueError:
            pass
    return NAN


def read_data_file(path):
    """Read a CSV of the logger, or a log in which the firmware output was saved as it is.

    Legacy data files written by pre-release versions and firmware logs have
    no ``pH_noTC`` and ``pH_TC``, so for them these are calculated from ``E``
    and ``T`` with the theoretical values (no calibration).

    A file without a line of column names is read as a logger CSV when its
    first row has 12 fields (the current columns) or 11 (the legacy columns),
    and otherwise as a firmware log. A firmware log has no PC times, so its
    times are estimates: the modification time of the file is taken as the
    time of the last row.

    Args:
        path: Path of the file.

    Returns:
        A dictionary with the items listed below.

        - ``"data"``: dictionary of column name to ``numpy.ndarray``. The
          column names are those of :data:`FIELDS`; ``epoch`` is the PC time
          [s].
        - ``"meta"``: dictionary of the ``name=value`` pairs found in the
          note lines that have no time (the head of the file), as strings.
          The first value of a name is kept.
        - ``"comments"``: list of ``(epoch, text)`` for the note lines.
          ``epoch`` is NaN for a note without a time.
        - ``"format"``: ``"phlog"`` (the current format), ``"phlog1"`` (a
          legacy data file) or ``"firmware"`` (a firmware log).
    """
    path = Path(path)
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    meta, comments, rows = {}, [], []
    header = None
    firmware = False
    for line in text.splitlines():
        if not line:
            continue
        if line[0] == "#":
            m = _COMMENT_T.match(line)
            if m:
                comments.append((_parse_dt(m.group(1)), m.group(2)))
            else:
                body = line.lstrip("# ").strip()
                if body.startswith("t_s,E_mV"):  # the line of column names of the firmware
                    firmware = True
                else:
                    for k, v in _KV.findall(line):
                        meta.setdefault(k, v)
                    comments.append((NAN, body))
            continue
        if line.startswith("datetime,"):
            header = line.strip().split(",")
            continue
        if line.startswith("t_s,"):
            firmware = True
            continue
        rows.append(line)

    if header is None and not firmware and rows and rows[0].count(",") in (10, 11):
        header = ["datetime", "elapsed_s", "pico_t_s", "E_mV", "T_C", "pH", "n_pH", "n_T", "flag",
                  "Rth_ohm", "n_avg"] if rows[0].count(",") == 10 else list(CSV_COLUMNS)
    if header is not None:
        data = _read_phlog_rows(rows, header, meta)
        fmt = "phlog" if "pH_TC" in header else "phlog1"
    else:
        data = _read_firmware_rows(rows, path)
        fmt = "firmware"
    if fmt != "phlog" and len(data["epoch"]):
        from .calibration import THEORY, ph_arrays
        data["pH_noTC"], data["pH_TC"] = ph_arrays(data["E_mV"], data["T_C"], THEORY)
    return {"data": data, "meta": meta, "comments": comments, "format": fmt}


def _empty_data():
    """Return the data dictionary of a file without rows: an empty array for each field."""
    return {name: np.zeros(0) for name in FIELDS}


def _read_phlog_rows(rows, header, meta):
    """Read the rows of a logger CSV into arrays.

    Rows whose number of fields differs from the line of column names are
    skipped, and empty fields become NaN. The columns are taken by name; the
    ``n_pH`` column of a legacy data file is read as ``n_E``, and a field the
    file does not have is NaN. ``epoch`` is ``start_epoch`` of the head of
    the file plus ``elapsed_s``; without ``start_epoch`` the start is taken
    from the date and time of the first row.

    Args:
        rows: The data lines of the file.
        header: The column names of the file.
        meta: The ``name=value`` pairs of the head of the file.

    Returns:
        Dictionary of field name (:data:`FIELDS`) to ``numpy.ndarray``.
    """
    ncol = len(header)
    good = [r for r in rows if r.count(",") == ncol - 1]
    if not good:
        return _empty_data()
    body = _EMPTY.sub(",nan", "\n".join(good))
    try:
        arr = np.loadtxt(io.StringIO(body), delimiter=",", usecols=range(1, ncol), ndmin=2)
    except ValueError:
        arr = _loadtxt_slow(body.splitlines(), ncol)
    cols = {name: arr[:, i - 1] for i, name in enumerate(header) if i >= 1}
    if "n_pH" in cols and "n_E" not in cols:  # a legacy data file
        cols["n_E"] = cols.pop("n_pH")
    n = len(arr)
    data = {name: (cols[name].copy() if name in cols else np.full(n, np.nan)) for name in FIELDS if name != "epoch"}
    start = float(meta.get("start_epoch", "nan"))
    if not math.isfinite(start):
        start = _parse_dt(good[0].split(",", 1)[0]) - data["elapsed_s"][0]
    data["epoch"] = start + data["elapsed_s"]
    return data


def _loadtxt_slow(lines, ncol):
    """Read the numeric columns of CSV lines one line at a time.

    It is used when ``numpy.loadtxt`` fails on the whole text. A line with a
    field that is not a number is skipped.

    Args:
        lines: The lines, with ``nan`` already put in the empty fields.
        ncol: Number of columns of the file, the first (date and time) included.

    Returns:
        An array of shape ``(rows, ncol - 1)`` holding every column but the first.
    """
    out = []
    for ln in lines:
        try:
            out.append([float(v) for v in ln.split(",")[1:ncol]])
        except ValueError:
            pass
    return np.array(out, dtype=float).reshape(-1, ncol - 1)


def _read_firmware_rows(rows, path):
    """Read the data lines of a saved firmware output into arrays.

    Lines that are not data lines are skipped. The log holds only the Pico
    time, so ``epoch`` is an estimate: the modification time of the file is
    taken as the time of the last row. ``elapsed_s`` counts from the first
    row, across restarts of the Pico. ``pH_noTC`` and ``pH_TC`` are NaN here
    (:func:`read_data_file` fills them in) and ``n_avg`` is 1.

    Args:
        rows: The lines of the file that are not notes.
        path: Path of the file, for its modification time.

    Returns:
        Dictionary of field name (:data:`FIELDS`) to ``numpy.ndarray``.
    """
    out = []
    for ln in rows:
        p = parse_pico_line(ln)
        if p and p[0] == "data":
            s = p[1]
            out.append((s.t, s.E, s.T, s.pH, s.n_ph, s.n_t, s.flag, s.R))
    if not out:
        return _empty_data()
    a = np.array(out, dtype=float)
    t = a[:, 0]
    # The times are estimates: the modification time of the file is matched to the last row.
    try:
        end = path.stat().st_mtime
    except OSError:
        end = 0.0
    t_cont = _unwrap_resets(t)
    epoch = end - t_cont[-1] + t_cont
    nan = np.full(len(t), np.nan)
    return {
        "epoch": epoch, "elapsed_s": t_cont - t_cont[0], "pico_t_s": t,
        "pH_noTC": nan, "pH_TC": nan.copy(),
        "E_mV": a[:, 1], "T_C": a[:, 2], "n_E": a[:, 4], "n_T": a[:, 5],
        "flag": a[:, 6], "Rth_ohm": a[:, 7], "n_avg": np.ones(len(t)),
    }


def _unwrap_resets(t):
    """Join the places where ``t_s`` went back because the Pico restarted, to make a time that keeps increasing.

    Where the time does not go forward, the following times are shifted so
    that the line comes 0.1 s after the one before it.

    Args:
        t: The Pico times of the lines [s].

    Returns:
        An array of the same length with the continuous times [s].
    """
    t = np.asarray(t, float)
    if len(t) < 2:
        return t.copy()
    d = np.diff(t)
    jump = np.where(d <= 0, 0.1 - d, 0.0)
    return t + np.concatenate(([0.0], np.cumsum(jump)))
