"""What the weather makes a companion wear, cut to its own body: two turns of wool in the cold, a
band of frost and its crystals in the freezing cold.

The cloth follows the body wherever it goes round it: each turn is found by walking inwards from
all around until the skin is met. The knot and the ends of a scarf are the same for everyone
(`props/weather.py`); only where they are tied belongs to the body.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from props.shapes import TAU, Array, Piece, rotation, shard, tube
from props.weather import knitted, split

from .fields import Field, slope
from .rig import Companion

TURNS = 64
# Steps of the upper turn that are knitted in cream.
STRIPES = (50, 51, 55, 56)


@dataclass(frozen=True)
class Wearing:
    """Where one body wears things, in its own units."""

    # heights of the two turns of wool, at the back; they drop towards the front
    scarf: tuple[float, float]
    # height of the band of frost, at the back
    crown: float
    wool: float = 0.066
    drop: float = 0.020
    # how far the turns stand from the skin
    ease: tuple[float, float] = (0.042, 0.030)
    # size of the crystals
    frost: float = 1.0
    # degrees to the viewer's right where the scarf is tied
    knot: float = 27.0
    # what the wool goes around: the trunk, when the head is another part
    on: str = "body"
    # how long the hanging ends are
    ends: float = 1.0


WEARS = {
    "bip": Wearing((0.563, 0.658), 1.985),
    "boulon": Wearing((0.60, 0.70), 1.93, ease=(0.040, 0.028), drop=0.040, on="head"),
    "oscar": Wearing((1.085, 1.165), 2.06, wool=0.056, ease=(0.020, 0.030), frost=0.82),
    "moss": Wearing((0.50, 0.60), 1.80, drop=0.050, on="head"),
    "lumen": Wearing((0.47, 0.57), 1.72, drop=0.050, on="head"),
    "spirit": Wearing((0.45, 0.55), 1.70, drop=0.050, on="head"),
    "nimbo": Wearing((0.63, 0.72), 1.70, drop=0.060, on="head", wool=0.060),
    # its ring takes the waist: the wool keeps what is under it warm
    "orbit": Wearing((0.315, 0.400), 1.90, drop=0.016, on="head", wool=0.056, ends=0.80),
    "monitor": Wearing((0.40, 0.50), 2.02, wool=0.062, ease=(0.040, 0.030), drop=0.012),
}
# The long end of a scarf, from its knot (`props/weather.py`).
HANGS = 0.44


def walked_in(field: Field, at: Array, way: Array, far: float = 2.4) -> Array:
    """From outside, the first point of the surface along each way towards its start."""
    t = np.full(len(at), far)
    for _ in range(90):
        d = field(at + way * t[:, None])
        t = t - np.maximum(d, 0.0) * 0.92
        if (d < 5e-4).all():
            break
    return at + way * np.maximum(t, 0.0)[:, None]


def _all_around(angles: Array) -> Array:
    """From the front, to the viewer's right, and round the back."""
    return np.stack([np.sin(angles), -np.cos(angles), np.zeros(len(angles))], 1)


def _turn(field: Field, z: float, ease: float, w: Wearing, phase: float) -> Array:
    """The path of one turn of wool around the body."""
    angles = np.linspace(0, TAU, TURNS, endpoint=False)
    out = _all_around(angles)
    start = np.zeros((TURNS, 3))
    start[:, 2] = z - w.drop * np.cos(angles) + 0.010 * np.sin(3 * angles + phase)
    skin = walked_in(field, start, out)
    far = (skin * out).sum(axis=1)
    # wool is pulled straight over a hollow, and never goes through what stands out
    tight = far.copy()
    for _ in range(40):
        tight = np.maximum(far, (np.roll(tight, 1) + 2 * tight + np.roll(tight, -1)) / 4)
    for _ in range(3):
        tight = (np.roll(tight, 1) + 2 * tight + np.roll(tight, -1)) / 4
    path = out * (tight + ease)[:, None]
    path[:, 2] = start[:, 2]
    return path


def _scarf(field: Field, w: Wearing) -> list[Piece]:
    """Two turns under the chin, the upper one crossing the lower."""
    pieces: list[Piece] = []
    steps = np.linspace(0, TAU, TURNS, endpoint=False)
    for z, ease, radius, phase in ((w.scarf[0], w.ease[0], w.wool, 0.4), (w.scarf[1], w.ease[1], w.wool * 0.97, 2.6)):
        path = _turn(field, z, ease, w, phase)
        swell = radius * (1 + 0.05 * np.sin(steps * 5 + phase))
        turn, stitches = knitted(tube("wool", path, swell, 9, closed=True, flat=1.08, up=(0, 0, 1)), path, radius, closed=True)
        pieces += split(turn, "wool-light", lambda c, n=stitches: np.isin(np.floor(c[:, 0] / n * TURNS).astype(int), STRIPES))
    return pieces


# Degrees from the forehead, and height: the tallest stand there and sink towards the nape.
SPIKES = ((0, 0.40), (17, 0.23), (33, 0.33), (49, 0.19), (66, 0.28), (85, 0.17), (104, 0.23), (124, 0.15), (143, 0.20), (162, 0.14), (180, 0.18))


def _crown(field: Field, w: Wearing) -> list[Piece]:
    """A band of frost around the head, below its top, and the crystals that grow on it."""

    def seat(angles: Array) -> Array:
        start = np.zeros((len(angles), 3))
        start[:, 2] = w.crown - 0.045 * np.cos(angles)
        return walked_in(field, start, _all_around(angles))

    count = 60
    angles = np.arange(count) * TAU / count
    path = seat(angles)
    level = path[:, 2].copy()
    for _ in range(3):
        path = 0.25 * np.roll(path, 1, axis=0) + 0.5 * path + 0.25 * np.roll(path, -1, axis=0)
    path[:, 2] = level
    rough = 0.040 + 0.005 * np.sin(angles * 11) * np.cos(angles * 7)
    pieces = [tube("frost", path + _all_around(angles) * 0.014, rough * (0.4 + 0.6 * w.frost), 6, closed=True, flat=1.30, up=(0, 0, 1))]
    seed = 0.0
    for degrees, height in SPIKES:
        for side in (1,) if degrees in (0, 180) else (1, -1):
            for offset, share, lean in ((0.0, 1.0, 0.0), (-4.6, 0.56, -15.0), (4.4, 0.46, 17.0)):
                seed += 1.0
                angle = np.array([np.radians(side * degrees + offset)])
                foot = seat(angle)
                flat = slope(field, foot)[0] * [1, 1, 0]
                flat = flat / max(np.linalg.norm(flat), 1e-6)
                tall = height * share * w.frost
                yaw = np.degrees(np.arctan2(flat[0], -flat[1]))
                stands = rotation("z", yaw) @ rotation("x", 13 + 7 * np.sin(seed * 2.1)) @ rotation("y", lean)
                crystal = shard("ice", tall, 0.034 * (0.5 + 0.5 * w.frost) + 0.068 * tall, seed * 0.37)
                pieces.append(crystal.moved(foot[0] + flat * 0.016 + [0, 0, 0.018], stands))
    return pieces


def _hang(field: Field, knot: Array, way: Array, w: Wearing) -> float:
    """Degrees the hanging ends lean forward to lie on what is below the knot."""
    heights = knot[2] - np.linspace(0.12, HANGS * w.ends, 9)
    start = np.zeros((len(heights), 3))
    start[:, 2] = heights
    skin = walked_in(field, start, np.repeat(way, len(heights), axis=0))
    out = (skin * way).sum(axis=1) + 0.030 - float(knot @ way[0])
    return float(np.degrees(np.arctan2(out, knot[2] - heights)).max())


def cut(companion: Companion) -> tuple[dict[str, list[Piece]], dict[str, Array]]:
    """The garments of one body, and where what is shared by all is tied on it."""
    w = WEARS[companion.name]
    whole = companion.solids.get(w.on) or companion.solids["head"]
    wrapped = companion.wrapped or whole
    way = _all_around(np.radians([w.knot]))
    low = np.array([[0.0, 0.0, w.scarf[0] + 0.022]])
    knot = (walked_in(wrapped, low, way) + way * (w.ease[0] + w.wool * 0.95))[0]
    # how far the ends lean forward (degrees), and how long they are
    ends = np.array([max(_hang(whole, knot, way, w), 0.0), w.ends, 0.0])
    places = {"knot": knot, "ends": ends, "band": np.array([0.0, 0.0, w.crown])}
    return {"scarf": _scarf(wrapped, w), "crown": _crown(companion.solids["head"], w)}, places
