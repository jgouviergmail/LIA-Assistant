#!/usr/bin/env python3
"""Build BIP's real-time model and its props, and write the files the application loads.

blender --background --factory-startup --python scripts/assets/export_bip3d.py -- \
    --output apps/web/public/avatars/bip3d/v1

Each file holds its own description: the four letters LIA3, the length of a JSON header, the
header, the vertices, then the triangles (16-bit indices). A vertex is a position (three signed
16-bit numbers), a bone, a material, a normal (three signed bytes) and the share of the sky the
point sees; a prop adds two coordinates (16 bits each). Blender is an authoring tool only:
nothing here runs in the application.
"""

from __future__ import annotations

import argparse
import json
import struct
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))

from bip3d import body, props, skeleton  # noqa: E402
from bip3d.shapes import Piece, piece  # noqa: E402

Array = np.ndarray
Sky = Callable[[Array, Array], float]
BODY_SCALE, PROP_SCALE, UV_SCALE = 2.4, 2.6, 128.0
PROP_MATERIALS = (
    "cloth",
    "cloth-light",
    "cloth-lining",
    "brass",
    "metal",
    "cloud",
    "bolt",
    "sun",
    "ray",
    "water",
    "snow",
    "gust",
    "leaf",
    "leaf-under",
    "leaf-rib",
    "frost",
    "ice",
    "wool",
    "wool-light",
    "paper",
    "paper-light",
    "wood",
    "spark",
    "mark",
    "soft",
)
FITTED = ("crown", "scarf", "scarf-knot", "umbrella-socket")
CARRIED = {"scarf-knot": props.KNOT, "umbrella-socket": np.array([0.0, -0.06, 2.168])}


def _rays(count: int) -> Array:
    rng = np.random.default_rng(7)
    u, v = rng.random(count), rng.random(count)
    return np.stack(
        [np.sqrt(u) * np.cos(2 * np.pi * v), np.sqrt(u) * np.sin(2 * np.pi * v), np.sqrt(1 - u)], 1
    )


def sky_seen(trees: list[BVHTree], reach: float, rays: Array) -> Sky:
    """Share of the sky a point sees past these meshes, the floor counting for half."""

    def seen(point: Array, normal: Array) -> float:
        p, n = Vector(point), Vector(normal)
        t = n.orthogonal().normalized()
        b = n.cross(t)
        total = 0.0
        for x, y, z in rays:
            d = t * x + b * y + n * z
            near = reach
            for tree in trees:
                _, _, _, distance = tree.ray_cast(p + n * reach * 0.004, d, reach)
                near = min(near, reach if distance is None else distance)
            total += (1.0 if d.z > -0.05 else 0.62) if near >= reach else 0.35 * near / reach
        return total / len(rays)

    return seen


def packed(
    position: Array,
    scale: float,
    bone: int,
    material: int,
    normal: Array,
    sky: float,
    uv: Array | None = None,
) -> bytes:
    """One vertex."""
    data = np.round(position / scale * 32767).astype("<i2").tobytes() + bytes([bone, material])
    data += np.round(normal * 127).astype("i1").tobytes() + bytes(
        [int(round(min(max(sky, 0.0), 1.0) * 255))]
    )
    if uv is not None:
        data += np.round(np.clip(uv / UV_SCALE, 0, 1) * 65535).astype("<u2").tobytes()
    return data


def write(path: Path, header: dict[str, object], vertices: list[bytes], indices: list[int]) -> None:
    """Write one self-described file, its vertices aligned on four bytes."""
    if len(vertices) > 65535:
        raise ValueError(f"{path.name}: {len(vertices)} vertices do not fit 16-bit indices")
    text = json.dumps(
        {**header, "vertices": len(vertices), "indices": len(indices)}, separators=(",", ":")
    ).encode()
    text += b" " * (-len(text) % 4)
    path.write_bytes(
        b"LIA3"
        + struct.pack("<I", len(text))
        + text
        + b"".join(vertices)
        + np.array(indices, "<u2").tobytes()
    )
    print(
        f"FILE {path.name}: {len(indices) // 3} triangles, {len(vertices)} vertices, {path.stat().st_size} bytes"
    )


# --------------------------------------------------------------------------- the body


def _arrays(mesh: bpy.types.Mesh) -> tuple[Array, list[tuple[int, ...]]]:
    mesh.calc_loop_triangles()
    points = np.empty(len(mesh.vertices) * 3)
    mesh.vertices.foreach_get("co", points)
    return points.reshape(-1, 3), [tuple(t.vertices) for t in mesh.loop_triangles]


def _smooth_normal(
    tree: BVHTree, points: Array, triangles: list[tuple[int, ...]], normals: Array, at: Array
) -> Array:
    """Normal of the full mesh nearest to a point of the light one: both shade alike."""
    hit, _, face, _ = tree.find_nearest(Vector(at))
    a, b, c = (points[k] for k in triangles[face])
    (s, t), *_ = np.linalg.lstsq(np.stack([b - a, c - a], 1), np.array(hit) - a, rcond=None)
    na, nb, nc = (normals[k] for k in triangles[face])
    n = na * (1 - s - t) + nb * s + nc * t
    return n / np.linalg.norm(n)


def export_body(parts: list[body.Part], bones: list[skeleton.Bone], path: Path) -> BVHTree:
    """Lighten every part, then write it with its shading of the full mesh."""
    full = {id(p): _arrays(p.obj.data) for p in parts}
    points: list[list[float]] = []
    triangles: list[tuple[int, ...]] = []
    for co, tris in full.values():
        base = len(points)
        points += co.tolist()
        triangles += [tuple(i + base for i in t) for t in tris]
    whole = BVHTree.FromPolygons(points, triangles)
    sky = sky_seen([whole], 1.6, _rays(160))
    names = [b.name for b in bones]
    vertices: list[bytes] = []
    indices: list[int] = []
    for part in parts:
        co, tris = full[id(part)]
        tree = BVHTree.FromPolygons(co.tolist(), tris)
        normals = np.array([v.normal[:] for v in part.obj.data.vertices])
        part.obj.modifiers.new("triangles", "TRIANGULATE").quad_method = "BEAUTY"
        light = part.obj.modifiers.new("light", "DECIMATE")
        light.ratio = min(1.0, part.budget / len(tris))
        light.use_symmetry, light.symmetry_axis = part.name in body.MIRRORED, "X"
        bpy.context.view_layer.update()
        mesh = part.obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
        mesh.calc_loop_triangles()
        known: dict[tuple[int, int], int] = {}
        for t in mesh.loop_triangles:
            material = body.MATERIALS.index(part.obj.data.materials[t.material_index].name)
            for vi in t.vertices:
                key = (vi, material)
                if key not in known:
                    at = np.array(mesh.vertices[vi].co)
                    normal = _smooth_normal(tree, co, tris, normals, at)
                    seen = 1.0 if body.MATERIALS[material] == "screen" else sky(at, normal)
                    known[key] = len(vertices)
                    vertices.append(
                        packed(at, BODY_SCALE, names.index(part.bone), material, normal, seen)
                    )
                indices.append(known[key])
    write(
        path,
        {
            "kind": "body",
            "scale": BODY_SCALE,
            "materials": body.MATERIALS,
            "bones": [
                {
                    "name": b.name,
                    "parent": names.index(b.parent) if b.parent else -1,
                    "order": b.order,
                    "rest": [round(float(x), 6) for x in b.rest.ravel()],
                }
                for b in bones
            ],
            "hipAnchors": {
                s: [round(float(x), 5) for x in skeleton.hip_anchor(side)]
                for side, s in ((1, "L"), (-1, "R"))
            },
        },
        vertices,
        indices,
    )
    return whole


# --------------------------------------------------------------------------- the props


def _triangles(source: Piece) -> Array:
    return np.array([(f[0], f[i], f[i + 1]) for f in source.faces for i in range(1, len(f) - 1)])


def _normals(source: Piece, tris: Array) -> Array:
    cross = np.cross(
        source.verts[tris[:, 1]] - source.verts[tris[:, 0]],
        source.verts[tris[:, 2]] - source.verts[tris[:, 0]],
    )
    total = np.zeros_like(source.verts)
    keys = np.round(source.verts, 6)  # points shared by two rows (a closed ring) shade as one
    _, same = np.unique(keys, axis=0, return_inverse=True)
    same = same.ravel()
    summed = np.zeros((same.max() + 1, 3))
    for k in range(3):
        np.add.at(summed, same[tris[:, k]], cross)
    total = summed[same]
    return total / np.maximum(np.linalg.norm(total, axis=1, keepdims=True), 1e-12)


def _thinned(source: Piece) -> Piece:
    """Spend the triangles where the shape turns; its normals stay those of the full shape."""
    if source.budget is None:
        return source
    mesh = bpy.data.meshes.new("full")
    mesh.from_pydata(source.verts.tolist(), [], source.faces)
    obj = bpy.data.objects.new("full", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.modifiers.new("light", "DECIMATE").ratio = min(1.0, source.budget / len(source.faces))
    bpy.context.view_layer.update()
    points, tris = _arrays(obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh())
    bpy.data.objects.remove(obj)
    return replace(piece(source.material, points, tris), slope=source.slope)


def _facets(source: Piece, tris: Array) -> tuple[Piece, Array, Array]:
    """Give every face its own corners, so that it stays flat."""
    corners, normals, index = [], [], []
    for f in source.faces:
        p = source.verts[list(f)]
        n = np.cross(p[1] - p[0], p[2] - p[0])
        length = np.linalg.norm(n)
        if length < 1e-12:
            continue
        base = len(corners)
        corners += list(f)
        normals += [n / length] * len(f)
        index += [(base, base + i, base + i + 1) for i in range(1, len(f) - 1)]
    flat = Piece(source.material, source.verts[corners], [], source.uv[corners], False)
    return flat, np.array(index), np.array(normals)


def export_props(shapes: dict[str, list[Piece]], companion: BVHTree, path: Path) -> None:
    """Write every prop; `parts` says which triangles are whose."""
    vertices: list[bytes] = []
    indices: list[int] = []
    parts: dict[str, list[int]] = {}
    for name, full in shapes.items():
        pieces = [_thinned(p) for p in full]
        first = len(indices)
        away = np.array(CARRIED.get(name, np.zeros(3)))
        corners: list[list[float]] = []
        faces: list[tuple[int, ...]] = []
        for p in pieces:
            base = len(corners)
            corners += (p.verts + away).tolist()
            faces += [tuple(i + base for i in f) for f in p.faces]
        own = BVHTree.FromPolygons(corners, faces)
        size = float(np.ptp(np.array(corners), axis=0).max())
        sky = sky_seen([own, companion] if name in FITTED else [own], min(size, 1.2), _rays(72))
        for source in pieces:
            if not source.faces:
                continue
            tris = _triangles(source)
            if source.smooth:
                normals = source.slope(source.verts) if source.slope else _normals(source, tris)
            else:
                source, tris, normals = _facets(source, tris)
            material = PROP_MATERIALS.index(source.material)
            known: dict[int, int] = {}
            for vi in tris.ravel().tolist():
                if vi not in known:
                    at = source.verts[vi]
                    seen = (
                        1.0 if source.material in ("gust", "soft") else sky(at + away, normals[vi])
                    )
                    known[vi] = len(vertices)
                    vertices.append(
                        packed(at, PROP_SCALE, 0, material, normals[vi], seen, source.uv[vi])
                    )
                indices.append(known[vi])
        parts[name] = [first, len(indices) - first]
        print(f"PROP {name:17s} {(len(indices) - first) // 3:5d} triangles")
    write(
        path,
        {
            "kind": "props",
            "scale": PROP_SCALE,
            "uvScale": UV_SCALE,
            "materials": PROP_MATERIALS,
            "parts": parts,
        },
        vertices,
        indices,
    )


def main() -> None:
    """Build both files."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--font",
        default="C:/Windows/Fonts/ARLRDBD.TTF",
        help="outlines of the three letters on the belly",
    )
    parser.add_argument("--only", choices=("body", "props"))
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    args.output.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    parts = body.build(args.font)
    if args.only == "props":
        arrays = [_arrays(p.obj.data) for p in parts]
        offsets = np.cumsum([0] + [len(co) for co, _ in arrays])
        companion = BVHTree.FromPolygons(
            np.concatenate([co for co, _ in arrays]).tolist(),
            [
                tuple(i + int(o) for i in t)
                for (_, tris), o in zip(arrays, offsets, strict=False)
                for t in tris
            ],
        )
    else:
        companion = export_body(parts, skeleton.bones(), args.output / "model.bin")
    if args.only == "body":
        return

    def probe(origin: Array, direction: Array) -> tuple[Array, Array]:
        hit, normal, _, _ = companion.ray_cast(Vector(origin), Vector(direction))
        if hit is None:
            raise ValueError(f"no head in front of {origin}")
        return np.array(hit), np.array(normal)

    export_props(props.build(probe), companion, args.output / "props.bin")


main()
