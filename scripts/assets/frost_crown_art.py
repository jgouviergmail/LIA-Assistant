"""Author the frost crown's vector artwork: HALF its circumference, as one strip.

The crown is worn AROUND the head (ADR-294, follow-up of 2026-12-08): the strip
runs from the middle of the forehead (u = 0, the left edge) to the middle of the
back of the head (u = 1, the right edge); the other half is its mirror. An ice
band crosses the whole strip and is symmetric under the mirror at both ends, so
the two halves meet without a seam. The crystals are composed for a front view:
the middle of the forehead stays free (as on the authored laurel, for a tuft, a
leaf or a bow), a tall fan stands before each temple, a few small shards sit
where the ring turns at the sides (seen edge-on, they must stay small), a fan
rises behind the head and half a fan at its very back, which the mirror
completes. Every group is centred on one of the twelve facets the native and CSS
garments cut a half into (`volume/crown-wrap.ts`), so no tall shard is folded.

The palette is sampled from the authored laurel (`avatars/context/v1/freezing.webp`).
The units are the texture's own (1024 x 256); `package_crown_art.mjs` publishes a
512 x 128 raster of it (both powers of two: the native texture is mipmapped).

Usage:
    python scripts/assets/frost_crown_art.py frost-crown.svg
    node scripts/assets/rasterize_svg.mjs frost-crown.svg frost-crown.png 512 128
    node scripts/assets/package_crown_art.mjs inputs.json apps/web/public/avatars/crown/v1
"""

from __future__ import annotations

import sys
from collections.abc import Sequence

WIDTH, HEIGHT = 1024, 256
BAND_TOP, BAND_BOTTOM = 220, 246
BAND_MID = (BAND_TOP + BAND_BOTTOM) / 2
FACETS_PER_HALF = 12

# A shard: (lean in degrees, base offset from the group's centre, height, half-width).
Shard = tuple[float, float, float, float]
FAN_FRONT: Sequence[Shard] = (
    (52, 64, 50, 9),
    (35, 47, 92, 12.5),
    (17, 26, 142, 16.5),
    (0, 0, 198, 21),
)
CLUSTER_SIDE: Sequence[Shard] = ((26, 18, 46, 9), (0, 0, 70, 11))
FAN_BACK: Sequence[Shard] = ((34, 42, 84, 12), (16, 22, 136, 15.5), (0, 0, 188, 19.5))
FAN_BACK_CENTRE: Sequence[Shard] = ((32, 40, 80, 11.5), (15, 21, 130, 15), (0, 0, 196, 19.5))


def facet_centre(index: int) -> float:
    """The x of the middle of facet ``index`` of the half, in texture units."""
    return (index + 0.5) * WIDTH / FACETS_PER_HALF


# Front fan before the temple, small shards at the turn, a fan behind, half a fan
# at the very back (centred on the mirror line, completed by the other half).
GROUPS: Sequence[tuple[float, Sequence[Shard]]] = (
    (facet_centre(2), FAN_FRONT),
    (facet_centre(5), CLUSTER_SIDE),
    (facet_centre(9), FAN_BACK),
    (WIDTH, FAN_BACK_CENTRE),
)

FACE_FILLS = {
    "lf": ("#eafcff", "#b4e5f2"),
    "cf": ("#c6f0fa", "#7fc6dd"),
    "rf": ("#7cc5df", "#3f8fae"),
    "lt": ("#f8feff", "#e2f9fe"),
    "ct": ("#d4f5fc", "#b2e9f6"),
    "rt": ("#98d5ea", "#6fbbd6"),
}
# The outline survives the native canvas, drawn at a fraction of the screen's
# resolution on a large, dense screen (`VOLUME_BUFFER_MAX`).
OUTLINE = "#2e7a96"


def _fmt(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _points(points: Sequence[tuple[float, float]]) -> str:
    return " ".join(f"{_fmt(x)},{_fmt(y)}" for x, y in points)


def _shard(cx: float, lean: float, height: float, half: float, mirrored: bool) -> str:
    """One hexagonal prism with a pointed tip, standing on the band's middle line.

    Args:
        cx: The base's x, in texture units.
        lean: The lean in degrees (clockwise positive).
        height: Base to apex.
        half: Half the prism's width.
        mirrored: Whether the asymmetries (apex, face heights) are mirrored.

    Returns:
        The SVG group.
    """
    symmetric = lean == 0
    side = -1 if mirrored else 1
    apex = (0.0 if symmetric else 0.06 * half * side, -height)
    outer_l, outer_r, inner_l, inner_r = -half, half, -0.38 * half, 0.38 * half
    if symmetric:
        top_l = top_r = -0.66 * height
        top_il = top_ir = -0.73 * height
    else:
        top_l, top_il, top_ir, top_r = (
            -0.68 * height,
            -0.74 * height,
            -0.72 * height,
            -0.64 * height,
        )
        if mirrored:
            top_l, top_r, top_il, top_ir = top_r, top_l, top_ir, top_il
    faces = (
        ("lf", ((outer_l, 0), (inner_l, 0), (inner_l, top_il), (outer_l, top_l))),
        ("cf", ((inner_l, 0), (inner_r, 0), (inner_r, top_ir), (inner_l, top_il))),
        ("rf", ((inner_r, 0), (outer_r, 0), (outer_r, top_r), (inner_r, top_ir))),
        ("lt", ((outer_l, top_l), (inner_l, top_il), apex)),
        ("ct", ((inner_l, top_il), (inner_r, top_ir), apex)),
        ("rt", ((inner_r, top_ir), (outer_r, top_r), apex)),
    )
    silhouette = ((outer_l, 0), (outer_l, top_l), apex, (outer_r, top_r), (outer_r, 0))
    parts = [
        f'<polygon points="{_points(silhouette)}" fill="#1a283f" opacity="0.15" '
        'transform="translate(2 3.4)" filter="url(#soft)"/>'
    ]
    parts += [f'<polygon points="{_points(poly)}" fill="url(#{name})"/>' for name, poly in faces]
    # Light down the left edge of the middle face and the outer left edge, a
    # refraction streak on the middle face's right half, a glint at the tip.
    streak = (
        (0.06 * half, -0.1 * height),
        (0.3 * half, -0.14 * height),
        (0.3 * half, -0.62 * height),
        (0.12 * half, -0.66 * height),
    )
    parts.append(f'<polygon points="{_points(streak)}" fill="#3f8ba6" opacity="0.15"/>')
    parts.append(
        f'<line x1="{_fmt(inner_l)}" y1="{_fmt(-0.05 * height)}" x2="{_fmt(inner_l)}" y2="{_fmt(top_il)}" '
        f'stroke="#ffffff" stroke-opacity="0.85" stroke-width="{_fmt(max(1.2, half * 0.075))}"/>'
    )
    parts.append(
        f'<line x1="{_fmt(outer_l + 0.8)}" y1="{_fmt(-0.06 * height)}" x2="{_fmt(outer_l + 0.8)}" y2="{_fmt(top_l)}" '
        f'stroke="#ffffff" stroke-opacity="0.5" stroke-width="{_fmt(max(1, half * 0.055))}"/>'
    )
    glint = ((inner_l, top_il), (inner_l + 0.2 * half, top_il - 0.02 * height), apex)
    parts.append(f'<polygon points="{_points(glint)}" fill="#ffffff" opacity="0.6"/>')
    parts.append(
        f'<polygon points="{_points(silhouette)}" fill="none" stroke="{OUTLINE}" stroke-opacity="0.85" '
        f'stroke-width="{_fmt(max(2.6, half * 0.16))}" stroke-linejoin="round"/>'
    )
    return (
        f'<g transform="translate({_fmt(cx)} {_fmt(BAND_MID)}) rotate({_fmt(lean)})">'
        + "".join(parts)
        + "</g>"
    )


def _group(cx: float, shards: Sequence[Shard]) -> list[str]:
    """A symmetric group: each leaning shard and its mirror, the upright one last (in front)."""
    out: list[str] = []
    for lean, offset, height, half in shards:
        if lean == 0:
            out.append(_shard(cx, 0, height, half, False))
            continue
        out.append(_shard(cx - offset, -lean, height, half, True))
        out.append(_shard(cx + offset, lean, height, half, False))
    return out


def _band() -> str:
    """The ice band: uniform across the strip, frost pearls every 64 units (symmetric
    under the mirror at both ends: 32 + 64k mirrors onto itself at 0 and at 1024)."""
    top, bottom = BAND_TOP, BAND_BOTTOM
    parts = [
        f'<rect x="0" y="{top}" width="{WIDTH}" height="{bottom - top}" fill="url(#band)"/>',
        f'<rect x="0" y="{top + 2.5}" width="{WIDTH}" height="2.8" fill="#ffffff" opacity="0.8"/>',
        f'<rect x="0" y="{bottom - 3.6}" width="{WIDTH}" height="3.6" fill="{OUTLINE}" opacity="0.85"/>',
        f'<rect x="0" y="{top}" width="{WIDTH}" height="2.4" fill="{OUTLINE}" opacity="0.7"/>',
    ]
    centre = (top + bottom) / 2 + 1
    for index in range(WIDTH // 64):
        x = 32 + 64 * index
        parts.append(f'<circle cx="{x}" cy="{_fmt(centre)}" r="5.6" fill="url(#pearl)"/>')
        parts.append(
            f'<circle cx="{_fmt(x - 1.7)}" cy="{_fmt(centre - 1.9)}" r="1.8" fill="#ffffff" opacity="0.9"/>'
        )
    return "".join(parts)


def svg() -> str:
    """The complete still drawing, self-contained: no script, link or animation."""
    defs = [
        f'<linearGradient id="{name}" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/></linearGradient>'
        for name, (top, bottom) in FACE_FILLS.items()
    ]
    defs += [
        '<linearGradient id="band" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#bfeefa"/><stop offset="0.35" stop-color="#e2f9fe"/>'
        '<stop offset="0.6" stop-color="#9fdcef"/><stop offset="1" stop-color="#5ea6bf"/></linearGradient>',
        '<radialGradient id="pearl" cx="0.4" cy="0.35" r="0.65">'
        '<stop offset="0" stop-color="#f4fdff"/><stop offset="1" stop-color="#7cc3d8"/></radialGradient>',
        '<filter id="soft" x="-20%" y="-20%" width="140%" height="140%">'
        '<feGaussianBlur stdDeviation="2"/></filter>',
    ]
    shards = [part for cx, members in GROUPS for part in _group(cx, members)]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" '
        f'viewBox="0 0 {WIDTH} {HEIGHT}"><defs>{"".join(defs)}</defs>'
        f'{"".join(shards)}{_band()}</svg>'
    )


def main(argv: Sequence[str]) -> int:
    """Write the drawing to the path given."""
    if len(argv) != 2:
        print("usage: frost_crown_art.py <out.svg>", file=sys.stderr)
        return 2
    with open(argv[1], "w", encoding="utf-8", newline="\n") as handle:
        handle.write(svg())
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
