"""BIP's parts as Blender meshes, each with its bone and the number of triangles it may keep."""

from __future__ import annotations

from dataclasses import dataclass

import bmesh
import bpy
import numpy as np
from mathutils import Vector

from . import geometry as geo

MATERIALS = ("white", "blue", "screen", "bezel", "rubber", "print")
# What the page shows is about 350 pixels tall at most: past these counts nothing more is seen.
BUDGET = {
    "head-shell": 2600,
    "head-cap": 520,
    "screen": 900,
    "body": 620,
    "neck": 120,
    "print": 220,
    "ear-base": 420,
    "ear-button": 220,
    "sleeve": 240,
    "forearm": 330,
    "hand": 270,
    "dome": 340,
    "boot": 560,
    "sole": 300,
    "hip": 150,
}
MIRRORED = ("head-shell", "head-cap", "screen", "body")


@dataclass
class Part:
    """One rigid part: its full-detail mesh object, its bone and its triangle budget."""

    name: str
    obj: bpy.types.Object
    bone: str

    @property
    def budget(self) -> int:
        return BUDGET[self.name]


def _object(name: str, mesh: bpy.types.Mesh) -> bpy.types.Object:
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _materials(mesh: bpy.types.Mesh, names: tuple[str, ...]) -> None:
    mesh.materials.clear()
    for name in names:
        mesh.materials.append(bpy.data.materials.get(name) or bpy.data.materials.new(name))


def _part(
    name: str,
    data: geo.MeshData,
    materials: tuple[str, ...],
    bone: str,
    inside: np.ndarray | None = None,
) -> Part:
    """Faces are turned away from `inside` (the centre of the part by default)."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(data.verts.tolist(), [], data.faces)
    _materials(mesh, materials)
    if data.slots:
        mesh.polygons.foreach_set("material_index", data.slots)
    centre = Vector(data.verts.mean(axis=0) if inside is None else inside)
    if sum((p.center - centre).dot(p.normal) * p.area for p in mesh.polygons) < 0:
        mesh.flip_normals()
    mesh.shade_smooth()
    mesh.validate()
    return Part(name, _object(name, mesh), bone)


def _print(text: str, font: str, spacing: float, m: geo.Measures) -> Part:
    """Lettering printed on the belly, cut finely enough to follow its curve."""
    width, height = m.print
    curve = bpy.data.curves.new("print", "FONT")
    curve.body, curve.align_x, curve.align_y = text, "CENTER", "CENTER"
    curve.font = bpy.data.fonts.load(font, check_existing=True)
    curve.resolution_u, curve.space_character = 6, spacing
    draft = _object("print", curve)
    bpy.context.view_layer.update()
    mesh = bpy.data.meshes.new_from_object(
        draft.evaluated_get(bpy.context.evaluated_depsgraph_get())
    )
    bpy.data.objects.remove(draft)
    points = np.empty(len(mesh.vertices) * 3)
    mesh.vertices.foreach_get("co", points)
    points = points.reshape(-1, 3)
    low, high = points.min(axis=0), points.max(axis=0)
    points = (points - (low + high) / 2) * (width / (high[0] - low[0]))
    mesh.vertices.foreach_set("co", points.ravel())
    bm = bmesh.new()
    bm.from_mesh(mesh)
    half = np.abs(points).max(axis=0)
    for axis in (0, 1):
        for cut in np.arange(-half[axis], half[axis], 0.011):
            plane, normal = Vector((0, 0, 0)), Vector((0, 0, 0))
            plane[axis], normal[axis] = cut, 1
            bmesh.ops.bisect_plane(
                bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=plane, plane_no=normal
            )
    for v in bm.verts:
        point, normal = geo.body_front(np.array(v.co.x), np.array(v.co.y + height), m)
        v.co = Vector(point + normal * 0.0012)
    bm.to_mesh(mesh)
    bm.free()
    if sum(p.normal.y * p.area for p in mesh.polygons) > 0:
        mesh.flip_normals()
    _materials(mesh, ("print",))
    mesh.shade_smooth()
    return Part("print", _object("print", mesh), "body")


def build(font: str, m: geo.Measures) -> list[Part]:
    """Every part of one BIP at rest."""
    surface, equator = geo.head_surface(m)
    parts = [
        _part("head-shell", geo.head_shell(surface, m), ("white",), "head", geo.HEAD_INSIDE),
        _part("head-cap", geo.cap(surface, equator), ("blue",), "head", geo.HEAD_INSIDE),
        _part("screen", geo.screen(m), ("screen", "bezel"), "head", geo.HEAD_INSIDE),
        _part("body", geo.body(m), ("white",), "body"),
        _part("neck", geo.neck(), ("rubber",), "body"),
        _print("LIA", font, 1.04, m),
    ]
    for side, s in ((1, "L"), (-1, "R")):
        base, button = geo.ear(side, m)
        arm, leg = geo.arm(side, m), geo.leg(side, m)
        parts += [
            _part("ear-base", base, ("blue",), f"ear.{s}"),
            _part("ear-button", button, ("blue",), f"ear.{s}"),
            _part("sleeve", arm["sleeve"], ("blue",), f"arm.{s}"),
            _part("forearm", arm["forearm"], ("white",), f"forearm.{s}"),
            _part("hand", arm["hand"], ("blue",), f"hand.{s}"),
            _part("dome", leg["dome"], ("white",), f"foot.{s}"),
            _part("boot", leg["boot"], ("blue",), f"foot.{s}"),
            _part("sole", leg["sole"], ("blue",), f"foot.{s}"),
            _part("hip", leg["hip"], ("blue",), f"hip.{s}"),
        ]
    return parts
