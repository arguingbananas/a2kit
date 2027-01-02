# a2kit User Manual

New here? Start with the [Quick Start](QUICKSTART.md). This manual covers every command in detail.

**Contents**
1. [Concepts](#1-concepts)
2. [Setup](#2-setup)
3. [`a2kit image`](#3-a2kit-image): pictures
4. [`a2kit audio`](#4-a2kit-audio): sound, and [`a2kit music`](#a2kit-music): chip music
5. [`a2kit video`](#5-a2kit-video): animation, and [`a2kit narrate`](#a2kit-narrate): a reading under a picture; [`a2kit say`](#a2kit-say): a robot voice
6. [`a2kit show`](#6-a2kit-show): picture-and-sound shows
7. [`a2kit send`](#7-a2kit-send): upload one block
8. [`a2kit stream`](#8-a2kit-stream): play a video
9. [Housekeeping: `ping`, `peek`, `crash`, `canary`, `ramload`, `lcprobe`, `disk`, `mon`, `chargen`, `build`, `test`, `doctor`](#9-housekeeping-ping-peek-crash-canary-ramload-lcprobe-disk-mon-chargen-build-test-doctor)
10. [Troubleshooting](#10-troubleshooting)
11. [Reference](#11-reference): formats, memory map, protocol, limits

> **Status:** working on real hardware: a 1979 Apple II+ with a Super Serial Card II, a Floppy Emu, and Linux on a built-in serial port ([tested setup and measured speeds](INSTALL.md#tested-setup)). Everything is also covered by the simulator tests (`./a2kit test`).
> Timings quoted below come from those simulations.

---

## 1. Concepts

**The idea.** Your computer does the hard work (resizing, dithering, compressing). The Apple II only has to receive bytes and put them where they belong,
which even a 1 MHz 6502 does comfortably.

**What the Apple II can show.** Hi-res graphics are 280×192 pixels, one bit each: black or white. Greys are made by patterns of dots (*dithering*).
There are two screens (*page 1* and *page 2*). Sound comes from a one-bit speaker that can only click, so audio is played by timing the clicks (about 8000 samples a second, 4 bits each): crunchy but recognisable.

**The pipeline.**

```
your file --(convert)--> .a2b / .a2v file --(send)--> serial cable --> Apple II
```

| Step | Commands | Does what |
|---|---|---|
| Convert | `image`, `audio`, `video`, `show plan` | Turns PNG/GIF/WAV into Apple II data. Needs no hardware. |
| Send | `send`, `stream`, `show send` | Uploads converted data over the serial cable. |
| Receive | the *receiver* program on the Apple II | Writes incoming data into memory, then runs a program or shows the screen. |

**Files you will meet**

| Extension | Meaning | Made by |
|---|---|---|
| `.a2b` | One *block*: an image or audio data with an 8-byte header | `image`, `audio` |
| `.a2v` | A video *stream* (frames of changes, plus optional sound) | `video` |
| `.toml` | A show script | you |
| `.bin` | A built 6502 program (`receiver.bin`, `sequencer.bin`, `video.bin`) | `build` |

**Programs on the Apple II.** The *receiver* (booted from the a2kit disk, or typed in once per power-up) listens to the serial card. The *sequencer* plays shows and the *video player* plays animations;
`--install` uploads those for you through the receiver.

---

## 2. Setup

### 2.1 Your computer

Full instructions, with per-system commands and troubleshooting, are in the [Installation Guide](INSTALL.md). In short:

1. Install Python 3.11 or newer.
2. `python3 -m pip install -r requirements.txt` (pillow, numpy, pyserial), preferably inside a virtual environment. Use `requirements-dev.txt` to add `py65` for the tests and `pypdf` for rebuilding the PDFs.
3. Optional: **cc65** and **make** to rebuild the 6502 programs (the built `.bin` files are included), and **ffmpeg** to convert video files such as `.mp4`. GIFs and folders of frames need no ffmpeg.
4. Run `./a2kit doctor`. It reports anything missing.

On Windows, run commands as `python tools\a2kit.py COMMAND …` in place of `./a2kit COMMAND …`.

### 2.2 The Apple II

You need a 48K Apple II, II+ or IIe running at its normal 1.02 MHz, with a **Super Serial Card in slot 2**, connected to your computer's RS-232 serial port (built in, or a USB-to-RS-232 adapter). The full list, including the IIc, the IIgs, speed, memory and the cable, is under [Hardware](INSTALL.md#hardware) in the Installation Guide.
Everything here assumes slot 2. The slot is set in `runtime/config.inc`: change `SLOT`, run `./a2kit build` (needs cc65), and boot the new disk or retype the new `receiver.bin`.

The serial settings are 115200 baud (or 19200, see [2.4](#24-line-speed-115200-or-19200-baud)), 8 data bits, no parity, 1 stop bit. The receiver sets these in software, so the card's baud DIP switches don't matter
to a2kit; the card's wiring jumpers (which swap the transmit and receive lines) do. See [Troubleshooting](#10-troubleshooting) if nothing arrives.

### 2.3 Start the receiver on the Apple II (once per power-up)

**Option A: boot the a2kit disk.** `a2kit-boot.dsk` is a 140 KB 5.25-inch disk image (DOS 3.3 sector order) that boots straight into the receiver.
There is no DOS on it, so the memory DOS would use (`$9600–$BFFF`) stays free for sound. See the [Installation Guide](INSTALL.md#5-the-boot-disk) for getting it onto a floppy, a Floppy Emu or an emulator.

1. Connect the cable, put the disk in drive 1 of the disk controller (normally slot 6), and power on, or type `PR#6` at the BASIC prompt.
2. The screen clears and shows `A2KIT`, centred on the top line. The disk sets the line speed: `a2kit-boot.dsk` runs at 115200 baud, `a2kit-boot-19200.dsk` at 19200 (see [2.4](#24-line-speed-115200-or-19200-baud)).

The booted receiver **restarts itself after every session**: a picture, a show or a video ends and it is listening again on a freshly cleared screen, with no typing.
A key pressed while it is waiting drops you into the Monitor; `980G` (or `CALL 2432` from BASIC) starts it again.
It needs a 16-sector Disk II controller (the kind sold from DOS 3.3 onwards); an original 13-sector controller can't boot it.

**Option B: type it in.**

1. `./a2kit mon receiver.bin` prints 46 lines of Monitor input (`0800:78 A9 00 …`) and a final `0800G`. For 19200 baud, use `receiver-19200.bin`.
2. On the Apple II, reach the Monitor prompt `*` (from BASIC: `CALL -151`).
3. Type the 46 address lines, pressing Return after each. Leave out the `0800G` for now.
4. Verify: type the range `mon` printed at the end (`0800.0969` for `receiver.bin`) and compare the dump against what you typed.
5. Connect the cable and type `0800G`. You should see `A2KIT`, centred on the top line.

Typed in, the receiver **exits after each upload session** (after a picture, a show or a video), so type `0800G` again before the next one.
To get the boot disk's restart-by-itself behaviour on a typed-in receiver, also type `0980:20 2F FB 20 58 FC 20 00 08 90 F5 4C 69 FF` and start it with `980G` instead of `0800G`.

Things to know (both options):

- Pressing a key on the Apple II while the receiver is idle quits it.
- The receiver lives at `$0800–$0AFF`, which is where Applesoft BASIC keeps programs. Don't load or run a BASIC program between sessions, or you'll have to retype it.
- It is happiest on a machine booted straight to the Monitor with no disk system loaded. DOS and ProDOS use memory at the top of RAM that audio also needs.

#### After Ctrl-Reset

The first Reset after power-up runs an Applesoft cold start, which drops you at the `]` prompt and zeroes `$0800–$0802`: the receiver's first three bytes. So `980G` would hit a `BRK` straight away, showing `0802-` and the registers. Put the bytes back first. At the `]` prompt type `CALL -151`, then at the `*` prompt:

```
800:78 A9 00
48:04
980G
```

The first line restores the receiver's first bytes. The second makes `G` start the program with interrupts off, as the receiver expects. The rest of the receiver is untouched, so the banner comes back and it is listening again. Rebooting the disk (`PR#6`) also works, and starts from a clean slate. Memory you had uploaded, such as a show's sequencer, survives the Reset and the `980G` but not a reboot.

A typed-in receiver loses the same three bytes: type `800:78 A9 00` and `48:04`, then `800G` (or `980G` if you typed in the restart loop too).

#### Which receiver is running

The banner is just `A2KIT`. The speed and the build show up when a2kit first talks to it: every command reads the receiver's code back and compares it with this computer's `receiver.bin` (or `receiver-19200.bin`), says what it found, and `ping`, `send`, `show send` and `stream --install` also write it on the Apple II's screen, on the line above the bottom one: `A2KIT 115200 RX VERSION MATCH`, or `A2KIT 115200 RX VERSION MISMATCH` for a different build ([`ramload`](#a2kit-ramload) puts the current one in memory). The boot disk clears the screen when an upload session ends, so after `send` or a show the line is gone; `ping` keeps the session open, so after a `ping` it stays, with `ping`'s own line below it. If the receiver answers only at the other speed, the command stops and names the `--baud` to use. If it can't answer a read at all, as with a disk made before memory reads existed, the command says so and goes on.

---

### 2.4 Line speed: 115200 or 19200 baud

a2kit comes with two receivers and two boot disks. Everything else (the sequencer, the video player and your converted files) works with either.

| Disk | Receiver | Banner | Speed |
|---|---|---|---|
| `a2kit-boot.dsk` | `receiver.bin` | `A2KIT`; commands report `A2KIT 115200 RX …` | 115200 baud, the default. Measured on the [tested setup](INSTALL.md#tested-setup), a picture uploads in 0.9 s instead of 4.8, the starter show in 2.9 s instead of 15, and video gets six times as many bytes per frame |
| `a2kit-boot-19200.dsk` | `receiver-19200.bin` | `A2KIT`; commands report `A2KIT 19200 RX …` | 19200 baud: the fallback, and the fastest the 6551's own baud-rate generator gives |

At 115200 the receiver turns the card's baud-rate generator off and runs straight from its 1.8432 MHz crystal (crystal ÷ 16 = 115200), the same setting ADTPro uses on an unmodified Super Serial Card. At that speed a byte arrives every 88.6 cycles of the Apple II's clock and the card holds only one, so the receiver and the video player must read each byte before the next one lands. The simulator tests check that cycle by cycle: the receiver needs about 63 cycles per byte and the video player about 67.

Tell the computer which speed the receiver uses, since the two ends must match. 115200 is the default. For the 19200 disk, either pass `--baud 19200` to `ping`, `send`, `show`, `stream` and `video`, or set it once:

```bash
export A2KIT_BAUD=19200           # Linux/macOS; on Windows: set A2KIT_BAUD=19200
./a2kit ping --port /dev/ttyS0    # now at 19200
```

Start with `./a2kit ping`: at 115200 it should say `Link OK`, with a speed-test rate of about 8,700 bytes/s on a port like the tested one (about 76% of the line rate: even at the 0.6 ms per packet measured at this speed, the port is a bigger share of each packet's time; `--chunk 255` uploads claw some of it back, reaching about 9,150 bytes/s, 79%). If it reports damaged packets, try a shorter cable or use the 19200 disk. A cable and card that already work with ADTPro at 115200 are a good sign.

Video: convert with the speed you'll play at (add `--baud 19200` for the 19200 disk), since the byte budget per frame comes from it. A clip converted for 19200 plays fine at 115200; one converted for 115200 runs late at 19200 (`stream` warns you).

## 3. `a2kit image`

**What it does:** converts any picture to a 280×192 hi-res screen, in black and white or in colour, ready to display.

**When to use it:** title cards, still pictures, and checking how artwork will dither. `--preview` shows you the result without any hardware.

**Steps**

1. Pick a picture. High contrast and bold shapes work best; fine detail turns to noise at 280×192.
2. Convert it and write a preview:
   ```bash
   ./a2kit image examples/logo.png -o out/logo.a2b --preview out/logo_preview.png
   ```
3. Open the preview. If it's too dark, add `--invert`. If it has black bars and you want it to fill the screen, add `--crop`.
4. To see it on the Apple II: `./a2kit send out/logo.a2b --port /dev/ttyUSB0` (with the receiver running).

**Usage:** `./a2kit image INPUT -o OUTPUT [options]`

| Option | Meaning |
|---|---|
| `-o`, `--output FILE` | Where to write the block (required). Use `.a2b`. |
| `--dither atkinson` / `threshold` | `atkinson` (default) spreads shading into dots and looks photographic. `threshold` makes pure black and white, best for line art and text. |
| `--crop` | Scale and trim to fill the whole screen. Default is to fit the whole picture and fill the rest with black. |
| `--invert` | Swap black and white. |
| `--colour` (or `--color`) | Use the six hi-res colours, for a colour monitor or TV. See *Colour* below. |
| `--preview FILE` | Also write a PNG of the screen as the Apple II shows it: 280×192 black and white, or with `--colour` 560×384 in colour. |
| `--raw` | Write the bare 8192-byte screen with no header (for your own programs). |

**Output:** an 8200-byte `.a2b` (8-byte header + 8192-byte screen). The screen is stored in the Apple II's interleaved memory order, so it can be copied straight to `$2000`.

**Tips:** without `--colour` the picture is converted in grey. White-on-black looks best on a green or white monitor; on a colour TV, fine dot patterns can show coloured fringes (an artefact of how the Apple II makes colour).

**Colour.** The Apple II makes colour from the dot pattern itself, so `--colour` works within its rules:

- **Six colours:** black, white, violet, green, blue and orange. A dot on its own is coloured by its column (even or odd) and by its byte's palette bit (each byte holds 7 dots): violet or green with the bit off, blue or orange with it on. Two dots side by side are white.
- **Half the width:** a colour needs every other dot, so colour detail is 140 dots across.
- **Two colours per 7 dots:** besides black and white, each group of 7 dots shows either violet and green or blue and orange. Where a shape's colour changes group, its edge falls on the 7-dot grid, so edges can look blocky.

The converter tries every value of each byte and keeps the one that looks closest to the picture, then dithers the difference into what follows, so shades in between become mixes of the six colours. Bold, flat areas of colour work best. The preview shows the colours as the MAME emulator draws them; a real monitor's depend on its tint and colour controls, and look softer. On a black-and-white monitor a colour picture shows as dot patterns.

---

## 4. `a2kit audio`

**What it does:** converts a WAV file to the format the Apple II's speaker player uses: 4-bit samples at about 7972 Hz, two per byte, padded to 256-byte pages. With `--mockingboard`, it converts it for a [Mockingboard](#4-a2kit-audio) instead.

**When to use it:** to check how long and how big your sound will be, and to produce raw sample data for your own programs.
You **don't** need to run it before using sound in a show or video, because those commands read your `.wav` file directly.

**Steps**

1. Choose a short WAV (8- or 16-bit, any sample rate, mono or stereo; stereo is mixed down).
2. Convert it:
   ```bash
   ./a2kit audio examples/jingle.wav -o out/jingle.a2b
   ```
3. Read the line it prints, for example `wrote out/jingle.a2b: 6920 bytes, 1.7 s`. If it's over about 6 seconds it won't fit in a show or video (about 9 with a [language card](#a2kit-lcprobe)).
4. If it's speech, add `--even-out`. If it's too quiet or too loud, adjust `--gain`. If it's too long, use `--max-seconds`.
5. To hear it on your computer first, add `--preview out/jingle_apple.wav`: a WAV of what the Apple II's speaker will produce, worked out from the player's exact timing, whine and all.

**Usage:** `./a2kit audio INPUT -o OUTPUT [options]`

| Option | Meaning |
|---|---|
| `-o`, `--output FILE` | Output block (required). |
| `--gain N` | Multiply the volume after the sound has been normalised (default 1.0). Values above 1 clip. |
| `--max-seconds N` | Keep only the first N seconds. |
| `--even-out` | Even out the volume, which makes speech much clearer (see *Speech* below). |
| `--no-dither` | Turn off the noise added before quantising to 4 bits. It's usually left on because it hides the stepping. |
| `--mockingboard` | Convert for a Mockingboard's sound chips instead of the speaker (see *Mockingboard sound* below). Play it in a show with `mockingboard = SLOT`. |
| `--raw` | Write the bare samples with no header. |
| `--preview FILE.wav` | Also write what the Apple II's speaker will produce (with `--mockingboard`, what the Mockingboard will produce: each level held until the next): the player's 1-bit clicks, worked out cycle by cycle and averaged to 44.1 kHz. It includes the whine at the 7,972 Hz sample rate; a real speaker softens the top end a little more. In tests it matched MAME's recording of the same sound. |

**How it sounds:** the sound is low-pass filtered, resampled to about 8 kHz, normalised to near full scale and squeezed to 16 levels. Speech and simple tones work; dense music turns to hiss.

**Speech:** a voice has brief loud peaks and is much quieter the rest of the time. The sound is scaled so the loudest peak fills the 16 levels, so most of a voice uses only a level or two either side of the middle, and it comes out faint and grainy. `--even-out` fixes that the way radio does, with what audio engineers call a compressor. It cuts the bass the speaker can't play (below 150 Hz), then turns the loud parts down, so the quieter parts fill more of the levels once the whole clip is scaled up again. Nothing is clipped. On a 1994 recording of Dylan Thomas reading on the tested Apple II+, it was clearly the most intelligible of three versions: plain, `--gain 1.5` (as loud, but with about 1% of the samples clipped), and evened out. The catch is that background hiss in the pauses comes up too. Leave it off for music and sound effects, whose loudness changes are part of the sound.

**Limits:** one block holds at most 65,280 bytes (about 16 s), but a show or video has room for only about 6 seconds in total, or about 9 with a [language card](#a2kit-lcprobe) (see [memory map](#112-memory-map)).

**Mockingboard sound:** a Mockingboard (usually in slot 4) has two AY-3-8910 sound chips. They are made for music, but a chip's volume setting can also play recorded sound: with its tone and noise switched off, a channel's output simply follows its volume, so writing a new volume every 128 cycles plays samples at the same 7,972 a second as the speaker. `--mockingboard` turns each sample into one of the chip's 16 volume steps instead of a click width. The steps are spaced about 3 dB apart rather than evenly, so each sample takes the nearest step, and the small error left over is carried into the next sample, which hides the stepping much as dithering does (`--no-dither` turns that off). The sound rises from silence over its first 0.03 s and falls back over its last 0.03 s, so it doesn't start or end with a click. Both chips play it, so it comes out of both sides.

Compared with the speaker, it takes the same memory, the same time to upload and the same whole CPU while it plays, but it has no whine at the sample rate, and it comes out of the card's own audio output, which can go to an amplifier. On a card that emulates a Mockingboard, the emulation has to apply each volume write when it happens. The A2Pico's original firmware, a2picoMb, applies them in batches every 1.5 ms, which smears the sound; the a2picoMb-dataport firmware applies them on time from its 2026-12-11-dp2 release. On the tested Apple II+ with an A2Pico in slot 5, recordings of the card's output matched `--preview` closely (waveform correlation about 0.9).

**Not yet tested on a real Mockingboard.** Everything a2kit does with a Mockingboard (`audio --mockingboard`, `video --music` and `narrate`) is written for the standard card's chips and needs nothing that only the A2Pico has, but it has only been run on an A2Pico emulating one. If you try it on a real card, or a clone, please [open an issue](https://github.com/arguingbananas/a2kit/issues) saying how it went.

Only shows play recorded sound this way (`mockingboard = SLOT` on an audio scene); videos use the speaker for recorded sound, and can carry [chip music](#5-a2kit-video) on a Mockingboard instead (`video --music`).

### `a2kit music`

**What it does:** reads a chip-music file (YM or VGM, see *With music on a Mockingboard* in [`a2kit video`](#5-a2kit-video)), says how long it is and how much of the line it takes, and with `--preview` writes what the Mockingboard will play.

```bash
./a2kit music examples/tune.ym --preview out/tune.wav
```

`examples/tune.ym` is an original 16-second tune that `examples/make_examples.py` generates, the length of `balloon.gif`.

| Option | Meaning |
|---|---|
| `--preview FILE.wav` | Render the tune, rescaled to the Mockingboard's clock as `video --music` sends it, through a model of the AY-3-8910: its square-wave tones, its noise generator, its 16 envelope shapes and its volume curve, at 44.1 kHz. |
| `--max-seconds N` | Only the first N seconds. |

---

## 5. `a2kit video`

**What it does:** turns an animation into a *delta stream*: for each frame, only the screen bytes that changed. It can also add sound, or music for a Mockingboard.

**Why deltas:** a full screen is 8 KB but the cable carries about 1.9 KB a second at 19200 baud (about 11.5 KB at 115200). So each frame gets a small byte budget (about 300 bytes at 6 frames a second, about 1,800 at 115200),
spent on the changes that matter most first. Anything that doesn't fit stays pending and is sent on later frames, so the picture catches up rather than losing detail for good.

**Steps**

1. Prepare the animation as a **folder of frame images** (played in name order, with numbers sorted as numbers: `f2.png` comes before `f10.png`), an **animated GIF**, or a **video file** (needs ffmpeg).
   A plain dark background with a small moving subject works best; full-screen motion smears.
2. Convert:
   ```bash
   ./a2kit video examples/frames -o out/bounce.a2v --fps 6
   ```
3. Read the summary line: frames, bytes, how long it will take to play, and **unsent screen bytes after the last frame**. That last number should be 0 (the picture fully caught up). If it isn't, the clip is too busy: lower `--fps` (more bytes per frame), slow the motion, or shrink the moving part.
   To see it first, add `--preview out/bounce.gif`: an animated GIF of the screen exactly as the player draws it, detail still catching up included, at the speed it plays.
4. Play it: start the receiver, then `./a2kit stream out/bounce.a2v --port /dev/ttyUSB0 --install`.

**With sound**

```bash
./a2kit video examples/frames -o out/bounce_sound.a2v --fps 6 --audio examples/boing.wav
```

The speaker player needs the whole CPU and can't listen to the cable while it runs, so sound can't play *during* video. Instead the sound is split into short bursts
that play between frames while the computer stays silent for a moment. Nothing is dropped, but:

- the sound plays **in order, chopped into chunks** spread through the clip; it is not lined up with specific frames;
- the show runs **longer than the video alone**, by the length of the sound plus a short pause (0.05 s) per burst; the summary line gives the total;
- the sound is uploaded first and lives in memory, so clips with sound **need `--install`** when streamed, and the whole sound must fit in about 6 seconds (about 9 with `--language-card` and a [language card](#a2kit-lcprobe)).

**With music on a Mockingboard**

```bash
./a2kit music examples/tune.ym --preview out/tune.wav
./a2kit video examples/balloon.gif -o out/balloon_music.a2v --fps 10 --colour --music examples/tune.ym --mockingboard 4
./a2kit stream out/balloon_music.a2v --port /dev/ttyUSB0 --install
```

A Mockingboard makes the music itself: its two AY-3-8910 chips play tones, noise and envelopes, and only need a few register changes about 50 times a second. So the music plays **under the picture, with no pauses**, unlike speaker sound. The computer sends each moment's register changes as they fall due, slipped in between the picture's own commands, and the player passes them to the card as they arrive. Music takes about 300 bytes a second of the line (under 3% at 115200), and the encoder leaves that much room in each frame.

- **Where the music comes from:** chip-music files made for the same sound chip. **YM** files (`YM2!`, `YM3!`, `YM3b`, `YM5!`, `YM6!`: register dumps from the Atari ST, Amstrad CPC, ZX Spectrum and others) and **VGM** files (`.vgm`, or gzipped `.vgz`) with AY-3-8910 or YM2149 writes. Most YM files come packed as LHA archives: unpack them first (`lha x tune.ym`, or `7z x tune.ym`). a2kit rescales the tune's notes to the Mockingboard's 1.02 MHz clock, so it plays at its own pitch (notes too low for the chip are raised, with a note). YM5/YM6 special effects (digidrums, SID voices, sync buzzer) and a VGM's second AY are left out.
- **Both sides:** these tunes are written for one chip, so both of the card's chips play the same thing.
- **Hear it first:** [`a2kit music TUNE --preview FILE.wav`](#a2kit-music) renders it through a model of the chip.
- **Length:** the music is cut where the video ends, and its last command sets the volumes to 0. The player also silences the card when the video ends or a key stops it.
- **Timing:** each moment's changes go out at their time, or at the next point where a picture command ends. Without `--flip`, that is within a few milliseconds. With `--flip`, the player can't take music while it draws a fast block from memory, so a moment due then goes a little before or after, whichever is nearer: up to about 40 ms in the busiest stretches of `balloon.gif`. The summary line gives the range for each clip.
- **Not with `--audio`:** speaker bursts would stop the music, so the two can't go together.
- **Streaming:** clips with music need `--install`, which also uploads the small music player (176 bytes, to `$1B00`).

On the tested Apple II+ with an A2Pico emulating the Mockingboard in slot 5 (a real one is [still untested](#4-a2kit-audio); a2picoMb-dataport 2026-12-11-dp3), `balloon.gif` with `examples/tune.ym` played with the picture as usual, plain and with `--flip --preload`, and the music in time: in recordings of the card's output the notes were the tune's, and the drum hits after the first kept the tune's spacing to within a millisecond all the way through (the first came about 0.03 s early, which the card's own timing seems to cause).

**In colour**

```bash
./a2kit video examples/balloon.gif -o out/balloon.a2v --fps 10 --colour --preview out/balloon_preview.gif
./a2kit stream out/balloon.a2v --port /dev/ttyUSB0 --install
```

`--colour` converts each frame as [`image --colour`](#3-a2kit-image) does, with the same six colours and the same rules, and the preview GIF is in colour. The example is the colour landscape with the balloon drifting across its sky, 16 seconds at 10 frames a second. What works best:

- **Flat areas in the six colours**, as in the example. The default dither for colour video is `threshold`, which keeps still areas still; `atkinson` shades better but its dots can crawl as things move.
- **Move things 2 dots at a time** (or any even number). A colour is 2 dots wide, so a shape moved by an odd number of dots changes colour along its edges.
- **Converting takes about a second a frame**, much longer than black and white.

Colour streams play only with the player from this version of a2kit, which `--install` uploads.

**Without tearing**

```bash
./a2kit video examples/hello_apple.gif -o out/hello_apple.a2v --fps 10 --flip --preview out/hello_apple_preview.gif
./a2kit stream out/hello_apple.a2v --port /dev/ttyUSB0 --install
```

Normally the player changes the picture while it's on screen, so in busy moments the screen shows part of the old frame and part of the new one, a tear. With `--flip` the player draws each frame on the hidden hi-res page and switches to it only when the frame is complete, so you only ever see whole frames of the clip. When a picture needs more bytes than one frame's time carries, the encoder gives it the time of the next frames too and skips the frames in between: busy moments play at a lower frame rate instead of showing a mix. It plans this ahead: it picks the picture that will be due at the moment it can go on screen, so every picture appears on time and motion keeps its speed. The player also waits for the screen's vertical blank, the moment between one screen refresh and the next, before it switches, so a switch never lands halfway down the screen. The wait can take up to one screen refresh (17 ms), so the computer sends the start of the next frame meanwhile, as a *fast block* that the player keeps in memory and draws, about six times faster than the line, right after the switch. A page that is two pictures behind also copies, from the page on screen, the bytes that are already right there, which costs the line 2 bytes a stretch instead of every byte. The costs:

- **Skipped frames in busy moments.** Each page catches up from two frames back, so a busy scene needs up to twice the bytes. In `hello_apple.gif` at 10 frames a second, 60 of the 319 frames are skipped: the walker scene plays in full, while the apple splitting in two and the full-screen wipes play at 3–5 frames a second. The summary line says how many frames were skipped. `--preload` (below) shows more of them; otherwise use a lower `--fps` or simpler scenes if that's too many. `--flip` works up to 45 frames a second at 115200 baud, 32 at 19200.
- **A little longer.** If the last page isn't finished when the clip ends, a few frames are added to finish it, so the clip always ends on its last frame (3 frames, 0.3 s, for `hello_apple.gif`).
- **One frame later.** What you see is always the frame before the one being drawn, and the stream ends with one extra frame mark to show the last one.
- **A real Apple II.** The wait reads the *floating bus*, the byte the video circuit last read, which is there on the II, II+ and IIe (tested on a II+). Where it's missing or the CPU is accelerated, the wait gives up in time and the switch is simply untimed.

Flipped streams play only with the player from this version of a2kit, which `--install` uploads.

**Preloading the busiest moments**

```bash
./a2kit video examples/hello_apple.gif -o out/hello_apple.a2v --fps 10 --flip --preload
./a2kit stream out/hello_apple.a2v --port /dev/ttyUSB0 --install
```

The serial line is the limit in busy moments, but the Apple II's memory isn't full. With `--preload`, when a picture can't be finished on time, the encoder puts the smallest part of its work that lets it be on time into fast blocks, which `stream --install` uploads into free memory before playing. The player then draws that part from memory, while the line carries the rest. A picture so busy that even drawing it from memory takes longer than a frame is spread over a few frames, with a block from memory in each. Preloaded blocks go after the sound, up to `$BFFF` (24 KB for a clip without sound), and with `--language-card` on into a [language card](#a2kit-lcprobe)'s `$D000–$FEFF` (12 KB more). There isn't enough for every busy moment, so `--preload-share` chooses how it's shared out:

- **`benefit`** (the default): the encoder first plans the clip without preload to find the stretches where a picture stays on screen too long, then works out how much smoother each one gets with memory, and gives the memory to those that gain the most per byte. The leftover copies of a frame go in memory too. Converting takes longer (about 75 seconds for `hello_apple.gif`, against 8).
- **`first`**: the memory goes to the busy frames in order until it's full, and leftover copies go on the line. The early wipes get smoother, but the later ones stay jerky.

For `hello_apple.gif` at 10 frames a second (the longest any picture stays on screen in each wipe: the apple splitting, the iris, the middle, the cloud and the last one):

| | Frames shown | Longest holds |
|---|---|---|
| No preload | 242 of 319 | 0.4, 0.7, 0.5, 0.8, 0.8 s |
| `--preload --no-refill` (`benefit`) | 273 | 0.4, 0.5, 0.1, 0.8, 0.7 s |
| `--preload-share first --no-refill` | 269 | 0.4, 0.2, 0.4, 0.8, 0.8 s |
| `--preload --no-refill --language-card` (`benefit`) | 280 | 0.4, 0.5, 0.1, 0.6, 0.3 s |
| `--preload-share first --no-refill --language-card` | 292 | 0.4, 0.2, 0.1, 0.8, 0.8 s |
| `--preload` (`benefit`, refilling) | 310 | 0.3, 0.5, 0.1, 0.1, 0.2 s |
| `--preload --language-card` (`benefit`, refilling) | 311 | 0.3, 0.5, 0.1, 0.1, 0.2 s |

The upload takes about 3 seconds more (4.5 with the card). The summary line says how much is preloaded and for how many frames.

**Refilling the memory while it plays.** Once a preloaded block has been drawn, its memory is free again, and in calm moments the line has time to spare (in `hello_apple.gif`, about 99 KB of it over the clip). With `--preload` (or `--refill`, the same thing), when the memory is full the encoder puts the next block where blocks already drawn were, and sends its bytes in those spare moments beforehand, in store ops the player writes to memory without drawing anything. So the 24 KB (36 KB with a card) does the work of much more: in `hello_apple.gif` about 27 KB more is sent this way, and the busy stretches get what they need. Each block's bytes still arrive before the frame that draws it; the frames that carry them only get longer, never later. What's left is the iris wipe, which is limited by how fast the 6502 can draw from memory, not by memory. A store damaged on the line is detected by its check byte and the rest of that frame discarded, but its bytes may already be in memory: a picture drawn from them later can show the damage until the screen is redrawn there. On the II+ through a video grabber, `hello_apple.gif` played this way with no tearing and the holds as planned. `--no-refill` turns it off, so each preloaded block stays where it was uploaded.

**Usage:** `./a2kit video INPUT -o OUTPUT [options]` where INPUT is a folder, a GIF or a video file.

| Option | Meaning |
|---|---|
| `-o`, `--output FILE` | Output stream (required). Use `.a2v`. |
| `--fps N` | Playback frames per second, a whole number from 1 to 60 (default 6). Higher fps means fewer bytes per frame. |
| `--src-fps N` | The frame rate of your *input*, if different (default: same as `--fps`). Example: a folder shot at 24 fps played at 6 fps is `--src-fps 24 --fps 6`, which keeps every 4th frame. A slower input has its frames repeated: `--src-fps 5 --fps 10` shows each one twice. |
| `--baud N` | The link speed used to work out the byte budget: 115200 (default) or 19200 ([2.4](#24-line-speed-115200-or-19200-baud)). |
| `--budget N` | Set the bytes-per-frame budget directly, overriding the baud-based default. |
| `--dither ordered` / `atkinson` / `threshold` | `ordered` (default) gives stable dots that don't shimmer between frames and keep the changes small. `atkinson` looks better on stills but flickers in motion. With `--colour`: `threshold` (default) or `atkinson`. |
| `--colour` (or `--color`) | Use the six hi-res colours, for a colour monitor or TV (see *In colour* above). |
| `--crop` | Fill the screen instead of letterboxing. |
| `--max-seconds N` | Use only the first N seconds. |
| `--flip` | Draw each frame on the hidden page and flip to it in the vertical blank once it's complete, so you only ever see whole frames (see *Without tearing* above). Needs up to twice the bytes; frames are skipped while a page catches up. |
| `--preload` | Only with `--flip`. Upload part of the busiest frames' work into free memory before playing, so fewer frames are skipped (see *Preloading the busiest moments* above). Stream the clip with `--install`. Can't be used with `--scrub`. |
| `--refill` / `--no-refill` | With `--preload`, refilling is on by default: when the memory is full, reuse what earlier frames have drawn from, sending later blocks into it in the line's spare time (see *Refilling the memory while it plays* above). `--no-refill` turns it off. |
| `--preload-share benefit` / `first` | With `--preload`: share the memory out where it smooths playback the most per byte (`benefit`, the default; slower to convert), or to the busy frames in order (`first`). See *Preloading the busiest moments* above. |
| `--scrub N` | Re-send N screen bytes every frame in a rotating sweep, which repairs damage after a lost byte (a full sweep takes 8192÷N frames). Off by default; 8–16 is cheap insurance on a shaky link. |
| `--audio FILE.wav` | Add sound, played in bursts between frames. |
| `--music TUNE` | Add music from a YM or VGM file, played on a Mockingboard under the picture (see *With music on a Mockingboard* above). Can't be used with `--audio`. |
| `--mockingboard SLOT` | The Mockingboard's slot, 1–7, for `--music` (default 4). |
| `--language-card` | With `--audio`, allow up to about 9 seconds of sound, the last 3 in a [language card](#a2kit-lcprobe); with `--preload`, preload into the card too (12 KB more). Stream the clip with `--language-card` too. |
| `--burst-pages N` | Length of each sound burst in 64 ms units (default 1, at most 127). The encoder raises it if there would be more bursts than frames; a clip whose sound would need bursts longer than 127 units (8.1 s) is refused: use more frames or shorter sound. |
| `--gain N` | Only with `--audio`. Volume multiplier, as in [`a2kit audio`](#4-a2kit-audio) (default 1.0). Values above 1 clip. |
| `--even-out` | Only with `--audio`. Even out the sound's volume, as in [`a2kit audio`](#4-a2kit-audio); use it for narration, not for effects or music. |
| `--preview FILE.gif` | Also write an animated GIF of the screen as the player leaves it after each frame (with `--flip`, the page on screen while each frame is drawn), at the speed the clip plays: each frame lasts 1/fps, plus any sound burst after it. For the sound, use [`a2kit audio --preview`](#4-a2kit-audio). |

**Notes**

- GIF frame timings are ignored: every frame is played at `--fps`.
- The screen starts black, so a dark background costs nothing, while a bright or noisy one takes many frames to paint at the start.
- A change to the whole screen (a cut, a wipe) needs about 8 KB, several frames' budget, so the picture catches up over about a second with a visible sweep. `examples/hello_apple.gif` shows this at its transitions; between them, at 10 frames a second, it keeps up.
- Video files need `ffmpeg` on your PATH. Tested with an H.264 `.mp4` made from the example frames; frame folders and GIFs are tested too. Other video formats go through the same ffmpeg step but haven't been tried.

### `a2kit narrate`

**What it does:** plays a recording of a voice (a poem, a story) on a Mockingboard for as long as it lasts, with a black-and-white animation on the hi-res screen, both streamed through the serial card while they play. Nothing is converted to a file first: the command converts and sends in one go.

```bash
./a2kit narrate examples/long.wav --video examples/balloon.gif --port /dev/ttyUSB0 --mockingboard 4
./a2kit narrate examples/long.wav --video examples/balloon.gif --video-preview out/narrate.gif --preview out/narrate.wav
```

The second line only converts (no `--port`): it reports how the picture fits, and writes what the screen will show and what the card will play. `examples/long.wav` is a scale rather than a voice; any WAV works, and it's meant for speech.

**How the work is shared.** The Apple II does the playing and the drawing; the computer plans. The 6502 takes every byte off the serial card into a 16 KB ring buffer, plays a sample at each tick of the Mockingboard's timer (4,906 a second with a picture, 5,428 without), and between samples decodes the picture: it draws each frame's changes on the hidden hi-res page (copies, fills, and single scattered bytes) and changes pages at the frame's time. The computer works out which bytes change from frame to frame, and lays the stream out so the 6502 never has more to do between two samples than it has time for: it knows what each of the player's steps costs in cycles (the tests check those numbers against the player), and where a frame would need more, it spreads the frame's changes out, so the picture falls behind its time rather than the sound. Each sample is one byte, two volume levels of 4 bits, about 4,900 bytes a second; the picture takes what's left of the line. The computer sends each byte about a second before it's needed, never so early that the ring could overflow.

- **What suits it:** line art and small moving shapes. A frame costs about two samples' time per changed byte, so a scene change is best brought in as a wipe over a couple of seconds; the report says if frames would come late (`frames up to N s late`) and how many cycles late the planner expects any sample to be.
- **Pictures:** frames folders, animated GIFs, or video files through ffmpeg (as [`a2kit video`](#5-a2kit-video) reads them), at `--fps` (default 5); both hi-res pages start with the first frame. The picture is cut where the speech ends, or shown to its end if it's shorter.
- **Sound:** the voice is evened out (as [`audio --even-out`](#4-a2kit-audio)) and played on the first AY chip: each sample is the sum of two volume levels, on its channels A and B, so on a stereo card it comes from one side (the left). The card must apply each volume write when it happens: an A2Pico needs the a2picoMb-dataport firmware, 2026-12-11-dp2 or later (see [Mockingboard sound](#4-a2kit-audio)).
- **Speech sounds like an old phone call:** the words are clear, with some hiss over them. The sound chip has only 16 volume levels, unevenly spaced, and speech is made by setting two of its volumes for every sample; chip music sounds much cleaner because the chip makes the tones itself. The card plays what `--preview` writes, so listen to the preview to hear what you'll get.
- **Line speed:** 115200 only; 19200 can't carry the speech. The computer must be able to send mark parity (Linux can; a2kit says so before uploading anything if it can't).
- **A sound cable matters:** unlike uploads, which are checked, the stream has no checksums or resync marks (there's no time for them between samples). The player never misses a byte by its own timing, but a byte damaged on the cable puts every later step out of line, which can scribble over memory and crash the Apple II (Ctrl-Reset, then `PR#6`). Uploads and `ping` passing reliably are a good sign.
- **Ctrl-C** stops the stream and silences the card; a key on the Apple II stops the player too. Afterwards the receiver answers again. The player and its buffer overwrite the show and video players: use `--install` with the next `stream`.
- **Tested:** only with an A2Pico emulating the card, not yet with a real Mockingboard. On the Apple II+ with the A2Pico in slot 5 (a2picoMb-dataport 2026-12-11-dp3): a 158-second LibriVox reading under an original animation at 5 frames a second (789 of them) played to the end with every scene drawn cleanly, the speech 16-17 dB above the noise with no drift over the whole reading, and the receiver answering afterwards.

| Option | Meaning |
|---|---|
| `--video SRC` | The picture: a folder of frames, an animated GIF or a video file. Without it, only the speech plays. |
| `--fps N` | Picture frames a second (default 5). |
| `--src-fps N` | Frame rate of the `--video` folder or GIF (default: same as `--fps`). |
| `--dither MODE` | How grey becomes black and white: `threshold` (default: line art changes least), `ordered` or `atkinson`. |
| `--crop` / `--invert` | Fill the screen, cutting the edges, rather than pad; swap black and white. |
| `--mockingboard SLOT` | The Mockingboard's slot, 1–7 (default 4). |
| `--start S` / `--seconds S` | Where in the WAV to start, and how much to play. |
| `--gain N` | Louder (above 1) or quieter. |
| `--period N` | Cycles per sample, 185–257 (default 208 with a picture, 188 without). Lower is clearer speech but leaves less time for the picture. |
| `--preview FILE.wav` | Write what the card will play. |
| `--video-preview FILE.gif` | Write the picture as it will be shown, frame by frame at the times the plan shows them. |

---

### `a2kit say`

Speaks English text in a robot voice, on a Mockingboard with the SSI-263 speech chip (an A2Pico with a2picoMb imitates one). Experimental.

```sh
./a2kit say "Hello. I am an Apple two computer." --port /dev/ttyUSB0 --mockingboard 4
./a2kit say --file story.txt --port /dev/ttyUSB0 --pitch 130 --speed 1.1
```

The computer turns the words into the chip's sounds, 5 bytes each, about 100 bytes for a second of speech, and a small program on the Apple II hands them to the chip one by one. So about eight minutes fit in memory, and nothing has to keep up with the line. Any key stops it. Without `--port` it only says how long the speech would be.

- `--mockingboard SLOT`: the card's slot, 4 unless you say otherwise. If nothing that can speak is there, it says so.
- `--pitch`: how high the voice is, 70 to 250 Hz; `--speed`: 0.5 to 2.
- `--phones` prints how each word is pronounced. English spelling has few rules and many exceptions, so some words come out wrong: respell them the way they sound (`kernel` for `colonel`).
- Numbers, prices, `2nd`, `p.m.` and common abbreviations are read as words. In a text that is all capitals, words are read as words; in any other, short words in capitals are spelled out (`USB`).

**Not yet tested on a real SSI-263**, only on an A2Pico imitating one.

## 6. `a2kit show`

**What it does:** builds a *show*, an ordered list of scenes (pictures, sounds, pauses) described in a small text file, and sends it to the Apple II, where the *sequencer* plays it.

**Two commands**

- `./a2kit show plan SHOW.toml` converts everything and prints what would be uploaded. Needs no hardware.
- `./a2kit show send SHOW.toml --port PORT [--install]` uploads and starts it.

**Steps**

1. Copy the starter script: `cp examples/show.toml myshow.toml`.
2. Edit it. Paths are relative to the script file.
3. Check it: `./a2kit show plan myshow.toml`. It prints one line per piece (address, size, what it is, and "packed to N bytes" for a picture that goes [packed](#7-a2kit-send)), the total size and the estimated upload time.
4. Make sure the receiver is listening (boot disk: it is; typed in: `0800G`).
5. Send it: `./a2kit show send myshow.toml --port /dev/ttyUSB0 --install`. Without `--install`, `send` first reads the sequencer back from the Apple II, and uploads it too if it's missing or different, saying so. `--install` skips the check and always sends a fresh copy. It names each piece as it uploads it, then reports how long the upload took (about 4 s for the starter show at 115200 baud). Pictures that are quicker packed go first, each unpacked in a short session of its own, before any sound; `--no-pack` sends them as they are.
6. Watch. Press any key to stop between scenes (sound cannot be interrupted once it starts).

**The script format**

```toml
[[scene]]
image = "logo.png"     # show this picture (pages 1 and 2 take turns)
hold  = 3.0            # optional: stay on it for 3 seconds

[[scene]]
audio = "jingle.wav"   # play this sound over whatever is on screen
gain  = 1.0            # optional volume

[[scene]]
wait = 2.0             # pause for 2 seconds
```

| Scene key | Meaning |
|---|---|
| `image` | A picture, converted like `a2kit image` (letterboxed, Atkinson dither). The first image goes to page 1, the second to page 2, and later ones to whichever page isn't on screen (see *More than two pictures*). |
| `hold` | Only with `image`. Seconds to wait after showing it. |
| `crop`, `invert`, `dither`, `colour` | Only with `image`. Same meaning as the `a2kit image` options: `crop = true`, `invert = true`, `dither = "threshold"` (default `"atkinson"`), `colour = true` (or `color = true`). |
| `audio` | A WAV file, played when this scene is reached. |
| `gain` | Only with `audio`. Volume multiplier (default 1.0). |
| `even_out` | Only with `audio`. `even_out = true` evens out the volume, like `a2kit audio --even-out`; use it for speech. |
| `mockingboard` | Only with `audio`. `mockingboard = 4` plays the sound on the [Mockingboard](#4-a2kit-audio) in slot 4 instead of the speaker (any slot 1–7). `send` then also uploads the Mockingboard player (437 bytes, to `$1900`). |
| `wait` | Seconds to do nothing. Times are in steps of 0.1 s. |

Each `[[scene]]` has exactly one of `image`, `audio` or `wait`, and only the keys listed for it. A misspelled or misplaced key is an error that names the key, so typos don't pass silently.

**When the show ends the screen goes back to text.** If you want the last picture to stay up for a while, give it a `hold` or add a `wait` after it.

**More than two pictures.** The first two pictures go straight to the two hi-res pages. A third or later one is kept [packed](#7-a2kit-send) in the space from `$6000` that sound uses, and when its turn comes the sequencer unpacks it onto the page that isn't on screen, then shows it. Unpacking takes 0.1–0.4 s, so the picture before it stays up that much longer than its `hold`. The starter show's colour landscape is kept this way (1,264 bytes).

**Limits**

- Pictures after the second share the space from `$6000` to `$BFFF` (24K) with the sound, packed: line art takes 1–3K, a dithered photo 4–8K.
- Sound totals about **6 seconds** across the show, or about 9 with `--language-card` and a [language card](#a2kit-lcprobe).
- About 40 scene entries (a `hold` counts as one extra).
- If you break a limit, `plan` stops with a message such as `picture doesn't fit below $C000` or `audio doesn't fit below $C000`.

**Usage:** `./a2kit show plan|send SHOW.toml [options]`. Options: `--port`, `--baud` (default 115200, or `A2KIT_BAUD`), `--install`, `--rtscts`, `--language-card` (longer sound in a [language card](#a2kit-lcprobe); give it to `plan` and `send` alike).

> The upload ends by jumping to the sequencer at `$0C00`, so it has to be there. `send` checks: if the sequencer is missing, for example after a power cycle or a `canary` fill, or doesn't match `sequencer.bin`, it says `the sequencer isn't in memory, so it is uploaded too` and sends it. If the receiver can't answer the check, which happens with a disk built before memory reads existed, it says `couldn't be checked` and sends it anyway.

---

## 7. `a2kit send`

**What it does:** uploads one file to the Apple II and, by default, displays it. The workhorse for single pictures, and for loading any data to any address.

**Steps (a picture)**

1. Convert: `./a2kit image examples/logo.png -o out/logo.a2b`.
2. Make sure the receiver is listening (boot disk: it is; typed in: `0800G`).
3. Send: `./a2kit send out/logo.a2b --port /dev/ttyUSB0`. A progress counter runs while it uploads, and the picture appears at the end.
4. Press a key on the Apple II to return to text.

**Sending other things**

```bash
./a2kit send mydata.bin --port /dev/ttyUSB0 --raw --addr 0x6000       # raw bytes to $6000
./a2kit send prog.bin   --port /dev/ttyUSB0 --raw --addr 0x6000 --exec 0x6000   # ...then run it
```

**Usage:** `./a2kit send FILE --port PORT [options]`

| Option | Meaning |
|---|---|
| `--port PORT` | Serial port (required), e.g. `/dev/ttyUSB0`, `COM3`. |
| `--baud N` | Line speed: must match the receiver, 115200 (default) or 19200 with `a2kit-boot-19200.dsk`. If it doesn't, `send` says which to use. `A2KIT_BAUD` sets the default. |
| `--addr A` | Load address, like `0x2000`. Optional for picture blocks (they load to `$2000`); required for anything else. |
| `--exec A` | When the upload finishes, run the code at this address. The default, 0, instead shows hi-res page 1 until a key is pressed. The code is called with `JSR`: end it with `CLC` and `RTS` so the boot disk's receiver listens again. Returning with carry set means "a key was pressed" to the receiver, which then drops to the Monitor (`980G` restarts it). If the Apple II's reply to the end of the upload is lost, a2kit checks a byte it left at `$07F7` (bottom right of the text screen, which the boot disk clears when your code returns) so it never runs the code twice. |
| `--raw` | Send the file as-is, with no a2kit header (needs `--addr`). |
| `--keep-header` | Also send the 8-byte a2kit header. |
| `--chunk N` | Bytes per packet, 1–255 (default 128). Smaller packets recover faster on a noisy link. |
| `--retries N` | Resends per packet before giving up (default 5). |
| `--rtscts` | Turn on hardware flow control on your computer's port. Leave off unless your cable needs it. |
| `--language-card` | Also allow `--addr` in `$D000–$FEFF`, which goes to a [language card](#a2kit-lcprobe)'s RAM. |
| `--no-pack` | Send a picture as it is, never packed (see below). |

**Packed pictures:** a picture goes packed when that's quicker, and `send` says so ("packed to 2600 bytes"). The packed bytes go to `$6000` with a 155-byte unpacker at `$0300`; a short extra session runs the unpacker, which writes the picture to its page, and the receiver starts listening again. Line art, text and flat areas pack well (the starter logo to 32%, a blank screen to 3%); dithered photos much less (the sphere to 55%, colour photos to about 75%), and at 115200 baud those often go as they are, since unpacking takes a few tenths of a second. On the Apple II+ at 115200, the logo took 0.6 s instead of 0.9 s. At 19200 baud almost every picture is quicker packed. Nothing in the receiver or the boot disk changed for this.

**How it protects your data:** each packet carries an address and a checksum, and the Apple II replies ACK or NAK. A bad packet is resent and never written to memory. The last packet starts the upload (or the show, or the video player); if its ACK goes missing, the computer first asks whether the receiver is still listening, and only resends if it is. If it isn't, the program has most likely started, so instead of an error you get a warning to check the Apple II's screen.

**Protected memory:** `send` refuses (before opening the port) any destination that would overwrite zero page and the stack (`$0000–$01FF`), the receiver and its buffer (`$0800–$0AFF`), or I/O and ROM (`$C000–$FFFF`). With `--language-card`, `$D000–$FEFF` is allowed and goes to the card.

**Not for videos:** `.a2v` files are played with [`stream`](#8-a2kit-stream).

---

## 8. `a2kit stream`

**What it does:** plays a `.a2v` video on the Apple II.

**Steps**

1. Convert a clip with `a2kit video` and check that it reports 0 unsent bytes.
2. Make sure the receiver is listening (boot disk: it is; typed in: `0800G`).
3. Run: `./a2kit stream out/bounce.a2v --port /dev/ttyUSB0 --install`.
4. `--install` uploads the video player (and the sound, or the Mockingboard music player, if the clip has either), starts it, and then streams the frames. The Apple II clears the screen and the animation paints in; the first moments may look rough while the screen fills.
5. The video ends by itself. Press any key on the Apple II to stop early.

**Usage:** `./a2kit stream FILE --port PORT [options]`

| Option | Meaning |
|---|---|
| `--port PORT` | Serial port (required). |
| `--baud N` | Line speed: must match the receiver, 115200 (default) or 19200 with `a2kit-boot-19200.dsk`. `A2KIT_BAUD` sets the default. |
| `--install` | Upload the video player (and any sound) first. Use it every time unless the player is already running. **Required** for clips with sound or music. |
| `--rtscts` | Hardware flow control on your port. |
| `--language-card` | Needed for a clip made with `video --language-card`: uploads the part of the sound past 6.2 s, and preloaded blocks past `$BFFF`, to a [language card](#a2kit-lcprobe). |

**Things to know**

- After the player starts there is **no flow control and no per-packet acknowledgement**. The computer therefore keeps its own model of the serial line: it sends each frame at its due time but never before the previous one has finished crossing the cable, and after a frame that ends in a sound burst it stays silent until the burst is over. It doesn't rely on the operating system or the USB adapter saying when bytes have left, which they don't report reliably.
- The player checks the stream as it goes, discards a damaged frame and carries on at the next one, but it can't ask for a resend. Use `--scrub` when you encode if your link is shaky.
- If `stream` warns that frames run behind, the clip's byte budget is too high for your link: re-encode with a lower `--fps` or `--budget`.
- For clips with sound, the computer pauses for each sound burst, so total running time is the video length plus the sound length.
- For clips with Mockingboard music, the computer sends the music's register changes as they fall due, between the frames' commands; nothing pauses.

---

## 9. Housekeeping: `ping`, `peek`, `crash`, `canary`, `ramload`, `lcprobe`, `disk`, `mon`, `chargen`, `build`, `test`, `doctor`

### `a2kit ping`

Checks the serial link to a running receiver and measures it. Run it before your first upload, and whenever uploads fail.

**Steps**

1. Start the receiver on the Apple II (boot the disk, or `0800G`). The banner must be on screen.
2. Run:
   ```bash
   ./a2kit ping --port /dev/ttyUSB0
   ```
3. Watch the Apple II's bottom line: each ping writes `A2KIT PING 1 OF 10`, `2 OF 10` and so on there. Seeing it count up proves the data really arrives in the Apple II's memory, not just that something answers.
4. Read the summary and the plain-language verdict at the end (below).

ping never ends the session, so the receiver keeps listening and you can `send`, `show send` or `stream` straight afterwards.
It writes to the bottom text line (`$07D0–$07F7`), to the line above it, where it shows [which receiver it found](#which-receiver-is-running) (`$0750–$0777`), and to the first `--chunk` bytes of hi-res page 2 (`$4000`), so don't run it between uploading data there with `send` and using it.

Every a2kit command that opens the port (`send`, `show send`, `stream`, `ping`, `peek`, `crash`, `canary` and `ramload`) first switches it to **low-latency mode** where the driver offers it; ping also says `(low-latency mode on)` on its first line when it did. On Linux this turns an FTDI USB adapter's 16 ms latency timer down to 1 ms with no `sudo`, until the adapter is unplugged. On a built-in port it changes nothing measurable; on Windows and macOS it does nothing.

**What it reports**

Each ping prints its round trip, split into two parts:

- **line and Apple II:** the time the bytes need on the cable at the `--baud` speed, plus the receiver's work. This part is fixed.
- **port:** whatever is left. This is the delay your computer's serial port adds before the reply reaches the program.

After the pings, a **speed test** sends `--speed` full packets and reports the real upload rate, as bytes per second, as a share of the line rate (1,920 bytes/s at 19200 baud, 11,520 at 115200), and as the time an 8 KB picture would take.

The verdict at the end is one of these:

| Verdict | Meaning |
|---|---|
| `Link OK` | Every packet was acknowledged. If your port adds more than 5 ms per packet, it also says how much faster uploads would be without that, judged from the speed test (see below). |
| `No reply at all` | Nothing came back. It lists what to check, in order: the receiver, the port name, the cable and jumpers, the adapter type, the slot. |
| `Bytes come back, but not the receiver's replies` | Usually a speed mismatch: `--baud` must match the disk (115200, or 19200 with `a2kit-boot-19200.dsk`); a command that can read the receiver says which. Otherwise wiring or signal levels. |
| `some packets arrive damaged` | NAKs: the Apple II got packets that failed their checksum. Noise, a long or poor cable, or a marginal adapter. |
| `Some packets got no reply` | A loose connection, or the receiver stopped (a key pressed on the Apple II). |

The exit code is 0 when every packet was acknowledged, 1 otherwise, so ping can be used in scripts.

**Options:** `--port` (required), `--baud` (default 115200, or `A2KIT_BAUD`), `--count` pings (default 10), `--speed` speed-test packets (default 16; 0 skips it), `--chunk` bytes per speed-test packet (1–255, default 128), `--timeout` seconds to wait for each reply (default 1.0).

**If the port delay is high**

Uploads wait for a one-byte reply after every packet, so a port that holds replies back slows every upload (video streaming has no replies and isn't affected). Typical causes and fixes:

| Port | Typical delay | What to do |
|---|---|---|
| USB adapter with an FTDI chip | Up to 16 ms (its "latency timer"); 11 ms measured on a tested FT232R at 115200, and 1.1 ms with the timer at 1 ms | Linux: every a2kit command that opens the port sets the 1 ms timer itself. By hand: `echo 1 \| sudo tee /sys/bus/usb-serial/devices/ttyUSB0/latency_timer`. Windows: Device Manager → the port → Port Settings → Advanced → Latency Timer: 1 ms. |
| Built-in serial port (16550-type) | 0.6 ms measured at 115200 and 2.2 ms at 19200 on Linux (a lone reply waits for the chip's FIFO timeout) | Linux, where the kernel offers it: `echo 1 \| sudo tee /sys/class/tty/ttyS0/rx_trig_bytes` |
| Other USB adapters (CH340, CP210x, PL2303) | Usually 1–3 ms | Little to tune. |

Larger packets also help, since each one pays the delay once: `./a2kit send --chunk 255`. The exception is an FTDI adapter still on its 16 ms timer: every packet then takes a whole number of 16 ms periods, and at 115200 a 255-byte packet takes two where a 128-byte one takes one, so the rate stays about the same (see the measurements in the [Installation Guide](INSTALL.md#tested-setup)).

### `a2kit peek`

Reads Apple II memory through the running receiver and prints it like the Monitor's dump.

```bash
./a2kit peek BD00 16 --port /dev/ttyUSB0
./a2kit peek 2000 8192 --port /dev/ttyUSB0 -o screen.bin
```

Addresses are in hex, and the length is 16 bytes if you leave it out. `-o` also saves the bytes to a file.
`$C000–$C0FF` is refused, because just reading a soft switch can change the machine's state, and so is `$CFFF`, which switches off the cards' `$C800` ROMs. The slot ROMs at `$C100–$C7FF` can be read. Reading a card's page first (`$Cn00` for slot n) also switches in that card's `$C800` ROM, if it has one:

```bash
./a2kit peek C600 256 --port /dev/ttyUSB0 -o disk2-boot.bin       # the Disk II boot ROM in slot 6
./a2kit peek C200 256 --port /dev/ttyUSB0 -o ssc-c200.bin         # the serial card's slot 2 page, which selects it ...
./a2kit peek C800 1792 --port /dev/ttyUSB0 -o ssc-c800.bin        # ... then its $C800-$CEFF ROM
```

The Super Serial Card's 2 KB ROM is those two files joined: `$C800–$CEFF` first, then the `$C200` page. Its `$CF00–$CFFF` reads aren't ROM.

`$D000–$FFFF` reads ROM, not a language card.

### `a2kit crash`

If a program hits `BRK`, or a stray interrupt arrives, the receiver keeps the Monitor's saved registers, prints them on the screen as usual, and goes on listening instead of stopping at the `*` prompt. A key still drops to the Monitor. For an interrupt, the address shown is where it struck, not 2 past a `BRK`.

```bash
./a2kit crash --port /dev/ttyUSB0            # report any crash since the receiver started
./a2kit crash --port /dev/ttyUSB0 --watch    # stay connected and log a crash when it happens
```

The report gives the registers, the vectors at `$03F0`, the whole stack page, and whether the receiver's own code still matches `receiver.bin`.
`--watch` checks every 30 seconds (`--interval` changes that), logs each crash with its time, and also logs when the Apple II stops answering, which is all you'll see from a hang or a crash that never reaches `BRK`. It keeps the port open until you stop it.

Both commands need the receiver running from a disk built with these features. An older one just doesn't answer. A marker sent while nothing has the port open is lost, but the report is still there to read later.

The receiver sends read replies back-to-back, so these commands may not work on a card refitted with a WDC 65C51, which always reports its transmitter as ready.

### `a2kit canary`

Fills free RAM with a known pattern, then reads it back every few minutes and logs any byte that changes. Use it on a machine that crashes or hangs when left alone, to find RAM that loses its contents or writes that land in the wrong place.

```bash
./a2kit canary --port /dev/ttyUSB0              # fill, then check every 5 minutes
./a2kit canary --port /dev/ttyUSB0 --no-fill    # go on checking a region an earlier run filled
```

It fills `$0B00–$BFFF`, the 45 KB that the receiver, the Monitor and the text screen don't use, which takes about 5 seconds at 115200. Each byte's value comes from its address, so neighbouring bytes differ, and so do bytes at the same place in another 16K bank. Each check logs:

- **`CANARY:`** with each newly changed byte (up to 40 listed): what it should be, what it is now, the xor of the two, and the data bits that changed, as in `$9000 expected EA now EB (xor 01: D0)`. When more than 40 bytes changed, a last line counts all of them per bit, such as `in all 1473, bits changed: D0 in 1473`.
- **`back to the pattern:`** for bytes that changed earlier but now read correctly again. Bytes that come and go like this point at a chip that can't hold its data, rather than a single stray write.
- **`STACK PAGE:`** when the number of zero bytes in `$0100–$01FF` jumps by 16 or more, as in a stack wipe.

Between checks it watches the receiver like [`crash --watch`](#a2kit-crash), logging crashes and silences, and it checks memory straight away when the Apple II answers again after a silence. It also logs one line an hour, so a quiet log shows it's still running. `--check` sets the seconds between memory checks (default 300) and `--interval` the seconds between crash checks (default 30).

**Reading the result.** On a II+ (and the original Apple II), the 48K is three rows of eight 4116 chips: one row for each 16K bank (`$0000`, `$4000` and `$8000`), and one chip in each row for each data bit. A IIe has a single row of eight 64K chips, so there the changed bit alone names the chip. So if every change is in one bank and one bit, for example only `D0` in `$8000–$BFFF`, suspect that chip or its socket. Swap it with its neighbour in the same row and run again. If the errors move to the next bit, it's the chip; if they stay, it's the socket. Don't swap chips into the `$0000–$3FFF` row, which holds the receiver. Changes scattered across banks and bits point elsewhere, such as at an address fault or the power supply.

- It keeps the port open until you stop it with Ctrl-C, so nothing else can use the receiver meanwhile.
- The fill overwrites both hi-res pages and anything else you loaded into that region.
- A fault that takes hours to appear needs a run of hours or days. On the tested machine, a failing chip first showed after 8 h 42 min.

### `a2kit ramload`

Starts a new build of the receiver on a running one, over the serial line, so you can try it without copying a disk image to an SD card or rewriting a floppy.

```bash
./a2kit build
./a2kit ramload --port /dev/ttyUSB0
```

The new receiver restarts as if it had just booted: the screen clears and shows its banner. If it can answer read requests, the tool then checks the code in memory against the image and says whether it matches.

This only changes memory. **A reboot or power-off brings back whatever is on the disk**, so copy the new `a2kit-boot.dsk` to the disk when you want to keep it.

- The receiver must be listening, so close anything else using the port first, such as `a2kit crash --watch`.
- It overwrites `$2000–$21FF` and `$6000–$601A`, and it can't start over a crashed machine that has stopped answering.
- `--boot FILE` loads another 512-byte boot image. Use one built for the speed you're running at; `--baud 19200` picks `boot-19200.bin` by default.
- `--disk-slot` names the disk card's slot, if it isn't 6. The boot code uses it to turn off that drive's motor.

### `a2kit lcprobe`

Tests a language card: 16K of extra RAM in slot 0 of a II or II+, such as Apple's Language Card or the Microsoft RAMCard. With one, shows and videos can hold about **9 seconds** of sound instead of 6 (see *Longer sound* below).

```bash
./a2kit lcprobe --port /dev/ttyUSB0 [--no-wait]
```

It uploads a small test program to `$1200`, which writes a pattern and its inverse to all 16K (both 4K banks at `$D000` and the 8K at `$E000–$FFFF`), checks them, and switches back to ROM. The result appears on the Apple II's screen and on your computer:

```
RESULT: 16K GOOD

Language card OK: --language-card is safe to use.
Press a key on the Apple II to go back to the receiver.
```

Press a key on the Apple II afterwards to go back to the receiver. With `--no-wait`, nobody needs to: the test ends its report with `DONE` and goes back to the receiver by itself, for tests left running unattended. The receiver clears the screen as it starts again, so with `--no-wait` the report is only on your computer. The test overwrites `$1200–$14A5`, and everything on the card.

**Longer sound.** Add `--language-card` to `video`, `show plan`, `show send` and `stream`, and sound that doesn't fit below `$C000` carries on in the card, at `$D000–$FEFF` in its bank 2. That's 47 more pages of 256 bytes, about 3 seconds, after the 6.2 s in main RAM. The top page, `$FF00–$FFFF`, is left alone because it holds the 6502's vectors.

```bash
./a2kit show send examples/long_show.toml --port /dev/ttyUSB0 --install --language-card
./a2kit video clip.gif -o out/clip.a2v --audio long.wav --language-card
./a2kit stream out/clip.a2v --port /dev/ttyUSB0 --install --language-card
```

- Without `--language-card`, nothing changes: sound longer than about 6 seconds is refused, as before.
- Only use it after `lcprobe` has reported `16K GOOD`. On a machine without a card, the sound past 6.2 s would play from ROM as noise.
- The receiver always lets uploads for `$D000` and up go to the card's RAM while ROM stays readable. Without a card that changes nothing. The players switch the card's RAM in only around the sound that's in it, and switch ROM back before they return.
- `send --language-card` also accepts `--addr` anywhere in `$D000–$FEFF`.
- **Preloaded video.** `video --flip --preload --language-card` carries the preloaded blocks on into the card after main RAM (or after the sound, if that's already in the card), 12 KB more; see *Preloading the busiest moments*. The player reads the card only while it draws a block that's in it.
- A IIe has the same 16K built in, but a2kit hasn't been tried on one.

**Tested:** `lcprobe` reported `16K GOOD` on a real Microsoft RAMCard. Long sound in a show and in a video has so far only played in MAME's emulated Apple II+ with its Language Card, where recordings of the sound matched the source WAV, including the part played from the card.

### `a2kit disk`

Makes the boot disk image. Ready-made `a2kit-boot.dsk` (115200 baud) and `a2kit-boot-19200.dsk` come with a2kit, so you only need this after rebuilding the receivers (for example after changing the slot in `runtime/config.inc`; `./a2kit build` remakes both images too).

```bash
./a2kit disk                       # writes a2kit-boot.dsk
./a2kit disk --baud 19200          # writes a2kit-boot-19200.dsk
./a2kit disk -o myboot.dsk         # another name; .po works too
```

How it boots: the Disk II boot ROM loads two sectors of track 0, the boot code turns the drive motor off, points output and input back at the screen and keyboard (booting with `PR#6` leaves them on the disk card), moves the receiver to `$0800` and starts it in a loop at `$0980`, which resets and clears the text screen before every start, so you always see one fresh banner.
The second boot sector is written to all of sectors 1–15 of track 0, so the image boots whether a tool treats it as DOS order (`.dsk`, `.do`) or ProDOS order (`.po`).
Only track 0 is used; there is no DOS and no catalog, so DOS can't read the disk as a file disk.

### `a2kit mon`

Prints a binary as lines you can type at the Apple II Monitor.

```bash
./a2kit mon receiver.bin               # starts at $0800
./a2kit mon prog.bin --addr 0x6000     # starts at another address
./a2kit mon receiver.bin > receiver.txt
```

Each line is `ADDR:` and eight hex bytes. The last line is `ADDRG`, which runs the program. Use this once per power-up for `receiver.bin` if you aren't using the boot disk.
The bigger programs (`sequencer.bin`, `video.bin`) are uploaded for you by `--install` and aren't meant to be typed in.

### `a2kit chargen`

Reads the Apple II's **character ROM** (the chip that draws the text, `341-0036` on a II+) off its screen, for the [MAME](https://www.mamedev.org/) emulator. MAME needs the ROMs of the machine it emulates; the others can be read by the 6502 (`a2kit peek`), but the character ROM can't, because only the video circuit sees it. This command gets it without a chip reader, and without downloading anything: it puts every character on the screen, records the screen with a USB video grabber, reads the dots back and checks the result against the real ROM's checksum. A match means the file is byte for byte the chip in your machine.

**You need** a USB composite video grabber on the Apple II's video out, on Linux, with `ffmpeg` and `v4l-utils` (`sudo apt install ffmpeg v4l-utils`). Tested with a MacroSilicon MS210x ("USB Video", the common cheap one, about 2 samples per dot).

```bash
./a2kit chargen capture --port /dev/ttyUSB0      # about a minute; nobody needs to touch the Apple II
./a2kit chargen decode                           # writes ~/a2kit-chargen/341-0036.chr
```

`capture` uploads 13 screens one after another, each held by a small program at `$1200` until the computer says go on, and records each one into `~/a2kit-chargen/` (`--dir` for elsewhere, `--device` if the grabber isn't `/dev/video0`):

- a geometry screen of white lines and bars, to find where each dot lands in the recording;
- 8 calibration screens of random dot patterns;
- 4 screens with all 256 screen codes on them, normal, inverse and flashing (both phases of the flashing ones are kept).

`decode` prints the 64 characters as it read them and says whether the checksum matched:

```
bit 7 set in $40-$7F and $C0-$FF: crc 64f415c6   MATCH
wrote ~/a2kit-chargen/341-0036.chr: it matches the checksum, so it is byte for byte the ROM in your Apple II.
```

Copy the file into your MAME ROM folder as `apple2p/341-0036.chr`. **The ROM is Apple's:** keep it for your own use, and don't share it or commit it anywhere (a2kit's `.gitignore` ignores `*.chr`).

**How it reads the dots.** A II+ sends no colour signal in text mode, and the grabber shows nothing without one, so the characters go on the four text lines of mixed mode, under a hi-res screen. At about 2 samples per dot, a single dot comes through the composite signal partly as colour, and the grabber blends each scanline a little with the ones above and below. So the calibration screens show the same kind of rows, random 7-dot patterns in the same places, in hi-res; from them `decode` learns how each of the 128 possible rows looks, and how much its neighbours show through, then reads each column of character rows together. `decode --check` reports how well the calibration reads itself back (on the tested grabber: every dark row, and 632–635 of 640 lit ones).

- **Grabber settings:** `capture` sets the grabber's brightness to -128 and contrast to 150, which keeps the MS210x's black and white from clipping. For another grabber, pass `--controls` with its own `v4l2-ctl` settings, or `--controls ""` to leave it alone; check with a hi-res picture first that black isn't grey and white isn't flat.
- **If nothing matches:** look at the printed characters. The inverse ones in the leftmost column sometimes read wrongly (the screen's dark edge is next to them); the four copies of each glyph outvote that. If the characters themselves look wrong, capture again; if they look right but nothing matches, your chip may hold something the screen can't show.
- **Another character ROM:** `decode` looks for the checksum of Apple's 341-0036 (`64f415c6`, the one MAME uses). For a different chip, such as a non-US character set, pass its checksum as 8 hex digits with `--want-crc`.
- **Without a grabber:** photos of the screen don't work well enough; a CRT's glow makes each dot swell into its neighbours. Use a chip reader instead (a TL866II+ or T48, which may need an adapter for this mask ROM's chip-select pins).

**Tested:** on a 1979 Apple II+ with an MS210x grabber; the result matched MAME's checksum `64f415c6`. The tests run the whole capture-and-decode path on a simulated grabber with made-up characters.

### `a2kit build`

Assembles the 6502 programs (`receiver.bin` and `receiver-19200.bin`, `sequencer.bin`, `mbplay.bin`, `video.bin`) and both boot disks from the sources in `runtime/`. Needs cc65 and make. Built copies are already included, so you only need this if you change the sources or the slot in `runtime/config.inc`.

### `a2kit test`

Runs the whole test suite: converters, protocol, the receiver, the sequencer, the Mockingboard player, video playback with fault injection, the command line and the examples and Quick Start. Needs cc65 and `py65`. Takes about 15 minutes on a 2011 desktop computer, most of it the video and examples tests.

For a quick check after each change, `make smoke` runs the audio converter's tests and the command-line tests in under 30 seconds. `make lint` checks the Python for likely bugs with `ruff` (from `requirements-dev.txt`; its settings are in `pyproject.toml`), and the `a2kit` shell script with `shellcheck` if it's installed.

### `a2kit doctor`

Checks that cc65, the Python packages and the built `.bin` files are present, and tells you what to install. Run it first whenever something looks off. Its first line is a2kit's version, which `./a2kit --version` also prints; [CHANGELOG.md](../CHANGELOG.md) lists what changed in each.

---

## 10. Troubleshooting

| Symptom | Likely causes and fixes |
|---|---|
| `980G` shows `0802-` and registers instead of the banner | You pressed Ctrl-Reset: the Applesoft cold start zeroed the receiver's first three bytes. Type `800:78 A9 00`, `48:04`, then `980G` ([After Ctrl-Reset](#after-ctrl-reset)), or reboot the disk. |
| `no ACK after 5 tries` right at the start | Run [`./a2kit ping`](#a2kit-ping) first: it tells "no reply", damaged packets and a speed mismatch apart. Causes: the receiver isn't running (the banner must be on screen: boot the disk, or type `0800G`; `980G` restarts a booted one). Wrong port name. The cable needs a null-modem adapter, or the card's jumper block is in the other position (the lines are swapped). The card isn't in the slot set in `runtime/config.inc` (2 unless you changed it). A typo in the typed-in receiver (compare the range `mon` printed, `0800.0969`, with the printed lines). Speeds that don't match: `--baud` must match the disk; commands that reach the receiver say which to use. |
| Receiver banner never appears | Typed in: `0800G` didn't run; recheck the typed lines. A BASIC program or disk system overwrote `$0800`; reboot and start again. |
| Boot disk: the drive spins or the screen fills with junk | The image wasn't written as a 140 KB 5.25-inch disk (check the tool's format setting), the controller is a 13-sector one, or the disk isn't in drive 1. Try the image in an emulator first. |
| Uploads work but with many retries | `./a2kit ping` shows NAKs. Noisy or long cable. Try `--chunk 64`. Use the 19200 disk first. To go lower still: in `runtime/config.inc` set `BAUD = 9600`, run `./a2kit build`, boot the new `a2kit-boot.dsk`, and pass `--baud 9600` (or set `A2KIT_BAUD=9600`). |
| `show send` hangs or the machine misbehaves | Forgot `--install` after a power-up. Or something else is using memory at `$0B00–$1000` or `$6000–$BFFF`. |
| `sequencer.bin not found` | Run `./a2kit build` (needs cc65). |
| Sound is too high-pitched and pauses are too short | The machine runs faster than 1.02 MHz (an accelerator card, a IIgs in Fast mode, a IIc Plus at full speed). Set it to normal speed. |
| Nothing ever arrives, even with the receiver running | The adapter is a USB-TTL board rather than RS-232, or (on a IIgs) you're using the built-in serial port, which a2kit can't drive. See [Hardware](INSTALL.md#hardware). |
| Picture shows with coloured fringes or stripes | An artefact of Apple II hi-res on colour displays. Use a monochrome or green monitor, or the monitor's colour-off setting. |
| Picture too dark or too bright | Try `--invert`, `--dither threshold`, or adjust the source image's contrast. Check `--preview`. |
| Video starts messy | Normal: the first frames paint a full screen over several seconds. Use a darker, simpler start. |
| Video smears or lags | The clip is busier than the cable allows. Lower `--fps`, slow the movement, shrink the moving part, or use a plain background. Make sure `unsent screen bytes after last frame` is 0. |
| `warning: frames run up to X s behind` | Lower `--fps` or `--budget` and re-encode. |
| `refusing to send: … would overwrite …` | The destination overlaps protected memory (see [`send`](#7-a2kit-send)). Pick another `--addr`. |
| `a2kit COMMAND: error: …` | A one-line description of what went wrong (a missing file, a bad `show.toml`, the port not opening). Set `A2KIT_DEBUG=1` to see the full Python traceback. |
| Small specks left on screen after a glitch | Re-encode with `--scrub 8` (or 16). |
| Sound is chopped | That's how sound works alongside video. Use a show (picture + sound) if you want a continuous sound. |
| `picture doesn't fit below $C000` | Pictures after the second, and the sound, are kept from `$6000` to `$BFFF`. Use fewer pictures, simpler ones (they pack smaller) or less sound, or split into two shows. |
| `audio doesn't fit below $C000` / `only 96 (6 s) fit` | Shorten or trim the sound (`--max-seconds`). |
| `this clip has audio … use --install` | Add `--install` to the `stream` command. |
| `ffmpeg isn't on PATH` | Install ffmpeg, or convert to a GIF or folder of frames. |
| `ModuleNotFoundError` | Activate your virtual environment and run `python3 -m pip install -r requirements.txt`. Python 3.11+ is required. See the [Installation Guide](INSTALL.md#6-problems-with-the-install). |

If the cause isn't clear, narrow it down in order: `./a2kit doctor` (your computer's setup), then `./a2kit ping` (the cable and the receiver; its verdict says which kind of fault), then `./a2kit test` (confirms your copy of a2kit works), then send a single small picture with `--chunk 32`, then try a lower baud rate.

---

## 11. Reference

### 11.1 File formats

**Block header** (`.a2b`, 8 bytes, little-endian)

| Offset | Size | Field |
|---|---|---|
| 0 | 2 | Magic `A2` |
| 2 | 1 | Format version (currently 1; the programs refuse a mismatch) |
| 3 | 1 | Block type: 1 hi-res image, 2 double hi-res image (reserved), 3 video, 4 audio, 5 effect (reserved), 6 Mockingboard audio (laid out like 4, each sample an AY volume level) |
| 4 | 2 | Payload length |
| 6 | 2 | Cycle budget per frame (audio blocks: 128, the speaker player's cycles per sample) |

**Video stream** (`.a2v`): an 8-byte header whose length field holds the *frame count*, one byte of fps, then for each frame a 2-byte length and the frame bytes. Optionally `AU`, a 2-byte length and the sound, then optionally `PL`, a 2-byte address, a 2-byte length and the preloaded fast blocks (`video --preload`), laid out like the sound: past `$BFFF` they carry on at `$D000`, in a language card. `stream` uploads both before starting. Then optionally `MU`, the Mockingboard's slot (1 byte), a 4-byte length and the music (`video --music`): for each moment, its time in microseconds from the start (4 bytes), a length (1 byte) and one music command (below). `stream` sends these between the frames' commands at their times.

**Frame commands** (what the Apple II player understands). Every data byte is below `$80` and every control byte is `$80` or above, which is how the player notices damage. A screen byte's top bit, its palette bit in colour, is therefore not sent with it: `$FC` and `$FD` set it for the literal bytes that follow, and each frame starts with it off.

| Byte | Meaning |
|---|---|
| `$FE` | Start of a frame drawn on page 1 (also the resynchronisation mark) |
| `$FB` | Start of a frame drawn on page 2 (also a resynchronisation mark) |
| `$01–$7E n` | Literal run: n data bytes follow, written at the current screen position |
| `$81–$FA` | Skip 1–122 screen bytes |
| `$FC` / `$FD` | Palette bit off / on for the literal bytes that follow (colour only) |
| `$FF lo hi` | Long skip of lo + 128×hi bytes |
| `$7F n c` | Play n sound pages (c = n xor `$55` as a check) |
| `$7F n c` + 2n bytes | With c = n xor `$2A`: a fast block of 2n bytes, the last one `$A5`. Right after a frame mark that changes page it can copy and draw; elsewhere in a frame it only copies |
| `$7F l c h` | With c = l xor `$3C`: draw the fast block preloaded at `$6000` + 4×(l + 128×h), in main RAM up to `$BFFF` or in a language card's `$D000–$FEFF` (read only while it's drawn; its bytes must be there too) |
| `$7F n c l h` + 2n bytes + x | With c = n xor `$66`: store the 2n bytes at `$6000` + 4×(l + 128×h) without drawing (`video --refill`), all of them in main RAM up to `$BFFF` or all in a language card's `$D000–$FEFF` (written with ROM still read). x is the xor of the bytes and `$A5`; a wrong one discards until the next mark. Anything else is refused |
| `$7F s c` | With c = s xor `$1E`: set up the Mockingboard in slot s (1–7) and silence it. Needs the music player at `$1B00` (`stream --install` uploads it for a clip with music); without it, or with slot 0, the command is refused |
| `$7F n c` + 2n bytes | With c = n xor `$4B`: n Mockingboard register writes (1–126), each two bytes, r = register×2 + (value and 1) and v = value÷2, written to both AY chips. Before a set-up command the player passes over them, so a set-up lost on the line costs the music but not the picture |
| `$80 $80` | End of video |

**Fast blocks** are drawn from memory, about six times faster than the line brings bytes, and so have a format of their own. A block has one or two *parts*, each a run of screen bytes followed by its *control part*: a 2-byte address, then entries of two bytes, *s* and *j*. The address is where the part's screen bytes start, or, if it's `$2000–$3FFF` (screen memory, never where a block's bytes are kept), says the part is a *copy*: it has no screen bytes and copies from the page on screen to the same place on the page being drawn, starting at offset address − `$2000`. Each entry moves on *s* bytes, then *j* says what to do: *j* = 250 − 5*n* (*n* = 1–49) writes the next *n* bytes, 250 only moves on, 253 ends the part (a draw part leaves the frame's position there), and 0 goes on to the next page of screen bytes after a page's last one. Every entry is checked to stay on the frame's page. A block received over the line ends with three bytes: where its copy part's and its draw part's control parts start, and `$A5`. A copy only covers bytes the page on screen already has right, so a copied stretch is always right, whatever order the parts run in. The computer stays quiet while a block is drawn, for a time it works out to the cycle from the block (`fast_cycles` and `block_cycles` in `tools/a2hdr.py`, checked against the player in the tests).

A frame mark that changes page first shows the page the frame before it was drawn on; a mark for the same page leaves the screen as it is. A stream that only uses `$FE` therefore draws on the page being shown, as older players did. A `video --flip` stream always draws on the hidden page: it changes page once a page is complete, and repeats a page's mark while it's still finishing it. When a mark changes page, the player first waits for the vertical blank, which takes up to 17 ms. Meanwhile it stores the fast block that follows the mark, which is long enough (19 ms of the line) to outlast the wait; it then switches, checks that the block ends in `$A5` (if not, a byte was lost or gained, and it discards until the next mark), and draws it. Something always follows a block (`$00`, ignored, if nothing else), so a block that lost a byte never swallows the next frame's mark. If a page change comes without a block, the player waits first and the host sends nothing for 20 ms. To find the blank it keeps `$9B` in the screen holes of both pages (`$xx78–$xx7F` and `$xxF8–$xxFF`, never shown), which the video circuit reads only during the top third of the screen and the blank. It waits until about six lines go by without seeing `$9B` on the floating bus, then flips at the next one. No shown byte of a stream is `$9B`: the encoder changes one dot of any that would be. A run or skip that would go past the end of the frame's page is refused.

### 11.2 Memory map

| Address | Used for |
|---|---|
| `$0000–$00FF` | Zero page: a2kit uses `$06–$0F`, `$17–$1F`, `$CE` and `$EB–$EF`, the video player `$B8–$B9` and `$D8–$D9` (put back as they were when it returns), and `narrate` `$06–$14`; the Monitor uses much of the rest |
| `$0100–$01FF` | 6502 stack |
| `$0200–$02FF` | Monitor input buffer (only while you type at the `*` prompt) |
| `$0300–$039A` | The unpacker for packed pictures (155 bytes), while one is unpacked and during a show with more than two pictures; the rest of page 3, to `$03CF`, is free |
| `$03D0–$03FF` | Vectors: the receiver points BRK (`$03F0–$03F1`) at its crash handler; the reset vector is at `$03F2–$03F4`. Leave the rest alone |
| `$0400–$07FF` | Text page 1 (`ping` writes the bottom line, `$07D0–$07F7`, and which receiver it found on the line above, `$0750–$0777`) |
| `$0800–$0967` | Receiver (360 bytes, at either speed; the boot disk has room for 380) |
| `$0980–$09B2` | Boot disk only: the restart loop (`$0980`) and the boot code |
| `$0A00–$0AFF` | Receiver's packet staging buffer |
| `$0B00–$0BFF` | Show scene table |
| `$0C00–$0CBA` | Sequencer |
| `$0D00–$0D7E` | Speaker routine used by the sequencer |
| `$0E00–$0F72` | Video player |
| `$1000–$107E` | Speaker routine used by the video player |
| `$1080–$11DE` | Video player, continued: sound bursts, page changes and the fast block's wait |
| `$1200–$12C9` | Video player: the start of fast block drawing and the vertical-blank wait |
| `$1300–$13FF` | Video player: the fast block after a page change |
| `$1400–$15F7` | Video player: fast blocks, continued (copies, preloaded blocks, the language card, stores) |
| `$1600–$18F3` | Video player: fast block drawing, its tables and its code (each on a page of its own, so the timing never changes) |
| `$1900–$1AB4` | Mockingboard player, uploaded with a show that plays sound on a Mockingboard |
| `$1B00–$1BAF` | Mockingboard music player for videos, uploaded by `stream --install` with a clip that has music |
| `$0C00–$1059`, `$1E00–$1FFF` | `narrate`'s player, uploaded each time over the sequencer and video player (`$0C04–$0C08`: its late-sample count, status and sample period), and the tables it makes; its ring buffer is `$8000–$BFFF` |
| `$0C00–$BFFF` | `say`: its player, and from `$0D00` the sounds, as many as there are (over everything else a2kit keeps there) |
| `$1C00–$1FFF` | **Free** (1K, but `narrate` puts its tables at `$1E00–$1FFF`; `lcprobe` uses `$1200–$14A5` and `chargen capture` `$1200–$1230`, over the video player, which `--install` uploads again) |
| `$2000–$3FFF` | Hi-res page 1 (the video player puts `$9B` in its screen holes) |
| `$4000–$5FFF` | Hi-res page 2 (second show image; video with `--flip`, and the video player clears it, with `$9B` in the screen holes, when it starts; `ping` scratch space) |
| `$6000–$BFFF` | Sound data (96 pages of 256 bytes, about 6.2 s), and a show's third and later pictures, packed. Before the sound is sent, packed pictures go here to be unpacked. A video's preloaded fast blocks (`--preload`) go after its sound |
| `$C000–$CFFF` | I/O and slot ROMs |
| `$D000–$FFFF` | Applesoft and Monitor ROM. With a language card and `--language-card`, sound and a video's preloaded blocks also go to the card's RAM at `$D000–$FEFF` (bank 2; 47 pages, about 3.0 s of sound) |

Text page 2 (`$0800–$0BFF`) is the same memory as the receiver, buffer and scene table, so a2kit never displays it.

**Language card (64K machines).** On a II+ with a 16K language card in slot 0 (Apple's Language Card, the Microsoft RAMCard, a Saturn card and so on), or on a IIe, 16K of RAM can be switched in over `$D000–$FFFF`: 8K at `$E000–$FFFF`, plus two 4K banks that share `$D000–$DFFF`. There's no DOS on the boot disk, so the whole card is free for a2kit. The receiver sets the card to *read ROM, write RAM in bank 2* every time it starts, so uploads to `$D000–$FEFF` land in the card while the Monitor stays usable; without a card those switches do nothing. With `--language-card`, sound carries on there past `$BFFF` ([`lcprobe`](#a2kit-lcprobe)). The players switch the card's RAM in for reading only around the sound that's in it, and switch ROM back before returning, because while the card is read, the Monitor and Applesoft ROM routines can't be called. Bank 1 at `$D000` and the top page `$FF00–$FFFF`, which holds the 6502's vectors, are left unused.

The boot disk changes nothing else: the Monitor's I/O hooks are reset to the screen and keyboard, and the rest of memory is untouched. The sequencer and the video player switch interrupts off while they run (their sound is cycle-timed) and restore the previous setting when they return.

### 11.3 Upload protocol (`send`, `show send`, `--install`)

Packet from computer: `$A5 seq len addr_lo addr_hi data… checksum`. The checksum is the XOR of every byte before it, the `$A5` included. The Apple II answers `$06` (ACK) or `$15` (NAK). A packet with `len` 0 ends the session; its address is what to run (0 means show hi-res page 1).
The receiver holds each packet in a buffer and only copies it into memory after the checksum passes, so a corrupted address can't overwrite anything.

A read request is `$A6 count 0 addr_lo addr_hi checksum`, with the checksum over the five bytes before it, the `$A6` included, and a `count` of 0 meaning 256. Because the checksum covers the first byte, a damaged one can't turn a read into an end packet (which would run the code at the read's address) or the other way round. Receivers from before 4 December 2026 left that byte out, and refuse every packet from a newer a2kit; it says so when it meets one. The Apple II answers `$06`, the bytes, then their XOR, or `$15` if the checksum is bad.

If a program hits `BRK`, the Monitor saves the registers (PC at `$3A–$3B`; A, X, Y, P and S at `$45–$49`) and the receiver's handler sends `$C3`, sets `$CE` to `$C3`, prints the registers and goes on listening. A key then drops to the Monitor. Starting the receiver again clears `$CE`. The receiver also points the IRQ vector (`$03FE–$03FF`) at the Monitor's own `BRK` path (`$FA4C`), so a stray interrupt is reported the same way. Its saved PC is then the interrupted address itself, not 2 past a `BRK`; zeros around the reported address suggest a real `BRK` into empty memory.

### 11.4 Limits at a glance

| Thing | Limit |
|---|---|
| Apple II | 48K II, II+ or IIe at 1.02 MHz with a Super Serial Card in slot 2 ([details](INSTALL.md#hardware)) |
| Screen | 280×192, black and white or six colours (140 across), two pages |
| Sound in a show or video | about 6 seconds in total; about 9 with a language card and `--language-card` |
| Sound quality | 4 bits at about 7972 Hz (one-bit speaker) |
| Music in a video | Mockingboard, any length (cut where the video ends); YM or VGM tunes for one AY-3-8910 |
| Narration (`narrate`) | any length, streamed at 115200: two 4-bit levels a sample at 4,906 Hz with a black-and-white picture (5,428 without), on a Mockingboard |
| Images in a show | 2 on the hi-res pages, plus as many more as fit packed with the sound in `$6000–$BFFF` |
| Video frame size | about 300 bytes at 6 fps and 19200 baud, about 1,800 at 115200 (budget = baud ÷ 10 ÷ fps × 0.95) |
| Serial speed | 115200 baud, or 19200 with the 19200 receiver ([2.4](#24-line-speed-115200-or-19200-baud)) |
| Tested on | a 1979 Apple II+, Super Serial Card II, Floppy Emu, Linux on a built-in serial port ([details](INSTALL.md#tested-setup)); and the simulator test suite |

### 11.5 Regenerating the starter assets

```bash
python3 examples/make_examples.py
```

Rebuilds every file in `examples/`. Change the parameters in the script to make your own variations.
