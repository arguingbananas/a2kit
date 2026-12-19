"""Mockingboard music inside a video stream (video --music, runtime/mbvideo.s).

  1. music.py: YM (YM3, YM3b, YM5, YM6) and VGM (plain and gzipped) loading,
     rescaling to the Apple II's clock, the envelope shapes, the preview
  2. the ops (a2hdr): write ops round trip, the "MU" piece, walk_ops
  3. the planner (stream.plan_stream): music goes at its time or at the next
     place an op ends, never inside an op, after a page change or where the
     line must be quiet; without music the plan is unchanged
  4. video.bin + mbvideo.bin in py65 on the host's schedule, at 19200 and
     115200 (and bytes even closer together): every write reaches both AYs, in
     order, as it arrives; the picture is the same as without music; no bytes
     are lost; the card is silent at the end, and after a key press
  5. faults: damaged music ops, an op before the set-up, slot 0, no mbvideo
     in memory: the player recovers at the next frame and writes nowhere else
"""
import gzip
import os
import re
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np
from PIL import Image, ImageDraw
from py65.devices.mpu6502 import MPU
from py65.memory import ObservableMemory
import a2hdr
import music
import stream as host
import testlib
from testlib import expect, finish

ROOT = os.path.join(HERE, "..")
VIDEO = open(os.path.join(ROOT, "video.bin"), "rb").read()
MBV = open(os.path.join(ROOT, "mbvideo.bin"), "rb").read()
LABELS = {m.group(2): int(m.group(1), 16) for m in re.finditer(r"al ([0-9A-F]+) \.(\w+)", open(os.path.join(ROOT, "video.lbl")).read())}
tmp = testlib.tempdir()
CLK = 2000000


def per(f):
    return int(round(CLK / 16 / f))


def tune_frames(n=150):
    """An original test tune, as YM register frames at 50 Hz: an arpeggio, a bass line
    and a noise drum on the envelope (register 13 written only on the beats)."""
    out = []
    prog = [(57, (0, 3, 7)), (53, (0, 4, 7)), (48, (0, 4, 7)), (55, (0, 4, 7))]
    for i in range(n):
        root, ch = prog[(i // 50) % 4]
        r = [0] * 16
        a = per(440 * 2 ** ((root + 24 + ch[i % 3] - 69) / 12))
        b = per(440 * 2 ** ((root - 12 - 69) / 12))
        r[0], r[1], r[2], r[3] = a & 255, a >> 8, b & 255, b >> 8
        drum = i % 25 == 0
        r[6], r[7] = 6, 0b00011100 if drum else 0b00111100
        r[8], r[9], r[10] = 12 - (i % 25) // 3, 11, 16
        r[11], r[12], r[13] = 0x00, 0x08, 0 if drum else 0xFF
        out.append(r)
    return np.array(out, dtype=np.uint8)


def ym5(regs, interleaved=True, tag=b"YM5!", clock=CLK, rate=50):
    n = len(regs)
    hdr = tag + b"LeOnArD!" + struct.pack(">IIHIHIH", n, 1 if interleaved else 0, 0, clock, rate, 0, 0) + b"Tune\0a2kit tests\0\0"
    return hdr + (regs.T.tobytes() if interleaved else regs.tobytes()) + b"End!"


# ---------------------------------------------------------------- 1. music.py
print("--- 1. loading and converting tunes ---")
regs = tune_frames()
paths = {}
for name, data in (("t5.ym", ym5(regs)), ("t6.ym", ym5(regs, False, b"YM6!")),
                   ("t3.ym", b"YM3!" + regs[:, :14].T.tobytes()),
                   ("t3b.ym", b"YM3b" + regs[:, :14].T.tobytes() + struct.pack("<I", 0))):
    paths[name] = os.path.join(tmp, name)
    open(paths[name], "wb").write(data)
tunes = {k: music.load(p) for k, p in paths.items()}
ev = {k: t.events for k, t in tunes.items()}
expect(ev["t5.ym"] == ev["t6.ym"] == ev["t3.ym"] == ev["t3b.ym"], "YM3, YM3b, YM5 (interleaved) and YM6 (not) give the same events")
t5 = tunes["t5.ym"]
expect(t5.title == "Tune" and t5.author == "a2kit tests" and t5.clock == CLK, "YM5 title, author and clock read")
expect(abs(t5.seconds - 149 / 50) < 1e-9, "a YM frame lasts 1/50 s")
expect(sum(1 for _t, w in t5.events for r, _v in w if r == 13) == 6, "register 13 only where the tune writes it (not $FF)")

# a VGM file with the same writes, waits of 882 samples (1/50 s), gzipped as .vgz too
vgm = bytearray(0x100)
vgm[0:4] = b"Vgm "
struct.pack_into("<I", vgm, 0x08, 0x171)
struct.pack_into("<I", vgm, 0x34, 0x100 - 0x34)
struct.pack_into("<I", vgm, 0x74, CLK)
body = bytearray()
byframe = {round(t * 50): w for t, w in t5.events}
for i in range(len(regs)):
    for r, v in byframe.get(i, []):
        body += bytes([0xA0, r, v])
    if i < len(regs) - 1:
        body += b"\x63"
body += bytes([0xA0, 0x88, 5]) + b"\x66"         # a write to a second AY: ignored
open(os.path.join(tmp, "t.vgm"), "wb").write(bytes(vgm + body))
open(os.path.join(tmp, "t.vgz"), "wb").write(gzip.compress(bytes(vgm + body)))
tv = music.load(os.path.join(tmp, "t.vgm"))
tz = music.load(os.path.join(tmp, "t.vgz"))
expect([w for _t, w in tv.events if w] == [w for _t, w in t5.events if w], "VGM: the same writes as the YM file")
expect(all(abs(a[0] - b[0]) < 1e-9 for a, b in zip(tv.events, t5.events)), "VGM: at the same times")
expect(tz.events == tv.events and tv.clock == CLK, "VGZ (gzipped) reads the same")
half = bytearray(vgm + body)
half[0x79] = 0x10                       # a YM2149 with pin 26 low: the chip runs at half the clock
open(os.path.join(tmp, "half.vgm"), "wb").write(bytes(half))
expect(music.load(os.path.join(tmp, "half.vgm")).clock == CLK // 2, "VGM: a YM2149 with pin 26 low runs at half its clock")
vgz = gzip.compress(bytes(vgm + body))
for bad, what in ((b"\x05\x00-lh5-" + bytes(40), "LHA archive"), (b"RIFF0000WAVE", "not a tune"), (b"YM5!nope", "bad YM5"),
                  (vgz[:len(vgz) // 2], "cut-short VGZ"), (vgz[:10] + bytes(len(vgz) - 10), "damaged VGZ"),
                  (bytes(vgm) + b"\x61\x10", "VGM cut short in a wait"), (bytes(vgm) + b"\x67\x66\x00", "VGM cut short in a data block")):
    p = os.path.join(tmp, "bad.ym")
    open(p, "wb").write(bad)
    try:
        music.load(p)
        expect(False, "refuses: " + what)
    except music.MusicError as e:
        expect(("unpack it first" in str(e)) == (what == "LHA archive"), "refuses %s with the right message (%s)" % (what, e))
    except Exception as e:      # anything else would reach the user as a traceback
        expect(False, "refuses %s with a MusicError, not %r" % (what, e))

mev = music.mockingboard_events(t5)
f = music.MB_CLOCK / CLK
first = dict(mev[0][1])
expect(sorted(first) == list(range(14)), "the first event writes every register")
p0 = first[0] | first[1] << 8
expect(p0 == round((regs[0][0] | regs[0][1] << 8) * f), "tone periods rescaled to the Apple II's clock")
expect(first[11] | first[12] << 8 == round(0x800 * f) and first[6] == round(6 * f), "envelope and noise periods rescaled")
expect(mev[-1][1] == [(8, 0), (9, 0), (10, 0)], "it ends with the volumes at 0")
cut = music.mockingboard_events(t5, max_seconds=1.0)
expect(cut[-2][0] <= 1.0 and cut[-1][0] == 1.0, "--max-seconds cuts the tune there")
expect(all(0 <= v < 256 and 0 <= r < 14 for _t, w in mev for r, v in w), "every write is an AY register and a byte")
# a low note from a slow clock is clamped, not wrapped
lowt = music.Tune(250000, [(0.0, [(0, 0xFF), (1, 0x0F)])])
lw = dict(music.mockingboard_events(lowt, warn=False)[0][1])
expect(lw[0] | lw[1] << 8 == 0xFFF, "a period too long for 12 bits is clamped")

# envelope shapes against the datasheet's drawings (16 steps a ramp)
ref = {0: "d0", 4: "u0", 8: "dddd", 9: "d0", 10: "dudu", 11: "dH", 12: "uuuu", 13: "uH", 14: "udud", 15: "u0"}
ok = True
for shape, pat in ref.items():
    lv = list(music.env_level(shape, np.arange(64)))
    want = []
    for c in pat:
        want += {"d": list(range(15, -1, -1)), "u": list(range(16)), "0": [0] * 16, "H": [15] * 16}[c]
    want = (want + [want[-1]] * 64)[:64] if pat[-1] in "0H" else (want * 4)[:64]
    ok &= lv == want
expect(ok, "envelope shapes 0-15 as the datasheet draws them")
wav = music.render(mev, rate=22050)
seg = wav[:22050]
spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
fr = np.fft.rfftfreq(len(seg), 1 / 22050)
bass = music.MB_CLOCK / 16 / (first[2] | first[3] << 8)
near = lambda hz: spec[(fr > hz - 4) & (fr < hz + 4)].max()
expect(near(bass) > 20 * np.median(spec), "preview: the bass note is there (%.1f Hz)" % bass)
expect(np.abs(wav).max() <= 0.91 and abs(wav.mean()) < 1e-6, "preview normalised, no DC")
r = subprocess.run([sys.executable, os.path.join(HERE, "music.py"), paths["t5.ym"], "--preview", os.path.join(tmp, "p.wav")],
                   capture_output=True, text=True)
expect(r.returncode == 0 and os.path.getsize(os.path.join(tmp, "p.wav")) > 100000 and "3.0 s" in r.stdout, "music.py --preview runs")

# ---------------------------------------------------------------- 2. ops
print("--- 2. ops and the music piece ---")
ops = music.write_ops(mev)
expect(all(a2hdr.music_writes(op) == w for (_t0, op), (_t, w) in zip(ops, mev)), "music_op / music_writes round trip")
expect(all(b < 0x80 for _t, op in ops for b in op[1:]), "every byte after $7F is data (< $80)")
expect(len(music.write_ops([(0.0, [(1, 2)] * 300)])) == 3, "an event of 300 writes takes three ops")
blob = a2hdr.pack_music(5, ops)
fake = a2hdr.stream_header(a2hdr.TYPE_VIDEO, 1) + bytes([6]) + b"\x01\x00\xFE" + blob
expect(a2hdr.parse_music(fake) == (5, [(round(t, 6), op) for t, op in ops]), "the MU piece round trips")
try:
    a2hdr.parse_music(fake[:-3])
    expect(False, "a cut-short MU piece is refused")
except ValueError:
    pass
kinds = [k for k, _v, _i in a2hdr.walk_ops(b"\xFE" + a2hdr.mbinit_op(4) + ops[0][1] + b"\x02\x01\x01")]
expect(kinds == ["mark", "mbinit", "music", "run"], "walk_ops knows the two music ops")
expect(a2hdr.frame_audio_pages(ops[0][1] + a2hdr.mbinit_op(4)) == 0, "music ops aren't sound bursts")

# ---------------------------------------------------------------- the clip
FR = os.path.join(tmp, "frames")
os.makedirs(FR)
for i in range(24):
    x, y = 60 + abs(((i * 13) % 320) - 160), 50 + abs(((i * 7) % 180) - 90)
    im = Image.new("L", (280, 192), 20)
    d = ImageDraw.Draw(im)
    for rr in range(40, 0, -5):
        d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=int(255 * (1 - rr / 50)))
    im.convert("RGB").save(os.path.join(FR, "f%03d.png" % i))


def convert(baud, extra=()):
    out = os.path.join(tmp, "clip.a2v")
    r = subprocess.run([sys.executable, os.path.join(HERE, "videoconv.py"), FR, "-o", out, "--fps", "8", "--baud", str(baud), *extra],
                       capture_output=True, text=True)
    expect(r.returncode == 0, "videoconv %s: %s" % (" ".join(extra), r.stderr.strip()[-200:]))
    raw = open(out, "rb").read()
    fps, frames, _au = a2hdr.parse_stream(raw)
    return fps, frames, a2hdr.parse_music(raw), a2hdr.parse_preload(raw), r.stderr


# ---------------------------------------------------------------- 3. the planner
print("--- 3. where the music goes on the line ---")
fps, frames, mus, _pre, err = convert(115200, ("--music", paths["t5.ym"], "--mockingboard", "5"))
expect(mus is not None and mus[0] == 5, "the clip carries the music, slot 5")
expect("music:" in err and "Mockingboard in slot 5" in err, "videoconv reports the music")
fps0, frames0, mus0, _p, _e = convert(115200)
expect(mus0 is None, "no MU piece without --music")
expect(max(map(len, frames)) <= int(11520 / 8 * 0.95) - music.window_bytes(mus[1], 1 / 8), "frames leave room for the music")
sched, total = host.plan_stream(frames, fps, 115200, music=mus)
byte_t = 10 / 115200
kinds = [k for _t, _d, k in sched]
expect(kinds[:2] == ["preamble", "mbinit"] and kinds.count("music") == len(mus[1]), "set-up op first, then every music op once")
expect([d for _t, d, k in sched if k == "music"] == [op for _t, op in mus[1]], "music ops in order")
line = b"".join(d for _t, d, k in sched if k in ("frame", "rest"))
expect(line == b"".join(frames), "the picture's bytes are all there, in order")
# every music op lands where an op ends (or between frames), never after a page change
pos, ok, page = 0, True, 1
bounds = set()
acc = 0
for fr_ in frames:
    pts, page, _e = host.music_points(fr_, page)
    bounds |= {acc + p for p in pts} | {acc, acc + len(fr_)}
    acc += len(fr_)
for _t, d, k in sched:
    if k in ("frame", "rest"):
        pos += len(d)
    elif k == "music":
        ok &= pos in bounds
expect(ok, "music only where an op ends")
late = [t - due for (t, d, k), (due, _op) in zip([s for s in sched if s[2] == "music"], mus[1])]
expect(min(late) > -0.006 and max(late) < 0.006, "each music op within 6 ms of its time (%.1f to %.1f ms)" % (min(late) * 1000, max(late) * 1000))
# the line is never used twice: each piece starts after the last one ends
t_end, ok = 0.0, True
for t, d, _k in sched:
    ok &= t >= t_end - 1e-9
    t_end = max(t_end, t + len(d) * byte_t)
expect(ok, "pieces never overlap on the line")
s_plain, _ = host.plan_stream(frames0, fps0, 115200)
s_none, _ = host.plan_stream(frames0, fps0, 115200, music=None)
expect(s_plain == s_none, "no music: the plan is as before")

ffps, fframes, fmus, fpre, ferr = convert(115200, ("--flip", "--music", paths["t5.ym"]))
fsched, _ = host.plan_stream(fframes, ffps, 115200, mem=a2hdr.preload_mem(fpre), music=fmus)
pg, after_change = 1, set()
acc = 0
for fr_ in fframes:
    for kind, v, end in a2hdr.walk_ops(fr_):
        if kind == "mark" and v != pg:
            after_change.add(acc + end)
        if kind == "mark":
            pg = v
    acc += len(fr_)
def after_change_ok(sched_, after):
    """No music op is the next thing on the line after a page-changing mark."""
    pos, last_change, ok_ = 0, False, True
    for _t, d, k in sched_:
        if k in ("frame", "rest") and d:
            pos += len(d)
            last_change = pos in after
        elif k == "music":
            ok_ &= not last_change
            last_change = False
        elif d:
            last_change = False
    return ok_


expect(after_change_ok(fsched, after_change), "--flip: never straight after a frame start that changes page")
# frames that end on a page change (a --flip stream's last frame is one): music after them
# goes behind a $00 the player ignores, then the vertical-blank quiet time
pfr = [b"\xFE\x02\x01\x01", b"\xFB", b"\xFB\x02\x01\x01", b"\xFE"]
pmus = (5, [(k * 0.02, a2hdr.music_op([(8, k)])) for k in range(1, 40)])
psched, _ = host.plan_stream(pfr, 6, 115200, music=pmus)
expect(after_change_ok(psched, {5, 11}), "frames ending on a page change: no music straight after (planner)")
kinds_p = [k for _t, d, k in psched]
expect(kinds_p.count("pad") == 2 and [d for _t, d, k in psched if k == "music"] == [op for _t, op in pmus[1]],
       "a $00 after each frame that ends on a page change, then every music op in order")
flate = [t - due for (t, d, k), (due, _op) in zip([s for s in fsched if s[2] == "music"], fmus[1])]
expect(min(flate) > -0.03 and max(flate) < 0.03, "--flip: each music op within 30 ms of its time, either way (%.1f to %.1f ms)"
       % (min(flate) * 1000, max(flate) * 1000))
# never inside a quiet time: where the plan leaves the line quiet, music waits too
qmem, pg, acc, quiet_at = a2hdr.preload_mem(fpre), 1, 0, {}
for fr_ in fframes:
    c, pg = a2hdr.frame_waits(fr_, pg, qmem)
    for idx, w in c:
        quiet_at[acc + idx] = w
    acc += len(fr_)
pos, ok, t_end, lastk, n_after = 0, True, 0.0, None, 0
for t, d, k in fsched:
    if pos in quiet_at and k == "music" and lastk in ("frame", "rest"):     # the first piece after the quiet time
        ok &= t >= t_end + quiet_at[pos] - 1e-9
        n_after += 1
    if k in ("frame", "rest"):
        pos += len(d)
    if d or k != "rest":            # (an empty "rest" only marks the end of a quiet time for the sender)
        t_end, lastk = max(t_end, t + len(d) * byte_t), k
expect(ok and n_after > 5, "--flip: no music while the line must be quiet (%d ops straight after a quiet time)" % n_after)
# the sender: if the computer sends each picture piece 5 ms late, a music op still goes at its
# time, while a piece after a quiet time (an empty marker before a music op) keeps the whole gap
ok_m, ok_q, line_end = True, True, None
for (when, data, at), (_w, _d, k) in zip(host.send_times(fsched, 115200), fsched):
    go = at(0.0)
    if k == "music":
        ok_m &= abs(go - when) < 1e-9
    if k == "rest" and not data and at.gap:
        ok_q &= line_end is not None and go >= line_end + at.gap - 1e-9
    at.sent(go + (0.005 if k in ("frame", "rest") and data else 0.0))
    line_end = max(line_end or 0.0, go + (0.005 if k in ("frame", "rest") and data else 0.0)) + len(data) * byte_t
expect(ok_m, "send_times: a late picture piece doesn't hold up the music")
expect(ok_q, "send_times: the quiet time before a music op is kept whole when the piece before it went late")


# ---------------------------------------------------------------- 4. the 6502
ACIA_D, ACIA_S, KBD = 0xC0A8, 0xC0A9, 0xC000
START = 400_000


class Board:
    """A Mockingboard in `slot`: logs AY writes (cycle, chip, reg, value), resets,
    direction registers, and any other write in $C100-$C7FF."""
    def __init__(self, mem, mpu, slot):
        self.mpu, self.base = mpu, 0xC000 + 0x100 * slot
        self.ora, self.latch, self.ddr = [0, 0], [None, None], {}
        self.writes, self.resets, self.stray = [], [], []
        self.regs = [[0] * 16, [0] * 16]
        mem.subscribe_to_write(range(0xC100, 0xC800), self.store)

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
                if self.latch[chip] is not None and self.latch[chip] < 16:
                    self.regs[chip][self.latch[chip]] = self.ora[chip]
            elif v & 4 == 0:
                self.resets.append((self.mpu.processorCycles, chip))
                self.regs[chip] = [0] * 16
            elif v & 7 != 4:
                self.stray.append(addr)
        else:
            self.stray.append(addr)


def from_plan(sched, baud, spacing=None):
    out, byte_t = [], 10.0 / baud
    for t, data, _k in sched:
        for k, b in enumerate(data):
            out.append((b, START + int((t + (k + 1) * byte_t) * a2hdr.CPU_HZ)))
    if spacing:                     # bytes this many cycles apart, keeping the plan's quiet times
        out2, last = [], None
        for (b, at), prev in zip(out, [None] + out[:-1]):
            gap = at - prev[1] if prev else 0
            at2 = (last + spacing) if prev and gap < 2 * 10 / baud * a2hdr.CPU_HZ else (last + gap if prev else at)
            out2.append((b, int(at2)))
            last = at2
        out = out2
    return out


def run(items, slot=5, mbv=True, key_at=None, pre=None):
    mem = ObservableMemory()
    mpu = MPU(memory=mem)
    board = Board(mem, mpu, slot)
    st = {"i": 0, "full": False, "reg": 0, "over": 0}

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
            return 0x10 | (0x08 if st["full"] else 0)
        if a == ACIA_D:
            advance()
            st["full"] = False
            return st["reg"]
        if a == KBD:
            return 0xC1 if key_at is not None and mpu.processorCycles >= key_at else 0
        return 0
    mem.subscribe_to_read(range(0xC000, 0xC100), io)
    iow = []
    mem.subscribe_to_write(range(0xC000, 0xC100), lambda a, v: (iow.append(a), None)[1])
    for i, b in enumerate(VIDEO):
        mem[0x0E00 + i] = b
    if mbv:
        for i, b in enumerate(MBV):
            mem[a2hdr.MBVIDEO_ADDR + i] = b
    for a_, piece in (a2hdr.preload_pieces(pre) if pre else ()):
        for i, b in enumerate(piece):
            mem[a_ + i] = b
    for i, b in enumerate([0x20, 0x00, 0x0E, 0x00]):
        mem[0x0300 + i] = b
    before = list(mem._subject)
    mpu.pc, mpu.sp = 0x0300, 0xFF
    lost, n = False, 0
    while mpu.pc != 0x0303:
        if mpu.pc in (LABELS["lost"], LABELS["ctl"]):
            lost = True
        mpu.step()
        n += 1
        assert n < 40_000_000, "runaway"
    after = list(mem._subject)
    zones = [(0x2000, 0x5FFF), (0x0000, 0x01FF), (0x0300, 0x0303), (0x1300, 0x13FF), (0x1400, 0x15FF), (0x1700, 0x18FF),
             (0x0E00, 0x0FFF), (a2hdr.MBVIDEO_ADDR, a2hdr.MBVIDEO_ADDR + 0xFF)]
    stray = [a for a in range(0x10000) if before[a] != after[a] and not any(lo <= a <= hi for lo, hi in zones) and not 0xC000 <= a < 0xD000]
    code = [a for a in range(0x0E00, 0x1000) if before[a] != after[a] and a != LABELS["mbon"]]
    mbcode = [a for a in range(a2hdr.MBVIDEO_ADDR, a2hdr.MBVIDEO_ADDR + len(MBV)) if before[a] != after[a]]
    return dict(board=board, over=st["over"], lost=lost, stray=stray, code=code, mbcode=mbcode,
                screen=bytes(after[0x2000:0x6000]), iow=[a for a in iow if a not in (0xC0A9, 0xC0AA, 0xC0AB)], mem=after)


def expected_writes(sched, baud=115200):
    """(when its value byte has arrived, register, value) for each music write."""
    out, byte_t = [], 10.0 / baud
    for t, d, k in sched:
        if k == "music":
            out += [(t + (5 + 2 * j) * byte_t, r, v) for j, (r, v) in enumerate(a2hdr.music_writes(d))]
    return out


print("--- 4. the player on the host's schedule ---")
for baud, spacing in ((115200, None), (19200, None), (115200, 75)):
    fps_, frames_, mus_, pre_, _ = convert(baud, ("--music", paths["t5.ym"], "--mockingboard", "5"))
    fps0_, frames0_, _m, _p, _e = convert(baud)
    sch, _ = host.plan_stream(frames_, fps_, baud, music=mus_)
    sch0, _ = host.plan_stream(frames_, fps_, baud)
    tag = "%d baud%s" % (baud, ", bytes %d cycles apart" % spacing if spacing else "")
    r = run(from_plan(sch, baud, spacing))
    r0 = run(from_plan(sch0, baud, spacing))
    b = r["board"]
    want = expected_writes(sch, baud)
    left = [(reg, v) for _c, chip, reg, v in b.writes if chip == 0]
    right = [(reg, v) for _c, chip, reg, v in b.writes if chip == 1]
    expect(r["over"] == 0 and not r["lost"], "%s: no byte lost, never out of sync" % tag)
    expect(left == right == [(rr, v) for _t, rr, v in want], "%s: both AYs get every write, in order (%d)" % (tag, len(want)))
    pairs = [(c1 - c0) for (c0, ch0, *_), (c1, ch1, *_) in zip(b.writes[::2], b.writes[1::2])]
    expect(all(p == 4 for p in pairs), "%s: the right AY 4 cycles after the left" % tag)
    if not spacing:
        delay = [(c - START) / a2hdr.CPU_HZ - t for (c, *_), (t, *_x) in zip(b.writes[::2], want)]
        expect(min(delay) > 0 and max(delay) < 0.0005, "%s: each write lands as its value byte arrives (%.3f-%.3f ms after)"
               % (tag, min(delay) * 1000, max(delay) * 1000))
    expect(r["screen"] == r0["screen"], "%s: the picture is the same as without the music" % tag)
    expect(b.ddr == {(0, 3): 0xFF, (1, 3): 0xFF, (0, 2): 7, (1, 2): 7}, "%s: both VIAs' ports set up" % tag)
    expect([c for _c, c in b.resets] == [0, 1, 0, 1], "%s: both AYs reset at the set-up and again at the end" % tag)
    expect(b.regs == [[0] * 16, [0] * 16], "%s: silent at the end" % tag)
    expect(not b.stray and not r["iow"] and not r["stray"] and not r["code"], "%s: no other writes (I/O, memory, the player's code)" % tag)
    expect(sorted(set(r["mbcode"])) and all(r["mem"][a] == 0xC5 for a in r["mbcode"]), "%s: mbvideo patched with slot 5 only" % tag)

# --flip with preloaded blocks, at 115200
fps_, frames_, mus_, pre_, _ = convert(115200, ("--flip", "--preload", "--music", paths["t5.ym"]))
mem_ = a2hdr.preload_mem(pre_)
sch, _ = host.plan_stream(frames_, fps_, 115200, mem=bytearray(mem_), music=mus_)
sch0, _ = host.plan_stream(frames_, fps_, 115200, mem=bytearray(mem_))
r = run(from_plan(sch, 115200), slot=4, pre=pre_)
r0 = run(from_plan(sch0, 115200), slot=4, pre=pre_)
want = expected_writes(sch)
left = [(reg, v) for _c, chip, reg, v in r["board"].writes if chip == 0]
expect(r["over"] == 0 and not r["lost"], "--flip: no byte lost, never out of sync")
expect(left == [(rr, v) for _t, rr, v in want], "--flip: every write, in order")
expect(r["screen"] == r0["screen"], "--flip: the picture is the same as without the music")

# a key press ends it, silent
sch, _ = host.plan_stream(frames, fps, 115200, music=mus)
items = from_plan(sch, 115200)
r = run(items, key_at=items[len(items) // 2][1])
expect(r["board"].regs == [[0] * 16, [0] * 16] and len(r["board"].resets) == 4, "a key press stops the player and silences the card")
# the computer stops part way (Ctrl-C): stream.stop_player's three end marks, 30 ms apart,
# end the player wherever it was (cut at several places, inside ops too), and the card goes silent
class FakePort:
    def __init__(self):
        self.out = []

    def write(self, d):
        self.out.append(bytes(d))

    def flush(self):
        pass


fp = FakePort()
host.stop_player(fp)
expect(fp.out == [host.END] * 3, "stop_player sends the end mark three times")
ok = True
for frac in (0.3, 0.5, 0.71):
    cut = items[:int(len(items) * frac)]
    t = cut[-1][1]
    for _ in range(3):
        t += int(0.03 * a2hdr.CPU_HZ)
        cut += [(0x80, t), (0x80, t + 87)]
    r = run(cut)
    ok &= r["board"].regs == [[0] * 16, [0] * 16] and len(r["board"].resets) == 4 and r["over"] == 0
expect(ok, "a stream cut part way, then stop_player's end marks: the player returns and the card is silent")
# a stream without music doesn't touch the card
r = run(from_plan(host.plan_stream(frames0, fps0, 115200)[0], 115200))
expect(not r["board"].writes and not r["board"].resets and not r["board"].ddr, "a stream without music never touches the card")

# ---------------------------------------------------------------- 5. faults
print("--- 5. faults ---")
base = host.plan_stream(frames, fps, 115200, music=mus)[0]


def with_change(fn):
    s = [list(p) for p in base]
    fn(s)
    return run(from_plan([(t, bytes(d), k) for t, d, k in s], 115200))


mi = [i for i, p in enumerate(base) if p[2] == "music"]
cases = {
    "a control byte for a value": lambda s: s[mi[3]].__setitem__(1, s[mi[3]][1][:4] + b"\xFE" + s[mi[3]][1][5:]),
    "a control byte for a register": lambda s: s[mi[0]].__setitem__(1, s[mi[0]][1][:5] + b"\xFE" + s[mi[0]][1][6:]),     # (its 2nd write)
    "a music op's check byte wrong": lambda s: s[mi[4]].__setitem__(1, s[mi[4]][1][:2] + bytes([s[mi[4]][1][2] ^ 1]) + s[mi[4]][1][3:]),
    "a music op cut short": lambda s: s[mi[5]].__setitem__(1, s[mi[5]][1][:-1]),
    "slot 0 in the set-up op": lambda s: s[1].__setitem__(1, a2hdr.mbinit_op(0)),
    "no set-up op": lambda s: s[1].__setitem__(1, b""),
    "the set-up op's check byte wrong": lambda s: s[1].__setitem__(1, bytes([0x7F, 5, 5 ^ 0x1E ^ 1])),
}
nomusic = run(from_plan(host.plan_stream(frames, fps, 115200)[0], 115200))["screen"]
for what, fn in cases.items():
    r = with_change(fn)
    b = r["board"]
    if what in ("no set-up op", "the set-up op's check byte wrong"):
        expect(r["screen"] == nomusic, "%s: the music ops are passed over, the picture is whole" % what)
    if what != "no set-up op":
        expect(r["lost"], "%s: the player notices" % what)
    expect(not b.stray and not r["stray"] and not r["code"] and not r["iow"], "%s: no write outside the card's slot" % what)
    expect(r["over"] == 0, "%s: no overrun" % what)
    if what in ("slot 0 in the set-up op", "no set-up op", "the set-up op's check byte wrong"):
        expect(not b.writes and not b.ddr, "%s: the card is never touched" % what)
    else:
        expect(b.regs == [[0] * 16, [0] * 16], "%s: still silent at the end" % what)
r = run(from_plan(base, 115200), mbv=False)
expect(r["lost"] and not r["board"].writes and not r["board"].ddr and not r["stray"], "no mbvideo in memory: the set-up op is refused, nothing called")
# the page-change frames above, on the 6502: every write, nothing lost
r = run(from_plan(psched, 115200))
pw = [(reg, v) for _c, chip, reg, v in r["board"].writes if chip == 0]
expect(not r["lost"] and r["over"] == 0 and pw == [w for _t, op in pmus[1] for w in a2hdr.music_writes(op)],
       "frames ending on a page change: every music write arrives, nothing lost (6502)")
r = run(from_plan(base, 115200), slot=4)        # the clip says slot 5: a card in 4 hears nothing
expect(not r["board"].writes and all(a & 0xFF00 == 0xC500 for a in r["board"].stray), "slot 5's writes go only to slot 5")

finish("test_music")
