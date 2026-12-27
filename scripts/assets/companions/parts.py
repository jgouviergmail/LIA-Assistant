"""Parts of a companion: a shape on a bone, meshed, lightened, and lit by the sky it sees.

A part keeps the exact normals of its full shape, so that a light mesh still shades as a round
one. Each of its points also carries two coordinates (what they mean belongs to the material),
a tint between the two colours of its material, and how worn it is: edges above a half, folds
below.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

import bmesh
import bpy
import numpy as np
import openvdb
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import tessellate_polygon

from .fields import Field, bend, settled, slope

Array = np.ndarray
Reading = Callable[[Array], Array]
MIRROR = np.array([-1.0, 1.0, 1.0])


@dataclass
class Part:
    """One rigid part of one material, carried by one bone."""

    name: str
    bone: str
    material: str
    verts: Array
    tris: Array
    normals: Array
    coords: Array
    tint: Array
    worn: Array

    @property
    def size(self) -> tuple[int, int]:
        return len(self.verts), len(self.tris)


def tidy(part: Part) -> Part:
    """Only the points its triangles use, each with a normal one unit long: a point where the
    surface folds on itself looks the way its triangles do."""
    used, tris = np.unique(part.tris, return_inverse=True)
    normals = part.normals[used].astype(float)
    tris = tris.reshape(-1, 3)
    verts = part.verts[used]
    long = np.linalg.norm(normals, axis=1)
    lost = long < 0.5
    if lost.any():
        a, b, c = (verts[tris[:, k]] for k in range(3))
        faces = np.cross(b - a, c - a)
        around = np.zeros_like(normals)
        for k in range(3):
            np.add.at(around, tris[:, k], faces)
        normals[lost] = around[lost]
        long = np.linalg.norm(normals, axis=1)
    normals = np.where(long[:, None] > 1e-12, normals / np.maximum(long, 1e-12)[:, None], [0.0, 0.0, 1.0])
    return replace(part, verts=verts, tris=tris, normals=normals, coords=part.coords[used], tint=part.tint[used], worn=part.worn[used])


# --------------------------------------------------------------------------- meshing


def polygons(field: Field, low: Sequence[float], high: Sequence[float], step: float) -> tuple[Array, Array]:
    """The surface of a field as triangles, its points exactly on it."""
    lo, hi = np.array(low, float), np.array(high, float)
    dims = np.ceil((hi - lo) / step).astype(int) + 1
    axes = [lo[k] + np.arange(dims[k]) * step for k in range(3)]
    out = np.empty(tuple(dims), np.float32)
    across = np.stack(np.meshgrid(axes[1], axes[2], indexing="ij"), -1).reshape(-1, 2)
    block = max(1, 1_200_000 // len(across))
    for first in range(0, dims[0], block):
        xs = axes[0][first : first + block]
        p = np.empty((len(xs) * len(across), 3))
        p[:, 0] = np.repeat(xs, len(across))
        p[:, 1:] = np.tile(across, (len(xs), 1))
        out[first : first + block] = field(p).reshape(len(xs), dims[1], dims[2])
    grid = openvdb.FloatGrid(float(step * 3))
    grid.copyFromArray(np.clip(out, -step * 3, step * 3))
    points, threes, fours = grid.convertToPolygons(isovalue=0.0, adaptivity=0.0)
    points = np.asarray(points, float) * step + lo
    fours = np.asarray(fours, int)
    tris = np.concatenate(
        [np.asarray(threes, int).reshape(-1, 3), fours[:, [0, 1, 2]], fours[:, [0, 2, 3]]]
    )
    if len(tris) == 0:
        raise ValueError("an empty shape")
    return settled(field, points), tris


def _facing(verts: Array, tris: Array, normals: Array) -> Array:
    """Every triangle turned the way its normals look."""
    a, b, c = (verts[tris[:, k]] for k in range(3))
    wrong = (np.cross(b - a, c - a) * normals[tris].sum(axis=1)).sum(axis=1) < 0
    tris = tris.copy()
    tris[wrong] = tris[wrong][:, ::-1]
    return tris


def _thinned(verts: Array, tris: Array, budget: int, symmetric: bool) -> tuple[Array, Array]:
    """Spend the triangles where the shape turns."""
    if budget >= len(tris):
        return verts, tris
    mesh = bpy.data.meshes.new("full")
    mesh.from_pydata(verts.tolist(), [], tris.tolist())
    obj = bpy.data.objects.new("full", mesh)
    bpy.context.scene.collection.objects.link(obj)
    light = obj.modifiers.new("light", "DECIMATE")
    light.ratio = budget / len(tris)
    light.use_symmetry, light.symmetry_axis = symmetric, "X"
    bpy.context.view_layer.update()
    thin = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    thin.calc_loop_triangles()
    points = np.empty(len(thin.vertices) * 3)
    thin.vertices.foreach_get("co", points)
    corners = np.empty(len(thin.loop_triangles) * 3, int)
    thin.loop_triangles.foreach_get("vertices", corners)
    bpy.data.objects.remove(obj)
    bpy.data.meshes.remove(mesh)
    return points.reshape(-1, 3), corners.reshape(-1, 3)


def _used(verts: Array, tris: Array) -> tuple[Array, Array, Array]:
    """Only the points a triangle still needs."""
    keep = np.unique(tris)
    rank = np.full(len(verts), -1)
    rank[keep] = np.arange(len(keep))
    return verts[keep], rank[tris], keep


def sculpted(
    name: str,
    bone: str,
    material: str,
    field: Field,
    low: Sequence[float],
    high: Sequence[float],
    step: float,
    budget: int,
    *,
    symmetric: bool = False,
    coords: Reading | None = None,
    tint: Reading | None = None,
    behind: Field | None = None,
    wear: float = 0.04,
) -> Part:
    """A part meshed from its field. `behind` is what hides it for good on the same bone: the
    triangles buried in it are dropped."""
    verts, tris = polygons(field, low, high, step)
    if behind is not None:
        buried = behind(verts) < -0.012
        tris = tris[~buried[tris].all(axis=1)]
        verts, tris, _ = _used(verts, tris)
    verts, tris = _thinned(verts, tris, budget, symmetric)
    verts = settled(field, verts)
    verts, tris, _ = _used(verts, tris)
    normals = slope(field, verts)
    tris = _facing(verts, tris, normals)
    return Part(
        name,
        bone,
        material,
        verts,
        tris,
        normals,
        np.zeros((len(verts), 2)) if coords is None else np.clip(coords(verts), 0, 1),
        np.zeros(len(verts)) if tint is None else np.clip(tint(verts), 0, 1),
        np.clip(0.5 + bend(field, verts, wear) * 0.35, 0, 1),
    )


def shaped(
    name: str,
    bone: str,
    material: str,
    verts: Array,
    faces: Sequence[Sequence[int]] | Array,
    *,
    coords: Array | None = None,
    tint: Array | float = 0.0,
    worn: Array | float = 0.5,
    normals: Array | None = None,
) -> Part:
    """A part given point by point; without normals, they are those of its faces, averaged, and
    turned outwards."""
    verts = np.asarray(verts, float)
    tris = np.array([(f[0], f[i], f[i + 1]) for f in faces for i in range(1, len(f) - 1)])
    if normals is None:
        a, b, c = (verts[tris[:, k]] for k in range(3))
        middle = verts.mean(axis=0)
        if (np.cross(b - a, c - a) * (a - middle)).sum() < 0:  # its faces looked inwards
            tris = tris[:, ::-1].copy()
            a, c = c, a
        cross = np.cross(b - a, c - a)
        _, same = np.unique(np.round(verts, 5), axis=0, return_inverse=True)
        same = same.ravel()
        total = np.zeros((same.max() + 1, 3))
        for k in range(3):
            np.add.at(total, same[tris[:, k]], cross)
        normals = total[same]
    normals = normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
    n = len(verts)
    return Part(
        name,
        bone,
        material,
        verts,
        _facing(verts, tris, normals),
        normals,
        np.zeros((n, 2)) if coords is None else np.clip(coords, 0, 1),
        np.full(n, float(tint)) if np.isscalar(tint) else np.clip(tint, 0, 1),
        np.full(n, float(worn)) if np.isscalar(worn) else np.clip(worn, 0, 1),
    )


def mirror(part: Part, bone: str | None = None) -> Part:
    """The same part on the other side."""
    return replace(
        part,
        bone=part.bone if bone is None else bone,
        verts=part.verts * MIRROR,
        normals=part.normals * MIRROR,
        tris=part.tris[:, ::-1].copy(),
    )


def both(part: Part) -> list[Part]:
    """A limb on its two sides: built on the viewer's right, the companion's left (`.L`)."""
    stem = part.bone.rpartition(".")[0]
    return [part, mirror(part, f"{stem}.R")] if stem else [part, mirror(part)]


# --------------------------------------------------------------------------- swept shapes


def frames(path: Array, up: Sequence[float] | Array) -> tuple[Array, Array, Array]:
    """Along a path: its direction, and two unit vectors across it, the first one near `up`."""
    ahead = np.gradient(path, axis=0)
    ahead /= np.maximum(np.linalg.norm(ahead, axis=1, keepdims=True), 1e-12)
    ups = np.broadcast_to(np.array(up, float), path.shape)
    high = ups - ahead * (ups * ahead).sum(axis=1, keepdims=True)
    high /= np.maximum(np.linalg.norm(high, axis=1, keepdims=True), 1e-12)
    return ahead, high, np.cross(ahead, high)


def swept(
    name: str,
    bone: str,
    material: str,
    path: Array,
    wide: Array | float,
    thick: Array | float,
    *,
    up: Sequence[float] | Array = (0, -1, 0),
    sides: int = 10,
    power: float = 2.0,
    tint: Array | float = 0.0,
    closed: bool = False,
    caps: int = 3,
) -> Part:
    """A band or a cord along a path: `wide` across it, `thick` towards `up`. The first
    coordinate runs around it, the second along it."""
    path = np.asarray(path, float)
    n = len(path)
    w = np.full(n, float(wide)) if np.isscalar(wide) else np.asarray(wide, float)
    t = np.full(n, float(thick)) if np.isscalar(thick) else np.asarray(thick, float)
    ahead, high, side = frames(path, up)
    if closed:
        ring = np.concatenate([path[-1:], path, path[:1]])
        ahead = ring[2:] - ring[:-2]
        ahead /= np.linalg.norm(ahead, axis=1, keepdims=True)
        ups = np.broadcast_to(np.array(up, float), path.shape)
        high = ups - ahead * (ups * ahead).sum(axis=1, keepdims=True)
        high /= np.linalg.norm(high, axis=1, keepdims=True)
        side = np.cross(ahead, high)
    angle = np.arange(sides) * 2 * np.pi / sides
    c, s = np.cos(angle), np.sin(angle)
    m = (np.abs(c) ** power + np.abs(s) ** power) ** (-1 / power)
    c, s = c * m, s * m
    rows = [p + np.outer(c, u) * a + np.outer(s, v) * b for p, u, v, a, b in zip(path, side, high, w, t, strict=True)]
    s_along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    v = list(s_along / s_along[-1])
    shade = np.full(n, float(tint)) if np.isscalar(tint) else np.asarray(tint, float)
    shades = list(shade)
    if closed:
        rows.append(rows[0])
        v.append(1.0)
        shades.append(shades[0])
    else:
        for k in range(1, caps + 1):
            q = k / caps * np.pi / 2 * 0.97
            for end, sign in ((0, -1.0), (n - 1, 1.0)):
                reach = min(w[end], t[end]) * np.sin(q) * sign
                row = path[end] + ahead[end] * reach + (
                    np.outer(c, side[end]) * w[end] + np.outer(s, high[end]) * t[end]
                ) * np.cos(q)
                if end == 0:
                    rows.insert(0, row)
                    v.insert(0, 0.0)
                    shades.insert(0, shades[0])
                else:
                    rows.append(row)
                    v.append(1.0)
                    shades.append(shades[-1])
    verts = np.concatenate(rows)
    around = np.tile(np.arange(sides) / sides, len(rows))
    faces = []
    for i in range(len(rows) - 1):
        for j in range(sides):
            k = (j + 1) % sides
            faces.append((i * sides + j, i * sides + k, (i + 1) * sides + k, (i + 1) * sides + j))
    spine = np.repeat(np.concatenate([path[:1]] * (0 if closed else caps) + [path] + [path[:1] if closed else path[-1:]] * (1 if closed else caps)), sides, axis=0)
    out = verts - spine
    part = shaped(name, bone, material, verts, faces, coords=np.stack([around, np.repeat(v, sides)], 1), tint=np.repeat(shades, sides))
    if (part.normals * out).sum() < 0:
        part = replace(part, normals=-part.normals, tris=part.tris[:, ::-1].copy())
    return part


# --------------------------------------------------------------------------- turned, pressed, laid


def _lightened(line: Array, tolerance: float, keep: Array) -> list[int]:
    """The points of a line that matter (Douglas and Peucker), with the ones to keep."""
    chosen = {0, len(line) - 1, *np.nonzero(keep)[0].tolist()}
    stack = [tuple(pair) for pair in zip(sorted(chosen)[:-1], sorted(chosen)[1:], strict=True)]
    while stack:
        first, last = stack.pop()
        if last - first < 2:
            continue
        a, b = line[first], line[last]
        d = b - a
        between = line[first + 1 : last] - a
        t = np.clip(between @ d / max(float(d @ d), 1e-12), 0, 1)
        away = np.linalg.norm(between - t[:, None] * d, axis=1)
        i = int(np.argmax(away))
        if away[i] > tolerance:
            middle = first + 1 + i
            chosen.add(middle)
            stack += [(first, middle), (middle, last)]
    return sorted(chosen)


def _rows(line: Array, tolerance: float, crease: float, longest: float | None) -> list[tuple[Array, Array, float]]:
    """The points of an outline worth a row, each with its normal and how much it stands out (an
    edge) or sinks (a groove); a sharp corner gets two."""
    step = np.diff(line, axis=0)
    size = np.linalg.norm(step, axis=1)
    line = np.concatenate([line[:1], line[1:][size > 1e-7]])
    step = np.diff(line, axis=0)
    step /= np.linalg.norm(step, axis=1, keepdims=True)
    out = np.stack([step[:, 1], -step[:, 0]], 1)
    turns = np.degrees(np.arccos(np.clip((step[:-1] * step[1:]).sum(axis=1), -1, 1)))
    sharp = np.zeros(len(line), bool)
    sharp[1:-1] = turns > crease
    # how far the line turns within a hair of each point: outwards on an edge, inwards in a groove
    signed = np.zeros(len(line))
    signed[1:-1] = np.radians(turns) * np.sign(step[:-1, 0] * step[1:, 1] - step[:-1, 1] * step[1:, 0])
    walked = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    stands = np.array([float((signed * np.exp(-(((walked - w) / 0.014) ** 2))).sum()) for w in walked])
    rows: list[tuple[Array, Array, float]] = []
    chosen = _lightened(line, tolerance, sharp)
    if longest is not None:  # no row further than this from the next: the light needs them
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
        more: list[int] = []
        for i, j in zip(chosen[:-1], chosen[1:], strict=True):
            count = int(np.ceil((s[j] - s[i]) / longest))
            more += [int(np.argmin(np.abs(s - (s[i] + (s[j] - s[i]) * k / count)))) for k in range(1, count)]
        chosen = sorted({*chosen, *more})
    for i in chosen:
        before, after = out[max(i - 1, 0)], out[min(i, len(out) - 1)]
        if sharp[i]:
            rows += [(line[i], before, stands[i]), (line[i], after, stands[i])]
        else:
            n = before + after
            rows.append((line[i], n / np.linalg.norm(n), stands[i]))
    return rows


def turned(
    name: str,
    bone: str,
    material: str,
    profile: Sequence[Sequence[float]] | Array,
    *,
    seg: int = 32,
    depth: float = 1.0,
    at: Sequence[float] = (0, 0, 0),
    matrix: Array | None = None,
    tolerance: float = 0.0022,
    crease: float = 28.0,
    longest: float | None = None,
    warp: Callable[[Array], Array] | None = None,
    tint: Reading | None = None,
    behind: Field | None = None,
    worn: float = 0.0,
) -> Part:
    """A (radius, height) line turned around Z, from its bottom to its top, its corners kept
    sharp. `warp` then moves every point (a bend, a flattening); the normals follow."""
    rows = _rows(np.asarray(profile, float), tolerance, crease, longest)
    angle = (np.arange(seg) + 0.5) * 2 * np.pi / seg
    c, s = np.cos(angle), np.sin(angle)
    verts = np.concatenate([np.stack([r * c, r * s * depth, np.full(seg, h)], 1) for (r, h), _, _ in rows])
    normals = np.concatenate([np.stack([a * c, a * s / depth, np.full(seg, b)], 1) for _, (a, b), _ in rows])
    normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    faces = []
    for i in range(len(rows) - 1):
        (r0, h0), (r1, h1) = rows[i][0], rows[i + 1][0]
        if abs(r0 - r1) + abs(h0 - h1) < 1e-9:
            continue
        for j in range(seg):
            k = (j + 1) % seg
            a, b, d, e = i * seg + j, i * seg + k, (i + 1) * seg + k, (i + 1) * seg + j
            if r0 > 1e-6:
                faces.append((a, b, e if r1 <= 1e-6 else d))
            if r1 > 1e-6:
                faces.append((a, d, e))
    if warp is not None:
        reach = 1e-4
        side = np.cross(normals, np.where(np.abs(normals[:, 2:3]) > 0.9, [[1.0, 0, 0]], [[0, 0, 1.0]]))
        side /= np.linalg.norm(side, axis=1, keepdims=True)
        other = np.cross(normals, side)
        moved = warp(verts)
        u = warp(verts + side * reach) - moved
        v = warp(verts + other * reach) - moved
        verts, normals = moved, np.cross(u, v)
        normals /= np.linalg.norm(normals, axis=1, keepdims=True)
    if matrix is not None:
        verts, normals = verts @ np.asarray(matrix, float).T, normals @ np.asarray(matrix, float).T
    verts = verts + np.array(at, float)
    along = np.repeat(np.linspace(0, 1, len(rows)), seg)
    part = shaped(
        name,
        bone,
        material,
        verts,
        np.array(faces),
        coords=np.stack([np.tile(angle / (2 * np.pi), len(rows)), along], 1),
        tint=0.0 if tint is None else tint(verts),
        worn=np.repeat([np.clip(0.5 + 0.42 * k + worn, 0, 1) for _, _, k in rows], seg),
        normals=normals,
    )
    return part if behind is None else unburied(part, behind)


def unburied(part: Part, behind: Field, margin: float = 0.004) -> Part:
    """The part without the triangles that another one hides for good."""
    hidden = behind(part.verts) < -margin
    tris = part.tris[~hidden[part.tris].all(axis=1)]
    verts, tris, keep = _used(part.verts, tris)
    return replace(
        part,
        verts=verts,
        tris=tris,
        normals=part.normals[keep],
        coords=part.coords[keep],
        tint=part.tint[keep],
        worn=part.worn[keep],
    )


def _inset(loop: Array, by: float) -> Array:
    """A closed outline (turning left) moved inwards."""
    ahead = np.roll(loop, -1, axis=0) - np.roll(loop, 1, axis=0)
    ahead /= np.maximum(np.linalg.norm(ahead, axis=1, keepdims=True), 1e-12)
    return loop + np.stack([-ahead[:, 1], ahead[:, 0]], 1) * by


def _area(loop: Array) -> float:
    x, y = loop[:, 0], loop[:, 1]
    return float(0.5 * (x * np.roll(y, -1) - np.roll(x, -1) * y).sum())


def pressed(
    name: str,
    bone: str,
    material: str,
    loops: Sequence[Array],
    half: float,
    bevel: float,
    *,
    at: float = 0.0,
    steps: int = 3,
) -> Part:
    """A plate cut in the plane of the picture: the first loop is its outline, the others its
    holes; its edges are rounded over `bevel`."""
    verts: list[Array] = []
    normals: list[Array] = []
    faces: list[tuple[int, ...]] = []
    count = 0
    rims: list[list[tuple[int, Array]]] = [[], []]
    for n, loop in enumerate(loops):
        loop = np.asarray(loop, float)
        # the matter stands on the left of every loop: outside turning left, holes turning right
        if (_area(loop) > 0) != (n == 0):
            loop = loop[::-1]
        ahead = np.roll(loop, -1, axis=0) - np.roll(loop, 1, axis=0)
        ahead /= np.linalg.norm(ahead, axis=1, keepdims=True)
        out = np.stack([ahead[:, 1], -ahead[:, 0]], 1)
        size = len(loop)
        rows = []
        for sign in (-1.0, 1.0):
            angles = np.linspace(np.pi / 2, 0, steps + 1) if sign < 0 else np.linspace(0, np.pi / 2, steps + 1)
            for a in angles:
                ring = loop - out * bevel * (1 - np.cos(a))
                y = sign * (half - bevel * (1 - np.sin(a)))
                rows.append(count)
                verts.append(np.stack([ring[:, 0], np.full(size, at + y), ring[:, 1]], 1))
                normals.append(np.stack([out[:, 0] * np.cos(a), np.full(size, sign * np.sin(a)), out[:, 1] * np.cos(a)], 1))
                if a == np.pi / 2:
                    rims[0 if sign < 0 else 1].append((count, ring))
                count += size
        for first, second in zip(rows[:-1], rows[1:], strict=True):
            faces += [(first + j, first + (j + 1) % size, second + (j + 1) % size, second + j) for j in range(size)]
    for rim_ in rims:
        flat = [[Vector((p[0], p[1], 0.0)) for p in ring] for _, ring in rim_]
        ranks = np.concatenate([np.arange(len(ring)) + first for first, ring in rim_])
        faces += [tuple(int(ranks[i]) for i in tri) for tri in tessellate_polygon(flat)]
    return shaped(name, bone, material, np.concatenate(verts), faces, normals=np.concatenate(normals))


def laid(
    name: str,
    bone: str,
    material: str,
    outline: Array,
    surface: Field,
    raised: float,
    *,
    rings: Sequence[float] = (1.0, 0.985, 0.94, 0.86, 0.74, 0.58, 0.40, 0.20),
    tint: Reading | None = None,
    near: float = -1.6,
) -> Part:
    """A thin plate laid on the front of a surface: its outline is given in the picture."""
    loop = np.asarray(outline, float)
    heart = loop.mean(axis=0)
    size = len(loop)
    flat = np.concatenate([*(heart + (loop - heart) * k for k in rings), heart[None, :]])
    verts = resting_on(surface, flat, near)
    out = slope(surface, verts)
    verts = verts + out * raised
    # the edge goes down to the surface: nothing shows under the plate
    edge = verts[:size] - out[:size] * (raised + 0.02)
    verts = np.concatenate([verts, edge])
    normals = np.concatenate([out, out[:size]])
    faces: list[tuple[int, ...]] = []
    for i in range(len(rings) - 1):
        faces += [(i * size + j, i * size + (j + 1) % size, (i + 1) * size + (j + 1) % size, (i + 1) * size + j) for j in range(size)]
    last, middle = (len(rings) - 1) * size, len(rings) * size
    faces += [(last + j, last + (j + 1) % size, middle) for j in range(size)]
    down = middle + 1
    faces += [(down + j, down + (j + 1) % size, (j + 1) % size, j) for j in range(size)]
    return shaped(name, bone, material, verts, faces, normals=normals, tint=0.0 if tint is None else tint(verts))


def draped(
    name: str,
    bone: str,
    material: str,
    surface: Field,
    raised: float,
    columns: Sequence[float] | Array,
    top: Callable[[float], float],
    bottom: Callable[[float], float],
    rows: int,
    *,
    tint: Reading | None = None,
) -> Part:
    """Cloth laid on the front of a surface, woven as a grid: columns at these `x`, each from
    `top(x)` down to `bottom(x)`. Its edges go down to the surface."""
    xs = np.asarray(columns, float)
    share = np.linspace(0, 1, rows)
    flat = np.array([(x, top(x) + (bottom(x) - top(x)) * t) for t in share for x in xs])
    verts = resting_on(surface, flat)
    out = slope(surface, verts)
    n = len(xs)
    edge = [*range(n), *(r * n + n - 1 for r in range(1, rows)), *((rows - 1) * n + k for k in range(n - 2, -1, -1)), *(r * n for r in range(rows - 2, 0, -1))]
    down = len(verts)
    faces: list[tuple[int, ...]] = [(r * n + k, r * n + k + 1, (r + 1) * n + k + 1, (r + 1) * n + k) for r in range(rows - 1) for k in range(n - 1)]
    faces += [(edge[k], edge[(k + 1) % len(edge)], down + (k + 1) % len(edge), down + k) for k in range(len(edge))]
    up = verts + out * raised
    part = shaped(name, bone, material, np.concatenate([up, verts[edge] - out[edge] * 0.02]), faces, normals=np.concatenate([out, out[edge]]))
    return part if tint is None else replace(part, tint=np.clip(tint(part.verts), 0, 1))


def tube_of_light(part: Part, along: Array) -> Part:
    """A part of light: in place of its coordinates and tint, each point says which way the tube
    runs there (three numbers from 0 to 1, for -1 to 1)."""
    ahead = along / np.maximum(np.linalg.norm(along, axis=1, keepdims=True), 1e-12)
    half = (ahead + 1) / 2
    return replace(part, coords=half[:, :2], tint=half[:, 2])


def moved(part: Part, matrix: Array, offset: Sequence[float] = (0, 0, 0)) -> Part:
    """The same part turned, then moved."""
    m = np.asarray(matrix, float)
    return replace(part, verts=part.verts @ m.T + np.array(offset, float), normals=part.normals @ m.T)


def resting_on(surface: Field, flat: Array, near: float = -1.6, far: float = 0.6) -> Array:
    """The points of a surface one sees from the front at these (x, z)."""
    lo = np.full(len(flat), near)
    steps = 90
    size = (far - near) / steps
    found = np.full(len(flat), np.nan)
    before = None
    for i in range(steps + 1):
        y = lo + i * size
        d = surface(np.stack([flat[:, 0], y, flat[:, 1]], 1))
        if before is not None:
            hit = np.isnan(found) & (d <= 0) & (before > 0)
            found[hit] = (y - size + size * before / np.maximum(before - d, 1e-9))[hit]
        before = d
    if np.isnan(found).any():
        raise ValueError("part of the outline has nothing under it")
    a, b = found - size, found + size * 0.2
    for _ in range(26):
        m = (a + b) / 2
        inside = surface(np.stack([flat[:, 0], m, flat[:, 1]], 1)) <= 0
        b, a = np.where(inside, m, b), np.where(inside, a, m)
    return np.stack([flat[:, 0], (a + b) / 2, flat[:, 1]], 1)


# The camera of the application (`shaders/studio.ts`).
DISTANCE, EYE_LEVEL = 10.0, 1.31


def as_drawn(surface: Field, x: float, z: float) -> Array:
    """The point of a surface one sees at (x, z) of the drawing: what stands nearer to the viewer
    looks larger, and further from the height of the eyes."""
    at = np.array([x, 0.0, z])
    for _ in range(6):
        k = (DISTANCE + at[1]) / DISTANCE
        at = resting_on(surface, np.array([(x * k, EYE_LEVEL + (z - EYE_LEVEL) * k)]))[0]
    return at


# --------------------------------------------------------------------------- the sky


def rays(count: int) -> Array:
    """Directions around a normal, denser where they matter."""
    rng = np.random.default_rng(7)
    u, v = rng.random(count), rng.random(count)
    return np.stack(
        [np.sqrt(u) * np.cos(2 * np.pi * v), np.sqrt(u) * np.sin(2 * np.pi * v), np.sqrt(1 - u)], 1
    )


def sky(trees: Sequence[BVHTree], reach: float, directions: Array, floor: float = 0.62) -> Callable[[Array, Array], tuple[float, bool]]:
    """Share of the sky a point sees past these meshes (the ground below counts for `floor`), and
    whether the point is buried: what it sees first is the inside of another part."""

    def seen(point: Array, normal: Array) -> tuple[float, bool]:
        p, n = Vector(point), Vector(normal)
        t = n.orthogonal().normalized()
        b = n.cross(t)
        total, inside = 0.0, 0
        start = p + n * reach * 0.004
        for x, y, z in directions:
            d = t * x + b * y + n * z
            near, back = reach, False
            for tree in trees:
                _, facing, _, distance = tree.ray_cast(start, d, reach)
                if distance is not None and distance < near:
                    near, back = distance, facing.dot(d) > 0
            inside += back
            total += (1.0 if d.z > -0.05 else floor) if near >= reach else 0.35 * near / reach
        return total / len(directions), inside > 0.5 * len(directions)

    return seen


def lit(part: Part, light: Callable[[Array, Array], tuple[float, bool]]) -> Array:
    """The light of every point of a part. A buried one would be black and stain the triangles
    that come out around it: it takes the light of its neighbours instead."""
    answers = [light(p, n) for p, n in zip(part.verts, part.normals, strict=True)]
    value = np.array([a for a, _ in answers])
    hidden = np.array([b for _, b in answers], bool)
    if not hidden.any() or hidden.all():
        return value
    _, same = np.unique(np.round(part.verts, 5), axis=0, return_inverse=True)
    same = same.ravel()  # points split by a sharp edge are one and the same here
    t = same[part.tris]
    ends = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    ends = np.concatenate([ends, ends[:, ::-1]])
    size = int(same.max()) + 1
    known, total = np.zeros(size), np.zeros(size)
    np.add.at(total, same[~hidden], value[~hidden])
    np.add.at(known, same[~hidden], 1.0)
    level = np.divide(total, known, out=np.zeros(size), where=known > 0)
    told = known > 0
    for _ in range(40):
        if told.all():
            break
        from_, to = ends[:, 0], ends[:, 1]
        use = told[from_] & ~told[to]
        if not use.any():
            break
        gained, count = np.zeros(size), np.zeros(size)
        np.add.at(gained, to[use], level[from_[use]])
        np.add.at(count, to[use], 1.0)
        new = count > 0
        level[new], told[new] = gained[new] / count[new], True
    return np.where(hidden & told[same], level[same], value)


def tree_of(parts: Sequence[Part]) -> BVHTree:
    """Every triangle of these parts, to be met by a ray."""
    verts: list[list[float]] = []
    tris: list[list[int]] = []
    for part in parts:
        base = len(verts)
        verts += part.verts.tolist()
        tris += (part.tris + base).tolist()
    return BVHTree.FromPolygons(verts, tris)


def refined(part: Part, field: Field, light: Callable[[Array, Array], tuple[float, bool]], *, least: float = 0.045, error: float = 0.05, rounds: int = 2) -> Part:
    """More points where the light changes faster than the mesh can tell: around a contact."""
    for _ in range(rounds):
        verts, tris, normals = part.verts, part.tris, part.normals
        level = np.array([light(p, n)[0] for p, n in zip(verts, normals, strict=True)])
        edges = np.unique(np.sort(np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]]), axis=1), axis=0)
        a, b = verts[edges[:, 0]], verts[edges[:, 1]]
        long = np.linalg.norm(a - b, axis=1) > least
        edges = edges[long]
        middle = settled(field, (verts[edges[:, 0]] + verts[edges[:, 1]]) / 2)
        out = slope(field, middle)
        truth = np.array([light(p, n)[0] for p, n in zip(middle, out, strict=True)])
        off = np.abs(truth - (level[edges[:, 0]] + level[edges[:, 1]]) / 2) > error
        if not off.any():
            break
        chosen = {tuple(e): len(verts) + i for i, e in enumerate(edges[off].tolist())}
        mix = lambda values: np.concatenate([values, (values[edges[off][:, 0]] + values[edges[off][:, 1]]) / 2])  # noqa: E731
        new: list[tuple[int, int, int]] = []
        for x, y, z in tris.tolist():
            m = [chosen.get((min(i, j), max(i, j))) for i, j in ((x, y), (y, z), (z, x))]
            corners = [x, y, z]
            count = sum(k is not None for k in m)
            if count == 0:
                new.append((x, y, z))
            elif count == 3:
                new += [(x, m[0], m[2]), (m[0], y, m[1]), (m[2], m[1], z), (m[0], m[1], m[2])]
            elif count == 1:
                i = next(k for k in range(3) if m[k] is not None)
                p, q, r = corners[i], corners[(i + 1) % 3], corners[(i + 2) % 3]
                new += [(p, m[i], r), (m[i], q, r)]
            else:
                i = next(k for k in range(3) if m[k] is None)
                p, q, r = corners[i], corners[(i + 1) % 3], corners[(i + 2) % 3]
                mq, mr = m[(i + 1) % 3], m[(i + 2) % 3]
                new += [(p, q, mq), (p, mq, mr), (mr, mq, r)]
        part = replace(
            part,
            verts=np.concatenate([verts, middle[off]]),
            tris=np.array(new),
            normals=np.concatenate([normals, out[off]]),
            coords=mix(part.coords),
            tint=mix(part.tint),
            worn=mix(part.worn),
        )
    return part


def hull(points: Array) -> tuple[Array, list[tuple[int, ...]]]:
    """The convex skin of a set of points."""
    bm = bmesh.new()
    for p in points:
        bm.verts.new(p)
    bmesh.ops.convex_hull(bm, input=bm.verts)
    bm.faces.ensure_lookup_table()
    used = sorted({v for f in bm.faces for v in f.verts}, key=lambda v: tuple(v.co))
    rank = {v: i for i, v in enumerate(used)}
    verts = np.array([v.co[:] for v in used])
    faces = [tuple(rank[v] for v in f.verts) for f in bm.faces]
    bm.free()
    return verts, faces
