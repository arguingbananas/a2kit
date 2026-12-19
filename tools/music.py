#!/usr/bin/env python3
"""music: AY-3-8910 music for a Mockingboard, from YM or VGM files.

  music.py tune.ym --preview tune.wav      (hear it as the Mockingboard will play it)
  music.py tune.vgz                       (how long it is, and how many bytes it takes)

Reads the register changes of a tune written for an AY-3-8910 or YM2149 sound
chip and turns them into register writes for a Mockingboard's AY chips, whose
clock is the Apple II's own (about 1.02 MHz): tone, noise and envelope periods
are rescaled from the tune's clock, so it plays at its own pitch. Both of the
card's chips play the tune (it has one chip's three voices), so it comes from
both sides. `a2kit video --music` puts it under a video's picture.

Formats:
  YM   YM2!, YM3!, YM3b, YM5! and YM6! register dumps (Atari ST, Amstrad CPC,
       ZX Spectrum and others). Most YM files are LHA archives: unpack them
       first (`lha x tune.ym` or `7z x tune.ym`), which gives the plain file.
       YM5/YM6 special effects (digidrums, SID voices, sync buzzer) are left out.
  VGM  .vgm and gzipped .vgz files with AY-3-8910 (or YM2149) writes. Only the
       first AY is used; other chips in the file are ignored.

--preview renders the writes through a model of the AY (tone, noise, envelope
and the chip's volume curve), at the times they would be written.
"""
import argparse
import gzip
import struct
import sys
import wave
import zlib

import numpy as np

import a2hdr
import audioconv

MB_CLOCK = a2hdr.CPU_HZ             # the Mockingboard's AYs run on the Apple II's clock
PREVIEW_RATE = 44100
GROUP = 0.002                       # VGM writes this close together go in one event (seconds)
# register masks: the bits an AY uses (the rest are YM5/YM6 effect flags, or the I/O ports)
MASK = (0xFF, 0x0F, 0xFF, 0x0F, 0xFF, 0x0F, 0x1F, 0x3F, 0x1F, 0x1F, 0x1F, 0xFF, 0xFF, 0x0F)
ENV_SHAPE = 13


class MusicError(ValueError):
    pass


class Tune:
    """A tune as the source chip played it: clock (Hz) and events [(seconds, [(reg, value)])]."""
    def __init__(self, clock, events, title="", author="", loop=None):
        self.clock, self.events, self.title, self.author, self.loop = clock, events, title, author, loop

    @property
    def seconds(self):
        return self.events[-1][0] if self.events else 0.0


# ---------------------------------------------------------------- loading

def load(path):
    data = open(path, "rb").read()
    if data[:2] == b"\x1f\x8b":
        try:
            data = gzip.decompress(data)
        except (OSError, EOFError, zlib.error) as e:
            raise MusicError("%s: not a gzip file it can read (%s)" % (path, e)) from None
    if data[:4] == b"Vgm ":
        try:
            return load_vgm(data, path)
        except struct.error:
            raise MusicError("%s: damaged VGM file (it ends part way through a command)" % path) from None
    if data[:2] == b"YM":
        return load_ym(data, path)
    if len(data) > 7 and data[2:5] == b"-lh" and data[6:7] == b"-":
        raise MusicError("%s is an LHA archive: unpack it first (lha x FILE, or 7z x FILE) and use the file inside" % path)
    raise MusicError("%s: not a YM or VGM file" % path)


def _cstr(data, pos):
    end = data.index(b"\0", pos)
    return data[pos:end].decode("latin-1"), end + 1


def load_ym(data, path="tune"):
    """YM2!/YM3!/YM3b (50 Hz, 2 MHz, 14 registers) and YM5!/YM6! files."""
    tag = data[:4]
    try:
        if tag in (b"YM2!", b"YM3!", b"YM3b"):
            body = data[4:]
            loop = None
            if tag == b"YM3b":
                loop = struct.unpack("<I", body[-4:])[0]
                body = body[:-4]
            if len(body) % 14:
                raise MusicError("%s: its register data isn't a whole number of frames" % path)
            n = len(body) // 14
            regs = np.frombuffer(body, dtype=np.uint8).reshape(14, n).T
            return _ym_events(regs, 50, 2000000, loop, "", "")
        if tag in (b"YM5!", b"YM6!"):
            if data[4:12] != b"LeOnArD!":
                raise MusicError("%s: not a YM5/YM6 file (no LeOnArD! signature)" % path)
            n, attr, ndrums, clock, rate, loop, extra = struct.unpack(">IIHIHIH", data[12:34])
            pos = 34 + extra
            for _ in range(ndrums):
                (size,) = struct.unpack(">I", data[pos:pos + 4])
                pos += 4 + size
            title, pos = _cstr(data, pos)
            author, pos = _cstr(data, pos)
            _comment, pos = _cstr(data, pos)
            raw = np.frombuffer(data[pos:pos + 16 * n], dtype=np.uint8)
            if len(raw) != 16 * n:
                raise MusicError("%s: cut short: %d frames need %d bytes of registers" % (path, n, 16 * n))
            regs = raw.reshape(16, n).T if attr & 1 else raw.reshape(n, 16)
            return _ym_events(regs[:, :14], rate or 50, clock or 2000000, loop, title, author)
    except (struct.error, ValueError) as e:
        if isinstance(e, MusicError):
            raise
        raise MusicError("%s: damaged YM file (%s)" % (path, e)) from None
    raise MusicError("%s: %s files aren't supported (YM2!, YM3!, YM3b, YM5! and YM6! are)" % (path, tag.decode("latin-1")))


def _ym_events(regs, rate, clock, loop, title, author):
    """A YM frame lists every register; register 13 is written only when it isn't $FF."""
    events, prev = [], [None] * 14
    for i, frame in enumerate(regs):
        w = []
        for r in range(14):
            v = int(frame[r])
            if r == ENV_SHAPE:
                if v != 0xFF:
                    w.append((r, v & MASK[r]))
            elif prev[r] is None or (v & MASK[r]) != prev[r]:
                w.append((r, v & MASK[r]))
                prev[r] = v & MASK[r]
        if w or i == len(regs) - 1:
            events.append((i / rate, w))
    return Tune(clock, events, title, author, loop)


_VGM_SKIP = {0x4F: 1, 0x50: 1, 0x94: 1, 0x90: 4, 0x91: 4, 0x95: 4, 0x92: 5, 0x93: 10, 0xE0: 4}


def load_vgm(data, path="tune"):
    if len(data) < 0x40:
        raise MusicError("%s: VGM file too short" % path)
    version = struct.unpack_from("<I", data, 0x08)[0]
    clock = struct.unpack_from("<I", data, 0x74)[0] & 0x3FFFFFFF if version >= 0x151 and len(data) > 0x78 else 0
    if not clock:
        raise MusicError("%s: this VGM file has no AY-3-8910 in it" % path)
    if len(data) > 0x79 and data[0x79] & 0x10:
        clock //= 2                     # AY flags: a YM2149 with pin 26 low halves its clock
    off = struct.unpack_from("<I", data, 0x34)[0] if version >= 0x150 else 0
    pos = 0x34 + off if off else 0x40
    samples, events, cur, second = 0, [], [], False
    cur_t = 0.0

    def flush():
        nonlocal cur
        if cur:
            events.append((cur_t, cur))
            cur = []
    while pos < len(data):
        c = data[pos]
        if c == 0x66:
            break
        if c == 0xA0:
            if pos + 2 >= len(data):
                break
            a, v = data[pos + 1], data[pos + 2]
            pos += 3
            if a & 0x80:
                second = True
                continue
            if a < 14:
                t = samples / 44100
                if cur and t - cur_t > GROUP:
                    flush()
                if not cur:
                    cur_t = t
                cur.append((a, v & MASK[a]))
            continue
        wait = 0
        if c == 0x61:
            wait = struct.unpack_from("<H", data, pos + 1)[0]
            pos += 3
        elif c == 0x62:
            wait, pos = 735, pos + 1
        elif c == 0x63:
            wait, pos = 882, pos + 1
        elif 0x70 <= c <= 0x7F:
            wait, pos = (c & 15) + 1, pos + 1
        elif 0x80 <= c <= 0x8F:
            wait, pos = c & 15, pos + 1
        elif c == 0x67:
            size = struct.unpack_from("<I", data, pos + 3)[0] & 0x7FFFFFFF
            pos += 7 + size
        elif c in _VGM_SKIP:
            pos += 1 + _VGM_SKIP[c]
        elif 0x30 <= c <= 0x3F:
            pos += 2
        elif 0x40 <= c <= 0x5F or 0xA1 <= c <= 0xBF:
            pos += 3
        elif 0xC0 <= c <= 0xDF:
            pos += 4
        elif 0xE1 <= c <= 0xFF:
            pos += 5
        else:
            pos += 1
        samples += wait
    flush()
    if not events:
        raise MusicError("%s: no AY-3-8910 writes in this VGM file" % path)
    if second:
        print("note: %s has a second AY; only the first is played" % path, file=sys.stderr)
    events.append((samples / 44100, []))
    return Tune(clock, events)


# ---------------------------------------------------------------- to the Mockingboard

def mockingboard_events(tune, max_seconds=None, warn=True):
    """The tune's events as writes for the Mockingboard's clock: [(seconds, [(reg, value)])],
    starting with every register (so the chips start from a known state) and ending
    with the volumes at 0. Only registers whose rescaled value changes are written
    (register 13, which restarts the envelope, every time the tune writes it)."""
    f = MB_CLOCK / tune.clock
    src = [0] * 14
    src[7] = 0x3F
    sent = [None] * 14
    out, clamped = [], False

    def scaled():
        nonlocal clamped
        s = list(src)
        for lo in (0, 2, 4):
            p = (src[lo] | src[lo + 1] << 8) or 1
            q = int(round(p * f))
            if q > 0xFFF:
                q, clamped = 0xFFF, True
            q = max(q, 1)
            s[lo], s[lo + 1] = q & 0xFF, q >> 8
        s[6] = min(max(int(round((src[6] or 1) * f)), 1), 0x1F)
        p = (src[11] | src[12] << 8) or 1
        q = min(max(int(round(p * f)), 1), 0xFFFF)
        s[11], s[12] = q & 0xFF, q >> 8
        return s

    for t, writes in tune.events:
        if max_seconds is not None and t > max_seconds:
            break
        env = False
        for r, v in writes:
            src[r] = v
            env |= r == ENV_SHAPE
        s = scaled()
        w = [(r, s[r]) for r in range(13) if s[r] != sent[r]]
        if env or sent[ENV_SHAPE] is None:
            w.append((ENV_SHAPE, s[ENV_SHAPE]))
        for r, v in w:
            sent[r] = v
        if w:
            out.append((t, w))
    end = tune.seconds if max_seconds is None else min(tune.seconds, max_seconds)
    out.append((max(end, out[-1][0] if out else 0.0), [(8, 0), (9, 0), (10, 0)]))
    if clamped and warn:
        print("note: some notes are too low for the Mockingboard's clock and were raised", file=sys.stderr)
    return out


def music_bytes(events):
    """Line bytes the events take as write ops."""
    return sum(3 + 2 * len(w) + 3 * ((len(w) - 1) // a2hdr.MUSIC_MAX) for _t, w in events)


def write_ops(events):
    """[(seconds, op bytes)]: one op per event (more if it has over MUSIC_MAX writes)."""
    out = []
    for t, w in events:
        for k in range(0, len(w), a2hdr.MUSIC_MAX):
            out.append((t, a2hdr.music_op(w[k:k + a2hdr.MUSIC_MAX])))
    return out


def window_bytes(ops, span):
    """The most line bytes the ops [(seconds, op)] take in any `span` seconds."""
    best, j, run = 0, 0, 0
    for t, op in ops:
        run += len(op)
        while ops[j][0] <= t - span:
            run -= len(ops[j][1])
            j += 1
        best = max(best, run)
    return best


# ---------------------------------------------------------------- the AY model (for previews)

_LFSR = None


def _lfsr():
    """The AY's 17-bit noise generator: its output bit for each step."""
    global _LFSR
    if _LFSR is None:
        out, x = np.empty(131071, dtype=np.uint8), 1
        for i in range(131071):
            out[i] = x & 1
            x = (x >> 1) | (((x ^ (x >> 3)) & 1) << 16)
        _LFSR = out
    return _LFSR


def env_level(shape, step):
    """Envelope level (0-15) after `step` steps (an array) of this shape (0-15)."""
    step = np.asarray(step)
    attack, alt, hold, cont = shape & 4, shape & 2, shape & 1, shape & 8
    first = np.where(step < 16, step if attack else 15 - step, 0)
    if not cont:
        return np.where(step < 16, first, 0)
    if hold:
        held = 15 if bool(attack) != bool(alt) else 0
        return np.where(step < 16, first, held)
    k, m = step // 16, step % 16
    up = (k % 2 == 1) if alt else np.zeros_like(step, dtype=bool)
    up = up ^ bool(attack)
    return np.where(up, m, 15 - m)


def render(events, rate=PREVIEW_RATE, clock=MB_CLOCK, tail=0.3):
    """The sound of one AY getting these writes [(seconds, [(reg, value)])], -1 to 1."""
    total = (events[-1][0] if events else 0) + tail
    n = int(total * rate) + 1
    out = np.zeros(n)
    tick = clock / 8 / rate                     # chip ticks (clock / 8) per output sample
    regs = [0] * 16
    regs[7] = 0x3F
    tone_c = [0.0, 0.0, 0.0]                    # half-periods done, fraction included
    noise_c, env_c, env_shape = 0.0, 0.0, 0
    lfsr = _lfsr()
    bounds = [int(round(t * rate)) for t, _w in events] + [n]
    s0 = 0
    for k in range(len(events) + 1):
        s1 = min(max(bounds[k], s0), n)
        if s1 > s0:
            ts = np.arange(s1 - s0) * tick
            tp = [(regs[2 * c] | (regs[2 * c + 1] & 15) << 8) or 1 for c in range(3)]
            npd = (regs[6] & 31) or 1
            epd = (regs[11] | regs[12] << 8) or 1
            nz = lfsr[((noise_c + ts / (2 * npd)).astype(np.int64)) % 131071]
            env = env_level(env_shape, (env_c + ts / (2 * epd)).astype(np.int64))
            mix = np.zeros(s1 - s0)
            for c in range(3):
                if clock / 16 / tp[c] > 15000:          # above hearing: the speaker sees its average
                    tone = np.full(s1 - s0, 0.5)
                else:
                    tone = ((tone_c[c] + ts / tp[c]).astype(np.int64) & 1).astype(float)
                if regs[7] >> c & 1:
                    tone = np.ones(s1 - s0)
                noise = np.ones(s1 - s0) if regs[7] >> (c + 3) & 1 else nz
                vol = regs[8 + c]
                lev = audioconv.AY_LEVELS[env] if vol & 16 else audioconv.AY_LEVELS[vol & 15]
                mix += tone * noise * lev
                tone_c[c] += (s1 - s0) * tick / tp[c]
            out[s0:s1] = mix / 3
            noise_c += (s1 - s0) * tick / (2 * npd)
            env_c += (s1 - s0) * tick / (2 * epd)
            s0 = s1
        if k < len(events):
            for r, v in events[k][1]:
                regs[r] = v
                if r == ENV_SHAPE:
                    env_shape, env_c = v & 15, 0.0
    out -= out.mean()
    peak = np.abs(out).max()
    return out / peak * 0.9 if peak > 0 else out


def write_wav(path, x, rate=PREVIEW_RATE):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", help="a YM or VGM (.vgm, .vgz) file")
    ap.add_argument("--preview", metavar="WAV", help="write what the Mockingboard will play")
    ap.add_argument("--max-seconds", type=float, help="only this much of the tune")
    a = ap.parse_args(argv)
    if a.max_seconds is not None and a.max_seconds <= 0:
        sys.exit("--max-seconds must be positive")
    try:
        tune = load(a.file)
    except (OSError, MusicError) as e:
        sys.exit(str(e))
    ev = mockingboard_events(tune, a.max_seconds)
    secs = ev[-1][0]
    print("%s%s: %.1f s, %d register changes, clock %d Hz, %d bytes on the line (%.0f a second)" % (
        tune.title or a.file, " by " + tune.author if tune.author else "", secs,
        sum(len(w) for _t, w in ev), tune.clock, music_bytes(ev), music_bytes(ev) / max(secs, 0.001)))
    if a.preview:
        write_wav(a.preview, render(ev))
        print("wrote %s" % a.preview)


if __name__ == "__main__":
    main()
