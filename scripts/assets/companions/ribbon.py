"""Ribbons tied in a bow: the pink ones of the feminine companions, and a butler's bow tie."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

import numpy as np

from .fields import Array, ease, rounded
from .parts import Part, both, pressed, shaped


def _tube(rows: list[Array], closed_end: bool = True) -> tuple[Array, list[tuple[int, ...]]]:
    """Rings of the same size joined one after the other, the last one drawn shut."""
    sides = len(rows[0])
    verts = np.concatenate([*rows, rows[-1].mean(axis=0, keepdims=True)] if closed_end else rows)
    faces: list[tuple[int, ...]] = []
    for i in range(len(rows) - 1):
        faces += [(i * sides + j, i * sides + (j + 1) % sides, (i + 1) * sides + (j + 1) % sides, (i + 1) * sides + j) for j in range(sides)]
    if closed_end:
        last = (len(rows) - 1) * sides
        faces += [(last + j, last + (j + 1) % sides, len(verts) - 1) for j in range(sides)]
    return verts, faces


def _loop(width: float, height: float, *, hollow: float, droop: float, sides: int = 22) -> tuple[Array, list[tuple[int, ...]], Array]:
    """One loop, on the viewer's right of the knot: a cushion pinched there by a deep fold,
    flared at its far end. `hollow` draws the middle of its outer edge in, `droop` lowers its
    far corner."""
    w, h, t = width / 2, height / 2, height * 0.31
    angle = np.arange(sides) * 2 * np.pi / sides
    c, s = np.cos(angle), np.sin(angle)
    # fuller than an ellipse: a stuffed cushion
    full = (np.abs(c) ** 2.5 + np.abs(s) ** 2.5) ** (-1 / 2.5)
    c, s = c * full, s * full
    rows, folds = [], []
    spans = [*np.linspace(0.06, 0.80, 11), *(0.80 + 0.20 * np.sin(np.linspace(0, 1, 7)[1:] * np.pi / 2))]
    for x in spans:
        open_ = float(ease(np.array([x]), 0.0, 0.86)[0])
        tall = h * (0.36 + 0.66 * open_**0.9)
        deep = t * (0.60 + 0.40 * open_)
        if x > 0.80:
            k = (x - 0.80) / 0.20
            tall *= (1 - k**3.4) ** (1 / 3.4)
            deep *= max(1 - k**2.2, 0.0) ** (1 / 2.2)
        valley = 0.66 * float(ease(np.array([x]), 0.66, 0.10)[0])
        pinch = 1 - valley * np.exp(-((s / 0.30) ** 2))
        # by the height itself: the last ring, drawn shut, is then one point and not a thorn
        across = x - hollow * ease(np.array([x]), 0.5, 1.0)[0] * (1 - (s * tall / h) ** 2)
        rows.append(np.stack([across * w, -c * deep * pinch, s * tall - droop * h * max(x - 0.35, 0.0) ** 1.4 * (s < 0)], 1))
        folds.append(1 - 0.9 * valley * np.exp(-((s / 0.22) ** 2)) * np.abs(c))
    verts, faces = _tube(rows)
    shade = np.append(np.concatenate(folds), 1.0)
    return verts, faces, 0.12 + 0.42 * shade


def _knot(width: float, height: float, deep: float, seg: int = 18, rows: int = 11) -> tuple[Array, list[tuple[int, ...]]]:
    """The band around the middle: a rounded block."""
    lat = np.linspace(-np.pi / 2 * 0.98, np.pi / 2 * 0.98, rows)
    lon = np.arange(seg) * 2 * np.pi / seg

    def soft(v: Array, power: float) -> Array:
        return np.sign(v) * np.abs(v) ** power

    grid = [np.stack([soft(np.cos(a), 0.42) * soft(np.cos(lon), 0.62) * width, soft(np.cos(a), 0.50) * soft(np.sin(lon), 0.80) * deep, np.full(seg, soft(np.array([np.sin(a)]), 0.62)[0] * height)], 1) for a in lat]
    verts, faces = _tube(grid)
    bottom = len(verts)
    verts = np.concatenate([verts, grid[0].mean(axis=0, keepdims=True)])
    faces += [((j + 1) % seg, j, bottom) for j in range(seg)]
    return verts, faces


def _placed(part: Part, at: Array, lean: Array | None) -> Part:
    if lean is None:
        return replace(part, verts=part.verts + at)
    return replace(part, verts=part.verts @ lean.T + at, normals=part.normals @ lean.T)


def bow(
    name: str,
    centre: Sequence[float],
    width: float,
    height: float,
    *,
    bone: str = "bow",
    material: str = "satin",
    tails: str = "",
    lean: Array | None = None,
    hollow: float = 0.03,
    droop: float = 0.0,
    knot: tuple[float, float] = (0.105, 0.26),
) -> list[Part]:
    """Two loops and a knot facing the viewer; `tails` adds hanging ends, "notched" like a
    swallow's or "pointed"."""
    at = np.array(centre, float)
    verts, faces, worn = _loop(width, height, hollow=hollow, droop=droop)
    out = both(shaped(f"{name}-loop", bone, material, verts, faces, worn=worn))
    verts, faces = _knot(knot[0] * width, knot[1] * height, 0.215 * height)
    out.append(shaped(f"{name}-knot", bone, material, verts + [0, -0.065 * height, 0], faces, worn=0.56))
    if tails:
        out += both(_tail(name, bone, material, width, height, tails))
    return [_placed(p, at, lean) for p in out]


def _tail(name: str, bone: str, material: str, width: float, height: float, kind: str) -> Part:
    """A hanging end, on the viewer's right."""
    w, h = width, height
    if kind == "notched":
        points = [(0.04 * w, -0.10 * h), (0.12 * w, -0.06 * h), (0.28 * w, -0.48 * h), (0.41 * w, -0.86 * h), (0.300 * w, -0.885 * h), (0.245 * w, -1.06 * h), (0.145 * w, -0.70 * h)]
        radii = [0.02 * h, 0.02 * h, 0.5 * h, 0.03 * h, 0.03 * h, 0.03 * h, 0.5 * h]
    else:
        points = [(0.05 * w, -0.10 * h), (0.14 * w, -0.06 * h), (0.32 * w, -0.50 * h), (0.40 * w, -0.98 * h), (0.37 * w, -1.00 * h), (0.18 * w, -0.52 * h)]
        radii = [0.02 * h, 0.02 * h, 0.6 * h, 0.04 * h, 0.04 * h, 0.6 * h]
    part = pressed(f"{name}-tail", bone, material, [rounded(points, radii, 5)], 0.055 * h, 0.04 * h, steps=2)
    # it falls a little backwards, with one soft fold along it
    verts = part.verts.copy()
    verts[:, 1] += 0.05 * h + 0.05 * h * np.cos((verts[:, 0] / w + verts[:, 2] / h * 0.35) * 18)
    return replace(part, verts=verts, worn=np.full(len(verts), 0.5))

