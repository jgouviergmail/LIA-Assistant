"""Bake the picture shown as the device starts into the pixels its panels read.

Reads resources/splash.png, a square picture, and writes for each screen the firmware knows
resources/splash_<side>.rgb565: <side> x <side> pixels, row by row, two bytes each, RGB565 with
the high byte first (the order the panels read: display_out/layer_splash.h copies them as they
are). The device shows the largest its screen holds whole, cut round on a round screen.

What a colour loses when it becomes RGB565 is spread over the pixels to come (Floyd-Steinberg):
a slow gradient, a dark background's above all, would otherwise show as bands on an AMOLED
panel. resources/splash.baked records a hash of the picture they were baked from: a host test
compares it with the picture as it is now (test_layer_splash.c). Run it through
tools/splash/bake.ps1, after any change to the picture.

Usage: bake_splash.py <companion folder>
"""

import pathlib
import sys

from PIL import Image

# The screens' sides: the 1.75C's round panel and the 1.8's width (components/board,
# src/board_models.c). A picture is square: on the 1.8 it leaves a black band above and under.
SIDES = (466, 368)
# Bits of red, green and blue in a pixel.
BITS = (5, 6, 5)


def fnv1a64(data: bytes) -> int:
    """FNV-1a, 64 bits: the same function the host test runs over the picture."""
    value = 0xCBF29CE484222325
    for byte in data:
        value ^= byte
        value = (value * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return value


def as_shown(level: int, bits: int) -> int:
    """The eight-bit value a panel shows for a level of `bits` bits (its bits, repeated)."""
    return (level << (8 - bits)) | (level >> (2 * bits - 8))


def bake(picture: Image.Image, side: int) -> bytes:
    """The picture at `side` pixels a side, as the panel reads it."""
    small = picture.resize((side, side), Image.Resampling.LANCZOS)
    channels = [band.tobytes() for band in small.split()]  # a byte a pixel, row by row
    levels = []
    for values, bits in zip(channels, BITS):
        top = (1 << bits) - 1
        # The error each pixel still owes: this row's and the next one's, a pixel wider each side.
        owed = [0.0] * (side + 2)
        owed_next = [0.0] * (side + 2)
        out = [0] * (side * side)
        for row in range(side):
            for column in range(side):
                wanted = values[row * side + column] + owed[column + 1]
                level = min(top, max(0, round(wanted * top / 255.0)))
                out[row * side + column] = level
                lost = wanted - as_shown(level, bits)
                owed[column + 2] += lost * 7 / 16
                owed_next[column] += lost * 3 / 16
                owed_next[column + 1] += lost * 5 / 16
                owed_next[column + 2] += lost * 1 / 16
            owed, owed_next = owed_next, [0.0] * (side + 2)
        levels.append(out)
    pixels = bytearray(2 * side * side)
    for index, (red, green, blue) in enumerate(zip(*levels)):
        pixel = (red << 11) | (green << 5) | blue
        pixels[2 * index] = pixel >> 8
        pixels[2 * index + 1] = pixel & 0xFF
    return bytes(pixels)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    resources = pathlib.Path(sys.argv[1]) / "resources"
    source = resources / "splash.png"
    picture = Image.open(source).convert("RGB")
    if picture.width != picture.height:
        print(f"{source}: {picture.width} x {picture.height}, a square picture is asked")
        return 1
    for side in SIDES:
        baked = resources / f"splash_{side}.rgb565"
        baked.write_bytes(bake(picture, side))
        print(f"{baked.name}: {side} x {side}, {baked.stat().st_size} bytes")
    record = resources / "splash.baked"
    record.write_text(f"{fnv1a64(source.read_bytes()):016x}\n", encoding="ascii", newline="\n")
    print(f"{record.name}: baked from {source.name} as it is")
    return 0


if __name__ == "__main__":
    sys.exit(main())
