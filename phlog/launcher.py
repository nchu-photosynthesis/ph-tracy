# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Launcher: starts the recording process if needed and opens the window.

The launcher is what the start scripts run. It starts the recording process
(:mod:`phlog.core`) when none is running, opens the window (:mod:`phlog.gui`)
and opens it again if it exits abnormally. The recording process is started
detached, so it keeps recording after the window and the launcher have gone.

Usage::

    python -m phlog.launcher              # recording window
    python -m phlog.launcher --view FILE  # viewer (does not start the recording process)

On Windows the start scripts use ``pythonw`` so that no console window opens.
"""

import logging
import logging.handlers
import subprocess
import sys
import time
from multiprocessing.connection import Client
from pathlib import Path

from .config import APP_DIR, IPC_ADDRESS, IPC_AUTHKEY, LOG_DIR

log = logging.getLogger("phlog.launcher")

#: Seconds to wait for a newly started recording process to accept connections.
CORE_START_TIMEOUT_S = 15

#: The window is reopened at most this many times within :data:`RESTART_WINDOW_S`.
MAX_RESTARTS = 5

#: Period over which abnormal exits of the window are counted [s].
RESTART_WINDOW_S = 600


def _pythonw():
    """Return the Python interpreter used to start the other processes.

    On Windows this is ``pythonw.exe`` next to the running interpreter (no
    console window) when it exists. Elsewhere it is the running interpreter.

    Returns:
        The path of the interpreter as a string.
    """
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.exists() else exe)


def core_alive():
    """Check whether a recording process is running.

    Returns:
        True if a recording process accepts a connection on
        :data:`phlog.config.IPC_ADDRESS`.
    """
    try:
        c = Client(IPC_ADDRESS, authkey=IPC_AUTHKEY)
    except Exception:
        return False
    try:
        c.send({"cmd": "ping"})
    except Exception:
        pass
    finally:
        c.close()
    return True


def start_core(wait=True):
    """Start the recording process so that it outlives the window and the launcher.

    On Windows the process is detached from the console and, where allowed,
    from the job object of the launcher. On Linux and macOS it is started in a
    new session, so closing the terminal does not stop it.

    Args:
        wait: Wait until the recording process accepts connections.

    Returns:
        True if the process was started and, with ``wait``, answered within
        :data:`CORE_START_TIMEOUT_S`. False if it did not answer in time.
    """
    cmd = [_pythonw(), "-m", "phlog.core"]
    std = dict(cwd=str(APP_DIR), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
               close_fds=True)
    if sys.platform == "win32":
        base = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        # CREATE_BREAKAWAY_FROM_JOB is refused in some job objects; try again without it.
        for extra in (subprocess.CREATE_BREAKAWAY_FROM_JOB, 0):
            try:
                subprocess.Popen(cmd, creationflags=base | extra, **std)
                break
            except OSError as e:
                log.warning("start core (flags %x): %s", base | extra, e)
    else:
        try:
            subprocess.Popen(cmd, start_new_session=True, **std)
        except OSError as e:
            log.warning("start core: %s", e)
    if wait:
        end = time.monotonic() + CORE_START_TIMEOUT_S
        while time.monotonic() < end:
            if core_alive():
                return True
            time.sleep(0.3)
        return False
    return True


def main():
    """Run the launcher.

    Reads the command line from ``sys.argv`` and passes it on to the window.
    With ``--view`` the window is a viewer: no recording process is started and
    the viewer is not reopened when it exits. Otherwise the recording process
    is started if none is running, and the window is reopened after an abnormal
    exit, up to :data:`MAX_RESTARTS` times in :data:`RESTART_WINDOW_S` seconds.
    Recording continues whatever happens to the window.
    """
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(LOG_DIR / "launcher.log", maxBytes=200_000, backupCount=2, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.getLogger().addHandler(h)
    logging.getLogger().setLevel(logging.INFO)

    args = sys.argv[1:]
    view = "--view" in args
    if not view and not core_alive():
        log.info("starting core")
        if not start_core():
            log.error("core did not start")
    restarts = []
    extra = []
    while True:
        rc = subprocess.call([_pythonw(), "-m", "phlog.gui"] + args + extra, cwd=str(APP_DIR))
        if rc == 0 or view:
            break
        now = time.time()
        restarts = [t for t in restarts if now - t < RESTART_WINDOW_S] + [now]
        log.warning("gui exited with %s, restart %d", rc, len(restarts))
        if len(restarts) > MAX_RESTARTS:
            log.error("gui keeps crashing, giving up (recording continues)")
            break
        extra = ["--restarted"]
        time.sleep(1.0)


if __name__ == "__main__":
    main()
