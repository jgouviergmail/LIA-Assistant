"""Orbit: a deep blue planet in a tube of light."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import ribbon
from .fields import Array, Outline, hoop, revolved, smooth_line, turn
from .parts import as_drawn, swept, tube_of_light, turned
from .rig import BOARD_UNIT, Board, Companion, Joints


@dataclass(frozen=True)
class Measures:
    """Pixels of the drawing (a board of 1000); it floats above the ground of the others."""

    centre: float
    ground: float
    size: float
    globe: tuple[tuple[float, float], ...]  # half width, height, from the bottom up
    ring: tuple[float, float, float, float]  # height of its middle, radius, half thickness, tilt
    cheeks: tuple[tuple[float, float], ...] = ()
    bow: tuple[float, float, float, float] | None = None


def _round(middle: float, wide: float, high: float) -> tuple[tuple[float, float], ...]:
    a = np.linspace(-np.pi / 2, np.pi / 2, 25)
    return tuple((float(wide * np.cos(v)), float(middle - high * np.sin(v))) for v in a)


MALE = Measures(centre=499, ground=888, size=1.0, globe=_round(502, 359, 334), ring=(549, 418, 41, 21.0))
FEMALE = Measures(
    centre=499,
    ground=958,
    size=0.94,
    globe=((0, 915), (100, 901), (180, 862), (240, 802), (280, 740), (300, 680), (305, 618), (298, 540), (282, 460), (256, 380), (221, 310), (180, 256), (130, 212), (70, 181), (0, 170)),
    ring=(632, 368, 37, 21.6),
    cheeks=((342, 577), (695, 577)),
    bow=(501, 160, 243, 123),
)


def build(variant: str) -> Companion:
    """Every part of Orbit at rest."""
    female = variant == "female"
    m = FEMALE if female else MALE
    b = Board(m.centre, m.ground, BOARD_UNIT / m.size)
    profile = smooth_line(b.ring(m.globe), 160)
    profile[0, 0] = profile[-1, 0] = 0.0
    globe = revolved(Outline(profile), 0.99)
    high, radius, thick, tilt = m.ring
    middle = np.array([0.0, 0.0, b.z(high)])
    plane = turn("x", tilt)
    angle = np.arange(76) * 2 * np.pi / 76
    path = b.s(radius) * np.stack([np.cos(angle), np.sin(angle), np.zeros(76)], 1) @ plane.T + middle
    up = plane[:, 2]
    joints = Joints(
        extra=(tuple(middle), tuple(middle + up * 0.25)),
        bow=((0.0, 0.0, b.z(180)), (0.0, 0.0, b.z(100))) if female else None,
    )
    me = Companion("orbit", variant, joints)
    cheeks = [as_drawn(globe, b.x(x), b.z(y)) for x, y in m.cheeks]

    def blush(p: Array) -> Array:
        out = np.zeros((len(p), 2))
        if cheeks:
            far = np.min([np.linalg.norm((p - c) * [1, 0.7, 1.1], axis=1) for c in cheeks], axis=0)
            out[:, 0] = np.exp(-((far / 0.17) ** 2))
        return out

    planet = turned("globe", "head", "face", profile, seg=72, depth=0.99, longest=0.075)
    planet.coords = blush(planet.verts)
    # the ring lights the waist of the planet, close to it only
    tube = hoop(middle, b.s(radius), b.s(thick), plane)
    planet.tint = np.exp(-np.maximum(tube(planet.verts), 0) / 0.13)
    ring = swept("ring", "extra", "ring", path, b.s(thick), b.s(thick) * 0.92, up=tuple(up), sides=18, closed=True)
    me.add(planet, tube_of_light(ring, np.cross(up, ring.verts - middle)))
    if m.bow is not None:
        x, y, w, h = m.bow
        me.add(*ribbon.bow("bow", (b.x(x), -0.10, b.z(y)), b.s(w), b.s(h), hollow=0.02, lean=turn("x", -10)))
    me.solids = {"head": globe, "extra": tube}
    return me

