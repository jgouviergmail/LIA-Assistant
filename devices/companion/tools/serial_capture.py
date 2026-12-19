"""Capture the device's serial log for a fixed time, without an interactive terminal.

`idf.py monitor` needs a TTY; this script only reads the port and prints what it receives, so it
can run from a script or a CI step. Run it with the ESP-IDF Python environment (it ships pyserial).

The device's console is its USB Serial/JTAG port: without the full driver, the device drops what the
host does not read in time. Printed through a slow pipe (a PowerShell redirection), the reading
stalls and lines are lost; `--out` writes them to a file from here instead, so that the port is
read without a pause.

Its control lines reset the chip when RTS is raised while DTR is not (that is how `--reset` and
esptool do it). Opened as pyserial opens a port by default, both lines raised, one reading after
another restarted the device (measured on 2026-12-18: the second of two readings began with a
fresh boot). So a reading without `--reset` opens the port with both lines down and leaves the
device as it was; one with `--reset` opens it as esptool does, the reset following anyway (so
opened, the whole boot is read; opened with the lines down then reset, it lost all but its
last lines, measured the same day).

Usage:
    python serial_capture.py --port COM8 --seconds 15 [--reset] [--until "text"] [--out FILE]
"""

from __future__ import annotations

import argparse
import sys
import time
from typing import TextIO

import serial


def _hard_reset(port: serial.Serial) -> None:
    """Reset the chip through the USB-Serial-JTAG control lines, as esptool does."""
    port.dtr = False
    port.rts = True
    time.sleep(0.1)
    port.rts = False


def _read(port: serial.Serial, seconds: float, until: str | None, out: TextIO) -> None:
    """Write each line received to `out` until the time is up or `until` was received."""
    deadline = time.monotonic() + seconds
    pending = b""
    while time.monotonic() < deadline:
        chunk = port.read(4096)
        if not chunk:
            continue
        pending += chunk
        *lines, pending = pending.split(b"\n")
        for line in lines:
            text = line.decode("utf-8", errors="replace").rstrip("\r")
            out.write(text + "\n")
            if until and until in text:
                return
        out.flush()
    if pending:
        out.write(pending.decode("utf-8", errors="replace") + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", required=True, help="Serial port, for example COM8.")
    parser.add_argument("--seconds", type=float, default=10.0, help="How long to read.")
    parser.add_argument("--reset", action="store_true", help="Reset the chip before reading.")
    parser.add_argument("--until", default=None, help="Stop early once this text was received.")
    parser.add_argument("--out", default=None, help="Write the lines to this file, not stdout.")
    args = parser.parse_args()

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.reset:
        port = serial.Serial(args.port, 115200, timeout=0.2)  # as esptool opens it
    else:
        # Both lines down before the port opens: RTS up with DTR down is what resets the chip.
        port = serial.Serial()
        port.port = args.port
        port.baudrate = 115200
        port.timeout = 0.2
        port.dtr = False
        port.rts = False
        port.open()
    with port:
        if args.reset:
            _hard_reset(port)
        if args.out is None:
            _read(port, args.seconds, args.until, sys.stdout)
        else:
            with open(args.out, "w", encoding="utf-8", newline="\n") as out:
                _read(port, args.seconds, args.until, out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
