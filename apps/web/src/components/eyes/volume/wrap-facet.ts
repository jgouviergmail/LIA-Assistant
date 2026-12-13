/**
 * A worn ring of prepared facets, shared verbatim by the native WebGL garment and
 * its CSS fallback: the scarf around a neck, the frost crown around a head.
 *
 * A ring is a superellipse: it follows a boxy shell or a round body with no
 * front-only end. Its front (angle 0) drops below its sides by `frontDrop`, so a
 * ring seen from a little above reads as a ring and not as a line.
 */
export interface WrapPoint {
  x: number;
  y: number;
  z: number;
}

/** A closed ring in the native em frame (x right, y down, z towards the viewer). */
export interface RingShape {
  /** The ring's middle, from the frame's centre: a silhouette drawn a little off
   * the frame's middle is worn centred on itself (the head still turns about the
   * frame's centre, the ring with it). */
  centerX: number;
  /** Where the ring meets the body's sides, from the frame's centre. */
  centerY: number;
  radiusX: number;
  radiusZ: number;
  /** 2 is an ellipse; more follows a boxier section. */
  power: number;
  /** How far the front of the ring hangs below its sides (the back rises as much). */
  frontDrop: number;
}

/** A planar patch of a source texture: its top-left corner, its horizontal edge,
 * its height, and the texture rectangle it shows (left > right: mirrored). */
export interface WrapFacet {
  origin: WrapPoint;
  horizontal: WrapPoint;
  height: number;
  uv: { left: number; top: number; right: number; bottom: number };
}

/** The ring's point at `angle`: 0 at the front, a quarter turn on the viewer's right. */
export function ringPoint(shape: RingShape, angle: number): WrapPoint {
  const sine = Math.sin(angle),
    cosine = Math.cos(angle);
  const signedPower = (value: number) => Math.sign(value) * Math.abs(value) ** (2 / shape.power);
  return {
    x: shape.centerX + shape.radiusX * signedPower(sine),
    y: shape.centerY + shape.frontDrop * cosine,
    z: shape.radiusZ * signedPower(cosine),
  };
}

/** Static patch dimensions and basis; CSS composes any pose on the same box. */
export function wrapFacetStyle(facet: WrapFacet) {
  const { origin: p, horizontal: h, uv } = facet;
  const width = Math.hypot(h.x, h.y, h.z);
  const length = Math.hypot(h.x, h.z);
  const position = (start: number, end: number) =>
    start === 0 ? 0 : (start / (1 - end + start)) * 100;
  const left = Math.min(uv.left, uv.right),
    right = Math.max(uv.left, uv.right);
  return {
    '--wrap-facet-width': `${width}em`,
    '--wrap-facet-height': `${facet.height}em`,
    '--wrap-facet-transform': `translate3d(${p.x}em, ${p.y}em, ${p.z}em) matrix3d(${h.x / width},${h.y / width},${h.z / width},0,0,1,0,0,${-h.z / length},0,${h.x / length},0,0,0,0,1)`,
    backgroundSize: `${100 / (right - left)}% ${100 / (uv.bottom - uv.top)}%`,
    backgroundPosition: `${position(left, right)}% ${position(uv.top, uv.bottom)}%`,
    '--wrap-u-direction': uv.left < uv.right ? 1 : -1,
  };
}

/** The same facets as one native mesh (`VolumeMesh`): four corners each, outward normals. */
export function wrapFacetMesh(facets: readonly WrapFacet[]): {
  vertices: Float32Array;
  indices: Uint16Array;
} {
  const vertices: number[] = [],
    indices: number[] = [];
  for (const { origin: p, horizontal: h, height, uv } of facets) {
    const a = vertices.length / 8;
    const length = Math.hypot(h.x, h.z);
    for (const [s, t] of [
      [0, 0],
      [1, 0],
      [1, 1],
      [0, 1],
    ]) {
      vertices.push(
        p.x + h.x * s,
        p.y + h.y * s + height * t,
        p.z + h.z * s,
        -h.z / length,
        0,
        h.x / length,
        uv.left + (uv.right - uv.left) * s,
        uv.top + (uv.bottom - uv.top) * t
      );
    }
    indices.push(a, a + 1, a + 2, a, a + 2, a + 3);
  }
  return { vertices: new Float32Array(vertices), indices: new Uint16Array(indices) };
}
