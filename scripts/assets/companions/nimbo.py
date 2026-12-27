"""Nimbo: a cloud of soft lobes, blue where the sky shines through, pink on its cheeks."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import ribbon
from .fields import Array, Field, ease, egg, melted, turn, union
from .parts import as_drawn, sculpted
from .rig import BOARD_UNIT, Board, Companion, Joints

Lobe = tuple[float, float, float, float]  # middle across and down, half width, half height


@dataclass(frozen=True)
class Measures:
    """Pixels of the drawing (a board of 1000); it floats above the ground of the others."""

    centre: float
    heart: tuple[Lobe, Lobe, Lobe]  # the dome, the cheeks' height, the pillow it rests on
    wings: tuple[Lobe, Lobe]  # behind, one side then the other
    blue: tuple[Lobe, Lobe]
    cheeks: tuple[tuple[float, float], tuple[float, float]]
    bow: tuple[float, float, float, float] | None = None


GROUND = 888
MALE = Measures(
    centre=500,
    heart=((500, 402, 219, 189), (500, 496, 268, 142), (501, 690, 271, 116)),
    wings=((240, 486, 141, 141), (752, 486, 139, 140)),
    blue=((172, 632, 128, 141), (832, 630, 126, 143)),
    cheeks=((335, 625), (665, 625)),
)
FEMALE = Measures(
    centre=498,
    heart=((498, 440, 231, 196), (498, 506, 262, 150), (497, 705, 262, 136)),
    wings=((238, 522, 137, 136), (758, 522, 138, 136)),
    blue=((184, 671, 125, 139), (822, 674, 125, 149)),
    cheeks=((340, 645), (692, 650)),
    bow=(499, 215, 234, 124),
)


def build(variant: str) -> Companion:
    """Every part of Nimbo at rest."""
    female = variant == "female"
    m = FEMALE if female else MALE
    b = Board(m.centre, GROUND, BOARD_UNIT)

    def lobe(at: Lobe, depth: float, y: float) -> Field:
        x, z, w, h = at
        return egg((b.x(x), y, b.z(z)), (b.s(w), depth, b.s(h)))

    dome, middle, pillow = m.heart
    heart = melted(0.26, lobe(dome, 0.60, 0.0), lobe(middle, 0.58, 0.0), lobe(pillow, 0.54, -0.10))
    wings = union(*(lobe(w, 0.42, 0.06) for w in m.wings))
    blue = union(*(lobe(w, 0.42, -0.07) for w in m.blue))
    whole = melted(0.022, heart, melted(0.022, wings, blue))

    def sky(p: Array) -> Array:
        """Blue in the two low lobes, and a breath of it where the wings meet the heart."""
        low = ease(-blue(p), -0.16, 0.10)
        crease = 0.55 * ease(-heart(p), -0.22, 0.0) * ease(-wings(p), -0.10, 0.05)
        under = 0.35 * ease(p[:, 2], 0.42, 0.24)
        return np.clip(np.maximum(low * ease(heart(p), -0.02, 0.10), crease) + under, 0, 1)

    cheeks = [as_drawn(heart, b.x(x), b.z(y)) for x, y in m.cheeks]

    def blush(p: Array) -> Array:
        far = np.min([np.linalg.norm((p - c) * [1, 0.8, 1.15], axis=1) for c in cheeks], axis=0)
        return np.stack([np.exp(-((far / 0.20) ** 2)), np.zeros(len(p))], 1)

    me = Companion(
        "nimbo",
        variant,
        Joints(bow=((0.0, 0.0, b.z(250)), (0.0, 0.0, b.z(170))) if female else None),
    )
    me.add(sculpted("cloud", "head", "face", whole, (-1.55, -0.85, 0.12), (1.55, 0.72, 2.25), 0.024, 7200, tint=sky, coords=blush))
    if m.bow is not None:
        x, y, w, h = m.bow
        at = as_drawn(heart, b.x(x), b.z(y + h * 0.30))
        me.add(*ribbon.bow("bow", (b.x(x), float(at[1]) * 0.55, b.z(y)), b.s(w), b.s(h), hollow=0.0, lean=turn("x", -12)))
    me.solids = {"head": whole}
    # its wings fall over the wool, as arms would
    me.wrapped = heart
    return me
