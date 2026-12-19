"""Building blocks of the 3D props, as pure numpy: tubes, bars, shards, blobs and plates.

Every function returns a `Piece`: positions, faces, one coordinate pair per vertex and whether
the piece is shaded smooth or faceted. Units and axes are the companion's own (`geometry.py`):
X to the viewer's right, -Y towards the viewer, Z up.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

import numpy as np

Array = np.ndarray
TAU = 2.0 * np.pi


@dataclass
class Piece:
    """One material's share of a prop; `uv` means what its material reads in it.

    A shape known by its distance gives its exact normals (`slope`), which lets the exporter
    thin its mesh (`budget`, in triangles) without losing the roundness of its light.
    """

    material: str
    verts: Array
    faces: list[tuple[int, ...]]
    uv: Array
    smooth: bool = True
    slope: Callable[[Array], Array] | None = None
    budget: int | None = None

    def moved(self, offset: Sequence[float] = (0, 0, 0), turn: Array | None = None) -> Piece:
        """The same piece turned, then moved."""
        verts = self.verts if turn is None else self.verts @ turn.T
        return Piece(
            self.material, verts + np.array(offset, float), self.faces, self.uv, self.smooth
        )


def piece(
    material: str,
    verts: Array,
    faces: list[tuple[int, ...]],
    uv: Array | None = None,
    smooth: bool = True,
) -> Piece:
    """A piece whose coordinates default to zero."""
    return Piece(
        material,
        np.asarray(verts, float),
        faces,
        np.zeros((len(verts), 2)) if uv is None else uv,
        smooth,
    )


def rotation(axis: str, degrees: float) -> Array:
    """Rotation matrix around one axis."""
    a = np.radians(degrees)
    c, s = np.cos(a), np.sin(a)
    return {
        "x": np.array([[1, 0, 0], [0, c, -s], [0, s, c]]),
        "y": np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]),
        "z": np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]),
    }[axis]


def grid_faces(
    rows: int, cols: int, closed: bool = True, flip: bool = False
) -> list[tuple[int, ...]]:
    """Quads joining consecutive rows of `cols` vertices."""
    faces = []
    for i in range(rows - 1):
        for j in range(cols if closed else cols - 1):
            k = (j + 1) % cols
            quad = (i * cols + j, i * cols + k, (i + 1) * cols + k, (i + 1) * cols + j)
            faces.append(quad[::-1] if flip else quad)
    return faces


def frames(path: Array, up: Sequence[float], closed: bool) -> tuple[Array, Array]:
    """Two unit vectors across a path, carried along it without twisting."""
    tangent = np.gradient(path, axis=0)
    if closed:
        tangent = np.roll(path, -1, axis=0) - np.roll(path, 1, axis=0)
    tangent /= np.linalg.norm(tangent, axis=1, keepdims=True)
    side = np.empty_like(path)
    current = np.array(up, float)
    for i, t in enumerate(tangent):
        current = current - t * (current @ t)
        current /= np.linalg.norm(current)
        side[i] = current
    return side, np.cross(tangent, side)


def tube(
    material: str,
    path: Array,
    radius: Array | float,
    sides: int = 10,
    closed: bool = False,
    flat: float = 1.0,
    up: Sequence[float] = (0, -1, 0),
    caps: int = 4,
) -> Piece:
    """Round (or flattened) tube along a path, with rounded ends; u runs along it, v around it."""
    path = np.asarray(path, float)
    n = len(path)
    radii = np.full(n, float(radius)) if np.isscalar(radius) else np.asarray(radius, float)
    a, b = frames(path, up, closed)
    th = np.arange(sides) * TAU / sides
    rows = [
        p + r * (np.cos(th)[:, None] * u * flat + np.sin(th)[:, None] * v)
        for p, r, u, v in zip(path, radii, a, b, strict=True)
    ]
    along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    us = list(along / along[-1])
    if closed:
        rows.append(rows[0])
        us = list(np.linspace(0, 1, n + 1))
    else:
        head, tail = path[0] - path[1], path[-1] - path[-2]
        head, tail = head / np.linalg.norm(head), tail / np.linalg.norm(tail)
        for k in range(1, caps + 1):  # a hemisphere closes each end
            q = k / caps * np.pi / 2 * 0.98
            c, s = np.cos(q), np.sin(q)
            rows.insert(
                0,
                path[0]
                + head * radii[0] * s
                + radii[0] * c * (np.cos(th)[:, None] * a[0] * flat + np.sin(th)[:, None] * b[0]),
            )
            rows.append(
                path[-1]
                + tail * radii[-1] * s
                + radii[-1] * c * (np.cos(th)[:, None] * a[-1] * flat + np.sin(th)[:, None] * b[-1])
            )
            us.insert(0, 0.0)
            us.append(1.0)
    verts = np.concatenate(rows)
    uv = np.stack([np.repeat(us, sides), np.tile(np.arange(sides) / sides, len(rows))], 1)
    return piece(material, verts, outward(verts, grid_faces(len(rows), sides), path), uv)


def outward(verts: Array, faces: list[tuple[int, ...]], spine: Array) -> list[tuple[int, ...]]:
    """Turn every face away from the nearest point of the spine (or of a single centre)."""
    spine = np.atleast_2d(spine)
    votes = 0.0
    for f in faces[:: max(1, len(faces) // 200)]:
        p = verts[list(f)]
        centre = p.mean(axis=0)
        near = spine[np.argmin(((spine - centre) ** 2).sum(axis=1))]
        votes += float(np.cross(p[1] - p[0], p[2] - p[0]) @ (centre - near))
    return faces if votes >= 0 else [f[::-1] for f in faces]


def ball(
    material: str, radius: float, centre: Sequence[float] = (0, 0, 0), seg: int = 12, rows: int = 8
) -> Piece:
    """Sphere."""
    lat = np.linspace(-np.pi / 2 * 0.995, np.pi / 2 * 0.995, rows + 1)
    th = np.arange(seg) * TAU / seg
    verts = (
        np.concatenate(
            [
                np.stack(
                    [np.cos(a) * np.cos(th), np.cos(a) * np.sin(th), np.full(seg, np.sin(a))], 1
                )
                for a in lat
            ]
        )
        * radius
    )
    return piece(
        material,
        verts + np.array(centre, float),
        outward(verts, grid_faces(rows + 1, seg), np.zeros(3)),
    )


def lathe(material: str, profile: Sequence[tuple[float, float]], seg: int = 16) -> Piece:
    """Revolve a (radius, height) profile around Z; v is the share of the height."""
    prof = np.array(profile, float)
    th = np.arange(seg) * TAU / seg
    verts = np.concatenate(
        [
            np.stack([r * np.cos(th), r * np.sin(th), np.full(seg, h)], 1)
            for r, h in np.maximum(prof, [1e-4, -9])
        ]
    )
    span = prof[:, 1].max() - prof[:, 1].min()
    uv = np.stack([np.zeros(len(verts)), (verts[:, 2] - prof[:, 1].min()) / span], 1)
    axis = np.stack(
        [np.zeros(9), np.zeros(9), np.linspace(prof[:, 1].min(), prof[:, 1].max(), 9)], 1
    )
    return piece(material, verts, outward(verts, grid_faces(len(prof), seg), axis), uv)


def shard(
    material: str,
    height: float,
    width: float,
    seed: float,
    sides: int = 6,
    waist: float = 1.12,
    sink: float = 0.02,
) -> Piece:
    """One ice crystal standing on the origin: a faceted prism and its point. v is the height."""
    th = (np.arange(sides) + seed) * TAU / sides
    squash = 0.82 + 0.18 * np.cos(seed * 9.0)
    ring = np.stack([np.cos(th), np.sin(th) * squash, np.zeros(sides)], 1)
    levels = [(-sink, 0.86), (height * 0.60, waist)]
    rows = [ring * width * w + np.array([0, 0, z]) for z, w in levels]
    tip = np.array([[width * 0.22 * np.cos(seed * 5.0), width * 0.22 * np.sin(seed * 7.0), height]])
    verts = np.concatenate([*rows, tip])
    faces = grid_faces(2, sides)
    faces += [(sides + j, sides + (j + 1) % sides, 2 * sides) for j in range(sides)]
    v = np.clip(verts[:, 2] / height, 0, 1)
    uv = np.stack([np.full(len(verts), (seed * 0.618) % 1.0), v], 1)
    return piece(
        material, verts, outward(verts, faces, np.array([0, 0, height * 0.45])), uv, smooth=False
    )


def bar(material: str, a: Sequence[float], b: Sequence[float], width: float, thick: float) -> Piece:
    """Faceted bar with a lozenge section and pointed ends, in the plane of the picture."""
    p, q = np.array(a, float), np.array(b, float)
    along = (q - p) / np.linalg.norm(q - p)
    side = np.cross(along, [0.0, 1.0, 0.0])
    side /= np.linalg.norm(side)
    deep = np.array([0.0, 1.0, 0.0])
    ring = np.array([side * width, deep * thick, -side * width, -deep * thick])
    verts = np.concatenate([[p - along * width], p + ring, q + ring, [q + along * width]])
    faces: list[tuple[int, ...]] = []
    for j in range(4):
        k = (j + 1) % 4
        faces += [(0, 1 + k, 1 + j), (1 + j, 1 + k, 5 + k, 5 + j), (9, 5 + j, 5 + k)]
    return piece(material, verts, outward(verts, faces, (p + q) / 2), None, smooth=False)


def plate(
    material: str, outline: Array, thick: float, inset: float = 0.82, ridge: Array | None = None
) -> Piece:
    """Pillow-shaped plate in the plane of the picture, cut from an outline (N, 2) around its ridge."""
    n = len(outline)
    heart = outline.mean(axis=0) if ridge is None else ridge
    inner = heart + (outline - heart) * inset
    rim = np.stack([outline[:, 0], np.zeros(n), outline[:, 1]], 1)
    front = np.stack([inner[:, 0], np.full(n, -thick), inner[:, 1]], 1)
    back = front * [1, -1, 1]
    centre = np.array([[heart[0], -thick, heart[1]], [heart[0], thick, heart[1]]])
    verts = np.concatenate([rim, front, back, centre])
    faces: list[tuple[int, ...]] = []
    for j in range(n):
        k = (j + 1) % n
        faces += [
            (j, k, n + k, n + j),
            (k, j, 2 * n + j, 2 * n + k),
            (n + j, n + k, 3 * n),
            (2 * n + k, 2 * n + j, 3 * n + 1),
        ]
    middle = np.array([heart[0], 0.0, heart[1]])
    return piece(material, verts, outward(verts, faces, middle), None, smooth=False)


def sheet(
    material: str,
    lining: str,
    surface: Callable[[Array, Array], Array],
    rows: int,
    cols: int,
    thick: float,
) -> list[Piece]:
    """Thin cloth: `surface(u, v)` seen from both sides, each with its own material."""
    u, v = np.meshgrid(np.linspace(0, 1, cols), np.linspace(0, 1, rows))
    verts = surface(u.ravel(), v.ravel())
    e = 1e-3
    du = surface(np.minimum(u.ravel() + e, 1), v.ravel()) - surface(
        np.maximum(u.ravel() - e, 0), v.ravel()
    )
    dv = surface(u.ravel(), np.minimum(v.ravel() + e, 1)) - surface(
        u.ravel(), np.maximum(v.ravel() - e, 0)
    )
    normal = np.cross(du, dv)
    normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-9)
    uv = np.stack([u.ravel(), v.ravel()], 1)
    return [
        piece(material, verts + normal * thick / 2, grid_faces(rows, cols, closed=False), uv),
        piece(
            lining, verts - normal * thick / 2, grid_faces(rows, cols, closed=False, flip=True), uv
        ),
    ]


# --------------------------------------------------------------------------- blobs


def sphere_directions(level: int) -> tuple[Array, list[tuple[int, ...]]]:
    """Evenly spread unit vectors and the triangles between them (subdivided icosahedron)."""
    g = (1 + 5**0.5) / 2
    verts = [
        (-1, g, 0),
        (1, g, 0),
        (-1, -g, 0),
        (1, -g, 0),
        (0, -1, g),
        (0, 1, g),
        (0, -1, -g),
        (0, 1, -g),
        (g, 0, -1),
        (g, 0, 1),
        (-g, 0, -1),
        (-g, 0, 1),
    ]
    points = [np.array(v, float) / np.linalg.norm(v) for v in verts]
    faces = [
        (0, 11, 5),
        (0, 5, 1),
        (0, 1, 7),
        (0, 7, 10),
        (0, 10, 11),
        (1, 5, 9),
        (5, 11, 4),
        (11, 10, 2),
        (10, 7, 6),
        (7, 1, 8),
        (3, 9, 4),
        (3, 4, 2),
        (3, 2, 6),
        (3, 6, 8),
        (3, 8, 9),
        (4, 9, 5),
        (2, 4, 11),
        (6, 2, 10),
        (8, 6, 7),
        (9, 8, 1),
    ]
    for _ in range(level):
        split: dict[tuple[int, int], int] = {}

        def half(a: int, b: int, split: dict[tuple[int, int], int] = split) -> int:
            key = (min(a, b), max(a, b))
            if key not in split:
                m = points[a] + points[b]
                split[key] = len(points)
                points.append(m / np.linalg.norm(m))
            return split[key]

        faces = [
            t
            for a, b, c in faces
            for t in (
                (a, half(a, b), half(a, c)),
                (half(a, b), b, half(b, c)),
                (half(a, c), half(b, c), c),
                (half(a, b), half(b, c), half(a, c)),
            )
        ]
    return np.array(points), [tuple(f) for f in faces]


def blob(
    material: str,
    lobes: Array,
    floor: float,
    stretch: Sequence[float],
    blend: float,
    level: int,
    budget: int | None = None,
) -> Piece:
    """Union of spheres (x, y, z, radius), soft over `blend`, resting on a flattened floor."""
    under_soft = 0.07

    def distance(p: Array) -> Array:
        d = np.linalg.norm(p[:, None, :] - lobes[None, :, :3], axis=2) - lobes[None, :, 3]
        near = d.min(axis=1)
        union = near - blend * np.log(np.exp(-(d - near[:, None]) / blend).sum(axis=1))
        under = floor - p[:, 2]
        h = np.maximum(under_soft - np.abs(union - under), 0) / under_soft
        return np.maximum(union, under) + h * h * h * under_soft / 6

    def slope(p: Array) -> Array:
        e = 2e-3
        out = np.stack([distance(p + step) - distance(p - step) for step in np.eye(3) * e], 1)
        return out / np.linalg.norm(out, axis=1, keepdims=True)

    dirs, faces = sphere_directions(level)
    dirs = dirs * np.array(stretch, float)
    dirs /= np.linalg.norm(dirs, axis=1, keepdims=True)
    t = np.full(len(dirs), 1.8)
    for _ in range(200):  # walk in from outside: the silhouette is the outermost crossing
        t = np.maximum(t - np.clip(distance(dirs * t[:, None]), 0.0, None) * 0.55, 0.02)
    round_one = piece(material, dirs * t[:, None], outward(dirs, faces, np.zeros(3)))
    return replace(round_one, slope=slope, budget=budget)


def card(material: str) -> Piece:
    """Flat square facing the viewer, one unit wide; its coordinates run from 0 to 1."""
    verts = np.array([[-0.5, 0, -0.5], [0.5, 0, -0.5], [0.5, 0, 0.5], [-0.5, 0, 0.5]], float)
    return piece(material, verts, [(0, 1, 2, 3)], verts[:, [0, 2]] + 0.5)
