# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Recording process (runs in a process separate from the window).

- The thread that reads the USB serial port runs with the highest priority.
  On Windows the process is set to ``HIGH_PRIORITY_CLASS`` and the reading
  thread to ``THREAD_PRIORITY_TIME_CRITICAL``. On Linux and macOS the process
  asks for a higher priority with ``os.setpriority`` and, when that is not
  permitted, runs at normal priority.
- While recording, the PC does not go to sleep and the screen does not turn
  off. The reading thread asks the operating system for this, so it holds
  even if the window program is closed or crashes. On Windows the request is
  ``SetThreadExecutionState``; on Linux a ``systemd-inhibit`` helper process
  is run, and on macOS ``caffeinate``.
- The lines read are combined into the recording interval (average or
  decimate) and written to the CSV file in another thread (flush after every
  row, fsync every 5 s).
- The window process is connected over ``127.0.0.1``. Recording continues if
  the window crashes or freezes. When the window is opened again, it reads
  the file being recorded again and goes on showing the data from there.

Usage::

    python -m phlog.core     # normally started by phlog.launcher

On Windows the launcher starts it with ``pythonw``, so that no console window
opens.

Main parts:

- :class:`Core`: the process itself. It accepts the windows, carries out their
  commands, and keeps the calibration in use and the calibration history.
- :class:`Recording`: one recording, with the serial reading thread.
- :class:`CsvWriter`: the thread that writes the data file.
- :class:`ClientLink`: the link to one window.
- :func:`set_process_priority_high`, :func:`set_thread_priority_critical` and
  :func:`keep_system_awake`: priority and sleep prevention on each platform.
- :func:`list_ports` and :func:`open_port`: the serial ports.
"""

import collections
import ctypes
import logging
import logging.handlers
import math
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from multiprocessing.connection import Listener
from pathlib import Path

from . import __version__
from . import calibration as calib
from .config import (CAL_PATH, IPC_ADDRESS, IPC_AUTHKEY, LOG_DIR, PICO_PERIOD_S, SIM_PORT,
                     DEFAULT_DATA_DIR, interval_to_n)
from .protocol import (F, Resampler, TimeBase, format_comment, format_header,
                       format_row, make_row, parse_pico_line)

log = logging.getLogger("phlog.core")


class CoreError(Exception):
    """An error that is reported to the window.

    The recording process does not know the display language, so the error
    carries the English text and the values to put in it, and the window
    translates it.

    Attributes:
        key: The English text. It may contain ``str.format`` fields such as
            ``{port}``.
        args_: Dictionary of the values for the fields.
    """

    def __init__(self, key, **args):
        """Create the error.

        Args:
            key: The English text, which may contain ``str.format`` fields.
            **args: Values for the fields.
        """
        super().__init__(key.format(**args) if args else key)
        self.key = key
        self.args_ = args


def N_(text):
    """Mark ``text`` as translatable without translating it.

    The recording process sends such a text to the window as it is, and the
    window translates it.

    Args:
        text: The English text.

    Returns:
        ``text`` unchanged.
    """
    return text


#: Error shown while the USB link is lost. It is cleared when data arrive again.
MSG_USB_LOST = N_("USB disconnected ({err}). Waiting for reconnection")

#: Largest number of rows kept to hand to a window that connects again (rows of the current file only).
RING_MAX = 300_000

#: Number of recent messages kept to hand to a window when it connects.
MSG_MAX = 300

#: When not recording and with no window connected, the process ends after this time [s].
IDLE_EXIT_S = 60.0

#: When no data has come for this time, the state is "no data" [s].
NO_DATA_S = 3.0

#: Time to wait, after opening the port, for the Pico 2 settings to arrive [s].
#: If they have not arrived by then, ``show`` is sent.
SHOW_DELAY_S = 0.5

#: The data file is committed to disk with ``os.fsync`` when this time has passed since the last commit [s].
FSYNC_S = 5.0

#: USB vendor ID of Raspberry Pi, by which the Pico 2 is found among the serial ports.
PICO_VID = 0x2E8A

# ---------------------------------------------------------------- priority and sleep prevention

#: Windows priority class "High", for ``SetPriorityClass``.
HIGH_PRIORITY_CLASS = 0x00000080

#: Windows thread priority "time critical", for ``SetThreadPriority``.
THREAD_PRIORITY_TIME_CRITICAL = 15

#: ``SetThreadExecutionState`` flag meaning that the request stays in effect until the next call.
ES_CONTINUOUS = 0x80000000

#: ``SetThreadExecutionState`` flag meaning that the system must not go to sleep.
ES_SYSTEM_REQUIRED = 0x00000001

#: ``SetThreadExecutionState`` flag meaning that the display must stay on.
ES_DISPLAY_REQUIRED = 0x00000002


# The kernel32 library, loaded by _k32() when it is first needed (Windows only).
_kernel32 = None


def _k32():
    """Return the kernel32 library with the types of its functions declared.

    The types are declared so that 64-bit handles are passed correctly.

    Returns:
        The ``ctypes.WinDLL`` object for kernel32 on Windows, or None on any
        other platform.
    """
    global _kernel32
    if sys.platform != "win32":
        return None
    if _kernel32 is None:
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.GetCurrentProcess.restype = wintypes.HANDLE
        k.GetCurrentThread.restype = wintypes.HANDLE
        k.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k.SetPriorityClass.restype = wintypes.BOOL
        k.SetThreadPriority.argtypes = [wintypes.HANDLE, ctypes.c_int]
        k.SetThreadPriority.restype = wintypes.BOOL
        k.SetThreadExecutionState.argtypes = [wintypes.DWORD]
        k.SetThreadExecutionState.restype = wintypes.DWORD
        _kernel32 = k
    return _kernel32


def set_process_priority_high():
    """Raise the priority of this process.

    - Windows: the priority class is set to ``HIGH_PRIORITY_CLASS``. A failure
      is written to the log.
    - Linux and macOS: ``os.setpriority`` is asked for a niceness of -10 for
      this process. When that is not permitted or not available, the reason
      is written to the log and recording runs at normal priority.
    """
    k = _k32()
    if k:
        if not k.SetPriorityClass(k.GetCurrentProcess(), HIGH_PRIORITY_CLASS):
            log.warning("SetPriorityClass failed: %d", ctypes.get_last_error())
        return
    try:
        os.setpriority(os.PRIO_PROCESS, 0, -10)
    except (AttributeError, OSError) as e:
        log.info("priority not raised (%s); recording runs at normal priority", e)


def set_thread_priority_critical():
    """Raise the priority of the calling thread to the highest.

    On Windows the thread is set to ``THREAD_PRIORITY_TIME_CRITICAL``; a
    failure is written to the log. On Linux and macOS this does nothing. The
    serial reading thread calls it for itself.
    """
    k = _k32()
    if k and not k.SetThreadPriority(k.GetCurrentThread(), THREAD_PRIORITY_TIME_CRITICAL):
        log.warning("SetThreadPriority failed: %d", ctypes.get_last_error())


def keep_system_awake(on):
    """Keep the PC from going to sleep, and the screen from turning off, while recording.

    - Windows: ``SetThreadExecutionState`` is called. Windows remembers this
      request as belonging to the thread that made it, and cancels it when
      that thread ends. So call this from the reading thread, which runs for
      the whole recording. (If it were called from a thread of the link to
      the window, the request would be cancelled when the window is closed.)
    - Linux: a helper process is run, ``systemd-inhibit`` holding an
      ``idle:sleep`` lock in block mode for as long as this process lives.
    - macOS: a helper process is run, ``caffeinate -d -i`` waiting for this
      process.

    On Linux and macOS the helper runs in a session of its own; turning the
    request off sends ``SIGTERM`` to its process group and waits up to 2 s
    for it. When the helper cannot be started, or ends at once (for example
    ``systemd-inhibit`` is refused in a remote session), that is written to
    the log and recording goes on without sleep prevention.

    Args:
        on: True to make the request, False to take it back.
    """
    k = _k32()
    if k:
        k.SetThreadExecutionState(ES_CONTINUOUS | ((ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED) if on else 0))
        return
    global _awake_proc
    with _awake_lock:
        if on and _awake_proc is None:
            try:
                _awake_proc = subprocess.Popen(_awake_command(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                               stderr=subprocess.DEVNULL, start_new_session=True)
            except OSError as e:
                log.info("sleep prevention is not available: %s", e)
                return
            try:
                code = _awake_proc.wait(AWAKE_CHECK_S)
            except subprocess.TimeoutExpired:
                return   # still running: the request is held
            log.info("sleep prevention is not available: %s ended with code %s", _awake_command()[0], code)
            _awake_proc = None
        elif not on and _awake_proc is not None:
            proc, _awake_proc = _awake_proc, None
            try:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(2)
            except (OSError, subprocess.TimeoutExpired) as e:
                log.info("sleep prevention helper did not stop: %s", e)


#: Time given to the sleep-prevention helper to fail before it counts as running [s] (Linux and macOS).
AWAKE_CHECK_S = 0.3

# The helper process that keeps the PC awake on Linux and macOS (None when it is not running),
# and the lock that guards it.
_awake_proc = None
_awake_lock = threading.Lock()


def _awake_command():
    """Return the command line of the helper process that keeps the PC awake (Linux and macOS).

    Both commands end by themselves when this process ends.

    Returns:
        A list of arguments. On macOS it is ``caffeinate -d -i -w <pid>``.
        Otherwise it is ``systemd-inhibit`` with ``--what=idle:sleep`` and
        ``--mode=block``, running ``tail --pid=<pid> -f /dev/null``.
        ``<pid>`` is the ID of this process.
    """
    pid = str(os.getpid())
    if sys.platform == "darwin":
        return ["caffeinate", "-d", "-i", "-w", pid]
    return ["systemd-inhibit", "--what=idle:sleep", "--who=pH-Tracy", "--why=Recording pH data",
            "--mode=block", "tail", f"--pid={pid}", "-f", "/dev/null"]


# ---------------------------------------------------------------- ports

def list_ports():
    """List the serial ports that can be chosen.

    Returns:
        A list of dictionaries, the serial ports of the PC sorted by device
        name, followed by the simulated Pico
        (:data:`phlog.config.SIM_PORT`). On Linux the built-in ``/dev/ttyS*``
        ports that report no hardware are left out; there can be dozens of
        them, and the Pico 2 is never one of them. Each has:

        - ``"device"``: the name of the port (for example ``COM6``).
        - ``"description"``: the description of the port.
        - ``"pico"``: True when the USB vendor ID is :data:`PICO_VID`.

        If the ports cannot be listed, that is written to the log and the
        simulated Pico is still returned.
    """
    out = []
    try:
        from serial.tools import list_ports as lp
        for p in sorted(lp.comports(), key=lambda p: p.device):
            if p.device.startswith("/dev/ttyS") and (p.hwid or "n/a") == "n/a":
                continue
            out.append({"device": p.device, "description": p.description or "",
                        "pico": p.vid == PICO_VID})
    except Exception as e:  # pragma: no cover
        log.warning("list_ports: %s", e)
    out.append({"device": SIM_PORT, "description": "Simulated data (try without a Pico)", "pico": False})
    return out


def find_pico_port():
    """Find the Pico 2 among the serial ports.

    Returns:
        The device name of the first port whose USB vendor ID is
        :data:`PICO_VID`, or None when there is none.
    """
    for p in list_ports():
        if p["pico"]:
            return p["device"]
    return None


def open_port(name):
    """Open a serial port, or the simulated Pico.

    A serial port is opened at 115200 baud with a read timeout of 0.2 s and a
    write timeout of 1.0 s, and DTR is set.

    Args:
        name: The device name. :data:`phlog.config.SIM_PORT` opens the
            simulated Pico. An empty string or ``"AUTO"`` opens the port
            found by :func:`find_pico_port`.

    Returns:
        The open ``serial.Serial``, or a :class:`phlog.simpico.SimPico`.

    Raises:
        CoreError: ``name`` asks for automatic detection and no Pico 2 was
            found.
        serial.SerialException: The port could not be opened.
    """
    if name == SIM_PORT:
        from .simpico import SimPico
        return SimPico()
    import serial
    if name in ("", "AUTO"):
        name = find_pico_port()
        if not name:
            raise CoreError(N_("Pico 2 not found"))
    ser = serial.Serial(name, 115200, timeout=0.2, write_timeout=1.0)
    try:
        ser.set_buffer_size(rx_size=1 << 16, tx_size=4096)
    except Exception:
        pass
    ser.dtr = True  # the firmware learns from DTR that the PC is connected
    return ser


# ---------------------------------------------------------------- the thread that writes the CSV

class CsvWriter:
    """Writes one data file in a thread of its own.

    The reading thread only puts text in a queue, so it never waits for the
    disk. The writing thread takes everything that is waiting, writes it and
    flushes it, and commits the file to disk with ``os.fsync`` when
    :data:`FSYNC_S` seconds have passed since the last commit, and when the
    file is closed. If the PC stops suddenly, at most the last few seconds
    are lost.

    The file is UTF-8 with a byte order mark, so that Excel opens it directly.

    Attributes:
        path: Path of the file.
        on_error: Function called with the error text when writing fails.
        q: Queue of the text to write; None in it ends the thread.
        f: The open file.
        thread: The writing thread.
    """

    def __init__(self, path, header, on_error):
        """Create the file, write its head and start the writing thread.

        Args:
            path: Path of the file to create.
            header: Text written at the head of the file.
            on_error: Function called with the error text (a string) when
                writing fails. It is called in the writing thread.

        Raises:
            OSError: The file could not be created.
        """
        self.path = Path(path)
        self.on_error = on_error
        self.q = queue.Queue()
        self.f = open(self.path, "w", encoding="utf-8-sig", newline="")
        self.f.write(header)
        self.f.flush()
        self.thread = threading.Thread(target=self._run, name="csv-writer", daemon=True)
        self.thread.start()

    def write(self, text):
        """Queue text to be written to the file. It does not wait for the disk.

        Args:
            text: One or more complete lines.
        """
        self.q.put(text)

    def close(self):
        """Write what is waiting, commit the file to disk and close it.

        It waits up to 10 s for the writing thread to finish.
        """
        self.q.put(None)
        self.thread.join(10)

    def _run(self):
        """Body of the writing thread.

        It writes and flushes the queued text, commits the file to disk when
        it is time, and closes the file when :meth:`close` has been called.
        An error while writing is written to the log and passed to
        ``on_error``; the thread goes on.
        """
        last_sync = time.monotonic()
        done = False
        while not done:
            try:
                item = self.q.get(timeout=1.0)
            except queue.Empty:
                item = ""
            chunk = []
            while True:
                if item is None:
                    done = True
                    break
                if item:
                    chunk.append(item)
                try:
                    item = self.q.get_nowait()
                except queue.Empty:
                    break
            try:
                if chunk:
                    self.f.write("".join(chunk))
                    self.f.flush()
                if done or (time.monotonic() - last_sync > FSYNC_S):
                    os.fsync(self.f.fileno())
                    last_sync = time.monotonic()
            except OSError as e:
                log.error("write %s: %s", self.path, e)
                self.on_error(str(e))
        try:
            self.f.close()
        except OSError:
            pass


# ---------------------------------------------------------------- one recording

class Recording:
    """One recording, from "Start recording" to "Stop recording".

    It owns the serial port, the reading thread, the conversion to the
    recording interval and the data file. The reading thread reads the lines
    of the Pico 2, puts time stamps on them, combines them into rows of the
    recording interval, calculates the pH with the calibration in use, queues
    the rows for the data file and passes them on to the windows.

    Unplugging USB does not end the recording: the port is tried again once a
    second and writing continues in the same file. A recording can go on in a
    new file (see :meth:`request`).

    Attributes:
        core: The :class:`Core` the recording belongs to.
        port: The port asked for (``"AUTO"`` when none was given).
        folder: Folder of the data files.
        n: Number of Pico lines in one recording interval.
        mode: ``"average"`` or ``"decimate"``.
        resampler: The :class:`phlog.protocol.Resampler`.
        tb: The :class:`phlog.protocol.TimeBase`.
        virt: For a simulated Pico that runs faster or slower than real time,
            the list ``[offset, last t_s]`` that turns its ``t_s`` into the
            time; otherwise None.
        ser: The open port, or None while it is not open.
        ser_lock: Lock for replacing :attr:`ser` and for writing to the port
            from other threads.
        stop_evt: Event that tells the reading thread to stop.
        actions: Queue of the operations to carry out in the reading thread.
        writer: The :class:`CsvWriter` of the current file.
        path: Path of the current file.
        start_epoch: PC time at which the current file was started, in epoch
            seconds [s]. ``elapsed_s`` of the rows counts from it.
        rows: Number of rows written to the current file.
        last_epoch: Time of the last row written, in epoch seconds [s], or
            None. It is used for the note of when the calibration was changed.
        lines: Number of data lines received.
        junk: Number of lines thrown away (unreadable lines, and old lines
            left over when the port was opened).
        reconnects: Number of times the port was lost.
        last_data_mono: ``time.monotonic()`` of the last data line.
        connected: True while the port is open.
        port_open_name: Name of the port that was actually opened.
        error: The current error as ``{"key": English text, "args": {...}}``,
            or None.
        thread: The reading thread.
    """

    def __init__(self, core, port, folder, interval_s, mode):
        """Prepare a recording. Nothing is opened until :meth:`start`.

        Args:
            core: The :class:`Core` the recording belongs to.
            port: Name of the serial port. None, an empty string or
                ``"AUTO"`` finds the Pico 2 automatically.
            folder: Folder for the data files. None or an empty string means
                :data:`phlog.config.DEFAULT_DATA_DIR`.
            interval_s: Recording interval [s].
            mode: ``"average"`` or ``"decimate"``.
        """
        self.core = core
        self.port = port or "AUTO"
        self.folder = Path(folder or DEFAULT_DATA_DIR)
        self.n = interval_to_n(interval_s)
        self.mode = mode
        self.resampler = Resampler(self.n, mode)
        self.tb = TimeBase()
        self.virt = None
        self.ser = None
        self.ser_lock = threading.Lock()
        self.stop_evt = threading.Event()
        self.actions = queue.SimpleQueue()  # operations to carry out in the reading thread
        self.writer = None
        self.path = None
        self.start_epoch = None
        self.rows = 0
        self.last_epoch = None   # time of the last row written (for the note of when the calibration was changed)
        self.lines = 0
        self.junk = 0
        self.reconnects = 0
        self.last_data_mono = None
        self.connected = False
        self.port_open_name = ""
        self.error = None
        self.thread = None
        # The line that came just after the port was opened (kept until it is known to follow on to the next line).
        self._held = None
        self._probing = False
        self._bad_lines = 0
        # Whether the Pico 2 settings (firmware version and so on) have arrived.
        self._banner = False
        # If the settings have not arrived by this time, show is sent (time.monotonic).
        self._show_due = None

    @property
    def interval_s(self):
        """The recording interval [s]."""
        return self.n * PICO_PERIOD_S

    # ---- files ----
    def _new_path(self):
        """Return the path of a new data file, ``pH_YYYYMMDD_HHMMSS.csv`` in the data folder.

        The folder is created when it does not exist. When a file of that
        name exists, ``_2``, ``_3`` and so on is added to the name.
        """
        self.folder.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        p = self.folder / f"pH_{stamp}.csv"
        k = 2
        while p.exists():
            p = self.folder / f"pH_{stamp}_{k}.csv"
            k += 1
        return p

    def _open_file(self):
        """Start a new data file and tell the windows about it.

        The head of the file notes the start time, the port, the recording
        interval, the mode and the calibration in use. :attr:`start_epoch`
        becomes the time now and :attr:`rows` starts again from 0. When the
        port is already open (a new file in the middle of a recording), the
        Pico 2 is asked to send its settings again.
        """
        self.start_epoch = time.time()
        self.path = self._new_path()
        header = format_header(self.start_epoch, self.port, self.interval_s, self.mode, __version__,
                               calib.describe(self.core.cal))
        self.writer = CsvWriter(self.path, header, lambda e: self._set_error(N_("Cannot write the file: {err}"), err=e))
        self.rows = 0
        if self.ser is not None:
            # A new file was started in the middle of a recording: ask the Pico 2 to send its settings again,
            # so that this file also holds them.
            self._banner = False
            self._show_due = time.monotonic()
        self.core.file_started(str(self.path))
        log.info("file %s", self.path)

    def _set_error(self, key, **args):
        """Keep an error as the current error and send it to the windows.

        Args:
            key: The English text, which may contain ``str.format`` fields.
            **args: Values for the fields.
        """
        self.error = {"key": key, "args": args}
        self.core.broadcast_msg(N_("[Recording] {text}"), text={"key": key, "args": args})

    def comment(self, text, epoch=None):
        """Write a note line (``# time | text``) into the data file.

        Args:
            text: The note.
            epoch: Time of the note in epoch seconds [s]. None means now.
        """
        epoch = time.time() if epoch is None else epoch
        if self.writer:
            self.writer.write(format_comment(epoch, text))

    # ---- start and stop ----
    def start(self):
        """Start the first data file and the reading thread.

        The port is opened by the reading thread.
        """
        self._open_file()
        self.thread = threading.Thread(target=self._reader, name="serial-reader", daemon=True)
        self.thread.start()

    def stop(self):
        """Stop the recording.

        The reading thread is told to stop (waiting up to 5 s for it), the
        interval collected so far is written, "recording stopped" is noted,
        and the port and the file are closed.
        """
        self.stop_evt.set()
        if self.thread:
            self.thread.join(5)
        self._emit(self.resampler.flush())
        self.comment("recording stopped")
        self._close_port()
        if self.writer:
            self.writer.close()
        log.info("stopped, %d rows", self.rows)

    def request(self, action, *args):
        """Queue an operation to be carried out in the reading thread.

        Args:
            action: ``"rate"`` to change the recording interval and the mode,
                or ``"new_file"`` to continue in a new file.
            *args: For ``"rate"``: the number of Pico lines in one recording
                interval, and the mode. For ``"new_file"``: nothing.
        """
        self.actions.put((action, args))

    def write_serial(self, text):
        """Send a command to the Pico 2 and note it in the data file.

        Args:
            text: The command. White space at its ends is removed and a line
                feed is added. Characters that are not ASCII are sent as
                ``?``.

        Raises:
            CoreError: The port is not open.
        """
        with self.ser_lock:
            if self.ser is None:
                raise CoreError(N_("Pico 2 is not connected"))
            self.ser.write((text.strip() + "\n").encode("ascii", "replace"))
        self.comment(f"command> {text.strip()}")

    # ---- serial ----
    def _open_port(self):
        """Try to open the port.

        When it fails, the error is sent to the windows, but not again while
        the same error repeats. When it succeeds, the time base is reset, the
        first lines are checked for old leftovers (see :meth:`_line`), the
        time for asking for the settings is set, the opening is noted in the
        data file and the windows are told.

        Returns:
            True if the port is open.
        """
        try:
            ser = open_port(self.port)
        except Exception as e:
            reason = {"key": e.key, "args": e.args_} if isinstance(e, CoreError) else str(e)
            err = {"key": N_("Cannot open {port}: {err}"), "args": {"port": self.port, "err": reason}}
            if err != self.error:
                self._set_error(err["key"], **err["args"])
            return False
        with self.ser_lock:
            self.ser = ser
        self.port_open_name = getattr(ser, "port", None) or self.port
        self.connected = True
        self.error = None
        self.tb.reset()
        self.last_data_mono = time.monotonic()
        self._held = None
        self._probing = True
        self._banner = False
        self._show_due = time.monotonic() + SHOW_DELAY_S
        self.comment(f"port opened: {self.port_open_name}")
        self.core.broadcast_msg(N_("[Recording] Opened {port}"), port=self.port_open_name)
        return True

    def _close_port(self):
        """Close the port if it is open. Errors while closing are ignored."""
        with self.ser_lock:
            ser, self.ser = self.ser, None
        self.connected = False
        if ser is not None:
            try:
                ser.close()
            except Exception:
                pass

    def _reader(self):
        """Body of the reading thread.

        It raises its own priority, asks for the PC to be kept awake, and
        then repeats :meth:`_read_once` until it is told to stop. An
        unexpected error is written to the log and sent to the windows, and
        reading goes on after 0.5 s. The request to keep the PC awake is
        taken back when the thread ends.
        """
        set_thread_priority_critical()
        # This thread runs for the whole recording, so the request to prevent sleep and to keep the screen on
        # is made from here.
        keep_system_awake(True)
        self._buf = bytearray()
        self._next_try = 0.0
        try:
            while not self.stop_evt.is_set():
                try:
                    self._read_once()
                except Exception as e:  # do not stop recording, even for an unexpected error
                    log.exception("reader")
                    self._set_error(N_("An error occurred while reading the data ({err}). Recording "
                                       "continues"), err=str(e))
                    self.stop_evt.wait(0.5)
        finally:
            keep_system_awake(False)

    def _read_once(self):
        """Do one round of the reading loop.

        1. Carry out the operations queued with :meth:`request`.
        2. If the port is not open, try to open it, at most once a second.
        3. If the Pico 2 settings have not arrived in time, ask for them.
        4. Read the bytes that are waiting (the read waits up to the read
           timeout of the port when there are none) and handle each complete
           line with :meth:`_line`. All lines of one read get the same PC
           time, taken when the read returned.

        When the read fails (USB unplugged), the interval collected so far is
        written, the loss is noted and sent to the windows, and the port is
        closed, to be opened again in a later round. A line that cannot be
        handled is counted as junk (the first five are written to the log)
        and does not stop the recording. If more than 4096 bytes without a
        line end have gathered, they are thrown away.
        """
        buf = self._buf
        self._do_actions()
        if self.ser is None:
            now = time.monotonic()
            if now < self._next_try:
                self.stop_evt.wait(min(0.2, self._next_try - now))
                return
            self._next_try = now + 1.0
            if not self._open_port():
                return
            buf.clear()
        if self._show_due is not None and time.monotonic() >= self._show_due:
            self._show_due = None
            if not self._banner:
                self._ask_settings()
        try:
            ser = self.ser
            data = ser.read(max(1, ser.in_waiting))
        except Exception as e:
            self._emit(self.resampler.flush())
            self.comment(f"port lost: {e}")
            self._set_error(MSG_USB_LOST, err=str(e))
            self._close_port()
            self.reconnects += 1
            return
        if not data:
            return
        now = time.time()
        buf += data
        while True:
            i = buf.find(b"\n")
            if i < 0:
                break
            line = buf[:i].decode("ascii", "replace")
            del buf[: i + 1]
            try:
                self._line(line, now)
            except Exception:  # do not stop recording because of one line
                self.junk += 1
                self._bad_lines += 1
                if self._bad_lines <= 5:
                    log.exception("line %r", line)
        if len(buf) > 4096:
            buf.clear()

    def _ask_settings(self):
        """Ask the Pico 2 to send its settings (firmware version, thermistor constants, excitation voltage).

        The Pico 2 sends its settings when the PC connects. But this can
        coincide with the PC emptying its receive buffer as it opens the
        port, and then they do not arrive (often when the port is closed and
        opened again at once). ``show`` is sent only when they did not
        arrive. In this way every data file holds, as notes, the firmware
        version and the thermistor constants of that time.
        """
        try:
            with self.ser_lock:
                if self.ser is None:
                    return
                self.ser.write(b"show\r")
            self.comment("command> show (sent by the logger: the settings had not arrived)")
        except Exception as e:
            log.warning("show: %s", e)

    def _do_actions(self):
        """Carry out the operations queued with :meth:`request`.

        - ``"rate"``: the interval collected so far is written, the recording
          interval and the mode are changed, and the change is noted in the
          data file and sent to the windows.
        - ``"new_file"``: the interval collected so far is written,
          "continued in a new file" is noted, a new file is started and the
          old one is closed.

        An error in an operation is written to the log and sent to the
        windows.
        """
        while True:
            try:
                action, args = self.actions.get_nowait()
            except queue.Empty:
                return
            try:
                if action == "rate":
                    n, mode = args
                    self._emit(self.resampler.configure(n, mode))
                    self.n, self.mode = self.resampler.n, self.resampler.mode
                    self.comment(f"interval_s={self.interval_s:g} mode={self.mode}")
                    self.core.broadcast_msg(
                        N_("[Recording] Interval {interval} s, average") if self.mode == "average"
                        else N_("[Recording] Interval {interval} s, decimate"), interval=f"{self.interval_s:g}")
                elif action == "new_file":
                    self._emit(self.resampler.flush())
                    self.comment("continued in a new file")
                    old = self.writer
                    self._open_file()
                    old.close()
            except Exception as e:
                log.exception("action %s", action)
                self._set_error(N_("{err}"), err=str(e))

    def _line(self, line, pc_now):
        """Handle one line from the Pico 2.

        - A data line is counted and passed to :meth:`_data`. Just after the
          port is opened, lines are not used until two with consecutive
          numbers have come, because the first one or two may be old lines
          of the previous connection. A data line also clears a current
          "USB disconnected" error.
        - A line that starts with ``#`` is noted in the data file and sent
          to the windows, except the firmware's line of column names. The
          first line of the settings marks them as arrived.
        - Any other line is counted as junk.

        Args:
            line: The line of text.
            pc_now: PC time at which the line was read, in epoch seconds [s].
        """
        p = parse_pico_line(line)
        if p is None:
            return
        kind, val = p
        if kind == "data":
            self.lines += 1
            self.last_data_mono = time.monotonic()
            if self.error and self.error["key"] == MSG_USB_LOST:
                self.error = None
            if self._probing:
                # Just after the port is opened, the send buffer of the Pico 2 may still hold lines of the
                # previous connection (one or two lines). No line is used until two lines with consecutive
                # numbers have come.
                held, self._held = self._held, (val, pc_now)
                if held is None:
                    return
                if val.index != held[0].index + 1:
                    self.junk += 1   # held is an old leftover: throw it away
                    return
                self._probing = False
                self._held = None
                self._data(*held)
            self._data(val, pc_now)
        elif kind == "msg":
            if val.startswith("# t_s,"):
                return  # the firmware's line of column names
            if "direct logger" in val and "firmware" in val:   # the first line of the settings
                self._banner = True
            self.comment(f"pico {val}", pc_now)
            self.core.broadcast_raw(val, pc_now)
        else:
            self.junk += 1

    def _data(self, val, pc_now):
        """Put a time stamp on one data line and add it to the recording interval.

        Normally the time comes from the :class:`phlog.protocol.TimeBase`.
        For a simulated Pico that does not run in real time, the Pico time
        ``t_s`` plus a fixed offset is used as the time; when the simulated
        Pico restarts, the offset is moved so that the time continues 0.1 s
        after the line before.

        Args:
            val: The data line, a :class:`phlog.protocol.PicoSample`.
            pc_now: PC time at which the line was read, in epoch seconds [s].
        """
        if getattr(self.ser, "virtual_clock", False):  # simulated data that does not run in real time
            if self.virt is None:
                self.virt = [pc_now - val.t, val.t]
            elif val.t <= self.virt[1]:  # a restart: make the time continue from the one before
                self.virt[0] += self.virt[1] + 0.1 - val.t
            self.virt[1] = val.t
            epoch = self.virt[0] + val.t
        else:
            epoch = self.tb.epoch(val.t, pc_now)
        self._emit(self.resampler.push(val, epoch))

    def _emit(self, outs):
        """Make rows from outputs of the resampler, queue them for the data file and pass them to the windows.

        The pH of each row is calculated with the calibration in use at this
        moment.

        Args:
            outs: A list of output tuples of :class:`phlog.protocol.Resampler`;
                it may be empty.
        """
        if not outs:
            return
        rows = []
        for o in outs:
            r = make_row(o, self.start_epoch, self.core.cal)
            rows.append(r)
            self.writer.write(format_row(r))
        self.rows += len(rows)
        self.last_epoch = rows[-1][0]
        self.core.publish_rows(rows)

    def status(self):
        """Return the state of the recording, as it is sent to the windows.

        Returns:
            A dictionary with the items listed below.

            - ``"recording"``: True.
            - ``"port"``: the port asked for.
            - ``"port_open"``: the port actually opened.
            - ``"connected"``: True while the port is open.
            - ``"link"``: True while the port is open and data has come
              within the last :data:`NO_DATA_S` seconds.
            - ``"path"``: path of the current file.
            - ``"rows"``: rows written to the current file.
            - ``"lines"``: data lines received.
            - ``"junk"``: lines thrown away.
            - ``"interval_s"``: recording interval [s].
            - ``"mode"``: ``"average"`` or ``"decimate"``.
            - ``"start_epoch"``: start of the current file, in epoch seconds
              [s].
            - ``"reconnects"``: number of times the port was lost.
            - ``"error"``: the current error, or None.
        """
        now = time.monotonic()
        link = self.connected and self.last_data_mono is not None and now - self.last_data_mono < NO_DATA_S
        return {
            "recording": True, "port": self.port, "port_open": self.port_open_name,
            "connected": self.connected, "link": link, "path": str(self.path),
            "rows": self.rows, "lines": self.lines, "junk": self.junk,
            "interval_s": self.interval_s, "mode": self.mode,
            "start_epoch": self.start_epoch, "reconnects": self.reconnects, "error": self.error,
        }


# ---------------------------------------------------------------- the link to the window

class ClientLink:
    """The link to one window.

    Each window has two threads here: one receives its commands and passes
    them to :meth:`Core.handle`, the other sends it the queued messages. The
    recording never waits for a window: :meth:`send` only puts the message in
    a queue, and when the queue is full the link is closed, so that the
    window connects again.

    Attributes:
        core: The :class:`Core`.
        conn: The connection (``multiprocessing.connection.Connection``).
        q: Queue of the messages to send (at most 50,000); None in it ends
            the sending thread.
        subscribed: True once the window has asked for the rows; only then
            are rows and new files sent to it.
        alive: False once the link has been closed.
    """

    def __init__(self, core, conn):
        """Create the link. The threads start with :meth:`start`.

        Args:
            core: The :class:`Core`.
            conn: The accepted connection to the window.
        """
        self.core = core
        self.conn = conn
        self.q = queue.Queue(maxsize=50_000)
        self.subscribed = False
        self.alive = True

    def start(self):
        """Start the receiving thread and the sending thread."""
        threading.Thread(target=self._recv_loop, name="client-recv", daemon=True).start()
        threading.Thread(target=self._send_loop, name="client-send", daemon=True).start()

    def send(self, msg):
        """Queue a message for the window, without waiting.

        When the queue is full, the window is not taking its messages: the
        link is closed, and the window connects again.

        Args:
            msg: The message, a dictionary with a ``"type"`` item.
        """
        if not self.alive:
            return
        try:
            self.q.put_nowait(msg)
        except queue.Full:  # the window is not taking its messages: cut the link, so that it connects again
            log.warning("client queue full, dropped")
            self.close()

    def close(self):
        """Close the link and remove it from the :class:`Core`. Calling it again does nothing."""
        if self.alive:
            self.alive = False
            try:
                self.q.put_nowait(None)
            except queue.Full:
                pass
            try:
                self.conn.close()
            except OSError:
                pass
            self.core.client_gone(self)

    def _recv_loop(self):
        """Body of the receiving thread.

        It receives the commands of the window and passes each to
        :meth:`Core.handle`, until the connection ends. An error raised by a
        command is sent back to the window as
        ``{"type": "error", "key": English text, "args": {...}}``.
        """
        while self.alive:
            try:
                msg = self.conn.recv()
            except (EOFError, OSError, ValueError):
                break
            except Exception:
                log.exception("recv")
                break
            try:
                self.core.handle(self, msg)
            except CoreError as e:
                self.send({"type": "error", "key": e.key, "args": e.args_})
            except Exception as e:
                log.exception("handle %r", msg)
                self.send({"type": "error", "key": N_("{err}"), "args": {"err": str(e)}})
        self.close()

    def _send_loop(self):
        """Body of the sending thread.

        It sends the queued messages until the link is closed or sending
        fails. ``"rows"`` messages that wait one after another are sent as
        one message; no more are added once it holds 20,000 rows.
        """
        while self.alive:
            item = self.q.get()
            if item is None:
                break
            pending = None
            if item.get("type") == "rows":
                rows = list(item["rows"])
                while len(rows) < 20_000:
                    try:
                        nxt = self.q.get_nowait()
                    except queue.Empty:
                        break
                    if nxt is not None and nxt.get("type") == "rows":
                        rows.extend(nxt["rows"])
                    else:
                        pending = nxt
                        break
                item = {"type": "rows", "rows": rows}
            try:
                self.conn.send(item)
                if pending is not None:
                    self.conn.send(pending)
            except (OSError, ValueError, EOFError):
                break
            except Exception:  # for example content that cannot be sent: cut the link, so the window connects again
                log.exception("send")
                break
        self.close()


class Core:
    """The recording process: the windows, the recording and the calibration.

    It listens on :data:`phlog.config.IPC_ADDRESS` for windows, carries out
    their commands (:meth:`handle`), runs at most one :class:`Recording`,
    and keeps the calibration in use and the calibration history
    (``calibration.json``).

    Messages are dictionaries. The messages sent to a window have a
    ``"type"``:

    - ``"hello"``: the reply to ``hello``, with ``"status"``, ``"msgs"``
      (the recent messages) and ``"cal"`` (see :meth:`cal_payload`).
    - ``"status"``: the state (see :meth:`status`), sent every second and
      when a recording starts or stops.
    - ``"file"``: a new data file was started; ``"path"`` is its path.
    - ``"rows"``: new rows in ``"rows"``, each a tuple in the order of
      :data:`phlog.protocol.FIELDS`.
    - ``"msg"``: a message for the log of the window, with its time
      ``"epoch"``. It has either ``"key"`` and ``"args"`` (English text and
      the values in it, translated by the window) or ``"text"`` (not
      translated).
    - ``"ports"``: the reply to ``ports``, with the list ``"ports"``.
    - ``"cal"``: the calibration in use and the history, after a change.
    - ``"error"``: a command failed; ``"key"`` and ``"args"`` as for
      ``"msg"``.

    Attributes:
        lock: Lock for :attr:`ring`, :attr:`msgs` and :attr:`clients`.
        ctl: Lock for starting and stopping a recording.
        clients: The set of :class:`ClientLink` of the connected windows.
        ring: The last :data:`RING_MAX` rows of the current file, handed to
            a window that connects again.
        msgs: The last :data:`MSG_MAX` messages, handed to a window when it
            connects.
        rec: The :class:`Recording` in progress, or None.
        last_rec: The state of the last recording that ended, as a
            dictionary (empty when there has been none).
        stop_evt: Event that ends :meth:`run`.
        last_client_mono: ``time.monotonic()`` when a window last connected
            or went away.
        listener: The ``multiprocessing.connection.Listener``, or None
            before :meth:`run`.
        cal_store: The calibration store, ``{"active": ..., "history": [...]}``.
        cal: The calibration in use.
    """

    def __init__(self):
        """Create the process object and load the calibration store.

        The calibration in use is the one saved as active, or the theoretical
        one when none is saved.
        """
        self.lock = threading.RLock()       # ring, msgs, clients
        self.ctl = threading.Lock()         # starting and stopping a recording
        self.clients = set()
        self.ring = collections.deque(maxlen=RING_MAX)
        self.msgs = collections.deque(maxlen=MSG_MAX)
        self.rec = None
        self.last_rec = {}
        self.stop_evt = threading.Event()
        self.last_client_mono = time.monotonic()
        self.listener = None
        self.cal_store = calib.load_store(CAL_PATH)
        self.cal = calib.active_cal(self.cal_store)

    # ---- notices from the recording ----
    def file_started(self, path):
        """Take note that the recording has started a new data file.

        The rows kept for reconnecting windows are cleared, and the windows
        that asked for rows are told the new path.

        Args:
            path: Path of the new file, as a string.
        """
        with self.lock:
            self.ring.clear()
            for c in list(self.clients):
                if c.subscribed:
                    c.send({"type": "file", "path": path})

    def publish_rows(self, rows):
        """Keep new rows and send them to the windows that asked for rows.

        Args:
            rows: A list of rows, each a tuple in the order of
                :data:`phlog.protocol.FIELDS`.
        """
        with self.lock:
            self.ring.extend(rows)
            for c in list(self.clients):
                if c.subscribed:
                    c.send({"type": "rows", "rows": rows})

    def broadcast_msg(self, key, epoch=None, **args):
        """Send every window a message that the window translates.

        Args:
            key: The English text, which may contain ``str.format`` fields.
            epoch: Time of the message in epoch seconds [s]. None means now.
            **args: The values for the fields. A value may itself be a
                message of the form ``{"key": ..., "args": {...}}``.
        """
        self._broadcast({"type": "msg", "key": key, "args": args, "epoch": time.time() if epoch is None else epoch})

    def broadcast_raw(self, text, epoch=None):
        """Send every window a text that is not translated, such as a reply of the Pico 2.

        Args:
            text: The text.
            epoch: Time of the message in epoch seconds [s]. None means now.
        """
        self._broadcast({"type": "msg", "text": text, "epoch": time.time() if epoch is None else epoch})

    def _broadcast(self, m):
        """Keep a message among the recent messages and send it to every window."""
        with self.lock:
            self.msgs.append(m)
            for c in list(self.clients):
                c.send(m)

    def client_gone(self, c):
        """Forget a window whose link has been closed.

        Args:
            c: The :class:`ClientLink` of the window.
        """
        with self.lock:
            self.clients.discard(c)
            self.last_client_mono = time.monotonic()

    # ---- state ----
    def status(self):
        """Return the state of the recording process.

        Returns:
            A dictionary. While recording it is :meth:`Recording.status`;
            otherwise it is the state of the last recording with
            ``"recording"``, ``"connected"`` and ``"link"`` False (only those
            three when there has been no recording). ``"core_pid"`` (the ID
            of this process) and ``"version"`` are always added.
        """
        rec = self.rec
        s = rec.status() if rec else dict(self.last_rec, recording=False, connected=False, link=False)
        s["core_pid"] = os.getpid()
        s["version"] = __version__
        return s

    def broadcast_status(self):
        """Send the state to every window."""
        st = {"type": "status", **self.status()}
        with self.lock:
            for c in list(self.clients):
                c.send(st)

    # ---- commands from the window ----
    def handle(self, c, msg):
        """Carry out one command of a window.

        The command is the ``"cmd"`` item of ``msg``:

        - ``hello``: reply with the state, the recent messages and the
          calibration.
        - ``ping``: nothing.
        - ``subscribe`` (``path``, ``since``): send the rows from now on. The
          window names the file it has read and the ``elapsed_s`` up to which
          it has read. If that is the current file, the kept rows after
          ``since`` are sent first; otherwise, while recording, the path of
          the current file and all kept rows are sent first.
        - ``ports``: reply with the list of ports.
        - ``start`` (``port``, ``folder``, ``interval_s``, ``mode``): start
          recording.
        - ``stop``: stop recording.
        - ``rate`` (``interval_s``, ``mode``): change the recording interval
          and the mode of the recording in progress.
        - ``new_file``: continue the recording in a new file.
        - ``pico`` (``text``): send a command to the Pico 2.
        - ``set_cal`` (``cal``): use a new calibration and add it to the
          history.
        - ``use_cal`` (``id``, ``t_fallback``): use a calibration of the
          history again; the ID ``theory`` goes back to no calibration.
        - ``cal_option`` (``t_fallback``): change the temperature that is
          used when there is no temperature.
        - ``cal_flag`` (``id``, ``exclude``): leave a calibration of the
          history out of the judgement of the buffers, or use it again (for
          a calibration that was wrong).
        - ``shutdown`` (``only_if_idle``): stop recording and end the
          process. With ``only_if_idle`` nothing is done while recording.

        Args:
            c: The :class:`ClientLink` of the window.
            msg: The command, a dictionary.

        Raises:
            CoreError: The command is unknown; ``start`` while already
                recording; ``pico`` while not recording or while the port is
                not open; a calibration that is not in the history; or
                calibration values that are invalid.
        """
        cmd = msg.get("cmd")
        if cmd == "hello":
            with self.lock:
                c.send({"type": "hello", "status": self.status(), "msgs": list(self.msgs),
                        "cal": self.cal_payload()})
        elif cmd == "ping":
            pass
        elif cmd == "subscribe":
            path = msg.get("path")
            since = float(msg.get("since", -1e300))
            with self.lock:
                cur = str(self.rec.path) if self.rec else None
                if cur and path == cur:
                    rows = [r for r in self.ring if r[F["elapsed_s"]] > since + 1e-6]
                else:
                    if cur:
                        c.send({"type": "file", "path": cur})
                    rows = list(self.ring) if cur else []
                if rows:
                    c.send({"type": "rows", "rows": rows})
                c.subscribed = True
        elif cmd == "ports":
            c.send({"type": "ports", "ports": list_ports()})
        elif cmd == "start":
            with self.ctl:
                if self.rec:
                    raise CoreError(N_("Already recording"))
                rec = Recording(self, msg.get("port"), msg.get("folder"),
                                float(msg.get("interval_s", 0.1)), msg.get("mode", "average"))
                rec.start()
                self.rec = rec
            self.broadcast_msg(N_("[Recording] Started {path}"), path=str(rec.path))
            self.broadcast_status()
        elif cmd == "stop":
            self._stop_recording()
        elif cmd == "rate":
            rec = self.rec
            if rec:
                rec.request("rate", interval_to_n(msg.get("interval_s", 0.1)), msg.get("mode", "average"))
        elif cmd == "new_file":
            rec = self.rec
            if rec:
                rec.request("new_file")
        elif cmd == "pico":
            rec = self.rec
            if not rec:
                raise CoreError(N_("Not recording, so Pico 2 is not connected"))
            rec.write_serial(str(msg.get("text", "")))
        elif cmd == "set_cal":
            self._set_cal(msg["cal"], new=True)
        elif cmd == "use_cal":
            cid = msg.get("id")
            if cid == "theory":
                cal = dict(calib.THEORY, t_fallback=float(msg.get("t_fallback", self.cal.get("t_fallback", 25.0))))
                self._set_cal(cal, new=False)
            else:
                found = [h for h in self.cal_store["history"] if h.get("id") == cid]
                if not found:
                    raise CoreError(N_("That calibration is not in the history"))
                # for the temperature used when there is no temperature, take the setting the window has now
                t_fb = float(msg.get("t_fallback", found[-1].get("t_fallback", 25.0)))
                self._set_cal(dict(found[-1], t_fallback=t_fb), new=False)
        elif cmd == "cal_option":
            cal = dict(self.cal, t_fallback=float(msg.get("t_fallback", 25.0)))
            self._set_cal(cal, new=False, quiet=True)
        elif cmd == "cal_flag":
            # use a calibration of the history for the judgement of the buffers, or do not (for a wrong entry)
            cid = msg.get("id")
            found = [h for h in self.cal_store["history"] if h.get("id") == cid]
            if not found:
                raise CoreError(N_("That calibration is not in the history"))
            for h in found:
                if msg.get("exclude"):
                    h["exclude_check"] = True
                else:
                    h.pop("exclude_check", None)
            self._save_and_send_cal()
        elif cmd == "shutdown":
            if msg.get("only_if_idle") and self.rec:
                return
            self._stop_recording()
            self.stop_evt.set()
        else:
            raise CoreError(N_("Unknown command: {cmd}"), cmd=str(cmd))

    def _stop_recording(self):
        """Stop the recording in progress, if there is one, and tell the windows.

        The state of the recording is kept as the state of the last
        recording.
        """
        with self.ctl:
            rec, self.rec = self.rec, None
            if rec:
                self.last_rec = rec.status()
                rec.stop()
                self.last_rec = rec.status()
                self.last_rec["recording"] = False
        if rec:
            self.broadcast_msg(N_("[Recording] Stopped {path} ({rows} rows)"), path=str(rec.path), rows=rec.rows)
            self.broadcast_status()

    # ---- calibration ----
    def cal_payload(self):
        """Return the calibration data that is sent to the windows.

        Returns:
            A dictionary with ``"active"``, the calibration in use, and
            ``"history"``, the list of the calibrations of the history.
        """
        return {"active": self.cal, "history": self.cal_store["history"]}

    def _save_and_send_cal(self):
        """Save the calibration store to ``calibration.json`` and send it to every window.

        When saving fails, that is written to the log and sent to the
        windows; the calibration is sent all the same.
        """
        try:
            calib.save_store(CAL_PATH, self.cal_store)
        except OSError as e:
            log.error("save calibration: %s", e)
            self.broadcast_msg(N_("[Calibration] Cannot save the calibration: {err}"), err=str(e))
        with self.lock:
            for c in list(self.clients):
                c.send({"type": "cal", **self.cal_payload()})

    def _set_cal(self, cal, new, quiet=False):
        """Change the calibration in use. It is used for the pH from the next row on.

        The store is saved and sent to the windows. While recording, the
        change is noted in the data file, with a time just after the last
        row. Unless ``quiet``, a message about the change is sent to the
        windows.

        Args:
            cal: The calibration, a dictionary with ``e0`` (voltage at pH 7
                and 25 °C [mV]) and ``k25`` (slope at 25 °C [mV/pH]), and
                optionally ``e0_t`` (temperature coefficient of the voltage
                at pH 7 [mV/K], default 0), ``k_t`` (temperature coefficient
                of the slope [mV/pH/K], default ``k25 / 298.15``),
                ``t_fallback`` (temperature used when there is no
                temperature [°C], default 25) and ``mode`` (default
                ``"standard"``).
            new: True to add the calibration to the history; its ``time``
                and ``id`` are set when they are missing. False for a
                calibration that is used again: the time of this is put in
                its ``applied``.
            quiet: True for a change of an option only. No message is sent,
                the note in the data file gives only ``t_fallback``, and the
                ``applied`` time of the history is left as it is.

        Raises:
            CoreError: A value is not finite, the slope ``k25`` is not
                between 20 and 90 mV/pH, or ``k_t`` is not between 0 and 1.
        """
        e0, k25 = float(cal["e0"]), float(cal["k25"])
        e0_t = float(cal.get("e0_t", 0.0) or 0.0)
        k_t = float(cal["k_t"]) if cal.get("k_t") is not None else k25 / 298.15
        if not (math.isfinite(e0) and math.isfinite(k25) and 20.0 < k25 < 90.0 and math.isfinite(e0_t)
                and math.isfinite(k_t) and 0.0 < k_t < 1.0):
            raise CoreError(N_("Calibration values are invalid and were not used (slope {k25} "
                               "mV/pH)"), k25=f"{k25:.2f}")
        cal = dict(cal, e0=e0, k25=k25, e0_t=e0_t, k_t=k_t, t_fallback=float(cal.get("t_fallback", 25.0)),
                   mode=cal.get("mode", "standard"))
        now = time.time()
        if new:
            cal.setdefault("time", now)
            cal.setdefault("id", calib.new_cal_id(cal["time"]))
            self.cal_store["history"].append(cal)
        else:
            cal["applied"] = now
            if not quiet:  # leave the "time it was used again" in the history too
                for h in self.cal_store["history"]:
                    if h.get("id") == cal.get("id"):
                        h["applied"] = now
        self.cal_store["active"] = cal
        self.cal = cal
        rec = self.rec
        if rec:
            # on the time axis of the data, just after the last row (the viewer starts the judgement again there)
            at = rec.last_epoch + 1e-3 if rec.last_epoch is not None else None
            rec.comment(calib.describe(cal) if not quiet else
                        f"calibration-option t_fallback={cal['t_fallback']:g}", at)
        self._save_and_send_cal()
        if quiet:
            return
        if cal.get("id") == "theory":
            self.broadcast_msg(N_("[Calibration] Back to theory (no calibration)"))
        else:
            self.broadcast_msg(N_("[Calibration] Using calibration: slope {pct} %, {e0} mV at pH 7 ({n} points, "
                                  "{when})"),
                               pct=f"{k25 / calib.K25_THEORY * 100:.1f}", e0=f"{e0:+.2f}",
                               n=len(cal.get("points", [])), when=time.strftime("%Y-%m-%d %H:%M", time.localtime(cal["time"])))

    # ---- main part ----
    def _accept_loop(self):
        """Body of the accepting thread: accept the windows that connect, until the process ends.

        Each window gets a :class:`ClientLink`, whose threads are started.
        """
        while not self.stop_evt.is_set():
            try:
                conn = self.listener.accept()
            except Exception as e:
                if self.stop_evt.is_set():
                    break
                log.warning("accept: %s", e)
                time.sleep(0.1)
                continue
            c = ClientLink(self, conn)
            with self.lock:
                self.clients.add(c)
                self.last_client_mono = time.monotonic()
            c.start()

    def run(self):
        """Run the recording process until it is told to end or has nothing to do.

        The priority of the process is raised and the listener is opened.
        Then, every second, the state is sent to the windows. The process
        ends on the ``shutdown`` command, or when it is not recording, no
        window is connected, and more than :data:`IDLE_EXIT_S` seconds have
        passed since a window last connected or went away. A recording in
        progress is stopped before the process ends.

        Returns:
            The exit code, which is 0 after a normal end, or 3 when the listener
            could not be opened (probably another recording process is
            running).
        """
        set_process_priority_high()
        try:
            self.listener = Listener(IPC_ADDRESS, authkey=IPC_AUTHKEY)
        except OSError as e:
            log.info("another core is running? %s", e)
            return 3
        log.info("core %s started, pid %d", __version__, os.getpid())
        threading.Thread(target=self._accept_loop, name="accept", daemon=True).start()
        while not self.stop_evt.wait(1.0):
            self.broadcast_status()
            with self.lock:
                idle = not self.clients and self.rec is None
                since = time.monotonic() - self.last_client_mono
            if idle and since > IDLE_EXIT_S:
                log.info("idle, exit")
                break
        self._stop_recording()
        try:
            self.listener.close()
        except OSError:
            pass
        log.info("core exit")
        return 0


def setup_logging():
    """Send the log of the recording process to ``core.log`` in the log folder.

    The file is replaced by a new one when it reaches 1,000,000 bytes, and
    three old files are kept.
    """
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(LOG_DIR / "core.log", maxBytes=1_000_000,
                                             backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(threadName)s %(message)s"))
    root = logging.getLogger()
    root.addHandler(h)
    root.setLevel(logging.INFO)


def main():
    """Run the recording process and exit with its exit code.

    The exit code is that of :meth:`Core.run`, or 1 when the process stopped
    on an unexpected error (which is written to the log).
    """
    setup_logging()
    try:
        code = Core().run()
    except Exception:
        log.exception("core crashed")
        code = 1
    logging.shutdown()
    sys.exit(code)


if __name__ == "__main__":
    main()
