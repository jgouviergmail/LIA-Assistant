"""Writes a file of props as the application reads it (`model/geometry-file.ts`).

The four letters LIA3, the length of a JSON header, the header, the vertices, then the
triangles (16-bit indices). A vertex is sixteen bytes: a position (three signed 16-bit
numbers), a bone (always the first), a material, a normal (three signed bytes), the share of
the sky the point sees, then two coordinates of 16 bits whose meaning belongs to the material.
"""

from __future__ import annotations

import json
import struct
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from .shapes import Piece, piece

Array = np.ndarray
SCALE, UV_SCALE = 2.6, 128.0
# What makes its own light, or is one, sees no shade.
UNSHADED = ("gust", "soft", "trace")


def _rays(count: int) -> Array:
    rng = np.random.default_rng(7)
    u, v = rng.random(count), rng.random(count)
    return np.stack([np.sqrt(u) * np.cos(2 * np.pi * v), np.sqrt(u) * np.sin(2 * np.pi * v), np.sqrt(1 - u)], 1)


def sky_seen(trees: Sequence[BVHTree], reach: float, rays: Array) -> Callable[[Array, Array], float]:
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


def _triangles(source: Piece) -> Array:
    return np.array([(f[0], f[i], f[i + 1]) for f in source.faces for i in range(1, len(f) - 1)])


def _normals(source: Piece, tris: Array) -> Array:
    a, b, c = (source.verts[tris[:, k]] for k in range(3))
    cross = np.cross(b - a, c - a)
    # points shared by two rows (a closed ring) shade as one
    _, same = np.unique(np.round(source.verts, 6), axis=0, return_inverse=True)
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
    thin = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    thin.calc_loop_triangles()
    points = np.array([v.co[:] for v in thin.vertices])
    tris = [tuple(t.vertices) for t in thin.loop_triangles]
    bpy.data.objects.remove(obj)
    return replace(piece(source.material, points, tris), slope=source.slope)


def _facets(source: Piece) -> tuple[Piece, Array, Array]:
    """Give every face its own corners, so that it stays flat."""
    corners: list[int] = []
    normals: list[Array] = []
    index: list[tuple[int, int, int]] = []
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
    return Piece(source.material, source.verts[corners], [], source.uv[corners], False), np.array(index), np.array(normals)


def write(
    shapes: Mapping[str, Sequence[Piece]],
    path: Path,
    beside: Mapping[str, tuple[BVHTree, Array]] | None = None,
    places: Mapping[str, Array] | None = None,
) -> None:
    """Every prop, its light included; `parts` says which triangles are whose. `beside` names
    those that are cut to a body: the body they stand on, and where. `places` are points the
    application reads."""
    materials: list[str] = []
    rows: list[Array] = []
    indices: list[Array] = []
    parts: dict[str, list[int]] = {}
    count, drawn = 0, 0
    record = np.dtype([("at", "<i2", 3), ("bone", "u1"), ("material", "u1"), ("normal", "i1", 3), ("sky", "u1"), ("uv", "<u2", 2)])
    for name, full in shapes.items():
        pieces = [_thinned(p) for p in full if p.faces]
        body, away = (beside or {}).get(name, (None, np.zeros(3)))
        verts = np.concatenate([p.verts + away for p in pieces])
        starts = np.cumsum([0, *(len(p.verts) for p in pieces)])
        faces = [tuple(int(i + base) for i in f) for p, base in zip(pieces, starts, strict=False) for f in p.faces]
        own = BVHTree.FromPolygons(verts.tolist(), faces)
        size = float(np.ptp(verts, axis=0).max())
        sky = sky_seen([own] if body is None else [own, body], min(size, 1.2), _rays(72))
        first = drawn
        for source in pieces:
            if source.smooth:
                tris = _triangles(source)
                normals = source.slope(source.verts) if source.slope else _normals(source, tris)
            else:
                source, tris, normals = _facets(source)
            if source.material not in materials:
                materials.append(source.material)
            used, tris = np.unique(tris, return_inverse=True)
            out = np.zeros(len(used), record)
            out["at"] = np.round(source.verts[used] / SCALE * 32767)
            out["material"] = materials.index(source.material)
            out["normal"] = np.round(normals[used] * 127)
            lit = np.ones(len(used)) if source.material in UNSHADED else [sky(source.verts[i] + away, normals[i]) for i in used]
            out["sky"] = np.round(np.clip(lit, 0, 1) * 255)
            out["uv"] = np.round(np.clip(source.uv[used] / UV_SCALE, 0, 1) * 65535)
            rows.append(out)
            indices.append(tris.ravel() + count)
            count += len(used)
            drawn += tris.size
        parts[name] = [first, drawn - first]
        print(f"PROP {name:17s} {(drawn - first) // 3:5d} triangles")
    if count > 65535:
        raise ValueError(f"{path.name}: {count} points do not fit 16-bit indices")
    header = {
        "kind": "props",
        "version": 1,
        "scale": SCALE,
        "uvScale": UV_SCALE,
        "materials": materials,
        "parts": parts,
        "places": {name: [round(float(v), 4) for v in at] for name, at in (places or {}).items()},
        "vertices": count,
        "indices": drawn,
    }
    text = json.dumps(header, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"LIA3" + struct.pack("<I", len(text)) + text + np.concatenate(rows).tobytes() + np.concatenate(indices).astype("<u2").tobytes())
    print(f"FILE {path.name}: {drawn // 3} triangles, {count} points, {path.stat().st_size} bytes")
