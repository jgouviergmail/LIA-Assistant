"""Boulon: an enamelled bell of a robot under a riveted bronze dome, wound up by a key.

Every part is turned on a lathe, pressed in a plate or laid on the bell, as the real toy would
be. The two versions share every shape; their measures come from their own drawing.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import ribbon
from .fields import (
    Array,
    Field,
    Outline,
    aimed,
    arch,
    ball,
    drawn,
    ease,
    egg,
    evenly,
    revolved,
    rounded,
    slope,
    smooth_line,
    union,
)
from .parts import Part, both, laid, pressed, resting_on, swept, turned
from .rig import BOARD_UNIT, Board, Companion, Joints

DEPTH, DOME_DEPTH = 0.86, 0.92
# The tips of the shoes stand nearer to the viewer, lower on the drawing (943) than the ground
# under the axis of the body.
GROUND = 925


@dataclass(frozen=True)
class Measures:
    """Pixels of the drawing (a board of 1000)."""

    centre: float
    body: tuple[tuple[float, float], ...]
    brim: tuple[tuple[float, float], ...]
    dome: tuple[tuple[float, float], tuple[float, float]]
    rivets: tuple[float, float, float]  # distance from the axis, height, radius
    plate: tuple[tuple[float, float, float], ...]  # half width, height, rounding
    ear: tuple[float, float, float, float]  # height, radius, where it starts and ends
    button: float
    collar: str
    shoulder: tuple[float, float]
    elbow: tuple[float, float]
    wrist: tuple[float, float]
    hand: tuple[float, float, float]
    thumb: tuple[float, float, float]
    sleeve: tuple[float, float, float]
    cuff: tuple[float, float]
    rosette: tuple[float, float, float]
    foot: tuple[float, float, float, float]  # distance from the axis, half width, dome top, sole top
    key: tuple[tuple[float, float], tuple[float, float], float, float]  # two lobes, radius, hole
    shaft: tuple[tuple[float, float], tuple[float, float]]
    pin: tuple[float, float, float]


MALE = Measures(
    centre=497,
    body=((318, 814), (342, 808), (354, 792), (356, 772), (350, 700), (339, 620), (326, 550), (307, 440), (290, 352), (274, 300), (253, 263), (222, 243), (195, 240)),
    brim=((222, 250), (230, 247), (231, 240), (207, 223), (183, 211), (187, 206), (187, 198), (180, 194), (162, 191)),
    dome=((154, 192), (0, 88)),
    rivets=(167, 182, 13.5),
    plate=((205, 303, 56), (243, 636, 62)),
    ear=(460, 86, 284, 375),
    button=50,
    collar="gilt",
    shoulder=(163, 572),
    elbow=(112, 655),
    wrist=(99, 694),
    hand=(98, 735, 57),
    thumb=(149, 735, 20),
    sleeve=(31, 45, 45),
    cuff=(36, 39),
    rosette=(222, 728, 47),
    foot=(198, 111, 833, 903),
    key=((818, 206), (905, 308), 72, 34),
    shaft=((756, 347), (849, 275)),
    pin=(849, 275, 19),
)
FEMALE = Measures(
    centre=498,
    body=((250, 822), (272, 817), (284, 802), (286, 782), (281, 720), (271, 640), (259, 570), (238, 440), (217, 350), (199, 300), (184, 275), (165, 265), (150, 264)),
    brim=((176, 277), (184, 274), (187, 268), (184, 261), (179, 259), (182, 254), (182, 247), (174, 242), (166, 240)),
    dome=((160, 242), (0, 138)),
    rivets=(165, 232, 12.5),
    plate=((170, 311, 66), (194, 624, 72)),
    ear=(497, 79, 214, 290),
    button=44,
    collar="bronze",
    shoulder=(228, 610),
    elbow=(199, 667),
    wrist=(187, 740),
    hand=(184, 771, 37),
    thumb=(214, 776, 10),
    sleeve=(26, 37, 37),
    cuff=(38, 43),
    rosette=(168, 720, 39),
    foot=(148, 100, 845, 904),
    key=((802, 323), (869, 412), 61, 26),
    shaft=((708, 388), (828, 380)),
    pin=(828, 380, 15),
)


def _side(b: Board, pixel: tuple[float, float], y: float = 0.0) -> Array:
    """A point of the viewer's left of the drawing, on the viewer's right."""
    return np.array([abs(b.x(pixel[0])), y, b.z(pixel[1])])


def _bump(radius: float, high: float, foot: float = 0.0, count: int = 10) -> Array:
    """The profile of a round head: a short collar, then its dome."""
    return drawn([(radius, -foot)], arch((radius, 0.0), (0.0, high), count))


def _stud(name: str, surface: Field, flat: tuple[float, float], radius: float, high: float) -> Part:
    """A round head on the front of a surface, standing along its normal."""
    at = resting_on(surface, np.array([flat]))
    out = slope(surface, at)[0]
    profile = _bump(radius, high, 0.02)
    return turned(name, "head", "gilt", profile, seg=9, at=at[0] - out * 0.002, matrix=aimed(out), tolerance=0.002)


def build(variant: str) -> Companion:
    """Every part of Boulon at rest."""
    m = MALE if variant == "male" else FEMALE
    b = Board(m.centre, GROUND, BOARD_UNIT / 0.94)
    flank = smooth_line(b.ring(m.body), 130)
    body_line = drawn([(0, flank[0, 1])], flank, [(0, flank[-1, 1])])
    body = revolved(Outline(body_line), DEPTH)
    start, end = b.ring(m.dome)
    brim_line = rounded(b.ring(m.brim), [0, *[b.s(4.5)] * (len(m.brim) - 2), 0], 7)[6:-6]
    bowl_line = drawn([(start[0], start[1] - 0.03)], arch(start, end, 60))
    dome = union(
        revolved(Outline(drawn([(0, brim_line[0, 1])], brim_line, [(0, brim_line[-1, 1])])), DOME_DEPTH),
        revolved(Outline(drawn([(0, bowl_line[0, 1])], bowl_line)), DOME_DEPTH),
    )
    low = float(flank[0, 1])

    (w1, h1, r1), (w2, h2, r2) = m.plate
    corners = [(b.s(w2), b.z(h2)), (b.s(w1), b.z(h1)), (-b.s(w1), b.z(h1)), (-b.s(w2), b.z(h2))]
    window = evenly(rounded(corners, [b.s(r2), b.s(r1), b.s(r1), b.s(r2)], 16), 76, closed=True)
    bead = resting_on(body, window)
    bead_out = slope(body, bead)

    joints = Joints(
        neck=None,
        hip=(b.s(m.foot[0]), 0.0, low + 0.10),
        foot=(b.s(m.foot[0]), -0.05, 0.0),
        shoulder=tuple(_side(b, m.shoulder)),
        elbow=tuple(_side(b, m.elbow)),
        wrist=tuple(_side(b, m.wrist)),
        tip=(abs(b.x(m.hand[0])), 0.0, b.z(m.hand[1] + m.hand[2])),
        extra=(tuple(b.at(*m.shaft[0], 0.02)), tuple(b.at(*m.shaft[1], 0.02))),
        bow=((0.0, 0.0, b.z(140)), (0.0, 0.0, b.z(60))) if variant == "female" else None,
    )
    me = Companion("boulon", variant, joints)
    me.add(
        turned("bell", "head", "enamel", body_line, seg=52, depth=DEPTH, longest=0.085, tint=lambda p: ease(p[:, 2], 1.0, 0.35) * 0.45, behind=dome),
        laid("plate", "head", "face", window, body, 0.006, tint=lambda p: 0.35 * ease(np.abs(p[:, 0]), 0.45, 0.75)),
        swept("bead", "head", "enamel", bead + bead_out * 0.004, b.s(8), b.s(8), up=bead_out, sides=6, closed=True),
        turned("brim", "head", "bronze", brim_line, seg=44, depth=DOME_DEPTH),
        turned("dome", "head", "bronze", bowl_line, seg=40, depth=DOME_DEPTH, longest=0.07),
    )
    if variant == "male":
        neck = [(b.s(48), b.z(104)), (b.s(40), b.z(95)), (b.s(33), b.z(90))]
        knob = smooth_line([(b.s(26), b.z(93)), (b.s(41), b.z(88)), (b.s(45), b.z(75)), (b.s(38), b.z(59)), (b.s(20), b.z(51)), (0, b.z(49))], 40)
        me.add(turned("knob-neck", "head", "shadow", neck, seg=20), turned("knob", "head", "bronze", knob, seg=24))
        for px, py in ((194, 334), (229, 598)):
            me.add(both(_stud("stud", body, (b.s(px), b.z(py)), b.s(7), b.s(8))))
    else:
        me.add(*ribbon.bow("bow", (0.0, -0.02, b.z(117)), b.s(224), b.s(114), hollow=0.07))
        me.add(both(_stud("stud", body, (b.s(168), b.z(800)), b.s(8.5), b.s(8))))

    far, high, size = (b.s(m.rivets[0]), b.z(m.rivets[1]), b.s(m.rivets[2]))
    head = drawn([(size * 0.86, -size * 0.9), (size, -size * 0.25)], arch((size, 0.0), (0.0, size), 8))
    for i in range(9):
        a = 2 * np.pi * (i / 9) - np.pi / 2
        out = np.array([np.cos(a), np.sin(a), 0.22])
        me.add(turned("rivet", "head", "gilt", head, seg=10, at=(far * out[0], far * out[1] * DOME_DEPTH, high), matrix=aimed(out), tolerance=0.002))

    me.add(*_ears(b, m, body), *_arms(b, m), *_rosettes(b, m, body), *_feet(b, m, low), *_key(b, m))
    ornament = ball((0, 0, b.z(105)), 0.2) if variant == "female" else ball((0, 0, b.z(72)), 0.12)
    me.solids = {
        "head": union(body, dome, _ear_solid(b, m), ornament),
        "foot.L": egg((b.s(m.foot[0]), -0.06, 0.10), (b.s(m.foot[1]) * 1.08, 0.40, 0.21)),
    }
    return me


# --------------------------------------------------------------------------- ears


def _ear_profile(b: Board, m: Measures) -> Array:
    _, radius, start, end = m.ear
    r, x0, x1 = b.s(radius), b.s(start), b.s(end)
    u = (x1 - x0) / 91
    points = [(r * 0.86, x0 + 2 * u), (r * 0.88, x0 + 12 * u), (r * 0.95, x0 + 14 * u), (r * 0.99, x0 + 17 * u), (r * 0.985, x0 + 36 * u), (r * 0.955, x0 + 66 * u), (r * 0.80, x1 - 3 * u), (r * 0.655, x1 + 2 * u), (r * 0.60, x1 - 7 * u), (0, x1 - 7 * u)]
    return rounded(points, [0, 0.004, 0.008, 0.012, 0.03, 0.07, 0.03, 0.012, 0.008, 0], 8)[7:]


def _ear_solid(b: Board, m: Measures) -> Field:
    line = _ear_profile(b, m)
    outline = Outline(drawn([(0, line[0, 1])], line))
    centre = np.array([0.0, 0.0, b.z(m.ear[0])])

    def field(p: Array) -> Array:
        q = p - centre
        return outline(np.hypot(q[:, 1], q[:, 2]), np.abs(q[:, 0]))

    return field


def _ears(b: Board, m: Measures, body: Field) -> list[Part]:
    high, _, _, end = m.ear
    x1, z = b.s(end), b.z(high)
    sideways = aimed((1, 0, 0), (0, 0, 1))
    r = b.s(m.button)
    button = drawn([(r * 1.02, -b.s(10))], arch((r * 1.04, b.s(2)), (r * 0.90, b.s(8)), 5), [(r * 0.86, b.s(5))], arch((r * 0.84, b.s(4)), (0, b.s(20)), 12))
    drum = turned("ear", "head", "bronze", _ear_profile(b, m), seg=32, at=(0, 0, z), matrix=sideways, behind=body)
    # the collar stands just out of the flank of the bell, wherever it is at that height
    across = np.linspace(0.3, 1.2, 1800)
    flank = across[np.argmax(body(np.stack([across, np.zeros(1800), np.full(1800, z)], 1)) > 0)]
    wide, near = b.s(m.ear[1]), float(flank) + 0.004
    collar = rounded([(wide * 0.96, near - 0.06), (wide * 1.015, near - 0.04), (wide * 1.015, near + 0.026), (wide * 0.93, near + 0.032)], [0, 0.01, 0.014, 0], 5)[4:-4]
    return (
        both(drum)
        + both(turned("ear-collar", "head", m.collar, collar, seg=28, at=(0, 0, z), matrix=sideways, behind=body))
        + both(turned("ear-button", "head", "gilt", button, seg=20, at=(x1 - b.s(7), 0, z), matrix=sideways))
    )


# --------------------------------------------------------------------------- arms


def _arms(b: Board, m: Measures) -> list[Part]:
    s, e, w = (_side(b, p) for p in (m.shoulder, m.elbow, m.wrist))
    r0, r1, r2 = (b.s(v) for v in m.sleeve)
    c0, c1 = (b.s(v) for v in m.cuff)
    long, ahead = float(np.linalg.norm(e - s)), (e - s) / np.linalg.norm(e - s)
    short, down = float(np.linalg.norm(w - e)), (w - e) / np.linalg.norm(w - e)
    out: list[Part] = []
    # an armoured sleeve shaped like a bullet, closed by a rolled edge
    flank = smooth_line([(0, -r0 * 0.60), (r0 * 0.55, -r0 * 0.36), (r0, long * 0.14), (r1 * 0.97, long * 0.44), (r1, long * 0.74), (r2, long - 0.020)], 60)
    roll = rounded([(r2, long - 0.020), (r2 * 1.02, long - 0.004), (r2 * 0.90, long + 0.004), (r2 * 0.78, long - 0.02)], [0, 0.010, 0.008, 0], 5)[5:-4]
    out += both(turned("sleeve", "arm.L", "bronze", drawn(flank, roll), seg=22, at=s, matrix=aimed(ahead)))
    # the joint: a dark ball, then two rings one can turn
    joint = r2 * 0.80
    round_ = drawn(arch((joint, 0), (0, -joint), 8)[::-1], arch((joint, 0), (0, joint), 8)[1:])
    out += both(turned("elbow", "forearm.L", "shadow", round_, seg=14, at=e, matrix=aimed(ahead), tolerance=0.004))
    k = short / 0.11
    cuff = rounded([(c0 * 0.80, 0.004), (c0 * 0.97, 0.010 * k), (c0 * 0.99, 0.030 * k), (c0 * 0.86, 0.040 * k), (c0 * 0.90, 0.047 * k), (c1, 0.056 * k), (c1 * 1.01, short - 0.012), (c1 * 0.86, short + 0.004)], [0, 0.010, 0.010, 0.004, 0.004, 0.010, 0.014, 0], 5)[4:-4]
    out += both(turned("cuff", "forearm.L", "bronze", cuff, seg=22, at=e, matrix=aimed(down)))
    palm_at, r = _side(b, m.hand[:2]), b.s(m.hand[2])
    globe = drawn(arch((r, 0), (0, -r), 16)[::-1], arch((r, 0), (0, r * 0.98), 16)[1:])
    out += both(turned("hand", "hand.L", "bronze", globe, seg=26, at=palm_at, tolerance=0.003))
    # the thumb stands before the palm, on the side of the body
    tr = b.s(m.thumb[2])
    thumb_at = _side(b, m.thumb[:2], -r * 0.42)
    away = (thumb_at - palm_at) / np.linalg.norm(thumb_at - palm_at)
    thumb = drawn([(tr * 0.92, -tr * 1.3), (tr, -tr * 0.2)], arch((tr, 0), (0, tr), 9))
    out += both(turned("thumb", "hand.L", "bronze", thumb, seg=14, at=thumb_at, matrix=aimed(away)))
    # the thumb turns in a socket
    edge = np.sqrt(max(r * r - (1.34 * tr) ** 2, 0))
    socket = rounded([(tr * 1.46, edge - 0.02), (tr * 1.42, edge + 0.010), (tr * 1.12, edge + 0.014), (tr * 1.04, edge - 0.01)], [0, 0.008, 0.006, 0], 4)[3:-3]
    out += both(turned("socket", "hand.L", "bronze", socket, seg=18, at=palm_at, matrix=aimed(away)))
    cap = np.array([0.90, -0.28, 0.32])
    cap /= np.linalg.norm(cap)
    k = b.s(m.hand[2] / 57)
    disc = drawn([(25 * k, -0.02)], arch((25 * k, 2 * k), (19 * k, 7 * k), 4), [(17 * k, 5 * k)], arch((16 * k, 4 * k), (0, 9 * k), 6))
    out += both(turned("hand-cap", "hand.L", "gilt", disc, seg=16, at=palm_at + cap * r * 0.965, matrix=aimed(cap)))
    return out


# --------------------------------------------------------------------------- rosettes, feet, key


def _rosettes(b: Board, m: Measures, body: Field) -> list[Part]:
    px, py, radius = m.rosette
    at = resting_on(body, np.array([(b.s(px), b.z(py))]))
    out = slope(body, at)[0] * [0.72, 1, 1]
    matrix = aimed(out / np.linalg.norm(out))
    r = b.s(radius)
    ring = rounded([(r * 0.99, -0.06), (r, 0.016), (r * 0.80, 0.030), (r * 0.63, 0.017), (r * 0.50, 0.017)], [0, 0.011, 0.018, 0.008, 0], 6)[5:-5]
    heart = drawn([(r * 0.56, 0.008)], arch((r * 0.56, 0.014), (0, 0.014 + r * 0.42), 12))
    return both(turned("rosette", "head", "bronze", ring, seg=26, at=at[0], matrix=matrix)) + both(
        turned("rosette-heart", "head", "bronze", heart, seg=18, at=at[0], matrix=matrix)
    )


def _oval(p: Array) -> Array:
    """A shoe is longer than it is wide, and longer before the ankle than behind it."""
    q = p.copy()
    q[:, 1] = np.where(p[:, 1] < 0, p[:, 1] * 1.25, p[:, 1] * 1.12)
    return q


def _feet(b: Board, m: Measures, low: float) -> list[Part]:
    far, half, dome_top, sole_top = m.foot
    x, w = b.s(far), b.s(half)
    z0, z1 = b.z(sole_top), b.z(dome_top)
    at = (x, -0.06, 0.0)
    sole = rounded([(0, 0), (w * 1.07, 0), (w * 1.095, z0 * 0.30), (w * 1.07, z0 * 0.66), (w * 1.02, z0 * 0.74), (w * 1.02, z0 * 0.93), (w * 0.90, z0)], [0, 0.014, 0.014, 0.010, 0.005, 0.008, 0], 6)[5:-5]
    shoe = smooth_line([(w * 0.985, z0 - 0.012), (w * 0.992, z0 + (z1 - z0) * 0.14), (w * 0.93, z0 + (z1 - z0) * 0.45), (w * 0.73, z0 + (z1 - z0) * 0.80), (w * 0.40, z1 - 0.004), (0, z1)], 60)
    ankle = rounded([(w * 0.70, z1 - 0.075), (w * 0.70, z1 + 0.004), (w * 0.62, z1 + 0.012), (w * 0.60, z1 + 0.03), (w * 0.64, low + 0.02), (w * 0.55, low + 0.10)], [0, 0.012, 0.006, 0.01, 0.01, 0], 5)[4:-4]
    return (
        both(turned("sole", "foot.L", "bronze", sole, seg=28, at=at, warp=_oval))
        + both(turned("shoe", "foot.L", "bronze", shoe, seg=28, tolerance=0.003, at=at, warp=_oval))
        + both(turned("ankle", "foot.L", "shadow", ankle, seg=18, at=(x, -0.01, 0)))
    )


def _key(b: Board, m: Measures) -> list[Part]:
    (ax, ay), (bx, by), radius, hole = m.key
    one, two = np.array([b.x(ax), b.z(ay)]), np.array([b.x(bx), b.z(by)])
    heart = np.array([b.x(m.pin[0]), b.z(m.pin[1])])
    pin = b.s(m.pin[2])
    outline = _key_outline(one, two, heart, b.s(radius), pin * 2.1)
    around = np.arange(20) * 2 * np.pi / 20
    circle = b.s(hole) * np.stack([np.cos(around), np.sin(around)], 1)
    start, end = b.at(*m.shaft[0], 0.02), b.at(*m.shaft[1], 0.02)
    reach = float(np.linalg.norm(end - start))
    d = (end - start) / reach
    # four thick washers on the shaft
    coil, thick = b.s(0.31 * radius), reach * 0.86 / 4
    washers = []
    for i in range(4):
        z = i * thick - 0.02
        washers += [(coil * 0.80, z + thick * 0.02), (coil * 0.99, z + thick * 0.16), (coil, z + thick * 0.72), (coil * 0.80, z + thick * 0.90)]
    shaft = rounded(washers, [0, *[0.012] * (len(washers) - 2), 0], 4)[3:-3]
    head = drawn([(pin * 1.15, -0.01), (pin * 1.15, 0.006)], arch((pin, 0.010), (0, pin * 0.9), 9))
    return [
        pressed("key", "extra", "brass", [outline, one + circle, two + circle], b.s(13), b.s(7), at=0.02, steps=2),
        turned("key-pin", "extra", "gilt", head, seg=16, at=(heart[0], 0.02 - b.s(13), heart[1]), matrix=aimed((0, -1, 0))),
        turned("key-shaft", "extra", "gilt", shaft, seg=16, at=start, matrix=aimed(d), tolerance=0.003),
    ]


def _key_outline(one: Array, two: Array, heart: Array, radius: float, waist: float) -> Array:
    """The edge of two discs melted into the plate that holds them, found ray by ray."""

    def shape(q: Array) -> Array:
        a = np.linalg.norm(q - one, axis=1) - radius
        c = np.linalg.norm(q - two, axis=1) - radius
        e = np.linalg.norm(q - (0.72 * heart + 0.28 * (one + two) / 2), axis=1) - waist
        k = radius * 0.5

        def join(u: Array, v: Array) -> Array:
            h = np.maximum(k - np.abs(u - v), 0) / k
            return np.minimum(u, v) - h**3 * k / 6

        return join(join(a, e), c)

    middle = (one + two) / 2
    angle = np.arange(120) * 2 * np.pi / 120
    way = np.stack([np.cos(angle), np.sin(angle)], 1)
    steps = np.linspace(0, 3.4 * radius, 400)
    inside = np.stack([shape(middle + way * k) <= 0 for k in steps])
    last = len(steps) - 1 - np.argmax(inside[::-1], axis=0)
    low, high = steps[last], steps[np.minimum(last + 1, len(steps) - 1)]
    for _ in range(20):
        half = (low + high) / 2
        within = shape(middle + way * half[:, None]) <= 0
        low, high = np.where(within, half, low), np.where(within, high, half)
    return evenly(smooth_line(middle + way * low[:, None], 400, closed=True), 64, closed=True)
