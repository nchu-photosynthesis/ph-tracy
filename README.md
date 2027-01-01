# pH-Tracy

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25866762.svg)](https://doi.org/10.5281/zenodo.25866762)

Recorder and viewer for a pH electrode that is read directly by a Raspberry Pi Pico 2.

![The viewer showing a recording made with the simulated Pico](docs/images/viewer.png)

pH-Tracy is the PC program of a laboratory pH logger. A HORIBA 9618S-10D micro pH electrode (glass electrode, reference electrode and thermistor in one probe) is read directly by a small board built around a Raspberry Pi Pico 2. The board sends the electrode voltage and the temperature every 0.1 s over USB. pH-Tracy records them, converts the voltage to pH, shows live graphs, and does the pH calibration.

- **This repository** is the PC program (Python). It runs on Windows, Linux and macOS.
- [**ph-tracy_rp2350**](https://github.com/nchu-photosynthesis/ph-tracy_rp2350), the companion repository, holds the firmware of the Pico 2 and the hardware design (schematic, parts list, board layout, case).

Version 1.00. The documentation is published at <https://ph-tracy.readthedocs.io/>.

## Features

- **Recording that survives the window.** Recording runs in its own process. If the window crashes, freezes or is closed, recording goes on; when the window is opened again it finds the recording and resumes drawing. While recording, the PC is kept from going to sleep.
- **Recording interval from 0.1 s to 1 min**, as the average or the last value of each interval. Data is saved as CSV that opens directly in Excel.
- **Four quantities, shown and saved:** pH without temperature compensation, pH with temperature compensation, the electrode voltage, and the temperature.
- **pH calibration** in a small window: favourite buffer buttons, buffers of any pH, standard buffer sets (JIS / NIST, US, DIN 19267) with their temperature tables, automatic capture when the voltage is stable, and a calibration history.
  - **Temperature calibration:** buffers measured at several temperatures also give the temperature coefficient of the voltage at pH 7.
  - **Buffer health:** from the history, the deviation and degradation of each buffer, a warning when a buffer reads unusually, and the predicted days until it should be replaced.
  - **Calibration check:** tells when calibration is needed, and which buffers to measure at which temperatures.
- **Traffic light** for stability: red for unstable, yellow for stable, blue for steady, with a band and a time that you set. After a large change the program shows the value before, the rate of change and the value after; while the value is changing it shows a predicted stable value.
- **Viewer** for saved files, with the same screen as recording: range selection with statistics, the list of changes, and the judgement.
- **Three display languages:** English, Japanese and Taiwanese Mandarin, switched while the windows stay open.
- **A simulated Pico** is built in, so every function can be tried without the hardware.

## Requirements

| Item | Requirement |
|---|---|
| Operating system | Windows 10 or 11 (64-bit); Linux (x86-64 or ARM64, with a desktop); macOS 12 or later |
| Python | 3.10 or later, 64-bit |
| Python packages | PySide6-Essentials 6.8 or later, pyqtgraph 0.13.7 or later, pyserial 3.5 or later, numpy 1.26 or later (installed by the setup script from `requirements.txt`) |
| Disk space | about 400 MB for the Python packages, plus the recorded data (about 3 MB per hour at the 0.1 s interval) |
| Hardware | the Pico 2 logger board of ph-tracy_rp2350, connected by USB (no driver needed). Not needed for trying the program: choose the **SIM** port |

## Installation and first start

The step-by-step instructions, starting from the installation of Python, are in **[docs/installation.md](docs/installation.md)**. In short:

**Windows**

1. Install Python 3 from <https://www.python.org/downloads/windows/> and tick **Add python.exe to PATH** in the installer.
2. Download this repository (**Code → Download ZIP**) and extract it, for example to `C:\pH-Tracy`.
3. Double-click `setup.bat` (once). It creates `.venv` and installs the packages.
4. Double-click `start_logger.bat`.

**Linux (Ubuntu / Debian)**

```bash
sudo apt install python3 python3-venv python3-pip libxcb-cursor0
sudo usermod -aG dialout $USER     # serial port access; log out and in again
bash setup.sh                      # once
bash start_logger.sh
```

**macOS**

```bash
bash setup.sh                      # once; needs Python 3.10 or later
bash start_logger.sh
```

To try it without the hardware, choose **SIM** as the port and press **● Start recording**.

## Documentation

| Document | Content |
|---|---|
| [Installation](docs/installation.md) | requirements, installation on Windows, Linux and macOS, updating, problems |
| [User guide](docs/user_guide.md) | recording, pH calibration, viewer, traffic light and change detection, file format, simulated Pico. The same text opens from **Help → How to use** in the program |
| [Development](docs/development.md) | how it works, files, tests, display languages, building the documentation |
| [API reference](https://ph-tracy.readthedocs.io/en/latest/api/index.html) | generated from the code by Sphinx and published on [Read the Docs](https://about.readthedocs.com/) with the documents above. To build it yourself, see [Building this documentation](docs/development.md#building-this-documentation) |

## Tests

```powershell
.venv\Scripts\python.exe tests\run_all.py
```

On Linux and macOS: `.venv/bin/python tests/run_all.py`. The tests need no hardware and no display.

## Citation

If you use pH-Tracy, please cite the version you used. For version 1.00:

> Sugimoto K, Terashima I (2027) pH-Tracy: recorder and viewer for a pH electrode read directly by a Raspberry Pi Pico 2. Version 1.00. Zenodo. <https://doi.org/10.5281/zenodo.25866763>

To refer to pH-Tracy without a version, leave out "Version 1.00." and use the DOI [10.5281/zenodo.25866762](https://doi.org/10.5281/zenodo.25866762), which stands for all versions and leads to the newest one. Each release is archived at [Zenodo](https://zenodo.org/). The citation data is in [`CITATION.cff`](CITATION.cff); on GitHub, **Cite this repository** shows it in APA and BibTeX form.

The firmware and the hardware design have their own DOI: [10.5281/zenodo.25866775](https://doi.org/10.5281/zenodo.25866775).

## Licence

Copyright (C) 2026-2027 Kazuhiko Sugimoto <sugimoto@nchu.edu.tw>, Ichiro Terashima <terashimaichiro@nchu.edu.tw>.

pH-Tracy is free software: you can redistribute it and/or modify it under the terms of the GNU General Public License version 3 as published by the Free Software Foundation (version 3 only, `GPL-3.0-only`). It is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See [LICENSE](LICENSE) for the full text.

pH-Tracy uses these packages, which are installed separately by the setup script and are not part of this repository: [Qt for Python (PySide6)](https://doc.qt.io/qtforpython-6/) (LGPL-3.0), [pyqtgraph](https://www.pyqtgraph.org/) (MIT), [pySerial](https://github.com/pyserial/pyserial) (BSD-3-Clause) and [NumPy](https://numpy.org/) (BSD-3-Clause).
