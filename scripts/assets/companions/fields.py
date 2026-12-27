"""Shapes written as distances: a field says how far every point is from a surface.

A field is a function of an (N, 3) array of points; it answers one number a point, negative
inside. Shapes melt into each other, are carved, bent and wrinkled by simple arithmetic, and
the slope of the field gives the exact normal of the surface, however light its mesh becomes.

Units and axes are the companions' own: X to the viewer's right, -Y towards the viewer, Z up
from the ground.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np

Array = np.ndarray
Field = Callable[[Array], Array]
TAU = 2.0 * np.pi

# --------------------------------------------------------------------------- turning


def turn(axis: str, degrees: float) -> Array:
    """Rotation matrix around one axis."""
    a = np.radians(degrees)
    c, s = np.cos(a), np.sin(a)
    return {
        "x": np.array([[1, 0, 0], [0, c, -s], [0, s, c]]),
        "y": np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]),
        "z": np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]),
    }[axis]


def aimed(direction: Sequence[float], up: Sequence[float] = (0, 0, 1)) -> Array:
    """Rotation that sends Z onto a direction, keeping X across `up`."""
    z = np.array(direction, float)
    z /= np.linalg.norm(z)
    x = np.cross(np.array(up, float), z)
    if np.linalg.norm(x) < 1e-6:
        x = np.cross([0.0, 1.0, 0.0], z)
    x /= np.linalg.norm(x)
    return np.stack([x, np.cross(z, x), z], 1)


def placed(field: Field, offset: Sequence[float] = (0, 0, 0), matrix: Array | None = None) -> Field:
    """The same shape turned, then moved."""
    o = np.array(offset, float)
    if matrix is None:
        return lambda p: field(p - o)
    m = np.array(matrix, float)
    return lambda p: field((p - o) @ m)


def mirrored(field: Field) -> Field:
    """A shape given on the viewer's right, on both sides."""
    return lambda p: field(np.stack([np.abs(p[:, 0]), p[:, 1], p[:, 2]], 1))


# --------------------------------------------------------------------------- solids


def ball(centre: Sequence[float], radius: float) -> Field:
    """Sphere."""
    c = np.array(centre, float)
    return lambda p: np.linalg.norm(p - c, axis=1) - radius


def egg(centre: Sequence[float], radii: Sequence[float], matrix: Array | None = None) -> Field:
    """Ellipsoid (a distance near its surface)."""
    c, r = np.array(centre, float), np.array(radii, float)

    def field(p: Array) -> Array:
        q = p - c if matrix is None else (p - c) @ matrix
        a = np.linalg.norm(q / r, axis=1)
        b = np.linalg.norm(q / (r * r), axis=1)
        return a * (a - 1) / np.maximum(b, 1e-9)

    return field


def pebble(
    centre: Sequence[float], radii: Sequence[float], power: float = 2.6, matrix: Array | None = None
) -> Field:
    """Ellipsoid whose sides are fuller (power above 2) or thinner."""
    c, r = np.array(centre, float), np.array(radii, float)

    def field(p: Array) -> Array:
        q = np.abs(p - c if matrix is None else (p - c) @ matrix) / r
        s = np.maximum((q**power).sum(axis=1), 1e-12)
        k = s ** (1 / power)
        slope = np.linalg.norm((q ** (power - 1)) / r, axis=1) * s ** (1 / power - 1)
        return (k - 1) / np.maximum(slope, 1e-3)

    return field


def rod(a: Sequence[float], b: Sequence[float], ra: float, rb: float | None = None) -> Field:
    """Round-ended rod, as thick as asked at each end."""
    pa, pb = np.array(a, float), np.array(b, float)
    d, r1 = pb - pa, ra if rb is None else rb
    length = float(d @ d)

    def field(p: Array) -> Array:
        t = np.clip(((p - pa) @ d) / length, 0, 1)
        return np.linalg.norm(p - pa - t[:, None] * d, axis=1) - (ra + (r1 - ra) * t)

    return field


def slab(
    centre: Sequence[float], half: Sequence[float], radius: float, matrix: Array | None = None
) -> Field:
    """Box with rounded edges."""
    c, h = np.array(centre, float), np.array(half, float) - radius

    def field(p: Array) -> Array:
        q = np.abs(p - c if matrix is None else (p - c) @ matrix) - h
        outside = np.linalg.norm(np.maximum(q, 0), axis=1)
        return outside + np.minimum(q.max(axis=1), 0) - radius

    return field


def hoop(
    centre: Sequence[float], radius: float, thick: float, matrix: Array | None = None, flat: float = 1
) -> Field:
    """Torus around Z; `flat` below 1 lays it down."""
    c = np.array(centre, float)

    def field(p: Array) -> Array:
        q = p - c if matrix is None else (p - c) @ matrix
        ring = np.hypot(q[:, 0], q[:, 1]) - radius
        return (np.hypot(ring, q[:, 2] / flat) - thick) * min(flat, 1.0)

    return field


class Outline:
    """A closed outline in a plane, as a distance (negative inside): looked up in a table for
    the many points of a grid, measured exactly for the few points of a mesh."""

    EXACT = 40_000

    def __init__(self, points: Sequence[Sequence[float]], cells: int = 420, margin: float = 0.35):
        pts = np.asarray(points, float)
        self.points, self.grown = pts, 0.0
        low, high = pts.min(axis=0) - margin, pts.max(axis=0) + margin
        self.low, self.step = low, float((high - low).max() / cells)
        shape = np.ceil((high - low) / self.step).astype(int) + 1
        gx, gy = (low[k] + np.arange(shape[k]) * self.step for k in (0, 1))
        x, y = np.meshgrid(gx, gy, indexing="ij")
        self.table = self._measured(np.stack([x.ravel(), y.ravel()], 1)).reshape(shape)

    def _measured(self, q: Array) -> Array:
        best = np.full(len(q), np.inf)
        inside = np.zeros(len(q), bool)
        for a, b in zip(self.points, np.roll(self.points, -1, axis=0), strict=True):
            d = b - a
            t = np.clip(((q - a) @ d) / max(float(d @ d), 1e-12), 0, 1)
            best = np.minimum(best, ((q - a - t[:, None] * d) ** 2).sum(axis=1))
            crosses = (a[1] > q[:, 1]) != (b[1] > q[:, 1])
            if abs(d[1]) > 1e-12:
                inside ^= crosses & (q[:, 0] < d[0] * (q[:, 1] - a[1]) / d[1] + a[0])
        best = np.sqrt(best)
        return np.where(inside, -best, best)

    def wider(self, by: float) -> Outline:
        """The same outline, further out everywhere; its corners stay round."""
        out = object.__new__(Outline)
        out.points, out.low, out.step = self.points, self.low, self.step
        out.grown, out.table = self.grown + by, self.table
        return out

    def __call__(self, u: Array, v: Array) -> Array:
        return self._read(u, v) - self.grown

    def _read(self, u: Array, v: Array) -> Array:
        if len(u) <= self.EXACT:
            return self._measured(np.stack([u, v], 1))
        fu, fv = (u - self.low[0]) / self.step, (v - self.low[1]) / self.step
        nu, nv = self.table.shape
        cu, cv = np.clip(fu, 0, nu - 1.001), np.clip(fv, 0, nv - 1.001)
        i, j = cu.astype(int), cv.astype(int)
        a, b = cu - i, cv - j
        t = self.table
        near = (t[i, j] * (1 - a) + t[i + 1, j] * a) * (1 - b) + (
            t[i, j + 1] * (1 - a) + t[i + 1, j + 1] * a
        ) * b
        return near + np.hypot(fu - cu, fv - cv) * self.step


def revolved(outline: Outline, depth: float = 1.0, centre: Sequence[float] = (0, 0, 0)) -> Field:
    """A (radius, height) outline turned around Z, flattened front to back by `depth`."""
    c, k = np.array(centre, float), min(depth, 1.0)

    def field(p: Array) -> Array:
        q = p - c
        r = np.hypot(q[:, 0], q[:, 1] / depth)
        return outline(r, q[:, 2]) * (k + (1 - k) * np.abs(q[:, 0]) / np.maximum(r, 1e-6))

    return field


def cut_out(outline: Outline, half: float, radius: float, depth: float = 0.0) -> Field:
    """An outline of the picture (x, z), given a thickness around the depth `depth`."""

    def field(p: Array) -> Array:
        u = outline(p[:, 0], p[:, 2]) + radius
        w = np.abs(p[:, 1] - depth) - half + radius
        return np.minimum(np.maximum(u, w), 0) + np.hypot(np.maximum(u, 0), np.maximum(w, 0)) - radius

    return field


def puffed(line: Sequence[Sequence[float]] | Array, thick: float, depth: float = 0.0, cells: int = 210) -> Field:
    """A cushion: an outline of the picture blown up from inside, as a sewn balloon would be, to
    `thick` at its fullest. Its thickness follows the pressure of a skin held by its edge (the
    solution of a Poisson equation), so it has no ridge, however thin or bent the outline."""
    outline = Outline(line, cells=cells, margin=0.12)
    inside = outline.table < 0
    rise = np.zeros_like(outline.table)
    # red and black relaxation, over-relaxed: each half of the points leans on the other
    i, j = np.indices(rise.shape)
    halves = [inside & ((i + j) % 2 == k) for k in (0, 1)]
    for mask in halves:
        mask[[0, -1], :] = mask[:, [0, -1]] = False
    for _ in range(900):
        for mask in halves:
            near = np.zeros_like(rise)
            near[1:-1, 1:-1] = (rise[:-2, 1:-1] + rise[2:, 1:-1] + rise[1:-1, :-2] + rise[1:-1, 2:] + 1) / 4
            rise[mask] += 1.94 * (near - rise)[mask]
    edge = inside & (outline.table > -1.6 * outline.step)
    steep = float((rise[edge] / np.maximum(-outline.table[edge], 1e-6)).mean())
    rise = np.where(inside, rise, -outline.table * steep) / float(rise.max()) * thick * thick
    low, step = outline.low, outline.step
    last = np.array(rise.shape) - 1

    def weights(t: Array) -> list[Array]:
        return [(1 - t) ** 3 / 6, (3 * t**3 - 6 * t**2 + 4) / 6, (-3 * t**3 + 3 * t**2 + 3 * t + 1) / 6, t**3 / 6]

    def height(u: Array, v: Array) -> Array:
        """The table read through cubic splines: its slope has no step."""
        fu = np.clip((u - low[0]) / step, 1, last[0] - 1.001)
        fv = np.clip((v - low[1]) / step, 1, last[1] - 1.001)
        a, b = fu.astype(int), fv.astype(int)
        across, up = weights(fu - a), weights(fv - b)
        out = np.zeros_like(u)
        for m in range(4):
            for n in range(4):
                out += across[m] * up[n] * rise[np.clip(a + m - 1, 0, last[0]), np.clip(b + n - 1, 0, last[1])]
        return out

    def field(p: Array) -> Array:
        y = p[:, 1] - depth
        u, v = p[:, 0], p[:, 2]
        gu = (height(u + step, v) - height(u - step, v)) / (2 * step)
        gv = (height(u, v + step) - height(u, v - step)) / (2 * step)
        size = np.sqrt(gu * gu + gv * gv + 4 * y * y)
        return (y * y - height(u, v)) / np.maximum(size, 0.35 * thick)

    return field


def along(
    path: Array, radii: Sequence[float] | Array, flat: float = 1.0, up: Sequence[float] = (0, -1, 0)
) -> Field:
    """A round lock along a path: `radii` is its thickness at each point; `flat` squashes it
    towards `up`."""
    pts, r = np.asarray(path, float), np.asarray(radii, float)
    n = np.array(up, float) / np.linalg.norm(up)

    def field(p: Array) -> Array:
        best = np.full(len(p), np.inf)
        for a, b, ra, rb in zip(pts[:-1], pts[1:], r[:-1], r[1:], strict=True):
            d = b - a
            t = np.clip(((p - a) @ d) / max(float(d @ d), 1e-12), 0, 1)
            q = p - a - t[:, None] * d
            high = q @ n
            q = q + np.outer(high * (1 / flat - 1), n)
            best = np.minimum(best, (np.linalg.norm(q, axis=1) - (ra + (rb - ra) * t)) * min(flat, 1.0))
        return best

    return field


# --------------------------------------------------------------------------- joining


def union(*fields: Field) -> Field:
    """Everything that is in one shape or another."""

    def field(p: Array) -> Array:
        out = fields[0](p)
        for f in fields[1:]:
            out = np.minimum(out, f(p))
        return out

    return field


def melted(k: float, *fields: Field) -> Field:
    """Shapes whose meeting is rounded over a width `k`."""

    def field(p: Array) -> Array:
        out = fields[0](p)
        for f in fields[1:]:
            other = f(p)
            h = np.maximum(k - np.abs(out - other), 0) / k
            out = np.minimum(out, other) - h * h * h * k / 6
        return out

    return field


def carved(field: Field, tool: Field, k: float = 0.0) -> Field:
    """A shape minus another, its new edge rounded over `k`."""

    def out(p: Array) -> Array:
        a, b = field(p), -tool(p)
        if k <= 0:
            return np.maximum(a, b)
        h = np.maximum(k - np.abs(a - b), 0) / k
        return np.maximum(a, b) + h * h * h * k / 6

    return out


def common(field: Field, other: Field, k: float = 0.0) -> Field:
    """What two shapes share."""
    return carved(field, lambda p: -other(p), k)


def grown(field: Field, by: float) -> Field:
    """The same shape, thicker (or thinner) everywhere."""
    return lambda p: field(p) - by


def peel(field: Field, low: float, high: float) -> Field:
    """What lies between two distances of a surface: a shell over it."""
    middle, half = (low + high) / 2, (high - low) / 2
    return lambda p: np.abs(field(p) - middle) - half


def rim(field: Field, outline: Outline, radius: float, front: bool = True, flat: float = 1.0) -> Field:
    """A round bead that follows an outline of the picture on a surface."""

    def out(p: Array) -> Array:
        d = np.hypot(outline(p[:, 0], p[:, 2]), field(p) / flat) - radius
        return np.where(p[:, 1] > 0.02, np.maximum(d, p[:, 1]), d) if front else d

    return out


def wrinkled(field: Field, relief: Callable[[Array], Array]) -> Field:
    """A surface raised by `relief` (a small distance, outwards)."""
    return lambda p: field(p) - relief(p)


# --------------------------------------------------------------------------- reading


def slope(field: Field, points: Array, reach: float = 5e-3) -> Array:
    """Unit normals: which way the distance grows."""
    out = np.empty_like(points)
    for k in range(3):
        step = np.zeros(3)
        step[k] = reach
        out[:, k] = field(points + step) - field(points - step)
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)


def settled(field: Field, points: Array, rounds: int = 3, reach: float = 1e-3) -> Array:
    """Points brought exactly onto the surface."""
    at = points.copy()
    for _ in range(rounds):
        grad = np.empty_like(at)
        for k in range(3):
            step = np.zeros(3)
            step[k] = reach
            grad[:, k] = (field(at + step) - field(at - step)) / (2 * reach)
        size = np.maximum((grad**2).sum(axis=1), 0.05)
        at -= np.clip(field(at) / size, -0.03, 0.03)[:, None] * grad
    return at


def bend(field: Field, points: Array, reach: float) -> Array:
    """How much the surface turns over a distance `reach`: above 0 on an edge, below in a fold."""
    here = field(points)
    total = np.zeros(len(points))
    for k in range(3):
        step = np.zeros(3)
        step[k] = reach
        total += field(points + step) + field(points - step) - 2 * here
    return total / reach


def seen_from(field: Field, x: float, z: float, near: float = -1.6, far: float = 1.6) -> Array:
    """The point of a surface one sees at (x, z) from the front."""
    y = np.linspace(near, far, 1600)
    d = field(np.stack([np.full_like(y, x), y, np.full_like(y, z)], 1))
    inside = np.nonzero(d <= 0)[0]
    if len(inside) == 0:
        raise ValueError(f"nothing in front of x={x:.3f} z={z:.3f}")
    i = int(inside[0])
    if i == 0:
        return np.array([x, y[0], z])
    t = d[i - 1] / (d[i - 1] - d[i])
    return np.array([x, y[i - 1] + t * (y[i] - y[i - 1]), z])


# --------------------------------------------------------------------------- drawing in a plane


def smooth_line(points: Sequence[Sequence[float]], count: int = 60, closed: bool = False) -> Array:
    """A Catmull-Rom curve through the points, evenly spread along its length."""
    pts = np.asarray(points, float)
    n = len(pts)
    if closed:
        ring = np.concatenate([pts[-1:], pts, pts[:2]])
        spans = n
    else:
        ring = np.concatenate([2 * pts[:1] - pts[1:2], pts, 2 * pts[-1:] - pts[-2:-1]])
        spans = n - 1
    t = np.linspace(0, 1, 24, endpoint=False)[:, None]
    out = []
    for i in range(spans):
        a, b, c, d = ring[i], ring[i + 1], ring[i + 2], ring[i + 3]
        out.append(
            0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t**2 + (3 * b - a - 3 * c + d) * t**3)
        )
    line = np.concatenate(out)
    if not closed:
        line = np.concatenate([line, pts[-1:]])
    walk = np.concatenate([line, line[:1]]) if closed else line
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(walk, axis=0), axis=1))])
    at = np.linspace(0, s[-1], count, endpoint=not closed)
    return np.stack([np.interp(at, s, walk[:, k]) for k in range(pts.shape[1])], 1)


def rounded(points: Sequence[Sequence[float]], radii: Sequence[float] | float, seg: int = 8) -> Array:
    """A closed polygon whose corners are rounded."""
    pts = np.asarray(points, float)
    n = len(pts)
    each = [float(radii)] * n if np.isscalar(radii) else list(radii)
    out = []
    for i in range(n):
        p, u, v = pts[i], pts[i - 1] - pts[i], pts[(i + 1) % n] - pts[i]
        lu, lv = np.linalg.norm(u), np.linalg.norm(v)
        u, v = u / lu, v / lv
        half = np.arccos(np.clip(u @ v, -1, 1)) / 2
        cut = min(each[i] / max(np.tan(half), 1e-6), 0.49 * lu, 0.49 * lv)
        a, b = p + u * cut, p + v * cut
        for t in np.linspace(0, 1, seg):
            out.append((1 - t) ** 2 * a + 2 * t * (1 - t) * p + t**2 * b)
    return np.array(out)


def evenly(points: Sequence[Sequence[float]] | Array, count: int, closed: bool = False) -> Array:
    """The same line, its points spread evenly along it (its curves must already be drawn)."""
    line = np.asarray(points, float)
    walk = np.concatenate([line, line[:1]]) if closed else line
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(walk, axis=0), axis=1))])
    at = np.linspace(0, s[-1], count, endpoint=not closed)
    return np.stack([np.interp(at, s, walk[:, k]) for k in range(line.shape[1])], 1)


def drawn(*strokes: Sequence[Sequence[float]] | Array) -> Array:
    """One outline from several strokes, laid end to end."""
    return np.concatenate([np.asarray(s, float).reshape(-1, 2) for s in strokes])


def arch(start: Sequence[float], end: Sequence[float], count: int = 40) -> Array:
    """A quarter of an ellipse: it leaves `start` upright and lands flat on `end`."""
    (x0, y0), (x1, y1) = start, end
    a = np.linspace(0, np.pi / 2, count)
    return np.stack([x1 + (x0 - x1) * np.cos(a), y0 + (y1 - y0) * np.sin(a)], 1)


def noise(points: Array, scale: float, seed: float = 0.0) -> Array:
    """Soft, repeatable irregularity between -1 and 1."""
    q = points * scale + seed
    a = np.sin(q[:, 0] * 1.7 + 1.3 * np.sin(q[:, 1] * 1.1 + seed)) * np.cos(q[:, 2] * 1.3 + 0.7 * q[:, 1])
    b = np.sin(q[:, 0] * 2.9 - q[:, 2] * 2.3 + 1.7) * np.cos(q[:, 1] * 3.1 + q[:, 2])
    return 0.65 * a + 0.35 * b


def ease(x: Array, low: float, high: float) -> Array:
    """0 below `low`, 1 above `high`, smooth between."""
    t = np.clip((x - low) / (high - low), 0, 1)
    return t * t * (3 - 2 * t)
