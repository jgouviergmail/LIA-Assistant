"""BIP, as one more companion: its own meshes (`bip3d/`), lightened and lit.

Three things are its alone. A blue ball fills each shoulder, so that the joint is never empty
whatever the arm does; a blue ring stands at each hip and shares the bend between the leg and
the body; and the shade of its white parts is the same all around at one height, instead of
blotches that only the head used to hide.

The two versions share every part, measured apart (`bip3d/geometry.py`). The feminine one has a
slimmer silhouette, a blue roll around the neck and a ribbon on the cap, as it is drawn.
"""

from __future__ import annotations

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from bip3d import body
from bip3d import geometry as geo

from . import parts as shop
from . import ribbon
from .fields import Field, turn
from .parts import Part, both
from .rig import Companion, Joints

Array = np.ndarray
FONT = "C:/Windows/Fonts/ARLRDBD.TTF"
# The ear never moves by itself; the glass is the material that carries the face.
BONES = {"ear.L": "head", "ear.R": "head"}
MATERIALS = {"screen": "face"}
# The ball of a shoulder: a little inside the sleeve, its height and its radius.
SHOULDER_IN, SHOULDER_Z, SHOULDER_RADIUS = 0.008, 0.684, 0.116
HIP_Y, HIP_Z = -0.017, 0.365
# The ribbon rests on the front of the cap, its knot sunk a little in it: no daylight under it.
BOW_AT, BOW_WIDE, BOW_TALL = (0.0, -0.40, 2.203), 0.70, 0.365


def _arrays(mesh: bpy.types.Mesh) -> tuple[Array, Array]:
    mesh.calc_loop_triangles()
    points = np.empty(len(mesh.vertices) * 3)
    mesh.vertices.foreach_get("co", points)
    corners = np.empty(len(mesh.loop_triangles) * 3, int)
    mesh.loop_triangles.foreach_get("vertices", corners)
    return points.reshape(-1, 3), corners.reshape(-1, 3)


def _normals(part: body.Part, at: Array) -> Array:
    """Normals of the full mesh under the points of the light one: both shade alike."""
    points, tris = _arrays(part.obj.data)
    full = np.array([v.normal[:] for v in part.obj.data.vertices])
    tree = BVHTree.FromPolygons(points.tolist(), tris.tolist())
    out = np.empty_like(at)
    for i, p in enumerate(at):
        hit, _, face, _ = tree.find_nearest(Vector(p))
        a, b, c = points[tris[face]]
        (s, t), *_ = np.linalg.lstsq(np.stack([b - a, c - a], 1), np.array(hit) - a, rcond=None)
        n = full[tris[face]].T @ np.array([1 - s - t, s, t])
        out[i] = n / np.linalg.norm(n)
    return out


def _lightened(part: body.Part) -> list[Part]:
    """One part with the triangles it may keep, one piece per material."""
    _, tris = _arrays(part.obj.data)
    part.obj.modifiers.new("triangles", "TRIANGULATE").quad_method = "BEAUTY"
    light = part.obj.modifiers.new("light", "DECIMATE")
    light.ratio = min(1.0, part.budget / len(tris))
    light.use_symmetry, light.symmetry_axis = part.name in body.MIRRORED, "X"
    bpy.context.view_layer.update()
    mesh = part.obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    points, thin = _arrays(mesh)
    slots = np.array([t.material_index for t in mesh.loop_triangles])
    normals = _normals(part, points)
    out = []
    for slot, material in enumerate(part.obj.data.materials):
        verts, own, keep = shop._used(points, thin[slots == slot])
        count = len(verts)
        out.append(
            Part(
                part.name,
                BONES.get(part.bone, part.bone),
                MATERIALS.get(material.name, material.name),
                verts,
                own,
                normals[keep],
                np.zeros((count, 2)),
                np.zeros(count),
                np.full(count, 0.5),
            )
        )
    return out


def _shoulder(m: geo.Measures) -> Part:
    rows, columns = 10, 16
    a = np.pi * np.arange(rows + 1)[:, None] / rows
    b = 2 * np.pi * np.arange(columns)[None, :] / columns
    out = np.stack([np.sin(a) * np.cos(b), np.sin(a) * np.sin(b), np.cos(a) * np.ones_like(b)], -1)
    out = out.reshape(-1, 3)
    i = np.arange(rows)[:, None] * columns + np.arange(columns)[None, :]
    j = np.arange(rows)[:, None] * columns + (np.arange(columns)[None, :] + 1) % columns
    tris = np.concatenate(
        [
            np.stack([i, i + columns, j], -1).reshape(-1, 3),
            np.stack([j, i + columns, j + columns], -1).reshape(-1, 3),
        ]
    )
    count = len(out)
    return Part(
        "shoulder",
        "body",
        "blue",
        np.array([m.shoulder - SHOULDER_IN, geo.ARM_Y, SHOULDER_Z]) + out * SHOULDER_RADIUS,
        tris,
        out,
        np.zeros((count, 2)),
        np.zeros(count),
        np.full(count, 0.5),
    )


def _sunk(part: Part, m: geo.Measures) -> Part:
    """The white of a leg never shows through the heel of its boot."""
    side = 1 if part.bone.endswith("L") else -1
    x, y, h = part.verts[:, 0] - side * m.leg, part.verts[:, 1] - geo.LEG_Y, part.verts[:, 2]
    front = np.clip(-y / np.maximum(np.hypot(x, y), 1e-6), 0, 1)
    rim = 0.088 + 0.104 * front**1.06
    k = 1 - 0.10 * np.clip((rim - 0.006 - h) / 0.02, 0, 1)
    part.verts = np.stack([side * m.leg + x * k, geo.LEG_Y + y * k, h], 1)
    return part


def _even(at: Array, light: Array, spread: float, steps: Array) -> Array:
    """The light of points that are alike, once blotches are averaged away."""
    level = [np.average(light, weights=np.exp(-(((at - s) / spread) ** 2))) for s in steps]
    return np.interp(at, steps, np.array(level))


def relight(part: Part, light: Array) -> Array:
    """The glass makes its own light; the white of the body and the chin are evened."""
    if part.material == "face":
        return np.ones(len(light))
    if part.name == "shoulder":
        return np.full(len(light), 0.59) + 0.157 * np.maximum(-part.normals[:, 1], 0)
    if part.name == "body":
        z = part.verts[:, 2]
        even = _even(z, light, 0.035, np.linspace(z.min(), z.max(), 40))
        # the belly keeps a little of its own light, its top never turns to dirt
        return np.clip(0.8 * even + 0.2 * light, 0.463, 1)
    if part.name == "head-shell":
        below = part.verts[:, 2] < 0.80
        ring = np.hypot(part.verts[below, 0] / 0.97, part.verts[below, 1] / 0.63)
        even = _even(ring, light[below], 0.10, np.linspace(0, 1.05, 24))
        out = light.copy()
        out[below] = np.clip(0.85 * even + 0.15 * light[below], 0.439, 1)
        return out
    return light


def _filled(*points: Array) -> Field:
    """The distance to hollow parts, as if each were full: the convex skin around its points."""
    trees = [BVHTree.FromPolygons(v.tolist(), f) for v, f in (shop.hull(p) for p in points)]

    def field(p: Array) -> Array:
        out = np.empty(len(p))
        for i, point in enumerate(p):
            at = Vector(point)
            best = 9.0
            for tree in trees:
                near, normal, _, distance = tree.find_nearest(at)
                best = min(best, -distance if (at - near).dot(normal) < 0 else distance)
            out[i] = best
        return out

    return field


def build(variant: str) -> Companion:
    """BIP at rest."""
    female = variant == "female"
    m = geo.FEMALE if female else geo.MALE
    made = body.build(FONT, m)
    full = {(p.name, p.bone): _arrays(p.obj.data)[0] for p in made}
    arm = [tuple(geo.arm_frame(1, d, m)[0]) for d in (0.0, geo.ELBOW_S, geo.WRIST_S, geo.TIP_S)]
    joints = Joints(
        neck=(0.0, -0.03, 0.70),
        hip=(m.hip, HIP_Y, HIP_Z),
        foot=(m.leg, geo.LEG_Y, 0.0),
        shoulder=arm[0],
        elbow=arm[1],
        wrist=arm[2],
        tip=arm[3],
        bow=((0.0, BOW_AT[1], BOW_AT[2] - 0.15), (0.0, BOW_AT[1], BOW_AT[2] + 0.10)) if female else None,
        ring=True,
    )
    out = Companion("bip", variant, joints, relight=relight)
    for part in made:
        for one in _lightened(part):
            out.add(_sunk(one, m) if one.name == "dome" else one)
    out.add(both(_shoulder(m)))
    trunk = [full["body", "body"]]
    if m.collar is not None:
        radius = m.collar[1]
        roll = shop.swept("collar", "body", "blue", geo.collar(m), radius, radius, up=(0, 0, 1), sides=10, closed=True)
        out.add(roll)
        trunk.append(roll.verts)
    if female:
        out.add(*ribbon.bow("bow", BOW_AT, BOW_WIDE, BOW_TALL, hollow=0.05, lean=turn("x", -6)))
    shell = np.concatenate([full[name, "head"] for name in ("head-shell", "head-cap", "screen")])
    ears = [v for (_, bone), v in full.items() if bone.startswith("ear")]
    tied = [p.verts for p in out.parts if p.bone == "bow"]
    out.solids["head"] = _filled(shell, *ears, *([np.concatenate(tied)] if tied else []))
    out.solids["body"] = _filled(*trunk)
    for side in ("L", "R"):
        boot = [full[name, f"foot.{side}"] for name in ("dome", "boot", "sole")]
        out.solids[f"foot.{side}"] = _filled(*boot)
    return out
