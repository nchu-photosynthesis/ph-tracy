# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Run every test file, each in its own process, and print a summary.

Each test file sets its own environment (settings path, connection port) before it
imports the program, so the files must not share one Python process.

Usage::

    python tests/run_all.py            # all tests
    python tests/run_all.py core i18n  # only test_core.py and test_i18n.py

The windows are created off screen (``QT_QPA_PLATFORM=offscreen``), so no display is needed.
The exit code is 0 when every file passes.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main(argv):
    """Run the selected test files.

    Args:
        argv: Names of the tests to run (``core`` for ``test_core.py``); empty for all.

    Returns:
        The number of test files that failed.
    """
    files = sorted(HERE.glob("test_*.py"))
    if argv:
        wanted = {a if a.startswith("test_") else "test_" + a for a in (Path(x).stem for x in argv)}
        files = [f for f in files if f.stem in wanted]
    env = dict(os.environ)
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    env.setdefault("PYTHONUTF8", "1")
    failed = []
    for f in files:
        t0 = time.monotonic()
        r = subprocess.run([sys.executable, str(f)], env=env, cwd=str(HERE.parent),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        ok = r.returncode == 0
        print(f"{'PASS' if ok else 'FAIL'}  {f.name}  ({time.monotonic() - t0:.1f} s)")
        if not ok:
            failed.append(f.name)
            print("  " + r.stdout.strip().replace("\n", "\n  "))
    print(f"{len(files) - len(failed)} of {len(files)} test files passed")
    return len(failed)


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1:]) else 0)
