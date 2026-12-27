"""A tailor: cloth cut on a grid over a torso, so that its edges, hems and lapels are exact.

A torso is an outline turned around Z and flattened front to back. A piece of cloth is drawn on
it in (angle from the front, height), then given a thickness and a rounded edge.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from .fields import Array, Field, Outline, drawn, grown, revolved, settled, slope, smooth_line
from .parts import Part, resting_on, shaped


@dataclass(frozen=True)
class Torso:
    """(radius, height) pairs from the hem up, and how flat it is front to back."""

    line: Array
    depth: float
    field: Field

    @classmethod
    def turned(cls, ring: Sequence[Sequence[float]] | Array, depth: float) -> Torso:
        line = smooth_line(ring, 120)
        return cls(line, depth, revolved(Outline(drawn([(0, line[0, 1])], line)), depth))

    def radius(self, height: Array | float) -> Array:
        return np.interp(height, self.line[:, 1], self.line[:, 0])

    def at(self, angle: Array, height: Array, off: float) -> Array:
        """Points of the torso, `off` its surface; the angle starts at the front."""
        r = self.radius(height)
        p = np.stack([r * np.sin(angle), -r * self.depth * np.cos(angle), np.asarray(height, float)], 1)
        out = settled(self.field, p)
        return out + slope(self.field, out) * off


def coat(
    name: str,
    bone: str,
    material: str,
    torso: Torso,
    front: Array,
    *,
    off: float = 0.014,
    thick: float = 0.034,
    rows: int = 30,
    columns: int = 15,
    tint: Callable[[Array], Array] | None = None,
) -> Part:
    """Half a coat (the viewer's right, then mirrored by the caller): `front` is its front edge
    from the neck down and around to the side, as (angle, height)."""
    walk = np.concatenate([[0], np.cumsum(np.hypot(*(np.diff(front, axis=0) * [0.4, 1.0]).T))])
    s = np.linspace(0, 1, rows)
    edge = np.stack([np.interp(s * walk[-1], walk, front[:, k]) for k in (0, 1)], 1)
    back = np.stack([np.full(rows, np.pi), front[0, 1] + (front[-1, 1] - front[0, 1]) * s], 1)
    u = np.linspace(0, 1, columns) ** 1.15
    grid = edge[None] + (back - edge)[None] * u[:, None, None]  # columns x rows
    flat = grid.reshape(-1, 2)
    verts = torso.at(flat[:, 0], flat[:, 1], off)
    normals = slope(torso.field, verts)
    faces = [(c * rows + r, c * rows + r + 1, (c + 1) * rows + r + 1, (c + 1) * rows + r) for c in range(columns - 1) for r in range(rows - 1)]
    # its edge, all around: down the front, then along the hem to the back
    rim = [*range(rows), *(c * rows + rows - 1 for c in range(1, columns))]
    at, up = verts[rim], normals[rim]
    ahead = np.gradient(at, axis=0)
    inward = np.cross(up, ahead)
    inward /= np.linalg.norm(inward, axis=1, keepdims=True)
    heart = verts.mean(axis=0)
    if ((heart - at) * inward).sum() < 0:
        inward = -inward
    inward[-1, 0] = 0.0
    previous = np.array(rim)
    total = [verts]
    looks = [normals]
    count = len(verts)
    for share, inset, turn in ((0.10, -0.004, 45), (0.45, -0.007, 90), (0.85, -0.003, 135), (1.0, 0.006, 180), (1.0, 0.060, 180)):
        ring = at - up * thick * share + inward * inset
        a = np.radians(turn)
        total.append(ring)
        looks.append(up * np.cos(a) - inward * np.sin(a))
        now = np.arange(len(rim)) + count
        faces += [(previous[k], previous[k + 1], now[k + 1], now[k]) for k in range(len(rim) - 1)]
        previous, count = now, count + len(rim)
    points = np.concatenate(total)
    worn = np.full(len(points), 0.5)
    worn[len(verts) : len(verts) + 2 * len(rim)] = 0.80
    return shaped(name, bone, material, points, faces, normals=np.concatenate(looks), worn=worn, tint=0.0 if tint is None else tint(points))


def seen_edge(torso: Torso, points: Array) -> Array:
    """The (angle, height) of points of the front given by their (x, z); past the side, the side."""
    x, z = points[:, 0], points[:, 1]
    return np.stack([np.arcsin(np.clip(x / torso.radius(z), 0.0, 1.0)), z], 1)


def patch(
    name: str,
    bone: str,
    material: str,
    outline: Array,
    surface: Field,
    raised: float,
    *,
    bevel: float = 0.006,
    foot: float = 0.020,
    tint: float = 0.0,
    rings: Sequence[float] = (0.82, 0.55, 0.25),
) -> Part:
    """A piece of cloth sewn on the front: its outline is given in the picture, its edge is
    rounded, and goes `foot` below what carries it."""
    loop = np.asarray(outline, float)
    x, y = loop[:, 0], loop[:, 1]
    if (x * np.roll(y, -1) - np.roll(x, -1) * y).sum() < 0:
        loop = loop[::-1]
    ahead = np.roll(loop, -1, axis=0) - np.roll(loop, 1, axis=0)
    ahead /= np.maximum(np.linalg.norm(ahead, axis=1, keepdims=True), 1e-12)
    inwards = np.stack([-ahead[:, 1], ahead[:, 0]], 1)
    heart = loop.mean(axis=0)
    inner = loop + inwards * bevel
    flat = [loop, loop + inwards * bevel * 0.30, inner, *(heart + (inner - heart) * k for k in rings), heart[None, :]]
    lows = [-foot, raised * 0.55, raised, *([raised] * len(rings)), raised]
    tilts = [88.0, 55.0, 0.0, *([0.0] * len(rings)), 0.0]
    verts, looks = [], []
    for ring, high, tilt in zip(flat, lows, tilts, strict=True):
        at = resting_on(surface, ring)
        out = slope(surface, at)
        side = np.zeros_like(at)
        if tilt:
            side[:, 0], side[:, 2] = -inwards[:, 0], -inwards[:, 1]
            side -= out * (side * out).sum(axis=1, keepdims=True)
            side /= np.linalg.norm(side, axis=1, keepdims=True)
        verts.append(at + out * high)
        looks.append(out * np.cos(np.radians(tilt)) + side * np.sin(np.radians(tilt)))
    n = len(loop)
    faces: list[tuple[int, ...]] = [(i * n + j, i * n + (j + 1) % n, (i + 1) * n + (j + 1) % n, (i + 1) * n + j) for i in range(len(flat) - 2) for j in range(n)]
    last = (len(flat) - 2) * n
    faces += [(last + j, last + (j + 1) % n, last + n) for j in range(n)]
    worn = np.full(sum(len(v) for v in verts), 0.5)
    worn[n : 3 * n] = 0.78
    shade = np.full(len(worn), tint)
    shade[:n], shade[n : 2 * n] = 1.0, max(tint, 0.30)  # the crease where it is sewn
    return shaped(name, bone, material, np.concatenate(verts), faces, normals=np.concatenate(looks), tint=shade, worn=worn)


def behind(torso: Torso, x: float, z: float, off: float) -> Array:
    """A point of the back, at this (x, z)."""
    angle = np.pi - np.arcsin(np.clip(x / torso.radius(z), -1, 1))
    return torso.at(np.array([angle]), np.array([z]), off)[0]


__all__ = ["Torso", "behind", "coat", "grown", "patch", "seen_edge"]
