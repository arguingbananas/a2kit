"""Mockingboard sound: run the real sequencer.bin and mbplay.bin in a py65 6502
simulator with a model of the Mockingboard's two VIAs and AY chips, and check
that every sample reaches both AYs' volume registers in order, 128 cycles
apart (140 at each page change, as with the speaker), in the right slot only;
that a language card's part of the sound plays after main RAM's; and that the
converter, its preview and the show file's mockingboard key behave."""
import os, subprocess, sys, wave
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np
from py65.devices.mpu6502 import MPU
from py65.devices.mpu65c02 import MPU as MPU65C02
from py65.memory import ObservableMemory
import show as a2kit, a2hdr, audioconv
import testlib
from testlib import expect, finish

ROOT = os.path.join(HERE, "..")
SEQ = open(os.path.join(ROOT, "sequencer.bin"), "rb").read()
MBP = open(os.path.join(ROOT, "mbplay.bin"), "rb").read()
tmp = testlib.tempdir()


def tone(path, seconds, f=440.0, rate=22050):
    t = np.arange(int(seconds * rate)) / rate
    w = wave.open(path, "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
    w.writeframes((0.7 * np.sin(2 * np.pi * f * t) * 32767).astype("<i2").tobytes()); w.close()


tone(os.path.join(tmp, "s.wav"), 0.3, 300)
tone(os.path.join(tmp, "t.wav"), 0.2, 700)


class Board:
    """A Mockingboard: two 6522 VIAs at $Cn00 and $Cn80, each driving an AY-3-8910
    through port A (data) and port B bits 0-2 (BC1, BDIR, /RESET). Logs every
    register write as (cycle, chip, register, value), and any touch of the slot's
    other addresses or another slot's ROM space."""
    def __init__(self, mem, mpu, slot):
        self.mpu, self.base = mpu, 0xC000 + 0x100 * slot
        self.ora, self.latch, self.ddr = [0, 0], [None, None], {}
        self.writes, self.resets, self.stray = [], [0, 0], []
        mem.subscribe_to_write(range(0xC000, 0xC800), self.store)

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
                self.resets[chip] += 1
            elif v & 7 != 4:
                self.stray.append(addr)
        else:
            self.stray.append(addr)


def run(table=None, slot=4, cpu=MPU, direct=None, mem_init=(), i_flag=False):
    """Run the sequencer on `table` (or call mbplay directly: direct = (slot, aptr page,
    pages)); returns (board, mpu, soft-switch reads)."""
    mem = ObservableMemory(); mpu = cpu(memory=mem)
    board = Board(mem, mpu, slot)
    lc, clicks = [], []
    mem.subscribe_to_read([0xC080, 0xC082], lambda a: (lc.append((a, mpu.processorCycles)), 0)[1])
    mem.subscribe_to_read([0xC030], lambda a: (clicks.append(mpu.processorCycles), 0)[1])
    board.clicks = clicks
    for addr, data in mem_init:
        for i, b in enumerate(data): mem[addr + i] = b
    for i, b in enumerate(SEQ): mem[0x0C00 + i] = b
    for i, b in enumerate(MBP): mem[a2hdr.MBPLAY_ADDR + i] = b
    if direct:
        s, page, pages = direct
        mem[0x06], mem[0x07], mem[0xEB] = 0, page, pages
        mpu.a = s
        call = [0x20, 0x00, a2hdr.MBPLAY_ADDR >> 8, 0x00]
    else:
        for i, b in enumerate(table): mem[a2kit.TABLE_ADDR + i] = b
        call = [0x20, 0x00, 0x0C, 0x00]
    for i, b in enumerate(call): mem[0x0280 + i] = b
    mpu.pc, mpu.sp = 0x0280, 0xFF
    mpu.p = (mpu.p | 4) if i_flag or direct else (mpu.p & ~4)
    n = 0
    while mpu.pc != 0x0283:
        mpu.step(); n += 1
        assert n < 8_000_000, "runaway"
    return board, mpu, lc


def nibbles(data):
    return list(audioconv.unpack_nibbles(data))


def vol(board, chip):
    return [(c, v) for c, ch, r, v in board.writes if ch == chip and r == 8]


# --- a show: a Mockingboard sound in slot 4, a speaker sound, a Mockingboard sound in slot 4 again ---
open(os.path.join(tmp, "show.toml"), "w").write('''
[[scene]]
audio = "s.wav"
mockingboard = 4
[[scene]]
audio = "t.wav"
[[scene]]
audio = "t.wav"
mockingboard = 4
''')
plan = a2kit.build(os.path.join(tmp, "show.toml"))
for addr, data, label in plan: print("  plan $%04X %6d  %s" % (addr, len(data), label))
expect([l for _, _, l in plan].count("Mockingboard player") == 1, "the Mockingboard player is uploaded once")
expect(any(a == a2hdr.MBPLAY_ADDR and d == MBP for a, d, _ in plan), "the player goes to $1900")
sounds = [d for a, d, l in plan if a >= a2kit.AUDIO_START and "->" in l]
table = [d for a, d, _ in plan if a == a2kit.TABLE_ADDR][0]
expect(table[0] == a2kit.OP_PLAYMB and table[1] == 4 and table[6] == a2kit.OP_PLAY and table[12] == a2kit.OP_PLAYMB,
       "the scene table plays sound 1 and 3 on the Mockingboard in slot 4 and sound 2 on the speaker")
mem_init = [(a, d) for a, d, _ in plan]
board, mpu, _ = run(table, mem_init=mem_init)
v0, v1 = vol(board, 0), vol(board, 1)
want = nibbles(sounds[0]) + [0] + nibbles(sounds[2]) + [0]
expect([v for _, v in v0] == want, "left AY: the volume writes are the samples of both sounds, each followed by silence (%d writes)" % len(v0))
expect([v for _, v in v1] == want, "right AY: the same")
n1 = len(nibbles(sounds[0]))
expect(all(b[0] - a[0] == 4 for a, b in list(zip(v0, v1))[:n1]), "the right AY gets each sample 4 cycles after the left")
expect(not board.stray, "nothing written outside the slot's VIA registers (%s)" % ["$%04X" % a for a in board.stray[:4]])
expect(board.resets == [2, 2], "each AY is reset once per Mockingboard sound")
expect(all(board.ddr.get((c, r)) == want_v for c in (0, 1) for r, want_v in ((3, 0xFF), (2, 0x07))),
       "both VIAs: port A all outputs, port B's three control lines outputs")
mix = [(ch, v) for _, ch, r, v in board.writes if r == 7]
expect(mix == [(0, 0x3F), (1, 0x3F)] * 2, "tone and noise off on every channel before each sound")
others = [(ch, r) for _, ch, r, v in board.writes if r not in (7, 8)]
expect(not others, "no other AY register is written (%s)" % others[:4])
expect(len(board.clicks) == 2 * len(nibbles(sounds[1])) and v0[n1][0] < board.clicks[0] < board.clicks[-1] < v0[n1 + 1][0],
       "the speaker sound between them plays on the speaker, after the first Mockingboard sound and before the second")
expect(not (mpu.p & 4), "interrupts restored (clear) after the show")

# timing: 128 cycles a sample, 12 more at each page change, exactly as the preview models it
first = [c for c, _ in v0[:n1]]
gaps = [b - a for a, b in zip(first, first[1:])]
bad = [g for g in gaps if g != a2hdr.SPEAKER_PLAYER_CYCLES]
print("period: %d x 128 cycles, others %s" % (len(gaps) - len(bad), sorted(set(bad))))
expect(set(bad) <= {140} and len(bad) == len(sounds[0]) // 256 - 1, "128 cycles a sample, 140 at each page change")
model, _ = audioconv.speaker_edges(sounds[0])
expect([c - first[0] for c in first] == list(model), "the preview's timing model matches the real player cycle for cycle")

# the 65C02 plays it at the same cycles
board_c, _, _ = run(table, cpu=MPU65C02, mem_init=mem_init)
expect(board_c.writes == board.writes, "65C02: the same writes at the same cycles")

# every slot: the player's addresses are patched for the slot it is given
for s in range(1, 8):
    page = bytes((i * 7 + s) & 0xFF for i in range(256))
    b, _, _ = run(direct=(s, 0x60, 1), slot=s, mem_init=[(0x6000, page)])
    ok = [v for _, v in vol(b, 0)] == nibbles(page) + [0] == [v for _, v in vol(b, 1)] and not b.stray
    expect(ok, "slot %d: all 512 samples reach both AYs in slot %d, nothing elsewhere" % (s, s))

b, _, _ = run(direct=(0, 0x60, 1), slot=1, mem_init=[(0x6000, bytes(range(256)))])
expect(not b.writes and not b.stray, "slot 0 plays nothing and writes nothing")

# a sound that runs past $BFFF carries on in a language card at $D000, which is read only around its part
pages = {0xBE: 1, 0xBF: 2, 0xD0: 3, 0xD1: 4}
init = [(p << 8, bytes([(k << 4) | (i & 15) for i in range(256)])) for p, k in pages.items()]
b, _, lc = run(direct=(4, 0xBE, 4), mem_init=init)
got = [v for _, v in vol(b, 0)]
expect(got == sum((nibbles(d) for _, d in init), []) + [0], "language card: $BE00-$BFFF, then $D000-$D1FF, in order")
card_start = vol(b, 0)[1024][0]
expect([a for a, _ in lc] == [0xC080, 0xC082] and vol(b, 0)[1023][0] < lc[0][1] < card_start < vol(b, 0)[-2][0] < lc[1][1],
       "the card's RAM is switched in just for its part and ROM switched back after")
b, _, lc = run(direct=(4, 0x60, 2), mem_init=[(0x6000, bytes(512))])
expect(lc == [], "a sound all in main RAM never touches the language card switches")

# zero pages plays nothing (a hand-made table; show never writes one)
b, _, _ = run(a2kit.entry(a2kit.OP_PLAYMB, 4, 0x60, 0) + a2kit.entry(a2kit.OP_END))
expect(not b.writes and not board.stray, "a Mockingboard play of 0 pages touches nothing")

# --- the converter ---
rate = a2hdr.SPEAKER_RATE
x = 0.9 * np.sin(2 * np.pi * 300 * np.arange(int(0.5 * rate)) / rate)
lv = audioconv.ay_levels(x)
y = audioconv.AY_LEVELS[lv]
mid = slice(int(0.05 * rate), int(0.45 * rate))
r = np.corrcoef(y[mid], x[mid])[0, 1]
expect(lv.max() <= 15 and lv[0] == 0 and lv[-1] == 0, "levels 0-15, starting and ending silent")
expect(r > 0.97, "the AY levels follow the sound (correlation %.3f)" % r)
plain = audioconv.ay_levels(x, dither=False)
expect(np.corrcoef(audioconv.AY_LEVELS[plain][mid], x[mid])[0, 1] > 0.9, "without dither too")
data = audioconv.convert(os.path.join(tmp, "s.wav"), mockingboard=True)
expect(len(data) % 256 == 0 and data[-1] == 0, "Mockingboard sound is padded to whole pages with silence (level 0)")
pv = audioconv.mockingboard_preview(data)
expect(abs(len(pv) / audioconv.PREVIEW_RATE - len(data) * 2 / rate) < 0.01 and pv.std() > 1000,
       "the Mockingboard preview lasts as long as the sound and isn't silent (%.2f s)" % (len(pv) / audioconv.PREVIEW_RATE))
out = os.path.join(tmp, "mb.a2b")
subprocess.run([sys.executable, os.path.join(HERE, "audioconv.py"), os.path.join(tmp, "s.wav"), "-o", out,
                "--mockingboard", "--preview", os.path.join(tmp, "mb.wav")], check=True, capture_output=True)
btype, cycles, payload = a2hdr.unpack(open(out, "rb").read())
expect(btype == a2hdr.TYPE_AUDIO_MB and cycles == 128 and payload == data, "audio --mockingboard writes a type 6 block of the same data")
expect(wave.open(os.path.join(tmp, "mb.wav")).getnframes() == len(pv), "audio --mockingboard --preview writes the Mockingboard preview")

# --- the show file's key ---
for bad_val in ("true", "0", "8", '"4"', "4.0"):
    open(os.path.join(tmp, "bad.toml"), "w").write('[[scene]]\naudio = "s.wav"\nmockingboard = %s\n' % bad_val)
    try:
        a2kit.build(os.path.join(tmp, "bad.toml"))
        expect(False, "mockingboard = %s is refused" % bad_val)
    except ValueError as e:
        expect("mockingboard must be the card's slot, 1-7" in str(e), "mockingboard = %s is refused (%s)" % (bad_val, e))
open(os.path.join(tmp, "img.toml"), "w").write('[[scene]]\nwait = 1\nmockingboard = 4\n')
try:
    a2kit.build(os.path.join(tmp, "img.toml"))
    expect(False, "mockingboard on a wait scene is refused")
except ValueError as e:
    expect("unknown key(s) for a wait scene: mockingboard" in str(e), "mockingboard on a wait scene is refused (%s)" % e)
open(os.path.join(tmp, "speaker.toml"), "w").write('[[scene]]\naudio = "s.wav"\n')
expect(not any(a == a2hdr.MBPLAY_ADDR for a, _, _ in a2kit.build(os.path.join(tmp, "speaker.toml"))),
       "a show without Mockingboard sound doesn't upload the player")
finish("test_mockingboard")
