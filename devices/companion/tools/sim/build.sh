#!/bin/sh
# Builds the browser simulator, inside the host image: the engine's C sources compiled to
# WebAssembly and embedded in one self-contained HTML file. Called by build-web.ps1.
#
# clang, not gcc: a second compiler reads the same sources, and it has no option that turns
# a constant written without its `f` into a float, so a missing suffix fails here.
set -eu

src=/src
out=/out
wasm=/tmp/companion-sim.wasm

clang --target=wasm32-wasi --sysroot=/usr/share/wasi-sysroot -mexec-model=reactor \
    -std=c11 -O2 -Wall -Wextra -Werror -Wshadow -Wdouble-promotion -Wfloat-conversion \
    -I"$src/components/eyes_core/include" -I"$src/components/eyes_core/src" -I"$src/config" \
    -I"$src/components/display_out/include" -I"$src/components/texts/include" \
    -I"$src/components/texts/src" -I"$src/components/board/include" \
    "$src/tools/sim/sim_main.c" "$src"/components/eyes_core/src/*.c \
    "$src"/components/display_out/src/*.c "$src"/components/texts/src/*.c \
    "$src/components/board/src/board_models.c" \
    -Wl,--strip-all -o "$wasm"
python3 "$src/tools/sim/check_wasm.py" "$wasm"
# The engine alone too: render-video.mjs films it frame by frame.
cp "$wasm" "$out/companion-sim.wasm"

base64 -w0 "$wasm" > /tmp/companion-sim.b64
awk -v encoded=/tmp/companion-sim.b64 '
    BEGIN { getline wasm < encoded }
    { gsub(/__SIM_WASM_BASE64__/, wasm); print }
' "$src/tools/sim/index.html" > "$out/companion-sim.html"

echo "wasm: $(wc -c < "$wasm") bytes"
echo "page: $(wc -c < "$out/companion-sim.html") bytes -> tools/sim/out/companion-sim.html"
