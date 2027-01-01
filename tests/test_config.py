# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Tests of reading and writing ``settings.json`` (``phlog.config``).

Values of the wrong shape must not crash the program, the settings must survive
a restart, and the viewer must not erase the settings of the logger.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp()
os.environ["PHLOG_SETTINGS"] = os.path.join(_TMP, "settings.json")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phlog import config  # noqa: E402
from phlog.config import DEFAULTS, VIEWER_KEYS, load_settings, save_settings  # noqa: E402


def _write(obj):
    """Write ``obj`` to the settings file: a string as it is, anything else as JSON."""
    Path(os.environ["PHLOG_SETTINGS"]).write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")


def test_wrong_types_are_ignored():
    """Values of the wrong type and unknown keys are ignored (defaults are used); a broken file gives the defaults."""
    _write({"stability": {"pH_TC": {"band": "wide", "stable_s": None, "step_th": 0.2}, "E_mV": 5},
            "visible": [1, 2], "interval_s": "fast", "mode": "sometimes", "plot_sizes": {"ph": "big", "e": 120},
            "cal_check": {"max_days": "week", "thr": 0.04}, "follow_span_s": None, "port": 7,
            "analysis_channel": "nothing", "unknown_key": 1, "geometry": 5})
    s = load_settings()
    assert s["stability"]["pH_TC"] == dict(DEFAULTS["stability"]["pH_TC"], step_th=0.2)
    assert s["stability"]["E_mV"] == DEFAULTS["stability"]["E_mV"]
    assert s["visible"] == DEFAULTS["visible"] and s["interval_s"] == 0.1 and s["mode"] == "average"
    assert s["plot_sizes"] == {"e": 120}
    assert s["cal_check"]["max_days"] == 7.0 and s["cal_check"]["thr"] == 0.04
    assert s["follow_span_s"] is None            # "All" stays as null
    assert s["port"] == "" and s["geometry"] == "" and s["analysis_channel"] == "pH_TC" and "unknown_key" not in s
    for bad in ("[1, 2]", "{broken", '"text"'):
        _write(bad)
        assert load_settings() == DEFAULTS


def test_options_survive_a_restart():
    """Saved settings are read back; items whose name starts with ``_`` are not written to the file."""
    s = load_settings()
    s["reload_history"] = False
    s["viewer_channel"] = "T_C"
    s["_private"] = "not saved"
    save_settings(s)
    again = load_settings()
    assert again["reload_history"] is False and again["viewer_channel"] == "T_C" and "_private" not in again
    assert "_private" not in json.loads(Path(os.environ["PHLOG_SETTINGS"]).read_text(encoding="utf-8"))


def test_viewer_does_not_overwrite_the_logger_settings():
    """A viewer-only process saves only its own items and keeps what the logger saved in the meantime."""
    _write({})
    viewer = load_settings()                     # the copy the viewer read when it started
    viewer["_save_only"] = VIEWER_KEYS
    logger = load_settings()                     # in the meantime, the logger saves
    logger.update(port="COM7", data_dir="D:/runs", interval_s=1.0)
    save_settings(logger)
    viewer["language"] = "en"                    # what was changed in the viewer
    viewer["visible"]["Rth_ohm"] = True
    viewer["port"] = "stale"
    save_settings(viewer)
    s = load_settings()
    assert (s["port"], s["data_dir"], s["interval_s"]) == ("COM7", "D:/runs", 1.0)
    assert s["language"] == "en" and s["visible"]["Rth_ohm"] is True


def test_old_settings_are_migrated():
    """Legacy settings written by pre-release versions are converted to the current names; dropped items are removed."""
    _write({"stability": {"pH": {"window_s": 40.0, "slope_th": 0.02, "unit_s": 12}}, "analysis_channel": "pH",
            "visible": {"pH": False}, "strength": 7})
    s = load_settings()
    assert s["analysis_channel"] == "pH_TC" and s["visible"]["pH_TC"] is False and "strength" not in s
    assert s["stability"]["pH_TC"]["window_s"] == 40.0 and "slope_th" not in s["stability"]["pH_TC"]
    assert config.stability_params(s, "pH_noTC")["band"] == DEFAULTS["stability"]["pH_noTC"]["band"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
