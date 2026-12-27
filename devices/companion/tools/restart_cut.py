"""Bench of a restart that cuts an exchange with a chip: does the start that follows find its
power manager?

A restart may fall anywhere, in the middle of a reading too. The chip being read then goes on
sending and holds the bus's data line; the board frees it before its first exchange
(components/board, i2c_bus_clear.h). This bench plays it on purpose, on a build that keeps the bus
busy:

    1. set APP_BUS_CUT_PROBE to 1 in config/constants.h, build, flash (tools/idf.ps1);
    2. python restart_cut.py --port COM9 --rounds 150 [--out FILE]
    3. set it back to 0, build, flash.

The probe build says what each start found, then reads every chip that answers without a pause.
Each round restarts the chip at an instant of that reading, taken at random, and reads what the
next start said. The bench passes when no start missed its power manager AND the board said at
least once that it had to free the line: a run that never caught a held line proved nothing.
Measured on the 1.75C on 2026-12-22, its five chips read: with the bus clear taken out, the power
manager missed at 43 of 150 starts; with it, at none of 300, the line freed at 91 of them.

The restarts are sent on a port kept open, at chosen instants. What the USB Serial/JTAG controller
does with the port's control lines, measured the same day under Windows: it restarts the chip
when DTR drops while RTS is up, both having been up; an RTS pulse alone restarts nothing; and
raising DTR before RTS restarts the chip into its download mode (esptool's own way in). So the
lines are armed RTS first, then fired by dropping DTR.

Run it with the ESP-IDF Python environment (it ships pyserial).
"""

from __future__ import annotations

import argparse
import random
import re
import sys
import time

import serial

_FOUND = re.compile(r"probe: pmu=(\d)")
# What the board says of its bus before its first exchange: nothing when the line was free.
_BUS_NOTE = re.compile(r"board: (i2c: [^\r\n]*)")
_FREED = "freed in"
# How far into the reading a round's restart falls, seconds: past the lines the start writes,
# short of nothing (the reading never ends).
_CUT_AFTER_S = (0.030, 0.150)
_START_READ_S = 3.0


def _arm(port: serial.Serial) -> None:
    """Raise both lines, RTS first: DTR is never up while RTS is down (the download mode's way)."""
    port.rts = True
    port.dtr = True
    port.rts = True  # Windows sends DTR with the RTS call that follows it


def _fire(port: serial.Serial) -> None:
    """Restart the chip now (the lines armed)."""
    port.dtr = False
    port.rts = True
    time.sleep(0.1)
    port.rts = False


def _read_start(port: serial.Serial) -> str:
    """Read until the start has said what it found, or its time is up."""
    deadline = time.monotonic() + _START_READ_S
    text = ""
    while time.monotonic() < deadline:
        chunk = port.read(4096)
        if chunk:
            text += chunk.decode("utf-8", errors="replace")
            if _FOUND.search(text):
                return text
    return text


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", required=True, help="Serial port, for example COM9.")
    parser.add_argument("--rounds", type=int, default=150, help="Restarts that cut a reading.")
    parser.add_argument("--seed", type=int, default=20261222, help="Of the instants of the cuts.")
    parser.add_argument("--out", default=None, help="Write each start's line to this file too.")
    args = parser.parse_args()

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    instants = random.Random(args.seed)
    lines: list[str] = []
    wrong: list[str] = []
    found = missed = unread = freed = held = 0
    with serial.Serial(args.port, 115200, timeout=0.002) as port:  # as esptool opens it
        _fire(port)
        for index in range(args.rounds + 1):
            _arm(port)
            text = _read_start(port)
            said = _FOUND.search(text)
            note = _BUS_NOTE.search(text)
            if index > 0:  # the first start follows no cut of this bench
                if said is None:
                    unread += 1
                    verdict = "NOT READ"
                elif said.group(1) == "1":
                    found += 1
                    verdict = "found"
                else:
                    missed += 1
                    verdict = "MISSED"
                if note is not None and _FREED in note.group(1):
                    freed += 1
                elif note is not None:
                    held += 1
                    verdict += ", THE LINE NOT FREED"
                line = (f"start after cut {index}: power manager {verdict}"
                        + (f" | {note.group(1)}" if note else ""))
                lines.append(line)
                if verdict != "found":
                    wrong.append(line)
            if index < args.rounds:
                time.sleep(instants.uniform(*_CUT_AFTER_S))
                _fire(port)
    summary = (f"{args.rounds} restarts that cut a reading: the power manager found at {found} of "
               f"the starts that followed, missed at {missed}, not read {unread}; the board said "
               f"it freed the line at {freed}, could not at {held}")
    for line in wrong:
        print(line)
    print(summary)
    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as out:
            out.write("\n".join([*lines, summary]) + "\n")
    if unread == args.rounds:
        print("no start said what it found: is the probe build flashed (APP_BUS_CUT_PROBE 1)?")
        return 1
    if missed or unread or held:
        return 1
    if freed == 0:
        print("no start had a held line to free: the bench proved nothing")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
