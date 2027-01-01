# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""pH-Tracy: recorder and viewer for the 9618S-10D pH electrode direct logger.

The package is the PC side of the logger. A Raspberry Pi Pico 2 sends the
electrode voltage and the temperature every 0.1 s over USB serial (firmware:
the ph-tracy_rp2350 repository). This package records the data, converts the
voltage to pH, shows live graphs, and does the pH calibration.

Modules:

* :mod:`phlog.launcher`: starts the recording process and the window.
* :mod:`phlog.core`: the recording process.
* :mod:`phlog.gui`: the recording window and the viewer.
* :mod:`phlog.calwindow`: the pH calibration window.
* :mod:`phlog.widgets`: screen parts (graphs, traffic light, tables).
* :mod:`phlog.analysis`: stability judgement, change detection, range statistics.
* :mod:`phlog.calibration`: buffer tables, calibration fitting, the pH calculation.
* :mod:`phlog.calcheck`: buffer health and the calibration check.
* :mod:`phlog.protocol`: line parsing, resampling, time stamps, the data file.
* :mod:`phlog.simpico`: a simulated Pico for trying the program without hardware.
* :mod:`phlog.config`: locations, default settings, ``settings.json``.
* :mod:`phlog.i18n`, :mod:`phlog.translations`: display languages.
* :mod:`phlog.helpdoc`: shows the user guide in the browser.
"""

#: Version of the program. It is written in the header of every data file.
__version__ = "1.00"
