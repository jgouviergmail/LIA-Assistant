"""A hairdresser: locks read on a drawing, laid over a head, and gathered behind it.

A drawing only shows the front. A lock is given by the line its middle follows there; its depth
comes from the head it lies on, and it may go on past the outline, around to the back.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

import numpy as np

from .fields import Array, Field, Outline, ball, carved, common, cut_out, ease, grown, melted, slope, smooth_line, turn
from .parts import DISTANCE, EYE_LEVEL, Part, swept, unburied
from .rig import Board

Points = Sequence[tuple[float, float]]
AXIS_DEPTH = 0.05  # the back of a head is measured around an axis a little behind its middle
# How many of the sixty points of its line a free lock keeps past the outline of the head, and
# the least its end narrows to, as a share of its width.
PAST_THE_HEAD, ROUND_END = 2, 0.34


@dataclass(frozen=True)
class Lock:
    """One lock of hair: the line its middle follows on the drawing, its width in pixels, how far
    it stands out of the head. `behind` goes on past the outline: (degrees round to the back,
    height in pixels). `depth` hangs it before everything, at that distance."""

    line: Points
    wide: float
    lift: float = 0.0
    tint: float = 0.5
    root: float = 0.18
    tip: float = 0.05
    behind: Points = ()
    depth: float | None = None


def from_crop(left: float, top: float, scale: float = 3.0) -> Callable[[Points], Points]:
    """Points read on an enlarged cut of the drawing."""
    return lambda points: [(left + x / scale, top + y / scale) for x, y in points]


def hairy(b: Board, skull: Field, masses: Sequence[Field], nape: float, face: Points) -> Field:
    """A whole head of hair as one soft shape: its masses over the skull, the face left bare
    along the hair line of the drawing."""
    scalp = common(grown(skull, 0.022), lambda p: b.z(nape) - p[:, 2], 0.04)
    bare = Outline(smooth_line([(b.x(x), b.z(y)) for x, y in face], 170, closed=True))
    return carved(melted(0.07, *masses, scalp), cut_out(bare, 1.2, 0.0, -1.05), 0.016)


# --------------------------------------------------------------------------- lines


def calmed(line: Array, rounds: int) -> Array:
    """A line whose small jumps are smoothed, its ends held."""
    for _ in range(rounds):
        line = np.concatenate([line[:1], (line[:-2] + 2 * line[1:-1] + line[2:]) / 4, line[-1:]])
    return line


def _seen(head: Field, drawn_: Array) -> tuple[Array, Array]:
    """The points of a head one sees at these (x, z) of the drawing, and which of them stand on
    it; beside it, the nearest there is. What stands nearer looks larger: each point is brought
    back to its true place."""
    ys = np.linspace(-1.0, 0.35, 136)
    y = np.zeros(len(drawn_))
    for _ in range(3):
        k = (DISTANCE + y) / DISTANCE
        flat = np.stack([drawn_[:, 0] * k, EYE_LEVEL + (drawn_[:, 1] - EYE_LEVEL) * k], 1)
        d = np.stack([head(np.stack([flat[:, 0], np.full(len(flat), v), flat[:, 1]], 1)) for v in ys])
        on = (d <= 0).any(axis=0)
        y = ys[np.where(on, np.argmax(d <= 0, axis=0), np.argmin(d, axis=0))]
        y = calmed(y[:, None], 12)[:, 0]
    return np.stack([flat[:, 0], y, flat[:, 1]], 1), on


def around(b: Board, head: Field, behind: Points, side: float) -> Array:
    """Points of a head past its outline: (degrees round to the back, height in pixels)."""
    out = []
    r = np.linspace(0.02, 1.3, 520)
    for degrees, y in behind:
        a = np.radians(degrees)
        ray = np.stack([side * r * np.cos(a), AXIS_DEPTH + r * np.sin(a), np.full(len(r), b.z(y))], 1)
        inside = np.nonzero(head(ray) <= 0)[0]
        out.append(ray[inside[-1]] if len(inside) else ray[0])
    return np.array(out)


def _by_curve(path: Array, count: int) -> Array:
    """Positions along a path, closer together where it turns."""
    step = np.diff(path, axis=0)
    size = np.maximum(np.linalg.norm(step, axis=1), 1e-9)
    ahead = step / size[:, None]
    bends = np.arccos(np.clip((ahead[:-1] * ahead[1:]).sum(axis=1), -1, 1))
    near = np.concatenate([[0], bends]) + np.concatenate([bends, [0]])
    weight = size / size.sum() + 0.55 * near / max(float(near.sum()), 2.5)
    walked = np.concatenate([[0], np.cumsum(weight)])
    return np.interp(np.linspace(0, walked[-1], count), walked, np.linspace(0, 1, len(path)))


# --------------------------------------------------------------------------- locks


def band(
    head: Field,
    path: Array,
    wide: float,
    *,
    lift: float = 0.0,
    tint: float = 0.5,
    root: float = 0.18,
    tip: float = 0.05,
    tucked: bool = False,
    hanging: bool = False,
    name: str = "lock",
    densest: int = 26,
) -> Part:
    """A lock along a path on the head: its root dives under the others, its tip runs free, or is
    tucked under what gathers it."""
    ahead = np.diff(path, axis=0)
    ahead /= np.maximum(np.linalg.norm(ahead, axis=1, keepdims=True), 1e-9)
    turns = float(np.arccos(np.clip((ahead[:-1] * ahead[1:]).sum(axis=1), -1, 1)).sum())
    at = _by_curve(path, int(np.clip(7 + 3.8 * turns, 9, densest)))
    path = np.stack([np.interp(at, np.linspace(0, 1, len(path)), path[:, k]) for k in range(3)], 1)
    up = np.tile([0.0, -1.0, 0.0], (len(path), 1)) if hanging else calmed(slope(head, path, 0.02), 2)
    up /= np.linalg.norm(up, axis=1, keepdims=True)
    walked = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    t = walked / walked[-1]
    rise = lift * (0.25 + 0.75 * np.sin(t * np.pi))
    if not hanging:
        rise -= 0.026 * ease(1 - t, 0.88, 1.0)
        if tucked:
            rise -= 0.030 * ease(t, 0.88, 1.0)
    # a crescent: full almost to its end, then a point
    fall = np.clip((t - 0.58) / 0.42, 0, 1) ** 1.9
    width = wide / 2 * (root + (1 - root) * ease(t, 0.0, 0.26)) * (1 - (1 - tip) * fall)
    part = swept(name, "head", "hair", path + up * rise[:, None], width, width * 0.44 + 0.0035, up=up, sides=8, tint=tint, caps=1)
    return _without_lining(part, t, up) if tucked else part


def _without_lining(part: Part, t: Array, up: Array) -> Part:
    """A lock that lies on the head from end to end shows nothing of its underside."""
    ups = np.stack([np.interp(part.coords[:, 1], t, up[:, k]) for k in range(3)], 1)
    a, b, c = (part.verts[part.tris[:, k]] for k in range(3))
    face = np.cross(b - a, c - a)
    face /= np.maximum(np.linalg.norm(face, axis=1, keepdims=True), 1e-12)
    return replace(part, tris=part.tris[(face * ups[part.tris[:, 0]]).sum(axis=1) > -0.45])


def combed(b: Board, head: Field, locks: Sequence[Lock]) -> list[Part]:
    """Every lock of the drawing, laid on the head."""
    out = []
    for lock in locks:
        flat = smooth_line([(b.x(x), b.z(y)) for x, y in lock.line], 60)
        path, on = _seen(head, flat)
        if lock.depth is not None:
            path = np.stack([flat[:, 0], np.full(len(flat), lock.depth), flat[:, 1]], 1)
        free = not lock.behind and lock.depth is None
        if lock.behind:
            last = int(np.nonzero(on)[0][-1])
            more = around(b, head, lock.behind, float(np.sign(path[-1, 0])))
            path = smooth_line(np.concatenate([path[: max(last - 3, 8) : 4], more]), 90)
        elif free and on.any():
            # a lock that runs free stops a little past the head, and ends round: drawn to its
            # very point it stands out of the head as a claw
            path = path[: max(int(np.nonzero(on)[0][-1]) + 1 + PAST_THE_HEAD, 12)]
        out.append(
            band(
                head,
                calmed(path, 2),
                b.s(lock.wide),
                lift=lock.lift,
                tint=lock.tint,
                root=lock.root,
                tip=max(lock.tip, ROUND_END) if free else lock.tip,
                tucked=bool(lock.behind),
                hanging=lock.depth is not None,
            )
        )
    return out


# --------------------------------------------------------------------------- what the drawing hides


def combed_down(b: Board, head: Field, top: float, low: float, count: int, wide: float) -> list[Part]:
    """Short hair on the back of a head: from the whorl of the crown down to the nape."""
    out = []
    for i in range(count):
        side = (i + 0.5) / count * 2 - 1
        heights = np.linspace(top, low + 10 * (i % 2), 11)
        sway = 90 + side * 92 + 5.0 * np.sin(np.linspace(0, 4.4, 11) + i * 1.3)
        path = around(b, head, list(zip(sway, heights, strict=True)), 1.0)
        out.append(band(head, calmed(smooth_line(path, 40), 3), wide, lift=0.014 + 0.010 * (i % 2), tint=0.46 + 0.16 * (i % 2), root=0.30, name="lock-back", densest=13))
    return out


def gathered(b: Board, head: Field, nape: float, knot: float, count: int, wide: float) -> list[Part]:
    """Long hair on the nape: from its hair line up to the knot that holds it."""
    out = []
    for i in range(count):
        side = (i + 0.5) / count * 2 - 1
        share = np.linspace(0, 1, 10)
        degrees = 90 + side * (74 * (1 - share) ** 1.15 + 15 * share)
        heights = nape - 34 * side * side - (nape - 34 * side * side - knot) * share
        path = around(b, head, list(zip(degrees, heights, strict=True)), 1.0)
        out.append(band(head, calmed(smooth_line(path, 40), 3), wide, lift=0.012 + 0.010 * (i % 2), tint=0.44 + 0.18 * (i % 2), root=0.45, tip=0.5, tucked=True, name="lock-back", densest=12))
    return out


def crown_of_rolls(b: Board, middle: tuple[float, float], across: float, high: float, fat: float, depth: float, rolls: int = 12) -> list[Part]:
    """A bun seen from the front: bands of hair wound side by side around its ring."""
    out = []
    for i in range(rolls):
        a = np.radians(-14 + 208 * i / (rolls - 1))
        centre = np.array([b.x(middle[0] + across * np.cos(a)), depth, b.z(middle[1] - high * np.sin(a))])
        away = np.array([np.cos(a) / across, 0.0, np.sin(a) / high])
        away /= np.linalg.norm(away)
        size = b.s(fat) * (0.82 + 0.18 * np.sin(np.clip(a, 0.0, np.pi))) * (1 + 0.04 * np.sin(i * 2.4))
        turns = np.linspace(0, 2 * np.pi, 19)[:-1]
        lean = np.array([0.0, -1.0, 0.0]) + np.array([-away[2], 0.0, away[0]]) * 0.22
        path = centre + size * 0.85 * (np.cos(turns)[:, None] * away + np.sin(turns)[:, None] * lean)
        up = (path - centre) / np.linalg.norm(path - centre, axis=1, keepdims=True)
        roll = swept("roll", "head", "hair", path, b.s(fat * 0.54 + 2 * np.sin(i * 1.7)), size * 0.24, up=up, sides=12, closed=True, tint=0.46 + 0.16 * (i % 2))
        out.append(unburied(roll, ball(centre, size * 0.85), margin=-0.004))
    return out


def coiled(centre: Sequence[float], radius: float, fat: float, lean: float, rounds: float = 1.7) -> Part:
    """The heart of a bun seen from behind: one lock wound on itself, leaning forwards."""
    t = np.linspace(0, 1, 34)
    a = np.pi * 0.4 + t * 2 * np.pi * rounds
    r = radius * (1 - 0.90 * t)
    flat = turn("x", lean)
    path = np.array(centre, float) + np.stack([r * np.cos(a), 0.05 * t, r * np.sin(a)], 1) @ flat.T
    thick = fat * (0.45 + 0.55 * ease(t, 0, 0.12)) * (1 - 0.35 * t)
    return swept("coil", "head", "hair", path, thick, thick * 0.9, up=flat @ [0.0, 1.0, 0.0], sides=8, tint=0.5 + 0.08 * np.sin(t * 9), caps=2)
