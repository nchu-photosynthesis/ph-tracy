# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026-2027 Kazuhiko Sugimoto, Ichiro Terashima
"""Simulated Pico 2, for trying the program without the real unit.

When "SIM" is chosen as the port, :class:`SimPico` is connected in place of
the real unit. It puts out lines in the current firmware line format
(``t_s,E_mV,T_C,n_E,n_T,flag,Rth_ohm``) every 0.1 s.

- The pH of the solution goes 7.00 → 4.01 → 6.86 → 9.18 → 6.86, changing
  every 5 minutes (the electrode responds with a time constant of 4 s).
- In the middle of the 4.01 stage there is a small disturbance (+0.04 pH for
  5 s).
- 4.01, 6.86 and 9.18 change with temperature as in the tables of the JIS
  standard buffers.
- The electrode is made slightly imperfect: +4.0 mV at pH 7, slope 97.5 %,
  and a temperature coefficient of the voltage at pH 7 of +0.10 mV/K (the
  isopotential point is not pH 7).

Commands of the simulator only (sent from the "Pico 2 / recording log" tab)::

    sim temp <°C>          change the solution temperature (it is approached with a
                           time constant of 30 s); "sim temp auto" goes back
    sim buffer <name>      make the solution that buffer (for example
                           "sim buffer jis_9.18", "sim buffer 5.5");
                           "sim buffer auto" goes back
    sim co2 <name> <pH>    make the pH of that buffer shifted, as if it had absorbed
                           CO2 (for example "sim co2 jis_9.18 -0.04")

The environment variable ``PHLOG_SIM_SPEED`` changes the speed (for example
10 for 10 times faster).

Main parts: :class:`SimPico`, the simulated port; :func:`sim_e`, the voltage
of the simulated electrode; :data:`SCENARIO`, the solutions over time.
"""

import math
import os
import random
import time

from .calibration import BUFFERS, buffer_ph

#: The solution over one cycle, as ``(start time in the cycle [s], pH or buffer key)``.
#: A buffer key of :data:`phlog.calibration.BUFFERS` follows that buffer's temperature table.
SCENARIO = [(0.0, 7.00), (300.0, "jis_4.01"), (600.0, "jis_6.86"), (900.0, "jis_9.18"), (1200.0, "jis_6.86")]

#: Length of one cycle of :data:`SCENARIO`, after which it starts again [s].
PERIOD = 1500.0

#: Time constant of the electrode response [s].
TAU = 4.0

#: Theoretical slope at 25 °C [mV/pH].
K25 = 59.16

#: Voltage of the simulated electrode at pH 7 and 25 °C [mV].
SIM_E0 = 4.0

#: Slope of the simulated electrode relative to the theoretical value.
SIM_SLOPE = 0.975

#: Temperature coefficient of the voltage at pH 7 [mV/K].
SIM_E0_T = 0.10


def _level(v, temp, co2):
    """Return the pH of one solution at a temperature.

    Args:
        v: A pH value, or a buffer key of :data:`phlog.calibration.BUFFERS`.
        temp: Temperature of the solution [°C].
        co2: Dictionary of buffer key to pH shift (set with ``sim co2``).

    Returns:
        For a buffer key, the pH of the buffer at ``temp`` from its table plus
        its shift in ``co2``. For a pH value, that value.
    """
    if isinstance(v, str):
        b = BUFFERS[v]
        return buffer_ph({"table": b["table"], "nominal": b["nominal"]}, temp)[0] + co2.get(v, 0.0)
    return float(v)


def _target(t, temp=25.0, co2=None, fixed=None):
    """Return the pH of the solution at a time.

    Without ``fixed`` the solution follows :data:`SCENARIO`, repeated every
    :data:`PERIOD` seconds, with +0.04 pH added from 420 s to 425 s of each
    cycle (the small disturbance).

    Args:
        t: Simulated time [s].
        temp: Temperature of the solution [°C].
        co2: Dictionary of buffer key to pH shift, or None for no shifts.
        fixed: A pH value or a buffer key set with ``sim buffer``. When it is
            given, the solution is that one and the scenario is not followed.

    Returns:
        The pH of the solution.
    """
    co2 = co2 or {}
    if fixed is not None:
        return _level(fixed, temp, co2)
    tc = t % PERIOD
    level = SCENARIO[0][1]
    for t0, v in SCENARIO:
        if tc >= t0:
            level = v
    level = _level(level, temp, co2)
    # A small disturbance (the traffic light turns red, but it is not counted as a large change).
    if 420.0 <= tc < 425.0:
        level += 0.04
    return level


def sim_e(ph, temp):
    """Return the voltage of the simulated electrode, without noise.

    The voltage is ``SIM_E0 + SIM_E0_T * (temp - 25) - (ph - 7) * k``, where
    ``k = K25 * SIM_SLOPE * (temp + 273.15) / 298.15`` is the slope at ``temp``.

    Args:
        ph: pH the electrode responds to.
        temp: Temperature [°C].

    Returns:
        The voltage [mV].
    """
    k = K25 * SIM_SLOPE * (temp + 273.15) / 298.15
    return SIM_E0 + SIM_E0_T * (temp - 25.0) - (ph - 7.0) * k


class SimPico:
    """A simulated Pico 2 that is used in the same way as a pyserial ``Serial``.

    It has the operations the recording process uses: :meth:`read`,
    :meth:`write`, :attr:`in_waiting`, :meth:`reset_input_buffer` and
    :meth:`close`. The lines are generated from the PC clock when they are
    asked for: one line for every 0.1 s of simulated time that has passed.

    Attributes:
        speed: Speed factor of the simulated time (1 is real time).
        virtual_clock: True when ``speed`` is not 1. The simulated time then
            does not match the PC clock, so the recording side uses the Pico
            time ``t_s`` as the time as it is.
        timeout: Longest time :meth:`read` waits for data [s].
        rng: Random number generator of the noise.
        t0: ``time.monotonic()`` when the port was opened.
        index: Number of data lines generated so far.
        temp_set: Temperature set with ``sim temp`` [°C], or None for the
            automatic temperature.
        temp: Temperature of the solution now [°C].
        fixed: Solution set with ``sim buffer`` (a pH value or a buffer key),
            or None to follow :data:`SCENARIO`.
        co2: Dictionary of buffer key to pH shift, set with ``sim co2``.
        ph_true: pH the electrode shows now, after its response time.
        out: Bytes put out and not yet read.
        inbuf: Bytes received that do not yet make a complete line.
        is_open: False after :meth:`close`.
    """

    def __init__(self, speed=None, seed=1, timeout=0.2):
        """Open the simulated port.

        The settings and a hint about ``help`` are put out first, as the real
        unit sends its settings when the PC connects.

        Args:
            speed: Speed factor. None reads the environment variable
                ``PHLOG_SIM_SPEED`` (1 when it is not set). Values below 0.01
                are raised to 0.01.
            seed: Seed of the random number generator of the noise.
            timeout: Longest time :meth:`read` waits for data [s].
        """
        if speed is None:
            speed = float(os.environ.get("PHLOG_SIM_SPEED", "1"))
        self.speed = max(0.01, float(speed))
        # When sped up, the time does not match the PC clock, so the recording side uses the Pico's
        # t_s as the time as it is.
        self.virtual_clock = abs(self.speed - 1.0) > 1e-9
        self.timeout = timeout
        self.rng = random.Random(seed)
        self.t0 = time.monotonic()
        self.index = 0
        self.temp_set = None
        self.temp = 25.0
        self.fixed = None
        self.co2 = {}
        self.ph_true = _target(0.0)
        self.out = bytearray()
        self.inbuf = bytearray()
        self.is_open = True
        self._show()
        self._say("# type 'help' for commands")

    # ---- operations in the same form as pyserial ----
    @property
    def in_waiting(self):
        """Number of bytes that can be read now."""
        self._generate()
        return len(self.out)

    def read(self, n=1):
        """Read up to ``n`` bytes.

        When nothing is waiting, it waits for the next line, at most
        :attr:`timeout` seconds.

        Args:
            n: Largest number of bytes to return.

        Returns:
            The bytes read; empty when the time ran out.

        Raises:
            OSError: The port has been closed.
        """
        deadline = time.monotonic() + (self.timeout or 0)
        while True:
            if not self.is_open:
                raise OSError("port closed")
            self._generate()
            if self.out:
                chunk = bytes(self.out[:n])
                del self.out[:n]
                return chunk
            now = time.monotonic()
            if now >= deadline:
                return b""
            next_due = self.t0 + (self.index + 1) / (10.0 * self.speed)
            time.sleep(max(0.0005, min(deadline, next_due) - now))

    def write(self, data):
        """Receive bytes from the PC and carry out each complete command line.

        A line ends with a carriage return or a line feed. Bytes after the
        last line end are kept until the rest of the line arrives.

        Args:
            data: The bytes sent.

        Returns:
            The number of bytes taken, which is ``len(data)``.
        """
        self.inbuf += data
        while b"\n" in self.inbuf or b"\r" in self.inbuf:
            i = min(x for x in (self.inbuf.find(b"\n"), self.inbuf.find(b"\r")) if x >= 0)
            line = self.inbuf[:i].decode("ascii", "replace").strip()
            del self.inbuf[: i + 1]
            if line:
                self._command(line)
        return len(data)

    def reset_input_buffer(self):
        """Discard everything put out up to now that has not been read."""
        self._generate()
        self.out.clear()

    def close(self):
        """Close the port. :meth:`read` raises ``OSError`` from then on."""
        self.is_open = False

    # ---- internals ----
    def _say(self, text):
        """Put out one line of text."""
        self.out += (text + "\n").encode("ascii", "replace")

    def _show(self):
        """Put out the settings: firmware version, thermistor constants, excitation voltage, column names."""
        self._say("# 9618S direct logger  firmware 1.00 (electrode voltage and temperature; pH is computed on the PC)"
                  " (SIMULATOR)")
        self._say("# thermistor: R6 = 100000.0 ohm, R25 = 44000.0 ohm, B = 3950.0 K")
        self._say("# V_EXC = 3.2981 V")
        self._say("# t_s,E_mV,T_C,n_E,n_T,flag,Rth_ohm")

    def _command(self, line):
        """Carry out one command line and put out the reply.

        - ``help`` or ``?``: lists the commands.
        - ``show``: puts out the settings.
        - ``sim temp``, ``sim buffer``, ``sim co2``: the simulator commands
          described at the top of this module.
        - ``cal``: answers with an error, because the firmware has no pH
          calibration (pH is calibrated on the PC).
        - ``th``, ``set``, ``default``: accepted, but nothing changes.
        - Anything else: answers with an error.

        Args:
            line: The command line, not empty.
        """
        tok = line.lower().split()
        if tok[0] in ("help", "?"):
            self._say("# commands: show, th 1 <C>, th 2 <C>, set r25|b|r6 <value>, default")
            self._say("# simulator: sim temp <C>|auto, sim buffer <name>|auto, sim co2 <name> <dpH>")
        elif tok[0] == "show":
            self._show()
        elif tok[0] == "sim" and len(tok) >= 3:
            what, val = tok[1], tok[2]
            if what == "temp":
                self.temp_set = None if val == "auto" else float(val)
                self._say(f"# (simulator) bath temperature: {val}")
            elif what == "buffer":
                if val == "auto":
                    self.fixed = None
                elif val in BUFFERS:
                    self.fixed = val
                else:
                    self.fixed = float(val)
                self._say(f"# (simulator) solution: {val}")
            elif what == "co2" and len(tok) >= 4:
                self.co2[val] = float(tok[3])
                self._say(f"# (simulator) {val} shifted by {float(tok[3]):+.3f} pH")
            else:
                self._say("# ERR unknown sim command")
        elif tok[0] == "cal":
            self._say("# ERR firmware 1.00 has no pH calibration. Calibrate pH on the PC (pH-Tracy).")
        elif tok[0] in ("th", "set", "default"):
            self._say(f"# (simulator) '{line}' accepted, nothing changed")
        else:
            self._say("# ERR unknown command. Type: help")

    def _generate(self):
        """Put out the data lines that are due by now.

        One line is due for every 0.1 s of simulated time since the port was
        opened. When more than 1,000,000 bytes wait unread, only the last
        100,000 are kept.
        """
        due = int((time.monotonic() - self.t0) * 10.0 * self.speed)
        while self.index < due:
            self.index += 1
            self.out += self._line(self.index)
        if len(self.out) > 1_000_000:  # when nobody reads (the real unit also discards what it sends over USB)
            del self.out[:-100_000]

    def _line(self, index):
        """Make one data line and move the simulated solution and electrode on by 0.1 s.

        - Temperature: 25 °C with a slow wave of ±0.3 °C (period 900 s), or
          the temperature set with ``sim temp``. The solution approaches it
          with a time constant of 30 s; the noise has a standard deviation of
          0.003 °C.
        - pH: approaches the pH of the solution with the time constant
          :data:`TAU`.
        - Voltage: :func:`sim_e` plus noise with a standard deviation of
          0.08 mV.
        - Thermistor resistance: from R25 = 44000 Ω and B = 3950 K.
        - Flag: 1 (excitation voltage measured) in one line out of 100, that
          is once every 10 s; otherwise 0.
        - Numbers of conversions: about 86 for the electrode, and about 84
          for the temperature (about 63 in a line with the flag).

        Args:
            index: Number of the line; its time ``t_s`` is ``index / 10`` [s].

        Returns:
            The line as ASCII bytes, ending with a line feed.
        """
        t = index / 10.0
        if self.temp_set is None:
            target_t = 25.0 + 0.3 * math.sin(2 * math.pi * t / 900.0)
        else:
            target_t = self.temp_set
        self.temp += (target_t - self.temp) * (1.0 - math.exp(-0.1 / 30.0))
        temp = self.temp + self.rng.gauss(0, 0.003)
        tgt = _target(t, temp, self.co2, self.fixed)
        self.ph_true += (tgt - self.ph_true) * (1.0 - math.exp(-0.1 / TAU))
        e = sim_e(self.ph_true, temp) + self.rng.gauss(0, 0.08)
        r = 44000.0 * math.exp(3950.0 * (1.0 / (temp + 273.15) - 1.0 / 298.15))
        flag = 1 if index % 100 == 1 else 0
        n_e = 86 + self.rng.randint(-2, 2)
        # values of the real unit (about 21 fewer conversions in a window in which the excitation voltage is measured)
        n_t = (63 if flag else 84) + self.rng.randint(-1, 1)
        return (f"{index // 10}.{index % 10},{e:.4f},{temp:.3f},"
                f"{n_e},{n_t},{flag},{r:.1f}\n").encode("ascii")
