"""Oscar, the butler: a tailcoat, a cream waistcoat, white gloves, and hair combed lock by lock.

The two versions share their tailor; each has its own measures and its own hairdresser. Points
are read on the drawings, as pixels of a board of 1000.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

import numpy as np

from . import ribbon
from .fields import (
    Array,
    Field,
    Outline,
    aimed,
    arch,
    ball,
    carved,
    common,
    drawn,
    ease,
    egg,
    evenly,
    grown,
    melted,
    pebble,
    placed,
    revolved,
    rod,
    rounded,
    slope,
    smooth_line,
    turn,
    union,
)
from .hair import Lock, around, coiled, combed, combed_down, crown_of_rolls, from_crop, gathered, hairy
from .parts import Part, as_drawn, both, draped, moved, pressed, resting_on, sculpted, swept, turned
from .rig import BOARD_UNIT, Board, Companion, Joints
from .tailor import Torso, behind, coat, patch, seen_edge

Points = Sequence[tuple[float, float]]
HEAD_DEPTH, TORSO_DEPTH = 0.92, 0.80
CHEST = 0.966  # the chest stands 0.34 before the axis: the drawing shows it that much larger
EYE_LEVEL = 1.31


@dataclass(frozen=True)
class Measures:
    """Pixels of the drawing (a board of 1000); half widths are taken from the axis."""

    centre: float
    ground: float
    skull: Points  # half width, height, from the chin up
    nose: tuple[float, float, float, float]
    ear: tuple[float, float, float, float]
    blush: tuple[tuple[float, float], tuple[float, float]]
    torso: Points  # half width, height, from the hem up
    opening: Points  # half width of the coat's opening, height, from the collar down
    hem: Points  # the lower edge of the waistcoat, from the viewer's left
    tie: tuple[float, float, float, float]
    buttons: tuple[float, ...]
    stud: float
    coat_button: tuple[float, float]
    lapel: Points
    collar: Points
    pocket: Points
    sleeve: tuple[tuple[float, float], tuple[float, float], tuple[float, float]]  # shoulder, elbow, wrist
    sleeve_width: tuple[float, float, float]
    glove: tuple[float, float, float]  # its middle, its size
    leg: tuple[float, float, float, float]  # distance from the axis, half width, top, cuff
    thigh: float  # half width of a leg under the coat
    shoe: tuple[float, float]  # its size, and how far it turns outwards
    hair: Callable[[Board, Field], tuple[Field, list[Part]]]


# --------------------------------------------------------------------------- hair


def _lumps(b: Board, c: Callable[[Points], Points]) -> Callable[..., Field]:
    def lump(x: float, y: float, w: float, h: float, depth: float, at: float) -> Field:
        px, py = c([(x, y)])[0]
        return egg((b.x(px), at, b.z(py)), (b.s(w / 3), depth, b.s(h / 3)))

    return lump


def _cap(b: Board, volume: Field, skull: Field, top: float) -> Part:
    """The hair under the locks: only its shade is seen."""
    low, high = (-0.82, -0.75, b.z(520)), (0.82, 0.80, b.z(top))
    return sculpted("cap", "head", "hair", volume, low, high, 0.026, 1300, tint=lambda p: np.full(len(p), 0.24), behind=grown(skull, -0.03))


def _his_hair(b: Board, skull: Field) -> tuple[Field, list[Part]]:
    c = from_crop(210, 30)
    lump = _lumps(b, c)
    masses = [
        lump(880, 420, 320, 330, 0.46, 0.09),
        lump(860, 640, 600, 410, 0.55, 0.13),
        lump(352, 760, 135, 290, 0.34, 0.10),
        lump(1408, 750, 130, 320, 0.34, 0.10),
        egg((0, 0.16, b.z(345)), (0.55, 0.43, 0.46)),
    ]
    face = c([(960, 508), (900, 474), (820, 447), (720, 436), (620, 442), (535, 470), (470, 512), (430, 572), (400, 650), (365, 760), (335, 860), (305, 980), (270, 1110), (215, 1250), (200, 1600), (860, 1900), (1520, 1600), (1500, 1250), (1470, 1100), (1456, 960), (1440, 850), (1410, 740), (1380, 640), (1330, 552), (1262, 492), (1200, 462), (1060, 486)])
    volume = hairy(b, skull, masses, 456, face)
    locks = [
        # the quiff: it springs from the widow's peak, turns over and runs to the left
        Lock(c([(1262, 430), (1272, 310), (1195, 205), (1060, 128), (900, 96), (760, 112), (640, 160)]), 58, 0.016, 0.44, 0.5, 0.4, ((40, 100), (62, 130))),
        Lock(c([(1200, 466), (1228, 330), (1148, 215), (1005, 148), (860, 130), (740, 170), (620, 255), (510, 318), (410, 322), (342, 285)]), 62, 0.040, 0.62, 0.30),
        Lock(c([(1105, 490), (1120, 360), (1045, 240), (905, 185), (785, 205), (700, 285), (615, 358), (505, 384), (405, 352), (342, 300), (318, 240)]), 58, 0.070, 0.54, 0.26),
        Lock(c([(1010, 502), (1030, 395), (970, 285), (865, 222), (765, 242), (690, 330), (610, 415), (505, 452), (405, 424), (335, 362), (303, 296)]), 54, 0.066, 0.70, 0.22),
        Lock(c([(962, 500), (965, 405), (905, 318), (822, 286), (740, 318), (680, 392), (605, 444)]), 44, 0.030, 0.36, 0.25, 0.2),
        Lock(c([(925, 486), (908, 404), (850, 348), (780, 340), (716, 376), (660, 424)]), 34, 0.014, 0.22, 0.30, 0.25),
        # on the viewer's right it falls away from the parting and flicks up before the ear
        Lock(c([(1232, 456), (1305, 384), (1405, 374), (1498, 442), (1558, 560), (1596, 672), (1640, 745), (1674, 728)]), 52, 0.022, 0.58, 0.45),
        Lock(c([(1268, 490), (1355, 456), (1446, 512), (1518, 632), (1572, 752), (1626, 808), (1672, 776)]), 50, 0.040, 0.42, 0.40),
        Lock(c([(1312, 535), (1395, 576), (1468, 692), (1530, 815), (1592, 884), (1644, 894), (1672, 856)]), 48, 0.046, 0.66),
        Lock(c([(1366, 612), (1428, 712), (1488, 842), (1552, 934), (1616, 958), (1660, 922)]), 44, 0.038, 0.44),
        Lock(c([(1412, 742), (1458, 872), (1508, 972), (1572, 1012), (1632, 996)]), 38, 0.026, 0.60),
        Lock(c([(1438, 850), (1464, 975), (1480, 1085), (1488, 1190)]), 48, 0.012, 0.42, 0.8, 0.2),
        # on the left every lock ends in a flick
        Lock(c([(565, 458), (455, 446), (352, 482), (262, 528), (204, 506), (186, 436)]), 48, 0.034, 0.60),
        Lock(c([(490, 500), (385, 544), (292, 610), (214, 640), (160, 610), (150, 552)]), 46, 0.030, 0.40),
        Lock(c([(428, 575), (338, 672), (244, 736), (162, 744), (112, 706), (96, 650)]), 50, 0.044, 0.66),
        Lock(c([(386, 690), (314, 792), (226, 866), (146, 880), (92, 846), (72, 788)]), 48, 0.040, 0.46),
        Lock(c([(352, 800), (284, 900), (206, 956), (134, 956), (88, 914)]), 42, 0.026, 0.62),
        Lock(c([(330, 872), (284, 985), (252, 1090), (236, 1190)]), 48, 0.012, 0.42, 0.8, 0.2),
    ]
    head = union(volume, skull)
    return volume, [_cap(b, volume, skull, 40), *combed(b, head, locks), *combed_down(b, head, 76, 492, 14, b.s(64))]


def _her_hair(b: Board, skull: Field) -> tuple[Field, list[Part]]:
    c = from_crop(230, 0)
    lump = _lumps(b, c)
    masses = [
        lump(800, 640, 380, 300, 0.44, 0.05),
        lump(805, 825, 605, 465, 0.54, 0.12),
        lump(300, 930, 180, 290, 0.34, 0.08),
        lump(1325, 930, 175, 290, 0.34, 0.08),
        lump(352, 610, 130, 180, 0.28, 0.12),
        lump(1270, 610, 130, 180, 0.28, 0.12),
        egg((0, 0.14, b.z(345)), (0.50, 0.42, 0.42)),
    ]
    face = c([(860, 676), (770, 658), (690, 652), (612, 664), (560, 745), (490, 830), (410, 925), (340, 1000), (298, 1060), (285, 1180), (275, 1300), (235, 1480), (240, 1700), (810, 1900), (1400, 1700), (1385, 1480), (1350, 1300), (1345, 1180), (1335, 1030), (1290, 930), (1240, 830), (1170, 745), (1090, 690), (1010, 668), (940, 672)])
    heart = [egg((b.x(495), 0.14, b.z(160)), (0.38, 0.22, 0.26)), egg((0, 0.20, b.z(225)), (0.44, 0.32, 0.26))]
    volume = melted(0.05, hairy(b, skull, masses, 446, face), *heart)

    def up(low: float, high: float) -> Points:
        """Pulled back under the bun: a lock goes on around the head, and up."""
        return ((4, low), (32, low - (low - high) * 0.30), (60, low - (low - high) * 0.70), (82, high))

    locks = [
        # from the parting, over the brow and back above the ear, on the viewer's left
        Lock(c([(820, 335), (650, 366), (500, 442), (375, 530)]), 50, 0.020, 0.50, 0.5, 0.5, ((8, 205), (36, 178), (72, 148))),
        Lock(c([(1002, 640), (1012, 530), (948, 420), (815, 360), (655, 396), (490, 486), (345, 586), (215, 680)]), 56, 0.034, 0.56, 0.72, 0.5, up(252, 158)),
        Lock(c([(945, 648), (938, 546), (866, 462), (756, 452), (640, 515), (505, 615), (345, 716), (190, 790)]), 58, 0.048, 0.46, 0.68, 0.5, up(290, 180)),
        Lock(c([(888, 646), (874, 580), (822, 522), (738, 524), (652, 592), (535, 694), (398, 802), (235, 884), (110, 920)]), 58, 0.056, 0.68, 0.60, 0.5, up(330, 202)),
        Lock(c([(612, 668), (530, 775), (412, 876), (258, 954), (118, 988), (60, 1000)]), 56, 0.048, 0.46, 0.25, 0.5, up(352, 224)),
        Lock(c([(510, 806), (415, 915), (290, 1010), (150, 1064), (52, 1080)]), 54, 0.036, 0.64, 0.25, 0.5, up(378, 246)),
        Lock(c([(395, 950), (318, 1040), (215, 1115), (108, 1150), (70, 1158)]), 46, 0.022, 0.46, 0.25, 0.5, up(400, 268)),
        Lock(c([(312, 1030), (272, 1110), (244, 1190), (232, 1290)]), 24, 0.010, 0.40, 0.8, 0.25),
        # the shade under the wave
        Lock(c([(838, 654), (822, 598), (780, 570), (728, 584), (676, 636)]), 30, 0.012, 0.24, 0.25, 0.3),
        # and on the right
        Lock(c([(1062, 446), (1165, 436), (1262, 496), (1335, 560)]), 48, 0.018, 0.54, 0.5, 0.5, ((8, 205), (36, 178), (72, 148))),
        Lock(c([(1035, 600), (1085, 508), (1185, 490), (1300, 560), (1405, 665), (1480, 755)]), 58, 0.026, 0.46, 0.55, 0.5, up(285, 165)),
        Lock(c([(1030, 640), (1125, 590), (1245, 645), (1365, 762), (1465, 852), (1530, 892)]), 58, 0.042, 0.66, 0.50, 0.5, up(318, 190)),
        Lock(c([(1052, 668), (1172, 694), (1282, 806), (1385, 912), (1490, 984), (1570, 1012)]), 56, 0.042, 0.44, 0.25, 0.5, up(350, 216)),
        Lock(c([(1208, 770), (1296, 892), (1390, 1004), (1490, 1070), (1566, 1092)]), 50, 0.032, 0.64, 0.25, 0.5, up(378, 242)),
        Lock(c([(1308, 936), (1380, 1046), (1458, 1126), (1540, 1160)]), 42, 0.020, 0.46, 0.25, 0.5, up(400, 268)),
        Lock(c([(1346, 1020), (1372, 1110), (1396, 1190), (1406, 1290)]), 24, 0.010, 0.40, 0.8, 0.25),
        # two curls escape before the ears
        Lock(c([(252, 1180), (218, 1250), (254, 1325), (216, 1395), (258, 1480), (206, 1565), (288, 1655), (256, 1735)]), 17, 0.0, 0.60, 0.7, 0.12, (), -0.12),
        Lock(c([(1372, 1180), (1406, 1250), (1368, 1325), (1406, 1395), (1360, 1480), (1396, 1565), (1316, 1655), (1360, 1735)]), 17, 0.0, 0.60, 0.7, 0.12, (), -0.12),
    ]
    head = union(volume, skull)
    return volume, [
        _cap(b, volume, skull, 20),
        *combed(b, head, locks),
        *gathered(b, head, 462, 205, 9, b.s(64)),
        *crown_of_rolls(b, (491.0, 168.0), 134.0, 106.0, 50.0, 0.10),
        coiled(around(b, head, [(90, 160)], 1.0)[0] - [0, 0.03, 0], b.s(62), b.s(26), 38),
    ]


# --------------------------------------------------------------------------- the two of them


HIM = Measures(
    centre=497,
    ground=952,
    skull=((0, 576), (60, 574), (103, 563), (140, 547), (174, 527), (199, 495), (208, 458), (207, 430), (200, 397), (194, 363), (186, 297), (177, 250), (163, 205), (140, 168), (106, 140), (58, 120), (0, 114)),
    nose=(499, 440, 34, 22),
    ear=(236, 415, 31, 62),
    blush=((347, 443), (655, 452)),
    torso=((160, 840), (163, 800), (160, 745), (151, 700), (147, 650), (147, 618), (138, 595), (116, 577), (80, 563), (40, 557), (0, 555)),
    opening=((80, 556), (79, 575), (76, 620), (69, 680), (61, 730), (59, 752), (64, 775), (78, 795), (98, 811), (124, 823), (150, 832), (164, 838)),
    hem=((-110, 780), (-75, 792), (-31, 817), (1, 791), (38, 817), (81, 792), (112, 780)),
    tie=(501, 612, 148, 76),
    buttons=(671, 727, 766),
    stud=11.5,
    coat_button=(88, 752),
    lapel=((79, 600), (139, 636), (136, 648), (107, 697), (69, 738), (62, 741), (63, 725), (71, 680), (77, 620)),
    collar=((72, 571), (98, 574), (133, 606), (113, 619), (77, 599)),
    pocket=((118, 754), (160, 741), (162, 766), (121, 779)),
    sleeve=((362, 632), (324, 692), (292, 752)),
    sleeve_width=(35, 39, 43),
    glove=(291, 812, 1.0),
    leg=(66, 54, 812, 915),
    thigh=73,
    shoe=(1.0, 38),
    hair=_his_hair,
)
HER = Measures(
    centre=500,
    ground=956,
    skull=((0, 570), (50, 568), (92, 556), (135, 534), (165, 507), (180, 470), (181, 437), (176, 385), (168, 333), (158, 285), (146, 240), (126, 205), (95, 178), (50, 162), (0, 157)),
    nose=(500, 459, 23, 16),
    ear=(211, 440, 30, 53),
    blush=((372, 467), (633, 467)),
    torso=((136, 838), (140, 800), (133, 755), (115, 705), (108, 655), (110, 620), (102, 598), (85, 580), (60, 569), (32, 563), (0, 562)),
    opening=((62, 563), (61, 580), (58, 620), (53, 680), (48, 722), (47, 738), (52, 762), (66, 785), (86, 803), (110, 816), (130, 826), (141, 834)),
    hem=((-95, 762), (-57, 772), (-27, 789), (1, 765), (26, 789), (57, 772), (95, 762)),
    tie=(500, 612, 118, 62),
    buttons=(652, 693, 729),
    stud=9.5,
    coat_button=(60, 735),
    lapel=((61, 601), (104, 634), (101, 645), (80, 691), (57, 726), (50, 731), (51, 716), (55, 676), (59, 620)),
    collar=((54, 576), (75, 579), (101, 608), (87, 618), (59, 601)),
    pocket=((82, 735), (113, 727), (114, 746), (84, 754)),
    sleeve=((390, 634), (362, 690), (336, 744)),
    sleeve_width=(28, 32, 36),
    glove=(333, 792, 0.86),
    leg=(48, 39, 806, 908),
    thigh=60,
    shoe=(0.79, 27),
    hair=_her_hair,
)


def build(variant: str) -> Companion:
    """Every part of Oscar at rest."""
    m = HIM if variant == "male" else HER
    b = Board(m.centre, m.ground, BOARD_UNIT / 0.94)
    profile = smooth_line(b.ring(m.skull), 140)
    profile[0, 0] = profile[-1, 0] = 0.0
    skull = revolved(Outline(profile), HEAD_DEPTH)
    torso = Torso.turned(b.ring(m.torso), TORSO_DEPTH)
    s, e, w = (np.array([abs(b.x(x)), 0.0, b.z(y)]) for x, y in m.sleeve)
    hand_at = np.array([abs(b.x(m.glove[0])), -0.02, b.z(m.glove[1])])
    far, _, top, cuff = m.leg
    tie_at = np.array([b.x(m.tie[0]), float(as_drawn(torso.field, b.x(m.tie[0]), b.z(m.tie[1]))[1]) - 0.020, b.z(m.tie[1])])
    me = Companion(
        "oscar",
        variant,
        Joints(
            neck=(0.0, 0.0, float(profile[0, 1]) + 0.10),
            hip=(b.s(far) * 0.95, 0.0, b.z(top) + 0.14),
            foot=(b.s(far), -0.05, 0.0),
            shoulder=tuple(s),
            elbow=tuple(e),
            wrist=tuple(w),
            tip=(hand_at[0] - 0.01, -0.02, hand_at[2] - b.s(52) * m.glove[2]),
            extra=(tuple(tie_at), tuple(tie_at + [0, 0, 0.2])),
            bow=((0.0, 0.0, b.z(120)), (0.0, 0.0, b.z(60))) if variant == "female" else None,
        ),
    )
    volume, hair = m.hair(b, skull)
    me.add(*_head(b, m, skull, volume, variant == "female"), *hair)
    me.add(*_dressed(b, m, torso, tie_at), *_arms(b, m, s, e, w, hand_at), *_legs(b, m))
    me.solids = {
        "head": union(skull, volume),
        "body": torso.field,
        "foot.L": rod((b.s(far), -0.10, 0.10), (b.s(far), 0.0, b.z(cuff) + 0.2), 0.13, 0.17),
    }
    return me


# --------------------------------------------------------------------------- the head


def _head(b: Board, m: Measures, skull: Field, volume: Field, female: bool) -> list[Part]:
    cheeks = [as_drawn(skull, b.x(x), b.z(y)) for x, y in m.blush]

    def rosy(p: Array) -> Array:
        far = np.min([np.linalg.norm((p - c) * [0.85, 0.7, 1.15], axis=1) for c in cheeks], axis=0)
        return np.exp(-((far / b.s(50)) ** 2))

    low = b.z(m.skull[0][1]) - 0.04
    wide = b.s(max(r for r, _ in m.skull)) + 0.04
    out = [sculpted("skin", "head", "face", skull, (-wide, -0.64, low), (wide, 0.64, b.z(m.skull[-1][1]) + 0.04), 0.022, 1500, symmetric=True, tint=rosy, behind=grown(volume, -0.03))]
    out += _nose(b, m, skull)
    out += _ears(b, m, female)
    if female:
        out += ribbon.bow("bow", (b.x(499), -0.175, b.z(92)), b.s(158), b.s(76), hollow=0.02, droop=0.18, lean=turn("y", 4) @ turn("x", -24))
    return out


def _nose(b: Board, m: Measures, skull: Field) -> list[Part]:
    """A soft nose that grows out of the face: its foot is the face itself."""
    x, y, w, h = m.nose
    at = as_drawn(skull, b.x(x), b.z(y))
    rw, rh = b.s(w), b.s(h)
    bulb = egg(at + [0, -rw * 0.34, rh * 0.05], (rw * 0.84, rw * 0.86, rh * 0.98))
    tip = egg(at + [0, -rw * 0.74, -rh * 0.22], (rw * 0.46, rw * 0.46, rh * 0.60))
    wings = union(*(egg(at + [k * rw * 0.62, -rw * 0.22, -rh * 0.16], (rw * 0.42, rw * 0.52, rh * 0.62)) for k in (-1, 1)))
    holes = union(*(egg(at + [k * rw * 0.38, -rw * 0.56, -rh * 0.94], (rw * 0.20, rw * 0.30, rh * 0.30)) for k in (-1, 1)))
    nose = carved(melted(rh * 0.5, bulb, tip, wings), holes, rh * 0.25)
    grown_ = melted(rh * 0.7, nose, skull)
    reach = np.array([rw * 1.5, rw * 2.0, rh * 2.0])
    tint = lambda p: 0.50 * ease(skull(p), rh * 0.05, rh * 0.9)  # noqa: E731
    return [sculpted("nose", "head", "skin", grown_, at - reach, at + reach, rh / 8, 520, tint=tint, behind=grown(skull, 0.0135))]


def _ears(b: Board, m: Measures, female: bool) -> list[Part]:
    far, y, w, h = m.ear
    at = np.array([b.s(far), 0.02, b.z(y)])
    rw, rh = b.s(w), b.s(h)
    tilt = turn("z", 26) @ turn("y", 8)
    shell = pebble((0, 0, 0), (rw, rw * 0.62, rh), 2.2)
    lobe = egg((-rw * 0.25, 0, -rh * 0.62), (rw * 0.62, rw * 0.5, rh * 0.36))
    scoop = egg((rw * 0.02, -rw * 0.72, rh * 0.12), (rw * 0.62, rw * 0.62, rh * 0.66))
    shape = placed(carved(melted(rw * 0.3, shell, lobe), scoop, rw * 0.30), at, tilt)
    scooped = placed(scoop, at, tilt)
    reach = np.full(3, rh * 1.15)
    out = both(sculpted("ear", "head", "skin", shape, at - reach, at + reach, rh / 11, 400, tint=lambda p: 0.42 + 0.55 * ease(scooped(p), rw * 0.25, -rw * 0.05)))
    if female:
        r = b.s(9.5)
        globe = drawn(arch((r, 0), (0, -r), 8)[::-1], arch((r, 0), (0, r), 8)[1:])
        out += both(turned("pearl", "head", "pearl", globe, seg=14, at=(b.s(193), -0.17, b.z(484)), tolerance=0.002))
    return out


# --------------------------------------------------------------------------- the coat


def _flat(b: Board, points: Points | Array) -> Array:
    """Points of the front given from the axis in pixels, at their true size."""
    return np.array([(b.s(x) * CHEST, EYE_LEVEL + (b.z(y) - EYE_LEVEL) * CHEST) for x, y in points])


def _dressed(b: Board, m: Measures, torso: Torso, tie_at: Array) -> list[Part]:
    """The tailcoat with its lapels, and everything it opens on."""
    off = 0.014
    front = seen_edge(torso, _flat(b, smooth_line(m.opening, 90)))
    front[0, 1] = torso.line[-1, 1] - 0.010
    out = both(coat("coat", "body", "suit", torso, front, off=off))
    cloth = grown(torso.field, off)
    out += both(patch("lapel", "body", "suit", evenly(_flat(b, rounded(m.lapel, 4, 5)), 34, closed=True), cloth, 0.015))
    # a collar is folded: it stands higher than the shoulder
    out += both(patch("collar", "body", "suit", evenly(_flat(b, rounded(m.collar, 4, 5)), 30, closed=True), grown(torso.field, off + 0.013), 0.005, foot=0.022))
    out += both(patch("pocket", "body", "suit", evenly(_flat(b, rounded(m.pocket, 3, 4)), 22, closed=True), cloth, 0.012, bevel=0.005, rings=(0.5,)))
    out += _back(b, m, torso, off)

    cx = m.opening[0][0]
    inner = grown(torso.field, -0.012)
    flat = lambda x, y: _flat(b, [(x, y)])[0]  # noqa: E731
    hem_x, hem_z = _flat(b, m.hem).T
    vest_low = lambda x: float(np.interp(x, hem_x, hem_z))  # noqa: E731
    side = cx + 14
    crown = lambda x: float(flat(0, 580 + 18 * (x / flat(side, 0)[0]) ** 2)[1])  # noqa: E731
    woven = sorted({*np.linspace(-side, side, 13).tolist(), *(x for x, _ in m.hem if abs(x) < side)})
    out.append(draped("vest", "body", "vest", inner, 0.0, [flat(x, 0)[0] for x in woven], crown, vest_low, 12))
    # the white of the shirt, down to the first button
    wide_v, low_v, high_v = flat(cx - 14, 0)[0], flat(0, m.buttons[0] + 28)[1], flat(0, 628)[1]
    out.append(draped("shirt", "body", "shirt", inner, 0.003, np.linspace(-wide_v, wide_v, 11), crown, lambda x: low_v + (high_v - low_v) * min(abs(x) / wide_v, 1.0) ** 1.15, 7))
    # the band that carries the buttons
    k = m.stud / 11.5
    left, right = flat(-13 * k + 1, 0)[0], flat(19 * k + 1, 0)[0]
    out.append(draped("placket", "body", "vest", inner, 0.006, np.linspace(left, right, 5), lambda x: flat(0, 612)[1], lambda x: vest_low(x) + 0.004, 24))
    r = b.s(m.stud)
    stud = drawn([(r * 1.02, -0.02), (r * 1.08, r * 0.10), (r * 0.98, r * 0.24)], arch((r * 0.94, r * 0.22), (0, r * 0.66), 8))
    for y in m.buttons:
        out.append(_button(grown(torso.field, -0.004), flat(4 * k, y), stud))
    out += both(_button(cloth, flat(*m.coat_button), stud))

    # the stand of the shirt around the neck, and its two wings
    neck = float(torso.line[-1, 1])
    ring = b.s(62 if m is HIM else 50)
    stand = rounded([(ring * 1.06, neck - 0.05), (ring * 1.08, neck - 0.01), (ring, neck + 0.085), (ring * 0.92, neck + 0.085), (ring * 0.92, neck - 0.02)], [0, 0.01, 0.012, 0.01, 0], 4)[3:-3]
    out.append(turned("stand", "body", "shirt", stand, seg=30, depth=0.92))
    out.append(turned("neck", "body", "skin", [(ring * 0.80, neck - 0.06), (ring * 0.80, neck + 0.16)], seg=18, tint=lambda p: np.full(len(p), 0.35)))
    for sign in (1, -1):
        wing = smooth_line([(sign * ring * 0.98, -0.02, neck + 0.075), (sign * ring * 0.72, -ring * 0.82, neck + 0.050), (sign * ring * 0.16, -ring * 1.16, neck - 0.010)], 8)
        out.append(swept("wing", "body", "shirt", wing, 0.012, b.s(19) * np.linspace(1, 0.25, 8), up=(0, 0, 1), sides=6, caps=1))
    out += ribbon.bow("tie", tuple(tie_at), b.s(m.tie[2]), b.s(m.tie[3]), bone="extra", material="tie", hollow=0.05, knot=(0.115, 0.27))
    return out


def _back(b: Board, m: Measures, torso: Torso, off: float) -> list[Part]:
    """What a tailcoat shows from behind: its collar, its vent, its two buttons."""
    neck = float(torso.line[-1, 1])
    r = lambda y: float(torso.radius(b.z(y)))  # noqa: E731
    y0, y1 = m.collar[0][1] + 4, m.collar[2][1] - 5
    fold = [(r(y1) + off + 0.004, b.z(y1) - 0.004), (r(y1) + off + 0.014, b.z(y1)), (r((y0 + y1) / 2) + off + 0.018, b.z((y0 + y1) / 2)), (r(y0) + off + 0.020, b.z(y0) + 0.010), (b.s(78 if m is HIM else 60), neck + 0.030), (b.s(70 if m is HIM else 54), neck + 0.020)]
    whole = turned("collar-back", "body", "suit", smooth_line(fold, 26), seg=44, depth=torso.depth, tolerance=0.004)
    # its front ends under the two plates of the collar
    middle = whole.verts[whole.tris].mean(axis=1)
    from_front = np.degrees(np.arctan2(np.abs(middle[:, 0]), -middle[:, 1] / torso.depth))
    out = [replace(whole, tris=whole.tris[from_front > 46])]
    heights = np.linspace(b.z(m.coat_button[1] + 8), float(torso.line[0, 1]) + 0.026, 9)
    vent = np.array([behind(torso, 0.0, float(z), off) for z in heights])
    out.append(swept("vent", "body", "suit", vent, 0.0065, 0.0045, up=(0, 1, 0), sides=6, tint=1.0, caps=1))
    size = b.s(m.stud * 0.92)
    stud = drawn([(size * 1.02, -0.02), (size * 1.08, size * 0.10)], arch((size, size * 0.2), (0, size * 0.6), 7))
    at = behind(torso, b.s(36 if m is HIM else 28), b.z(m.coat_button[1] - 4), off)
    look = slope(torso.field, at[None])[0]
    out += both(turned("button-back", "body", "gilt", stud, seg=14, at=at, matrix=aimed(look), tolerance=0.0015))
    return out


def _button(surface: Field, at: Array, stud: Array) -> Part:
    point = resting_on(surface, at[None])
    return turned("button", "body", "gilt", stud, seg=14, at=point[0], matrix=aimed(slope(surface, point)[0]), tolerance=0.0015)


# --------------------------------------------------------------------------- arms and legs


def _arms(b: Board, m: Measures, s: Array, e: Array, w: Array, hand_at: Array) -> list[Part]:
    r0, r1, r2 = (b.s(v) for v in m.sleeve_width)
    up, down = (s - e) / np.linalg.norm(s - e), (w - e) / np.linalg.norm(w - e)
    long0, long1 = float(np.linalg.norm(s - e)), float(np.linalg.norm(w - e))
    upper = drawn(arch((r1 * 0.985, 0), (0, -r1 * 0.94), 9)[::-1], [(r1, 0.02), (r0 * 1.02, long0 * 0.8)], arch((r0 * 1.03, long0), (0, long0 + r0 * 0.92), 12)[1:])
    out = both(turned("sleeve", "arm.L", "suit", upper, seg=22, at=e, matrix=aimed(up), longest=0.07))
    hem = r2 * 1.015
    lower = drawn(
        arch((r1 * 0.99, 0), (0, -r1 * 0.94), 9)[::-1],
        [(r1 * 1.005, 0.02), (r2 * 0.985, long1 - 0.030), (hem, long1 - 0.022)],
        rounded([(hem, long1 - 0.022), (r2 * 1.025, long1), (r2 * 0.93, long1 + 0.002), (r2 * 0.90, long1 - 0.04)], [0, 0.010, 0.008, 0], 4)[4:-4],
        [(r2 * 0.90, long1 - 0.04)],
    )
    out += both(turned("forearm", "forearm.L", "suit", lower, seg=26, at=e, matrix=aimed(down), longest=0.07))
    r = b.s(m.stud * 0.65)
    stud = drawn([(r, -0.01)], arch((r, r * 0.1), (0, r * 0.8), 7))
    side = np.array([0.93, -0.36, 0.0])
    side -= down * (side @ down)
    side /= np.linalg.norm(side)
    out += both(turned("cuff-button", "forearm.L", "gilt", stud, seg=12, at=w - down * 0.055 + side * r2 * 0.985, matrix=aimed(side)))
    cuff = rounded([(r2 * 0.80, -0.03), (r2 * 0.88, 0.0), (r2 * 0.90, b.s(13)), (r2 * 0.76, b.s(16))], [0, 0.01, 0.012, 0], 4)[3:-3]
    out += both(turned("cuff", "hand.L", "shirt", cuff, seg=22, at=w, matrix=aimed(down)))
    out += both(_glove(b, m, hand_at))
    return out


def _glove(b: Board, m: Measures, at: Array) -> Part:
    """A soft white glove, half closed; its thumb towards the body."""
    k = m.glove[2] * b.s(1)

    def p(x: float, y: float, z: float) -> Array:
        return at + np.array([x, y, z]) * k

    wrist = egg(p(0, 0, 30), np.array([29, 26, 26]) * k)
    palm = egg(p(4, 0, 2), np.array([38, 27, 37]) * k)
    fingers = [
        rod(p(27, -6, -12), p(7, -16, -42), 12.5 * k, 11 * k),
        rod(p(14, -10, -16), p(-9, -19, -45), 13 * k, 11.5 * k),
        rod(p(0, -11, -18), p(-22, -18, -40), 13 * k, 11.5 * k),
    ]
    thumb = melted(6 * k, rod(p(-16, -10, 22), p(-33, -16, 2), 15 * k, 14 * k), ball(p(-33, -16, -6), 13.5 * k))
    closed = fingers[0]
    for finger in fingers[1:]:
        closed = melted(6.0 * k, closed, finger)
    hand = melted(4.5 * k, melted(13 * k, wrist, palm, closed), thumb)
    reach = np.array([58, 48, 66]) * k
    return sculpted("glove", "hand.L", "glove", hand, at - reach, at + reach, 0.011, 980)


def _legs(b: Board, m: Measures) -> list[Part]:
    far, half, top, cuff = m.leg
    x, r, thigh = b.s(far), b.s(half), b.s(m.thigh)
    z0, z1 = b.z(cuff), b.z(top)
    tall = z1 + 0.10 - z0
    turn_up = b.s(26)
    profile = drawn(
        [(r * 0.86, 0.05), (r * 0.90, 0.006)],
        rounded([(r * 0.90, 0.006), (r * 1.045, 0.0), (r * 1.06, turn_up), (r, turn_up + 0.004)], [0, 0.010, 0.010, 0], 4)[4:-4],
        [(r, turn_up + 0.004), (r * 1.10, tall * 0.35), (thigh, tall * 0.72)],
        arch((thigh, tall * 0.74), (0, tall + thigh * 0.35), 9)[1:],
    )
    lean = aimed((x * 0.10, 0.0, tall))
    navy = lambda p: np.full(len(p), 0.14)  # noqa: E731
    leg = turned("leg", "foot.L", "suit", profile, seg=26, depth=0.96, at=(x, 0, z0), matrix=lean, longest=0.08, tint=navy)
    # the seat is what melts between the two legs and the waist: it meets them without a fold
    closed = Outline(drawn([(0, profile[0, 1])], profile), margin=0.2)
    one = placed(revolved(closed, 0.96), (x, 0, z0), lean)
    other = lambda p: one(p * np.array([-1.0, 1.0, 1.0]))  # noqa: E731
    waist = egg((0, 0.0, z1 + 0.15), (b.s(m.torso[0][0]) * 0.84, 0.25, 0.17))
    low = b.z(cuff) + turn_up + 0.06
    seat = common(melted(0.11, one, other, waist), lambda p: low - p[:, 2], 0.02)
    out = [sculpted("seat", "body", "suit", grown(seat, -0.0015), (-0.6, -0.42, low - 0.05), (0.6, 0.42, z1 + 0.34), 0.0165, 620, symmetric=True, tint=navy, behind=union(grown(one, 0.011), grown(other, 0.011)))]
    out += both(leg)
    out += _shoe(b, m, x)
    return out


def _shoe(b: Board, m: Measures, x: float) -> list[Part]:
    k = m.shoe[0] * b.s(1)
    way = turn("z", m.shoe[1])
    at = np.array([x + 2 * k, 0.02, 0.0])
    toe = egg((0, -66 * k, 22 * k), (38 * k, 44 * k, 25 * k))
    vamp = egg((0, -26 * k, 30 * k), (34 * k, 50 * k, 31 * k))
    heel = egg((0, 22 * k, 30 * k), (30 * k, 34 * k, 33 * k))
    upper = placed(common(melted(20 * k, toe, vamp, heel), lambda p: 11 * k - p[:, 2], 0.006), at, way)
    # the sole is a plate cut in the ground, then laid down: its edge stays clean
    half = [(0, -114), (26, -102), (41, -66), (36, -22), (32, 20), (27, 50), (0, 59)]
    print_ = smooth_line([(u * k, -v * k) for u, v in [*half, *((-u, v) for u, v in half[-2:0:-1])]], 110, closed=True)
    sole = pressed("sole", "foot.L", "shoe", [evenly(print_, 44, closed=True)], 6.2 * k, 3.0 * k, steps=2)
    laid_down = np.array([[1.0, 0, 0], [0, 0, -1.0], [0, 1.0, 0]])
    sole = moved(sole, way @ laid_down, at + [0, 0, 6.2 * k])
    reach = 120 * k
    low, high = (at[0] - reach, -reach * 1.05, -0.02), (at[0] + reach, reach * 0.75, 80 * k)
    return both(sculpted("shoe", "foot.L", "shoe", upper, low, high, 0.0125, 620)) + both(replace(sole, tint=np.full(len(sole.verts), 0.5)))
