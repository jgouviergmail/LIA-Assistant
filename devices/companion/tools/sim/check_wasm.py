"""Refuse an engine the page cannot start: one that imports anything from its host.

The page instantiates the WebAssembly module with no imports at all. A C library function that
needs input, output or the clock (printf and its family, time, malloc on some builds) makes the
module import from the WASI host, and the page then shows "the engine could not start". This
check fails the build instead.

Usage: check_wasm.py <module.wasm>
"""

import sys

IMPORT_SECTION = 2


def read_varuint(data: bytes, pos: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        shift += 7
        if not byte & 0x80:
            return value, pos


def main() -> None:
    data = open(sys.argv[1], "rb").read()
    if data[:4] != b"\0asm":
        sys.exit(f"{sys.argv[1]} is not a WebAssembly module")
    pos = 8
    while pos < len(data):
        section = data[pos]
        size, pos = read_varuint(data, pos + 1)
        if section == IMPORT_SECTION:
            count, _ = read_varuint(data, pos)
            if count > 0:
                sys.exit(f"the engine imports {count} function(s) from its host; the page gives "
                         "it none (a printf, a clock, an allocator?)")
        pos += size
    print("wasm: no import")


if __name__ == "__main__":
    main()
