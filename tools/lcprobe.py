#!/usr/bin/env python3
"""lcprobe: test a language card (16K of extra RAM) in slot 0 of the Apple II.

  a2kit lcprobe --port /dev/ttyS0 [--no-wait]

The receiver must be running. This uploads a small test program to $1200, which
writes a pattern and its inverse to all 16K, including both 4K banks at $D000,
checks them, and switches back to ROM. It prints the result on the Apple II's
screen and sends it back over the serial line. Press a key on the Apple II
afterwards to go back to the receiver, or use --no-wait: the program then ends
its report with DONE and goes back to the receiver by itself (for unattended
tests). The receiver clears the screen as it starts again, so with --no-wait the
report is only on the computer.

It overwrites everything in the card, so upload sound after running it, not
before. If it reports the card as good, --language-card on show, video, stream
and send can use it.

Exit code: 0 if the card is good, 1 if not, 2 for a usage error.
"""
import argparse
import os
import sys
import time

import a2hdr
import rxid
import send

PROBE_ADDR = 0x1200
END_MARK = b"ANY KEY\r"
DONE_MARK = b"DONE\r"                 # the report's last line with --no-wait
NOWAIT_OFFSET = 3                       # lcprobe.s: nowait, right after the JMP at its start
NOWAIT_ADDR = PROBE_ADDR + NOWAIT_OFFSET
GOOD = "RESULT: 16K GOOD"
WAIT_SECONDS = 15.0


def program(data, no_wait=False):
    """lcprobe.bin ready to upload, with its nowait byte set for --no-wait. Refuses a
    binary whose layout isn't the expected JMP then the flag byte, rather than patch code."""
    data = bytearray(data)
    if len(data) <= NOWAIT_OFFSET or data[0] != 0x4C or data[NOWAIT_OFFSET] != 0:
        raise ValueError("lcprobe.bin doesn't start with JMP and the nowait byte; run: a2kit build")
    if no_wait:
        data[NOWAIT_OFFSET] = 1
    return bytes(data)


def read_result(port, no_wait=False, wait=WAIT_SECONDS, clock=time.monotonic):
    """The probe's report, as text with newlines; stops at its last line (ANY KEY, or DONE
    with --no-wait) or after `wait`."""
    mark = DONE_MARK if no_wait else END_MARK
    buf, t0 = b"", clock()
    while not buf.endswith(mark) and clock() - t0 < wait:
        buf += port.read(64)
    return buf.decode("ascii", "replace").replace("\r", "\n").strip()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", required=True, help="serial port, e.g. /dev/ttyS0, /dev/ttyUSB0, COM3")
    a2hdr.add_baud_arg(ap)
    ap.add_argument("--no-wait", action="store_true",
                    help="don't wait for a key on the Apple II: go back to the receiver as soon as the report is sent")
    a = ap.parse_args()

    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lcprobe.bin")
    if not os.path.exists(path):
        sys.exit("lcprobe.bin not found; run: a2kit build")
    try:
        code = program(open(path, "rb").read(), a.no_wait)
    except ValueError as e:
        sys.exit(str(e))
    import serial
    port = serial.Serial(a.port, a.baud, timeout=0.5)
    rxid.check(port, a.baud, screen=False)    # the probe prints its own report
    s = send.Sender(port)
    s.send_blob(code, PROBE_ADDR)
    if not s.finish(PROBE_ADDR, probe=False):   # the probe talks back on the line itself
        print(send.PROBABLY_STARTED, file=sys.stderr)
    report = read_result(port, a.no_wait)
    port.close()
    print(report or "No report from the test program.")
    good = GOOD in report
    print("\nLanguage card OK: --language-card is safe to use." if good else
          "\nNo working language card found. Use a2kit without --language-card, or see the User Manual.")
    if not a.no_wait:
        print("Press a key on the Apple II to go back to the receiver.")
    if not good:
        sys.exit(1)


if __name__ == "__main__":
    main()
