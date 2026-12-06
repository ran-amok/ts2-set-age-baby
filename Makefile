# set-age-baby.asi — a 32-bit Windows DLL (ASI plugin), cross-built with mingw-w64
# from src/set-age-baby.c. `make` on any Linux box with i686-w64-mingw32-gcc; the
# GitHub Actions workflow in .github/workflows/release.yml runs exactly this,
# and the released .asi is the file that run produced.
#
# THE BUILD IS REPRODUCIBLE: no timestamp goes into the PE header
# (--no-insert-timestamp), no path or date into the code, so the same source
# built by the same toolchain gives the same bytes. To check a release
# yourself, build its tag with the toolchain the workflow uses (Ubuntu 24.04's
# gcc-mingw-w64-i686; the run's log prints the exact package versions) and
# compare sha256 with the release's SHA256SUMS:
#
#     git clone <this repository> && cd <it> && git checkout v1.0.0
#     make && sha256sum out/*.asi
#
# Do not rename the output. GNU ld derives a DLL's default ImageBase from a
# hash of the output FILENAME, so building to a different name shifts the base
# and every relocation with it: a different sha256 for identical code.
#
# The one input besides the source is the build id below, which is compiled
# in and printed on the first line of the plugin's log. It comes from git;
# building from a source archive (no .git), pass it: `make BUILD_ID=v1.0.0`.
NAME    := set-age-baby
CC      := i686-w64-mingw32-gcc
CFLAGS  := -m32 -O2 -Wall -Wextra -std=gnu99 -fno-strict-aliasing
LDFLAGS := -shared -static-libgcc -Wl,--enable-stdcall-fixup -s
LIBS    := -lkernel32

# The tag or commit, +dirty for an uncommitted tree.
BUILD_ID := $(shell git describe --tags --always --dirty 2>/dev/null || echo unknown)

ASI := out/$(NAME).asi

all: $(ASI)

# The id is an input like the source is: out/build-id changes when it does,
# so a new commit or tag rebuilds the plugin instead of leaving the old id in.
out/build-id: FORCE | out
	@echo '$(BUILD_ID)' | cmp -s - $@ || echo '$(BUILD_ID)' > $@

out/%.asi: src/%.c out/build-id | out
	$(CC) $(CFLAGS) -DSETAGEBABY_BUILD='"$(BUILD_ID)"' $(LDFLAGS) -Wl,--no-insert-timestamp \
	    -o $@ $< $(LIBS)

out:
	mkdir -p out

clean:
	rm -rf out

FORCE:

.PHONY: all clean FORCE
