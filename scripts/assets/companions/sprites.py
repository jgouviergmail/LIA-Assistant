"""The little spirits: one soft body that is also a head, two buds for hands, a tuft on top.

Mousse wears leaves, Lumo a curled stalk, LIA's own spirit a wisp. Each shape was read on its
drawing; the body is turned on a lathe, what stands on it is a cushion cut from its outline.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from . import ribbon
from .fields import (
    Array,
    Field,
    Outline,
    ease,
    egg,
    puffed,
    revolved,
    slope,
    smooth_line,
    turn,
    union,
)
from .parts import as_drawn, both, resting_on, sculpted, swept, turned
from .rig import BOARD_UNIT, Board, Companion, Joints

DEPTH = 0.88
# How far before its axis the body sets its feet.
AHEAD = -0.36
Points = Sequence[tuple[float, float]]


@dataclass(frozen=True)
class Tuft:
    """A cushion that stands on the head: its outline on the drawing, and how it is thick."""

    name: str
    material: str
    line: Points
    thick: float
    budget: int
    depth: float = 0.0
    # how far it bows, backwards at its ends, over its length
    bow: float = 0.0
    vein: Points | None = None
    twin: bool = False


@dataclass(frozen=True)
class Measures:
    """Pixels of the drawing (a board of 1000)."""

    centre: float
    ground: float
    body: Points  # half width, height, from the bottom up
    bud: tuple[float, float, float, float]  # distance from the axis, height, half width, half height
    foot: tuple[float, float, float, float] | None
    tufts: tuple[Tuft, ...]
    root: tuple[float, float]  # where the tufts are fixed
    bow: tuple[float, float, float, float] | None = None
    tails: str = ""
    bead: tuple[float, float, float, float] | None = None
    size: float = 1.0


MOSS = {
    "male": Measures(
        centre=499,
        ground=914,
        body=((0, 883), (70, 881), (130, 870), (190, 850), (268, 800), (316, 750), (346, 698), (363, 628), (368, 560), (362, 498), (350, 450), (328, 400), (295, 350), (245, 300), (178, 262), (120, 246), (60, 239), (0, 237)),
        bud=(384, 635, 48, 74),
        foot=(147, 888, 80, 43),
        tufts=(
            Tuft("leaf", "leaf", ((316, 280), (288, 258), (271, 222), (281, 190), (318, 158), (378, 137), (448, 129), (520, 130), (572, 134), (596, 129), (600, 146), (591, 184), (579, 215), (560, 250), (500, 262), (400, 272)), 0.17, 900, 0.0, 0.10, ((402, 262), (404, 235), (425, 200), (470, 168))),
            Tuft("sprout", "leaf", ((592, 258), (604, 225), (630, 197), (668, 180), (708, 174), (742, 177), (753, 190), (745, 199), (729, 204), (714, 222), (694, 247), (664, 268), (620, 272)), 0.085, 380, 0.02, 0.05),
        ),
        root=(520, 255),
    ),
    "female": Measures(
        centre=500,
        ground=934,
        body=((0, 915), (60, 914), (130, 902), (195, 876), (245, 838), (278, 785), (291, 730), (292, 680), (284, 620), (262, 560), (235, 500), (207, 440), (178, 380), (150, 325), (118, 282), (82, 255), (42, 242), (0, 238)),
        bud=(300, 664, 36, 63),
        foot=(104, 910, 70, 41),
        tufts=(
            Tuft("leaf", "leaf", ((425, 252), (385, 225), (350, 190), (333, 155), (340, 120), (370, 85), (420, 62), (480, 48), (550, 43), (610, 45), (640, 49), (643, 58), (625, 72), (604, 98), (592, 130), (590, 165), (580, 200), (566, 240), (500, 262)), 0.18, 950, 0.0, 0.08, ((470, 215), (468, 180), (490, 135), (545, 92))),
            Tuft("sprout", "leaf", ((570, 262), (582, 230), (608, 206), (650, 193), (695, 191), (728, 200), (734, 210), (722, 217), (700, 225), (680, 245), (655, 262), (625, 277), (595, 280)), 0.08, 380, 0.02, 0.05),
        ),
        root=(500, 255),
        bow=(494, 206, 136, 62),
        tails="notched",
        size=0.94,
    ),
}

_STALK_M = ((447, 268), (449, 232), (465, 200), (492, 174), (530, 155), (574, 145), (601, 150), (610, 162), (601, 169), (585, 174), (573, 192), (567, 218), (567, 245), (566, 290), (505, 300), (455, 292))
_SEPAL_M = ((300, 282), (300, 262), (318, 252), (345, 254), (375, 243), (410, 234), (442, 239), (464, 256), (470, 282), (440, 290), (400, 290), (365, 299), (335, 308), (312, 303))
_STALK_F = ((448, 200), (462, 145), (490, 100), (530, 68), (570, 49), (598, 45), (603, 53), (590, 65), (573, 92), (564, 126), (561, 165), (566, 240), (505, 262), (446, 240))
_SEPAL_F = ((362, 300), (335, 278), (314, 245), (313, 210), (330, 176), (360, 155), (398, 146), (434, 147), (462, 165), (474, 210), (452, 250), (410, 275))
LUMEN = {
    "male": Measures(
        centre=506,
        ground=897,
        body=((0, 858), (60, 857), (140, 847), (215, 822), (275, 785), (318, 740), (346, 690), (362, 625), (366, 562), (360, 515), (343, 460), (310, 402), (260, 350), (200, 312), (130, 288), (70, 279), (0, 277)),
        bud=(386, 655, 49, 71),
        foot=(138, 873, 75, 41),
        tufts=(Tuft("stalk", "gold", _STALK_M, 0.15, 620, 0.0, 0.05), Tuft("sepal", "gold", _SEPAL_M, 0.10, 420, -0.05, 0.10, None, True)),
        root=(506, 285),
        bead=(0, 796, 25, 28),
    ),
    "female": Measures(
        centre=500,
        ground=916,
        body=((0, 890), (60, 889), (145, 862), (226, 805), (269, 752), (292, 700), (298, 650), (293, 590), (279, 540), (261, 495), (236, 447), (208, 400), (178, 352), (141, 300), (105, 262), (60, 240), (0, 232)),
        bud=(303, 644, 36, 58),
        foot=(120, 891, 64, 40),
        tufts=(Tuft("stalk", "gold", _STALK_F, 0.13, 620, 0.06, 0.04), Tuft("sepal", "gold", _SEPAL_F, 0.13, 460, 0.10, 0.05, None, True)),
        root=(500, 250),
        bow=(504, 213, 154, 66),
        tails="notched",
        bead=(0, 796, 25, 31),
        size=0.94,
    ),
}
SPIRIT = {
    "male": Measures(
        centre=500,
        ground=897,
        body=((0, 897), (120, 896), (200, 888), (272, 858), (318, 812), (343, 760), (352, 700), (351, 640), (345, 580), (335, 525), (318, 470), (290, 415), (250, 365), (200, 322), (140, 292), (80, 277), (0, 272)),
        bud=(364, 623, 42, 82),
        foot=None,
        tufts=(Tuft("wisp", "pearl", ((418, 292), (420, 262), (440, 228), (475, 200), (525, 183), (590, 175), (655, 179), (708, 191), (730, 202), (734, 217), (716, 225), (690, 229), (666, 240), (650, 258), (640, 290), (590, 306), (490, 308)), 0.17, 820, 0.0, 0.10),),
        root=(530, 285),
    ),
    "female": Measures(
        centre=497,
        ground=923,
        body=((0, 923), (80, 921), (150, 900), (218, 850), (262, 800), (281, 758), (288, 715), (286, 660), (277, 605), (258, 550), (234, 500), (209, 450), (182, 400), (152, 350), (120, 310), (80, 285), (40, 275), (0, 272)),
        bud=(293, 640, 45, 82),
        foot=None,
        tufts=(
            Tuft("ear", "pearl", ((405, 330), (372, 275), (343, 228), (339, 180), (355, 135), (393, 97), (440, 72), (484, 58), (503, 63), (502, 95), (494, 140), (491, 190), (496, 250), (480, 320)), 0.15, 760, 0.04, 0.04),
            Tuft("wisp", "pearl", ((486, 300), (492, 235), (506, 196), (540, 168), (590, 155), (632, 163), (663, 187), (682, 216), (678, 231), (655, 229), (630, 245), (610, 275), (598, 320)), 0.12, 560, -0.02, 0.04),
        ),
        root=(500, 285),
        bow=(502, 256, 165, 78),
        tails="pointed",
        size=0.94,
    ),
}


def _standing(b: Board, tuft: Tuft) -> Field:
    """The cushion of a tuft, bowed backwards away from its middle."""
    line = smooth_line([(b.x(x), b.z(y)) for x, y in tuft.line], 130, closed=True)
    shape = puffed(line, tuft.thick)
    middle, reach = float(line[:, 0].mean()), float(np.ptp(line[:, 0])) / 2

    def out(p: Array) -> Array:
        far = (p[:, 0] - middle) / reach
        q = np.stack([p[:, 0], p[:, 1] - tuft.depth - tuft.bow * far * far, p[:, 2]], 1)
        return shape(q)

    return out


def build(name: str, m: Measures, female: bool) -> Companion:
    """Every part of one little spirit at rest."""
    b = Board(m.centre, m.ground, BOARD_UNIT / m.size)
    profile = smooth_line(b.ring(m.body), 150)
    profile[0, 0] = profile[-1, 0] = 0.0
    body = revolved(Outline(profile), DEPTH)
    fx, fy, fw, fh = m.bud
    bud_at = np.array([b.s(fx), -0.02, b.z(fy)])
    bud = np.array([b.s(fw), b.s(fw) * 1.15, b.s(fh)])
    aside = turn("y", 9)
    root = (b.x(m.root[0]), 0.0, b.z(m.root[1]))
    step = np.array([0.085, 0, -0.045])
    joints = Joints(
        neck=None,
        hip=None if m.foot is None else (b.s(m.foot[0]), -0.04, b.z(m.foot[1] - m.foot[3] * 1.6)),
        foot=None if m.foot is None else (b.s(m.foot[0]), AHEAD * 0.7, 0.0),
        shoulder=tuple(bud_at - step * 0.6 + [0, 0, 0.05]),
        elbow=tuple(bud_at + step * 0.4),
        wrist=tuple(bud_at + step * 1.2),
        tip=tuple(bud_at + step * 2.0),
        extra=(root, (root[0], 0.0, root[2] + 0.25)),
        bow=None if m.bow is None else ((b.x(m.bow[0]), -0.1, b.z(m.bow[1])), (b.x(m.bow[0]), -0.1, b.z(m.bow[1]) + 0.2)),
    )
    me = Companion(name, "female" if female else "male", joints)
    top = float(profile[:, 1].max())
    me.add(turned("body", "head", "face", profile, seg=72, depth=DEPTH, longest=0.085, tolerance=0.0016, tint=lambda p: 0.40 * ease(p[:, 2], top * 0.40, 0.0)))

    globe = smooth_line([(0, -1), (0.55, -0.86), (0.92, -0.42), (1, 0), (0.90, 0.46), (0.52, 0.88), (0, 1)], 60)
    me.add(both(turned("bud", "arm.L", "skin", globe, seg=32, warp=lambda p: p * bud, matrix=aside, at=bud_at, tolerance=0.003)))
    if m.foot is not None:
        x, y, w, h = m.foot
        size = np.array([b.s(w), b.s(w) * 1.28, b.s(h)])

        def flat(p: Array) -> Array:
            q = p * size
            return np.stack([q[:, 0], q[:, 1], np.where(q[:, 2] < 0, q[:, 2] * 0.92, q[:, 2])], 1)

        me.add(both(turned("foot", "foot.L", "limb", globe, seg=32, warp=flat, at=(b.s(x), AHEAD, b.s(h) * 0.92), tolerance=0.003)))

    stands: list[Field] = []
    for tuft in m.tufts:
        shape = _standing(b, tuft)
        points = np.array([(b.x(x), b.z(y)) for x, y in tuft.line])
        low, high = points.min(axis=0) - 0.05, points.max(axis=0) + 0.05
        deep = tuft.thick + abs(tuft.depth) + tuft.bow + 0.05
        box = ((low[0], -deep, low[1]), (high[0], deep, high[1]))
        part = sculpted(tuft.name, "extra", tuft.material, shape, *box, 0.020, tuft.budget, behind=body)
        me.add(both(part) if tuft.twin else part)
        stands.append(shape)
        if tuft.vein is not None:
            line = smooth_line([(b.x(x), b.z(y)) for x, y in tuft.vein], 16)
            on = resting_on(shape, line)
            fine = np.sin(np.linspace(0.15, 0.95, 16) * np.pi) ** 0.6
            me.add(swept(f"{tuft.name}-vein", "extra", "vein", on, 0.012 * fine + 0.002, 0.007 * fine + 0.001, up=slope(shape, on), sides=6, caps=1))
    if m.bead is not None:
        x, y, w, h = m.bead
        at = as_drawn(body, b.s(x), b.z(y))
        size_b = np.array([b.s(w), 0.050, b.s(h)])
        me.add(turned("bead", "head", "bead", globe, seg=20, warp=lambda p: p * size_b, at=at, matrix=turn("x", -_back(body, at)), tolerance=0.006))
    if m.bow is not None:
        x, y, w, h = m.bow
        # it leans as the front of the head does, so that its tails fall on it
        at = as_drawn(union(body, *stands), b.x(x), b.z(y))
        back = 0.8 * _back(body, as_drawn(body, b.x(x), b.z(y) - b.s(h) * 0.7))
        tall = b.s(h) / np.cos(np.radians(back))
        lean = turn("x", -back)
        # it comes forward until the ends of its tails lie on the head instead of sinking in it
        ends = np.array([(k * b.s(w), 0.0, -j * tall) for k in (0.30, 0.38) for j in (0.55, 0.95)]) @ lean.T
        while (body(at + ends) < 0.02).any():
            at = at + [0, -0.01, 0]
        me.add(*ribbon.bow("bow", at + [0, -0.02, 0], b.s(w), tall, tails=m.tails, droop=0.10, lean=lean))
    me.solids = {"head": union(body, egg((root[0], 0, root[2] + 0.12), (0.32, 0.20, 0.22)))}
    if m.foot is not None:
        x, y, w, h = m.foot
        me.solids["foot.L"] = egg((b.s(x), AHEAD, b.s(h) * 0.92), (b.s(w), b.s(w) * 1.28, b.s(h)))
    return me



def _back(body: Field, at: Array) -> float:
    """How far back the surface leans at this point, in degrees: 0 for a wall that faces us."""
    out = slope(body, at[None, :])[0]
    return float(np.degrees(np.arctan2(out[2], -out[1])))
