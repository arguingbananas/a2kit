# The Python to use: the project's virtual environment (.venv) if there is one,
# otherwise python3 from the PATH. Override with make PYTHON=...
PYTHON ?= $(if $(wildcard .venv/bin/python3),.venv/bin/python3,python3)

# Two receivers and boot disks: 115200 baud (the default) and 19200 baud.
# Everything else (sequencer, video player, host tools) works with either.
all: receiver.bin sequencer.bin video.bin boot.bin a2kit-boot.dsk \
     receiver-19200.bin boot-19200.bin a2kit-boot-19200.dsk lcprobe.bin unpack.bin screenhold.bin mbplay.bin mbvideo.bin narrate.bin say.bin

screenhold.bin: runtime/screenhold.s runtime/screenhold.cfg runtime/config.inc
	ca65 -I runtime runtime/screenhold.s -o screenhold.o
	ld65 -C runtime/screenhold.cfg screenhold.o -o screenhold.bin

unpack.bin: runtime/unpack.s runtime/unpack.cfg
	ca65 -I runtime runtime/unpack.s -o unpack.o
	ld65 -C runtime/unpack.cfg unpack.o -o unpack.bin

lcprobe.bin: runtime/lcprobe.s runtime/lcprobe.cfg runtime/config.inc
	ca65 -I runtime runtime/lcprobe.s -o lcprobe.o
	ld65 -C runtime/lcprobe.cfg lcprobe.o -o lcprobe.bin

receiver.bin: runtime/receiver.s runtime/hdr.inc runtime/config.inc runtime/receiver.cfg
	ca65 -I runtime runtime/receiver.s -o receiver.o
	ld65 -C runtime/receiver.cfg receiver.o -o receiver.bin

mbplay.bin: runtime/mbplay.s runtime/mbplay.cfg
	ca65 -I runtime runtime/mbplay.s -o mbplay.o
	ld65 -C runtime/mbplay.cfg mbplay.o -o mbplay.bin

mbvideo.bin: runtime/mbvideo.s runtime/mbvideo.cfg
	ca65 -I runtime runtime/mbvideo.s -o mbvideo.o
	ld65 -C runtime/mbvideo.cfg mbvideo.o -o mbvideo.bin

narrate.bin: runtime/narrate.s runtime/narrate.cfg runtime/config.inc
	ca65 -I runtime runtime/narrate.s -o narrate.o
	ld65 -C runtime/narrate.cfg narrate.o -o narrate.bin -Ln narrate.lbl

say.bin: runtime/say.s runtime/say.cfg
	ca65 -I runtime runtime/say.s -o say.o
	ld65 -C runtime/say.cfg say.o -o say.bin

sequencer.bin: runtime/sequencer.s runtime/sequencer.cfg runtime/speaker.inc
	ca65 -I runtime runtime/sequencer.s -o sequencer.o
	ld65 -C runtime/sequencer.cfg sequencer.o -o sequencer.bin

video.bin: runtime/video.s runtime/video.cfg runtime/speaker.inc runtime/config.inc
	ca65 -I runtime runtime/video.s -o video.o
	ld65 -C runtime/video.cfg video.o -o video.bin -Ln video.lbl

boot.bin: runtime/boot.s runtime/boot.cfg receiver.bin
	ca65 --bin-include-dir . runtime/boot.s -o boot.o
	ld65 -C runtime/boot.cfg boot.o -o boot.bin

a2kit-boot.dsk: boot.bin tools/mkdisk.py
	$(PYTHON) tools/mkdisk.py -o a2kit-boot.dsk

receiver-19200.bin: runtime/receiver.s runtime/hdr.inc runtime/config.inc runtime/receiver.cfg
	ca65 -I runtime -D BAUD=19200 runtime/receiver.s -o receiver-19200.o
	ld65 -C runtime/receiver.cfg receiver-19200.o -o receiver-19200.bin

boot-19200.bin: runtime/boot.s runtime/boot.cfg receiver-19200.bin
	ca65 --bin-include-dir . -D BAUD=19200 runtime/boot.s -o boot-19200.o
	ld65 -C runtime/boot.cfg boot-19200.o -o boot-19200.bin

a2kit-boot-19200.dsk: boot-19200.bin tools/mkdisk.py
	$(PYTHON) tools/mkdisk.py --baud 19200

test: all
	$(PYTHON) tools/test_a2kit.py
	$(PYTHON) tools/test_colour.py
	$(PYTHON) tools/test_pack.py
	$(PYTHON) tools/test_chargen.py
	$(PYTHON) tools/test_receiver.py receiver.bin
	$(PYTHON) tools/test_receiver.py receiver-19200.bin
	$(PYTHON) tools/test_crash.py
	$(PYTHON) tools/test_crash.py receiver-19200.bin
	$(PYTHON) tools/test_ramload.py
	$(PYTHON) tools/test_speed.py
	$(PYTHON) tools/test_sequencer.py
	$(PYTHON) tools/test_mockingboard.py
	$(PYTHON) tools/test_music.py
	$(PYTHON) tools/test_narrate.py
	$(PYTHON) tools/test_speech.py
	$(PYTHON) tools/test_video.py
	$(PYTHON) tools/test_audio.py
	$(PYTHON) tools/test_language_card.py
	$(PYTHON) tools/test_boot.py
	$(PYTHON) tools/test_boot.py 19200
	$(PYTHON) tools/test_ping.py
	$(PYTHON) tools/test_cli.py
	$(PYTHON) tools/test_examples.py

# Correctness checks on the Python (settings in pyproject.toml), and on the a2kit shell
# script with shellcheck when it's installed (it says so when it isn't)
lint:
	$(PYTHON) -m ruff check .
	@if command -v shellcheck >/dev/null; then shellcheck a2kit && echo "shellcheck: a2kit is clean"; \
	else echo "shellcheck not installed, so the shell script wasn't checked (Debian/Ubuntu: sudo apt install shellcheck; macOS: brew install shellcheck)"; fi

# A quick check after every change (under 30 s): audio conversion, and every
# command's options, error messages and an end-to-end ping. `make test` runs it all.
smoke: all
	$(PYTHON) tools/test_audio.py
	$(PYTHON) tools/test_cli.py

clean:
	rm -f *.o receiver.bin sequencer.bin video.bin video.lbl boot.bin a2kit-boot.dsk \
	      receiver-19200.bin boot-19200.bin a2kit-boot-19200.dsk lcprobe.bin unpack.bin screenhold.bin mbplay.bin mbvideo.bin narrate.bin narrate.lbl say.bin
