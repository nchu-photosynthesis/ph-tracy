# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Tests of line parsing, resampling, the time base and the data files (``phlog.protocol``).

They cover parsing the lines sent by the Pico 2 (the current format and the
legacy format, which has a pH column), averaging and decimating to the
recording interval, converting Pico time to clock time, and writing and reading
the CSV files, including legacy data files and a log of the firmware output.
"""

import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from phlog.protocol import (PicoSample, Resampler, TimeBase, format_comment,  # noqa: E402
                            format_header, format_row, parse_pico_line, read_data_file)


def smp(idx, e=1.0, flag=0, T=25.0):
    """Return a ``PicoSample`` for line number ``idx`` (one line every 0.1 s) with voltage ``e`` [mV]."""
    return PicoSample(t=idx / 10, E=e, T=T, pH=7 - e / 59.16, n_ph=86, n_t=92, flag=flag, R=44000.0)


def test_parse():
    """``parse_pico_line`` reads data lines in the current and the legacy format, messages, junk and blank lines."""
    # The current firmware line format (voltage and temperature)
    k, s = parse_pico_line("12.3,177.4765,25.001,81,92,0,43998.9\r\n")
    assert k == "data" and s.index == 123 and s.n_ph == 81 and s.R == 43998.9 and s.T == 25.001 and s.pH != s.pH
    k, s = parse_pico_line("0.4,177.4761,nan,81,0,2,nan")
    assert k == "data" and s.T != s.T and s.flag == 2
    # The legacy firmware line format, which has a pH column
    k, s = parse_pico_line("12.3,177.4765,25.001,4.0001,81,92,0,43998.9\r\n")
    assert k == "data" and s.index == 123 and s.n_ph == 81 and s.R == 43998.9
    k, s = parse_pico_line("0.4,177.4761,nan,4.0001,81,0,2,nan")
    assert k == "data" and math.isnan(s.T) and math.isnan(s.R) and s.flag == 2
    k, s = parse_pico_line("0.4,-nan,nan,-nan,0,0,6,nan")
    assert k == "data" and math.isnan(s.E)
    assert parse_pico_line("# cal a: pH 4.010")[0] == "msg"
    assert parse_pico_line("garbage")[0] == "junk"
    assert parse_pico_line("   ") is None


def test_resample_average():
    """Averaging 10 lines gives one row per second: the mean, the summed counts, and a flag set in any line."""
    r = Resampler(10, "average")
    out = []
    for i in range(1, 31):
        out += r.push(smp(i, e=float(i), flag=8 if i == 15 else 0), 1000.0 + i / 10)
    assert len(out) == 3
    epoch, t, e, T, ph, nph, nt, flag, R, navg = out[1]
    assert t == 2.0 and abs(epoch - 1002.0) < 1e-9
    assert abs(e - np.mean(range(11, 21))) < 1e-12
    assert nph == 860 and navg == 10 and flag == 8


def test_resample_decimate_and_nan():
    """Decimating keeps one line in every ``n``; averaging leaves NaN values out."""
    r = Resampler(5, "decimate")
    out = []
    for i in range(1, 11):
        out += r.push(smp(i, e=float(i)), float(i))
    assert [o[2] for o in out] == [5.0, 10.0] and all(o[9] == 1 for o in out)
    r = Resampler(2, "average")
    s1 = smp(1, T=float("nan"))
    out = r.push(s1, 0.1) + r.push(smp(2, T=27.0), 0.2)
    assert len(out) == 1 and out[0][3] == 27.0  # NaN is left out of the average


def test_resample_reset_and_skip():
    """A Pico restart or missing lines end the interval with the lines received; ``configure`` gives the pending row."""
    r = Resampler(10, "average")
    out = []
    for i in range(1, 8):
        out += r.push(smp(i), float(i))
    out += r.push(smp(1), 100.0)  # the Pico restarted
    assert len(out) == 1 and out[0][9] == 7
    out = []
    for i in range(2, 9):
        out += r.push(smp(i), float(i))
    out += r.push(smp(13), 13.0)  # lines are missing; this one is in the next interval
    assert len(out) == 1 and out[0][9] == 8 and out[0][1] == 0.8
    out = r.configure(1, "average")
    assert len(out) == 1 and out[0][1] == 1.3


def test_timebase():
    """``TimeBase`` gives evenly spaced clock times despite late arrival, and starts again when the Pico restarts."""
    tb = TimeBase()
    base = 1_800_000_000.0
    rng = np.random.default_rng(0)
    eps = []
    for i in range(1, 2000):
        t = i / 10
        lat = 0.001 + abs(rng.normal(0, 0.003))
        eps.append(tb.epoch(t, base + t + lat))
    eps = np.array(eps)
    assert np.all(np.diff(eps) > 0.09)
    assert abs(eps[-1] - (base + 199.9)) < 0.01
    # A temporary delay (3 s of lines arriving together) does not make the time jump
    for k in range(30):
        t = 200.0 + k / 10
        e = tb.epoch(t, base + 203.0)
    assert abs(e - (base + t)) < 0.02
    # A restart of the Pico
    e = tb.epoch(0.1, base + 500.0)
    assert abs(e - (base + 500.0)) < 1e-9


def test_csv_roundtrip(tmp_path=None):
    """A data file written with the format functions is read back with the same values; an unfinished row is skipped."""
    import tempfile
    from phlog.calibration import THEORY
    from phlog.protocol import make_row
    d = Path(tmp_path or tempfile.mkdtemp())
    p = d / "x.csv"
    start = 1_800_000_000.0
    cal = dict(THEORY, e0=2.0, k25=58.0)
    rows = []
    for i in range(1, 101):
        T = float("nan") if i == 50 else 30.0
        out = (start + i / 10, i / 10, 59.16, T, 6.0, 86, 92, 2 if i == 50 else 0, 44000.0, 1)
        rows.append(make_row(out, start, cal))
    with open(p, "w", encoding="utf-8-sig", newline="") as f:
        f.write(format_header(start, "COM5", 0.1, "average", "1.00", "calibration id=x e0=+2.000 k25=58.000"))
        for i, r in enumerate(rows):
            if i == 10:
                f.write(format_comment(r[0], "pico # cal a: pH 4.010"))
            f.write(format_row(r))
        f.write("2030-01-01 00:00:00.000,10.1,10.1,1.0")  # a row that was only partly written
    res = read_data_file(p)
    d = res["data"]
    assert res["format"] == "phlog" and len(d["pH_TC"]) == 100
    assert math.isnan(d["T_C"][49]) and d["flag"][49] == 2
    assert abs(d["pH_noTC"][0] - (7 - (59.16 - 2.0) / 58.0)) < 1e-4
    assert abs(d["pH_TC"][0] - (7 - (59.16 - 2.0) / (58.0 * 303.15 / 298.15))) < 1e-4
    assert abs(d["pH_TC"][49] - d["pH_noTC"][49]) < 1e-4  # no temperature -> computed at 25 °C
    assert d["n_E"][0] == 86 and "pH_fw" not in d
    assert abs(d["epoch"][0] - (start + 0.1)) < 1e-6
    assert res["meta"]["port"] == "COM5"
    assert any("cal a" in c[1] for c in res["comments"])


def test_old_format(tmp_path=None):
    """A legacy data file written by a pre-release version (one pH column) is read; the pH comes from the voltage."""
    import tempfile
    d = Path(tmp_path or tempfile.mkdtemp())
    p = d / "old.csv"
    p.write_text("# start=2026-12-18 22:02:42.575 start_epoch=1797602562.575\n"
                 "datetime,elapsed_s,pico_t_s,E_mV,T_C,pH,n_pH,n_T,flag,Rth_ohm,n_avg\n"
                 "2026-12-18 22:02:42.661,0.086,18.7,59.16,25.0,5.8125,86,84,0,40742.3,1\n"
                 "2026-12-18 22:02:42.761,0.186,18.8,0.0,,5.8126,86,84,2,,1\n", encoding="utf-8-sig")
    res = read_data_file(p)
    d = res["data"]
    assert res["format"] == "phlog1" and len(d["E_mV"]) == 2
    assert d["n_E"][0] == 86 and abs(d["pH_TC"][0] - 6.0) < 1e-9 and abs(d["pH_noTC"][1] - 7.0) < 1e-9


def test_firmware_log(tmp_path=None):
    """A log of the firmware output (legacy line format) is read as data; the times keep increasing over a restart."""
    import tempfile
    d = Path(tmp_path or tempfile.mkdtemp())
    p = d / "tera.log"
    p.write_text("# 9618S direct logger  firmware (legacy line format)\n# t_s,E_mV,T_C,pH,n_pH,n_T,flag,Rth_ohm\n"
                 "0.3,177.4765,25.001,4.0001,81,92,0,43998.9\n0.4,177.4761,25.000,4.0001,81,93,0,43999.1\n"
                 "0.1,177.4761,25.000,4.0001,81,93,0,43999.1\n", encoding="ascii")
    res = read_data_file(p)
    assert res["format"] == "firmware" and len(res["data"]["E_mV"]) == 3
    assert abs(res["data"]["pH_TC"][0] - (7 - 177.4765 / (59.16 * 298.151 / 298.15))) < 1e-3
    assert np.all(np.diff(res["data"]["epoch"]) > 0)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
