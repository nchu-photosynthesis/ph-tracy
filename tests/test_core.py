# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Tests of the recording process (``phlog.core``).

The recording process is run with the simulated Pico (at 20 times the normal
speed) to check that no rows are lost when the window crashes and connects
again. Other tests cover rows left over from an earlier connection, an error in
one line, and asking the Pico 2 for its settings.
"""

import os
import sys
import tempfile
import threading
import time
from multiprocessing.connection import Client
from pathlib import Path

_TMP = tempfile.mkdtemp()
os.environ["PHLOG_IPC_PORT"] = "47699"
os.environ["PHLOG_SIM_SPEED"] = "20"
os.environ["PHLOG_CAL_PATH"] = os.path.join(_TMP, "calibration.json")
os.environ["PHLOG_SETTINGS"] = os.path.join(_TMP, "settings.json")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402

from phlog import core as core_mod  # noqa: E402
from phlog.config import IPC_ADDRESS, IPC_AUTHKEY  # noqa: E402
from phlog.protocol import F, read_data_file  # noqa: E402


def connect():
    """Connect to the recording process, trying again for up to about 5 s."""
    for _ in range(50):
        try:
            return Client(IPC_ADDRESS, authkey=IPC_AUTHKEY)
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("core not reachable")


def pump(c, seconds, sink, until=None):
    """Receive messages from ``c`` into ``sink`` for ``seconds``; stop at and return the first ``until`` accepts."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if c.poll(0.05):
            m = c.recv()
            sink.append(m)
            if until and until(m):
                return m
    return None


def rows_of(msgs):
    """Return all the data rows carried by the ``rows`` messages in ``msgs``."""
    out = []
    for m in msgs:
        if m["type"] == "rows":
            out.extend(m["rows"])
    return out


def test_core_end_to_end():
    """Record from the simulated Pico: start, change the interval, calibrate, reconnect, start a new file, stop.

    No rows may be lost or repeated while the window is disconnected.
    """
    folder = Path(_TMP) / "data"
    core = core_mod.Core()
    th = threading.Thread(target=core.run, daemon=True)
    th.start()

    c = connect()
    got = []
    c.send({"cmd": "hello"})
    hello = pump(c, 2, got, lambda m: m["type"] == "hello")
    assert hello and hello["status"]["recording"] is False
    c.send({"cmd": "ports"})
    ports = pump(c, 2, got, lambda m: m["type"] == "ports")
    assert any(p["device"] == "SIM" for p in ports["ports"])

    c.send({"cmd": "subscribe", "path": None, "since": -1})
    c.send({"cmd": "start", "port": "SIM", "folder": str(folder), "interval_s": 0.1, "mode": "average"})
    got = []
    pump(c, 2.0, got)
    f_ev = [m for m in got if m["type"] == "file"]
    assert len(f_ev) == 1
    path1 = f_ev[0]["path"]
    r = rows_of(got)
    assert len(r) > 200, len(r)  # 2 s at 20 times the speed -> about 400 rows
    assert any(m["type"] == "msg" and "firmware" in m.get("text", "") for m in got)
    if sys.platform == "win32":
        # While recording, the requests that keep the PC from sleeping and the screen from turning off
        # are in effect (the reading thread of the recording makes them)
        import ctypes
        v = ctypes.c_ulong(0)
        ctypes.WinDLL("powrprof").CallNtPowerInformation(16, None, 0, ctypes.byref(v), 4)
        assert v.value & 3 == 3, v.value
    r0 = r[-1]
    e, t = r0[F["E_mV"]], r0[F["T_C"]]
    assert abs(r0[F["pH_TC"]] - (7 - e / (59.16 * (t + 273.15) / 298.15))) < 1e-6  # theory before calibration

    # Change to averages over 1 s
    c.send({"cmd": "rate", "interval_s": 1.0, "mode": "average"})
    c.send({"cmd": "pico", "text": "show"})
    got = []
    pump(c, 2.0, got)
    r = rows_of(got)
    assert r and r[-1][F["n_avg"]] == 10 and abs(r[-1][F["pico_t_s"]] % 1.0) < 1e-6
    assert any(m["type"] == "msg" and "thermistor" in m.get("text", "") for m in got)

    # Send a calibration -> it goes into the history and is used from the next row
    c.send({"cmd": "set_cal", "cal": {"e0": 4.0, "k25": 59.16 * 0.975, "points": [], "t_fallback": 25.0}})
    got = []
    cal_msg = pump(c, 2.0, got, lambda m: m["type"] == "cal")
    assert cal_msg and len(cal_msg["history"]) == 1 and abs(cal_msg["active"]["e0"] - 4.0) < 1e-12
    pump(c, 1.5, got)
    rr = rows_of(got)[-1]
    e, t = rr[F["E_mV"]], rr[F["T_C"]]
    assert abs(rr[F["pH_TC"]] - (7 - (e - 4.0) / (59.16 * 0.975 * (t + 273.15) / 298.15))) < 2e-4
    assert abs(rr[F["pH_noTC"]] - (7 - (e - 4.0) / (59.16 * 0.975))) < 2e-4
    import json
    with open(os.environ["PHLOG_CAL_PATH"], encoding="utf-8") as f:
        assert len(json.load(f)["history"]) == 1

    # The window has crashed (disconnected). Recording goes on in the meantime
    last_seen = r[-1][F["elapsed_s"]]
    c.close()
    time.sleep(1.5)

    c = connect()
    got = []
    c.send({"cmd": "hello"})
    hello = pump(c, 2, got, lambda m: m["type"] == "hello")
    st = hello["status"]
    assert st["recording"] and st["path"] == path1
    hist = read_data_file(st["path"])["data"]
    assert hist["elapsed_s"][-1] > last_seen + 1.0  # the rows from the disconnected time are in the file too
    c.send({"cmd": "subscribe", "path": st["path"], "since": float(hist["elapsed_s"][-1])})
    got = []
    pump(c, 1.5, got)
    live = np.array([x[F["elapsed_s"]] for x in rows_of(got)])
    allt = np.concatenate((hist["elapsed_s"], live))
    assert np.all(np.diff(allt) > 0), "duplicated or out of order"
    d = np.diff(allt)
    # Nothing is missing (in the speeded-up simulation the time is the t_s of the Pico; the interval is 1 s)
    assert d.max() < 1.5, d.max()

    # A new file
    c.send({"cmd": "new_file"})
    got = []
    pump(c, 1.0, got)
    f_ev = [m for m in got if m["type"] == "file"]
    assert len(f_ev) == 1 and f_ev[0]["path"] != path1

    c.send({"cmd": "stop"})
    got = []
    pump(c, 1.5, got, lambda m: m["type"] == "status" and not m["recording"])
    res1 = read_data_file(path1)
    res2 = read_data_file(f_ev[0]["path"])
    n1, n2 = len(res1["data"]["pH_TC"]), len(res2["data"]["pH_TC"])
    assert n1 > 300 and n2 >= 1, (n1, n2)
    assert any("interval_s=1" in t for _, t in res1["comments"])
    assert any("pico # 9618S" in t for _, t in res1["comments"])
    assert any("pico # 9618S" in t for _, t in res2["comments"])   # the new file has the Pico 2 settings too
    assert any(t.startswith("calibration id=") for _, t in res1["comments"])
    assert res1["format"] == "phlog"

    c.send({"cmd": "shutdown"})
    th.join(5)
    assert not th.is_alive()
    print(f"  file1 {n1} rows, file2 {n2} rows")


def test_stale_rows_after_port_open_are_dropped():
    """Rows left over from the previous connection, which arrive just after the port is opened, are not recorded.

    Their times do not continue from one row to the next.
    """
    class Sink:
        """Stands in for the file writer: keeps the texts written to it."""

        def __init__(self):
            self.rows = []

        def write(self, text):
            self.rows.append(text)

    core = core_mod.Core()
    rec = core_mod.Recording(core, "SIM", Path(_TMP) / "probe", 0.1, "average")
    rec.writer = Sink()
    rec.start_epoch = time.time()
    rec._probing = True
    for line in ("4.3,9.9990,25.000,86,86,0,44000.0",      # a line received from its middle (part of the time is lost)
                 "55.3,1.0000,25.000,86,86,0,44000.0",     # left over from the previous connection
                 "120.1,2.0000,25.000,86,86,0,44000.0",
                 "120.2,2.0000,25.000,86,86,0,44000.0",
                 "120.3,2.0000,25.000,86,86,0,44000.0"):
        rec._line(line, time.time())
    data = [r for r in rec.writer.rows if not r.startswith("#")]
    assert len(data) == 3 and rec.junk == 2, (len(data), rec.junk)
    assert [r.split(",")[2] for r in data] == ["120.1", "120.2", "120.3"]
    assert all(r.split(",")[5] == "2.0000" for r in data)


def test_reader_survives_a_bad_line():
    """An unexpected error while one line is processed does not stop the reading thread."""
    core = core_mod.Core()
    rec = core_mod.Recording(core, "SIM", Path(_TMP) / "guard", 0.1, "average")
    calls = []

    class Port:
        """Stands in for the serial port: gives two lines, then nothing."""

        in_waiting = 0

        def read(self, n):
            return b"1.0,1,25,86,86,0,1\n2.0,1,25,86,86,0,1\n" if not calls else b""

        def close(self):
            pass

    def boom(line, now):
        calls.append(line)
        if len(calls) == 1:
            raise RuntimeError("unexpected")

    rec.ser = Port()
    rec._line = boom
    rec._buf = bytearray()
    rec._next_try = 0.0
    rec._read_once()
    assert len(calls) == 2 and rec.junk == 1      # an error in the first line; the second was processed


def test_settings_are_asked_for_when_the_banner_did_not_arrive():
    """If the Pico 2 settings do not arrive when the port is opened, the logger sends ``show``.

    When they have arrived, it does not send it.
    """
    class Port:
        """Stands in for the serial port: with or without the settings banner; answers ``show`` with the banner."""

        port = "COMx"
        in_waiting = 0

        def __init__(self, banner):
            self.sent = []
            self.out = [b"# 9618S direct logger  firmware 1.00 (x)\n# thermistor: R6 = 1 ohm\n"] if banner else []
            self.out.append(b"1.0,1,25,86,86,0,1\n1.1,1,25,86,86,0,1\n")

        def read(self, n):
            return self.out.pop(0) if self.out else b""

        def write(self, data):
            self.sent.append(bytes(data))
            if data.strip() == b"show":
                self.out.append(b"# 9618S direct logger  firmware 1.00 (x)\n")

        def close(self):
            pass

    class Sink:
        """Stands in for the file writer: keeps the texts written to it."""

        def __init__(self):
            self.rows = []

        def write(self, text):
            self.rows.append(text)

        def close(self):
            pass

    old_open, old_delay = core_mod.open_port, core_mod.SHOW_DELAY_S
    core_mod.SHOW_DELAY_S = 0.05
    try:
        for banner in (False, True):
            port = Port(banner)
            core_mod.open_port = lambda name, p=port: p
            core = core_mod.Core()
            rec = core_mod.Recording(core, "COMx", Path(_TMP) / "show", 0.1, "average")
            rec.writer = Sink()
            rec.start_epoch = time.time()
            rec._buf = bytearray()
            rec._next_try = 0.0
            end = time.monotonic() + 0.4
            while time.monotonic() < end:
                rec._read_once()
                time.sleep(0.01)
            assert port.sent == ([] if banner else [b"show\r"]), (banner, port.sent)
            notes = [r for r in rec.writer.rows if r.startswith("#")]
            assert sum("pico # 9618S direct logger" in r for r in notes) == 1      # the file gets the settings once
            assert any("command> show (sent by the logger" in r for r in notes) == (not banner)
            # When a new file is started during recording, the settings are asked for again, so that
            # the new file has them too
            port.sent.clear()
            rec._open_file = lambda r=rec: (setattr(r, "_banner", False), setattr(r, "_show_due", time.monotonic()))
            rec._open_file()
            rec._read_once()
            assert port.sent == [b"show\r"], port.sent
    finally:
        core_mod.open_port, core_mod.SHOW_DELAY_S = old_open, old_delay


if __name__ == "__main__":
    core_mod.setup_logging()
    test_settings_are_asked_for_when_the_banner_did_not_arrive()
    print("ok test_settings_are_asked_for_when_the_banner_did_not_arrive")
    test_stale_rows_after_port_open_are_dropped()
    print("ok test_stale_rows_after_port_open_are_dropped")
    test_reader_survives_a_bad_line()
    print("ok test_reader_survives_a_bad_line")
    test_core_end_to_end()
    print("ok test_core_end_to_end")
