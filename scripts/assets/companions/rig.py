"""What holds a companion together: its bones, its joints and the volumes its limbs go around.

The names are the same for every body, so that one engine moves them all. A bone's Y axis runs
along it and its Z axis looks at the viewer: turning a limb around its own Z swings it in the
plane of the picture. `.L` is the companion's left, on the viewer's right (+X).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import numpy as np

from .fields import Field
from .parts import Part

Array = np.ndarray
Point = Sequence[float]
UP = np.array([0.0, 0.0, 0.25])


class Board:
    """The drawing pinned on the wall: its pixels (a board of 1000) as units of the model."""

    def __init__(self, centre: float, ground: float, unit: float):
        self.centre, self.ground, self.unit = centre, ground, unit

    def x(self, pixel: float) -> float:
        return (pixel - self.centre) / self.unit

    def z(self, pixel: float) -> float:
        return (self.ground - pixel) / self.unit

    def s(self, pixels: float) -> float:
        return pixels / self.unit

    def at(self, px: float, pz: float, y: float = 0.0) -> Array:
        return np.array([self.x(px), y, self.z(pz)])

    def ring(self, points: Sequence[tuple[float, float]]) -> Array:
        """(radius, height) pairs in pixels, for a shape turned around its axis."""
        return np.array([(self.s(r), self.z(h)) for r, h in points])


# One unit is 414 pixels of a drawing of 1254, seen here on a board of 1000.
BOARD_UNIT = 414 * 1000 / 1254


@dataclass(frozen=True)
class Bone:
    """One bone at rest. `order` is the order in which its three rotations apply."""

    name: str
    parent: str | None
    head: Array
    tail: Array
    order: str = "XYZ"

    @property
    def rest(self) -> Array:
        """Three rows of four numbers: the bone's axes, then its head."""
        along = (self.tail - self.head) / np.linalg.norm(self.tail - self.head)
        out = np.array([0.0, -1.0, 0.0])
        out = out - along * (out @ along)
        out /= np.linalg.norm(out)
        return np.column_stack([np.cross(along, out), along, out, self.head])


@dataclass
class Joints:
    """Points shared by two parts, given on the viewer's right."""

    neck: Point | None = None
    hip: Point | None = None
    foot: Point | None = None
    shoulder: Point | None = None
    elbow: Point | None = None
    wrist: Point | None = None
    tip: Point | None = None
    # what wobbles on it: a leaf, a key, a ribbon; where it is fixed, and which way it stands
    extra: tuple[Point, Point] | None = None
    bow: tuple[Point, Point] | None = None
    # a ring at each hip, which shares the bend between the leg and the body
    ring: bool = False


def bones(joints: Joints) -> list[Bone]:
    """Every bone, parents first; the ones a body does not have stand at its middle."""
    zero = np.zeros(3)
    neck = np.array(joints.neck if joints.neck is not None else (0, 0, 0.35), float)
    hip = np.array(joints.hip if joints.hip is not None else (0.3, 0, 0.3), float)
    foot = np.array(joints.foot if joints.foot is not None else (hip[0], 0, 0), float)
    middle = np.array([0.0, neck[1], hip[2]])
    out = [
        Bone("root", None, zero, UP, "YXZ"),
        Bone("body", "root", middle, middle + UP, "YXZ"),
        Bone("head", "body", neck, neck + UP, "YXZ"),
    ]
    arm = [joints.shoulder, joints.elbow, joints.wrist, joints.tip]
    for side, k in (("L", np.ones(3)), ("R", np.array([-1.0, 1.0, 1.0]))):
        if all(p is not None for p in arm):
            s, e, w, t = (np.array(p, float) * k for p in arm if p is not None)
            out += [
                Bone(f"arm.{side}", "body", s, e),
                Bone(f"forearm.{side}", f"arm.{side}", e, w),
                Bone(f"hand.{side}", f"forearm.{side}", w, t),
            ]
        if joints.foot is not None:
            out.append(Bone(f"foot.{side}", "root", foot * k, foot * k + UP))
        if joints.ring:
            out.append(Bone(f"hip.{side}", "body", hip * k, hip * k + UP))
    for name, hung in (("extra", joints.extra), ("bow", joints.bow)):
        if hung is not None:
            out.append(Bone(name, "head", np.array(hung[0], float), np.array(hung[1], float)))
    return out


@dataclass
class Companion:
    """One finished body: what is seen, what holds it, and what its limbs must go around."""

    name: str
    variant: str
    joints: Joints
    parts: list[Part] = field(default_factory=list)
    solids: dict[str, Field] = field(default_factory=dict)
    # what a scarf goes around, when the whole body is too much
    wrapped: Field | None = None
    # corrects the light a part was given, when the shape alone does not tell it
    relight: Callable[[Part, Array], Array] | None = None

    def add(self, *parts: Part | list[Part]) -> Companion:
        for p in parts:
            self.parts += p if isinstance(p, list) else [p]
        for p in self.parts:
            if len(p.tris) == 0:
                raise ValueError(f"nothing is left of {p.name}")
        return self
