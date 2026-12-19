#!/usr/bin/env python3
"""stream: play an .a2v video on the Apple II over serial.

  stream.py clip.a2v --port /dev/ttyUSB0 --install

--install first uploads the clip's audio and preloaded frames (if any),
the Mockingboard music player (runtime/mbvideo.s, if the clip has music) and
runtime/video.bin through the receiver, which must be running, then starts
the player.
Without it, the player must already be running.

After that there is no flow control, so the host keeps its own model of the
serial line: each frame is sent at its due time, but never before the line is
free, and while the Apple II plays an audio burst the line stays silent until
the burst is over. This doesn't rely on the OS or the USB adapter reporting
when bytes have actually left. Press a key on the Apple II to stop.

A flipped stream (video --flip) changes page at its frame marks, and the
player then waits for the screen's vertical blank before it flips, up to one
screen refresh (about 17 ms). Each such mark is followed by a fast block that
the player stores while it waits, so the line keeps working; once the block
is in, the host stays quiet while the player draws it, and likewise after an
op that draws a block preloaded into the Apple II's memory (a2hdr.frame_waits
works out where and for how long).

Music (video --music) goes on the line as it's due, a tick's register writes
at a time, slipped in between the picture's ops: the picture never waits for
it, and it never waits more than one op (a fast block at most) for the picture.
"""
import argparse
import os
import sys
import time

import a2hdr
import rxid
import send

PLAYER_ADDR = 0x0E00
BURST_MARGIN = 0.05     # extra quiet time after each burst, seconds (USB scheduling jitter)
PREAMBLE = b"\xFE" * 4  # frame-start marks: the player starts in sync
END = b"\x80\x80"       # end of stream (twice: one corrupted byte mustn't end it)
LATE_WARN = 0.25        # seconds
FLIP_QUIET = a2hdr.FLIP_QUIET
MARK_PAGE = {0xFE: 1, 0xFB: 2}


def burst_seconds(pages):
    return pages * 256 * 2 * a2hdr.SPEAKER_PLAYER_CYCLES / a2hdr.CPU_HZ


def music_points(frame, page):
    """Where in a frame a music op may go: after each op, except straight after a
    frame start that changes page (the player reads the next op itself there,
    to wait for the vertical blank, and only takes a fast block or a burst).
    Returns (places, page after the frame, whether it ends on such a mark: then
    no music may come next either, until another byte has gone)."""
    pts, ends_on_change = set(), False
    for kind, v, end in a2hdr.walk_ops(frame):
        ends_on_change = False
        if kind == "mark":
            changed, page = v != page, v
            if changed:
                ends_on_change = end == len(frame)
                continue
        pts.add(end)
    return pts, page, ends_on_change


PAD = b"\x00"           # ignored by the player: the byte it reads after a page change, before music


def plan_stream(frames, fps, baud, margin=BURST_MARGIN, quiet_for_bursts=True, mem=None, music=None):
    """Work out when to send each piece, in seconds from the start.

    Returns (schedule, total) where schedule is a list of (send_time, bytes,
    kind) with kind "preamble", "frame", "rest" (more of a frame, after the
    line went quiet for a fast block or a vertical-blank wait; empty when a
    frame ends with that quiet time, to mark where it ends) or "end", and
    total is when the last byte has arrived. The model: bytes cross the line at
    baud/10 per second; a frame is due at i/fps (shifted by the audio played
    so far) but can't start before the line is free; inside a frame the line
    goes quiet where a2hdr.frame_waits says (`mem`: the preloaded blocks); a
    burst starts when the Apple II has the frame's last byte, and the line
    must then stay quiet for the burst plus `margin`. `quiet_for_bursts=False`
    ignores bursts (only used to test that it matters).

    `music`: (slot, [(seconds, write op)]) from a2hdr.parse_music. The set-up op
    goes after the preamble (kind "mbinit", then quiet for a2hdr.MBINIT_QUIET),
    and each write op (kind "music") at its time if the line is free then, or
    else where an op ends (music_points): the first such place after its time,
    or the one before if that's nearer (so it can go a little early when a long
    op follows), never where the line must be quiet. Music after the last frame
    carries on before the end.
    """
    byte_t = 10.0 / baud
    sched = [(0.0, PREAMBLE, "preamble")]
    line_free = len(PREAMBLE) * byte_t
    shift = 0.0
    page = 1
    mq, mk = (music[1] if music else []), 0
    blocked = False                     # the last frame ended on a page change: music must wait

    def unblock(t):
        """The player reads the byte after a page change itself (and takes only a fast
        block or a burst there): send one it ignores, then stay quiet while it waits for
        the vertical blank. Returns when music may go."""
        sched.append((t, PAD, "pad"))
        t += len(PAD) * byte_t + FLIP_QUIET
        sched.append((t, b"", "rest"))  # (marks the quiet time's end for send_times)
        return t
    if music:
        op = a2hdr.mbinit_op(music[0])
        sched.append((line_free, op, "mbinit"))
        line_free += len(op) * byte_t + a2hdr.MBINIT_QUIET
    for i, f in enumerate(frames):
        due = i / fps + shift
        pts, _, ends_on_change = music_points(f, page) if mk < len(mq) else (set(), page, False)
        cuts, page = a2hdr.frame_waits(f, page, mem)
        waits = dict(cuts)
        points = sorted(set(waits) | pts | {len(f)})
        nxt = {}                                        # for each place music may go: how long until the next one
        later = len(f)
        for idx in reversed([0] + points):
            if idx in pts and idx < len(f) or idx in (0, len(f)):
                nxt[idx] = (later - idx) * byte_t + sum(w for j, w in waits.items() if idx < j <= later)
                later = idx
        head = nxt[0] if 0 not in pts else 0.0          # from the frame's start to the first place in it
        while mk < len(mq) and (max(mq[mk][0], line_free) < due or mq[mk][0] < due + head / 2):
            # music while the line waits for the frame, and music due before the frame's first
            # place that's nearer the frame's start (it then goes just before the frame)
            if blocked:
                if line_free + (len(PAD) + 5) * byte_t + FLIP_QUIET >= due:
                    break                   # no time to unblock first: the frame's own places will do
                line_free, blocked = unblock(line_free), False
            op = mq[mk][1]
            t = max(min(mq[mk][0], due - len(op) * byte_t), line_free)
            sched.append((t, op, "music"))
            line_free = t + len(op) * byte_t
            mk += 1
        t = max(due, line_free)
        prev, start, kind, pt = 0, 0, "frame", t      # pt: when the piece from start goes
        for idx in points:
            t += (idx - prev) * byte_t + waits.get(idx, 0.0)     # (one sum, as before music: the same floats)
            prev = idx
            if idx in waits or idx == len(f):
                if idx > start or kind == "frame":
                    sched.append((pt, f[start:idx], kind))
                    kind = "rest"
                start, pt = idx, t
            # an op due before the next place is nearer to now than to then: send it now
            if idx in pts and idx < len(f) and mk < len(mq) and mq[mk][0] < t + nxt[idx] / 2:
                if idx > start or kind == "frame":
                    sched.append((pt, f[start:idx], kind))
                    kind = "rest"
                elif waits.get(idx):
                    sched.append((t, b"", "rest"))      # (marks the quiet time's end for send_times, as below)
                while mk < len(mq) and mq[mk][0] < t + nxt[idx] / 2:
                    sched.append((t, mq[mk][1], "music"))
                    t += len(mq[mk][1]) * byte_t
                    mk += 1
                start, pt = idx, t
        if cuts and cuts[-1][0] == len(f) and cuts[-1][1] > 0:
            # the frame ends with the player drawing from memory: an empty piece marks the
            # end of that quiet time, so send_times keeps it whole even if this frame went late
            sched.append((t, b"", "rest"))
        line_free = t
        blocked = ends_on_change
        pages = a2hdr.frame_audio_pages(f)
        if pages and quiet_for_bursts:
            quiet = burst_seconds(pages) + margin
            line_free += quiet
            shift += quiet
    while mk < len(mq):                 # music that outlasts the picture
        if blocked:
            line_free, blocked = unblock(line_free), False
        t = max(mq[mk][0], line_free)
        sched.append((t, mq[mk][1], "music"))
        line_free = t + len(mq[mk][1]) * byte_t
        mk += 1
    sched.append((max(len(frames) / fps + shift, line_free), END, "end"))
    total = sched[-1][0] + len(END) * byte_t
    return sched, total


def send_times(sched, baud):
    """For each piece of the schedule: (planned time, bytes, at), where at(t0)
    is when to send it, and at.sent(t) records when it went. A piece normally
    goes at its planned time; if it's late, the bytes after it just queue up.
    But a piece that follows a quiet gap (the player drawing a fast block, or
    playing a sound burst) must not lose any of that gap when the piece before
    it went late, so it goes no sooner than the gap after the line actually
    finished the piece before. A music op just goes at its time: where one
    follows a quiet gap, the plan puts an empty "rest" piece before it, which
    keeps the gap."""
    byte_t = 10.0 / baud
    line = {"end": None}

    class At:
        def __init__(self, when, gap):
            self.when, self.gap = when, gap

        def __call__(self, t0):
            t = t0 + self.when
            if self.gap is not None and line["end"] is not None:
                t = max(t, line["end"] + self.gap)
            return t

        def sent(self, t):
            line["end"] = max(t, line["end"] or t) + self.n * byte_t

    out = []
    for k, (when, data, kind) in enumerate(sched):
        gap = None
        if k:
            pwhen, pdata, pkind = sched[k - 1]
            if kind == "rest" or pkind == "mbinit" or (pkind in ("frame", "rest") and a2hdr.frame_audio_pages(pdata)):
                gap = when - (pwhen + len(pdata) * byte_t)
        at = At(when, gap)
        at.n = len(data)
        out.append((when, data, at))
    return out


def lateness(sched, fps):
    """Largest delay of a frame behind its due time (seconds), from the plan."""
    worst, shift, i = 0.0, 0.0, 0
    for t, f, kind in sched:
        if kind == "frame":
            worst = max(worst, t - (i / fps + shift))
            i += 1
        if kind in ("frame", "rest"):
            pages = a2hdr.frame_audio_pages(f)
            if pages:
                shift += burst_seconds(pages) + BURST_MARGIN
    return worst


def stop_player(port):
    """The stream stopped part way (Ctrl-C, an error): end it on the Apple II too, so the
    player returns, putting text mode back and silencing a Mockingboard. Whatever the
    player was in the middle of, $80 ends it or makes it discard up to the next one; it
    goes three times, apart, in case the player was busy drawing and missed one."""
    try:
        for _ in range(3):
            time.sleep(0.03)
            port.write(END)
        port.flush()
    except Exception:       # (the port itself may be what failed)
        pass


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file")
    ap.add_argument("--port", required=True)
    a2hdr.add_baud_arg(ap)
    ap.add_argument("--install", action="store_true", help="upload the player (and any audio) through the receiver first")
    ap.add_argument("--rtscts", action="store_true")
    a2hdr.add_language_card_arg(ap)
    a = ap.parse_args()

    raw = open(a.file, "rb").read()
    try:
        fps, frames, audio = a2hdr.parse_stream(raw)
        pre = a2hdr.parse_preload(raw)
        music = a2hdr.parse_music(raw)
    except ValueError as e:
        sys.exit("%s: %s" % (a.file, e))
    if fps < 1:
        sys.exit("%s: bad frame rate in file" % a.file)
    if audio and not a.install:
        sys.exit("this clip has audio, which is uploaded through the receiver: use --install")
    if pre and not a.install:
        sys.exit("this clip preloads part of its frames, which is uploaded through the receiver: use --install")
    if music and not a.install:
        sys.exit("this clip has Mockingboard music, whose player is uploaded through the receiver: use --install")
    if len(audio) // 256 > a2hdr.AUDIO_PAGES and not a.language_card:
        sys.exit("this clip has more sound than main RAM holds: it needs --language-card")
    if pre and any(addr >= a2hdr.CARD_START for addr, _ in a2hdr.preload_pieces(pre)) and not a.language_card:
        sys.exit("this clip preloads part of its frames into a language card: it needs --language-card")
    sched, total = plan_stream(frames, fps, a.baud, mem=a2hdr.preload_mem(pre), music=music)
    late = lateness(sched, fps)
    if late > LATE_WARN:
        print("warning: frames run up to %.2f s behind at %d baud; re-encode with a lower --fps or --budget"
              % (late, a.baud), file=sys.stderr)

    port = send.open_port(a.port, a.baud, rtscts=a.rtscts)
    port.reset_input_buffer()

    if a.install:
        rxid.check(port, a.baud)     # without --install the player is running, and can't answer reads
        s = send.Sender(port, language_card=a.language_card)
        for addr, piece in (a2hdr.audio_pieces(0, audio) if audio else ()):     # audio must be in RAM before the stream starts
            print("uploading %d bytes of audio to $%04X" % (len(piece), addr), file=sys.stderr)
            s.send_blob(piece, addr)
        for addr, piece in (a2hdr.preload_pieces(pre) if pre else ()):
            print("uploading %d bytes of preloaded frames to $%04X" % (len(piece), addr), file=sys.stderr)
            s.send_blob(piece, addr)
        here = os.path.dirname(os.path.abspath(__file__))
        if music:
            print("uploading the Mockingboard music player (slot %d)" % music[0], file=sys.stderr)
            s.send_blob(open(os.path.join(here, "..", "mbvideo.bin"), "rb").read(), a2hdr.MBVIDEO_ADDR)
        player = open(os.path.join(here, "..", "video.bin"), "rb").read()
        s.send_blob(player, PLAYER_ADDR)
        if not s.finish(PLAYER_ADDR):
            print(send.PROBABLY_STARTED, file=sys.stderr)
        time.sleep(1.0)                 # let it clear the screen and start listening

    print("playing %d frames, about %.1f s" % (len(frames), total), file=sys.stderr)
    t0 = time.monotonic()
    try:
        for _when, data, at in send_times(sched, a.baud):
            wait = at(t0) - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            at.sent(time.monotonic())
            port.write(data)
    except BaseException:
        stop_player(port)
        raise
    port.flush()
    rest = t0 + total - time.monotonic()
    if rest > 0:
        time.sleep(rest)                # don't close the port while bytes are still going out


if __name__ == "__main__":
    main()
