"""The little screen: a pearl frame, a bright panel, a silver neck on a round foot.

One body for the six faces drawn on its panel, whoever wears it. Its measures are the drawn
screen's own (`spirit/monitor.py`), brought to the size of the other companions.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from .fields import (
    Array,
    Field,
    arch,
    ball,
    drawn,
    egg,
    melted,
    placed,
    slab,
    smooth_line,
    turn,
    union,
)
from .parts import Part, laid, moved, pressed, sculpted, tube_of_light, turned
from .rig import Companion, Joints
from .tailor import patch

# The middle of the frame, then half its width and half its height.
MIDDLE, WIDE, TALL = 1.385, 1.14, 0.735
# The bright panel (`cast/monitor.ts` places the faces on it), and the dark seal around it.
PANEL_WIDE, PANEL_TALL, PANEL_ROUND = 0.925, 0.555, 0.105
SEAL_WIDE, SEAL_TALL = 1.005, 0.632
BULGE = 11.0  # the panel is a piece of a large ball: it catches the light as it turns
FRONT = -0.175


def _box(wide: float, tall: float, corner: float, curve: int = 10, side: int = 3, up: float = MIDDLE) -> Array:
    """A rectangle with round corners, in the plane of the picture: its points are where it
    turns, and a few along its sides."""
    out = []
    middles = [(wide - corner, tall - corner), (corner - wide, tall - corner), (corner - wide, corner - tall), (wide - corner, corner - tall)]
    for k, (x, z) in enumerate(middles):
        a = np.linspace(k * np.pi / 2, (k + 1) * np.pi / 2, curve)
        arc_ = np.stack([x + corner * np.cos(a), z + corner * np.sin(a)], 1)
        u, v = middles[(k + 1) % 4]
        b = (k + 1) * np.pi / 2
        end = np.array([u + corner * np.cos(b), v + corner * np.sin(b)])
        share = np.linspace(0, 1, side + 2)[1:-1, None]
        out += [arc_, arc_[-1] + (end - arc_[-1]) * share]
    return np.concatenate(out) + [0.0, up]


def build(variant: str) -> Companion:
    """Every part of the screen at rest; it is the same for everyone."""
    joints = Joints(neck=(0.0, 0.10, 0.66), hip=(0.0, 0.0, 0.10))
    me = Companion("monitor", variant, joints)
    me.add(*_frame(), *_panel(), *_back(), *_stand())
    housing = union(slab((0, 0.06, MIDDLE), (WIDE, 0.26, TALL), 0.14), egg((0, 0.30, MIDDLE), (0.78, 0.26, 0.52)))
    foot = slab((0, 0.04, 0.09), (0.56, 0.34, 0.09), 0.08)
    me.solids = {"head": housing, "body": foot}
    return me


def _frame() -> list[Part]:
    """The pearl frame, soft on both sides of its opening."""
    shell = pressed("frame", "head", "shell", [_box(WIDE, TALL, 0.20), _box(SEAL_WIDE, SEAL_TALL, 0.135)], 0.165, 0.050, at=-0.010, steps=5)
    # the light of the power button, and the small button itself
    r = 0.017
    light = drawn([(r, -0.01)], arch((r, 0.0), (0, r * 0.55), 6))
    facing = np.array([[1.0, 0, 0], [0, 0, -1.0], [0, 1.0, 0]])
    led = turned("light", "head", "light", light, seg=12, at=(0.90, FRONT + 0.001, MIDDLE - TALL + 0.052), matrix=facing, tolerance=0.001)
    return [shell, tube_of_light(led, np.tile([1.0, 0, 0], (len(led.verts), 1)))]


def _panel() -> list[Part]:
    """The glass, a little rounded, sunk in its dark seal."""
    glass = ball((0, BULGE - 0.086, MIDDLE), BULGE)
    seal = pressed("seal", "head", "seal", [_box(SEAL_WIDE + 0.03, SEAL_TALL + 0.03, 0.15, 7), _box(PANEL_WIDE - 0.012, PANEL_TALL - 0.012, PANEL_ROUND, 9)], 0.05, 0.016, at=-0.048, steps=2)
    panel = laid("panel", "head", "face", _box(PANEL_WIDE, PANEL_TALL, PANEL_ROUND, 9), glass, 0.0, rings=(1.0, 0.93, 0.80, 0.62, 0.42, 0.20))
    return [seal, panel]


def _back() -> list[Part]:
    """The housing: a soft shell, and the slots it breathes through."""
    box = slab((0, 0.195, MIDDLE + 0.012), (WIDE - 0.035, 0.115, TALL - 0.015), 0.10)
    dome = egg((0, 0.26, MIDDLE), (0.80, 0.30, 0.52))
    shape = melted(0.26, box, dome)
    out = [sculpted("housing", "head", "housing", shape, (-1.25, 0.06, 0.5), (1.25, 0.70, 2.25), 0.030, 1500, symmetric=True, behind=slab((0, 0.0, MIDDLE), (WIDE - 0.03, 0.13, TALL - 0.03), 0.05))]
    around = turn("z", 180)
    seen: Field = placed(shape, (0, 0, 0), around)
    for i in range(4):
        wide, up = (0.30, 0.36, 0.36, 0.30)[i], MIDDLE + 0.285 - 0.075 * i
        slot = patch("slot", "head", "seal", _box(wide, 0.017, 0.016, 5, 2, up), seen, 0.003, bevel=0.003, rings=(0.5,))
        out.append(moved(slot, around))
    return out


def _stand() -> list[Part]:
    """A silver neck rising from a round foot."""
    neck = drawn(
        [(0.31, 0.150), (0.255, 0.175), (0.205, 0.225), (0.178, 0.300), (0.168, 0.400), (0.168, 0.760)],
        arch((0.168, 0.765), (0, 0.80), 6)[1:],
    )
    foot = drawn(
        [(0.0, 0.022), (0.46, 0.022), (0.515, 0.030)],
        arch((0.565, 0.085), (0.515, 0.030), 8)[::-1],
        arch((0.565, 0.095), (0.49, 0.170), 10),
        [(0.30, 0.182), (0.0, 0.186)],
    )
    pad = drawn([(0.0, 0.0), (0.47, 0.0), (0.485, 0.010), (0.478, 0.030)])
    column = turned("neck", "body", "silver", smooth_line(neck, 60), seg=30, depth=0.86, at=(0, 0.10, 0), longest=0.10, tolerance=0.0012)
    disc = turned("foot", "body", "shell", foot, seg=48, depth=0.62, at=(0, 0.04, 0), longest=0.12)
    rubber = turned("pad", "body", "seal", pad, seg=32, depth=0.62, at=(0, 0.04, 0))
    return [column, disc, replace(rubber, tint=np.full(len(rubber.verts), 0.3))]
