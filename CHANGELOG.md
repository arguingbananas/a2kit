# Changelog

What changed in each version of a2kit, newest first. `./a2kit --version` shows
which one you have; the receiver check in every command (`VERSION MATCH` on the
Apple II's screen) shows whether the Apple II is running the receiver from the
same version. How to add an entry: see [CONTRIBUTING.md](CONTRIBUTING.md#versions-and-the-changelog).

## Unreleased

- **The Apple II can talk** (experimental): `./a2kit say "Hello."` speaks English text in a robot voice through the
  speech chip (SSI-263) of some Mockingboards, which an A2Pico with a2picoMb imitates. Several minutes of speech
  fit in memory. It takes some getting used to, and it hasn't been tried on a real SSI-263.
- `narrate` plays sounds shorter than 0.08 s, which ended in a Python error or a wrong message about the
  picture. `audio --even-out` and `even_out` in shows had the same error, below about 0.03 s.
- `narrate`: `--fps 0`, other impossible frame rates and a `--start` after the end of the sound are refused
  with a plain message.

## 2.2.0 (27 December 2026)

- **Clearer speech in `narrate`.** The words can be understood now: each sample is the sum of two
  volume levels, on two channels of the Mockingboard's first chip, instead of one level. That takes
  the Apple II more time, so there are fewer samples a second (4,906 with a picture, 5,428 without)
  and the picture's default is 5 frames a second instead of 6. Frames made for 6 a second need
  `--src-fps 6`, or the picture falls behind the speech. `--period` starts at 185: the old defaults,
  144 and 160, are refused.
- `narrate`: a key pressed just after the start no longer leaves the rest of the stream to the receiver.
- The guides say that the Mockingboard features have only been tested on an A2Pico emulating the
  card, not yet on a real Mockingboard. Ideas that need an A2Pico moved from the roadmap to
  a2picoMb-dataport.

## 2.1.0 (19 December 2026)

- **Narration under a picture.** `a2kit narrate SPEECH.wav --video SRC --port DEV` streams a
  reading of any length, played on a Mockingboard, together with a black-and-white animation
  that the 6502 draws while it plays: the Apple II takes every byte off the serial card,
  plays a sample at each tick of the card's timer and draws each frame's changes between
  samples. 115200 baud only. Without `--port` it reports how the picture fits and writes
  previews (`--preview`, `--video-preview`). New built files: `narrate.bin` (uploaded to
  `$0C00` each time) and `narrate.lbl`.
- **Mockingboard sound.** `audio --mockingboard` converts a sound for a Mockingboard's
  AY-3-8910 chips instead of the speaker: the same 7,972 samples a second, each one a volume
  step of the chips, with no whine at the sample rate and out of the card's own audio
  output. In a show, `mockingboard = SLOT` on an audio scene plays it on the card in that
  slot; `show send` then uploads a small Mockingboard player to `$1900`. `--preview` with
  `--mockingboard` writes what the card will play. New built file: `mbplay.bin`.
- **Mockingboard music under video.** `video --music TUNE --mockingboard SLOT` adds music
  from a YM or VGM chip-music file to a clip, and `stream --install` plays it on the card
  while the picture plays, with no pauses: the computer slips each moment's register
  changes in between the frames' commands as they fall due. Notes are rescaled to the
  Mockingboard's clock. `a2kit music TUNE --preview FILE.wav` renders a tune through a
  model of the chip. New built file: `mbvideo.bin` (uploaded to `$1B00`); the video player
  has two new commands.
- `video` converts only the first `--max-seconds` of a clip that needs ffmpeg, instead of
  writing every frame of the whole file to disk first; the temporary folder is also removed
  if ffmpeg is interrupted.
- `image`, `show` and `video`: a photo's EXIF rotation is applied, so a phone picture taken
  in portrait is no longer converted lying on its side.
- Releases on GitHub are now immutable, from this one: the tag and the boot disks attached to a
  release can't be changed after publishing, and the notes list their SHA-256 checksums.

## 2.0.0 (5 December 2026)

- **New boot disk needed.** The packet checksum now includes the sync byte, so
  a damaged byte can no longer turn a memory read into an end packet that runs
  the code at the read address (or an end packet into a read). Receivers from
  before this change refuse every packet: boot the new `a2kit-boot.dsk` (or
  `a2kit-boot-19200.dsk`); `ramload` can't replace an old receiver. a2kit says so
  when it meets one, instead of failing later. The receiver is 2 bytes smaller.
- `video --src-fps` lower than `--fps` now repeats frames, so the clip plays at
  its real speed: before, it played too fast and the sound drifted.
- `video --refill`: a preloaded block is no longer placed in memory a refill has
  already claimed, where the refill's bytes overwrote it during play.
- `stream`: after a frame that ends drawing a preloaded block, the next frame
  waits for the drawing to finish even when the computer sends late, so its
  bytes aren't lost.
- `send --addr` sends a picture plain instead of packed when it would land on
  the packed copy or the unpacker, which garbled it.
- `video --audio`: a sound burst holds at most 127 pages; `--burst-pages` over
  127, or sound needing longer bursts than the frames allow, is refused instead
  of making a clip whose sound the player drops.
- The show sequencer skips a play of 0 pages instead of playing all of memory.
- `lcprobe --no-wait`: the test program goes back to the receiver by itself
  after its report instead of waiting for a key, for unattended tests. The
  setting now goes out with the program in one upload, and lcprobe refuses a
  `lcprobe.bin` whose layout it doesn't recognise instead of patching a code byte.
- `send --exec` (and shows and videos, which run their players the same way)
  no longer runs the code twice when the Apple II's reply to the end of the
  upload is lost and the code has already returned. a2kit leaves a marker byte
  at the bottom-right of the text screen (`$07F7`) for this.
- `stream` on a `.a2v` file that was cut short says so, instead of failing with
  a Python error.
- Manual: `lcprobe` uses `$1200–$14A5`, not `$1200–$12A5`.
- README and Installation Guide: how to download a2kit (git clone or a release
  ZIP); the quick start writes into `out/`.
- Pillow 13.0 or newer is now required (it was 10.1): older versions have
  known security problems that 13.0 fixes.
- The User Manual PDF's link to the changelog works: it pointed at a file on
  the computer that built the PDF, and now goes to GitHub.
- Python 3.11 or newer is now required: 3.10 reached its end of life in October
  2026. CI tests 3.11, 3.12, 3.13 and 3.14, and `tomli` is no longer
  needed.
  On an older Python, `a2kit` (and `tools/show.py` run on its own) now stops
  at once with one line saying so, instead of a `tomllib` import error. The
  README's quick start creates a virtual environment first, which recent Linux
  Pythons require. `make lint` also runs shellcheck on the `a2kit` script.
- Smoother busy moments in preloaded video: `video --flip --preload` now
  reuses memory that blocks already drawn have finished with, sending blocks for
  later frames into it in the line's spare time while the clip plays (a new
  store op; `video.bin` is rebuilt, and `stream --install` uploads it).
  `hello_apple.gif` at 10 frames a second: 310 of 319 pictures without a
  language card (273 before) and 311 with one (280), the longest hold in the
  cloud wipe 0.1 s instead of 0.8 s (0.6 s with the card). Checked on the
  Apple II+ through a video grabber. It's on by default with `--preload`
  (`--refill`); `--no-refill` turns it off.
- The tests no longer leave their temporary folders behind in the system's temp
  directory. The `video` summary line no longer counts one picture too many.
- Video without tearing: `video --flip` draws each frame on the hidden hi-res
  page and flips to it when it's complete, at the cost of up to twice the bytes
  a frame. `video.bin` is rebuilt (`stream --install` uploads it); older players
  can't play flipped streams. Older streams play as before. Each flip waits for
  the screen's vertical blank, so it never lands mid-screen, and only once the
  page is complete: when a frame doesn't fit, frames are skipped while the page
  catches up, so busy moments play at a lower frame rate instead of showing a
  mix of pictures. The skipping is planned so that every picture still appears
  on time. While the player waits for the vertical blank it now receives the
  start of the next frame (a *fast block*, drawn from memory about four times
  faster than the line), so fewer frames are skipped.
- `video --flip --preload` uploads part of the busiest frames into free memory
  before playing (`stream --install`), so they keep up. `--preload-share`
  chooses how the memory is shared out: `benefit` (the default) gives it to the
  busy stretches it smooths the most per byte, and `first` to the busy frames in
  order. A picture too busy for one frame even from memory is spread over a
  few, with a block from memory in each. "Hello, Apple" shows 273 of its 319
  frames with `benefit` and 269 with `first` (the early wipes smooth, the later
  ones not), against 242 without preload.
- `video --flip --preload --language-card` preloads into a language card's
  `$D000–$FEFF` too, after main RAM: 12 KB more. "Hello, Apple" then shows 280
  frames with `benefit`, and no picture in a wipe stays on screen longer than
  0.6 s (0.8 s without the card). `stream --language-card` uploads them, and
  the player reads the card only while it draws a block that's in it.
  `video.bin` is rebuilt: copies are now marked `$2000–$3FFF`, which can't
  clash with the card's addresses, so streams made since the last change need
  converting again.
- Faster fast blocks, to cut the stutter in busy scenes of flipped video: the
  player draws them about 1.5 times faster than before, and a page that is two
  pictures behind copies the bytes the page on screen already has right,
  instead of receiving them all over the line. `video.bin` is rebuilt (the
  fast block format changed; `stream --install` uploads the new player).
- New example: `examples/hello_apple.gif`, "Hello, Apple", a 32-second black
  and white shadow-play animation (an apple, a walker on a hill at sunset, birds
  that turn into maple leaves) with full-screen wipes, at 10 frames a second.
- Colour video: `video --colour` converts an animation in the six hi-res colours.
  New example: `examples/balloon.gif`, a balloon drifting across the colour
  landscape. `video.bin` is rebuilt (`stream --install` uploads it); older
  players can't show colour streams.
- `a2kit chargen` reads the Apple II's character ROM off its screen with a USB
  video grabber (Linux), for the MAME emulator, and checks it against the real
  ROM's checksum; on the tested II+ it matched exactly. The ROM is never part of
  a2kit. New built file: `screenhold.bin`.
- Shows can have more than two pictures: the third and later are kept packed in
  the space sound uses and unpacked onto the hidden page just before they show
  (it takes 0.1-0.4 s). The starter show now ends on the colour landscape.
  `sequencer.bin` is rebuilt; `show send` uploads the new one by itself.
- Colour pictures: `image --colour` (and `colour = true` in a show's image scene)
  uses the Apple II's six hi-res colours, for a colour monitor or TV, and its
  `--preview` shows the colours as the MAME emulator draws them. New example:
  `examples/colour.png`.
- Colour pictures are cleaner: areas already in one of the six colours no longer
  get stray dots from the dither.
- The colour example is redrawn in the six colours, as Apple II art was, so it
  converts cleanly instead of grainy (and packs to 1,264 bytes instead of 6,076).
- Pictures upload packed when that's quicker: `send` and `show send` pack them,
  and a 155-byte unpacker on the Apple II unpacks them (`--no-pack` turns it off).
  Line art packs best: the starter show uploads in 2.5 s instead of 2.9 s at
  115200 baud, and in 13.9 s instead of 18.5 at 19200. The receiver and boot disk
  are unchanged; `unpack.bin` is a new built file.
- `audio --preview out.wav` writes what the Apple II's speaker will produce, from the
  player's exact timing; `video --preview out.gif` shows the screen as the player
  draws it, frame by frame, at the speed it plays.
- a2kit now runs on Python 3.10 as well as 3.11 and newer: on 3.10 it reads show
  scripts with the `tomli` package, which `requirements.txt` installs there. Tested
  with the full suite on Python 3.10.22.

## 1.0.0 (14 November 2026)

The first numbered release. Everything below works on a 1979 Apple II+ with a
Super Serial Card at 115200 baud, and in the test suite.

**Pictures, sound and video**
- `image`, `audio` and `video` convert pictures, WAV sound and animations (GIFs,
  frame folders, and video files through ffmpeg) for a 48K Apple II.
- `show plan` / `show send` build and play picture-and-sound shows from a
  `show.toml`; `stream` plays a video with sound between frames.
- `--even-out` makes speech much clearer, for audio, shows and video; `--gain`
  for video ([#3](https://github.com/arguingbananas/a2kit/pull/3)).
- About 9 seconds of sound instead of 6 with a 16K language card and
  `--language-card`; `lcprobe` tests the card
  ([#11](https://github.com/arguingbananas/a2kit/pull/11)).

**The link**
- 115200 baud by default, six times faster than the 19200 fallback
  ([#1](https://github.com/arguingbananas/a2kit/pull/1)); a bootable disk for
  each speed; low-latency mode for USB adapters
  ([#6](https://github.com/arguingbananas/a2kit/pull/6)).
- `ping` checks the link, measures it and names the likely fault.
- Every command identifies the receiver first: it says whether the Apple II is
  running this version's receiver (`VERSION MATCH` or `MISMATCH`) and names the
  `--baud` to use if the speeds differ; the banner is just `A2KIT`, centred
  ([#15](https://github.com/arguingbananas/a2kit/pull/15),
  [#16](https://github.com/arguingbananas/a2kit/pull/16),
  [#17](https://github.com/arguingbananas/a2kit/pull/17)).
- `show send` uploads the sequencer by itself when it's missing, so a show after
  a power cycle no longer needs `--install` to be safe
  ([#12](https://github.com/arguingbananas/a2kit/pull/12)).
- A lost final acknowledgement no longer resends into a program that has
  started; it says "most likely started" instead of failing
  ([#20](https://github.com/arguingbananas/a2kit/pull/20)).

**When things go wrong**
- `crash` reports a crash the receiver caught, or watches for one; `peek` reads
  Apple II memory, slot ROMs included; `canary` watches free RAM for changes;
  `ramload` starts a new receiver without the disk
  ([#6](https://github.com/arguingbananas/a2kit/pull/6),
  [#10](https://github.com/arguingbananas/a2kit/pull/10)).
- A stray interrupt is reported like a crash instead of running wild
  ([#15](https://github.com/arguingbananas/a2kit/pull/15)).

**Docs and upkeep**
- Quick Start, Installation Guide and Manual, with PDFs; a full memory map
  ([#2](https://github.com/arguingbananas/a2kit/pull/2)); how to restart after
  Ctrl-Reset ([#13](https://github.com/arguingbananas/a2kit/pull/13)).
- `make smoke`, `make lint`, pinned tested versions, and contributor and
  security guides ([#7](https://github.com/arguingbananas/a2kit/pull/7)).
