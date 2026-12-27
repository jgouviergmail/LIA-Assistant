"""BIP's shapes as pure numpy: every function returns vertices, faces and coordinates.

Units: 1 unit is 400 pixels of the reference picture (BIP stands about 2.2 units tall).
Axes follow Blender: X to the viewer's right, -Y towards the viewer, Z up.
Sizes were measured on the reference, then divided by the perspective of its camera.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

Array = np.ndarray
TAU = 2.0 * np.pi


@dataclass(frozen=True)
class Measures:
    """What sets the two BIPs apart, in units; everything else is the same part."""

    # half width of the shell around the screen; half width and half height of its opening
    head: float
    opening: tuple[float, float]
    # distance from the axis where an ear starts, then a shoulder, a leg and its hip
    ear: float
    shoulder: float
    leg: float
    hip: float
    # half width and half depth of the body, and how big a boot is across
    trunk: tuple[float, float]
    boot: float
    # the lettering: how wide, and how high it is printed
    print: tuple[float, float]
    # height of the roll around the neck and its radius, for who wears one
    collar: tuple[float, float] | None = None


MALE = Measures(
    head=0.9700,
    opening=(0.758, 0.4850),
    ear=0.866,
    shoulder=0.602,
    leg=0.3205,
    hip=0.288,
    trunk=(0.522, 0.405),
    boot=1.0,
    print=(0.2135, 0.5445),
)
FEMALE = Measures(
    head=0.886,
    opening=(0.664, 0.4930),
    ear=0.784,
    shoulder=0.535,
    leg=0.280,
    hip=0.252,
    trunk=(0.424, 0.372),
    boot=0.93,
    print=(0.1920, 0.5200),
    collar=(0.640, 0.052),
)


@dataclass
class MeshData:
    """A mesh ready for Blender: positions, faces, per-vertex UV and per-face material slot."""

    verts: Array
    faces: list[tuple[int, ...]]
    uv: Array | None = None
    slots: list[int] = field(default_factory=list)


# --------------------------------------------------------------------------- curves


def ring(
    alpha: Array, a: float, b_top: float, b_bot: float, n_top: float, n_bot: float
) -> tuple[Array, Array]:
    """Rounded-rectangle outline; `alpha` runs evenly along the sides, not only in the corners."""
    c, s = np.cos(alpha), np.sin(alpha)
    b = np.where(s >= 0, b_top, b_bot)
    n = np.where(s >= 0, n_top, n_bot)
    m = (np.abs(c) ** n + np.abs(s) ** n) ** (1.0 / n)
    return a * c / m, b * s / m


def fillet(points: list[tuple[float, float, float]], seg: int = 6) -> Array:
    """Polyline whose corners are rounded; each point is (r, h, corner radius)."""
    pts = [np.array(p[:2], float) for p in points]
    out: list[Array] = [pts[0]]
    for i in range(1, len(pts) - 1):
        rad = points[i][2]
        p, u, v = pts[i], pts[i - 1] - pts[i], pts[i + 1] - pts[i]
        lu, lv = np.linalg.norm(u), np.linalg.norm(v)
        if rad <= 0 or lu < 1e-9 or lv < 1e-9:
            out.append(p)
            continue
        u, v = u / lu, v / lv
        half = np.arccos(np.clip(u @ v, -1, 1)) / 2.0
        cut = min(rad / max(np.tan(half), 1e-6), 0.49 * lu, 0.49 * lv)
        start, end = p + u * cut, p + v * cut
        for k in range(seg + 1):  # quadratic Bezier: close to an arc and never overshoots
            t = k / seg
            out.append((1 - t) ** 2 * start + 2 * t * (1 - t) * p + t**2 * end)
    out.append(pts[-1])
    return np.array(out)


def densify(profile: Array, step: float) -> Array:
    """Insert points so that no segment of the profile is longer than `step`."""
    out = [profile[0]]
    for a, b in zip(profile[:-1], profile[1:], strict=True):
        k = max(1, int(np.ceil(np.linalg.norm(b - a) / step)))
        out.extend(a + (b - a) * (i / k) for i in range(1, k + 1))
    return np.array(out)


# --------------------------------------------------------------------------- lofts


def loft(rings: Array, close_start: bool = False, close_end: bool = False) -> MeshData:
    """Join closed rings (R, N, 3) with quads; optional centre fans at both ends."""
    r, n, _ = rings.shape
    verts = [rings.reshape(-1, 3)]
    faces: list[tuple[int, ...]] = []
    for i in range(r - 1):
        for j in range(n):
            k = (j + 1) % n
            faces.append((i * n + j, i * n + k, (i + 1) * n + k, (i + 1) * n + j))
    count = r * n
    for wanted, row in ((close_start, 0), (close_end, r - 1)):
        if not wanted:
            continue
        verts.append(rings[row].mean(axis=0, keepdims=True))
        for j in range(n):
            k = (j + 1) % n
            tri = (count, row * n + k, row * n + j)
            faces.append(tri if row == 0 else (tri[0], tri[2], tri[1]))
        count += 1
    return MeshData(np.concatenate(verts), faces)


def lathe(profile: Array, origin: Array, axis: Array, seg: int = 64) -> MeshData:
    """Revolve a (radius, height) profile around `axis`; closed at both ends."""
    axis = axis / np.linalg.norm(axis)
    ref = np.array([0.0, -1.0, 0.0]) if abs(axis[1]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = ref - axis * (ref @ axis)
    u /= np.linalg.norm(u)
    v = np.cross(axis, u)
    th = np.arange(seg) * TAU / seg
    circle = np.cos(th)[:, None] * u + np.sin(th)[:, None] * v
    rings = np.array([origin + axis * h + circle * max(r, 1e-4) for r, h in profile])
    return loft(rings, True, True)


class Surface:
    """Smooth surface over a ring grid, sampled with bicubic (Catmull-Rom) interpolation."""

    def __init__(self, grid: Array) -> None:
        self.grid = grid
        self.rows, self.cols = grid.shape[:2]

    @staticmethod
    def _weights(f: Array) -> Array:
        return np.stack(
            [
                -0.5 * f**3 + f**2 - 0.5 * f,
                1.5 * f**3 - 2.5 * f**2 + 1,
                -1.5 * f**3 + 2 * f**2 + 0.5 * f,
                0.5 * f**3 - 0.5 * f**2,
            ],
            axis=-1,
        )

    def point(self, alpha: Array, row: Array) -> Array:
        """Position at column angle `alpha` (radians) and fractional `row`."""
        col = np.mod(np.asarray(alpha, float), TAU) / TAU * self.cols
        row = np.clip(np.asarray(row, float), 0, self.rows - 1.001)
        i, j = np.floor(row).astype(int), np.floor(col).astype(int)
        wi, wj = self._weights(row - i), self._weights(col - j)
        out = np.zeros((*np.shape(col), 3))
        for a in range(4):
            ii = np.clip(i + a - 1, 0, self.rows - 1)
            for b in range(4):
                jj = np.mod(j + b - 1, self.cols)
                out += (wi[..., a] * wj[..., b])[..., None] * self.grid[ii, jj]
        return out

    def normal(self, alpha: Array, row: Array, inside: Array) -> Array:
        """Unit normal pointing away from `inside`."""
        da, dr = 0.004, 0.05
        ta = self.point(alpha + da, row) - self.point(alpha - da, row)
        tr = self.point(alpha, row + dr) - self.point(alpha, row - dr)
        nrm = np.cross(ta, tr)
        nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
        sign = np.sign(np.sum(nrm * (self.point(alpha, row) - inside), axis=-1, keepdims=True))
        return nrm * np.where(sign == 0, 1, sign)


# --------------------------------------------------------------------------- head

HEAD_Z = 1.3275
HEAD_INSIDE = np.array([0.0, 0.0, HEAD_Z])
SCREEN_Z = 1.3217
OPEN_N = 4.1
LIP = 0.034
FRONT_Y, EQUATOR_Y, BACK_DEPTH = -0.665, -0.01, 0.60
HEAD_COLS = 160


def bow(x: Array, z: Array) -> Array:
    """The whole face is slightly domed, which is what bends the reflections."""
    return 0.085 * x**2 + 0.10 * (z - HEAD_Z) ** 2


def _smooth_rows(grid: Array, first: int, last: int, passes: int) -> Array:
    grid = grid.copy()
    for _ in range(passes):
        mid = (
            0.25 * grid[first - 1 : last - 1]
            + 0.5 * grid[first:last]
            + 0.25 * grid[first + 1 : last + 1]
        )
        grid[first:last] = mid
    return grid


def head_surface(m: Measures) -> tuple[Surface, int]:
    """Outer shell from the screen lip over the side to the back; returns it and the equator row."""
    al = np.arange(HEAD_COLS) * TAU / HEAD_COLS
    across, up = m.opening
    x0, z0 = ring(al, across + LIP, up + LIP, up + LIP, OPEN_N, OPEN_N)
    x1, z1 = ring(al, m.head, 0.8130, 0.6840, 3.67, 4.2)
    z0, z1 = z0 + SCREEN_Z, z1 + HEAD_Z
    above, below = np.maximum(np.sin(al), 0) ** 1.5, np.maximum(-np.sin(al), 0) ** 1.5
    m_front = 2.75 - 0.68 * above - 0.30 * below
    m_back = 2.7 - 0.3 * above
    y0 = FRONT_Y + bow(x0, z0)
    rows = []
    front, back = 30, 34
    for k in range(front + 1):
        phi = (k / front) ** 1.12 * np.pi / 2
        w = np.sin(phi) ** (2 / m_front)
        d = 1 - np.maximum(np.cos(phi), 0) ** (2 / m_front)
        rows.append(
            np.stack([x0 + (x1 - x0) * w, y0 + (EQUATOR_Y - y0) * d, z0 + (z1 - z0) * w], 1)
        )
    for k in range(1, back + 1):
        psi = k / back * np.pi / 2 * 0.985
        w = np.cos(psi) ** (2 / m_back)
        y = EQUATOR_Y + BACK_DEPTH * np.sin(psi) ** (2 / m_back)
        rows.append(np.stack([x1 * w, y, HEAD_Z + (z1 - HEAD_Z) * w], 1))
    grid = _smooth_rows(np.array(rows), 8, len(rows) - 6, 14)
    return Surface(grid), front


def head_grid(surface: Surface, m: Measures) -> Array:
    """Ring grid of the whole shell: inner wall, rounded lip, then the outer surface."""
    al = np.arange(HEAD_COLS) * TAU / HEAD_COLS
    across, up = m.opening
    rows = []
    wx, wz = ring(al, across, up, up, OPEN_N, OPEN_N)
    y_edge = FRONT_Y + bow(wx, wz + SCREEN_Z)
    for depth in (0.16, 0.08):
        rows.append(np.stack([wx, y_edge + LIP + depth, wz + SCREEN_Z], 1))
    for k in range(0, 8):
        t = k / 8 * np.pi / 2
        off = LIP * (1 - np.cos(t))
        x, z = ring(al, across + off, up + off, up + off, OPEN_N, OPEN_N)
        y = FRONT_Y + bow(x, z + SCREEN_Z) + LIP * (1 - np.sin(t))
        rows.append(np.stack([x, y, z + SCREEN_Z], 1))
    return np.concatenate([np.array(rows), surface.grid])


def head_shell(surface: Surface, m: Measures) -> MeshData:
    """White shell around the screen, closed at the back."""
    return loft(head_grid(surface, m), False, True)


def cap(surface: Surface, equator: int) -> MeshData:
    """Blue cushion on top of the head, following the shell and sinking into it at its rim."""
    seg, radial = 128, 34
    th = np.arange(seg) * TAU / seg
    ux, uy = ring(th, 1.0, 1.0, 1.0, 2.5, 3.9)
    rows = []
    for k in range(1, radial + 1):
        rho = (k / radial) ** 0.85
        alpha = np.pi / 2 + np.radians(38.2) * rho * ux
        front_span, back_span = 23.4, 17.0
        row = equator + rho * np.where(uy < 0, uy * front_span, uy * back_span)
        p, nrm = surface.point(alpha, row), surface.normal(alpha, row, HEAD_INSIDE)
        edge = np.clip((1 - rho) / 0.15, 0, 1)
        lens = 1 - np.abs(rho * ux) ** 2.2
        lift = -0.018 + (0.029 + 0.024 * lens) * (1 - (1 - edge) ** 2.4) ** 0.5
        rows.append(p + nrm * lift[:, None])
    return loft(np.array(rows), True, False)


def screen(m: Measures) -> MeshData:
    """Black bezel (slot 1) and domed glass (slot 0); UV carries the front coordinates."""
    cols = 128
    al = np.arange(cols) * TAU / cols
    rows: list[Array] = []
    slots: list[int] = []

    def add(inset: float, back: float, slot: int) -> None:
        a, b = m.opening[0] - inset, m.opening[1] - inset
        x, z = ring(al, a, b, b, OPEN_N, OPEN_N)
        rows.append(np.stack([x, FRONT_Y + bow(x, z + SCREEN_Z) + back, z + SCREEN_Z], 1))
        slots.append(slot)

    for inset, back in (
        (-0.004, 0.10),
        (-0.002, 0.050),
        (0.002, 0.036),
        (0.008, 0.030),
        (0.014, 0.028),
        (0.020, 0.029),
        (0.0245, 0.033),
        (0.0265, 0.037),
        (0.0285, 0.033),
    ):
        add(inset, back, 1)
    inset0, back0 = 0.0305, 0.030
    ga, gb = m.opening[0] - inset0, m.opening[1] - inset0
    steps = 40
    for k in range(steps):
        rho = 1 - (k / steps) ** 1.25
        x, z = ring(al, ga * rho, gb * rho, gb * rho, OPEN_N, OPEN_N)
        dome = 0.022 * (1 - rho**2) + 0.020 * (1 - rho**9)
        rows.append(np.stack([x, FRONT_Y + bow(x, z + SCREEN_Z) + back0 - dome, z + SCREEN_Z], 1))
        slots.append(0)
    data = loft(np.array(rows), False, True)
    per_ring = [slots[i] if slots[i] == slots[i + 1] else 0 for i in range(len(rows) - 1)]
    data.slots = [s for s in per_ring for _ in range(cols)] + [0] * cols
    data.uv = data.verts[:, [0, 2]].copy()
    return data


def ear(side: int, m: Measures) -> list[MeshData]:
    """Blue headphone: a bevelled base and its domed button, along the X axis."""
    origin = np.array([side * m.ear, -0.165, 1.3025])
    axis = np.array([side, 0.0, 0.0])
    base = fillet(
        [
            (0.0, -0.02, 0),
            (0.318, -0.02, 0),
            (0.3275, 0.065, 0.05),
            (0.310, 0.146, 0.07),
            (0.263, 0.193, 0.022),
            (0.243, 0.190, 0.012),
            (0.236, 0.150, 0.006),
            (0.0, 0.150, 0),
        ],
        10,
    )
    button = fillet(
        [
            (0.0, 0.11, 0),
            (0.227, 0.11, 0),
            (0.2285, 0.188, 0.018),
            (0.190, 0.223, 0.07),
            (0.10, 0.239, 0.2),
            (0.0, 0.242, 0),
        ],
        10,
    )
    return [lathe(densify(p, 0.03), origin, axis, 96) for p in (base, button)]


# --------------------------------------------------------------------------- body

BODY_Z, BODY_LOW, BODY_TOP = 0.660, 0.3325, 0.170
BODY_P, BODY_N = 2.35, 2.25
BODY_Y = -0.045  # the body sits under the middle of the head


def _body_scale(z: Array) -> Array:
    h = np.where(z < BODY_Z, BODY_LOW, BODY_TOP)
    return np.maximum(1 - np.abs((z - BODY_Z) / h) ** BODY_P, 0) ** (1 / BODY_P)


def body(m: Measures) -> MeshData:
    """White bowl under the head."""
    cols = 112
    th = np.arange(cols) * TAU / cols
    wide, deep = m.trunk
    rows = []
    for lat in np.linspace(-np.pi / 2 * 0.985, np.pi / 2 * 0.985, 56):
        sz, cz = np.sin(lat), np.cos(lat)
        k = (abs(sz) ** BODY_P + cz**BODY_P) ** (1 / BODY_P)
        g, h = cz / k, sz / k
        x, y = ring(th, wide * g, deep * g, deep * g, BODY_N, BODY_N)
        y = y + BODY_Y
        z = BODY_Z + h * (BODY_LOW if h < 0 else BODY_TOP)
        rows.append(np.stack([x, y, np.full_like(x, z)], 1))
    return loft(np.array(rows), True, True)


def body_front(x: Array, z: Array, m: Measures) -> tuple[Array, Array]:
    """Point and outward normal of the belly in front of (x, z)."""
    wide, deep = m.trunk

    def depth(px: Array, pz: Array) -> Array:
        g = _body_scale(pz)
        inner = np.maximum(1 - np.abs(px / np.maximum(wide * g, 1e-6)) ** BODY_N, 1e-6)
        return BODY_Y - deep * g * inner ** (1 / BODY_N)

    x, z = np.asarray(x, float), np.asarray(z, float)
    e = 1e-3
    dx = (depth(x + e, z) - depth(x - e, z)) / (2 * e)
    dz = (depth(x, z + e) - depth(x, z - e)) / (2 * e)
    nrm = np.stack([dx, -np.ones_like(dx), dz], -1)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    return np.stack([x, depth(x, z), z], -1), nrm


def neck() -> MeshData:
    """Dark bellows hidden under the head; it only shows when the head lifts."""
    prof = [(0.0, 0.56)]
    for k in range(5):
        z = 0.62 + k * 0.045
        prof += [(0.235, z), (0.215, z + 0.0225)]
    prof += [(0.235, 0.845), (0.0, 0.845)]
    return lathe(np.array(prof), np.array([0.0, BODY_Y, 0.0]), np.array([0.0, 0.0, 1.0]), 64)


def collar(m: Measures) -> Array:
    """The path of a soft roll around the neck, under the chin: it lies on the body, lower in
    front than at the nape."""
    if m.collar is None:
        raise ValueError("a BIP without a collar")
    height, radius = m.collar
    wide, deep = m.trunk
    th = np.arange(44) * TAU / 44
    z = height + 0.045 * (1 + np.sin(th)) / 2
    g = _body_scale(z)
    x, y = ring(th, 1.0, 1.0, 1.0, BODY_N, BODY_N)
    sunk = 0.30 * radius
    return np.stack([x * (wide * g - sunk), y * (deep * g - sunk) + BODY_Y, z], 1)


# --------------------------------------------------------------------------- limbs

ARM_Y, ARM_Z = -0.03, 0.6875
ARM_ANGLE, ARM_BEND, ARM_CUT = np.radians(19.0), np.radians(7.0), np.radians(7.0)
ELBOW_S, WRIST_S, TIP_S = 0.150, 0.382, 0.517


def arm_frame(side: int, s: float, m: Measures) -> tuple[Array, Array, Array]:
    """Centre of the arm at distance `s` from the shoulder, its direction and its outward normal."""

    def angle(at: Array) -> Array:
        t = np.clip((at - ELBOW_S) / (WRIST_S - ELBOW_S), 0, 1)
        return ARM_ANGLE + ARM_BEND * t * t * (3 - 2 * t)

    steps = np.linspace(0, s, 65)
    a = angle((steps[:-1] + steps[1:]) / 2)
    x = m.shoulder + np.sum(np.sin(a) * np.diff(steps))
    z = ARM_Z - np.sum(np.cos(a) * np.diff(steps))
    end = float(angle(np.array(s)))
    centre = np.array([side * x, ARM_Y, z])
    along = np.array([side * np.sin(end), 0.0, -np.cos(end)])
    outward = np.array([side * np.cos(end), 0.0, np.sin(end)])
    return centre, along, outward


def arm_tube(side: int, profile: Array, m: Measures, seg: int = 72) -> MeshData:
    """Revolve a (radius, distance) profile around the slightly bent axis of the arm."""
    th = np.arange(seg) * TAU / seg
    rings = []
    for r, s in profile:
        centre, along, outward = arm_frame(side, float(s), m)
        t = (
            np.clip((s - ELBOW_S) / (WRIST_S - ELBOW_S), 0, 1) * ARM_CUT
        )  # the cuff is cut at a slant
        outward = outward * np.cos(t) - along * np.sin(t)
        circle = np.cos(th)[:, None] * outward + np.sin(th)[:, None] * np.array([0.0, 1.0, 0.0])
        rings.append(centre + circle * max(r, 1e-4))
    return loft(np.array(rings), True, True)


def arm(side: int, m: Measures) -> dict[str, MeshData]:
    """Blue sleeve, white forearm and blue mitten, each a separate rigid part."""
    sleeve = fillet(
        [
            (0.0, -0.105, 0),
            (0.085, -0.095, 0.05),
            (0.112, 0.01, 0.06),
            (0.1305, 0.135, 0.03),
            (0.1305, ELBOW_S, 0),
        ],
        8,
    )
    quarter = np.linspace(0, np.pi / 2, 14)[1:]  # the sleeve ends in a ball centred on the elbow
    sleeve = np.concatenate(
        [sleeve, np.stack([0.1305 * np.cos(quarter), ELBOW_S + 0.1305 * np.sin(quarter)], 1)]
    )
    s = np.linspace(0, 1, 46)
    radius = 0.1375 + (0.1530 - 0.1375) * s + 0.0185 * np.sin(np.pi * s)
    barrel = [
        (0.0, 0.175, 0),
        (0.118, 0.175, 0.002),
        (0.121, 0.152, 0.004),
        (0.1285, 0.1435, 0.005),
    ]
    barrel += [(r, 0.150 + (0.382 - 0.150) * t, 0.0) for r, t in zip(radius, s, strict=True)]
    barrel += [
        (0.1430, 0.389, 0.005),
        (0.1365, 0.381, 0.004),
        (0.133, 0.355, 0.002),
        (0.0, 0.355, 0),
    ]
    t = np.linspace(0, np.pi / 2, 26)
    inner = np.linspace(-np.pi / 2, 0, 16)[
        :-1
    ]  # and the mitten starts as a ball centred on the wrist
    hand = [(0.1440 * np.cos(a), 0.378 + 0.1440 * np.sin(a)) for a in inner]
    hand += [(0.1440 * np.cos(a) ** 0.94, 0.378 + 0.139 * np.sin(a) ** 0.97) for a in t]
    return {
        "sleeve": arm_tube(side, densify(sleeve, 0.02), m),
        "forearm": arm_tube(side, densify(fillet(barrel, 4), 0.02), m),
        "hand": arm_tube(side, np.array(hand), m),
    }


LEG_Y = -0.02
DOME_Z, DOME_H, DOME_R, DOME_D = 0.057, 0.345, 0.2590, 0.262


def _foot_outline(
    th: Array, half: float, front: float, back: float, n: float = 2.35
) -> tuple[Array, Array]:
    return ring(th, half, back, front, n, n)


def leg(side: int, m: Measures) -> dict[str, MeshData]:
    """White dome, blue toe-capped boot with its sole, and the blue hip sleeve."""
    cx = side * m.leg
    cols = 96
    th = np.arange(cols) * TAU / cols

    lat = np.linspace(-0.10, np.pi / 2 * 0.99, 34)
    dome = np.array(
        [
            np.stack(
                [
                    cx + DOME_R * np.cos(b) * np.cos(th),
                    LEG_Y + DOME_D * np.cos(b) * np.sin(th),
                    np.full(cols, DOME_Z + DOME_H * np.sin(b)),
                ],
                1,
            )
            for b in lat
        ]
    )

    sole_rows = []
    sole = densify(
        fillet(
            [
                (-0.25, 0.0, 0),
                (0.0, 0.0, 0.016),
                (0.005, 0.024, 0.02),
                (0.0, 0.046, 0.014),
                (-0.030, 0.048, 0),
            ],
            8,
        ),
        0.02,
    )
    for off, z in sole:
        k = max(off, -0.25)
        x, y = _foot_outline(th, 0.266 + k, 0.345 + k, 0.262 + k)
        sole_rows.append(np.stack([cx + x, LEG_Y + y, np.full(cols, z)], 1))

    front = np.maximum(-np.sin(th), 0)
    z_edge = 0.088 + 0.104 * front**1.06
    ax, ay = _foot_outline(th, 0.2615, 0.338, 0.257)
    lift = np.sqrt(np.maximum(1 - ((z_edge - DOME_Z) / DOME_H) ** 2, 0))
    bx = (DOME_R * lift + 0.009) * np.cos(th)
    by = (DOME_D * lift + 0.009) * np.sin(th)
    boot_rows = [np.stack([cx + ax * 0.93, LEG_Y + ay * 0.93, np.full(cols, 0.045)], 1)]
    for q in np.linspace(0, 1, 26):
        h, v = np.cos(q * np.pi / 2) ** 0.92, np.sin(q * np.pi / 2) ** 0.92
        boot_rows.append(
            np.stack(
                [cx + bx + (ax - bx) * h, LEG_Y + by + (ay - by) * h, 0.051 + (z_edge - 0.051) * v],
                1,
            )
        )
    for k in range(1, 7):  # lip rolling into the dome
        a = k / 6 * np.pi * 0.62
        inward, down = 0.010 * np.sin(a) + 0.004 * k / 6, 0.010 * (1 - np.cos(a))
        boot_rows.append(
            np.stack(
                [cx + bx - np.cos(th) * inward, LEG_Y + by - np.sin(th) * inward, z_edge - down], 1
            )
        )

    hip = fillet(
        [
            (0.0, -0.10, 0),
            (0.142, -0.10, 0.01),
            (0.150, 0.02, 0.05),
            (0.122, 0.115, 0.05),
            (0.0, 0.135, 0),
        ],
        8,
    )

    def sized(rows: Array) -> Array:
        """Around the axis of the leg: a smaller boot is as tall."""
        if m.boot == 1.0:
            return rows
        axis = np.array([cx, LEG_Y, 0.0])
        return axis + (rows - axis) * [m.boot, m.boot, 1.0]

    return {
        "dome": loft(sized(dome), True, True),
        "sole": loft(sized(np.array(sole_rows)), True, True),
        "boot": loft(sized(np.array(boot_rows)), False, False),
        "hip": lathe(
            densify(hip, 0.02),
            np.array([side * m.hip, -0.015, 0.335]),
            np.array([side * -0.12, 0.0, 1.0]),
            72,
        ),
    }
