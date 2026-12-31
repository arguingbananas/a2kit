#!/usr/bin/env python3
"""audioconv: convert a WAV file to the Apple II speaker player's format.

4-bit PWM samples, two per byte (high nibble first), padded to whole 256-byte
pages, at ~7972 Hz. At most 65280 bytes (~16 s) per block; the whole show has
to fit in RAM, so in practice a few seconds.

With --mockingboard, each 4-bit sample is instead a volume level for the
Mockingboard's AY-3-8910 sound chips (runtime/mbplay.s plays them), laid out
the same way, at the same rate.

  audioconv.py clip.wav -o clip.a2b
  audioconv.py clip.wav -o clip.a2b --max-seconds 5 --gain 1.5
  audioconv.py speech.wav -o speech.a2b --even-out
  audioconv.py clip.wav -o clip.a2b --preview clip_apple.wav
  audioconv.py clip.wav -o clip.a2b --mockingboard --preview clip_mb.wav

--preview also writes a WAV of what the Apple II's speaker will produce: the
player's exact 1-bit clicks, worked out cycle by cycle, averaged to 44.1 kHz.
It includes the whine at the 7,972 Hz sample rate. A real speaker and its
cabinet soften the top end a little more.
"""
import argparse
import sys
import wave

import numpy as np

import a2hdr

MAX_BYTES = 0xFF00


def load_wav(path):
    try:
        with wave.open(path, "rb") as w:
            ch, width, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            raw = w.readframes(n)
    except FileNotFoundError:
        sys.exit("%s: no such file" % path)
    except (wave.Error, EOFError) as e:
        sys.exit("%s: can't read this WAV (%s). Save it as 8- or 16-bit PCM WAV." % (path, e))
    if n == 0:
        sys.exit("%s: the WAV has no samples" % path)
    if width == 1:
        x = (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128.0) / 128.0
    elif width == 2:
        x = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    else:
        sys.exit("%s: %d-bit WAV; only 8- and 16-bit PCM are supported" % (path, width * 8))
    x = x.reshape(-1, ch).mean(axis=1)
    return x, rate


def lowpass(x, rate, cutoff, taps=255):
    t = np.arange(taps) - (taps - 1) / 2
    h = np.sinc(2 * cutoff / rate * t) * np.hamming(taps)
    # (mode="same" would give back 255 samples for a shorter sound)
    return np.convolve(x, h / h.sum())[(taps - 1) // 2:][:len(x)]


def resample(x, rate, target):
    if rate > target:
        x = lowpass(x, rate, 0.45 * target)
    n_out = max(1, int(len(x) * target / rate)) if len(x) else 0
    t_out = np.arange(n_out) * rate / target
    return np.interp(t_out, np.arange(len(x)), x)


def compress(x, rate, highpass=150.0, threshold_db=-40.0, ratio=10.0, release=0.1):
    """Even out speech for the 4-bit speaker. Speech has rare loud peaks and is mostly
    much quieter, and the samples are scaled to the loudest peak, so most of it
    would use only a level or two either side of the middle. This cuts the bass the
    speaker can't play, then turns down everything above threshold_db (relative to
    the peak) by ratio. The level it follows jumps up at once on a peak, so no peak
    slips through to set the scale, and falls back over `release` seconds. The
    caller scales the result to full volume afterwards."""
    if not len(x):
        return x
    x = x - lowpass(x, rate, highpass)
    peak = np.max(np.abs(x))
    if peak == 0:
        return x
    x = x / peak
    down = 1 - np.exp(-1 / (release * rate))
    env, level = np.empty(len(x)), 0.0
    for i, v in enumerate(np.abs(x)):
        level = v if v > level else level + (v - level) * down
        env[i] = level
    over = np.maximum(20 * np.log10(np.maximum(env, 1e-6)) - threshold_db, 0)
    return x * 10 ** (-over * (1 - 1 / ratio) / 20)


def quantize(x, dither=True, seed=1):
    v = (x + 1.0) / 2.0 * 15.0
    if dither:
        rng = np.random.default_rng(seed)
        v = v + rng.random(len(v)) - rng.random(len(v))   # triangular, +-1 LSB
    return np.clip(np.rint(v), 0, 15).astype(np.uint8)


def pack_nibbles(n, rest=8):
    """Two samples a byte, high nibble first, padded to whole pages with `rest`,
    the level that is silent: 8 (the middle) for the speaker, 0 for the Mockingboard."""
    n = n.astype(np.uint8)
    if len(n) % 2:
        n = np.append(n, np.uint8(rest))
    data = bytearray(((n[0::2] << 4) | n[1::2]).astype(np.uint8).tobytes())
    while len(data) % 256:
        data.append(rest * 0x11)
    return bytes(data)


# The AY-3-8910's output for each volume setting 0-15, as a fraction of setting 15. The
# steps are logarithmic (about 3 dB each), not even. These are ayumi's figures, which the
# A2Pico's Mockingboard emulator uses; a real AY is close to them.
AY_LEVELS = np.array([0.0, 0.00999465934234, 0.0144502937362, 0.0210574502174, 0.0307011520562,
                      0.0455481803616, 0.0644998855573, 0.107362478065, 0.126588845655, 0.20498970016,
                      0.292210269322, 0.372838941024, 0.492530708782, 0.635324635691, 0.805584802014, 1.0])
MB_FADE = 0.03                     # seconds to rise from silence to the middle level, and back at the end


def ay_levels(x, dither=True, rate=a2hdr.SPEAKER_RATE):
    """AY volume settings (0-15) whose output follows x (-1 to 1). A volume can't go
    negative, so the sound sits on half the top level, rising from silence over the
    first MB_FADE seconds and back down at the end so it doesn't start or stop with a
    click. Each sample takes the nearest step; with dither, the error carries into the
    next sample (error diffusion), which hides the uneven steps."""
    want = 0.5 + 0.48 * np.asarray(x, dtype=np.float64)
    fade = min(int(MB_FADE * rate), len(want) // 2)
    if fade:
        ramp = np.linspace(0, 1, fade)
        want[:fade] *= ramp
        want[-fade:] *= ramp[::-1]
    if not dither:
        return np.abs(want[:, None] - AY_LEVELS[None, :]).argmin(axis=1).astype(np.uint8)
    out = np.empty(len(want), np.uint8)
    err = 0.0
    for i, v in enumerate(want):
        k = int(np.abs(AY_LEVELS - (v + err)).argmin())
        out[i] = k
        err = v + err - AY_LEVELS[k]
    return out


PREVIEW_RATE = 44100
PAGE_SAMPLES = 512                 # samples per 256-byte page
PAGE_EXTRA = 12                    # extra cycles the player spends moving to the next page


def unpack_nibbles(data):
    b = np.frombuffer(bytes(data), np.uint8)
    return np.stack([b >> 4, b & 15], axis=1).ravel()


def speaker_edges(data):
    """The cycles at which the player clicks the speaker, two clicks a sample. Sample
    n is a pulse 5(n+1)+3 cycles wide, one every 128 cycles, with 12 more at each
    page change (runtime/speaker.inc; tools/test_sequencer.py checks this against
    the real player, click for click)."""
    n = unpack_nibbles(data).astype(np.int64)
    i = np.arange(len(n), dtype=np.int64)
    first = i * a2hdr.SPEAKER_PLAYER_CYCLES + (i // PAGE_SAMPLES) * PAGE_EXTRA
    return first, first + 5 * (n + 1) + 3


def speaker_preview(data, rate=PREVIEW_RATE):
    """16-bit mono samples of the speaker's sound for this player data: the 1-bit
    signal at cycle resolution, averaged over each output sample, without its DC."""
    first, second = speaker_edges(data)
    total = int(second[-1]) + a2hdr.SPEAKER_PLAYER_CYCLES
    step = np.zeros(total + 1, np.int8)
    step[first] += 1
    step[second] -= 1
    high = np.cumsum(np.cumsum(step[:-1], dtype=np.int32), dtype=np.int64)  # cycles high so far
    cuts = np.rint(np.arange(1, int(total * rate / a2hdr.CPU_HZ)) * a2hdr.CPU_HZ / rate).astype(np.int64)
    level = np.diff(np.concatenate(([0], high[cuts - 1]))) / np.diff(np.concatenate(([0], cuts)))
    level = level - level.mean()
    a = np.exp(-2 * np.pi * 20.0 / rate)     # the cone doesn't hold a steady offset: a 20 Hz high-pass
    out = np.empty_like(level)
    prev_in = prev_out = 0.0
    for k, v in enumerate(level):
        prev_out = a * (prev_out + v - prev_in)
        prev_in = v
        out[k] = prev_out
    peak = np.max(np.abs(out)) or 1.0
    return (out / peak * 0.9 * 32767).astype("<i2")


def mockingboard_preview(data, rate=PREVIEW_RATE):
    """16-bit mono samples of the Mockingboard's sound for this player data: each AY
    level held until the next one is written (at the player's exact cycles, as for
    the speaker), without its DC."""
    first, _ = speaker_edges(data)
    level = AY_LEVELS[unpack_nibbles(data)]
    cyc = np.arange(int((first[-1] + a2hdr.SPEAKER_PLAYER_CYCLES) * rate / a2hdr.CPU_HZ)) * a2hdr.CPU_HZ / rate
    out = level[np.maximum(np.searchsorted(first, cyc, side="right") - 1, 0)]
    out = out - out.mean()
    peak = np.max(np.abs(out)) or 1.0
    return (out / peak * 0.9 * 32767).astype("<i2")


def write_preview(path, data, rate=PREVIEW_RATE, mockingboard=False):
    w = wave.open(path, "wb")
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(rate)
    w.writeframes((mockingboard_preview if mockingboard else speaker_preview)(data, rate).tobytes())
    w.close()


def convert(path, gain=1.0, max_seconds=None, dither=True, even_out=False, mockingboard=False):
    x, rate = load_wav(path)
    x = resample(x, rate, a2hdr.SPEAKER_RATE)
    if even_out:
        if max_seconds:
            x = x[: int(max_seconds * a2hdr.SPEAKER_RATE)]     # only work on what's kept
        x = compress(x, a2hdr.SPEAKER_RATE)
    peak = np.max(np.abs(x)) if len(x) else 0
    if peak > 0:
        x = x / peak * 0.95
    x = np.clip(x * gain, -1, 1)
    if max_seconds:
        x = x[: int(max_seconds * a2hdr.SPEAKER_RATE)]
    data = pack_nibbles(ay_levels(x, dither), rest=0) if mockingboard else pack_nibbles(quantize(x, dither))
    if len(data) > MAX_BYTES:
        sys.exit("audio is %d bytes after packing; limit is %d (use --max-seconds)" % (len(data), MAX_BYTES))
    return data


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--gain", type=float, default=1.0)
    ap.add_argument("--max-seconds", type=float)
    ap.add_argument("--no-dither", action="store_true")
    ap.add_argument("--even-out", action="store_true", help="even out the volume (a compressor); makes speech much clearer")
    ap.add_argument("--mockingboard", action="store_true",
                    help="for a Mockingboard's sound chips instead of the speaker (play it in a show with mockingboard = SLOT)")
    ap.add_argument("--raw", action="store_true")
    ap.add_argument("--preview", metavar="WAV", help="also write what the Apple II will produce, as a WAV")
    a = ap.parse_args()
    data = convert(a.input, a.gain, a.max_seconds, not a.no_dither, a.even_out, a.mockingboard)
    btype = a2hdr.TYPE_AUDIO_MB if a.mockingboard else a2hdr.TYPE_AUDIO
    out = data if a.raw else a2hdr.pack(btype, data, a2hdr.SPEAKER_PLAYER_CYCLES)
    open(a.output, "wb").write(out)
    print("wrote %s: %d bytes, %.1f s" % (a.output, len(out), len(data) * 2 / a2hdr.SPEAKER_RATE), file=sys.stderr)
    if a.preview:
        write_preview(a.preview, data, mockingboard=a.mockingboard)
        print("wrote %s: what the Apple II's %s will produce" % (a.preview, "Mockingboard" if a.mockingboard else "speaker"),
              file=sys.stderr)


if __name__ == "__main__":
    main()
