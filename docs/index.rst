pH-Tracy
========

pH-Tracy is the PC program of a laboratory pH logger. A HORIBA 9618S-10D micro pH
electrode is read directly by a small board built around a
Raspberry Pi Pico 2. The board sends the electrode voltage and the temperature
every 0.1 s over USB. pH-Tracy records them, converts the voltage to pH, shows
live graphs, and does the pH calibration.

.. image:: images/viewer.png
   :alt: The viewer showing a recording made with the simulated Pico
   :width: 100%

* It runs on Windows, Linux and macOS (Python 3.10 or later).
* Recording runs in its own process, so it goes on if the window is closed or crashes.
* A simulated Pico is built in, so every function can be tried without the hardware.

The board, its firmware and the hardware design are in the companion repository
**ph-tracy_rp2350**.

pH-Tracy is free software under the GNU General Public License, version 3 (version 3 only).
Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima.

.. toctree::
   :maxdepth: 2
   :caption: Using pH-Tracy

   installation
   user_guide

.. toctree::
   :maxdepth: 2
   :caption: For developers

   development
   api/index
