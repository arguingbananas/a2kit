# a2kit

Converts pictures, animations and sound on a modern computer into formats a 48K Apple II
(II, II+ or IIe with a Super Serial Card) can show and play, and sends them over RS-232.
Inputs: PNG/JPEG/GIF images, WAV sound, GIFs or frame folders (video files via ffmpeg),
and `show.toml` scripts. Outputs: `.a2b` blocks, `.a2v` video streams, bootable `.dsk`
images, and uploads to a running Apple II. Users are Apple II hobbyists on Linux, macOS
or Windows. See README.md, docs/INSTALL.md, docs/QUICKSTART.md, docs/MANUAL.md.

## Environment

- Python 3.11 or newer (last tested on 3.12; 3.10 reached end of life in October 2026 and is no longer supported; 3.11 ends in October 2027,
  and then the minimum moves to 3.12). Dependencies: `requirements.txt`
  (runtime), `requirements-dev.txt` (tests, docs, lint), `constraints.txt` (exact
  tested versions). Use a virtual environment: `.venv/`. `./a2kit` and `make` use it
  by themselves; `.claude/settings.json` activates it for every Claude Code session
  and links it into new worktrees.
- System tools: cc65 (`ca65`, `ld65`) and make to build the 6502 programs and run the
  tests; shellcheck for `make lint`; ffmpeg optional for video files; pandoc and Chrome or Chromium to rebuild PDFs.
- 6502 sources are in `runtime/`; the Python tools are in `tools/`, and `./a2kit` runs
  `tools/a2kit.py`.

## Commands

    python3 -m pip install -r requirements-dev.txt -c constraints.txt   # set up
    ./a2kit build            # rebuild the 6502 programs and boot disks (make all)
    ./a2kit doctor           # check the toolchain and built files
    make smoke               # sanity check after every change, under 30 s
    make lint                # ruff, correctness rules only (pyproject.toml); shellcheck on ./a2kit
    ./a2kit test             # full suite (make test), about 15 minutes (video and examples take most)
    python3 -m pip_audit -r requirements-dev.txt    # dependency vulnerabilities
    python3 docs/make_pdfs.py                       # rebuild the PDFs after changing a guide

There is no formatter (CONTRIBUTING.md says why); don't reformat files wholesale.
`.editorconfig` sets the indentation.

## Files

Required, and kept current: README.md, LICENSE (MIT), SECURITY.md, CONTRIBUTING.md,
CODE_OF_CONDUCT.md, the issue forms and PR template in .github/,
requirements*.txt, constraints.txt, pyproject.toml, Makefile, docs/INSTALL.md,
docs/QUICKSTART.md, docs/MANUAL.md and their PDFs, docs/ROADMAP.md, CHANGELOG.md
(with `VERSION` in `tools/a2hdr.py`; see CONTRIBUTING.md).
Generated but committed: `*.bin`, `*.dsk`, `video.lbl`, `narrate.lbl` (rebuild with `./a2kit build`,
never edit by hand) and `docs/*.pdf` (rebuild with `docs/make_pdfs.py`).
CI: `.github/workflows/test.yml` runs doctor, lint, a binaries-match-source check and the
full suite on Python 3.11, 3.12, 3.13 and 3.14 for every PR and push to main; main accepts a merge only
once the "Python 3.11" and "Python 3.12" checks pass. Optional, not present:
packaging.

## Rules

- Never put secrets, credentials or personal data in code, logs, docs or commits.
- Tests must not need an Apple II, a serial port or the network: use the py65
  simulator, fake ports and pseudo-terminals. Commands that use `--port` talk to real
  hardware; only run them when asked.
- a2kit uses no paid APIs or online services. Don't add example media from outside
  sources; `examples/make_examples.py` generates them, so everything stays MIT.
- The boot image leaves exactly 380 bytes for the receiver (`runtime/boot.s`); new
  receiver code must fit or something else must shrink. Players are uploaded separately.
- Branches, commit messages and PR merging: see CONTRIBUTING.md.

## Definition of done

- `make smoke` and `./a2kit test` pass.
- `make lint` is clean.
- No new high-severity `pip-audit` findings.
- README and the guides updated (and PDFs rebuilt) if behaviour changed.
- A line under *Unreleased* in CHANGELOG.md for anything users would notice.
