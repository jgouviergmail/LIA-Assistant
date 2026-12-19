"""Everything the weather and the emotions bring around a 3D companion, as pure numpy shapes.

A prop is a list of pieces in its own frame: the application places, turns and scales it on the
rig's clock. Three of them are cut to BIP and live in the frame of the bone that carries them:
the frost crown (head), the scarf (body) and the umbrella, which rises out of BIP's blue lid.

What the coordinates mean depends on the material: stitches for wool, (shade, height) for ice,
(progress, across) for a gust, the square itself for a soft card.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import numpy as np

from . import geometry as geo
from .shapes import (
    TAU,
    Array,
    Piece,
    ball,
    bar,
    blob,
    card,
    grid_faces,
    lathe,
    outward,
    piece,
    plate,
    rotation,
    shard,
    sheet,
    tube,
)

STITCH = 0.034  # a chunky knit: it still reads when BIP is 170 pixels tall
Probe = Callable[[Array, Array], tuple[Array, Array]]


def split(source: Piece, material: str, chosen: Callable[[Array], Array]) -> list[Piece]:
    """Give another material to the faces whose mean coordinates are chosen."""
    centres = np.array([source.uv[list(f)].mean(axis=0) for f in source.faces])
    mask = chosen(centres)
    kept = [f for f, m in zip(source.faces, mask, strict=True) if not m]
    moved = [f for f, m in zip(source.faces, mask, strict=True) if m]
    return [
        Piece(source.material, source.verts, kept, source.uv, source.smooth),
        Piece(material, source.verts, moved, source.uv, source.smooth),
    ]


# --------------------------------------------------------------------------- umbrella

UMBRELLA_RADIUS, UMBRELLA_HEIGHT, RIBS = 1.06, 0.43, 8


def umbrella_canopy() -> list[Piece]:
    """Eight panels, taut on their ribs and scalloped between them; the apex is the origin."""
    per_panel, rows = 6, 8
    cols = RIBS * per_panel
    th = np.arange(cols) * TAU / cols
    s = ((np.arange(cols) % per_panel) / per_panel) * 2 - 1
    belly = np.where(np.arange(cols) % per_panel == 0, 0.0, 1 - s**2)
    chord = np.cos(np.pi / RIBS) / np.cos(np.where(belly == 0, np.pi / RIBS, s * np.pi / RIBS))
    reach = np.radians(76)

    def ring(v: float, drop: float) -> Array:
        a = v * reach
        r = (UMBRELLA_RADIUS - drop) * np.sin(a) / np.sin(reach)
        z = -UMBRELLA_HEIGHT * (1 - np.cos(a)) / (1 - np.cos(reach)) - drop
        r = r * (1 - v**1.2 * 0.75 * (1 - chord))
        z = z + belly * (v**4 * 0.075 - v * (1 - v) * 0.05)
        return np.stack([r * np.cos(th), r * np.sin(th), np.full(cols, 0.0) + z], 1)

    share = np.linspace(0.012, 1, rows)
    uv = np.stack([np.tile(np.arange(cols) / cols, rows), np.repeat(share, cols)], 1)
    outer = np.concatenate([ring(float(v), 0.0) for v in share])
    inner = np.concatenate([ring(float(v), 0.022) for v in share])
    inside = np.array([0.0, 0.0, -UMBRELLA_HEIGHT * 1.6])
    skin = piece("cloth", outer, outward(outer, grid_faces(rows, cols), inside), uv)
    pieces = split(skin, "cloth-light", lambda c: c[:, 1] > 0.905)
    faces = outward(inner, grid_faces(rows, cols), inside)
    pieces.append(piece("cloth-lining", inner, [f[::-1] for f in faces], uv))
    edge = np.concatenate([outer[-cols:], inner[-cols:]])
    pieces.append(
        piece(
            "cloth-light",
            edge,
            outward(edge, grid_faces(2, cols), np.array([[0, 0, -UMBRELLA_HEIGHT]])),
        )
    )
    for k in range(RIBS):
        tip = outer[-cols:][k * per_panel]
        pieces.append(ball("brass", 0.026, tip, 6, 4))
    pieces.append(
        lathe(
            "brass",
            [
                (0.0, -0.01),
                (0.052, -0.008),
                (0.048, 0.016),
                (0.020, 0.030),
                (0.017, 0.085),
                (0.0, 0.102),
            ],
            8,
        )
    )
    return pieces


def umbrella_mast() -> list[Piece]:
    """One unit of mast, stretched as it rises out of the lid."""
    return [
        lathe(
            "metal",
            [(0.0, 0.0), (0.030, 0.0), (0.030, 0.5), (0.023, 0.5), (0.023, 1.0), (0.0, 1.0)],
            8,
        )
    ]


def umbrella_socket() -> list[Piece]:
    """Ring of the port that opens in the blue lid."""
    return [
        lathe(
            "metal",
            [
                (0.034, -0.03),
                (0.078, -0.03),
                (0.082, 0.010),
                (0.070, 0.024),
                (0.040, 0.026),
                (0.034, 0.004),
            ],
            18,
        )
    ]


# --------------------------------------------------------------------------- sky


def cloud() -> list[Piece]:
    """One cumulus, 1.5 units wide; its colour belongs to the weather."""
    lobes = np.array(
        [
            (-0.575, 0.00, -0.045, 0.165),
            (-0.315, -0.06, -0.035, 0.215),
            (0.010, -0.08, -0.040, 0.240),
            (0.325, -0.05, -0.030, 0.220),
            (0.590, 0.00, -0.055, 0.155),
            (-0.390, 0.03, 0.115, 0.190),
            (-0.130, -0.02, 0.205, 0.235),
            (0.200, 0.00, 0.185, 0.225),
            (0.435, 0.02, 0.095, 0.165),
            (0.045, 0.04, 0.335, 0.185),
            (-0.215, 0.05, 0.310, 0.135),
            (0.000, 0.17, 0.050, 0.240),
            (-0.280, 0.15, 0.020, 0.200),
            (0.300, 0.15, 0.020, 0.200),
            (-0.165, -0.20, 0.000, 0.155),
            (0.175, -0.19, 0.030, 0.165),
        ]
    )
    return [blob("cloud", lobes, -0.185, (1.25, 0.70, 0.66), 0.016, 5, 1500)]


def bolt() -> list[Piece]:
    """Lightning, its upper end at the origin."""
    outline = np.array(
        [
            (0.13, 0.02),
            (-0.09, 0.02),
            (-0.20, -0.28),
            (-0.055, -0.28),
            (-0.15, -0.60),
            (0.17, -0.19),
            (0.025, -0.19),
        ]
    )
    return [plate("bolt", outline, 0.045, 0.62, np.array([-0.03, -0.235]))]


def sun_core() -> list[Piece]:
    """The ball of the sun."""
    return [ball("sun", 0.27, (0, 0, 0), 22, 12)]


def sun_rays() -> list[Piece]:
    """Ten rounded rays in the plane of the picture, long and short by turns."""
    pieces = []
    for k in range(10):
        a = k * TAU / 10
        length = 0.150 if k % 2 == 0 else 0.105
        d = np.array([np.sin(a), 0.0, np.cos(a)])
        path = np.array([d * (0.345 + length * t) for t in (0.0, 0.3, 0.7, 1.0)])
        pieces.append(tube("ray", path, np.array([0.042, 0.046, 0.033, 0.016]), 6, caps=2))
    return pieces


def drop() -> list[Piece]:
    """A drop of water one unit tall, its point up."""
    phi = np.linspace(0.02, np.pi, 11)
    return [
        lathe(
            "water", [(0.39 * np.sin(p) * np.sin(p / 2) ** 1.35, 0.5 * np.cos(p)) for p in phi], 10
        )
    ]


def splash() -> list[Piece]:
    """Flat ring of a drop that lands, one unit in radius."""
    th = np.linspace(0, TAU, 24, endpoint=False)
    return [
        tube(
            "water",
            np.stack([np.cos(th), np.sin(th), np.zeros(24)], 1),
            0.10,
            6,
            closed=True,
            flat=0.55,
            up=(0, 0, 1),
        )
    ]


def flake() -> list[Piece]:
    """Six-armed snow crystal, one unit across."""
    pieces = []
    for k in range(6):
        a = np.radians(60 * k)
        d, n = np.array([np.sin(a), 0, np.cos(a)]), np.array([np.cos(a), 0, -np.sin(a)])
        pieces.append(bar("snow", d * 0.02, d * 0.44, 0.052, 0.058))
        for sign in (-1, 1):
            pieces.append(
                bar(
                    "snow",
                    d * 0.235,
                    d * 0.235 + (d * 0.60 + n * sign * 0.80) * 0.175,
                    0.038,
                    0.044,
                )
            )
    return pieces


def gust(loop: bool) -> list[Piece]:
    """A line of wind crossing from right to left; `loop` curls its end like a fiddlehead."""
    x = np.linspace(1.0, -0.55 if loop else -1.0, 26)
    path = np.stack([x, 0.10 * np.sin(x * 2.4), 0.075 * np.sin(x * 2.9 + 0.6)], 1)
    if loop:
        end = path[-1]
        turn = np.linspace(0, TAU * 0.92, 22)[1:]
        radius = np.interp(turn, [0, TAU * 0.92], [0.20, 0.085])
        centre = end + np.array([0, 0, 0.20])
        path = np.concatenate(
            [
                path,
                np.stack(
                    [
                        centre[0] - radius * np.sin(turn),
                        end[1] - 0.02 * turn,
                        centre[2] - radius * np.cos(turn),
                    ],
                    1,
                ),
            ]
        )
    s = np.linspace(0, 1, len(path))
    return [
        tube(
            "gust", path, 0.004 + 0.021 * np.sin(np.pi * np.clip(s * 1.02, 0, 1)) ** 0.7, 5, caps=1
        )
    ]


def leaf() -> list[Piece]:
    """A leaf 0.42 long: folded on its midrib and curled along it."""

    def blade(u: Array, v: Array) -> Array:
        half = 0.125 * np.sin(np.pi * np.clip(v, 0, 1) ** 0.82) ** 0.85
        across = (u - 0.5) * 2
        x = across * half
        z = (v - 0.5) * 0.42
        y = (
            -0.55 * np.abs(x) * (0.6 + 0.4 * v)
            + 0.10 * (v - 0.42) ** 2 * 2.2
            + 0.006 * np.cos(across * 3 + v * 26) * np.abs(across)
        )
        return np.stack([x, y, z], 1)

    v = np.linspace(-0.22, 0.97, 11)
    spine = blade(np.full(11, 0.5), np.clip(v, 0, 1))
    spine[:, 2] = (v - 0.5) * 0.42
    spine[:, 0] += np.where(v < 0, v * 0.10, 0)
    return [
        *sheet("leaf", "leaf-under", blade, 12, 7, 0.008),
        tube("leaf-rib", spine, np.interp(v, [-0.22, 0, 1], [0.011, 0.010, 0.003]), 5, caps=1),
    ]


# --------------------------------------------------------------------------- worn and held


def crown(probe: Probe) -> list[Piece]:
    """Band of frost around the head, below the lid, and the crystals that grow on it."""
    count = 60
    angles = np.arange(count) * TAU / count
    level = 1.985 - 0.045 * np.cos(angles)

    def seat(angle: float) -> tuple[Array, Array]:
        out = np.array([np.sin(angle), -np.cos(angle), 0.0])
        z = 1.985 - 0.045 * np.cos(angle)
        return probe(np.array([0, -0.06, z]) + out * 3, -out)

    path = np.array([seat(a)[0] for a in angles])
    path[:, 2] = level
    for _ in range(3):
        path = 0.25 * np.roll(path, 1, axis=0) + 0.5 * path + 0.25 * np.roll(path, -1, axis=0)
    out = np.stack([np.sin(angles), -np.cos(angles), np.zeros(count)], 1)
    band = tube(
        "frost",
        path + out * 0.014,
        0.040 + 0.005 * np.sin(angles * 11) * np.cos(angles * 7),
        6,
        closed=True,
        flat=1.30,
        up=(0, 0, 1),
    )
    pieces = [band]
    # the tallest stand over the forehead and sink towards the nape
    spikes = [
        (0, 0.40),
        (17, 0.23),
        (33, 0.33),
        (49, 0.19),
        (66, 0.28),
        (85, 0.17),
        (104, 0.23),
        (124, 0.15),
        (143, 0.20),
        (162, 0.14),
        (180, 0.18),
    ]
    seed = 0.0
    for degrees, height in spikes:
        for side in (1,) if degrees in (0, 180) else (1, -1):
            for offset, share, lean in ((0.0, 1.0, 0.0), (-4.6, 0.56, -15.0), (4.4, 0.46, 17.0)):
                seed += 1.0
                angle = np.radians(side * degrees + offset)
                point, normal = seat(float(angle))
                flat = np.array([normal[0], normal[1], 0.0])
                flat /= np.linalg.norm(flat)
                tall = height * share
                crystal = shard("ice", tall, 0.034 + 0.068 * tall, seed * 0.37)
                yaw = np.degrees(np.arctan2(flat[0], -flat[1]))
                turn = (
                    rotation("z", yaw)
                    @ rotation("x", 13 + 7 * np.sin(seed * 2.1))
                    @ rotation("y", lean)
                )
                foot = point + flat * 0.016
                foot[2] = 1.985 - 0.045 * np.cos(angle) + 0.018
                pieces.append(crystal.moved(foot, turn))
    return pieces


TURNS, STRIPES = 56, (44, 45, 48, 49)  # steps around the neck, and those knitted in cream


def _loop(z: float, grow: float, drop: float, phase: float) -> Array:
    """Path of one turn of wool around BIP's neck, starting at the front."""
    th = np.linspace(0, TAU, TURNS, endpoint=False)

    def power(w: Array) -> Array:
        return np.sign(w) * np.abs(w) ** (2 / 2.3)

    x = (geo.BODY_A + grow) * power(np.sin(th))
    y = geo.BODY_Y - (geo.BODY_D + grow) * power(np.cos(th))
    return np.stack([x, y, z - drop * np.cos(th) + 0.010 * np.sin(3 * th + phase)], 1)


def _wool(source: Piece, length: float, girth: float) -> Piece:
    """Coordinates counted in stitches, so that the knit has the same size everywhere."""
    return Piece(
        source.material,
        source.verts,
        source.faces,
        source.uv * [round(length / STITCH), round(girth / STITCH)],
        source.smooth,
    )


def scarf() -> list[Piece]:
    """Two turns of wool under the chin, the upper one crossing the lower."""
    pieces = []
    for z, grow, radius, phase in ((0.563, 0.042, 0.066, 0.4), (0.658, 0.030, 0.064, 2.6)):
        path = _loop(z, grow, 0.020, phase)
        length = float(np.linalg.norm(np.roll(path, -1, axis=0) - path, axis=1).sum())
        swell = radius * (1 + 0.05 * np.sin(np.linspace(0, TAU, TURNS, endpoint=False) * 5 + phase))
        turn = _wool(
            tube("wool", path, swell, 9, closed=True, flat=1.08, up=(0, 0, 1)), length, TAU * radius
        )
        total = round(length / STITCH)
        pieces += split(
            turn,
            "wool-light",
            lambda c, n=total: np.isin(np.floor(c[:, 0] / n * TURNS).astype(int), STRIPES),
        )
    return pieces


KNOT = np.array([0.275, -0.540, 0.585])


def scarf_knot() -> list[Piece]:
    """The knot, on the viewer's right."""
    lobes = np.array(
        [(0, 0, 0.01, 0.098), (0.030, -0.010, -0.040, 0.080), (-0.035, 0.0, 0.035, 0.078)]
    )
    lump = blob("wool", lobes, -0.20, (1, 0.8, 1), 0.03, 2)
    v = lump.verts
    uv = np.stack([(np.arctan2(v[:, 0], -v[:, 1]) / TAU + 0.5) * 18, (v[:, 2] / 0.28 + 0.5) * 8], 1)
    return [replace(lump, uv=uv)]


def scarf_tail(length: float, lean: float) -> list[Piece]:
    """One hanging end, from the knot down, with its stripes and its fringe."""
    s = np.linspace(0, 1, 11)
    path = np.stack([lean * s**1.3, -0.030 * np.sin(np.pi * s * 0.9) - 0.012 * s, -length * s], 1)
    strip = _wool(
        tube("wool", path, 0.058 + 0.022 * np.sqrt(s), 10, flat=0.30, caps=1), length, TAU * 0.06
    )
    total = round(length / STITCH)
    pieces = split(
        strip,
        "wool-light",
        lambda c: (np.abs(c[:, 0] / total - 0.65) < 0.05) | (np.abs(c[:, 0] / total - 0.85) < 0.05),
    )
    end = path[-1]
    for k in range(5):
        x = (k - 2) * 0.030
        fringe = np.stack(
            [
                end[0] + x + np.linspace(0, 0.10 * x, 3),
                np.full(3, end[1]),
                end[2] - 0.002 - np.linspace(0, 0.062, 3),
            ],
            1,
        )
        pieces.append(tube("wool-light", fringe, 0.0135, 5, caps=1))
    return pieces


def fan() -> list[Piece]:
    """Pleated fan, open over 150 degrees around its rivet; the rivet is the origin."""
    pleats, spread, low, high = 13, np.radians(75), 0.150, 0.470

    def paper(u: Array, v: Array) -> Array:
        a = -spread + 2 * spread * u
        fold = np.abs(((u * pleats) % 1.0) * 2 - 1) - 0.5
        r = low + (high - low) * (1 - (1 - v) ** 1.5)
        return np.stack([r * np.sin(a), fold * 0.050 * (0.45 + 0.55 * v), r * np.cos(a)], 1)

    pieces: list[Piece] = []
    for side in sheet("paper", "paper", paper, 4, pleats * 4 + 1, 0.007):
        pieces += split(side, "paper-light", lambda c: c[:, 1] > 0.70)
    for k in range(pleats + 1):
        a = -spread + 2 * spread * k / pleats
        guard = k in (0, pleats)
        d = np.array([np.sin(a), 0.0, np.cos(a)])
        reach = high + 0.012 if guard else low + 0.05
        path = np.array(
            [d * t + [0, 0.004 * (k % 2) - 0.002, 0] for t in np.linspace(0.0, reach, 3)]
        )
        pieces.append(
            tube(
                "wood", path, np.linspace(0.010, 0.015 if guard else 0.011, 3), 5, flat=0.55, caps=1
            )
        )
    pieces.append(ball("brass", 0.024, (0, -0.012, 0), 8, 5))
    return pieces


# --------------------------------------------------------------------------- signs of emotion


def star() -> list[Piece]:
    """Four-pointed spark, 0.42 across."""
    angles = np.arange(8) * TAU / 8
    radius = np.where(np.arange(8) % 2 == 0, 0.21, 0.058)
    return [
        plate("spark", np.stack([radius * np.sin(angles), radius * np.cos(angles)], 1), 0.055, 0.02)
    ]


def mark_question() -> list[Piece]:
    """Question mark, 0.6 tall, standing on the origin."""
    a = np.radians(np.linspace(-78, 128, 16))
    arc = np.stack([0.125 * np.sin(a), np.zeros(16), 0.430 + 0.125 * np.cos(a)], 1)
    stem = np.array([[0.028, 0, 0.318], [0.004, 0, 0.278], [0.0, 0, 0.235], [0.0, 0, 0.200]])
    return [
        tube("mark", np.concatenate([arc, stem]), 0.049, 10),
        ball("mark", 0.060, (0, 0, 0.066), 12, 8),
    ]


def mark_exclamation() -> list[Piece]:
    """Exclamation mark, 0.6 tall, standing on the origin."""
    path = np.stack([np.zeros(4), np.zeros(4), np.linspace(0.530, 0.215, 4)], 1)
    return [
        tube("mark", path, np.linspace(0.072, 0.040, 4), 12),
        ball("mark", 0.062, (0, 0, 0.068), 12, 8),
    ]


def mark_sleep() -> list[Piece]:
    """The letter of a snore, 0.34 tall, centred on the origin."""
    corners = geo.fillet(
        [(-0.115, 0.135, 0), (0.115, 0.135, 0.035), (-0.115, -0.135, 0.035), (0.115, -0.135, 0)], 5
    )
    path = geo.densify(corners, 0.07)
    return [tube("mark", np.stack([path[:, 0], np.zeros(len(path)), path[:, 1]], 1), 0.040, 10)]


def mark_dot() -> list[Piece]:
    """One of the three dots of a thought."""
    return [ball("mark", 0.070, (0, 0, 0), 14, 10)]


def build(probe: Probe) -> dict[str, list[Piece]]:
    """Every prop by name. `probe` finds where a ray meets BIP's head."""
    return {
        "umbrella-canopy": umbrella_canopy(),
        "umbrella-mast": umbrella_mast(),
        "umbrella-socket": umbrella_socket(),
        "cloud": cloud(),
        "bolt": bolt(),
        "sun-core": sun_core(),
        "sun-rays": sun_rays(),
        "drop": drop(),
        "splash": splash(),
        "flake": flake(),
        "gust-wave": gust(False),
        "gust-loop": gust(True),
        "leaf": leaf(),
        "crown": crown(probe),
        "scarf": scarf(),
        "scarf-knot": scarf_knot(),
        "scarf-tail-long": scarf_tail(0.335, 0.030),
        "scarf-tail-short": scarf_tail(0.255, -0.050),
        "fan": fan(),
        "star": star(),
        "mark-question": mark_question(),
        "mark-exclamation": mark_exclamation(),
        "mark-sleep": mark_sleep(),
        "mark-dot": mark_dot(),
        "card": [card("soft")],
    }
