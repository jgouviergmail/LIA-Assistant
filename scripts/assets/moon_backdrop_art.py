"""Enlarge the night's moon for the sky behind the companion, its outline redrawn crisp.

At night the moon stands BEHIND the whole companion, larger than it (ADR-294,
follow-up of 2026-12-13). The drawing stays the one the owner knows: the context
pack's crescent and its star (`avatars/context/v1/night.webp`, 96 x 96; the
authored original is no longer on hand). Enlarged as it is, its edge would blur
and step, so:

- the colours are enlarged premultiplied by their coverage, so no dark fringe
  creeps in from the transparent pixels around the drawing;
- the outline is redrawn as the half-coverage line of the enlarged coverage,
  smoothed first so the source's pixels never show, then drawn with about one
  output pixel of antialiasing;
- a light unsharp mask gives the craters back the relief the enlargement softens.

The output is 512 x 512: a power of two, crisp up to about 250 CSS pixels on a
two-density screen, the moon's size beside the largest companion.
`package_moon_art.mjs` publishes the reviewed raster as an immutable pack.

Usage:
    apps/api/.venv/Scripts/python scripts/assets/moon_backdrop_art.py \
        apps/web/public/avatars/context/v1/night.webp moon.png
    node scripts/assets/package_moon_art.mjs inputs.json apps/web/public/avatars/moon/v1
"""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageFilter

OUTPUT_SIZE = 512
# The outline's smoothing, in SOURCE pixels: enough to hide the 96 px staircase,
# little enough to keep the horns and the star's points where they are.
OUTLINE_SMOOTHING_SOURCE_PX = 0.35
# Half the width of the outline's antialiasing ramp, in OUTPUT pixels.
OUTLINE_RAMP_HALF_PX = 0.6
# The unsharp mask that gives the craters back their relief.
CRATER_SHARPEN_RADIUS_PX = 1.6
CRATER_SHARPEN_PERCENT = 70

Plane = NDArray[np.float64]


def _enlarge(plane: Plane, size: int) -> Plane:
    """Enlarges one float plane with a Lanczos filter.

    Args:
        plane: The plane, values in [0, 1].
        size: The output side, in pixels.

    Returns:
        The enlarged plane, clipped back to [0, 1].
    """
    picture = Image.fromarray(plane.astype(np.float32), mode="F")
    enlarged = np.asarray(picture.resize((size, size), Image.Resampling.LANCZOS))
    return np.clip(enlarged.astype(np.float64), 0.0, 1.0)


def _gaussian(plane: Plane, sigma: float) -> Plane:
    """Blurs a float plane with a separable Gaussian, transparent beyond its edges.

    Args:
        plane: The plane to blur.
        sigma: The Gaussian's standard deviation, in pixels.

    Returns:
        The blurred plane, of the same shape.
    """
    radius = int(np.ceil(3 * sigma))
    offsets = np.arange(-radius, radius + 1, dtype=np.float64)
    kernel = np.exp(-(offsets**2) / (2 * sigma * sigma))
    kernel /= kernel.sum()
    padded = np.pad(plane, radius, mode="constant")
    rows = np.apply_along_axis(lambda line: np.convolve(line, kernel, mode="valid"), 1, padded)
    return np.apply_along_axis(lambda line: np.convolve(line, kernel, mode="valid"), 0, rows)


def enlarge_with_crisp_outline(source: Image.Image, size: int = OUTPUT_SIZE) -> Image.Image:
    """Enlarges a transparent drawing, redrawing its outline crisp at the new size.

    Args:
        source: The square RGBA drawing.
        size: The output side, in pixels.

    Returns:
        The enlarged RGBA drawing.

    Raises:
        ValueError: If the drawing is not square or has no transparent pixel.
    """
    if source.width != source.height:
        raise ValueError("The moon's drawing must be square")
    pixels = np.asarray(source.convert("RGBA")).astype(np.float64) / 255.0
    coverage = pixels[..., 3]
    if not (coverage < 1.0).any():
        raise ValueError("The moon's drawing must be transparent around it")
    factor = size / source.width
    enlarged_coverage = _enlarge(coverage, size)
    colours = [
        np.clip(
            _enlarge(pixels[..., channel] * coverage, size) / np.maximum(enlarged_coverage, 1e-4),
            0.0,
            1.0,
        )
        for channel in range(3)
    ]
    smoothed = _gaussian(enlarged_coverage, OUTLINE_SMOOTHING_SOURCE_PX * factor)
    half = OUTLINE_RAMP_HALF_PX / factor
    ramp = np.clip((smoothed - (0.5 - half)) / (2 * half), 0.0, 1.0)
    outline = ramp * ramp * (3 - 2 * ramp)
    rgba = np.dstack([*colours, outline])
    drawing = Image.fromarray((rgba * 255 + 0.5).astype(np.uint8), "RGBA")
    relief = drawing.convert("RGB").filter(
        ImageFilter.UnsharpMask(
            radius=CRATER_SHARPEN_RADIUS_PX, percent=CRATER_SHARPEN_PERCENT, threshold=0
        )
    )
    return Image.merge("RGBA", (*relief.split(), drawing.getchannel("A")))


def main(argv: Sequence[str]) -> int:
    """Writes the enlarged moon from the context pack's drawing.

    Args:
        argv: The source drawing and the output PNG path.

    Returns:
        The process exit status.
    """
    if len(argv) != 2:
        sys.stderr.write("usage: moon_backdrop_art.py <night.webp> <moon.png>\n")
        return 2
    source, output = (Path(argument) for argument in argv)
    with Image.open(source) as drawing:
        enlarge_with_crisp_outline(drawing).save(output, format="PNG", optimize=True)
    sys.stdout.write(f"{output}: {OUTPUT_SIZE} x {OUTPUT_SIZE}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
