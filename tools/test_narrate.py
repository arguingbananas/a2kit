#!/usr/bin/env python3
"""Tests for the narrated-video player (runtime/narrate.s) and its planner (tools/narrate.py),
in the py65 simulator with a model of the Mockingboard (AY writes, VIA 1 timer 1) and of the
Super Serial Card (one byte held; a second arriving before it is read is an overrun)."""
import os
import sys

from py65.devices.mpu6502 import MPU
from py65.memory import ObservableMemory

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import a2hdr          # noqa: E402
import narrate as nr  # noqa: E402
from testlib import expect, finish  # noqa: E402

ROOT = nr.ROOT
BIN = open(os.path.join(ROOT, "narrate.bin"), "rb").read()
LB = nr.labels()
ACIA_D, ACIA_S, KBD = 0xC0A8, 0xC0A9, 0xC000
START = 50_000                  # cycle the first byte arrives


class Board:
    """A Mockingboard in `slot`: AY writes (cycle, chip, reg, value), resets, and VIA 1's
    timer 1 running free (the flag sets every PERIOD cycles after T1C-H is written; reading
    T1C-L clears it)."""
    def __init__(self, mem, mpu, slot):
        self.mpu, self.base = mpu, 0xC000 + 0x100 * slot
        self.ora, self.latch, self.ddr = [0, 0], [None, None], {}
        self.writes, self.resets, self.stray = [], [], []
        self.t1l, self.t1_first, self.t1_period, self.t1_clear = [0, 0], [None, None], [None, None], -1
        self.acr, self.ier = [None, None], [None, None]
        mem.subscribe_to_write(range(0xC100, 0xC800), self.store)
        mem.subscribe_to_read(range(0xC100, 0xC800), self.load)

    def flag(self):
        now, first, per = self.mpu.processorCycles, self.t1_first[0], self.t1_period[0]
        if first is None or now < first:
            return False
        last = first + (now - first) // per * per
        return last > self.t1_clear

    def counter(self, chip):
        """Timer 1's count: down from the latch to 0, then (one cycle at $FFFF) reloaded."""
        now, first, per = self.mpu.processorCycles, self.t1_first[chip], self.t1_period[chip]
        if first is None:
            return 0xFF
        left = (first - now) % per            # cycles to the next time out
        return (left - 1) & 0xFF if left else 0xFF

    def load(self, addr):
        if addr & 0xFF00 != self.base:
            self.stray.append(addr)
            return 0
        reg = addr & 0xFF
        if reg == 0x0D:
            return 0x40 if self.flag() else 0
        if reg == 0x04:
            self.t1_clear = self.mpu.processorCycles
            return self.counter(0)
        if reg == 0x84:
            return self.counter(1)
        return 0

    def store(self, addr, v):
        if addr & 0xFF00 != self.base:
            self.stray.append(addr)
            return
        chip, reg = (addr >> 7) & 1, addr & 0x7F
        if reg == 1:
            self.ora[chip] = v
        elif reg in (2, 3):
            self.ddr[(chip, reg)] = v
        elif reg == 0:
            if v & 7 == 7:
                self.latch[chip] = self.ora[chip]
            elif v & 7 == 6:
                self.writes.append((self.mpu.processorCycles, chip, self.latch[chip], self.ora[chip]))
            elif v & 4 == 0:
                self.resets.append((self.mpu.processorCycles, chip))
            elif v & 7 != 4:
                self.stray.append(addr)
        elif reg == 6:
            self.t1l[chip] = v
        elif reg == 5:
            self.t1_period[chip] = self.t1l[chip] + (v << 8) + 2
            self.t1_first[chip] = self.mpu.processorCycles + self.t1_period[chip]
        elif reg == 0x0B:
            self.acr[chip] = v
        elif reg == 0x0E:
            self.ier[chip] = v
        else:
            self.stray.append(addr)


def arrivals(stream, times, bits=nr.FRAME_BITS):
    """(byte, cycle it is in the 6551) for a send schedule in seconds (a byte is in once its
    stop bit, here the mark parity bit, has come: 10 bits after it starts)."""
    byte_t = 10 / 115200
    return [(b, START + int((t + byte_t) * a2hdr.CPU_HZ)) for b, t in zip(stream, times)]


def run(items, slot=5, key_at=None, max_cycles=60_000_000, period=None, pages=None):
    mem = ObservableMemory()
    mpu = MPU(memory=mem)
    board = Board(mem, mpu, slot)
    st = {"i": 0, "full": False, "reg": 0, "over": 0, "polls": [], "shows": [], "strobed": False}

    def advance():
        while st["i"] < len(items) and mpu.processorCycles >= items[st["i"]][1]:
            if st["full"]:
                st["over"] += 1
            else:
                st["reg"], st["full"] = items[st["i"]][0], True
            st["i"] += 1

    def io(a):
        if a == ACIA_S:
            advance()
            st["polls"].append(mpu.processorCycles)
            return 0x10 | (0x08 if st["full"] else 0)
        if a == ACIA_D:
            advance()
            st["full"] = False
            return st["reg"]
        if a == KBD:
            return 0xC1 if key_at is not None and mpu.processorCycles >= key_at and not st["strobed"] else 0
        if a == 0xC010 and key_at is not None and mpu.processorCycles >= key_at:
            st["strobed"] = True
        if a in (0xC054, 0xC055):
            st["shows"].append((mpu.processorCycles, a - 0xC053))
        return 0
    mem.subscribe_to_read(range(0xC000, 0xC100), io)
    soft = []
    mem.subscribe_to_write(range(0xC000, 0xC100), lambda a, v: (soft.append(a), None)[1])
    for i, b in enumerate(BIN):
        mem[nr.ADDR + i] = b
    mem[nr.SLOT_BYTE] = slot
    if period:
        mem[nr.PERIOD_ADDR] = period - 2
    for i, b in enumerate([0x20, 0x00, 0x0C, 0x00]):
        mem[0x0300 + i] = b
    for base, img in zip((0x2000, 0x4000), pages or ()):
        for i, b in enumerate(img):
            mem[base + i] = b
    before = list(mem._subject)
    mpu.pc, mpu.sp = 0x0300, 0xFF
    runaway = False
    while mpu.pc != 0x0303:
        mpu.step()
        if mpu.processorCycles >= max_cycles:
            runaway = True
            break
    after = list(mem._subject)
    zones = [(0x0000, 0x01FF), (0x0300, 0x0303), (0x0C00, 0x1FFF), (0x2000, 0x5FFF), (0x8000, 0xBFFF)]
    stray = [a for a in range(0x10000) if before[a] != after[a] and not any(lo <= a <= hi for lo, hi in zones)
             and not 0xC000 <= a < 0xD000]
    code = [a for a in range(nr.ADDR, nr.ADDR + len(BIN)) if before[a] != after[a]]
    return dict(board=board, over=st["over"], polls=st["polls"], mem=after, stray=stray, code=code,
                late=after[nr.LATE_ADDR] + 256 * after[nr.LATE_ADDR + 1] + 65536 * after[nr.LATE_ADDR + 2],
                status=after[nr.STATUS_ADDR],
                carry=mpu.p & 1, zp=after[0x06:0x10], runaway=runaway, pc=mpu.pc, got=st["i"], shows=st["shows"],
                cycles=mpu.processorCycles)


def lateness(board, vol):
    """Cycles from each pass's timer tick to its sample write (0-6 on time: the write code takes 15, the wait up to 6 more)."""
    first, per = board.t1_first[0], board.t1_period[0]
    assert per
    return [(c - first) % per - 15 for c, _v in vol]


def nibbles(data):
    return [(b >> 4, b & 15) for b in data]


def gap(board):
    """Cycles from the first level to the second one, on average"""
    w = [x[0] for x in board.writes if x[1] == 0 and x[2] in (8, 9)]
    return sum(q - p for p, q in zip(w[::2], w[1::2])) / (len(w) // 2)


def samples(board):
    """Each sample as (cycle, (first level, second level)), and whether every first one went to the
    channel the second one before it was on, and every second one to the other, GAP cycles later."""
    w = [x for x in board.writes if x[1] == 0 and x[2] in (8, 9)]
    pairs = list(zip(w[::2], w[1::2]))
    turns = all(p[2] == 8 + k % 2 and q[2] == 9 - k % 2 and 47 <= q[0] - p[0] <= 76 for k, (p, q) in enumerate(pairs))
    return [(p[0], (p[3], q[3])) for p, q in pairs], turns and len(w) % 2 == 0


# ---------------------------------------------------------------------------
print("--- 1. speech and the line ---")
import random  # noqa: E402
rng = random.Random(7)
n_pass = 9000                                   # about 1.1 s of play
speech = bytes(rng.randrange(256) for _ in range(n_pass + 10))
pic = nr.pad_to([], n_pass) + nr.end()
stream, when = nr.interleave(speech, pic)
# lead of 3 s: the line runs flat out the whole time (12-bit bytes, 106 cycles apart): the worst case
times = nr.send_times(when, lead=3.0)
gaps = [b - a for a, b in zip(times, times[1:])]
expect(max(gaps) < 12.5 / 115200, "test set-up: the line never rests")
r = run(arrivals(stream, times))
b = r["board"]
expect(r["status"] == 1 and r["carry"] == 0, "the picture's END stops it, carry clear")
expect(r["over"] == 0, "no byte lost with the line flat out (%d overruns)" % r["over"])
vol, turns = samples(b)
expect(len(vol) == len(pic), "one sample per pass (%d of %d)" % (len(vol), len(pic)))
expect(turns, "two levels a sample, 47-76 cycles apart, the two channels taking turns")
expect(abs(gap(b) - nr.GAP) < 12, "and on average about what the conversion counts on (%.0f, %d)" % (gap(b), nr.GAP))
expect([v for _c, v in vol] == ([(0, 0)] + nibbles(speech))[:len(vol)], "the samples, in order (the first pass plays 0)")
off = lateness(b, vol)
expect(min(off) >= 0 and max(off) <= 50, "each sample at its time or up to 50 cycles late (%d to %d)" % (min(off), max(off)))
expect(sum(1 for o in off if o > 6) < len(off) / 50, "fewer than 2%% more than 6 cycles late, line flat out (%d)" % sum(1 for o in off if o > 6))
expect(abs((vol[-1][0] - vol[1][0]) / (len(vol) - 2) - nr.PERIOD) < 0.01, "on average exactly one period: no tick lost")
pg = [q - p for p, q in zip(r["polls"], r["polls"][1:])]
expect(max(pg) <= 98, "the serial card polled every 98 cycles or sooner: a byte is taken 8 later, a 12-bit byte lasts 106 (longest %d)" % max(pg))
expect(r["zp"][0] == 0 and r["mem"][LB["vstep"] + 2] == LB["vfetch"] >> 8, "set-up as planned (ring read page low byte 0)")
expect(b.acr == [0x40, 0x40] and b.ier == [0x7F, 0x7F] and b.t1_period == [nr.PERIOD] * 2,
       "both VIAs' timer 1 free running at the period, VIA interrupts off")
expect(b.t1_first[1] - b.t1_first[0] == 4, "VIA 2's timer 4 cycles behind VIA 1's")
expect(b.ddr == {(0, 3): 0xFF, (1, 3): 0xFF, (0, 2): 7, (1, 2): 7}, "both VIAs' ports set")
expect(not b.stray and not r["stray"], "no stray writes")

print("--- 2. picture steps, at the usual lead ---")
scr = bytes(rng.randrange(128) for _ in range(300))
pic = (nr.at(0x2100) + nr.copy(scr[:200]) + nr.at(0x4005) + nr.copy(scr[200:])
       + nr.at(0x2300) + nr.fill(256, 0x7F) + nr.skip(10) + nr.fill(5, 0x2A) + nr.show(2) + nr.wait(3) + nr.show(1))
pic = nr.pad_to(pic, 8600) + nr.end()
speech2 = bytes(rng.randrange(256) for _ in range(len(pic)))
stream, when = nr.interleave(speech2, pic)
times = nr.send_times(when)                 # 1 s lead: flat out only while it builds
r = run(arrivals(stream, times))
m = r["mem"]
expect(r["status"] == 1 and r["over"] == 0, "plays to the end, nothing lost")
expect(bytes(m[0x2100:0x21C8]) == scr[:200] and bytes(m[0x4005:0x4069]) == scr[200:], "COPY puts the bytes where AT said")
expect(bytes(m[0x2300:0x2400]) == b"\x7F" * 256 and bytes(m[0x240A:0x240F]) == b"\x2A" * 5
       and m[0x2400:0x240A] == [0] * 10 and m[0x240F] == 0, "FILL of 256 and of 5, SKIP between")
vol = [v for _c, v in samples(r["board"])[0]]
expect(vol == ([(0, 0)] + nibbles(speech2))[:len(pic)], "every sample, with the picture drawn alongside")
off = lateness(r["board"], samples(r["board"])[0])
print("note: lateness at the usual lead: %d passes more than 6 cycles late of %d, at most %d" % (sum(1 for o in off if o > 6), len(off), max(off)))
expect(r["late"] < len(off), "(the player's late count is kept)")      # the line is flat out and nearly
# every step copies here, more than a pass has room for: samples run late (lateness is checked
# where the load is one the planner allows, in section 1); nothing may be lost or drawn wrong
expect(set(r["board"].resets) and r["board"].resets[-2:][0][1] == 0, "both AYs reset at the end (silent)")

print("--- 3. a key stops it ---")
pic = nr.pad_to([], 14000) + nr.end()
stream, when = nr.interleave(speech, pic)
items = arrivals(stream, nr.send_times(when))
r = run(items, key_at=START + 1_000_000)
expect(r["status"] == 2 and r["carry"] == 0, "a key: stops, carry clear")
expect(len(r["board"].resets) == 4, "both AYs reset at the start and when it stops")
expect(r["got"] == len(items) and r["over"] == 0, "after a key, it swallows the rest of the stream (%d of %d)" % (r["got"], len(items)))
quiet_at = r["board"].resets[-1][0]
expect(r["cycles"] - max(quiet_at, items[-1][1]) > 250_000, "and returns only after the line has been quiet a while")
r = run(items, key_at=0)
expect(r["status"] == 1, "a key pressed before it starts is ignored: plays to the end")
r = run(items, slot=0)
expect(r["status"] == 3 and not r["board"].writes, "slot 0: does nothing")
# Ctrl-C on the computer: the stream stops part way and the stopper follows (once the
# player has started, and once before its prefill was in)
pic = nr.pad_to([], 40000) + nr.end()
stream, when = nr.interleave(bytes(rng.randrange(256) for _ in range(40001)), pic)
items = arrivals(stream, nr.send_times(when))
bt = int(nr.FRAME_BITS / 115200 * a2hdr.CPU_HZ)
for cut in (nr.PREFILL + 3000, 3000):
    tail = nr.stopper(cut)
    r = run(items[:cut] + [(b, items[cut][1] + (i + 1) * bt) for i, b in enumerate(tail)])
    expect(r["status"] == 1 and r["carry"] == 0 and r["over"] == 0 and r["got"] == cut + len(tail) and not r["stray"],
           "Ctrl-C after %d bytes: the stopper ends the player, every byte taken, no stray writes (%d %d %d of %d)"
           % (cut, r["status"], r["over"], r["got"], cut + len(tail)))
r = run(items[:3000] + [(b, items[3000][1] + (i + 1) * bt) for i, b in enumerate(nr.stopper(nr.PREFILL))],
        max_cycles=20_000_000)
expect(r["status"] == 0, "(without the prefill's zeros it would still be waiting: the test can tell)")

print("--- 4. frames: drawn on the hidden page, shown on time ---")
import imgconv  # noqa: E402


def scene(k):
    """280x192 bits: a bar sweeping right, a solid box growing, and a fixed line."""
    bits = [[0] * 280 for _ in range(192)]
    for y in range(40, 60):
        for x in range(10 + 25 * k, 40 + 25 * k):
            bits[y][x % 280] = 1
    for y in range(100, 100 + 8 * k):
        for x in range(100, 180):
            bits[y][x] = 1
    for x in range(280):
        bits[180][x] = 1
    return imgconv.to_hgr(bits)


title = scene(0)
screens = [scene(k) for k in range(1, 8)]
fps, P4 = 5, nr.PICTURE_PERIOD
rate4 = a2hdr.CPU_HZ / P4
steps, worst, cyc = nr.picture_steps(screens, fps, period=P4, start_pass=800, first=(title, title))
expect(worst == 0, "every frame drawn in time (worst %d passes late)" % worst)
expect(cyc <= nr.LIMIT + 1, "the planner keeps its limit (%.0f cycles)" % cyc)
planned = [k for k, st in enumerate(nr.picture_steps.pacer.states) if st == "op_show"]
expect(len(nr.picture_steps.pacer.states) == len(steps) and len(planned) == len(screens),
       "the plan's states give one page change a frame (as --video-preview times them)")
steps = nr.pad_to(steps, len(steps) + 50) + nr.end()
speech4 = bytes(rng.randrange(256) for _ in range(len(steps)))
stream, when = nr.interleave(speech4, steps)
times = nr.send_times(when, period=P4)
expect(nr.underrun(when, times, P4) < -0.2, "every byte in the ring 0.2 s before it is read (%.2f)" % nr.underrun(when, times, P4))
r = run(arrivals(stream, times), pages=(title, title), period=P4)
m = r["mem"]
expect(r["status"] == 1 and r["over"] == 0, "plays to the end, nothing lost")
same = lambda a, b: all(a[i] == b[i] for i in range(0x2000) if i not in nr.HOLES)   # noqa: E731
expect(same(m[0x4000:0x6000], screens[-1]) and same(m[0x2000:0x4000], screens[-2]),
       "each page holds the last frame drawn on it")
vol = [c for c, _v in samples(r["board"])[0]]
shows = [(c, pg) for c, pg in r["shows"] if c > vol[0]]      # (not the player's own at set-up)
expect([pg for _c, pg in shows] == [2, 1] * 3 + [2], "pages shown in turn (2, 1, 2, ...)")
when_pass = [sum(1 for c in vol if c <= sc) - 1 for sc, _pg in shows]
due = [800 + round(i * rate4 / fps) for i in range(len(screens))]
expect(all(0 <= w - d <= 1 for w, d in zip(when_pass, due)), "each page change in the pass planned, or the next (%s vs %s)"
       % (when_pass[:3], due[:3]))
expect(all(0 <= w - p <= 1 for w, p in zip(when_pass, planned)), "and where the preview puts them (%s vs %s)"
       % (when_pass[:3], planned[:3]))
off = lateness(r["board"], [(c, 0) for c in vol])
# The planner's model is a bound on the average arrivals; one pass can get a byte more than
# its share (17 cycles), the wait's own jitter is up to 6 more, and once every 256 bytes read
# the ring's next page takes about 50 (the planner leaves that out).
over = [o for o in off if o > nr.LIMIT + 17 + 7]
print("note: frames: %d samples more than 6 cycles late of %d, at most %d" % (sum(1 for o in off if o > 6), len(off), max(off)))
expect(len(over) <= len(off) // 256 and max(off) <= nr.LIMIT + 17 + 7 + 50,
       "samples within the planner's limit, a byte and the jitter, but for the page changes (%d over, most %d)"
       % (len(over), max(off)))
expect(abs((vol[-1] - vol[0]) / (len(vol) - 1) - P4) < 0.05, "samples on average one period apart: none lost")

print("--- 5. the planner's costs match the player ---")
L5 = nr.labels()
inv5 = {}
for k5, v5 in L5.items():
    inv5.setdefault(v5, k5)
gos = []
_step = MPU.step


def _watch(self):
    if self.pc == L5["go"]:
        gos.append((self.processorCycles, inv5.get(self.memory[L5["vstep"] + 1] | self.memory[L5["vstep"] + 2] << 8, "?")))
    return _step(self)


steps = nr.at(0x2000)
for _ in range(12):
    steps += (nr.copy([rng.randrange(256) for _ in range(40)]) + nr.fill(30, 0x55)
              + nr.put([(rng.randrange(1, 100), rng.randrange(256)) for _ in range(30)]) + nr.skip(9)
              + nr.wait(20) + nr.nop() + nr.show(1) + nr.show(2) + nr.at(0x2100))
steps += nr.end()
speech5 = bytes(rng.randrange(256) for _ in range(len(steps)))
stream, when = nr.interleave(speech5, steps)
MPU.step = _watch
try:
    r = run(arrivals(stream, nr.send_times(when, lead=100)), period=60)   # every pass late; all in the ring first
finally:
    MPU.step = _step
seen = {}
for (c0, s0), (c1, _s) in zip(gos, gos[1:]):
    seen.setdefault("op_show" if s0.startswith("op_show") else s0, []).append(c1 - c0)
bad5 = []
for st5, cs in seen.items():
    usual = max(set(cs), key=cs.count)
    if st5 in nr.COST and not usual <= nr.COST[st5] <= usual + 4:
        bad5.append((st5, usual, nr.COST[st5]))
expect(len(seen) >= 16 and not bad5, "COST matches the player, late passes with nothing arriving (%s)" % bad5)

# A picture that is busy for minutes: a drawing pass takes 2 bytes, and the line brings a little less.
rng2 = random.Random(8)
scr, scrs = bytearray(0x2000), []
for _ in range(600):
    for _ in range(300):
        scr[rng2.randrange(0x2000)] = rng2.randrange(256)
    scrs.append(bytes(scr))
long_steps, worst, _ = nr.picture_steps(scrs, 5, nr.PICTURE_PERIOD, 0)
_, when = nr.interleave(bytes(len(long_steps) + 1), long_steps + nr.end())
ahead = -nr.underrun(when, nr.send_times(when, period=nr.PICTURE_PERIOD), nr.PICTURE_PERIOD)
expect(worst > 1 and ahead > 0.3, "two minutes of a picture that is too busy: frames late, but every byte early (%.2f s)" % ahead)
print("--- 6. a long stream: the ring wraps with a busy picture ---")
# (19 Dec: the prefill went out a byte at a time "a second before its pass", so the player
# started seconds late and the host overran the ring once the picture got busy)
P6 = nr.PICTURE_PERIOD
rate6 = a2hdr.CPU_HZ / P6
quiet = int(5 * rate6)
steps = nr.pad_to([], quiet)
while len(steps) < quiet + int(4 * rate6):
    steps += nr.at(0x2000 + rng.randrange(0x1F00)) + nr.copy([rng.randrange(256) for _ in range(200)]) + nr.wait(60)
steps += nr.end()
speech6 = bytes(rng.randrange(256) for _ in range(len(steps)))
stream, when = nr.interleave(speech6, steps)
times = nr.send_times(when, period=P6)
expect(times[nr.PREFILL - 1] <= nr.PREFILL * nr.FRAME_BITS / 115200 + 1e-9, "the prefill goes out at once")
peak = nr.ring_peak(when, times, P6)
expect(len(stream) > 2 * nr.RING_SIZE and peak <= nr.RING_SIZE - 256, "the ring never overfills (%d bytes at most)" % peak)
r = run(arrivals(stream, times), period=P6, max_cycles=int(len(steps) * P6 * 1.05 + 4e6))
expect(r["status"] == 1 and r["over"] == 0 and not r["stray"], "plays to the end, nothing lost, no stray writes (%d, %d, %s, %s)" % (r["status"], r["over"], r["stray"][:3], r["runaway"]))
got = [v for _c, v in samples(r["board"])[0]]
expect(got[:len(steps)] == ([(0, 0)] + nibbles(speech6))[:min(len(got), len(steps))] and len(got) >= len(steps),
       "every sample right, across the ring's wraps")

print("--- 7. the shortest period ---")
mp = nr.min_period()
expect(mp <= nr.PERIOD < nr.PICTURE_PERIOD, "the default periods are allowed (shortest %d)" % mp)
idle = nr.COST["s_wait"] + nr.ARRIVE * nr.line_per_pass(mp)
expect(idle < mp and nr.COST["s_wait"] + nr.ARRIVE * nr.line_per_pass(mp - 8) + 8 > mp - 8,
       "below it an idle pass leaves no room to win lateness back (%.0f cycles at %d)" % (idle, mp))

finish("test_narrate")
