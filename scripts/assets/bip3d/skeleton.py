"""The bones that carry BIP's parts, as the application needs them: rest matrices and parents.

A bone's Y axis runs along it and its Z axis looks at the viewer, so turning a limb around its
own Z swings it in the plane of the picture. `.L` is BIP's left, on the viewer's right (+X).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import geometry as geo

Array = np.ndarray


@dataclass(frozen=True)
class Bone:
    """One bone at rest. `order` is the order in which its three rotations apply."""

    name: str
    parent: str | None
    head: Array
    tail: Array
    order: str

    @property
    def rest(self) -> Array:
        """Three rows of four numbers: the bone's axes, then its head."""
        along = (self.tail - self.head) / np.linalg.norm(self.tail - self.head)
        out = np.array([0.0, -1.0, 0.0])
        out = out - along * (out @ along)
        out /= np.linalg.norm(out)
        return np.column_stack([np.cross(along, out), along, out, self.head])


def _bone(
    name: str,
    parent: str | None,
    head: tuple[float, ...],
    tail: tuple[float, ...],
    order: str = "XYZ",
) -> Bone:
    return Bone(name, parent, np.array(head, float), np.array(tail, float), order)


def bones() -> list[Bone]:
    """Every bone, parents first."""
    y = geo.BODY_Y
    chain = [
        _bone("root", None, (0, 0, 0), (0, 0, 0.25), "YXZ"),
        _bone("body", "root", (0, y, 0.36), (0, y, 0.66), "YXZ"),
        _bone("head", "body", (0, -0.02, 0.70), (0, -0.02, 1.30), "YXZ"),
    ]
    for side, s in ((1, "L"), (-1, "R")):
        joints = [
            tuple(geo.arm_frame(side, d)[0]) for d in (0.0, geo.ELBOW_S, geo.WRIST_S, geo.TIP_S)
        ]
        chain += [
            _bone(f"ear.{s}", "head", (side * 0.90, -0.165, 1.3025), (side * 1.12, -0.165, 1.3025)),
            _bone(f"arm.{s}", "body", joints[0], joints[1]),
            _bone(f"forearm.{s}", f"arm.{s}", joints[1], joints[2]),
            _bone(f"hand.{s}", f"forearm.{s}", joints[2], joints[3]),
            _bone(
                f"foot.{s}",
                "root",
                (side * geo.LEG_X, geo.LEG_Y, 0),
                (side * geo.LEG_X, geo.LEG_Y, 0.25),
            ),
            _bone(
                f"hip.{s}", f"foot.{s}", (side * 0.302, -0.02, 0.235), (side * 0.274, -0.02, 0.470)
            ),
        ]
    return chain


def hip_anchor(side: int) -> Array:
    """Point of the body that a hip sleeve stretches to."""
    return np.array([side * 0.274, -0.02, 0.470])
