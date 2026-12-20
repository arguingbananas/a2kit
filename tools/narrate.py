#!/usr/bin/env python3
"""narrate.py - narrated video: speech on a Mockingboard under a hi-res picture,
both streamed through the Super Serial Card and decoded by the 6502 (runtime/narrate.s).

The player makes one pass per speech sample, 144 cycles apart (160 with a picture; the
Mockingboard's VIA timer keeps time). The stream starts with the first speech byte (read
before the first pass); then each pass takes, in this order, the next speech byte (odd
passes only: two 4-bit samples a byte, read one pass ahead) and the byte its picture step
needs (if any), so the host lays the stream out in exactly that order and sends it ahead
of the passes.

Picture steps (each op below, then one step per operand byte or counted item):
  NOP, WAIT n (n passes), AT addr, COPY bytes, FILL n v, SKIP n, PUT pairs, SHOW1, SHOW2, END
The host works out every frame's changes from what the hidden page holds and lays them
out so the 6502 never has more to do in a pass than it has time for (Pacer, COST).
"""
import os
import re
import sys

import a2hdr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDR = 0x0C00                   # where narrate.bin goes
SLOT_BYTE = 0x0C03              # the Mockingboard's slot
LATE_ADDR = 0x0C04              # (3 bytes) samples that came late
STATUS_ADDR = 0x0C07            # 0 running, 1 END, 2 key, 3 no slot
PERIOD_ADDR = 0x0C08            # cycles per pass, less 2
PERIOD = 144                    # cycles per pass (one speech sample): the player's default
PICTURE_PERIOD = 160            # the host's default with a picture: room for a picture step
RATE = a2hdr.CPU_HZ / PERIOD    # passes a second, about 7972
RING = 0x8000
RING_SIZE = 0xC000 - 0x8000     # 16 KB
PREFILL = 40 * 256              # the player starts once this much is in the ring
FRAME_BITS = 12                 # the host sends 8 data bits, mark parity and 2 stop bits: the
                                # 6551 (8N1) takes the parity bit for its stop bit and the rest as
                                # idle line, so bytes are at least 106 cycles apart (1.2 a pass)


def labels(path=None):
    text = open(path or os.path.join(ROOT, "narrate.lbl")).read()
    return {m.group(2): int(m.group(1), 16) for m in re.finditer(r"al ([0-9A-F]+) \.(\w+)", text)}


_OPS = None


def ops():
    """Op byte for each picture step: the low byte of its handler."""
    global _OPS
    if _OPS is None:
        lb = labels()
        _OPS = {k[3:].upper(): lb[k] & 0xFF for k in lb if k.startswith("op_")}
    return _OPS


# ---- picture ops: each returns a list of (byte or None) steps ----
# A step is one pass's picture work; its value is the stream byte it takes, or None.
def _op(name, *operands):
    return [ops()[name]] + list(operands)


def nop():
    return _op("NOP") + [None]


def wait(n):
    """Do nothing for n passes (1-256) after the op's own two steps."""
    assert 1 <= n <= 256
    return _op("WAIT", n & 0xFF) + [None] * n


def at(addr):
    return _op("AT", addr & 0xFF, addr >> 8)


def copy(data):
    data = bytes(data)
    assert 1 <= len(data) <= 256
    return _op("COPY", len(data) & 0xFF) + list(data)


def fill(n, v):
    assert 1 <= n <= 256
    return _op("FILL", n & 0xFF, v) + [None] * n


def skip(n):
    assert 0 <= n <= 255
    return _op("SKIP", n)


def show(page):
    return _op("SHOW1" if page == 1 else "SHOW2") + [None]


def end():
    return _op("END") + [None]


def steps_passes(steps):
    """How many passes these steps take."""
    return len(steps)


def interleave(speech, steps):
    """The stream, in the order the passes take it, and for each byte the pass that takes it.
    speech: packed sample bytes (two samples each); steps: picture steps (bytes or None),
    ending with END. Speech past the picture's end is dropped; a picture longer than the
    speech is played over silence (volume 0)."""
    out, when = bytearray(speech[:1] or b"\x00"), [0]   # the first speech byte, read ahead
    sp = 1
    for k, st in enumerate(steps):
        if k % 2 == 1:                  # odd passes read the next speech byte ahead
            out.append(speech[sp] if sp < len(speech) else 0)
            when.append(k)
            sp += 1
        if st is not None:
            out.append(st)
            when.append(k)
    while len(out) < PREFILL + 256:     # a short clip: fill the prefill (after END: never read)
        out.append(0)
        when.append(when[-1])
    return bytes(out), when


def pad_to(steps, n_passes):
    """WAIT steps so the picture lasts at least n_passes (before its END)."""
    out = list(steps)
    while len(out) < n_passes:
        left = n_passes - len(out) - 2
        if left < 1:
            out += nop()
            continue
        out += wait(min(256, left))
    return out


def send_times(when, baud=115200, lead=1.0, start_cycles=0, bits=FRAME_BITS, period=None):
    """When to send each byte (seconds from the first byte): the first PREFILL bytes at once
    (the player starts once they're in), then each byte `lead` seconds before its pass,
    never faster than the line and never so early that the ring overflows. Passes start
    when byte PREFILL-1 has arrived."""
    rate = a2hdr.CPU_HZ / (period or PERIOD)
    byte_t = bits / baud
    t0 = PREFILL * byte_t + start_cycles / a2hdr.CPU_HZ     # pass 0
    room = RING_SIZE - 512
    times, line = [], 0.0
    for j, k in enumerate(when):
        t = 0.0 if j < PREFILL else t0 + k / rate - lead
        if j >= room:                       # room in the ring: byte j-room must have been read
            t = max(t, t0 + (when[j - room] + 1) / rate)
        t = max(t, line)
        times.append(t)
        line = t + byte_t
    return times


def ring_peak(when, times, period=PERIOD, baud=115200, bits=FRAME_BITS):
    """The most bytes waiting in the ring at once (arrived, not yet read), if the passes
    start when the prefill is in. It must stay below RING_SIZE."""
    rate = a2hdr.CPU_HZ / period
    t0 = PREFILL * bits / baud
    arrive = sorted(t + 10 / baud for t in times)
    peak, read, n = 0, 0, len(when)
    for i, t in enumerate(arrive):                  # just after byte i arrives
        while read < n and t0 + when[read] / rate <= t:
            read += 1
        peak = max(peak, i + 1 - read)
    return peak


# ---- pictures ----
HOLES = frozenset(a for a in range(0x2000) if (a & 0x7F) >= 0x78)   # screen holes: never drawn


def put(pairs):
    """PUT: for each (d, v), move the screen pointer on by d (0-255), store v there (the
    pointer stays on that byte)."""
    assert 1 <= len(pairs) <= 255
    out = _op("PUT", len(pairs))
    for d, v in pairs:
        assert 0 <= d <= 255
        out += [d, v]
    return out


def frame_plan(old, new):
    """The changes from hi-res page contents `old` to `new` (8192 bytes each) as a list of
    ops: ("AT", offset), ("SKIP", n), ("COPY", bytes), ("FILL", n, v), ("PUT", pairs).
    Changed bytes are grouped into spans (gaps of one unchanged byte are copied through);
    a span of 4 or more becomes COPY and FILL (2 steps plus one a byte), shorter ones PUT
    pairs (2 steps a byte, up to 255 bytes apart), so a scattered change (the edge of a
    moving shape: one byte a row, rows 128 bytes apart in memory) costs 2 steps, not 5."""
    diff = [a for a in range(0x2000) if old[a] != new[a] and a not in HOLES]
    items, i = [], 0                            # ("put", addr) or ("blk", lo, hi), in order
    while i < len(diff):
        j = i
        while j + 1 < len(diff) and diff[j + 1] - diff[j] <= 2:
            j += 1
        lo, hi = diff[i], diff[j] + 1
        if hi - lo >= 4:
            items.append(("blk", lo, hi))
        else:
            items += [("put", a) for a in diff[i:j + 1]]
        i = j + 1
    plan, ptr, pairs = [], None, []             # ptr: where the 6502's screen pointer is

    def flush():
        nonlocal pairs
        if pairs:
            plan.append(("PUT", pairs))
            pairs = []
    for it in items:
        lo = it[1]
        near = ptr is not None and 0 <= lo - ptr <= 255
        if it[0] == "put":
            if not near:
                flush()
                plan.append(("AT", lo))
                ptr = lo
            pairs.append((lo - ptr, new[lo]))
            ptr = lo                            # (PUT leaves the pointer on the byte it stored)
        else:
            flush()
            if near:
                if lo > ptr:
                    plan.append(("SKIP", lo - ptr))
            else:
                plan.append(("AT", lo))
            plan += _block_plan(new, lo, it[2])
            ptr = it[2]
    flush()
    return plan


def _block_plan(new, lo, hi):
    """COPY and FILL for new[lo:hi]."""
    plan, a = [], lo
    while a < hi:
        run = 1
        while a + run < hi and new[a + run] == new[a]:
            run += 1
        if run >= 4:
            plan.append(("FILL", run, new[a]))
            a += run
            continue
        b = a                                   # a COPY up to the next run of 4
        while b < hi:
            r = 1
            while b + r < hi and new[b + r] == new[b] and r < 4:
                r += 1
            if r >= 4:
                break
            b += 1
        plan.append(("COPY", bytes(new[a:b])))
        a = b
    return plan


def frame_ops(old, new, page_base):
    """frame_plan as steps, with no pacing (for checking the plan)."""
    p = Pacer(limit=None)
    for op in frame_plan(old, new):
        p.op(op, page_base)
    return p.steps


# What a pass costs, in cycles from one sample's write to the next, when it runs late (so
# nothing is spent waiting), by the picture step it runs and by whether it reads a speech
# byte (odd passes); every byte that arrives on the serial card costs ARRIVE more. Measured
# in the simulator (test_narrate checks these against it). The host sends each byte about
# a second ahead of its pass, so when bytes arrive has little to do with which passes use
# them: the planner charges every pass for the most the line can bring (line_per_pass).
COST = {
    "vfetch": (121, 122), "op_at": (120, 120), "op_copy": (119, 120), "op_fill": (119, 120),
    "op_nop": (110, 110), "op_put": (120, 120), "op_show": (114, 114), "op_skip": (131, 131),
    "op_wait": (120, 120), "op_end": (114, 114), "s_at2": (119, 120), "s_copy": (135, 136),
    "s_fill": (128, 129), "s_fillv": (119, 120), "s_pd": (131, 131), "s_pv": (131, 131),
    "s_wait": (108, 109),
}
ARRIVE = 17
LIMIT = 30                      # the planner keeps every sample within this many cycles late
                                # (one picture element from on time can take it about 27 over)


class Pacer:
    """Lays out picture steps pass by pass, keeping a model of how late the samples run
    (debt, in cycles): an op that would take it past `limit` is split or waits behind idle
    passes, so the 6502 is never asked for more than it can do in time."""

    def __init__(self, period=PERIOD, limit=LIMIT, baud=115200):
        self.period, self.limit = period, limit
        self.arrive = ARRIVE * line_per_pass(period, baud)
        self.steps, self.debt, self.worst = [], 0, 0
        self.states, self.debts = [], []        # each pass's state, and the debt after it

    def _after(self, items, debt, k=None):
        """The debt after these items, from pass k (default: next), and its peak."""
        k, top = len(self.steps) if k is None else k, debt
        for _byte, state in items:
            c = COST[state][k & 1] + self.arrive
            debt = max(0, debt + c - self.period)
            top = max(top, debt)
            k += 1
        return debt, top

    def _add(self, items):
        for item in items:
            self.debt, top = self._after([item], self.debt)
            self.worst = max(self.worst, top)
            self.steps.append(item[0])
            self.states.append(item[1])
            self.debts.append(self.debt)

    def idle(self):
        """Idle passes until the samples are back on time."""
        if self.limit is None or self.debt == 0:
            return
        for n in range(1, 257):
            items = _items("NOP") if n == 1 else _items("WAIT", n - 1)
            if self._after(items, self.debt)[0] == 0:
                break
        self._add(items)

    def _put_in(self, items):
        if self.limit is not None and self._after(items, self.debt)[1] > self.limit:
            self.idle()
        self._add(items)

    def _split(self, name, elems, make):
        """An op over a list (COPY bytes, FILL count, PUT pairs): as many as fit in each."""
        per = 2 if name == "PUT" else 1        # passes an element
        while elems:
            m = min(len(elems), 255 if name == "PUT" else 256)
            if self.limit is not None:
                full = make(elems[:m])
                head = len(full) - per * m      # the op's own passes
                if self._after(full[:head + per], self.debt)[1] > self.limit:
                    self.idle()
                k = len(self.steps)
                debt, top = self._after(full[:head], self.debt, k)
                k, n = k + head, 0
                while n < m:
                    d2, t2 = self._after(full[k - len(self.steps):k - len(self.steps) + per], debt, k)
                    if t2 > self.limit and n:
                        break
                    debt, n, k = d2, n + 1, k + per
                m = n
            self._add(make(elems[:m]))
            elems = elems[m:]

    def op(self, op, page_base=0x2000):
        name = op[0]
        if name == "AT":
            self._put_in(_items("AT", page_base + op[1]))
        elif name == "SKIP":
            self._put_in(_items("SKIP", op[1]))
        elif name == "COPY":
            self._split("COPY", bytes(op[1]), lambda e: _items("COPY", bytes(e)))
        elif name == "FILL":
            v = op[2]
            self._split("FILL", [v] * op[1], lambda e: _items("FILL", len(e), v))
        elif name == "PUT":
            self._split("PUT", list(op[1]), lambda e: _items("PUT", e))
        else:
            raise ValueError(name)

    def wait_until(self, k):
        """Idle until the steps reach pass k (no further if they're already past it)."""
        while len(self.steps) < k:
            left = k - len(self.steps)
            self._add(_items("NOP") if left < 3 else _items("WAIT", min(256, left - 2)))

    def show(self, page):
        self._put_in(_items("SHOW", page))


def line_per_pass(period=PERIOD, baud=115200, bits=FRAME_BITS):
    """The most bytes the line can bring in one pass."""
    return period * baud / bits / a2hdr.CPU_HZ


def min_period(baud=115200, margin=8):
    """The shortest period in which an idle pass (a WAIT's, the lightest) still fits with
    room to spare (8 cycles), so lateness can always be won back quickly. Well below it
    every sample plays late, the speech slows and the line overruns the ring."""
    p = 100
    while max(COST["s_wait"]) + ARRIVE * line_per_pass(p, baud) + margin > p:
        p += 1
    return p


def _items(name, *a):
    """One op as (byte or None, state) a pass."""
    if name == "NOP":
        return list(zip(nop(), ["vfetch", "op_nop"]))
    if name == "WAIT":
        return list(zip(wait(a[0]), ["vfetch", "op_wait"] + ["s_wait"] * a[0]))
    if name == "AT":
        return list(zip(at(a[0]), ["vfetch", "op_at", "s_at2"]))
    if name == "SKIP":
        return list(zip(skip(a[0]), ["vfetch", "op_skip"]))
    if name == "COPY":
        return list(zip(copy(a[0]), ["vfetch", "op_copy"] + ["s_copy"] * len(a[0])))
    if name == "FILL":
        return list(zip(fill(a[0], a[1]), ["vfetch", "op_fill", "s_fillv"] + ["s_fill"] * a[0]))
    if name == "PUT":
        return list(zip(put(a[0]), ["vfetch", "op_put"] + ["s_pd", "s_pv"] * len(a[0])))
    if name == "SHOW":
        return list(zip(show(a[0]), ["vfetch", "op_show"]))
    raise ValueError(name)


def picture_steps(screens, fps, period=PERIOD, start_pass=0, first=(None, None), limit=LIMIT, baud=115200):
    """Steps for a sequence of hi-res screens (8192 bytes each) shown `fps` a second, the first
    at pass `start_pass`. Frame i is drawn on the page not showing (page 2 for even i), as the
    change from what that page last held (`first`: the pages' contents at the start, as
    uploaded; None = all zero), then shown at its time. Returns the steps, the latest any
    frame was shown (in passes behind its time; 0 if all were on time) and the most cycles
    late the planner expects any sample to be."""
    rate = a2hdr.CPU_HZ / period
    pages = [bytes(first[0] or bytes(0x2000)), bytes(first[1] or bytes(0x2000))]   # page 1, page 2
    p, worst = Pacer(period, limit, baud), 0
    for i, scr in enumerate(screens):
        pg = 2 if i % 2 == 0 else 1
        for op in frame_plan(pages[pg - 1], scr):
            p.op(op, 0x2000 * pg)
        pages[pg - 1] = bytes(scr)
        due = start_pass + round(i * rate / fps)   # the pass that changes the page
        p.wait_until(due - 1)                   # (SHOW's op is fetched the pass before it acts)
        worst = max(worst, len(p.steps) + 1 - due)
        p.show(pg)
    picture_steps.pacer = p                     # (for the tests)
    return p.steps, worst, p.worst


def underrun(when, times, period=PERIOD, baud=115200, bits=FRAME_BITS):
    """Seconds by which the latest byte reaches the ring after its pass reads it, if the
    passes start when the prefill is in (negative: every byte is early by at least that)."""
    rate = a2hdr.CPU_HZ / period
    t0 = PREFILL * bits / baud
    return max(t + 10 / baud - (t0 + k / rate) for t, k in zip(times, when)) if times else 0.0


# ---- speech ----
def speech_levels(path, period=PERIOD, gain=1.0, even_out=True, start=0.0, seconds=None):
    """AY volume settings (0-15), one per pass, for a WAV file: a2kit's Mockingboard sound
    (audioconv: resample, even out, error-diffused AY steps) at this player's rate."""
    import audioconv
    import numpy as np
    rate = a2hdr.CPU_HZ / period
    x, wrate = audioconv.load_wav(path)
    x = x[int(start * wrate):]
    if seconds:
        x = x[:int(seconds * wrate)]
    x = audioconv.resample(x, wrate, rate)
    if even_out:
        x = audioconv.compress(x, rate)
    peak = np.max(np.abs(x)) if len(x) else 0
    if peak > 0:
        x = x / peak * 0.95
    return audioconv.ay_levels(np.clip(x * gain, -1, 1), True, rate)


def pack(levels):
    """Two levels a byte, high nibble first (an odd one out is followed by silence)."""
    lv = list(levels) + ([0] if len(levels) % 2 else [])
    return bytes((lv[i] << 4) | lv[i + 1] for i in range(0, len(lv), 2))


def write_preview(path, levels, period=PERIOD, rate=44100):
    """What the Mockingboard will play: each level held for its pass."""
    import wave

    import audioconv
    import numpy as np
    src = a2hdr.CPU_HZ / period
    idx = np.minimum((np.arange(int(len(levels) * rate / src)) * src / rate).astype(int), len(levels) - 1)
    y = audioconv.AY_LEVELS[np.asarray(levels)[idx]]
    y = ((y - y.mean()) * 30000).clip(-32767, 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(y.tobytes())


# ---- playing ----
def load_screens(path, fps, src_fps, seconds, dither="threshold", crop=False, invert=False):
    """The --video frames as hi-res screens (8192 bytes each, black and white)."""
    import numpy as np
    import imgconv
    import videoconv
    out = []
    for img in videoconv.load_frames(path, fps, src_fps, seconds):
        gray = np.array(imgconv.prepare(img, crop, invert), dtype=np.float32)
        out.append(bytes(videoconv.pack_screen(videoconv.to_bits(gray, dither))))
    if not out:
        sys.exit("%s: no frames" % path)
    return out


def player_image(slot, period=PERIOD):
    img = bytearray(open(os.path.join(ROOT, "narrate.bin"), "rb").read())
    img[SLOT_BYTE - ADDR] = slot
    img[PERIOD_ADDR - ADDR] = period - 2
    return bytes(img)


def stopper(sent=PREFILL):
    """Bytes that stop the player wherever it is, after `sent` bytes of the stream: zeros
    to finish the prefill if it isn't in yet (so the player starts), then silence and op 0
    (fetch the next op) until any picture op in progress has run out, then END ops (some
    land as speech: harmless)."""
    return b"\x00" * (max(0, PREFILL - sent) + 1200) + bytes([ops()["END"]]) * 400


def mark_parity(port, on=True):
    """12-bit bytes (mark parity, two stop bits) on, or back to plain 8N1. Mark parity needs
    the operating system's support (Linux has it); ValueError where it's missing."""
    import serial
    if on:
        port.parity, port.stopbits = serial.PARITY_MARK, serial.STOPBITS_TWO
    else:
        port.parity, port.stopbits = serial.PARITY_NONE, serial.STOPBITS_ONE


def play(port, stream, times, lead=1.0):
    """Send the stream at its send times (the player must just have been started). Call it
    straight after starting the player: from its first line, Ctrl-C (or any error) sends
    the stopper, so the card falls silent and the player returns to the receiver."""
    import time
    i, n = 0, len(stream)
    try:
        mark_parity(port)
        time.sleep(0.2)
        t0 = time.monotonic()
        while i < n:
            now = time.monotonic() - t0
            j = i
            while j < n and j - i < 512 and times[j] <= now + 0.004:
                j += 1          # (in pieces, so after Ctrl-C i says how much went)
            if j > i:
                port.write(stream[i:j])
                i = j
            else:
                time.sleep(min(0.002, max(0.0, times[i] - now - 0.002)))
    except BaseException:
        port.write(stopper(i))
        port.flush()
        raise
    finally:
        port.flush()
    end = t0 + times[-1] + 1.0 + lead + PREFILL * FRAME_BITS / port.baudrate
    while time.monotonic() < end:
        time.sleep(0.05)
    mark_parity(port, False)


def main():
    import argparse
    import sys
    import time

    import send
    ap = argparse.ArgumentParser(description="Narrated video: speech on a Mockingboard under a black-and-white "
                                 "hi-res picture, streamed through the Super Serial Card and played by the 6502.")
    ap.add_argument("wav", help="the speech (WAV)")
    ap.add_argument("--video", help="the picture: a folder of frames, an animated GIF or a video file (ffmpeg)")
    ap.add_argument("--fps", type=float, default=6.0, help="picture frames a second (default %(default)s)")
    ap.add_argument("--src-fps", type=float, help="frames a second in the --video folder or GIF (default: --fps)")
    ap.add_argument("--dither", choices=("atkinson", "ordered", "threshold"), default="threshold",
                    help="how grey becomes black and white (default threshold: line art changes least)")
    ap.add_argument("--crop", action="store_true", help="fill the screen, cutting the edges, rather than pad")
    ap.add_argument("--invert", action="store_true", help="swap black and white")
    ap.add_argument("--video-preview", help="write the picture as it will be shown to this GIF")
    ap.add_argument("--port", help="serial port to the Apple II (leave out to only convert)")
    ap.add_argument("--baud", type=int, default=a2hdr.DEFAULT_BAUD, help="line speed: 115200 (the only one fast enough)")
    ap.add_argument("--mockingboard", type=int, default=4, metavar="SLOT", help="the Mockingboard's slot (default 4)")
    ap.add_argument("--period", type=int, help="cycles per sample (default %d, %d with --video)" % (PERIOD, PICTURE_PERIOD))
    ap.add_argument("--start", type=float, default=0.0, help="seconds into the WAV to start")
    ap.add_argument("--seconds", type=float, help="how much to play")
    ap.add_argument("--gain", type=float, default=1.0, help="louder (above 1) or quieter, after evening out")
    ap.add_argument("--preview", help="write what the Mockingboard will play to this WAV")
    a = ap.parse_args()
    if a.period is None:
        a.period = PICTURE_PERIOD if a.video else PERIOD
    if not 1 <= a.mockingboard <= 7:
        sys.exit("--mockingboard: a slot, 1-7")
    if not min_period(a.baud) <= a.period <= 257:
        sys.exit("--period: %d-257 cycles (the player can't keep up with less)" % min_period(a.baud))
    if a.baud < 115200:
        sys.exit("narrate needs the line at 115200 baud: the speech alone takes about 3,500 bytes a second")
    rate = a2hdr.CPU_HZ / a.period
    lv = speech_levels(a.wav, a.period, a.gain, True, a.start, a.seconds)
    speech = pack(lv)
    first = None
    if a.video:
        screens = load_screens(a.video, a.fps, a.src_fps or a.fps, len(lv) / rate, a.dither, a.crop, a.invert)
        first = screens[0]
        pic, worst, cyc = picture_steps(screens[1:], a.fps, a.period, round(rate / a.fps), (first, first), baud=a.baud)
        print("%d frames at %g a second; %d picture bytes; %s; samples at most about %.0f cycles late"
              % (len(screens), a.fps, sum(1 for b in pic if b is not None),
                 "every frame on time" if worst <= 1 else "frames up to %.2f s late" % (worst / rate), cyc), file=sys.stderr)
        if len(pic) > len(lv):
            print("(the picture runs %.1f s past the speech)" % ((len(pic) - len(lv)) / rate), file=sys.stderr)
        steps = pad_to(pic, len(lv)) + end()
        if a.video_preview:
            shows = [k for k, st in enumerate(picture_steps.pacer.states) if st == "op_show"]
            times = [0.0] + [k / rate for k in shows] + [len(steps) / rate]
            import numpy as np
            import videoconv
            videoconv.write_preview(a.video_preview, [np.frombuffer(sc, dtype=np.uint8) for sc in screens[:len(shows) + 1]],
                                    [t1 - t0 for t0, t1 in zip(times, times[1:])])
            print("wrote %s" % a.video_preview, file=sys.stderr)
    else:
        steps = pad_to([], len(lv)) + end()
    stream, when = interleave(speech, steps)
    secs = len(steps) / rate
    times = send_times(when, a.baud, period=a.period)
    late = underrun(when, times, a.period, a.baud)
    print("%.1f s of speech, %d samples a second; stream %d bytes (%.0f a second); every byte in %.2f s ahead"
          % (secs, rate, len(stream), len(stream) / secs, -late), file=sys.stderr)
    if late > -0.05:
        sys.exit("the line can't carry this: too much picture for the speech (try a lower --fps)")
    peak = ring_peak(when, times, a.period, a.baud)
    if peak > RING_SIZE - 256:
        sys.exit("internal error: the ring would overflow (%d bytes waiting)" % peak)
    if a.preview:
        write_preview(a.preview, lv, a.period)
        print("wrote %s" % a.preview, file=sys.stderr)
    if not a.port:
        return
    port = send.open_port(a.port, a.baud)
    try:
        mark_parity(port)
        mark_parity(port, False)
    except ValueError:
        sys.exit("this computer's serial driver can't send mark parity, which narrate needs (Linux can)")
    port.reset_input_buffer()
    s = send.Sender(port)
    if first is not None:
        s.send_blob(first, 0x2000)              # both pages start with the first frame
        s.send_blob(first, 0x4000)
    s.send_blob(player_image(a.mockingboard, a.period), ADDR)
    started = s.finish(ADDR, probe=False)    # a probe's bytes would land in the ring
    print("playing" if started else send.PROBABLY_STARTED + "\nplaying", file=sys.stderr)
    play(port, stream, times)
    time.sleep(0.3)
    st = send.read_memory(port, LATE_ADDR, 4)
    late = st[0] + 256 * st[1] + 65536 * st[2]
    how = {0: "still running?", 1: "played to the end", 2: "stopped by a key", 3: "no slot"}.get(st[3], "status %d" % st[3])
    print("player: %s; %d of %d samples late" % (how, late, len(steps)), file=sys.stderr)


if __name__ == "__main__":
    main()
