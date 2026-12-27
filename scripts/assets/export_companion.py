#!/usr/bin/env python3
"""Build the real-time model of a companion and write the file the application loads.

blender --background --factory-startup --python scripts/assets/export_companion.py -- \
    --output <folder> boulon:male boulon:female

Each file holds its own description: the four letters LIA3, the length of a JSON header, the
header, the vertices, the triangles (16-bit indices), then the volumes the limbs go around.
A vertex is sixteen bytes: a position (three signed 16-bit numbers), a bone, a material, a
normal (three signed bytes), the share of the sky the point sees, two coordinates, a tint and
how worn it is. Blender is an authoring tool only: nothing here runs in the application.
"""

from __future__ import annotations

import argparse
import importlib
import json
import struct
import sys
import time
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from companions import garments, rig  # noqa: E402
from companions import parts as shop  # noqa: E402
from props import writer  # noqa: E402

Array = np.ndarray
# Materials that make or drink their own light: the sky changes nothing to them.
UNLIT = ("screen", "neon")
VOLUME_STEP, VOLUME_MARGIN, VOLUME_UNIT = 0.085, 0.36, 200


def volume(field: rig.Field, low: Array, high: Array) -> tuple[dict[str, object], bytes]:
    """The distance to a body on a coarse grid, in two-hundredths of a unit (one signed byte)."""
    dims = np.ceil((high - low) / VOLUME_STEP).astype(int) + 1
    axes = [low[k] + np.arange(dims[k]) * VOLUME_STEP for k in range(3)]
    z, y, x = np.meshgrid(axes[2], axes[1], axes[0], indexing="ij")
    d = field(np.stack([x.ravel(), y.ravel(), z.ravel()], 1))
    data = np.clip(np.round(d * VOLUME_UNIT), -127, 127).astype("i1").tobytes()
    return {"low": [round(float(v), 4) for v in low], "dims": [int(v) for v in dims]}, data


def girth(companion: rig.Companion, bone: str, head: Array, tail: Array) -> float:
    """How far a limb reaches from its own axis."""
    own = [p.verts for p in companion.parts if p.bone == bone]
    if not own:
        return 0.0
    v = np.concatenate(own) - head
    d = (tail - head) / np.linalg.norm(tail - head)
    return float(np.quantile(np.linalg.norm(v - np.outer(v @ d, d), axis=1), 0.9))


def sole(companion: rig.Companion) -> list[float] | None:
    """What a foot stands on, around the middle of its sole: half its width, front and back."""
    middle = companion.joints.foot
    if middle is None:
        return None
    points = np.concatenate([p.verts for p in companion.parts if p.bone == "foot.L"])
    flat = points[points[:, 2] < points[:, 2].min() + 0.035]
    reach = [np.abs(flat[:, 0] - middle[0]).max(), middle[1] - flat[:, 1].min(), flat[:, 1].max() - middle[1]]
    return [round(float(v), 4) for v in reach]


def write(companion: rig.Companion, path: Path) -> None:
    """Light every part, then write the whole body."""
    started = time.time()
    companion.parts = [shop.tidy(part) for part in companion.parts]
    skeleton = rig.bones(companion.joints)
    names = [b.name for b in skeleton]
    tree = shop.tree_of(companion.parts)
    light = shop.sky([tree], 1.5, shop.rays(128))
    materials: list[str] = []
    for part in companion.parts:
        if part.material not in materials:
            materials.append(part.material)
    reach = max(float(np.abs(p.verts).max()) for p in companion.parts)
    scale = round(reach * 1.002, 4)
    vertices: list[Array] = []
    indices: list[Array] = []
    count = 0
    row = np.dtype([("at", "<i2", 3), ("bone", "u1"), ("material", "u1"), ("normal", "i1", 3), ("sky", "u1"), ("more", "u1", 4)])
    for part in companion.parts:
        lit = np.ones(len(part.verts)) if part.material in UNLIT else shop.lit(part, light)
        if companion.relight is not None:
            lit = companion.relight(part, lit)
        out = np.zeros(len(part.verts), row)
        out["at"] = np.round(part.verts / scale * 32767)
        out["bone"], out["material"] = names.index(part.bone), materials.index(part.material)
        out["normal"] = np.round(part.normals * 127)
        out["sky"] = np.round(np.clip(lit, 0, 1) * 255)
        out["more"] = np.round(np.column_stack([part.coords, part.tint, part.worn]) * 255)
        vertices.append(out)
        indices.append(part.tris + count)
        count += len(part.verts)
    if count > 65535:
        raise ValueError(f"{path.name}: {count} points do not fit 16-bit indices")
    body = np.concatenate(vertices).tobytes()
    triangles = np.concatenate(indices).astype("<u2")
    volumes: dict[str, object] = {}
    grids = b""
    for name, field in companion.solids.items():
        own = [p.verts for p in companion.parts if p.bone == name or (name == "head" and p.bone in ("extra", "bow"))]
        points = np.concatenate(own)
        about, data = volume(field, points.min(axis=0) - VOLUME_MARGIN, points.max(axis=0) + VOLUME_MARGIN)
        volumes[name] = {**about, "first": len(grids)}
        grids += data
    joints = {k: [round(float(c), 4) for c in v] for k, v in vars(companion.joints).items() if v is not None and k not in ("extra", "bow", "ring")}
    limb = {b.name[:-2]: round(girth(companion, b.name, b.head, b.tail), 4) for b in skeleton if b.name.endswith(".L") and not b.name.startswith(("foot", "hip"))}
    header = {
        "kind": "body",
        "version": 2,
        "scale": scale,
        "materials": materials,
        "bones": [
            {"name": b.name, "parent": names.index(b.parent) if b.parent else -1, "order": b.order, "rest": [round(float(x), 6) for x in b.rest.ravel()]}
            for b in skeleton
        ],
        "joints": joints,
        "girth": limb,
        "sole": sole(companion),
        "volumes": {"step": VOLUME_STEP, "unit": VOLUME_UNIT, "of": volumes},
        "vertices": count,
        "indices": int(triangles.size),
        "grids": len(grids),
    }
    text = json.dumps(header, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"LIA3" + struct.pack("<I", len(text)) + text + body + triangles.tobytes() + grids)
    print(f"FILE {path.parent.name}/{path.name}: {triangles.size // 3} triangles, {count} points, {path.stat().st_size} bytes, lit in {time.time() - started:.1f} s")


def main() -> None:
    """Build every companion asked for."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--garments", action="store_true", help="only what is cut to the body")
    parser.add_argument("who", nargs="+", help="name:variant")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for one in args.who:
        name, _, variant = one.partition(":")
        started = time.time()
        companion = importlib.import_module(f"companions.{name}").build(variant or "male")
        for part in companion.parts:
            print(f"PART {part.name:16s} {part.bone:10s} {part.material:9s} {part.size[0]:5d} points {part.size[1]:5d} triangles")
        print(f"BUILT {one} in {time.time() - started:.1f} s")
        label = f"{name}-{variant or 'male'}"
        if not args.garments:
            write(companion, args.output / f"{label}.bin")
        shapes, places = garments.cut(companion)
        worn_on = (shop.tree_of(companion.parts), np.zeros(3))
        beside = {name: worn_on for name in shapes}
        writer.write(shapes, args.output / f"{label}-garments.bin", beside, places)


main()
