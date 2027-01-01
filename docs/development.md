# Development

## How it works

```
Pico 2 ──USB──> recording process (phlog.core, raised priority)
                 ├ reading thread: read lines → time stamps → intervals → pH from the calibration
                 ├ writing thread: write the CSV (flush every row, fsync every 5 s)
                 ├ keeps the calibration history (calibration.json)
                 └ sends the rows to the window over 127.0.0.1:47615 (never waits for the window)
                        │
window process (phlog.gui) ── watched by the launcher (phlog.launcher), which reopens it if it exits abnormally
```

When the window connects, it asks the recording process for its state. If it is recording, the window reads the file being recorded and then receives the later rows from the recording process. The recording process keeps the last 300,000 rows of the current file and sends those after the point where the window's reading ended. So reopening the window loses no rows and repeats none. Messages from the recording process are sent in a language-independent form (the English text and its values) and translated by the window.

Platform-specific parts are small and are all in `phlog/core.py`, `phlog/launcher.py` and `phlog/gui.py`:

| Function | Windows | Linux | macOS |
|---|---|---|---|
| Priority of the recording process | priority class "High"; reading thread "time critical" | `os.setpriority` (needs a privilege; otherwise normal priority) | as Linux |
| Keeping the PC awake while recording | `SetThreadExecutionState` | `systemd-inhibit` helper process | `caffeinate` helper process |
| Detaching the recording process | detached process, new process group | new session | new session |
| Showing a file in its folder | Explorer, file selected | opens the folder | Finder, file selected |

## Files

| File | Content |
|---|---|
| `setup.bat`, `setup.sh` | setup (creates `.venv` and installs the packages) |
| `start_logger.bat`, `start_logger.sh` | open the recording window |
| `start_viewer.bat`, `start_viewer.sh` | open the viewer |
| `requirements.txt` | the Python packages the program needs |
| `phlog/core.py` | recording process |
| `phlog/gui.py` | windows (recording and viewer) |
| `phlog/calwindow.py` | pH calibration window |
| `phlog/calibration.py` | buffer tables, calibration fitting (standard and temperature), pH calculation, calibration history |
| `phlog/calcheck.py` | buffer health (deviation, degradation, unusual values) and the calibration check |
| `phlog/widgets.py` | screen parts (graphs, traffic light, tables) |
| `phlog/analysis.py` | stability judgement, change detection, range statistics |
| `phlog/protocol.py` | Pico line parsing, averaging and decimation, time stamps, CSV writing and reading |
| `phlog/i18n.py`, `phlog/translations.py` | display languages and translations |
| `phlog/helpdoc.py` | turns the user guide into a web page for Help → How to use |
| `phlog/launcher.py` | launcher (starts the recording process, watches and reopens the window) |
| `phlog/simpico.py` | simulated Pico |
| `phlog/config.py` | default settings and saving (`settings.json`) |
| `tests/` | tests |
| `docs/` | this documentation (Markdown, and the Sphinx project for Read the Docs) |
| `logs/` | program logs (`core.log`, `gui.log`, `launcher.log`); look here when something goes wrong. Not in git |
| `data/` | default data folder. Not in git |

Settings (language, port, interval, data folder, judgement settings, shown graphs and their heights, favourite buffers, calibration check settings and so on) are saved in `settings.json`, and the calibration history in `calibration.json`. Both are in the program folder and are not in git. Deleting `settings.json` restores the defaults.

## Tests

The tests need no hardware and no display: they use the simulated Pico, and the windows are created off screen.

Run all of them (Windows):

```powershell
.venv\Scripts\python.exe tests\run_all.py
```

Linux and macOS:

```bash
.venv/bin/python tests/run_all.py
```

`run_all.py` runs each test file in its own process, because each file sets its own settings path and connection port before it imports the program. To run some files only, name them: `tests/run_all.py core i18n`. A single file can also be run directly, for example `python tests/test_core.py`.

| File | What it tests |
|---|---|
| `test_protocol.py` | line parsing, averaging and decimation, time stamps, the CSV format, legacy files |
| `test_analysis.py` | stability judgement, change detection, predicted stable value, range statistics |
| `test_calibration.py` | calibration fitting (standard and temperature), the pH calculation, the history file |
| `test_calcheck.py` | buffer health and the calibration check |
| `test_core.py` | the recording process with the simulated Pico: no row is lost when the window reconnects |
| `test_gui_offscreen.py` | the windows, created off screen, in every display language |
| `test_i18n.py` | every on-screen text has its translations |
| `test_helpdoc.py` | the user guide converts to HTML |
| `test_config.py` | reading and writing `settings.json` |

## Display languages

The on-screen texts are written in English in the code and passed through `tr()`:

```python
from .i18n import tr
label.setText(tr("Stop recording"))
status.setText(tr("{n} rows", n=rows))
```

`phlog/translations.py` maps each English text to its Japanese and Taiwanese Mandarin translations. After adding or changing a text, add or change its entry there and run `tests/test_i18n.py`: it reports texts without a translation, entries that are no longer used, and translations whose `{}` fields differ.

## Building this documentation

The documentation is a Sphinx project in `docs/`. The pages are Markdown (MyST), and the API reference is generated from the docstrings in the code (autodoc with napoleon, Google style).

```bash
python -m pip install -r docs/requirements.txt
python -m sphinx -b html docs docs/_build/html
```

Open `docs/_build/html/index.html`. On Read the Docs the same build runs from `.readthedocs.yaml`; import the repository there once and the pages are rebuilt on every push.

When you add a module to `phlog/`, add a page for it in `docs/api/`. Write a docstring for every module, class and function, and a `#:` comment above every module-level constant; that is what the API reference shows.
