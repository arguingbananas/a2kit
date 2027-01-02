"""Robot speech: the text's words and pronunciation, what goes to the speech chip, and the real
say.bin in a py65 6502 simulator with a model of the SSI-263 and its VIA: every sound reaches the
chip's registers in order, only when the chip is ready, in any slot; a key and a missing chip stop it."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from py65.devices.mpu6502 import MPU
from py65.devices.mpu65c02 import MPU as MPU65C02
from py65.memory import ObservableMemory

import speech
from testlib import expect, finish

# ---- text ----
said = [(" ".join(w), e) for w, e in speech.phrases("Dr. Lee paid $25, or 3.5%! In 1979? The 2nd of 1,024 -- OK")]
expect(said == [("doctor Lee paid twenty five dollars", ","), ("or three point five percent", "!"), ("In nineteen seventy nine", "?"),
                ("The second of one thousand twenty four", ","), ("OK", ".")], "numbers, money and abbreviations become words: %r" % said)
SAID = {"I said no. Then we left.": "I said no. Then we left.", "No. 5 is alive": "number five is alive.", "Apples, pears, etc.": "Apples, pears, et cetera.",
        "It costs $3.50 today": "It costs three dollars and fifty cents today.", "$1 or $5 million": "one dollar or five million dollars.", "a caf\u00e9\u2026 na\u00efve": "a cafe. naive.",
        "At 5 p.m. today.": "At five P M today.", "The U.S.A. is big.": "The U S A is big.", "open boot.dsk now": "open boot dot dsk now.", "THE BIG DOG RAN AWAY.": "the big dog ran away.",
        "It ends at 5 p.m. We left.": "It ends at five P M. We left.", "a $50 B&B": "a fifty dollars B and B.", "$3 K-cups": "three dollars K cups.", "$5 million": "five million dollars.", "The 1,000th visitor": "The one thousandth visitor.", "$100k, $5m or $2bn": "one hundred thousand dollars, five million dollars or two billion dollars.",
        "48 KB, 1.5 MHz": "forty eight kilobytes, one point five megahertz.", "Mr. Fox vs. Dr. No": "mister Fox versus doctor No."}
for text, want in SAID.items():
    got = " ".join(" ".join(w) + e for w, e in speech.phrases(text)).replace(speech.SPELL, " ")
    expect(got == want, "%r is read as %r" % (text, got))
expect([speech.number_words(n) for n in (0, 13, 40, 99, 100, 2001)] == ["zero", "thirteen", "forty", "ninety nine", "one hundred", "two thousand one"], "numbers")
for word, want in (("speech", "S P IY1 CH"), ("computers", "K AH0 M P Y UW1 T ER0 Z"), ("best", "B EH1 S T"), ("making", "M EY1 K IH0 NG"),
                   ("nation", "N EY1 SH AH0 N"), ("changes", "CH EY1 N JH IH0 Z"), ("walked", "W AO1 K T"), ("USB", "Y UW1 EH1 S B IY1"), ("birches", "B ER1 CH IH0 Z"), ("shed", "SH EH1 D"), ("fed", "F EH1 D"), ("bled", "B L EH1 D"), ("judges", "JH AH1 JH IH0 Z"),
                   ("bridge", "B R IH1 JH"), ("finger", "F IH1 NG G ER0"), ("longer", "L AO1 NG G ER0"), ("singer", "S IH1 NG ER0"), ("danger", "D EY1 N JH ER0"),
                   ("flying", "F L AY1 IH0 NG"), ("carrying", "K AE1 R IY0 IH0 NG"), ("remove", "R IH0 M UW1 V"), ("provided", "P R AH0 V AY1 D IH0 D"),
                   ("described", "D IH0 S K R AY1 B D"), ("automatically", "AO2 T AH0 M AE1 T IH0 K L IY0"), ("based", "B EY1 S T"), ("locally", "L OW1 K AH0 L IY0"),
                   ("better", "B EH1 T ER0"), ("something", "S AH1 M TH IH2 NG"), ("queues", "K Y UW1 Z"), ("closed", "K L OW1 Z D"), ("increased", "IH0 N K R IY1 S T"),
                   ("IBM's", "AY1 B IY1 EH1 M Z"), ("CPUs", "S IY1 P IY1 Y UW1 Z"), ("loss", "L AO1 S"), ("kindness", "K AY1 N D N AH0 S"), ("goodness", "G UH1 D N AH0 S"), ("bother", "B AA1 DH ER0"), ("rises", "R AY1 Z IH0 Z"), ("search", "S ER1 CH")):
    got = " ".join(speech.pronounce(word))
    expect(got == want, "%s is %s" % (word, got))
bad = []
words = set("".join(c if c.isalpha() else " " for c in open(os.path.join(HERE, "..", "docs", "MANUAL.md"), encoding="utf-8").read()).split())
for word in words | set("zzz qu aeiou x strengths rhythm queue eye Aaaa".split()):
    if word.isascii():
        base = [p.rstrip("012") for p in speech.pronounce(word)]
        if not base or not set(base) <= set(speech.SOUNDS):
            bad.append(word)
expect(not bad, "every word of the manual has a pronunciation the chip can say (%d words) %s" % (len(words), bad[:5]))

# ---- the chip's registers ----
text = "Hello. I am an Apple two computer. Are you ready?"
data = speech.chip(speech.speak(text))
expect(len(data) % 5 == 0 and not any(data[i + 3] & 0x80 for i in range(0, len(data), 5)), "no sound looks like the end mark")
long = speech.chip([(0x01, 300, 100.0, 12), (0x24, 300, 100.0, 12)])
expect([long[i] & 63 for i in range(0, len(long), 5)] == [1] * (len(long) // 5 - 1) + [0x24], "a long vowel is sent in parts, a stop is not")
hz = [speech.XCK / (8 * (4096 - (2048 + (d >> 3) * 64))) for d in (speech.chip([(1, 64, f, 12)])[1] for f in (80, 101, 150))]
expect(all(abs(h / f - 1) < 0.04 for h, f in zip(hz, (80, 101, 150))), "the pitch comes out within 4%%: %s" % hz)
high, low = (speech.chip([(1, 64, f, 12)])[1] for f in (5000, 1))
expect(high >> 3 == 31 and low >> 3 == 0, "a pitch out of range stays at the limit")


# ---- the player ----
class Chip:
    """An SSI-263 at $Cn40 whose A/!R line sets CA1's flag in the VIA at $Cn80."""
    def __init__(self, mem, mpu, slot, present=True):
        self.mpu, self.base, self.present = mpu, 0xC000 + 0x100 * slot, present
        self.regs, self.ready_at, self.flag, self.mode = [0, 0, 0, 0x80, 0], None, False, None
        self.sounds, self.early, self.stray, self.key, self.ddra, self.reads = [], 0, [], 0, None, 0
        mem.subscribe_to_write(range(0xC000, 0xC800), self.store)
        mem.subscribe_to_read(range(0xC000, 0xC800), self.load)

    def tick(self):
        if self.ready_at is not None and self.mpu.processorCycles >= self.ready_at:
            self.ready_at, self.flag = None, True

    def store(self, addr, v):
        self.tick()
        if addr == 0xC010:
            self.key = 0
            return
        if addr & 0xFF00 != self.base:
            self.stray.append(addr)
            return
        reg = addr & 0xFF
        if not self.present:
            return
        if reg == 0x83:
            self.ddra = v
        elif reg == 0x8D:
            self.flag = self.flag and not v & 2
        elif 0x40 <= reg <= 0x44:
            old, self.regs[reg - 0x40] = self.regs[reg - 0x40], v
            on = not self.regs[3] & 0x80
            if reg == 0x43 and old & 0x80 and on:
                self.mode = self.regs[0] >> 6
            if reg == 0x40 and on:
                self.early += self.ready_at is not None and len(self.sounds) > 0
                self.sounds.append(bytes(self.regs))
                self.ready_at = None if self.deaf else self.mpu.processorCycles + 4096 * (16 - (self.regs[2] >> 4)) * (4 - (v >> 6))
        elif reg != 0x8C:
            self.stray.append(addr)

    def load(self, addr):
        self.tick()
        if addr == 0xC000:
            return self.key
        if addr == 0xC010:
            self.key = 0
            return 0
        if not self.present:                        # an empty slot: the screen's bytes, always another one
            self.reads += 1
            return b"\xa0\xc1\xb2\xcb\xc9\xd4\x55"[self.reads % 7]
        if addr == self.base + 0x83:
            return self.ddra
        return 2 if addr == self.base + 0x8D and self.flag else 0


def run(data, slot=4, present=True, key_at=None, cpu=MPU, limit=30e6, deaf=False):
    mem = ObservableMemory()
    mpu = cpu(memory=mem)
    img = speech.player_image(slot, data)
    mem[speech.PLAYER:speech.PLAYER + len(img)] = list(img)
    c = Chip(mem, mpu, slot, present)
    c.deaf = deaf
    c.key = 0xC1                                    # a key pressed before it starts doesn't count
    mem[0x1FE], mem[0x1FF] = 0xFF, 0x02             # it returns to $0300
    mpu.sp, mpu.pc, mpu.p = 0xFD, speech.PLAYER, mpu.p | mpu.CARRY
    while mpu.pc != 0x0300 and mpu.processorCycles < limit:
        mpu.step()
        if key_at and mpu.processorCycles > key_at:
            c.key, key_at = 0xC1, None
    return c, mem[speech.STATUS_ADDR], mpu


want = [data[i:i + 5] for i in range(0, len(data), 5)]
for slot in range(1, 8):
    for cpu in (MPU, MPU65C02) if slot == 4 else (MPU,):
        c, how, mpu = run(data, slot, cpu=cpu)
        expect(c.sounds == want and how == 1 and mpu.pc == 0x0300, "slot %d: all %d sounds, in order, to the end" % (slot, len(want)))
        expect(not c.early and not c.stray and c.mode == 3, "slot %d: each waits for the one before it, and no other address is touched" % slot)
        expect(c.regs[3] & 0x80 and not mpu.p & mpu.CARRY and mpu.sp == 0xFF, "slot %d: the chip is switched off, and the receiver listens again" % slot)
took, secs = mpu.processorCycles / speech.XCK, speech.seconds(data)
expect(abs(took - secs) < 0.05, "it takes as long as the computer says: %.2f s, %.2f s" % (took, secs))
c, how, mpu = run(data, key_at=1000000)
expect(how == 2 and 0 < len(c.sounds) < len(want) and c.key == 0 and c.regs[3] & 0x80 and mpu.processorCycles < 1001000, "a key stops it at once")
c, how, mpu = run(data, present=False)
expect(how == 3 and mpu.pc == 0x0300 and mpu.processorCycles < 1000 and mpu.sp == 0xFF and not mpu.p & mpu.CARRY, "an empty slot is found out at once")
c, how, mpu = run(data, deaf=True)
expect(how == 3 and mpu.pc == 0x0300 and mpu.processorCycles < 300000, "a Mockingboard with no speech chip: it gives up after %.2f s" % (mpu.processorCycles / speech.XCK))
c, how, mpu = run(speech.chip([(1, 64, 100.0, 12)]) * 400, limit=60e6)
expect(how == 1 and len(c.sounds) == 400, "sounds over many pages")


# ---- the command ----
def play_with_fake(text, size=4.2, stops=None, status=b"\x01"):
    """main() with an Apple II that doesn't answer until the speech is over; each failed read takes 4.2 s. stops: it is over after that many seconds already"""
    import contextlib
    import io
    import time

    import send
    now, over = [0.0], []
    class Sender:
        def __init__(self, port): pass
        def send_blob(self, d, addr): over.append(stops or speech.seconds(d[0x100:-5]))
        def finish(self, addr): return True
    def read(port, addr, n, retries=5):
        if now[0] < over[0]:
            now[0] += size
            raise OSError("no answer")
        return status
    kept = send.Sender, send.open_port, send.read_memory, time.sleep, time.time, sys.argv
    send.Sender, send.open_port, send.read_memory, sys.argv = Sender, lambda *a: None, read, ["say", text, "--port", "x"]
    time.sleep = lambda s: now.__setitem__(0, now[0] + s)
    time.time = lambda: now[0]
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            try:
                speech.main()
            except SystemExit as e:
                print(e, file=err)
    finally:
        send.Sender, send.open_port, send.read_memory, time.sleep, time.time, sys.argv = kept
    return err.getvalue(), now[0] - over[0]


a_m = speech.phrases("10 a.m.")[0][0][-1]
expect(speech.pronounce(a_m) == ["EY1", "EH1", "M"], "a.m. is spelled out: %r" % a_m)
for loud in ("DIDN'T", "HADN'T", "LET'S", "CAN'T", "IT'S"):
    expect(speech.pronounce(loud) == speech.pronounce(loud.lower()), "%s is a word, not initials" % loud)
for text in ("Hello.", "One two three.", "A longer sentence, to see that the end is waited for."):
    said, after = play_with_fake(text)
    expect("spoken to the end" in said and after < 5, "a2kit say waits for the end of %r" % text)

story = "This is a long story. " * 60
said, after = play_with_fake(story, stops=0.2, status=b"\x03")
expect("no speech chip" in said and after < 1, "no chip: a2kit say says so at once, also for a long text")
said, after = play_with_fake(story, stops=20, status=b"\x02")
expect("stopped by a key" in said and after < 35, "a key: noticed before the text would have ended")
said, after = play_with_fake("Hello.", stops=1e9)
expect("doesn't answer after the speech" in said, "an Apple II that never answers again")


def say(*args):
    return subprocess.run([sys.executable, os.path.join(HERE, "a2kit.py"), "say", *args], capture_output=True, text=True)


r = say("Hello there.", "--phones")
expect(r.returncode == 0 and "s of speech" in r.stderr and "HH AH0 L OW1" in r.stdout, "a2kit say converts without a port")
for args, says in ((("...",), "nothing to say"), ((), "give the text"), (("x", "--mockingboard", "8"), "a slot, 1-7"), (("x", "--pitch", "20"), "70-250"),
                   (("x", "--speed", "nan"), "0.5-2"), (("many words " * 4000,), "too long")):
    r = say(*args)
    expect(r.returncode != 0 and says in r.stderr and "Traceback" not in r.stderr, "a2kit say refuses: %s" % says)
finish("speech")
