# Installation

pH-Tracy runs on Windows, Linux and macOS. It is a Python program: you install Python, download pH-Tracy, and run a setup script once. The setup script installs everything else into a `.venv` folder inside the pH-Tracy folder, so nothing else on the PC is changed.

## Requirements

| Item | Requirement |
|---|---|
| Operating system | Windows 10 or 11 (64-bit); Linux (x86-64 or ARM64, with a desktop); macOS 12 or later |
| Python | 3.10 or later, 64-bit |
| Python packages | PySide6-Essentials 6.8 or later, pyqtgraph 0.13.7 or later, pyserial 3.5 or later, numpy 1.26 or later. The setup script installs them from `requirements.txt` |
| Disk space | about 400 MB for the `.venv` folder, plus the recorded data (about 3 MB per hour at the 0.1 s interval) |
| Internet | needed once, for the setup script |
| Logger hardware | the Pico 2 logger board of the ph-tracy_rp2350 repository, connected by USB. No driver is needed. Without the hardware, the built-in simulated Pico lets you try every function |

## Windows

### 1. Install Python

1. Open <https://www.python.org/downloads/windows/> and download the latest Python 3 installer for Windows (64-bit).
2. Run the installer. On its first page, tick **Add python.exe to PATH**, then choose **Install Now**.
3. Check the installation: open PowerShell (press the Windows key, type `powershell`, press Enter) and run:

   ```powershell
   python --version
   ```

   It should print `Python 3.10` or a later version. If it prints nothing or opens the Microsoft Store, run the installer again and tick **Add python.exe to PATH**.

Python from the Microsoft Store or installed with `winget` works too.

### 2. Download pH-Tracy

- On the pH-Tracy page on GitHub, click **Code → Download ZIP**, and extract the ZIP file to a folder of your choice, for example `C:\pH-Tracy`.
- Or, with Git installed, clone the repository into that folder.

Choose a folder that you can write to (not `C:\Program Files`): the program saves its settings, logs and, by default, the data in its own folder.

### 3. Run the setup script (once)

Double-click `setup.bat` in the `ph-tracy` folder. It creates the `.venv` folder and installs the packages. This takes a few minutes. When it prints `Done.`, press a key to close the window.

If Windows shows "Windows protected your PC" for the `.bat` file, choose **More info → Run anyway**.

### 4. Start pH-Tracy

- Double-click `start_logger.bat` to open the recording window.
- Double-click `start_viewer.bat` to open the viewer. You can also drop a data file onto `start_viewer.bat`.

To try the program without the hardware, choose **SIM** as the port and press **● Start recording** (see [Trying without a Pico](user_guide.md#trying-without-a-pico)).

For a desktop shortcut, right-click `start_logger.bat` and choose **Send to → Desktop (create shortcut)** (on Windows 11, **Show more options** first).

### The serial port on Windows

Connect the Pico 2 by USB. Windows 10 and 11 install the driver by themselves, and the board appears as **USB Serial Device (COMx)** under **Ports (COM & LPT)** in Device Manager. In pH-Tracy the port is marked "← Pico", and **Auto** finds it.

## Linux

The commands below are for Ubuntu and Debian. On other distributions, install the same things with your package manager.

### 1. Install Python and the system libraries

```bash
sudo apt update
sudo apt install python3 python3-venv python3-pip libxcb-cursor0
```

- `python3-venv` and `python3-pip` are needed by the setup script; Ubuntu does not install them with `python3`.
- `libxcb-cursor0` is needed by the Qt windows on X11. A desktop installation of Ubuntu already has the other libraries that Qt uses.

Check the version (3.10 or later):

```bash
python3 --version
```

### 2. Allow your user to open the serial port

The Pico 2 appears as `/dev/ttyACM0` (or `ttyACM1`, ...), which only members of the `dialout` group may open:

```bash
sudo usermod -aG dialout $USER
```

Log out and log in again for the change to take effect.

### 3. Download pH-Tracy and run the setup script (once)

Download and extract the ZIP file from GitHub, or clone the repository. Then, in the `ph-tracy` folder:

```bash
bash setup.sh
```

### 4. Start pH-Tracy

```bash
bash start_logger.sh
```

```bash
bash start_viewer.sh            # or: bash start_viewer.sh data/pH_20270101_120000.csv
```

The scripts start the program in the background and return at once; the terminal can be closed.

### Notes for Linux

- **Sleep prevention.** While recording, pH-Tracy asks the system not to suspend, using `systemd-inhibit`. If your system does not have it or does not permit it, recording still works, but set the power settings of your desktop so that the PC does not suspend during a long recording.
- **Priority.** Raising the priority of the recording process needs a privilege that normal users do not have. The recording runs at normal priority, which is enough on an idle PC.
- **Fonts for Japanese and Taiwanese Mandarin.** To use those display languages, install a CJK font, for example `sudo apt install fonts-noto-cjk`.

## macOS

pH-Tracy uses only cross-platform libraries and is expected to work on macOS, but the authors have not tested it there.

1. Install Python 3.10 or later: download the macOS installer from <https://www.python.org/downloads/macos/>, or run `brew install python` if you use Homebrew.
2. Download and extract the ZIP file from GitHub, or clone the repository.
3. In Terminal, in the `ph-tracy` folder, run the setup script once:

   ```bash
   bash setup.sh
   ```

4. Start the program:

   ```bash
   bash start_logger.sh
   ```

The Pico 2 appears as `/dev/cu.usbmodemXXXX`. No driver and no permission change are needed.

## Updating

1. Stop recording and close pH-Tracy.
2. Replace the program files with the new version (extract the new ZIP over the old folder, or `git pull`). Keep `settings.json`, `calibration.json` and your data folder.
3. Run the setup script again, in case the required packages changed.

## Uninstalling

Delete the `ph-tracy` folder. Copy your data folder and `calibration.json` elsewhere first if you want to keep them. pH-Tracy writes nothing outside its folder, except the data folder if you chose another place for it.

## Problems

| Problem | What to do |
|---|---|
| `setup.bat` says "Python 3 was not found" | Install Python and tick **Add python.exe to PATH** (see above) |
| `setup.sh` fails with "ensurepip is not available" | `sudo apt install python3-venv python3-pip`, then run `bash setup.sh` again |
| The start script says "Run setup.bat first." (Windows) or "Run setup first" (Linux, macOS) | Run the setup script once |
| The window does not open on Linux, and `logs/gui.log` or the terminal mentions the "xcb" platform plugin | `sudo apt install libxcb-cursor0` |
| The Pico 2 is not in the port list | Check the USB cable (some cables carry power only); press the reload button next to the port list; on Linux check the `dialout` group |
| "Cannot open the port" | Another program (a serial terminal, another pH-Tracy) has the port open. Close it |
| Something else | Look at the files in the `logs` folder: `core.log` (recording process), `gui.log` (window), `launcher.log` |
