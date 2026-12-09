"""End-to-end video test. Synthetic animation -> videoconv -> reference decoder
and the real video.bin in a py65 6502 with a UART model (one byte every 532
cycles at 19200 baud, counting overruns).
  1. video only: screen must equal the encoder's model; stress at higher rates
  2. with speaker audio bursts: clicks decode back to the source samples
  2b. the same at 115200 baud, plus how much faster bytes could come
  3. fault injection: dropped / corrupted / inserted bytes must cost at most
     one frame of damage, never write outside $2000-$3FFF, and never read
     audio from outside $6000-$BFFF or the language card; plus boundary cases for both limits
  4. scrub heals what a fault leaves behind
  5. page flipping (--flip): every frame drawn on the hidden page, then shown;
     the same speed, fault and boundary checks for page 2
Section 2 drives the simulated serial line from stream.plan_stream, the same
schedule the real host uses, so the host's burst timing is what is tested."""
import os, re, subprocess, sys, wave
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np
from PIL import Image, ImageDraw
from py65.devices.mpu6502 import MPU
from py65.memory import ObservableMemory
import a2hdr, imgconv, videoconv, stream as host
import testlib
from testlib import expect, finish

ROOT = os.path.join(HERE, "..")
rng = np.random.default_rng(3)
bits = (rng.random((192, 280)) > 0.5).astype(np.uint8)
expect(bytes(videoconv.pack_screen(bits)) == imgconv.to_hgr(bits.tolist()), "fast HGR packer matches the reference packer")
print("pack_screen matches imgconv.to_hgr: checked")

tmp = testlib.tempdir()
FR = os.path.join(tmp, "frames"); os.makedirs(FR)
N_MOVE, N_STILL = 24, 20
for i in range(N_MOVE + N_STILL):
    f = min(i, N_MOVE - 1)
    x = 60 + abs(((f * 9) % 320) - 160); y = 50 + abs(((f * 5) % 180) - 90)
    im = Image.new("L", (280, 192), 30)
    d = ImageDraw.Draw(im)
    for r in range(40, 0, -4): d.ellipse((x - r, y - r, x + r, y + r), fill=int(255 * (1 - r / 50)))
    im.convert("RGB").save(os.path.join(FR, "f%03d.png" % i))
t = np.arange(int(0.5 * 22050)) / 22050
w = wave.open(os.path.join(tmp, "s.wav"), "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
w.writeframes((0.7 * np.sin(2 * np.pi * (200 * t + 900 * t * t)) * 32767).astype("<i2").tobytes()); w.close()

def convert(extra=(), src=None):
    out = os.path.join(tmp, "clip.a2v")
    r = subprocess.run([sys.executable, os.path.join(HERE, "videoconv.py"), src or FR, "-o", out, "--fps", "6", "--baud", "19200", *extra], check=True, capture_output=True, text=True)
    print("  " + r.stderr.strip().replace("\n", "\n  "))
    return a2hdr.parse_stream(open(out, "rb").read())

def fast_decode(get, ctl, pos, screen, written=None):
    """Run a fast block's part (format in a2hdr) whose control part is at
    address ctl of get (indexable by address), from screen offset pos (into
    screen: 8K for page 1, 16K for both); returns where the line carries on.
    A copy reads the other page at the same place, so it needs 16K."""
    field = get[ctl] | get[ctl + 1] << 8
    copy = a2hdr.is_copy(field >> 8)
    if copy:
        pos = (pos & 0x2000) + (field & 0x1FFF)
    d, k = field, ctl + 2
    for _ in range(0x10000):            # (a block the player would refuse never ends here: give up)
        s_, j = get[k], get[k + 1]
        k += 2
        pos += s_
        if j == a2hdr.FAST_END:
            return pos
        if j in (a2hdr.FAST_HOP, a2hdr.FAST_NEXT):
            continue
        n = (250 - j) // 5
        src = screen[pos ^ 0x2000:(pos ^ 0x2000) + n].copy() if copy else np.frombuffer(bytes(get[a_] for a_ in range(d, d + n)), np.uint8)
        screen[pos:pos + n] = src
        mark_written(written, range(pos, pos + n), "copy" if copy else "draw")
        pos, d = pos + n, d + (0 if copy else n)
    return pos

def mark_written(written, addrs, kind):
    """Note what wrote these bytes: a set collects only what was drawn (a copy
    is only as right as what it copies); a dict keeps the kind of the last write."""
    if isinstance(written, dict):
        written.update(dict.fromkeys(addrs, kind))
    elif written is not None and kind == "draw":
        written.update(addrs)

def block_decode(blk, pos, screen, written=None):
    """A block received into FBUF: its copy part, then its draw part from pos."""
    get = a2hdr.FastMem(blk)
    fast_decode(get, a2hdr.FBUF + blk[-3], pos, screen, written)
    return fast_decode(get, a2hdr.FBUF + blk[-2], pos, screen, written)

def ref_decode(stream, screen, written=None, mem=None):
    """screen: 8K (page 1 only) or 16K (pages 1 and 2, for $FB frames). mem: preloaded blocks by address."""
    pos = i = pal = 0
    while i < len(stream):
        b = stream[i]; i += 1
        if b == 0xFE: pos = pal = 0
        elif b == 0xFB: pos, pal = 0x2000, 0
        elif b == 0: pass
        elif b == 0x80: break
        elif b == 0x7F:
            n, c = stream[i], stream[i + 1]
            if c == n ^ a2hdr.OP_BLOCK:
                pos = block_decode(stream[i + 2:i + 2 + 2 * n], pos, screen, written); i += 2 + 2 * n
            elif c == n ^ a2hdr.OP_PRELOAD:
                a_ = a2hdr.preload_addr(n, stream[i + 2]); p_ = fast_decode(mem, a_, pos, screen, written); i += 3
                pos = pos if a2hdr.is_copy(mem[a_ + 1]) else p_     # (a copy leaves the line where it was)
            elif c == n ^ a2hdr.OP_STORE:                       # --refill: bytes into preload memory, nothing drawn
                a_ = a2hdr.preload_addr(stream[i + 2], stream[i + 3])
                mem[a_:a_ + 2 * n] = stream[i + 4:i + 4 + 2 * n]; i += 5 + 2 * n
            else: i += 2
        elif b == 0xFF: pos += stream[i] + 128 * stream[i + 1]; i += 2
        elif b in (0xFC, 0xFD): pal = 0x80 if b == 0xFD else 0
        elif b > 0x80: pos += b & 0x7F
        else:
            screen[pos:pos + b] = np.frombuffer(stream[i:i + b], np.uint8) | pal
            mark_written(written, range(pos, pos + b), "draw")
            pos += b; i += b
    return screen

def model(budget):
    shown = videoconv.blank()
    for i in range(N_MOVE + N_STILL):
        g = np.asarray(imgconv.prepare(Image.open(os.path.join(FR, "f%03d.png" % i)), False, False), dtype=np.float64)
        target = videoconv.with_holes(videoconv.pack_screen(videoconv.to_bits(g, "ordered")))
        _, shown = videoconv.encode_frame(shown, target, budget)
    return shown, target

LABELS = {m.group(2): int(m.group(1), 16) for m in re.finditer(r"al ([0-9A-F]+) \.(\w+)", open(os.path.join(ROOT, "video.lbl")).read())}

START = 400_000          # cycles before the first byte arrives (the player clears the screen first)
ACIA_D, ACIA_S = 0xC0A8, 0xC0A9
KNOWN_IO = {0xC000, 0xC010, 0xC030, 0xC050, 0xC051, 0xC052, 0xC054, 0xC055, 0xC057, ACIA_D, ACIA_S}


FLIP_QUIET = int(host.FLIP_QUIET * a2hdr.CPU_HZ)


def arrivals(data, spacing, mem=None, block_spacing=None):
    """Back-to-back bytes, one every `spacing` cycles, except that the line goes
    quiet where the host keeps it quiet: while the player draws a fast block, and
    after a page change without one (a2hdr.frame_waits). block_spacing: the
    bytes of each block after a page change come this far apart instead (its
    length is chosen to outlast the vertical-blank wait at the real line speed)."""
    cuts = dict(a2hdr.frame_waits(data, 1, mem)[0])
    blocks, start_ = set(), None
    for kind, _v, end in a2hdr.walk_ops(data):
        if kind == "block" and start_ is not None:
            blocks.update(range(start_, end))
        start_ = end if kind == "mark" else None
    out, t = [], START
    for j, b in enumerate(data):
        out.append((b, t))
        t += (block_spacing if block_spacing and j in blocks else spacing) + int(cuts.get(j + 1, 0) * a2hdr.CPU_HZ)
    return out


def from_plan(sched, baud=19200):
    """Byte arrival times (cycles) for a stream.plan_stream schedule."""
    byte_t = 10.0 / baud
    out = []
    for t, data, _kind in sched:
        for k, b in enumerate(data):
            out.append((b, START + int((t + (k + 1) * byte_t) * a2hdr.CPU_HZ)))
    return out


LINE, LINES = 65, 262          # cycles a scan line, lines a screen (60 Hz)
HOLE_AT = 25                    # where in a line the model's scanner reads 8 hole bytes


def run_6502(items, audio=b"", pokes=None, i_flag_before=False, d_flag_before=False, bus=True, pre=None):
    """items: [(byte, arrival_cycle)]. A byte that arrives while the previous one
    is still unread is an overrun (lost). pokes: {addr: value} written the first
    time the player reaches vframe (used to put the audio pointer near its limit).
    Returns screen (page 1) and page2, overruns, speaker edges, stray writes,
    unexpected reads of I/O or ROM, whether the recovery path ran, the interrupt
    flag, the page shown at the end (1 or 2), how often it changed, and how many
    writes went to the page on screen once hi-res was on, and the scan line of
    each page change. bus: a floating bus, modelled as the real one behaves in
    hi-res: on lines 0-63 and 192-261 the scanner reads the shown page's screen
    holes (8 bytes a line), and otherwise bytes that are shown (here 0). With
    bus=False every read gives 0, as on a machine without one."""
    mem = ObservableMemory(); mpu = MPU(memory=mem)
    st = {"i": 0, "full": False, "reg": 0, "over": 0, "page": 1, "flips": 0, "hires": False, "onscreen": 0, "flip_lines": [], "poll_gap": 0, "last_poll": None}
    edges, iow, bad_reads, i_at_click = [], [], [], set()

    def advance():
        while st["i"] < len(items) and mpu.processorCycles >= items[st["i"]][1]:
            if st["full"]: st["over"] += 1
            else: st["reg"] = items[st["i"]][0]; st["full"] = True
            st["i"] += 1

    def io_read(a):
        if a == ACIA_S:
            if LABELS["fblock"] <= mpu.pc < LABELS["fast"]:       # how far apart the block wait polls the line
                if st["last_poll"] is not None:
                    st["poll_gap"] = max(st["poll_gap"], mpu.processorCycles - st["last_poll"])
                st["last_poll"] = mpu.processorCycles
            else:
                st["last_poll"] = None
            advance(); return 0x10 | (0x08 if st["full"] else 0)
        if a == ACIA_D:
            advance(); st["full"] = False; return st["reg"]
        if a == 0xC030:
            edges.append(mpu.processorCycles); i_at_click.add(bool(mpu.p & 0x04)); return 0
        line = (mpu.processorCycles // LINE) % LINES
        if a in (0xC054, 0xC055):
            page = 1 if a == 0xC054 else 2
            if st["hires"] and page != st["page"]:
                st["flips"] += 1
                st["flip_lines"].append(line)
            st["page"] = page
        if a == 0xC057:
            st["hires"] = True
            h = mpu.processorCycles % LINE
            if bus and (line < 64 or line >= 192) and HOLE_AT <= h < HOLE_AT + 8:
                return mem[(0x2000 if st["page"] == 1 else 0x4000) + 0x78 + h - HOLE_AT]
        if a not in KNOWN_IO:
            bad_reads.append(a)
        return 0
    mem.subscribe_to_read(range(0xC000, 0x10000), io_read)
    mem.subscribe_to_write(range(0xC000, 0xC100), lambda a, v: (iow.append(a), None)[1])

    def screen_write(a, v):
        st["onscreen"] += st["hires"] and (a >> 13) == st["page"]
    mem.subscribe_to_write(range(0x2000, 0x6000), screen_write)
    for i, b in enumerate(open(os.path.join(ROOT, "video.bin"), "rb").read()): mem[0x0E00 + i] = b
    for i, b in enumerate(audio): mem[0x6000 + i] = b
    for a_, blob in (pre or {}).items():
        for i, b in enumerate(blob): mem[a_ + i] = b
    for i, b in enumerate([0x20, 0x00, 0x0E, 0x00]): mem[0x0300 + i] = b
    for a_, v in zip((0xB8, 0xB9, 0xD8, 0xD9), (0x11, 0x22, 0x33, 0x44)): mem[a_] = v    # (Applesoft's: must come back)
    before = list(mem._subject)
    mpu.pc = 0x0300; mpu.sp = 0xFF
    if i_flag_before: mpu.p |= 0x04
    else: mpu.p &= ~0x04
    if d_flag_before: mpu.p |= 0x08
    visited, n, poked = set(), 0, False
    watch = {LABELS["lost"], LABELS["ctl"]}
    while mpu.pc != 0x0303:
        if mpu.pc in watch: visited.add(mpu.pc)
        if pokes and not poked and mpu.pc == LABELS["vframe"]:
            for a, v in pokes.items(): mem[a] = v
            poked = True
        mpu.step(); n += 1
        assert n < 30_000_000, "runaway"
    after = list(mem._subject)
    # only the screen, zero page, the stack and the test stub may change
    # (the player's own variables and the code it patches: $1400-$15FF, $1700-$18FF)
    ok_zones = [(0x2000, 0x5FFF), (0x0000, 0x00FF), (0x0100, 0x01FF), (0x0300, 0x0303), (a2hdr.FBUF, a2hdr.FBUF + 0xFF),
                (0x1400, 0x15FF), (0x1700, 0x18FF)]
    stray = [a for a in range(0x10000) if before[a] != after[a] and not any(lo <= a <= hi for lo, hi in ok_zones) and not (0xC000 <= a < 0xD000)]
    stray += [a for a in (0xB8, 0xB9, 0xD8, 0xD9) if before[a] != after[a]]     # Applesoft's, borrowed and given back
    acia = {0xC0A9, 0xC0AA, 0xC0AB}
    return dict(screen=bytes(after[0x2000:0x4000]), page2=bytes(after[0x4000:0x6000]), over=st["over"], edges=edges, stray=stray,
                io_bad=[a for a in iow if a not in acia], bad_reads=bad_reads,
                lost=LABELS["lost"] in visited or LABELS["ctl"] in visited,
                i_after=bool(mpu.p & 0x04), d_after=bool(mpu.p & 0x08), i_at_click=i_at_click,
                page=st["page"], flips=st["flips"], onscreen=st["onscreen"], flip_lines=st["flip_lines"], poll_gap=st["poll_gap"])


PRE, END = b"\xFE" * 4, b"\x80\x80"
budget = int(19200 / 10 / 6 * 0.95)

print("--- 1. video only ---")
fps, frames, audio = convert()
print("frames: %d | largest frame %d bytes (budget %d)" % (len(frames), max(map(len, frames)), budget))
expect(max(map(len, frames)) <= budget, "every frame fits its byte budget")
ref = videoconv.blank()
for f in frames: ref_decode(f, ref)
shown, target = model(budget)
print("reference decoder == encoder model:", np.array_equal(ref, shown), "| converged (0 unsent bytes):", np.array_equal(shown, target))
expect(np.array_equal(ref, shown) and np.array_equal(shown, target), "stream decodes to the encoder's model and converges")
sched, total = host.plan_stream(frames, fps, 19200)
r = run_6502(from_plan(sched))
print("6502 player, host schedule at 19200 baud (%.1f s): overruns %d, screen == model: %s, stray writes %d, bad reads %d, I flag restored: %s" % (
    total, r["over"], r["screen"] == bytes(ref), len(r["stray"]) + len(r["io_bad"]), len(r["bad_reads"]), r["i_after"] is False))
expect(r["over"] == 0 and r["screen"] == bytes(ref) and not r["stray"] and not r["io_bad"] and not r["bad_reads"] and r["i_after"] is False,
       "player with the host's real schedule: no overruns, right picture, no stray access, interrupts restored")
expect(r["page2"] == bytes(videoconv.blank()) and r["flips"] == 0 and r["page"] == 1,
       "a stream without $FB frames draws on page 1 only, and page 1 stays on screen")

print("--- 1b. colour ---")
CFR = os.path.join(tmp, "colour"); os.makedirs(CFR)
COLS = [(25, 144, 255), (230, 111, 0), (25, 215, 0), (230, 40, 255), (255, 255, 255)]
for i in range(8):                      # a blue and orange sky, a green hill, a violet and white ball moving across
    im = Image.new("RGB", (280, 192), COLS[0]); d = ImageDraw.Draw(im)
    d.rectangle((0, 80, 279, 130), fill=COLS[1]); d.ellipse((-40, 110, 320, 260), fill=COLS[2])
    d.ellipse((20 + 24 * i, 40, 60 + 24 * i, 80), fill=COLS[3]); d.rectangle((36 + 24 * i, 40, 44 + 24 * i, 80), fill=COLS[4])
    im.save(os.path.join(CFR, "f%02d.png" % i))
cfps, cframes, _ = convert(["--colour", "--budget", "9000"], src=CFR)
cref = videoconv.blank()
for f in cframes: ref_decode(f, cref)
ctarget = videoconv.with_holes(np.frombuffer(imgconv.colour_screen(Image.open(os.path.join(CFR, "f07.png")), "threshold"), np.uint8))   # video --colour's default
expect(any(b in (0xFC, 0xFD) for f in cframes for b in f) and np.array_equal(cref, ctarget),
       "colour: palette bits travel as $FC/$FD, and the stream decodes to the last frame's colour screen")
rc = run_6502(arrivals(PRE + b"".join(cframes) + END, int(a2hdr.CPU_HZ * 10 / 115200)))
print("6502 player, colour stream back-to-back at 115200: overruns %d, screen == decoder: %s, stray %d" % (
    rc["over"], rc["screen"] == bytes(cref), len(rc["stray"]) + len(rc["io_bad"])))
expect(rc["over"] == 0 and rc["screen"] == bytes(cref) and not rc["stray"] and not rc["io_bad"] and not rc["lost"],
       "colour stream at 115200, back to back: no overruns, the palette bits land, no stray access")
expect(not any(b in (0xFC, 0xFD) for f in frames for b in f), "black and white streams never send a palette op")

# video --preview: each GIF frame is the screen the stream leaves after that frame
gif = os.path.join(tmp, "preview.gif")
fps_p, frames_p, _ = convert(["--preview", gif])
want, scr = [], videoconv.blank()
for f in frames_p:
    ref_decode(f, scr)
    want.append(np.asarray(videoconv.screen_image(scr).convert("L")))
from PIL import ImageSequence
g = Image.open(gif)
got = [np.asarray(fr.convert("L")) for fr in ImageSequence.Iterator(g)]
dur = [fr.info["duration"] for fr in ImageSequence.Iterator(Image.open(gif))]
dedup = [w for k, w in enumerate(want) if k == 0 or not np.array_equal(w, want[k - 1])]
same = len(got) == len(dedup) and all(np.array_equal(a > 127, b > 127) for a, b in zip(got, dedup))
expect(same, "video --preview shows, frame by frame, the screen the stream leaves (%d GIF frames)" % len(got))
expect(abs(sum(dur) / 1000 - len(frames_p) / fps_p) <= 0.01, "the preview plays for as long as the clip (%.2f s)" % (sum(dur) / 1000))
expect(np.array_equal(got[-1] > 127, np.asarray(videoconv.screen_image(np.frombuffer(r["screen"], np.uint8)).convert("L")) > 127),
       "the preview's last frame is what the real player left on the screen")
stream_bytes = PRE + b"".join(frames) + END
r = run_6502(arrivals(stream_bytes, 532), i_flag_before=True)
print("   back-to-back at line rate, entered with interrupts off: overruns %d, screen ok: %s, I flag still set: %s" % (
    r["over"], r["screen"] == bytes(ref), r["i_after"]))
expect(r["over"] == 0 and r["screen"] == bytes(ref) and r["i_after"], "back-to-back at line rate; interrupts left off if they were off")
r = run_6502(arrivals(stream_bytes, 532), d_flag_before=True)
print("   entered in decimal mode: screen ok: %s, decimal mode restored: %s" % (r["screen"] == bytes(ref), r["d_after"]))
expect(r["over"] == 0 and r["screen"] == bytes(ref) and r["d_after"], "entered in decimal mode: same picture, decimal mode restored")
for sp in (200, 120, 90, 75):
    r = run_6502(arrivals(stream_bytes, sp))
    print("   stress %3d cycles/byte (%.1fx line rate): overruns %d, screen ok: %s" % (sp, 532 / sp, r["over"], r["screen"] == bytes(ref)))
    expect(r["over"] == 0 and r["screen"] == bytes(ref), "keeps up at %.1fx line rate" % (532 / sp))

print("--- 2. with audio bursts ---")
fps, afr, audio = convert(["--audio", os.path.join(tmp, "s.wav")])
bursts = [a2hdr.frame_audio_pages(f) for f in afr]
print("audio %d pages; bursts at frames %s (pages %s)" % (len(audio) // 256, [i for i, n in enumerate(bursts) if n], [n for n in bursts if n]))
aref = videoconv.blank()
for f in afr: ref_decode(f, aref)
sched, total = host.plan_stream(afr, fps, 19200)
gaps_ok = True
bt = 10 / 19200
for (t, f, k), (t2, _f2, _k2) in zip(sched, sched[1:]):
    pages = a2hdr.frame_audio_pages(f) if k == "frame" else 0
    if pages and t2 < t + len(f) * bt + host.burst_seconds(pages):
        gaps_ok = False
print("host plan: %.1f s, line silent for every whole burst: %s" % (total, gaps_ok))
expect(gaps_ok, "the host plan keeps the line silent during every burst")
r = run_6502(from_plan(sched), audio)
print("6502 with the host's schedule: overruns %d, screen == model: %s, stray writes %d, bad reads %d" % (
    r["over"], r["screen"] == bytes(aref), len(r["stray"]) + len(r["io_bad"]), len(r["bad_reads"])))
expect(r["over"] == 0 and r["screen"] == bytes(aref) and not r["stray"] and not r["io_bad"] and not r["bad_reads"],
       "video with audio bursts: no overruns, right picture, no stray access")
e1, e2 = r["edges"][0::2], r["edges"][1::2]
nib = [(e2[k] - e1[k] - 3) // 5 - 1 for k in range(len(e1))]
want = [x for b in audio for x in (b >> 4, b & 15)]
print("speaker: %d samples, decoded waveform == audio data: %s | interrupts off while clicking: %s | I flag restored: %s" % (
    len(e1), nib == want, r["i_at_click"] == {True}, r["i_after"] is False))
expect(nib == want and r["i_at_click"] == {True} and r["i_after"] is False, "burst audio is exact, with interrupts off while it plays")
sched0, _ = host.plan_stream(afr, fps, 19200, quiet_for_bursts=False)
r = run_6502(from_plan(sched0), audio)
print("negative: host doesn't stay quiet for bursts -> overruns %d, screen == model: %s" % (r["over"], r["screen"] == bytes(aref)))
expect(r["over"] > 0, "negative control: without the quiet time bytes are lost (so the test can see the difference)")

print("--- 2b. at 115200 baud (a2kit-boot.dsk) ---")
FAST = 115200
fps, ffr, _ = convert(["--baud", str(FAST)])
fbudget = int(FAST / 10 / fps * 0.95)
fref = videoconv.blank()
for f in ffr: ref_decode(f, fref)
print("frames: %d | largest frame %d bytes (budget %d, %.0fx the 19200 budget)" % (len(ffr), max(map(len, ffr)), fbudget, fbudget / budget))
expect(max(map(len, ffr)) <= fbudget, "115200: every frame fits its byte budget")
sched, total = host.plan_stream(ffr, fps, FAST)
r = run_6502(from_plan(sched, FAST))
print("6502 player, host schedule at %d baud (%.1f s): overruns %d, screen == model: %s, stray %d" % (
    FAST, total, r["over"], r["screen"] == bytes(fref), len(r["stray"]) + len(r["io_bad"]) + len(r["bad_reads"])))
expect(r["over"] == 0 and r["screen"] == bytes(fref) and not r["stray"] and not r["io_bad"] and not r["bad_reads"],
       "115200, host schedule: no overruns, right picture, no stray access")
cpb = a2hdr.CPU_HZ * 10 / FAST
r = run_6502(arrivals(PRE + b"".join(ffr) + END, cpb))
print("   back-to-back at %.1f cycles a byte: overruns %d, screen ok: %s" % (cpb, r["over"], r["screen"] == bytes(fref)))
expect(r["over"] == 0 and r["screen"] == bytes(fref), "115200: keeps up with bytes back to back")
fps, fafr, faudio = convert(["--baud", str(FAST), "--audio", os.path.join(tmp, "s.wav")])
far = videoconv.blank()
for f in fafr: ref_decode(f, far)
sched, total = host.plan_stream(fafr, fps, FAST)
r = run_6502(from_plan(sched, FAST), faudio)
e1, e2 = r["edges"][0::2], r["edges"][1::2]
nib = [(e2[k] - e1[k] - 3) // 5 - 1 for k in range(len(e1))]
want = [x for b in faudio for x in (b >> 4, b & 15)]
print("with audio bursts (%.1f s): overruns %d, screen == model: %s, audio exact: %s" % (total, r["over"], r["screen"] == bytes(far), nib == want))
expect(r["over"] == 0 and r["screen"] == bytes(far) and nib == want and not r["stray"],
       "115200 with audio bursts: no overruns, right picture, exact sound")
# headroom: squeeze the spacing until the player loses bytes
stress = PRE + b"".join(ffr[:8]) + END
lo, hi = 20.0, cpb
while hi - lo > 1:
    mid = (lo + hi) / 2
    over = run_6502(arrivals(stress, mid))["over"]
    lo, hi = (mid, hi) if over else (lo, mid)
print("player keeps up with bytes as close as %.0f cycles apart (115200 delivers one every %.1f)" % (hi, cpb))
expect(hi < 0.85 * cpb, "the player has at least 15%% headroom at 115200")

print("--- 3. fault injection (video-only stream, first 22 frames) ---")
K = 22
def run_clean(stream_bytes, pause_after=None, **kw):
    """pause_after=(n, cycles): bytes after the first n arrive `cycles` later
    (the host staying quiet while a burst plays). pre={address: bytes}: preloaded blocks."""
    items = arrivals(stream_bytes, 150, mem=a2hdr.preload_mem(next(iter(kw["pre"].items()))) if kw.get("pre") else None)
    if pause_after:
        n, extra = pause_after
        items = items[:n] + [(b, t + extra) for b, t in items[n:]]
    return run_6502(items, **kw)

# targeted cases
def case(name, stream_bytes, check, audio_ok=False, **kw):
    r = run_clean(stream_bytes, **kw)
    ok = check(r) and not r["stray"] and not r["io_bad"] and not r["bad_reads"] and (audio_ok or not r["edges"])
    print("  %-56s %s" % (name, "ok" if ok else "FAILED"))
    if not ok:
        expect(False, name)
    return ok
def skip_to(addr):                       # long skip from $2000 to addr
    off = addr - 0x2000
    return bytes([0xFF, off & 0x7F, off >> 7])
lit = lambda *b: bytes([len(b), *b])
case("skip walks off the screen, then good frame",
     b"\xFE\xFF\x7F\x7F" + lit(1, 2, 3) + b"\xFE" + lit(0x41, 0x42) + END,
     lambda r: r["screen"][:2] == b"AB" and r["lost"])
case("audio burst, bad check byte",
     b"\xFE\x7F\x70\x00\xFE" + lit(0x55) + END, lambda r: r["screen"][0] == 0x55 and r["lost"])
case("audio burst, valid check but runs past what a language card holds",
     b"\xFE\x7F\x70\x25\xFE" + lit(0x66) + END, lambda r: r["screen"][0] == 0x66 and r["lost"], pokes={0x0C: 0x80})
case("lone $80 mid-stream (not an end of stream)",
     b"\xFE" + lit(0x11) + b"\x80" + lit(1, 2, 3, 4, 5) + b"\xFE" + lit(0x22) + END,
     lambda r: r["screen"][0] == 0x22)
case("control byte inside a literal run",
     b"\xFE\x05\x11\x22\x90\x33\x44\xFE" + lit(0x77) + END, lambda r: r["screen"][0] == 0x77 and r["lost"])
case("run that would end past $3FFF is refused",
     b"\xFE" + skip_to(0x3FFD) + bytes([126]) + bytes([0x2A] * 126) + b"\xFE" + lit(0x12) + END,
     lambda r: r["screen"][0] == 0x12 and r["screen"][0x1FFD] == videoconv.MARK and r["page2"] == bytes(videoconv.blank()) and r["lost"])
case("run that ends exactly at $3FFF is allowed",
     b"\xFE" + skip_to(0x3FF0) + bytes([16]) + bytes(range(0x30, 0x40)) + END,
     lambda r: r["screen"][0x1FF0:0x2000] == bytes(range(0x30, 0x40)) and not r["lost"])
case("burst count that wraps past $FF00 is refused",
     b"\xFE\x7F\x7F" + bytes([0x7F ^ 0x55]) + b"\xFE" + lit(0x33) + END,
     lambda r: r["screen"][0] == 0x33 and r["lost"], pokes={0x0C: 0xA0})
case("burst ending exactly at $BFFF plays",
     b"\xFE\x7F\x01" + bytes([0x01 ^ 0x55]) + b"\xFE" + lit(0x44) + END,
     lambda r: r["screen"][0] == 0x44 and len(r["edges"]) == 1024 and not r["lost"], audio_ok=True,
     pokes={0x0C: 0xBF}, pause_after=(4, 512 * a2hdr.SPEAKER_PLAYER_CYCLES + 5000))
case("a burst right after a run that ends at $3FFF still plays",
     b"\xFE" + skip_to(0x3FF8) + bytes([8]) + bytes(8) + b"\x7F\x01" + bytes([0x01 ^ 0x55]) + b"\xFE" + lit(0x46) + END,
     lambda r: r["screen"][0] == 0x46 and len(r["edges"]) == 1024 and not r["lost"], audio_ok=True,
     pause_after=(16, 512 * a2hdr.SPEAKER_PLAYER_CYCLES + 5000))
case("burst past the card's last page is refused",
     b"\xFE\x7F\x02" + bytes([0x02 ^ 0x55]) + b"\xFE" + lit(0x45) + END,
     lambda r: r["screen"][0] == 0x45 and r["lost"], pokes={0x0C: 0xFE})

# random faults: drop / corrupt / insert one byte
def fault_trials(sub, size, seed, trials=24):
    """One random fault per run in the frames `sub`; size 0x2000 compares page 1, 0x4000 both pages."""
    ref_per, last = np.zeros(size, np.uint8), {}       # the frame and kind of each byte's last write
    for k_, f in enumerate(sub):
        d_ = {}; ref_decode(f, ref_per, d_)
        last.update({a_: (k_, kind) for a_, kind in d_.items()})
    bounds = np.cumsum([0] + [len(f) for f in sub])
    body = b"".join(sub)
    frng = np.random.default_rng(seed)
    good, worst, lost_hits = 0, 0, 0
    for tr in range(trials):
        kind = ("drop", "corrupt", "insert")[tr % 3]
        p = int(frng.integers(0, len(body)))
        k = int(np.searchsorted(bounds, p, side="right") - 1)
        items = arrivals(PRE + body + END, 150)     # the host's schedule for the stream it sends: the fault happens on the line
        j_ = len(PRE) + p
        if kind == "drop": del items[j_]
        elif kind == "corrupt": items[j_] = (items[j_][0] ^ int(frng.integers(1, 256)), items[j_][1])
        else: items.insert(j_, (int(frng.integers(0, 256)), (items[j_ - 1][1] + items[j_][1]) // 2))
        r = run_6502(items)
        scr = np.frombuffer((r["screen"] + r["page2"])[:size], np.uint8)
        later = sorted(a_ for a_, (k_, kind) in last.items() if k_ > k and kind == "draw")      # drawn after the fault, never copied over since
        recovered = (not later) or np.array_equal(scr[later], ref_per[later])
        dmg = int(np.count_nonzero(scr != ref_per))
        stray = len(r["stray"]) + len(r["io_bad"]) + len(r["bad_reads"]) + (size == 0x2000 and r["page2"] != bytes(videoconv.blank()))
        good += recovered and not stray
        worst = max(worst, dmg); lost_hits += r["lost"]
        print("  trial %2d %-7s byte %5d (frame %2d): later frames correct: %-5s | wrong bytes left %4d | recovery path %s | stray accesses %d" % (
            tr, kind, p, k, recovered, dmg, "taken" if r["lost"] else "-", stray))
    return good, worst, lost_hits
TRIALS = 24
good, worst, lost_hits = fault_trials(frames[:K], 0x2000, 11, TRIALS)
expect(good == TRIALS, "every random fault recovers by the next frame with no stray access")
print("fault injection: %d/%d trials recovered by the next frame with no stray writes or reads; worst residual damage %d of 8192 screen bytes; %d took the discard-until-$FE path" % (good, TRIALS, worst, lost_hits))


print("--- 4. scrub heals what a fault leaves behind ---")
import shutil
FR2 = os.path.join(tmp, "frames_long"); os.makedirs(FR2)
for n in sorted(os.listdir(FR)): shutil.copy(os.path.join(FR, n), os.path.join(FR2, n))
last = os.path.join(FR, sorted(os.listdir(FR))[-1])
for i in range(44, 68): shutil.copy(last, os.path.join(FR2, "f%03d.png" % i))      # 24 moving + 44 still
SCRUB, BUD = 256, 600
def a2v_frames(extra):
    return convert(["--budget", str(BUD), *extra], src=FR2)[1]
fr_scrub = a2v_frames(["--scrub", str(SCRUB)])
fr_plain = a2v_frames([])
def final_ref(fr):
    scr = videoconv.blank()
    for f in fr: ref_decode(f, scr)
    return scr
ref_s, ref_p = final_ref(fr_scrub), final_ref(fr_plain)
print("clean stream with scrub reaches the same final picture as without: %s" % np.array_equal(ref_s, ref_p))
expect(np.array_equal(ref_s, ref_p), "scrub doesn't change a clean stream's final picture")
def damage(fr, kind, frame, off, seed):
    """apply one fault to the byte `off` into frame `frame`, return the whole stream"""
    r_ = np.random.default_rng(seed)
    pre = b"".join(fr[:frame]); cur = bytearray(fr[frame])
    off = min(off, len(cur) - 1)
    if kind == "drop": del cur[off]
    elif kind == "corrupt": cur[off] ^= int(r_.integers(1, 256))
    else: cur.insert(off, int(r_.integers(0, 256)))
    return PRE + pre + bytes(cur) + b"".join(fr[frame + 1:]) + END
for kind, frame, off, seed in (("drop", 3, 150, 1), ("corrupt", 8, 120, 2), ("insert", 14, 200, 3)):
    healed = run_clean(damage(fr_scrub, kind, frame, off, seed))
    plain = run_clean(damage(fr_plain, kind, frame, off, seed))
    h = int(np.count_nonzero(np.frombuffer(healed["screen"], np.uint8) != ref_s))
    p_ = int(np.count_nonzero(np.frombuffer(plain["screen"], np.uint8) != ref_p))
    print("  %-7s in frame %2d: wrong screen bytes at the end -> without scrub %3d, with scrub (%d B/frame) %d | stray writes %d" % (
        kind, frame, p_, SCRUB, h, len(healed["stray"]) + len(healed["io_bad"])))
    expect(h == 0 and p_ > 0 and not healed["stray"], "scrub heals a %s fault that would otherwise stay" % kind)
print("--- 5. page flipping (--flip) ---")
TARGET_LIST = []                        # every frame of the test clip, as the encoder sees it
for i in range(N_MOVE + N_STILL):
    g = np.asarray(imgconv.prepare(Image.open(os.path.join(FR, "f%03d.png" % i)), False, False), dtype=np.float64)
    TARGET_LIST.append(bytes(videoconv.with_holes(videoconv.pack_screen(videoconv.to_bits(g, "ordered")))))
TARGETS = set(TARGET_LIST)
for baud in (19200, FAST):
    pfps, pfr, _ = convert(["--flip", "--baud", str(baud)])
    marks = [f[0] for f in pfr]
    pref = np.concatenate([videoconv.blank()] * 2)
    shown_ok, last, late = True, 1, []
    for slot, f in enumerate(pfr):      # a mark that changes page shows the page drawn last: it must be whole
        page = 2 if f[0] == 0xFB else 1
        if page != last:
            on = bytes(pref[0x2000 * (last - 1):][:0x2000])
            shown_ok &= on == bytes(videoconv.blank()) or on in TARGETS
            due = [j for j in range(min(slot, len(TARGET_LIST))) if TARGET_LIST[j] == on]      # frame j is due at slot j + 1
            if due and slot <= len(TARGET_LIST):
                late.append(slot - (due[-1] + 1))
        last = page
        ref_decode(f, pref)
    print("   pictures appear late by (frames): %s" % np.bincount(late).tolist())
    expect(max(late) <= 1, "%d: even pacing: every picture goes on screen within a frame of when it's due" % baud)
    flips = sum(marks[k] != (marks[k - 1] if k else 0xFE) for k in range(len(marks)))
    print("   %d frames, %d page changes, %d frames spent finishing a page" % (len(pfr), flips, len(pfr) - flips))
    last_ops = [k for k, _v, _i in a2hdr.walk_ops(pfr[-1])]
    expect(shown_ok and last_ops == ["mark", "block"] and block_decode(pfr[-1][4:4 + a2hdr.block_bytes(baud)], 0, np.zeros(0x4000, np.uint8)) == 0,
           "%d: every page put on screen is a whole frame of the clip, and a last mark with an empty block shows the last" % baud)
    blocks = [list(a2hdr.walk_ops(f))[1:2] for k, f in enumerate(pfr) if marks[k] != (marks[k - 1] if k else 0xFE)]
    expect(all(b and b[0][0] == "block" and b[0][1] == a2hdr.block_bytes(baud) for b in blocks),
           "%d: every page change brings a fast block of %d bytes, to cover the vertical-blank wait" % (baud, a2hdr.block_bytes(baud)))
    expect(np.array_equal(pref[0x2000 * (marks[-2] == 0xFB):][:0x2000], target),
           "%d: the clip ends on its last frame, whole" % baud)
    sched, total = host.plan_stream(pfr, pfps, baud)
    r = run_6502(from_plan(sched, baud))
    shown = r["screen"] if r["page"] == 1 else r["page2"]
    print("6502 player, host schedule at %d baud (%.1f s): overruns %d, both pages == decoder: %s, flips %d (frames %d), "
          "writes to the page on screen %d, stray %d" % (baud, total, r["over"], r["screen"] + r["page2"] == bytes(pref), r["flips"],
                                                       len(pfr), r["onscreen"], len(r["stray"]) + len(r["io_bad"]) + len(r["bad_reads"])))
    expect(r["over"] == 0 and r["screen"] + r["page2"] == bytes(pref) and not r["stray"] and not r["io_bad"] and not r["bad_reads"],
           "%d, flipping: no overruns, both pages right, no stray access" % baud)
    print("   while it waits for the vertical blank, the player polls the line at most %d cycles apart" % r["poll_gap"])
    expect(r["poll_gap"] < 0.8 * a2hdr.CPU_HZ * 10 / FAST, "%d: the block wait never leaves the line unread for close to a byte's time at 115200" % baud)
    exit_flip = marks[-2] == 0xFB       # ending on page 2: the player switches page 1 back on as it returns
    expect(r["onscreen"] == 0 and r["flips"] == flips - 1 + exit_flip,
           "%d: nothing is drawn on the page being shown, and every page change after the first flips" % baud)
    expect(r["page"] == 1, "%d: page 1 is switched back on when the player returns (text page 2 is the receiver)" % baud)
    fl = r["flip_lines"][:len(r["flip_lines"]) - exit_flip]
    print("   flips landed on scan lines %d-%d (the vertical blank is 192-261)" % (min(fl), max(fl)))
    expect(all(192 <= y < LINES for y in fl), "%d: every flip happens in the vertical blank" % baud)
    if baud == FAST:
        r0 = run_6502(from_plan(sched, baud), bus=False)
        expect(r0["over"] == 0 and r0["screen"] + r0["page2"] == bytes(pref) and r0["flips"] == flips - 1 + exit_flip,
               "%d: without a floating bus the wait gives up in time: no overruns, right pictures, every flip made" % baud)
m = re.search(r"^MARK\s*=\s*\$([0-9A-F]+)", open(os.path.join(ROOT, "runtime", "video.s")).read(), re.M)
expect(m and int(m.group(1), 16) == videoconv.MARK, "the player and the encoder agree on the screen-hole marker")
cm = videoconv.with_holes(np.full(0x2000, videoconv.MARK, np.uint8))
expect(not np.any(cm[~videoconv.HOLES] == videoconv.MARK) and np.all(cm[videoconv.HOLES] == videoconv.MARK),
       "no shown byte is ever the marker; the holes always are")
cpb = a2hdr.CPU_HZ * 10 / FAST
r = run_6502(arrivals(PRE + b"".join(pfr) + END, cpb))
expect(r["over"] == 0 and r["screen"] + r["page2"] == bytes(pref), "flipping at 115200: keeps up with bytes back to back")
stress = PRE + b"".join(pfr[:8]) + END
lo, hi = 20.0, cpb
while hi - lo > 1:
    mid = (lo + hi) / 2
    over = run_6502(arrivals(stress, mid, block_spacing=cpb))["over"]
    lo, hi = (mid, hi) if over else (lo, mid)
print("flipping: the player keeps up with bytes as close as %.0f cycles apart (115200 delivers one every %.1f)" % (hi, cpb))
expect(hi < 0.85 * cpb, "flipping: the player has at least 15%% headroom at 115200")

# preview: each GIF frame is the page on screen while that frame is drawn
fps_p, frames_p, _ = convert(["--flip", "--preview", gif])
want, scr, drawn, shown = [], np.concatenate([videoconv.blank()] * 2), 1, 1
for f in frames_p:
    page = 2 if f[0] == 0xFB else 1
    if page != drawn:                   # a page change shows the page drawn before
        shown, drawn = drawn, page
    on = scr[:0x2000] if shown == 1 else scr[0x2000:]
    want.append(np.asarray(videoconv.screen_image(on.copy()).convert("L")))
    ref_decode(f, scr)
got = [np.asarray(fr.convert("L")) for fr in ImageSequence.Iterator(Image.open(gif))]
dedup = [w for k, w in enumerate(want) if k == 0 or not np.array_equal(w, want[k - 1])]
expect(len(got) == len(dedup) and all(np.array_equal(a > 127, b > 127) for a, b in zip(got, dedup)),
       "video --flip --preview shows the page on screen during each frame (%d GIF frames)" % len(got))

page2 = lambda addr: bytes([0xFB, 0xFF, (addr - 0x4000) & 0x7F, (addr - 0x4000) >> 7])     # page 2 frame, long skip to addr
case("page 2 run that would end past $5FFF is refused",
     page2(0x5FFD) + bytes([126]) + bytes([0x2A] * 126) + b"\xFE" + lit(0x12) + END,
     lambda r: r["screen"][0] == 0x12 and r["page2"][0x1FFD] == videoconv.MARK and r["lost"])
case("page 2 run that ends exactly at $5FFF is allowed",
     page2(0x5FF0) + bytes([16]) + bytes(range(0x30, 0x40)) + b"\xFE" + END,
     lambda r: r["page2"][0x1FF0:] == bytes(range(0x30, 0x40)) and r["screen"] == bytes(videoconv.blank()) and not r["lost"] and r["page"] == 1)
case("$FB resyncs after a damaged frame",
     b"\xFE\x05\x11\x22\x90\x33\x44\xFB" + lit(0x77) + b"\xFE" + END,
     lambda r: r["page2"][0] == 0x77 and r["lost"])
case("$FB right after a lone $80 (not an end of stream)",
     b"\xFE\x80\xFB" + lit(0x78) + b"\xFE" + END, lambda r: r["page2"][0] == 0x78)
case("a skip of 122 ($FA) is still a skip",
     b"\xFB\xFA" + lit(0x79) + b"\xFE" + END, lambda r: r["page2"][122] == 0x79 and not r["lost"])
# fast blocks: a page change brings one; preloaded ones are drawn from memory
BLK = a2hdr.block_bytes(115200)
def blk_target(runs):
    t = videoconv.blank()
    for s_, e_ in runs: t[s_:e_] = (np.arange(s_, e_) % 0x7F + 1) | 0x80 * ((np.arange(s_, e_) >> 4) & 1)
    return t
truns = [(0x10, 0x14), (0x200, 0x203), (0x1FF0, 0x2000)]
tgt = blk_target(truns)
head, blk, left, pos, _ = videoconv.flip_head(truns, tgt, 0xFB, BLK)
good_blk = head + b"\x00"
def make_fbuf(data, ent, cent=bytes([0, a2hdr.FAST_END]), size=BLK):
    """A block as stored at FBUF by hand: draw part (data, entries), copy part (entries from offset 0)."""
    pad = len(data) & 1
    b_ = bytes(data) + bytes(pad) + a2hdr.FBUF.to_bytes(2, "little") + bytes(ent)
    cctl = len(b_)
    b_ += a2hdr.COPY_FIELD.to_bytes(2, "little") + bytes(cent)
    return b_ + bytes(size - 3 - len(b_)) + bytes([cctl, len(data) + pad, a2hdr.BLOCK_END])
def block_op(b_, mark=0xFB):
    return bytes([mark, 0x7F, len(b_) // 2, (len(b_) // 2) ^ a2hdr.OP_BLOCK]) + b_
want2 = lambda r: all(r["page2"][s_:e_] == bytes(tgt[s_:e_]) for s_, e_ in truns)
case("a fast block after a page change draws page 2, palette bits included",
     good_blk + b"\xFE" + END, lambda r: want2(r) and not r["lost"] and r["page"] == 1)
case("a block that lost a byte isn't drawn; the next mark resyncs",
     good_blk[:20] + good_blk[21:] + b"\xFE" + lit(0x5A) + END,
     lambda r: r["page2"] == bytes(videoconv.blank()) and r["screen"][0] == 0x5A and r["lost"])
case("a block that doesn't end in $A5 isn't drawn",
     good_blk[:4 + BLK - 1] + b"\x00\x00\xFE" + lit(0x5B) + END,
     lambda r: r["page2"] == bytes(videoconv.blank()) and r["screen"][0] == 0x5B and r["lost"])
hops = bytes([255, a2hdr.FAST_HOP] * 32)          # to $5FE0
blk_e = block_op(make_fbuf(range(1, 17), hops + bytes([0x1FFE - 32 * 255, a2hdr.FAST_J(16), 0, a2hdr.FAST_END])))    # 16 bytes from $5FFE: 14 too many
case("a fast block entry that would end past $5FFF is refused",
     blk_e + b"\x00\xFE" + lit(0x5C) + END, lambda r: r["page2"][0x1FFE:] == bytes([videoconv.MARK] * 2) and r["screen"][0] == 0x5C and r["lost"])
blk_f = block_op(make_fbuf(range(1, 17), hops + bytes([0x1FF0 - 32 * 255, a2hdr.FAST_J(16), 0, a2hdr.FAST_END])))    # 16 bytes ending at $5FFF
case("a fast block entry that ends exactly at $5FFF is allowed",
     blk_f + b"\x00\xFE" + END, lambda r: r["page2"][0x1FF0:] == bytes(range(1, 17)) and not r["lost"])
cblk = block_op(make_fbuf(b"", [0, a2hdr.FAST_END], [0x10, a2hdr.FAST_J(4), 0, a2hdr.FAST_END]), 0xFE)
case("a block's copy part copies from the other page",
     b"\xFB" + lit(0x31) + b"\x81" + lit(0x32) + b"\x8D" + lit(0x33, 0x34, 0x35, 0x36) + cblk + b"\xFE" + END,
     lambda r: r["screen"][0x10:0x14] == bytes([0x33, 0x34, 0x35, 0x36]) and r["screen"][0] == 0 and not r["lost"])
pre_blk, pre_ctl = videoconv.preload_block(truns, tgt, 0, 0x7004)
case("a preloaded block draws from memory, then the line carries on",
     b"\xFE" + a2hdr.preload_op(pre_ctl) + END,
     lambda r: all(r["screen"][s_:e_] == bytes(tgt[s_:e_]) for s_, e_ in truns[:2]) and r["screen"][0x2000 - 16:] == bytes(tgt[0x1FF0:])
     and not r["lost"], pre={0x7004: pre_blk})
case("a preload op with a bad check byte is refused",
     b"\xFE\x7F\x01\x00\x00\xFE" + lit(0x5E) + END, lambda r: r["screen"][0] == 0x5E and r["screen"][0x10] == 0 and r["lost"], pre={0x7004: pre_blk})
case("a preload op pointing at $C000 or above is refused",
     b"\xFE" + bytes([0x7F, 0, a2hdr.OP_PRELOAD, 48]) + b"\xFE" + lit(0x5F) + END,
     lambda r: r["screen"][0] == 0x5F and r["lost"] and a2hdr.preload_addr(0, 48) == 0xC000)

# the cycle model the host and encoder use (a2hdr.fast_cycles) against the real code
def run_fast(pokes, entry, ptr, top, zp=None, y=0, other=None):
    """Run fast (or frun) in a bare 6502: (cycles, ptr after or None if refused, writes, X after)."""
    mem = ObservableMemory(); mpu = MPU(memory=mem)
    for i, b in enumerate(open(os.path.join(ROOT, "video.bin"), "rb").read()): mem[0x0E00 + i] = b
    for a_, blob in pokes.items():
        for i, b in enumerate(blob): mem[a_ + i] = b
    if other is not None:
        for i, b in enumerate(other): mem[(0x4000 if top == 0x40 else 0x2000) + i] = int(b)
    mem[0x06], mem[0x07], mem[0x1A] = ptr & 0xFF, ptr >> 8, top
    for a_, v in (zp or {}).items(): mem[a_] = v
    writes = {}
    mem.subscribe_to_write(range(0x10000), lambda a_, v: writes.__setitem__(a_, v))
    for i, b in enumerate([0x20, LABELS[entry] & 0xFF, LABELS[entry] >> 8]): mem[0x0300 + i] = b
    writes.clear()
    mpu.pc, mpu.sp, mpu.y = 0x0300, 0xFF, y
    c0, n = mpu.processorCycles, 0
    while mpu.pc != 0x0303:
        if mpu.pc == LABELS["lost"]:
            return mpu.processorCycles - c0, None, writes, mpu.x
        if mpu.pc == LABELS["chk"]:             # (frun ends in jmp chk)
            return mpu.processorCycles - c0, mem[0x06] | mem[0x07] << 8, writes, mpu.x
        mpu.step(); n += 1
        assert n < 3_000_000, "runaway"
    return mpu.processorCycles - c0, mem[0x06] | mem[0x07] << 8, writes, mpu.x
def run_block(blk, ptr, top, other=None):
    return run_fast({a2hdr.FBUF: blk}, "frun", ptr, top, y=len(blk), other=other)
checked = exact = 0
for f in pfr:                           # every block of the 115200 flipped stream: copy and draw parts
    page, ptr = 1, 0x2000
    for kind, v, end in a2hdr.walk_ops(f):
        if kind == "mark":
            page, ptr = v, 0x2000 * v
        elif kind == "block":
            b_ = f[end - v:end]
            checked += 1
            got = run_block(b_, ptr, 0x20 + 0x20 * page)
            exact += a2hdr.block_cycles(b_, ptr, 0x20 + 0x20 * page) == got[:2]
            break
rng2 = np.random.default_rng(5)
tg = videoconv.with_holes(rng2.integers(0, 256, 0x2000).astype(np.uint8))
rr = [(s_, s_ + int(rng2.integers(1, 60))) for s_ in range(0x1D00, 0x1FA0, 71)] + [(0x1FE0, 0x2000)]
for at in (0x6000, 0x60F4, 0x7FFC, 0x60FC):     # preloaded, crossing pages, ending on the screen's last page
    blob, ctl = videoconv.preload_block(rr, tg, 0x1800, at)
    checked += 1
    got = run_fast({at: blob}, "fast", 0x3800, 0x40, zp={0xD8: ctl & 0xFF, 0xD9: ctl >> 8, 0x17: 0xC0})
    exact += a2hdr.fast_cycles(a2hdr.FastMem(blob, at), ctl, 0x3800, 0x40, 0xC0) == got[:2] and \
        all(got[2].get(0x2000 + a_) == int(tg[a_]) for s_, e_ in rr for a_ in range(s_, e_))
other = tg.copy(); mine = videoconv.blank()
cr = videoconv.copy_runs(mine, other, tg)
for _, cb in videoconv.line_copy_blocks(cr)[:3]:                # copies mid-frame
    checked += 1
    got = run_block(cb, 0x2345, 0x40, other=other)
    exact += a2hdr.block_cycles(cb, 0x2345, 0x40) == got[:2]
print("fast block cycle model: %d of %d blocks exact (cycles and where the line carries on)" % (exact, checked))
expect(exact == checked and checked > 20, "the host's cycle model of a fast block matches the player exactly")

# a block's entries jump into the unrolled code at the offset they hold: every one of the 256 must be safe
jbad = []
for j in range(256):
    for careful in (False, True):       # careful: on the page's last page
        s0 = 0x1F00 if careful else 0x0100
        hop = bytes([255, a2hdr.FAST_HOP] * (s0 // 255)) + bytes([s0 % 255, a2hdr.FAST_HOP])
        for copy in (False, True):
            ent = hop + bytes([1, j]) + bytes([0, a2hdr.FAST_END] * 3)
            b_ = make_fbuf(bytes(range(0x40, 0x80)), [0, a2hdr.FAST_END], ent) if copy else make_fbuf(bytes(range(0x40, 0x80)), ent)
            cyc, ptr_, wr, x_ = run_block(b_, 0x2000, 0x40, other=tg)
            bad_w = [a_ for a_ in wr if not (0x2000 <= a_ < 0x4000 or a_ < 0x200 or 0x1400 <= a_ < 0x1600 or 0x1700 <= a_ < 0x1900)]
            if bad_w or x_ != 0x20:
                jbad.append((j, careful, copy, bad_w[:3], x_))
print("entries jumping to each of the 256 offsets, fast and careful, draw and copy: %d unsafe" % len(jbad), jbad[:4])
expect(not jbad, "any entry, whatever its bytes, writes only on the page being drawn and leaves the slot in X")

FTRIALS = 12                    # fewer than above: every flip in them waits out a screen refresh, which is slow to simulate
good, worst, lost_hits = fault_trials(pfr[:12], 0x4000, 12, FTRIALS)
expect(good == FTRIALS, "flipping: after any random fault, the bytes later frames draw are right (a copy carries what it copies) and nothing outside the pages is touched")
print("fault injection, flipping: %d/%d recovered; worst residual damage %d of 16384 bytes; %d took the discard path" % (good, FTRIALS, worst, lost_hits))

print("--- 6. preload (--flip --preload) ---")
PB = 1200                       # a budget the test clip can't keep up with on the line alone
_, nfr, _ = convert(["--flip", "--baud", str(FAST), "--budget", str(PB)])
lfps, lfr, _ = convert(["--flip", "--preload", "--baud", str(FAST), "--budget", str(PB)])
pl = a2hdr.parse_preload(open(os.path.join(tmp, "clip.a2v"), "rb").read())
lmem = a2hdr.preload_mem(pl)
changes = lambda fr: sum(f[0] != (fr[k - 1][0] if k else 0xFE) for k, f in enumerate(fr))
used = sum(any(k == "preload" for k, _v, _i in a2hdr.walk_ops(f)) for f in lfr)
print("preload %d bytes at $%04X for %d frames; pictures shown: %d with preload, %d without" % (len(pl[1]), pl[0], used, changes(lfr) - 1, changes(nfr) - 1))
expect(pl[0] == a2hdr.PRELOAD_START and used > 0 and changes(lfr) > changes(nfr), "preload is used, and more pictures are shown with it")
lref = np.concatenate([videoconv.blank()] * 2)
dmem = bytearray(lmem)                  # (the decoder writes any store ops into its own copy)
for f in lfr: ref_decode(f, lref, mem=dmem)
sched, total = host.plan_stream(lfr, lfps, FAST, mem=lmem)
r = run_6502(from_plan(sched, FAST), pre={pl[0]: pl[1]})
fl = r["flip_lines"][:len(r["flip_lines"]) - (lfr[-1][0] == 0xFE)]
print("6502 player, host schedule (%.1f s): overruns %d, both pages == decoder: %s, flips in the vertical blank: %s, stray %d" % (
    total, r["over"], r["screen"] + r["page2"] == bytes(lref), all(192 <= y < LINES for y in fl), len(r["stray"]) + len(r["io_bad"]) + len(r["bad_reads"])))
expect(r["over"] == 0 and r["screen"] + r["page2"] == bytes(lref) and not r["lost"] and all(192 <= y < LINES for y in fl)
       and r["onscreen"] == 0 and not r["stray"] and not r["io_bad"] and not r["bad_reads"],
       "preloaded frames play with the host's schedule: no overruns, right pages, flips in the vertical blank, nothing drawn on screen")
# --preload-share first: memory to the busy frames in order, leftover copies on the line
ffps, ffr, _ = convert(["--flip", "--preload", "--preload-share", "first", "--baud", str(FAST), "--budget", str(PB)])
fpl = a2hdr.parse_preload(open(os.path.join(tmp, "clip.a2v"), "rb").read())
fmem = a2hdr.preload_mem(fpl)
fref = np.concatenate([videoconv.blank()] * 2)
dmem = bytearray(fmem)
for f in ffr: ref_decode(f, fref, mem=dmem)
fsched, ftotal = host.plan_stream(ffr, ffps, FAST, mem=fmem)
r = run_6502(from_plan(fsched, FAST), pre={fpl[0]: fpl[1]})
fl = r["flip_lines"][:len(r["flip_lines"]) - (ffr[-1][0] == 0xFE)]
print("--preload-share first: %d bytes preloaded, %d pictures; 6502 player: overruns %d, both pages == decoder: %s" % (
    len(fpl[1]), changes(ffr) - 1, r["over"], r["screen"] + r["page2"] == bytes(fref)))
expect(len(fpl[1]) > 0 and changes(ffr) > changes(nfr) and r["over"] == 0 and r["screen"] + r["page2"] == bytes(fref)
       and not r["lost"] and all(192 <= y < LINES for y in fl) and r["onscreen"] == 0
       and not r["stray"] and not r["io_bad"] and not r["bad_reads"],
       "--preload-share first: more pictures than without preload, and they play with the host's schedule just as cleanly")
# the host running late: a piece after a quiet gap keeps the whole gap after the piece before it actually went
bt = 10 / FAST
kept, drift = True, 0.0
for late_k in range(1, 12):
    clock, line_end = 0.0, 0.0
    for k, (_when, data, at) in enumerate(host.send_times(sched[:60], FAST)):
        t = max(at(0.0), clock) + (0.004 if k == late_k else 0)     # this one goes 4 ms late
        start = max(t, line_end)
        if k and sched[k][2] == "rest":
            kept &= start - line_end >= sched[k][0] - (sched[k - 1][0] + len(sched[k - 1][1]) * bt) - 1e-9
        at.sent(t); clock, line_end = t, start + len(data) * bt
    drift = max(drift, start - sched[59][0])
print("host running 4 ms late on one piece: quiet gaps kept whole: %s; the last of 60 pieces goes %.1f ms late" % (kept, drift * 1000))
# a frame that ends drawing from memory (the whole picture fitted there, so nothing follows
# the op): the next frame waits out that drawing even when the frame itself went late
k_, end_ = next((k, e) for k, f in enumerate(lfr) for kind, _v, e in a2hdr.walk_ops(f) if kind == "preload")
two = [lfr[k_][:end_], b"\xFE"]
mem_ = bytearray(lmem)
for f in lfr[:k_]:
    a2hdr.frame_waits(f, 1, mem_)                       # (any store ops before it)
cuts, _ = a2hdr.frame_waits(two[0], 1, bytearray(mem_))
wait = cuts[-1][1] if cuts and cuts[-1][0] == len(two[0]) else 0
s2, _ = host.plan_stream(two, 1000, FAST, mem=bytearray(mem_))     # (the second frame due at once)
clock, line_end, frame_end, start = 0.0, 0.0, 0.0, 0.0
for j, (_when, data, at) in enumerate(host.send_times(s2, FAST)):
    t = max(at(0.0) + (0.004 if s2[j][2] == "frame" and j < 3 else 0), clock)     # the first frame goes 4 ms late
    start = max(t, line_end)
    if s2[j][2] == "frame" and data == two[1]:
        break
    if data:                                            # (the empty piece only marks the quiet time)
        frame_end = max(frame_end, start + len(data) * bt)
    at.sent(t); clock, line_end = t, start + len(data) * bt
print("a frame ending in a preloaded draw (%.2f ms): the next frame starts %.2f ms after it, the frame having gone 4 ms late" % (
    wait * 1000, (start - frame_end) * 1000))
expect(wait > 0 and start >= frame_end + wait - 1e-9,
       "stream: after a frame that ends drawing from memory, a late host still leaves the player that time")
expect(kept and drift < 0.004, "stream: a late piece never shortens the quiet gap after it, and the lateness doesn't pile up")

# --src-fps: each output frame is the source frame on screen at its time
SR = os.path.join(tmp, "rate"); os.makedirs(SR)
for i in range(6):
    Image.new("RGB", (8, 8), (i * 40, 0, 0)).save(os.path.join(SR, "f%d.png" % i))
def picked(fps, src_fps, max_seconds=None):
    return [f.getpixel((0, 0))[0] // 40 for f in videoconv.load_frames(SR, fps, src_fps, max_seconds)]
for fps, src, want in ((10, 5, [0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5]), (5, 5, [0, 1, 2, 3, 4, 5]),
                       (2, 6, [0, 3]), (4, 6, [0, 1, 3, 4]), (15, 5, [0, 0, 0, 1, 1, 1, 2, 2, 2, 3, 3, 3, 4, 4, 4, 5, 5, 5])):
    expect(picked(fps, src) == want, "--src-fps %d --fps %d: frames %s" % (src, fps, picked(fps, src)))
expect(picked(10, 5, 0.5) == [0, 0, 1, 1, 2], "--src-fps below --fps stops at --max-seconds")

# ffmpeg is asked for only the --max-seconds kept, not the whole movie, and its temporary folder is always removed
import shutil
from types import SimpleNamespace
calls, folders = [], []
def fake_ffmpeg(cmd, **kw):
    calls.append(cmd); folders.append(os.path.dirname(cmd[-1]))
    for i in range(3): Image.new("RGB", (8, 8)).save(cmd[-1] % (i + 1))
    return SimpleNamespace(returncode=0, stderr="")
real_run, real_which = subprocess.run, shutil.which
subprocess.run, shutil.which = fake_ffmpeg, lambda name: "/usr/bin/ffmpeg"
try:
    movie = os.path.join(tmp, "movie.mp4"); open(movie, "wb").close()
    videoconv.load_frames(movie, 5, 5, 2.5); videoconv.load_frames(movie, 5, 5, None)
finally:
    subprocess.run, shutil.which = real_run, real_which
expect(calls[0][calls[0].index("-t") + 1] == "2.5" and calls[0].index("-t") < calls[0].index("-i"), "ffmpeg is told to stop after --max-seconds")
expect("-t" not in calls[1], "ffmpeg reads the whole clip without --max-seconds")
expect(not any(os.path.exists(f) for f in folders), "ffmpeg's temporary frames are removed")
finish("test_video")
