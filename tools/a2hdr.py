"""a2kit block header: 8 bytes, little-endian.

  offset size  field
  0      2     magic "A2"
  2      1     format version (runtime refuses mismatches)
  3      1     block type
  4      2     payload length in bytes
  6      2     cycle budget per frame (0 = not timing critical)
"""
import argparse
import os
import struct

# a2kit's own version: ./a2kit --version prints it. Raise it, and add a CHANGELOG.md
# entry, when a change is merged that users would notice (see CONTRIBUTING.md).
VERSION = "2.0.0"

MAGIC = b"A2"
FORMAT_VERSION = 1                  # of the block format, not of a2kit
HDR_SIZE = 8

TYPE_IMAGE_HGR = 1
TYPE_IMAGE_DHGR = 2
TYPE_VIDEO = 3
TYPE_AUDIO = 4
TYPE_EFFECT = 5
TYPE_AUDIO_MB = 6                   # Mockingboard sound: AY volume levels, packed as TYPE_AUDIO

_FMT = "<2sBBHH"


def pack(block_type, payload, cycles=0):
    if len(payload) > 0xFFFF:
        raise ValueError("payload too large for a 16-bit length (%d)" % len(payload))
    if not 0 <= cycles <= 0xFFFF:
        raise ValueError("cycle budget out of range")
    return struct.pack(_FMT, MAGIC, FORMAT_VERSION, block_type, len(payload), cycles) + payload


def unpack(data):
    """Return (block_type, cycles, payload). Raises ValueError on bad data."""
    if len(data) < HDR_SIZE:
        raise ValueError("block too short")
    magic, ver, btype, length, cycles = struct.unpack(_FMT, data[:HDR_SIZE])
    if magic != MAGIC:
        raise ValueError("bad magic")
    if ver != FORMAT_VERSION:
        raise ValueError("format version %d, expected %d" % (ver, FORMAT_VERSION))
    payload = data[HDR_SIZE:HDR_SIZE + length]
    if len(payload) != length:
        raise ValueError("truncated payload")
    return btype, cycles, payload


# --- speaker audio player (runtime/sequencer.s) ---
# NTSC Apple II average CPU clock and the player's fixed cycles per sample.
# The converter derives its sample rate from these, and writes
# SPEAKER_PLAYER_CYCLES into the block header's cycle field.
CPU_HZ = 1020484
SPEAKER_PLAYER_CYCLES = 128
SPEAKER_RATE = CPU_HZ / SPEAKER_PLAYER_CYCLES   # ~7972 Hz


# --- where sound lives ---
# Main RAM from $6000 to $BFFF. With a language card in slot 0 (a2kit lcprobe
# checks for one) it carries on from $D000 to $FEFF in bank 2. The top page is
# left alone because it holds the 6502's vectors. Must match splay in speaker.inc.
AUDIO_START = 0x6000
AUDIO_MAIN_END = 0xC000         # exclusive
CARD_START = 0xD000
CARD_END = 0xFF00               # exclusive
AUDIO_PAGES = (AUDIO_MAIN_END - AUDIO_START) // 256
AUDIO_PAGES_CARD = AUDIO_PAGES + (CARD_END - CARD_START) // 256
MBPLAY_ADDR = 0x1900               # the Mockingboard player (runtime/mbplay.s), for shows that use it
MBVIDEO_ADDR = 0x1B00              # Mockingboard music in a video stream (runtime/mbvideo.s)
BURST_MAX = 127                     # pages in one sound burst: the player reads $80 and up as a control byte


def audio_pages_limit(language_card=False):
    return AUDIO_PAGES_CARD if language_card else AUDIO_PAGES


def audio_addr(offset):
    """The address of this many bytes into the sound area."""
    main = AUDIO_MAIN_END - AUDIO_START
    return AUDIO_START + offset if offset < main else CARD_START + offset - main


def audio_pieces(offset, data):
    """Split sound starting this far into the sound area into (address, bytes)
    pieces to upload, hopping over $C000-$CFFF."""
    main = AUDIO_MAIN_END - AUDIO_START
    if offset < main < offset + len(data):
        split = main - offset
        return [(audio_addr(offset), data[:split]), (CARD_START, data[split:])]
    return [(audio_addr(offset), data)]


def add_language_card_arg(ap):
    ap.add_argument("--language-card", action="store_true",
                    help="use the RAM of a language card in slot 0 (check with: a2kit lcprobe)")


# --- streamed blocks (video) ---
# Too big for a 16-bit payload length, so the header's length field holds the
# frame count instead. File layout after the 8-byte header:
#   u8 fps, then per frame: u16 little-endian size, then that many stream bytes,
#   then optionally "AU", u16 length, and the audio payload (4-bit samples, see
#   audioconv.py) that the player expects in RAM at $6000 before the stream starts,
#   then optionally "PL", u16 address, u16 length, and the fast blocks the player
#   expects there (video --preload; see parse_preload),
#   then optionally "MU", u8 Mockingboard slot, u32 length, and the music: events
#   of u32 time (microseconds from the start), u8 length and one write op
#   (video --music; see parse_music).
def stream_header(block_type, nframes, cycles=0):
    return struct.pack(_FMT, MAGIC, FORMAT_VERSION, block_type, nframes, cycles)


def parse_stream(data):
    """Return (fps, [frame bytes, ...], audio bytes or b"") for a TYPE_VIDEO file."""
    if len(data) < HDR_SIZE + 1:
        raise ValueError("file too short")
    magic, ver, btype, nframes, _cycles = struct.unpack(_FMT, data[:HDR_SIZE])
    if magic != MAGIC or ver != FORMAT_VERSION or btype != TYPE_VIDEO:
        raise ValueError("not an a2kit video file")
    fps = data[HDR_SIZE]
    frames, pos = [], HDR_SIZE + 1
    for i in range(nframes):
        frames.append(_piece(data, pos, 2, "frame %d of %d" % (i + 1, nframes)))
        pos += 2 + len(frames[-1])
    audio = b""
    if data[pos:pos + 2] == b"AU":
        audio = _piece(data, pos + 2, 2, "the sound")
    return fps, frames, audio


def _piece(data, pos, head, what):
    """The bytes counted by the u16 length at pos (after `head` more header bytes there,
    the length being the last two); ValueError if the file ends first."""
    if pos + head > len(data):
        raise ValueError("file cut short: it ends in %s's header" % what)
    (n,) = struct.unpack_from("<H", data, pos + head - 2)
    if pos + head + n > len(data):
        raise ValueError("file cut short: %s needs %d bytes, %d are left" % (what, n, len(data) - pos - head))
    return data[pos + head:pos + head + n]


def parse_preload(data):
    """(address, bytes) of the fast blocks a TYPE_VIDEO file preloads, or None.
    They follow the frames and any audio as "PL", u16 address, u16 length, data."""
    _fps, frames, audio = parse_stream(data)
    pos = HDR_SIZE + 1 + sum(2 + len(f) for f in frames) + (4 + len(audio) if audio else 0)
    if data[pos:pos + 2] != b"PL":
        return None
    piece = _piece(data, pos + 2, 4, "the preloaded blocks")
    return struct.unpack_from("<H", data, pos + 2)[0], piece


def _after_preload(data):
    _fps, frames, audio = parse_stream(data)
    pos = HDR_SIZE + 1 + sum(2 + len(f) for f in frames) + (4 + len(audio) if audio else 0)
    if data[pos:pos + 2] == b"PL":
        pos += 6 + len(_piece(data, pos + 2, 4, "the preloaded blocks"))
    return pos


def pack_music(slot, events):
    """The "MU" piece for music events [(seconds, write op bytes)]."""
    body = bytearray()
    for t, op in events:
        body += struct.pack("<IB", int(round(t * 1e6)), len(op)) + op
    return b"MU" + struct.pack("<BI", slot, len(body)) + bytes(body)


def parse_music(data):
    """(slot, [(seconds, write op bytes)]) of a TYPE_VIDEO file's music, or None."""
    pos = _after_preload(data)
    if data[pos:pos + 2] != b"MU":
        return None
    if pos + 7 > len(data):
        raise ValueError("file cut short: it ends in the music's header")
    slot, n = struct.unpack_from("<BI", data, pos + 2)
    body, k, events = data[pos + 7:pos + 7 + n], 0, []
    if len(body) != n:
        raise ValueError("file cut short: the music needs %d bytes, %d are left" % (n, len(body)))
    while k < n:
        if k + 5 > n:
            raise ValueError("the music's last event is cut short")
        us, m = struct.unpack_from("<IB", body, k)
        if k + 5 + m > n:
            raise ValueError("the music's last event is cut short")
        events.append((us / 1e6, bytes(body[k + 5:k + 5 + m])))
        k += 5 + m
    return slot, events


def preload_mem(pre):
    """A 64K memory image holding the preloaded blocks (for timing and checks)."""
    mem = bytearray(0x10000)
    for a, piece in (preload_pieces(pre) if pre else ()):
        mem[a:a + len(piece)] = piece
    return mem


def frame_audio_pages(frame):
    """Pages of audio the player will play in this frame (walks the stream
    grammar: $FE frame start, $7F n c audio burst, $01-$7E n literal bytes,
    $FB frame start on page 2, $81-$FA skip, $FC/$FD palette bit off/on,
    $FF lo hi long skip, and the fast block ops below)."""
    return sum(n for kind, n, _i in walk_ops(frame) if kind == "audio")


# --- fast blocks (runtime/video.s) ---
# $7F n c is an audio burst when c = n ^ OP_AUDIO. Right after a frame start
# that changes page, c = n ^ OP_BLOCK sends a fast block of 2n bytes, which the
# player stores while it waits for the vertical blank and draws after the flip.
# $7F l c h with c = l ^ OP_PRELOAD draws the block preloaded at preload_addr(l, h).
# $7F n c l h, 2n bytes, x with c = n ^ OP_STORE stores the 2n bytes at
# preload_addr(l, h) without drawing anything (x: the xor of the bytes, and
# BLOCK_END): memory a preloaded block was drawn from is refilled during play
# with blocks for later frames.
OP_AUDIO, OP_BLOCK, OP_PRELOAD, OP_STORE = 0x55, 0x2A, 0x3C, 0x66
# Mockingboard music (runtime/mbvideo.s): $7F s c with c = s ^ OP_MBINIT sets up
# the card in slot s; $7F n c with c = n ^ OP_MUSIC is followed by n register
# writes of two bytes each (music_op).
OP_MUSIC, OP_MBINIT = 0x4B, 0x1E
MUSIC_MAX = 126                 # writes in one op
MBINIT_QUIET = 0.002            # quiet time after the set-up op (it takes about 0.3 ms)
STORE_MAX = 252                 # bytes in one store op (a multiple of 4, so each starts on one)
STORE_OVERHEAD = 6              # its other bytes on the line
FBUF = 0x1300                   # where the player stores a fast block (video.s FBUF)
BLOCK_END = 0xA5                # the last byte of a block after a page change (video.s SENT)
PRELOAD_START = 0x6000          # preloaded blocks: main RAM after the sound, to $BFFF,
PRELOAD_END = 0xC000            # then (with --language-card) the card's $D000-$FEFF, as sound does
FLIP_WAIT = 0.019               # a fast block after a page change lasts at least this long on the line
FAST_MARGIN = 0.001             # extra quiet time after a fast block is drawn, seconds
FLIP_QUIET = 0.020              # quiet time after a page change without a fast block: one screen (16.7 ms) plus a little
BLOCK_OVERHEAD = 120            # cycles: the last block byte read (up to one 51-cycle pass), into frun, and back to the line
FRUN_CYCLES = 74                # cycles frun adds to its two fast calls
PRELOAD_OVERHEAD = 145          # cycles: the op's last byte to fast (keeping ptr for a copy), and back to the line
PRELOAD_OVERHEAD_CARD = 215     # the same for a block in the language card (checks, and the switches either side)


def preload_ok(addr):
    """Whether the player draws a block preloaded at addr: main RAM from $6000
    to $BFFF, or the language card's $D000-$FEFF."""
    return PRELOAD_START <= addr < PRELOAD_END or CARD_START <= addr < CARD_END


def preload_overhead(addr):
    return PRELOAD_OVERHEAD_CARD if addr >= CARD_START else PRELOAD_OVERHEAD


def preload_pieces(pre):
    """The (address, bytes) pieces to upload for a preload (address, bytes):
    it's laid out like sound, so it hops from $BFFF to $D000."""
    addr, data = pre
    return audio_pieces(area_offset(addr), data)


def area_offset(addr):
    """How far into the sound area (main RAM, then the card) an address is."""
    return addr - AUDIO_START if addr < AUDIO_MAIN_END else AUDIO_MAIN_END - AUDIO_START + addr - CARD_START


def block_bytes(baud):
    """Bytes in the fast block after a page change: enough to outlast the
    vertical-blank wait (always even, at most 254)."""
    n = -(-int(FLIP_WAIT * baud / 10) // 2)
    return min(254, 2 * n)


def preload_addr(lo, hi):
    return PRELOAD_START + 4 * (lo + 128 * hi)


def preload_op(addr):
    """The 4-byte op that draws the block preloaded at addr (a multiple of 4)."""
    off = (addr - PRELOAD_START) // 4
    lo, hi = off & 0x7F, off >> 7
    return bytes([0x7F, lo, lo ^ OP_PRELOAD, hi])


def store_ops(addr, data):
    """Store ops that put data (its length even) at addr (a multiple of 4) on."""
    out = bytearray()
    for k in range(0, len(data), STORE_MAX):
        part = data[k:k + STORE_MAX]
        off = (addr + k - PRELOAD_START) // 4
        lo, hi, n = off & 0x7F, off >> 7, len(part) // 2
        x = BLOCK_END
        for b in part:
            x ^= b
        out += bytes([0x7F, n, n ^ OP_STORE, lo, hi]) + part + bytes([x])
    return bytes(out)


def store_ok(addr, n):
    """Whether the player stores n bytes at addr: all of them in main RAM from
    $6000 to $BFFF, or all in the language card's $D000-$FEFF."""
    return (PRELOAD_START <= addr and addr + n <= PRELOAD_END) or (CARD_START <= addr and addr + n <= CARD_END)


def music_op(writes):
    """The op for up to MUSIC_MAX AY register writes [(register, value)]."""
    if not 0 < len(writes) <= MUSIC_MAX:
        raise ValueError("a music op holds 1-%d writes" % MUSIC_MAX)
    out = bytearray([0x7F, len(writes), len(writes) ^ OP_MUSIC])
    for r, v in writes:
        if not (0 <= r < 16 and 0 <= v < 256):
            raise ValueError("bad AY write %r" % ((r, v),))
        out += bytes([r * 2 + (v & 1), v >> 1])
    return bytes(out)


def mbinit_op(slot):
    return bytes([0x7F, slot, slot ^ OP_MBINIT])


def music_writes(op):
    """The [(register, value)] an op from music_op writes."""
    n = op[1]
    return [(op[3 + 2 * k] >> 1, op[4 + 2 * k] << 1 | (op[3 + 2 * k] & 1)) for k in range(n)]


def walk_ops(frame):
    """(kind, value, index after the op) for each op in a frame: "mark" (page),
    "audio" (pages), "block" (bytes, which follow the op), "preload" (address),
    "store" ((address, bytes)), "music" (writes), "mbinit" (slot),
    "run" (bytes), "skip" (bytes), "pal"."""
    i = 0
    while i < len(frame):
        b = frame[i]
        i += 1
        if b in (0xFE, 0xFB):
            yield "mark", 1 if b == 0xFE else 2, i
        elif b == 0x7F and i + 1 < len(frame):
            n, c = frame[i], frame[i + 1]
            if c == n ^ OP_BLOCK:
                i += 2 + 2 * n
                yield "block", 2 * n, i
            elif c == n ^ OP_PRELOAD and i + 2 < len(frame):
                i += 3
                yield "preload", preload_addr(n, frame[i - 1]), i
            elif c == n ^ OP_STORE and i + 4 + 2 * n < len(frame):
                at, data = preload_addr(frame[i + 2], frame[i + 3]), frame[i + 4:i + 4 + 2 * n]
                i += 5 + 2 * n
                yield "store", (at, data), i
            elif c == n ^ OP_MUSIC:
                i += 2 + 2 * n
                yield "music", n, i
            elif c == n ^ OP_MBINIT:
                i += 2
                yield "mbinit", n, i
            else:
                i += 2
                yield "audio", n, i
        elif b == 0xFF:
            if i + 2 > len(frame):
                break
            i += 2
            yield "skip", frame[i - 2] + 128 * frame[i - 1], i
        elif 0 < b < 0x7F:
            i += b
            yield "run", b, i
        elif 0x80 < b < 0xFB:
            yield "skip", b & 0x7F, i
        elif b in (0xFC, 0xFD):
            yield "pal", b, i


# Fast block format (runtime/video.s): the screen bytes, then the control part:
# the bytes' address (2 bytes), then entries of s, j. Each entry moves on s
# bytes; j = FAST_J(n) then writes the next n bytes (1-49), FAST_HOP moves on
# only, FAST_END ends the block (the line carries on from there) and FAST_NEXT
# follows the bytes onto their next page (after a page's last byte).
FAST_MAX = 49
FAST_HOP, FAST_END, FAST_NEXT = 250, 253, 0
COPY_FIELD = 0x2000             # a control part whose address is this + an offset is a copy from there:
                                # $2000-$3FFF, the screen, is never where a block's bytes are kept


def is_copy(hi):
    """Whether a control part whose address has this high byte is a copy."""
    return 0x20 <= hi < 0x40


def FAST_J(n):
    return 250 - 5 * n


def block_cycles(blk, ptr, top):
    """Cycles the player takes to run a block it received into FBUF (its copy
    part, then its draw part from ptr), from frun's first instruction to its
    jmp chk, and where the line carries on (None if a part is refused)."""
    mem = FastMem(blk)
    c1, p1 = fast_cycles(mem, FBUF + blk[-3], ptr, top)
    if p1 is None:
        return c1 + 60, None
    c2, p2 = fast_cycles(mem, FBUF + blk[-2], ptr, top)
    return c1 + c2 + FRUN_CYCLES, p2


def fast_cycles(mem, addr, ptr, top, blim=None):
    """Cycles video.s takes to draw (or copy) the fast block whose control part
    is at `addr` of `mem` (anything indexable by address) from screen address
    `ptr` on the page that ends at `top` ($40 or $60), from jsr fast to its rts,
    and the address it leaves in ptr (None if the player refuses the block).
    Counts every instruction, for the entries an encoder writes (for a
    damaged block, about as long as the player takes)."""
    if blim is None:
        blim = (addr >> 8) + 1 if addr >> 8 == FBUF >> 8 else (0xFF if addr >= CARD_START else PRELOAD_END >> 8)
    FEND, FBAD = 26, 13
    c = 6 + 2 + 5 + int((addr & 0xFF) == 0xFF) + 2
    fh, fl = mem[addr + 1], mem[addr]
    if is_copy(fh):                     # a copy, from the other page
        copy = True
        c += 2 + 2 + 2 + 3 + 2 + 2 + 3 + 2 + 2 + 3 + 3 + 2 + 5 + 3 + 3 + 2 + 4 + 2 + 4 + 3 + 2 + 3 + 3
        start = ((top - 0x20 + (fh & 0x1F)) << 8) | fl
        y, dh, dlim = fl, (start >> 8) ^ 0x60, 0xFF
        ptr = start
    else:
        copy = False
        c += (3 if fh >= 0x40 else 2 + 2 + 3) + 3
        if fh >= blim:
            return c + 3 + 3 + FBAD, None
        c += 2 + 3 + 3 + 4 + 2 + 4 + 2 + 5 + 3
        y, dh, dlim = fl, fh, blim
    c += 3 + 2 + 2 + 2 + 2 + 3 + 2 + 6 * 4 + 3 + 3 + 2 + 3 + 2 + 3 + 3 + 3 + 3 + 2 + 3 + 3 + 2 + 3 + 3 + 2 + 2 + 3
    hdr = (addr + 2) & 0xFFFE
    x, hp = hdr & 0xFF, hdr >> 8
    bp = dh << 8
    q = (ptr - y) & 0xFFFF
    lim = top - 1
    if (q >> 8) == top - 0x20:
        c += 3
    else:
        c += 2
        if top - 0x20 > (q >> 8):
            return c + 3 + 3 + FBAD, None
        c += 2
    c += 3 + 3                          # ldy cnt, jmp fsel

    def fsel():                         # cycles, and whether careful
        if (q >> 8) >= lim:
            return 3 + 3 + 3 + 4 + 2 + 4 + (3 if copy else 2) + 2 + 4 + 2 + 3, True
        return 3 + 3 + 2 + 4 + (3 if copy else 2) + 2 + 4 + 3, False

    k, slow = fsel()
    c += k

    def fhwp():                         # X wrapped: (cycles, out of block?)
        nonlocal hp
        hp += 1
        if hp >= blim:
            return 6 + 36 + 4 + 3 + 3 + 4 + 4 + 3, True
        return 6 + 36 + 4 + 3 + 2 + 6, False

    while True:
        s, j = mem[(hp << 8) + x], mem[(hp << 8) + x + 1]
        carry = ((y if copy else q & 0xFF) + s) > 0xFF
        if copy:
            y = (y + s) & 0xFF
            if carry:
                q += 0x100
                bp += 0x100
        else:
            q += s
        if slow:                        # fentS / fentCS
            if copy:
                c += 2 + 4 + 2 + (2 + 5 + 5 + 3 if carry else 3)
            else:
                c += 4 + 3 + 3 + (2 + 5 if carry else 3)
        else:                           # fent / fentC
            c += (2 + 4 + 2) if copy else (4 + 3 + 3)
            if carry:
                if copy:                # bcc not taken, jmp fcarc
                    c += 2 + 3 + 5 + 5 + 3 + 3
                else:                   # bcs taken, jmp fcarx
                    c += 3 + 3 + 5 + 3 + 3
                if (q >> 8) >= lim:
                    c += 3 + 2 + 4 + 2 + 4 + 3
                    slow = True
                else:
                    c += 2 + (2 if copy else 0) + 3
            else:
                c += 3 if copy else 2
            if not slow:                # fj
                c += 4 + 4 + 2 + 2
                x = (x + 2) & 0xFF
                if x == 0:
                    k, out = fhwp()
                    c += 3 + k
                    if out:
                        return c + FEND, (q + y) & 0xFFFF
                    c += 2 + 3
                else:
                    c += 2
                c += 3                  # jmp fcode
        if slow:                        # fjS
            c += 4 + 4 + 4 + 2 + 2
            x = (x + 2) & 0xFF
            if x == 0:
                k, out = fhwp()
                c += 2 + k
                if out:
                    return c + FEND, (q + y) & 0xFFFF
            else:
                c += 3
            n = 0 if j in (FAST_HOP, FAST_END, FAST_NEXT) else (
                (250 - j) // 5 if 5 <= j <= 245 and j % 5 == 0 else None)
            c += 4
            if n is None:
                return c + 2 + 3 + 3 + FBAD, None
            if n == 0:
                c += 3
            else:
                c += 2 + 2 + 3 + 3 + 3
                if (q >> 8) != lim:
                    return c + 3 + 3 + FBAD, None
                c += 2 + 3 + 3 + 2 + 3
                first = (q & 0xFF) + y
                if first > 0xFF:
                    return c + 3 + 3 + FBAD, None
                c += 2 + 3
                end = first + n
                if end <= 0xFF:
                    c += 3
                elif end == 0x100:
                    c += 2 + 2
                else:
                    return c + 2 + 3 + 3 + FBAD, None
            c += 2 + 3                  # fjs: clc, jmp fcode
        if j == FAST_END:
            return c + 3 + FEND, (q + y) & 0xFFFF
        if j == FAST_HOP:
            c += 3
            continue
        if j == FAST_NEXT:
            c += 3 + 5 + 3 + 4
            bp += 0x100
            if bp >> 8 >= dlim:
                return c + 3 + 3 + FEND, (q + y) & 0xFFFF
            c += 2 + 5 + 4
            q += 0x100
            if slow:
                c += 3 + 5
            else:
                c += 2 + 3
                k, slow = fsel()
                c += k
            continue
        n = -(-(250 - j) // 5) if j < 250 else 0     # (a j no encoder writes runs into the next copy: about that)
        c += 13 * n + 3
        y = (y + n) & 0xFF


def frame_waits(frame, page, mem=None):
    """Where the host must go quiet inside this frame because the player is
    drawing a fast block, and for how long: ([(index, seconds)], page after).
    `page` is the page drawn before the frame; `mem` holds the preloaded
    blocks; the frame's store ops are written into it, so pass the same `mem`
    for each frame in turn. A page change without a block (a stream from
    before blocks) gets the plain vertical-blank wait after the mark and the
    byte it reads next."""
    cuts, ptr, top = [], 0x2000, 0x40
    ops = list(walk_ops(frame))
    for k, (kind, v, end) in enumerate(ops):
        if kind == "mark":
            changed = v != page
            page, ptr, top = v, 0x2000 * v, 0x20 + 0x20 * v
            if changed:
                nxt = ops[k + 1] if k + 1 < len(ops) else None
                if not (nxt and nxt[0] == "block"):
                    cuts.append((min(end + 1, len(frame)), FLIP_QUIET))
        elif kind == "block":           # after a page change or mid-frame: received, then run
            blk = frame[end - v:end]
            cyc, ptr = block_cycles(blk, ptr, top)
            cuts.append((end, (cyc + BLOCK_OVERHEAD) / CPU_HZ + FAST_MARGIN))
            if ptr is None:             # refused: the player discards up to the next mark, which sets ptr again
                ptr = 0x2000 * page
        elif kind == "preload" and preload_ok(v):           # (the player refuses the others)
            m_ = mem if mem is not None else preload_mem(None)
            cyc, p_ = fast_cycles(m_, v, ptr, top)
            ptr = ptr if p_ is not None and is_copy(m_[v + 1]) else p_    # a copy leaves the line where it was
            cuts.append((end, (cyc + preload_overhead(v)) / CPU_HZ + FAST_MARGIN))
            if ptr is None:
                ptr = 0x2000 * page
        elif kind == "store":
            at, data = v
            if mem is not None and store_ok(at, len(data)):
                mem[at:at + len(data)] = data
        elif kind == "run":
            ptr += v
        elif kind == "skip":
            ptr += v
    return cuts, page


class FastMem:
    """A fast block as it sits in memory at `at` (the player's buffer at FBUF by default)."""
    def __init__(self, blk, at=FBUF):
        self.blk, self.at = blk, at

    def __getitem__(self, a):
        k = a - self.at
        return self.blk[k] if 0 <= k < len(self.blk) else 0


# Line speeds the receiver can be built for (runtime/config.inc). The Makefile
# builds 115200 (receiver.bin, a2kit-boot.dsk) and 19200 (receiver-19200.bin,
# a2kit-boot-19200.dsk). Set A2KIT_BAUD=19200 once instead of passing --baud.
BAUDS = (115200, 19200, 9600, 4800, 2400, 1200)
DEFAULT_BAUD = 115200


def _baud(text):
    try:
        b = int(text)
    except ValueError:
        b = None
    if b not in BAUDS:
        raise argparse.ArgumentTypeError("%s is not a speed the receiver can use (%s)" % (
            text, ", ".join(str(x) for x in BAUDS)))
    return b


def default_baud():
    """A2KIT_BAUD if set, else DEFAULT_BAUD."""
    env = os.environ.get("A2KIT_BAUD")
    if not env:
        return DEFAULT_BAUD
    try:
        return _baud(env)
    except argparse.ArgumentTypeError as e:
        raise SystemExit("A2KIT_BAUD: %s" % e) from None


def add_baud_arg(ap):
    """--baud for every command that talks to (or plans for) the receiver."""
    d = default_baud()
    ap.add_argument("--baud", type=_baud, default=d,
                    help="line speed; must match the number in the receiver's banner "
                         "(default %d%s)" % (d, ", from A2KIT_BAUD" if os.environ.get("A2KIT_BAUD") else "; or set A2KIT_BAUD"))
