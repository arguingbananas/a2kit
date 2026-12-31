"""Drive the unified `a2kit` command end to end as a user would, in a temp dir."""
import os, subprocess, sys, wave
HERE = os.path.dirname(os.path.abspath(__file__))
CLI = [sys.executable, os.path.join(HERE, "a2kit.py")]
sys.path.insert(0, HERE)
import numpy as np
from PIL import Image, ImageDraw
import a2hdr
import testlib

tmp = testlib.tempdir()
P = lambda n: os.path.join(tmp, n)
fails, total = [], [0]

def run(*args, expect=0):
    r = subprocess.run(CLI + list(args), capture_output=True, text=True, cwd=tmp)
    return r

def check(name, cond, detail=""):
    total[0] += 1
    print("  %-52s %s" % (name, "ok" if cond else "FAILED " + detail))
    if not cond: fails.append(name)

# inputs
im = Image.new("RGB", (320, 200), "black"); ImageDraw.Draw(im).ellipse((60, 20, 260, 180), fill="white"); im.save(P("pic.png"))
os.makedirs(P("frames"))
for i in range(6):
    f = Image.new("L", (280, 192), 20); ImageDraw.Draw(f).ellipse((20 + i * 30, 60, 80 + i * 30, 120), fill=255); f.convert("RGB").save(P("frames/f%02d.png" % i))
t = np.arange(int(0.3 * 22050)) / 22050
w = wave.open(P("s.wav"), "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
w.writeframes((0.6 * np.sin(2 * np.pi * 440 * t) * 32767).astype("<i2").tobytes()); w.close()
open(P("show.toml"), "w").write('[[scene]]\nimage = "pic.png"\nhold = 1.0\n[[scene]]\naudio = "s.wav"\n')

r = run("--help"); check("help lists commands", r.returncode == 0 and "a2kit video" in r.stdout)
r = run("--version"); check("--version prints the version", r.returncode == 0 and r.stdout.strip() == "a2kit " + a2hdr.VERSION)
r = run("doctor"); check("doctor starts with the version", r.stdout.startswith("a2kit " + a2hdr.VERSION))
changelog = open(os.path.join(HERE, "..", "CHANGELOG.md")).read()
check("CHANGELOG.md has an entry for this version", "## %s (" % a2hdr.VERSION in changelog and "## Unreleased" in changelog)
r = run(); check("no arguments prints help, exit 0", r.returncode == 0 and "a2kit image" in r.stdout)
r = run("bogus"); check("unknown command exits 2 with usage", r.returncode == 2 and "unknown command" in r.stderr)

r = run("image", "pic.png", "-o", "pic.a2b"); b = open(P("pic.a2b"), "rb").read()
check("image -> HGR block", r.returncode == 0 and a2hdr.unpack(b)[0] == a2hdr.TYPE_IMAGE_HGR and len(a2hdr.unpack(b)[2]) == 0x2000)
r = run("audio", "s.wav", "-o", "s.a2b")
check("audio -> block with speaker cycle count", r.returncode == 0 and a2hdr.unpack(open(P("s.a2b"), "rb").read())[1] == a2hdr.SPEAKER_PLAYER_CYCLES)
r = run("audio", "s.wav", "-o", "sc.a2b", "--even-out")
check("audio --even-out -> a block the same size", r.returncode == 0 and len(open(P("sc.a2b"), "rb").read()) == len(open(P("s.a2b"), "rb").read()), r.stderr[-200:])
r = run("video", "frames", "-o", "c.a2v", "--fps", "6"); fps, frames, aud = a2hdr.parse_stream(open(P("c.a2v"), "rb").read())
check("video -> stream (6 frames, each starts with $FE)", r.returncode == 0 and len(frames) == 6 and all(f[0] == 0xFE for f in frames))
r = run("video", "frames", "-o", "ca.a2v", "--fps", "6", "--audio", "s.wav", "--scrub", "8"); _, fr2, aud2 = a2hdr.parse_stream(open(P("ca.a2v"), "rb").read())
check("video with --audio and --scrub", r.returncode == 0 and len(aud2) > 0 and sum(map(a2hdr.frame_audio_pages, fr2)) == len(aud2) // 256, r.stderr[-200:])
r = run("video", "frames", "-o", "ce.a2v", "--fps", "6", "--audio", "s.wav", "--gain", "1.5", "--even-out"); _, fr3, aud3 = a2hdr.parse_stream(open(P("ce.a2v"), "rb").read())
check("video with --audio, --gain and --even-out: the same amount of sound, different samples", r.returncode == 0 and len(aud3) == len(aud2) and aud3 != aud2, r.stderr[-200:])
r = run("video", "frames", "-o", "cx.a2v", "--fps", "6", "--even-out")
check("video: --even-out without --audio is refused", r.returncode == 1 and "need --audio" in r.stderr)
r = run("show", "plan", "show.toml"); check("show plan lists image, audio and table", r.returncode == 0 and "HGR page 1" in r.stdout and "scene table" in r.stdout)
r = run("mon", os.path.join(HERE, "..", "receiver.bin")); L = r.stdout.splitlines()
check("mon prints Monitor lines ending in 0800G", r.returncode == 0 and L[0].startswith("0800:") and L[-1] == "0800G")
r = run("send", "pic.a2b"); check("send without --port fails cleanly (usage error)", r.returncode == 2 and "--port" in r.stderr)
r = run("stream", "c.a2v"); check("stream without --port fails cleanly", r.returncode == 2 and "--port" in r.stderr)
r = run("video", "nope", "-o", "x.a2v"); check("video with a missing input fails non-zero", r.returncode != 0)
r = run("doctor"); import re
check("doctor reports Python, packages and built binaries", r.returncode == 0 and bool(re.search(r"^ok\s+video\.bin", r.stdout, re.M)) and bool(re.search(r"^ok\s+python 3\.", r.stdout, re.M)) and "pillow" in r.stdout)
# ---- validation and error messages (no tracebacks for ordinary mistakes)
open(P("typo.toml"), "w").write('[[scene]]\nimgae = "pic.png"\n')
open(P("two.toml"), "w").write('[[scene]]\nimage = "pic.png"\naudio = "s.wav"\n')
open(P("holdaudio.toml"), "w").write('[[scene]]\naudio = "s.wav"\nhold = 2\n')
open(P("look.toml"), "w").write('[[scene]]\nimage = "pic.png"\ncrop = true\ninvert = true\ndither = "threshold"\nhold = 1\n')
r = run("show", "plan", "typo.toml")
check("show: misspelled key is named in a one-line error", r.returncode == 1 and "imgae" in r.stderr and "Traceback" not in r.stderr, r.stderr[-200:])
r = run("show", "plan", "two.toml")
check("show: two actions in one scene is refused", r.returncode == 1 and "exactly one" in r.stderr)
r = run("show", "plan", "holdaudio.toml")
check("show: hold on an audio scene is refused", r.returncode == 1 and "hold" in r.stderr and "audio scene" in r.stderr)
r = run("show", "plan", "look.toml")
check("show: crop / invert / dither accepted on an image scene", r.returncode == 0 and "HGR page 1" in r.stdout, r.stderr[-200:])
open(P("comp.toml"), "w").write('[[scene]]\naudio = "s.wav"\neven_out = true\n')
open(P("compbad.toml"), "w").write('[[scene]]\naudio = "s.wav"\neven_out = "yes"\n')
r = run("show", "plan", "comp.toml")
check("show: even_out = true accepted on an audio scene", r.returncode == 0 and "s.wav" in r.stdout, r.stderr[-200:])
r = run("show", "plan", "compbad.toml")
check("show: even_out must be true or false", r.returncode == 1 and "even_out must be true or false" in r.stderr and "Traceback" not in r.stderr)
r = run("send", "pic.a2b", "--port", "/dev/null", "--raw", "--addr", "0x0800")
check("send: refuses to overwrite the receiver", r.returncode == 1 and "receiver" in r.stderr)
r = run("send", "pic.a2b", "--port", "/dev/null", "--raw", "--addr", "0xB000")
check("send: refuses to run into I/O and ROM", r.returncode == 1 and "I/O" in r.stderr)
r = run("peek", "C000", "1", "--port", "/dev/null")
check("peek: refuses to read I/O", r.returncode == 1 and "I/O" in r.stderr)
r = run("peek", "BD00"); check("peek without --port fails cleanly", r.returncode == 2 and "--port" in r.stderr)
r = run("crash"); check("crash without --port fails cleanly", r.returncode == 2 and "--port" in r.stderr)
r = run("canary"); check("canary without --port fails cleanly", r.returncode == 2 and "--port" in r.stderr)
r = run("chargen", "capture"); check("chargen capture without --port fails cleanly", r.returncode == 2 and "--port" in r.stderr)
r = run("chargen", "decode", "--dir", P("no-captures"))
check("chargen decode with no captures says to capture first", r.returncode == 1 and "chargen capture first" in r.stderr and "Traceback" not in r.stderr)
r = run("canary", "--port", "/dev/null", "--check", "0"); check("canary refuses a zero --check", r.returncode == 2 and "--check" in r.stderr)
r = run("--help"); check("help lists peek, crash, canary and ramload", "a2kit peek" in r.stdout and "a2kit crash" in r.stdout
                         and "a2kit canary" in r.stdout and "a2kit ramload" in r.stdout)
r = run("ramload"); check("ramload without --port fails cleanly", r.returncode == 2 and "--port" in r.stderr)
r = run("ramload", "--port", "/dev/null", "--boot", "nope.bin")
check("ramload with a missing image gives a message", r.returncode == 1 and "not found" in r.stderr and "Traceback" not in r.stderr)
r = run("ramload", "--port", "/dev/null", "--boot", "pic.a2b")
check("ramload refuses a file that isn't a boot image", r.returncode == 1 and "refusing" in r.stderr and "Traceback" not in r.stderr)
r = run("video", "frames", "-o", "x.a2v", "--fps", "0")
check("video: --fps 0 is refused", r.returncode == 1 and "--fps" in r.stderr)
r = run("video", "frames", "-o", "x.a2v", "--fps", "2.5")
check("video: fractional --fps is refused", r.returncode == 2 and "fps" in r.stderr)
r = run("video", "nope", "-o", "x.a2v")
check("video: missing input gives a message, not a traceback", r.returncode == 1 and "no such file" in r.stderr and "Traceback" not in r.stderr)
r = run("audio", "show.toml", "-o", "x.a2b")
check("audio: a non-WAV file gives a message", r.returncode == 1 and "WAV" in r.stderr and "Traceback" not in r.stderr)
os.makedirs(P("nat"))
for n in ("f1.png", "f2.png", "f10.png"):
    Image.new("RGB", (280, 192), (255, 255, 255) if n == "f10.png" else (0, 0, 0)).save(P("nat/" + n))
r = run("video", "nat", "-o", "nat.a2v", "--fps", "6")
_, nf, _ = a2hdr.parse_stream(open(P("nat.a2v"), "rb").read())
check("video: frames sorted naturally (f2 before f10)", r.returncode == 0 and len(nf) == 3 and len(nf[0]) <= 1 and len(nf[1]) <= 1 and len(nf[2]) > 1)
# ---- line speed
r = run("show", "plan", "show.toml")
check("115200 is the default speed", r.returncode == 0 and "115200 baud" in r.stdout, r.stderr[-200:])
r = run("show", "plan", "show.toml", "--baud", "19200")
check("show plan --baud 19200 plans at that speed", r.returncode == 0 and "19200 baud" in r.stdout, r.stderr[-200:])
r = run("show", "plan", "show.toml", "--baud", "57600")
check("--baud the receiver can't use is refused with the list", r.returncode == 2 and "115200" in r.stderr and "19200" in r.stderr)
r = subprocess.run(CLI + ["show", "plan", "show.toml"], capture_output=True, text=True, cwd=tmp, env={**os.environ, "A2KIT_BAUD": "19200"})
check("A2KIT_BAUD=19200 becomes the default speed", r.returncode == 0 and "19200 baud" in r.stdout, r.stderr[-200:])
r = subprocess.run(CLI + ["show", "plan", "show.toml"], capture_output=True, text=True, cwd=tmp, env={**os.environ, "A2KIT_BAUD": "fast"})
check("a bad A2KIT_BAUD gives a message", r.returncode != 0 and "A2KIT_BAUD" in r.stderr and "Traceback" not in r.stderr, r.stderr[-200:])
r = run("video", "frames", "-o", "f.a2v", "--fps", "6")
check("video gets the 115200 byte budget by default", r.returncode == 0 and "budget 1824" in r.stderr, r.stderr[-200:])
r = run("video", "frames", "-o", "s.a2v", "--fps", "6", "--baud", "19200")
check("video --baud 19200 gets a sixth of the byte budget", r.returncode == 0 and "budget 304" in r.stderr, r.stderr[-200:])
r = run("disk", "--baud", "19200", "-o", "slow.dsk")
check("disk --baud 19200 writes the 19200 boot disk", r.returncode == 0 and open(P("slow.dsk"), "rb").read() == open(os.path.join(HERE, "..", "a2kit-boot-19200.dsk"), "rb").read())
r = run("mon", os.path.join(HERE, "..", "receiver-19200.bin"))
check("mon works on the 19200 receiver", r.returncode == 0 and r.stdout.splitlines()[-1] == "0800G")
# ---- language card
t = np.arange(int(7.0 * 22050)) / 22050
w = wave.open(P("long.wav"), "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
w.writeframes((0.6 * np.sin(2 * np.pi * 440 * t) * 32767).astype("<i2").tobytes()); w.close()
open(P("long.toml"), "w").write('[[scene]]\naudio = "long.wav"\n')
r = run("show", "plan", "long.toml")
check("show plan: 7 s of sound is refused, with a hint", r.returncode != 0 and "--language-card" in r.stderr, r.stderr[-200:])
r = run("show", "plan", "long.toml", "--language-card")
check("show plan --language-card: sound splits at $C000 into the card", r.returncode == 0 and "$6000" in r.stdout and "$D000" in r.stdout, r.stderr[-200:])
r = run("video", "frames", "-o", "lc.a2v", "--fps", "6", "--audio", "long.wav")
check("video: 7 s of sound is refused, with a hint", r.returncode != 0 and "--language-card" in r.stderr, r.stderr[-200:])
r = run("video", "frames", "-o", "lc.a2v", "--fps", "6", "--audio", "long.wav", "--language-card")
check("video --language-card takes 7 s of sound", r.returncode == 0, r.stderr[-200:])
t = np.arange(int(8.6 * 22050)) / 22050               # about 134 pages: more than one burst can hold
w = wave.open(P("long9.wav"), "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
w.writeframes((0.6 * np.sin(2 * np.pi * 440 * t) * 32767).astype("<i2").tobytes()); w.close()
os.makedirs(P("one"))
Image.open(P("frames/f00.png")).save(P("one/f.png"))
r = run("video", "one", "-o", "b1.a2v", "--fps", "6", "--audio", "long9.wav", "--language-card")
check("video: sound too long for one frame's burst is refused (a burst holds at most 127 pages)",
      r.returncode != 0 and "127" in r.stderr, r.stderr[-200:])
r = run("video", "frames", "-o", "b6.a2v", "--fps", "6", "--audio", "long9.wav", "--language-card")
_, _, b6 = a2hdr.parse_stream(open(P("b6.a2v"), "rb").read()) if r.returncode == 0 else (0, 0, b"")
check("video: the same sound over 6 frames is split into bursts the player accepts", r.returncode == 0 and len(b6) > 127 * 256, r.stderr[-200:])
r = run("video", "frames", "-o", "b7.a2v", "--fps", "6", "--audio", "s.wav", "--burst-pages", "128")
check("video --burst-pages 128 is refused", r.returncode != 0 and "--burst-pages" in r.stderr, r.stderr[-200:])
r = run("stream", "lc.a2v", "--port", "/dev/null", "--install")
check("stream refuses a long clip without --language-card", r.returncode != 0 and "--language-card" in r.stderr, r.stderr[-200:])
r = run("video", "frames", "-o", "pl.a2v", "--fps", "6", "--flip", "--preload", "--budget", "1200")
pl = a2hdr.parse_preload(open(P("pl.a2v"), "rb").read()) if r.returncode == 0 else None
check("video --flip --preload stores the preloaded blocks", r.returncode == 0 and pl and pl[0] == 0x6000 and len(pl[1]) > 0, r.stderr[-200:])
r = run("stream", "pl.a2v", "--port", "/dev/null")
check("stream refuses a preloaded clip without --install", r.returncode != 0 and "--install" in r.stderr, r.stderr[-200:])
_pl = open(P("pl.a2v"), "rb").read()
_cuts = (a2hdr.HDR_SIZE + 2, a2hdr.HDR_SIZE + 4, len(_pl) // 2, len(_pl) - 1)    # in a frame's length, a frame, the preload
for _i, _cut in enumerate(_cuts):
    open(P("cut%d.a2v" % _i), "wb").write(_pl[:_cut])
    r = run("stream", "cut%d.a2v" % _i, "--port", "/dev/null", "--install")
    check("stream: a .a2v cut short at byte %d of %d is refused with a clear message" % (_cut, len(_pl)),
          r.returncode == 1 and "cut short" in r.stderr and "Traceback" not in r.stderr, r.stderr[-300:])
r = run("video", "frames", "-o", "pl2.a2v", "--fps", "6", "--preload")
check("video --preload needs --flip", r.returncode != 0 and "--flip" in r.stderr, r.stderr[-200:])
r = run("video", "frames", "-o", "pl3.a2v", "--fps", "6", "--flip", "--refill")
check("video --refill needs --preload", r.returncode != 0 and "--preload" in r.stderr, r.stderr[-200:])
r = run("video", "frames", "-o", "pl4.a2v", "--fps", "6", "--flip", "--no-refill")
check("video --no-refill without --preload is fine", r.returncode == 0, r.stderr[-200:])
r = run("lcprobe")
check("lcprobe without --port fails cleanly", r.returncode == 2 and "--port" in r.stderr)
r = subprocess.run(CLI + ["show", "plan", "nope.toml"], capture_output=True, text=True, cwd=tmp, env={**os.environ, "A2KIT_DEBUG": "1"})
check("A2KIT_DEBUG=1 shows the full traceback", r.returncode != 0 and "Traceback" in r.stderr)
# narrate: sounds too short for its filter and its head start, and options that can't work
w = wave.open(P("tiny.wav"), "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
w.writeframes((0.6 * np.sin(2 * np.pi * 440 * t[:220]) * 32767).astype("<i2").tobytes()); w.close()
for extra in ([], ["--video", "frames"]):
    r = run("narrate", "tiny.wav", *extra)
    check("narrate plays 0.01 s of sound%s" % (" under a picture" if extra else ""), r.returncode == 0 and "0.3 s of speech" in r.stderr, r.stderr[-200:])
r = run("audio", "tiny.wav", "--even-out", "-o", "tiny.a2b"); check("so does audio --even-out", r.returncode == 0, r.stderr[-200:])
w = wave.open(P("one.wav"), "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
w.writeframes(b"\0\x40"); w.close()
for extra in ([], ["--mockingboard"], ["--even-out"]):
    r = run("audio", "one.wav", "-o", "one.a2b", "--preview", "one-preview.wav", *extra)
    check(" ".join(["audio takes a single sample", *extra]), r.returncode == 0 and os.path.getsize(P("one.a2b")) > 200, r.stderr[-200:])
r = run("narrate", "one.wav"); check("and so does narrate", r.returncode == 0, r.stderr[-200:])
for extra, says in ((["--fps", "0"], "--fps must be above 0"), (["--fps", "nan"], "--fps must be above 0"),
                    (["--src-fps", "0"], "--src-fps must be positive"), (["--start", "9"], "nothing left to play")):
    r = run("narrate", "s.wav", "--video", "frames", *extra)
    check("narrate refuses %s %s" % tuple(extra), r.returncode != 0 and says in r.stderr and "Traceback" not in r.stderr, r.stderr[-200:])
# an older Python (faked: sys.version_info set to 3.10) gets one clear line, from a2kit and from show.py run on its own
for script in ("a2kit.py", "show.py"):
    fake = ("import runpy, sys; sys.version_info = (3, 10, 0, 'final', 0); sys.argv = [%r, '--help']; "
            "runpy.run_path(%r, run_name='__main__')" % (script, os.path.join(HERE, script)))
    r = subprocess.run([sys.executable, "-c", fake], capture_output=True, text=True, cwd=tmp)
    check("Python 3.10: %s says 3.11 or newer is needed" % script,
          r.returncode == 1 and "needs Python 3.11 or newer (this is 3.10)" in r.stderr and "Traceback" not in r.stderr, r.stderr[-200:])

print("CLI: %s" % ("all %d checks passed" % total[0] if not fails else "FAILED: " + ", ".join(fails)))
sys.exit(1 if fails else 0)
