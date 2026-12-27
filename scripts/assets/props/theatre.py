"""What the scenes of the companions bring on stage, as pure numpy shapes (`shapes.py`).

Puce comes first: an electronic flea, a coral chip on six gold pins with two big eyes and an
aerial. Everything else is hers, or falls from nowhere. Units are BIP's; a prop stands on its
origin or is held by it, as each one says.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from .shapes import TAU, Array, Piece, ball, blob, grid_faces, lathe, outward, piece, plate, rotation, tube
from .weather import split


def arc(centre: Sequence[float], radius: float, start: float, stop: float, count: int = 14) -> Array:
    """Points of a circle in the plane of the picture, in degrees from the right."""
    a = np.radians(np.linspace(start, stop, count))
    flat = np.stack([radius * np.cos(a), np.zeros(count), radius * np.sin(a)], 1)
    return np.array(centre, float) + flat


def _rounded(width: float, height: float, radius: float, count: int = 7) -> Array:
    """Outline of a rounded rectangle in the plane of the picture."""
    points = []
    for x, z, start in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        for k in range(count):
            t = np.radians(start + 90 * k / (count - 1))
            points.append([x * (width / 2 - radius) + radius * np.cos(t), z * (height / 2 - radius) + radius * np.sin(t)])
    return np.array(points)


def box(material: str, size: Sequence[float], radius: float, bulge: float = 0.0, corner: int = 7) -> Piece:
    """A pillow: a rounded outline swept through its depth, its edges softened."""
    width, depth, height = size
    rows = []
    for y, k in ((-1, 0.80), (-0.93, 0.93), (-0.75, 1.0), (0.75, 1.0), (0.93, 0.93), (1, 0.80)):
        o = _rounded(width * k, height * k, radius * k, corner)
        rows.append(np.stack([o[:, 0], np.full(len(o), y * depth / 2), o[:, 1]], 1))
    n = len(rows[0])
    verts = np.concatenate([*rows, [[0, -depth / 2 - bulge, 0], [0, depth / 2 + bulge, 0]]])
    front, back, last = n * len(rows), n * len(rows) + 1, (len(rows) - 1) * n
    faces = outward(verts, grid_faces(len(rows), n), np.zeros(3))
    for j in range(n):
        k = (j + 1) % n
        faces += [(front, j, k), (back, last + k, last + j)]
    out = []
    for f in faces:
        p = verts[list(f)]
        away = np.cross(p[1] - p[0], p[2] - p[0]) @ p.mean(axis=0) >= 0
        out.append(f if away else f[::-1])
    return piece(material, verts, out)


# ------------------------------------------------------------------------------- Puce


def chip() -> list[Piece]:
    """Her body, its middle on the origin."""
    aerial = np.array([[0.060, 0.03, 0.095], [0.078, 0.03, 0.165], [0.118, 0.03, 0.215]])
    return [
        box("coral", (0.30, 0.225, 0.215), 0.074, 0.010),
        box("ink", (0.125, 0.02, 0.048), 0.018, corner=4).moved((0, -0.115, -0.058)),
        ball("ceramic", 0.010, (-0.043, -0.127, -0.058), 8, 5),
        tube("pin", aerial, 0.0105, 6),
        ball("spark", 0.030, (0.126, 0.03, 0.228), 12, 8),
    ]


def chip_legs() -> list[Piece]:
    """Three pins on the viewer's right, as on a real chip; turned round, they are the others."""
    legs = []
    for y in (-0.072, 0.0, 0.072):
        path = np.array([[-0.02, y, 0.0], [0.030, y, 0.002], [0.046, y, -0.018], [0.050, y, -0.072], [0.056, y, -0.092]])
        thick = np.array([0.016, 0.016, 0.016, 0.015, 0.019])
        legs.append(tube("pin", path, thick, 7, up=(0, 1, 0), caps=3))
    return legs


def chip_eye() -> list[Piece]:
    """One eye, its pupil towards the viewer."""
    return [
        ball("ceramic", 0.082, seg=20, rows=13),
        ball("ink", 0.053, (0, -0.0415, -0.002), 16, 10),
        ball("ceramic", 0.0155, (0.019, -0.089, 0.020), 8, 6),
    ]


# ------------------------------------------------------------------------------- what is drunk


def mug() -> list[Piece]:
    """Its middle on the origin, its handle to the right."""
    cup = [(0, -0.125), (0.085, -0.13), (0.104, -0.118), (0.112, -0.09), (0.118, 0.0), (0.120, 0.115), (0.115, 0.128), (0.106, 0.118), (0.103, 0.075), (0.0, 0.07)]
    drink = lathe("coffee", [(0.0, 0.0835), (0.06, 0.0832), (0.1035, 0.083)], 22)
    up = [np.cross(*(drink.verts[list(f[1:3])] - drink.verts[f[0]]))[2] > 0 for f in drink.faces]
    drink.faces = [f if good else f[::-1] for f, good in zip(drink.faces, up, strict=True)]
    return [
        lathe("ceramic", cup, 26),
        drink,
        lathe("coral", [(0.1165, -0.035), (0.1205, -0.03), (0.1217, 0.02), (0.1185, 0.027)], 26),
        tube("ceramic", arc((0.125, 0, -0.005), 0.066, -95, 95, 12), 0.019, 8, flat=0.8),
    ]


def straw() -> list[Piece]:
    """Striped, with its elbow: it stands on the origin, its mouthpiece to the left."""
    path = np.array([[0, 0, -0.10], [0, 0, 0.10], [0, 0, 0.26], [-0.015, 0, 0.315], [-0.05, 0, 0.35], [-0.13, 0, 0.385], [-0.20, 0, 0.405]])
    way = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    t = np.linspace(0, 1, 46)
    dense = np.stack([np.interp(t, way / way[-1], path[:, k]) for k in range(3)], 1)
    return split(tube("ceramic", dense, 0.021, 10), "red", lambda c: (c[:, 0] * 9) % 1.0 < 0.5)


def can() -> list[Piece]:
    """A watering can, its rose to the left."""
    body = [(0, -0.13), (0.125, -0.13), (0.137, -0.115), (0.122, 0.10), (0.108, 0.115), (0.098, 0.105), (0.095, 0.06), (0, 0.05)]
    spout = np.array([[-0.115, 0, -0.070], [-0.205, 0, 0.005], [-0.290, 0, 0.125]])
    rose = lathe("pin", [(0.0, 0.0), (0.058, 0.0), (0.030, -0.045), (0.018, -0.05)], 14)
    return [
        lathe("mark", body, 24),
        tube("mark", spout, np.array([0.034, 0.024, 0.019]), 10),
        rose.moved((-0.312, 0, 0.158), rotation("y", -38)),
        tube("mark", arc((0.115, 0, 0.0), 0.098, -80, 100, 14), 0.017, 8),
    ]


# ------------------------------------------------------------------------------- what is light


def paper_plane() -> list[Piece]:
    """Its nose to the right, its keel down."""
    nose, tail, wing, keel = np.array([0.30, 0, 0.0]), -0.24, 0.20, -0.095
    out = []
    for s in (1, -1):
        sheet = np.array([nose, [tail, 0.018 * s, 0.015], [tail, wing * s, 0.055]])
        fold = np.array([nose, [tail, 0.018 * s, 0.015], [tail - 0.005, 0.004 * s, keel]])
        for tri, material in ((sheet, "page"), (fold, "page-shade")):
            n = np.cross(tri[1] - tri[0], tri[2] - tri[0])
            n = n / np.linalg.norm(n) * 0.003
            out.append(piece(material, np.concatenate([tri + n, tri - n]), [(0, 1, 2), (5, 4, 3)], None, False))
    return out


def confetti() -> list[Piece]:
    return [box("ceramic", (0.052, 0.008, 0.032), 0.004, corner=2)]


def puff() -> list[Piece]:
    """One round of dust or steam, smooth enough to be drawn small."""
    lobes = np.array([[0, 0, 0, 0.70], [0.50, 0.05, 0.12, 0.46], [-0.48, 0, 0.08, 0.50], [0.10, -0.1, 0.50, 0.48], [0.05, 0, -0.45, 0.42]])
    return [blob("cloud", lobes, -9, (1, 1, 1), 0.10, 3, 420)]


def note() -> list[Piece]:
    """A quaver, its head on the origin."""
    head = ball("mark", 0.092, seg=14, rows=9)
    head.verts = (head.verts * [1.22, 0.75, 0.92]) @ rotation("y", -20).T
    stem = np.array([[0.098, 0, 0.02], [0.102, 0, 0.22], [0.106, 0, 0.42]])
    flag = np.array([[0.106, 0, 0.415], [0.17, 0, 0.35], [0.235, 0, 0.27], [0.225, 0, 0.16]])
    return [head, tube("mark", stem, 0.021, 8), tube("mark", flag, np.array([0.026, 0.034, 0.026, 0.010]), 8, flat=0.6)]


def rainbow() -> list[Piece]:
    """Five bands over half a turn, their feet on the ground."""
    a = np.linspace(0, np.pi, 40)
    out = []
    for i, material in enumerate(("red", "coral", "spark", "leaf", "mark")):
        radius = 1.95 - i * 0.115
        out.append(tube(material, np.stack([radius * np.cos(a), np.zeros(40), radius * np.sin(a)], 1), 0.060, 8, flat=0.8))
    return out


# ------------------------------------------------------------------------------- what is given


def heart() -> list[Piece]:
    lobes = []
    for s in (1, -1):
        for t in np.linspace(0, 1, 7):
            lobes.append([s * 0.083 * (1 - t) ** 0.8, 0, 0.060 - 0.205 * t**1.15, 0.084 * (1 - t) + 0.016 * t])
    return [blob("red", np.array(lobes), -9, (1, 0.62, 1), 0.016, 4, 520)]


def heart_line() -> list[Piece]:
    """The same heart, drawn with a finger: one unit high, its first coordinate along the line."""
    t = np.linspace(0, TAU, 72)
    x, z = 16 * np.sin(t) ** 3, 13 * np.cos(t) - 5 * np.cos(2 * t) - 2 * np.cos(3 * t) - np.cos(4 * t)
    return [tube("trace", np.stack([x, np.zeros(72), z + 2.5], 1) / 34, 0.040, 8, flat=0.25, caps=3)]


def flower() -> list[Piece]:
    """One flower, its head on the origin."""
    out = [tube("leaf", np.array([[0, 0, -0.02], [0.012, 0, -0.16], [-0.006, 0, -0.32]]), 0.0115, 7)]
    for k in range(6):
        a = k * TAU / 6
        petal = ball("red", 0.058, seg=10, rows=7)
        petal.verts = petal.verts * [1, 0.42, 1.0] + [0.070 * np.cos(a), 0, 0.070 * np.sin(a)]
        out.append(petal)
    return [*out, ball("spark", 0.046, (0, -0.016, 0), 12, 8)]


# ------------------------------------------------------------------------------- what is taken


def brow() -> list[Piece]:
    """An eyebrow, seen in the colour of whoever lost it."""
    x = np.linspace(-1, 1, 17)
    return [tube("light", np.stack([x * 0.168, np.zeros(17), -0.030 * x * x], 1), 0.0185, 8)]


def tie() -> list[Piece]:
    """A bow tie, its knot on the origin."""
    out = [ball("bow-red", 0.050, (0, -0.02, 0), 12, 8)]
    for s in (1, -1):
        wing = ball("bow-red", 1.0, seg=20, rows=12)
        v = wing.verts * [0.135, 0.048, 0.088]
        v[:, 2] *= 0.55 + 0.60 * np.clip((v[:, 0] * s + 0.135) / 0.27, 0, 1)
        wing.verts = v + [s * 0.135, 0, 0]
        out.append(wing)
    return out


def barbell() -> list[Piece]:
    out = [tube("metal", np.array([[-0.80, 0, 0], [0, 0, 0], [0.80, 0, 0]]), 0.022, 10)]
    for s in (1, -1):
        for x, r, w, material in ((0.60, 0.245, 0.085, "iron"), (0.70, 0.205, 0.070, "coral"), (0.765, 0.06, 0.04, "metal")):
            disc = lathe(material, [(0, -w / 2), (r * 0.90, -w / 2), (r, -w / 4), (r, w / 4), (r * 0.90, w / 2), (0, w / 2)], 28)
            out.append(disc.moved((s * x, 0, 0), rotation("y", 90)))
    return out


def battery() -> list[Piece]:
    """The sign of a flat battery."""
    edge = _rounded(0.50, 0.26, 0.055)
    frame = np.stack([edge[:, 0], np.zeros(len(edge)), edge[:, 1]], 1)
    return [
        tube("ceramic", frame, 0.020, 8, closed=True),
        box("ceramic", (0.034, 0.03, 0.10), 0.012, corner=4).moved((0.288, 0, 0)),
        box("red", (0.060, 0.035, 0.165), 0.018, corner=4).moved((-0.178, 0, 0)),
    ]


def build() -> dict[str, list[Piece]]:
    """Every prop of the theatre, by name."""
    return {
        "chip": chip(),
        "chip-legs": chip_legs(),
        "chip-eye": chip_eye(),
        "mug": mug(),
        "straw": straw(),
        "can": can(),
        "paper-plane": paper_plane(),
        "confetti": confetti(),
        "puff": puff(),
        "note": note(),
        "rainbow": rainbow(),
        "heart": heart(),
        "heart-line": heart_line(),
        "flower": flower(),
        "brow": brow(),
        "tie": tie(),
        "barbell": barbell(),
        "battery": battery(),
    }
