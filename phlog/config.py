# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Locations, connection settings, default settings, and reading and writing ``settings.json``.

This module holds everything that the recording process, the window and the
launcher must agree on:

* where the files are (:data:`APP_DIR`, :data:`SETTINGS_PATH`, :data:`CAL_PATH`,
  :data:`LOG_DIR`, :data:`DEFAULT_DATA_DIR`);
* how the recording process and the window talk to each other
  (:data:`IPC_ADDRESS`, :data:`IPC_AUTHKEY`);
* the quantities that are recorded and the graphs that show them
  (:data:`CHANNELS`, :data:`PLOTS`);
* the default settings (:data:`DEFAULTS`, :data:`STABILITY_DEFAULTS`) and the
  functions that load and save them (:func:`load_settings`,
  :func:`save_settings`).

Environment variables (used by the tests):

``PHLOG_SETTINGS``
    Path of the settings file, in place of ``settings.json`` in the program folder.
``PHLOG_CAL_PATH``
    Path of the calibration history, in place of ``calibration.json``.
``PHLOG_IPC_PORT``
    TCP port for the connection between the two processes, in place of 47615.
"""

import copy
import json
import os
import sys
from pathlib import Path

from .i18n import DEFAULT_LANGUAGE, N_

#: The program folder (the folder that contains the ``phlog`` package).
APP_DIR = Path(__file__).resolve().parent.parent

#: The settings file. The tests set ``PHLOG_SETTINGS`` to use another place.
SETTINGS_PATH = Path(os.environ.get("PHLOG_SETTINGS", APP_DIR / "settings.json"))

#: The calibration history file. The tests set ``PHLOG_CAL_PATH`` to use another place.
CAL_PATH = Path(os.environ.get("PHLOG_CAL_PATH", APP_DIR / "calibration.json"))

#: Folder of the program logs (``core.log``, ``gui.log``, ``launcher.log``).
LOG_DIR = APP_DIR / "logs"

#: Folder where data files are saved unless the user chooses another.
DEFAULT_DATA_DIR = APP_DIR / "data"

#: Address on which the recording process listens for the window (this PC only).
IPC_ADDRESS = ("127.0.0.1", int(os.environ.get("PHLOG_IPC_PORT", "47615")))

#: Key that the window must present to connect to the recording process.
IPC_AUTHKEY = b"phlog-9618S-direct"

#: Period of the Pico 2 output [s]. The Pico 2 sends one line every 0.1 s, and
#: every recording interval is a whole multiple of it.
PICO_PERIOD_S = 0.1

#: Recording intervals offered in the window [s].
INTERVALS_S = [0.1, 0.2, 0.5, 1, 2, 5, 10, 30, 60]

#: Port name that selects the simulated Pico (:mod:`phlog.simpico`).
SIM_PORT = "SIM"

#: Factor applied to font sizes. Qt draws one point as 1/72 inch on macOS and
#: 1/96 inch elsewhere, so the same point size looks smaller on macOS.
FONT_SCALE = 96.0 / 72.0 if sys.platform == "darwin" else 1.0

#: The recorded quantities. The key is the column name in the data file. Each
#: value gives the ``label`` and ``short`` label (English; translated with
#: :func:`phlog.i18n.tr` when shown), the ``unit``, the number of decimal
#: ``digits`` shown, and the ``color`` of its curve.
CHANNELS = {
    "pH_noTC": {"label": N_("pH (no temp. compensation)"), "short": N_("pH no comp."), "unit": "pH", "digits": 4, "color": "#16a085"},
    "pH_TC": {"label": N_("pH (temp. compensated)"), "short": N_("pH comp."), "unit": "pH", "digits": 4, "color": "#1f5fbf"},
    "E_mV": {"label": N_("Voltage E"), "short": N_("Voltage E"), "unit": "mV", "digits": 3, "color": "#2a8a2a"},
    "T_C": {"label": N_("Temperature T"), "short": N_("Temperature T"), "unit": "°C", "digits": 3, "color": "#c0392b"},
    "Rth_ohm": {"label": N_("Thermistor resistance"), "short": N_("Thermistor"), "unit": "Ω", "digits": 1, "color": "#7d3c98"},
}

#: The graphs, as ``(name, axis label, [quantities])``. One graph can show
#: several quantities.
PLOTS = [
    ("ph", N_("pH"), ["pH_TC", "pH_noTC"]),
    ("e", N_("Voltage E [mV]"), ["E_mV"]),
    ("t", N_("Temperature T [°C]"), ["T_C"]),
    ("r", N_("Thermistor [Ω]"), ["Rth_ohm"]),
]

_PH = {"band": 0.02, "stable_s": 30.0, "step_th": 0.1, "smooth_s": 1.0, "window_s": 30.0}

#: Default judgement settings (stable / steady) for each quantity. Each holds these items.
#:
#: ``band``
#:     The value is stable while it stays within ± this band [unit of the quantity].
#: ``stable_s``
#:     The value is steady (blue) once it has stayed within the band for this long [s].
#: ``step_th``
#:     Smallest change that counts as a "large change" [unit of the quantity].
#: ``smooth_s``
#:     Moving average applied before the band check; also used to find the
#:     time and the rate of a change [s].
#: ``window_s``
#:     Period used for the slope and scatter shown in the panel [s].
STABILITY_DEFAULTS = {
    "pH_TC": dict(_PH),
    "pH_noTC": dict(_PH),
    "E_mV": {"band": 1.0, "stable_s": 30.0, "step_th": 5.0, "smooth_s": 1.0, "window_s": 30.0},
    "T_C": {"band": 0.1, "stable_s": 60.0, "step_th": 0.5, "smooth_s": 2.0, "window_s": 60.0},
    "Rth_ohm": {"band": 50.0, "stable_s": 60.0, "step_th": 1000.0, "smooth_s": 2.0, "window_s": 60.0},
}

#: Favourite buffers of a new installation (keys of :data:`phlog.calibration.BUFFERS`).
DEFAULT_FAVORITES = [{"key": "jis_4.01"}, {"key": "jis_6.86"}, {"key": "jis_9.18"}]

#: The default settings, and with them the list of keys that ``settings.json``
#: may hold. A value in the file is used only if it has the same kind as the
#: default (see :func:`load_settings`).
DEFAULTS = {
    "language": DEFAULT_LANGUAGE,
    "data_dir": str(DEFAULT_DATA_DIR),
    "port": "",
    "interval_s": 0.1,
    "mode": "average",  # "average" or "decimate"
    "follow_span_s": 600,
    "reload_history": True,     # on reopening, show the file being recorded from its start
    "analysis_channel": "pH_TC",
    "viewer_channel": "pH_TC",  # quantity judged in the viewer (remembered apart from the recording window)
    "stability": STABILITY_DEFAULTS,
    "visible": {"pH_TC": True, "pH_noTC": True, "E_mV": True, "T_C": True, "Rth_ohm": False, "strip": True},
    "plot_sizes": {},          # height ratio of the graphs (graph name -> height)
    "cal_favorites": DEFAULT_FAVORITES,
    "cal_t_fallback": 25.0,
    "cal_mode": "standard",   # "standard" or "temperature" (temperature calibration)
    "cal_check": {"max_days": 7.0, "drift_tol": 0.02, "thr": 0.05, "recent_hours": 6.0},
    "cal_on_top": False,
    "geometry": "",
    "cal_geometry": "",
}


def _migrate(user):
    """Convert a legacy ``settings.json`` in which the quantity was named ``pH``.

    Pre-release versions had one pH quantity. Its settings are copied to
    ``pH_TC`` and ``pH_noTC``. Keys that are no longer used are dropped later,
    when the file is loaded.

    Args:
        user: The dictionary read from the file. It is changed in place.

    Returns:
        The same dictionary.
    """
    st = user.get("stability")
    if isinstance(st, dict):
        if "pH" in st and isinstance(st["pH"], dict):
            for ch in ("pH_TC", "pH_noTC"):
                st.setdefault(ch, dict(st["pH"]))
            del st["pH"]
    if user.get("analysis_channel") == "pH":
        user["analysis_channel"] = "pH_TC"
    vis = user.get("visible")
    if isinstance(vis, dict) and "pH" in vis:
        vis.setdefault("pH_TC", vis.pop("pH"))
    return user


#: Settings that a viewer-only process may change. All other settings keep the
#: values that the logger saved.
VIEWER_KEYS = ("language", "stability", "visible", "plot_sizes", "viewer_channel")

#: Settings that may be ``null`` in the file. For ``follow_span_s``, null means "All".
NULLABLE = ("follow_span_s",)


def _number(v):
    """Return True if ``v`` is a finite int or float (bool does not count)."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")


def _same_kind(default, v):
    """Check that a value from ``settings.json`` has the same kind as its default.

    A file edited by hand can hold a value of the wrong kind; such a value is
    not used.

    Args:
        default: The default value of the setting.
        v: The value read from the file.

    Returns:
        True if ``v`` may replace ``default``.
    """
    if isinstance(default, bool):
        return isinstance(v, bool)
    if isinstance(default, (int, float)):
        return _number(v)
    for kind in (str, dict, list):
        if isinstance(default, kind):
            return isinstance(v, kind)
    return True


def load_settings():
    """Load the settings from :data:`SETTINGS_PATH`.

    Starts from a copy of :data:`DEFAULTS` and takes each value from the file
    that is usable: a known key with a value of the right kind. A missing or
    unreadable file gives the defaults. Unknown keys and values of the wrong
    kind are ignored, so a damaged or hand-edited file never stops the program.

    Returns:
        The settings as a dictionary with every key of :data:`DEFAULTS`.
    """
    s = copy.deepcopy(DEFAULTS)
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            user = json.load(f)
        if not isinstance(user, dict):
            return s
        user = _migrate(user)
    except (OSError, ValueError):
        return s
    for k, v in user.items():
        if k == "stability":
            for ch, p in v.items() if isinstance(v, dict) else ():
                if ch in s["stability"] and isinstance(p, dict):
                    s["stability"][ch].update({kk: float(vv) for kk, vv in p.items()
                                               if kk in s["stability"][ch] and _number(vv) and vv >= 0})
        elif k == "visible":
            if isinstance(v, dict):
                s["visible"].update({kk: bool(vv) for kk, vv in v.items() if kk in s["visible"]})
        elif k == "cal_check":
            if isinstance(v, dict):
                s["cal_check"].update({kk: float(vv) for kk, vv in v.items() if _number(vv) and vv > 0})
        elif k == "plot_sizes":
            if isinstance(v, dict):
                s["plot_sizes"] = {str(kk): int(vv) for kk, vv in v.items() if _number(vv) and vv > 0}
        elif k in s and (_same_kind(s[k], v) or (v is None and k in NULLABLE)):
            s[k] = v
    for key in ("analysis_channel", "viewer_channel"):
        if s[key] not in CHANNELS:
            s[key] = "pH_TC"
    if s["mode"] not in ("average", "decimate"):
        s["mode"] = "average"
    if not s["interval_s"] > 0:
        s["interval_s"] = 0.1
    return s


def save_settings(s):
    """Write the settings to :data:`SETTINGS_PATH`.

    Keys that start with ``_`` exist only while the program runs and are not
    written. The file is written to a temporary file and then renamed, so a
    crash cannot leave a half-written file. A write error is ignored.

    If ``s["_save_only"]`` holds a sequence of key names, the file is read
    again and only those keys are replaced. A viewer-only process uses this so
    that it does not overwrite settings (data folder, port and so on) that the
    logger saved while the viewer was open.

    Args:
        s: The settings dictionary.
    """
    out = {k: v for k, v in s.items() if not k.startswith("_")}
    only = s.get("_save_only")
    if only:
        cur = load_settings()
        cur.update({k: out[k] for k in only if k in out})
        out = cur
    tmp = SETTINGS_PATH.with_suffix(".tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        os.replace(tmp, SETTINGS_PATH)
    except OSError:
        pass


def stability_params(settings, ch):
    """Return a copy of the judgement settings of one quantity.

    Args:
        settings: The settings dictionary.
        ch: The quantity (a key of :data:`CHANNELS`).

    Returns:
        A dictionary with ``band``, ``stable_s``, ``step_th``, ``smooth_s``
        and ``window_s`` (see :data:`STABILITY_DEFAULTS`).
    """
    return dict(settings["stability"][ch])


def interval_to_n(interval_s):
    """Convert a recording interval to a number of Pico 2 lines.

    Args:
        interval_s: The recording interval [s].

    Returns:
        The number of 0.1 s lines in one interval (at least 1).
    """
    return max(1, int(round(float(interval_s) / PICO_PERIOD_S)))
