/**
 * Where each body wears, weeps and sweats: the places the weather and the feelings need, found
 * on the model itself. They are told in the frame of the part that carries them, at rest.
 *
 * BIP's own were written by hand (2026-12-19); here they are measured for everyone, and for
 * him they fall where they were.
 */
import type { FaceSpec } from '../faces';
import { STRIDE } from '../geometry-file';
import { frontAt, skinAlong, type Body } from '../theatre/anatomy';
import { onSide } from '../theatre/puppet';
import type { Vector } from '../theatre/space';

/** What stands over its head in the rain: where it starts, where it opens, and its size. */
export interface Shelter {
  /** Out of its lid, or planted behind it. */
  readonly out: 'lid' | 'ground';
  readonly foot: Vector;
  readonly top: Vector;
  readonly size: number;
}

export interface Places {
  /** How much higher than BIP's its sky must hang, how much further aside its sun, and how much
   * nearer to the viewer what passes before it. */
  readonly rise: number;
  readonly wider: number;
  readonly nearer: number;
  readonly top: number;
  readonly half: number;
  /** Half the width of the top of its head: what a flake may land on. */
  readonly crown: number;
  /** A mark floats above it, over its frost, or beside its umbrella. */
  readonly marks: Readonly<Record<'above' | 'overFrost' | 'beside', Vector>>;
  readonly mouth: Vector;
  /** The root of the nose, between the eyes; the top of the head; the edge of a delight. */
  readonly nose: Vector;
  readonly lid: Vector;
  readonly delight: Vector;
  /** A bead of sweat at the temple, from its top (0) to its cheek (1), on one side. */
  temple(share: number, side: 1 | -1): Vector;
  /** A tear from the corner of an eye (0) to the chin (1). */
  cheek(share: number): Vector;
  readonly shelter: Shelter;
  /** Where the hand that holds a fan is, in its own frame; `null` when it has none. */
  readonly palm: Vector | null;
  /** Where a fan floats for who has no hand. */
  readonly aside: Vector;
}

/** The temples are looked at from this side, in degrees from the front. */
const TEMPLE = 57;
const STEPS = 8;
/** What lies on a skin stands this much out of it. */
const LIES = 0.012;

/** A way along a skin, measured once and then followed. */
function way(points: readonly Vector[]) {
  return (share: number): Vector => {
    const x = Math.min(Math.max(share, 0), 1) * (points.length - 1);
    const i = Math.min(Math.floor(x), points.length - 2),
      t = x - i;
    const [a, b] = [points[i], points[i + 1]];
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
  };
}

/** How far from the middle something must stand not to be under a mark. */
const UNDER_A_MARK = 0.26;
/** The highest point of everything that stands on its head: a bow, a leaf, a curl. */
function crestOf({ header, vertices }: Body['geometry']): number {
  const at = new Int16Array(vertices.buffer, vertices.byteOffset, vertices.byteLength / 2);
  const unit = header.scale / 32767,
    aside = UNDER_A_MARK / unit;
  let high = 0;
  for (let i = 0; i < at.length; i += STRIDE / 2)
    if (Math.abs(at[i]) < aside && at[i + 2] > high) high = at[i + 2];
  return high * unit;
}

const BIP = { top: 2.17, half: 1.091, front: 0.678, brim: 0.749, crown: 0.9 } as const;

export function placesOf(body: Body, face: FaceSpec): Places {
  const { anatomy, trunk, geometry } = body;
  const { marks, half, front, brim } = anatomy;
  const { top } = marks;
  const crest = (x: number, y: number) =>
    3.4 - (skinAlong(trunk, [x, y, 3.4], [0, 0, -1], 3.4) ?? 1);
  const onFront = (x: number, high: number): Vector => [
    x,
    -(frontAt(trunk, x, high) ?? front) - LIES,
    high,
  ];
  const along = (high: number): Vector => {
    const angle = (TEMPLE * Math.PI) / 180,
      out: Vector = [Math.sin(angle), -Math.cos(angle), 0];
    const far = 2.2;
    const met = skinAlong(trunk, [out[0] * far, out[1] * far, high], [-out[0], -out[1], 0], far);
    const r = far - (met ?? far * 0.6) + LIES;
    return [out[0] * r, out[1] * r, high];
  };
  const shares = Array.from({ length: STEPS + 1 }, (_, i) => i / STEPS);
  const from = Math.min(marks.brows + 0.25, top - 0.2),
    to = marks.mouth + 0.16;
  const temple = way(shares.map(t => along(from + (to - from) * t)));
  const corner = face.eyeX + face.eyeHalfWidth * 0.98;
  const cheek = way(
    shares.map(t =>
      onFront(-corner - 0.02 * t, marks.eyes - 0.09 + (marks.mouth - 0.16 - marks.eyes + 0.09) * t)
    )
  );
  const { tip } = geometry.header.joints;
  const highest = crestOf(geometry);
  return {
    rise: Math.max(top - BIP.top, -0.12),
    wider: Math.max(half - BIP.half, 0),
    nearer: front - BIP.front,
    top,
    half,
    crown: (brim / BIP.brim) * BIP.crown,
    marks: {
      above: [0, -0.18, highest + 0.1],
      overFrost: [0, -0.18, Math.max(top + 0.31, highest + 0.1)],
      beside: [half + 0.27, -0.35, marks.brows + 0.14],
    },
    mouth: onFront(0.02, marks.mouth),
    nose: onFront(0, marks.brows),
    lid: [0, -0.2, crest(0, -0.2)],
    delight: [half * 0.79, -front * 0.9, top - 0.12],
    temple: (share, side) => {
      const [x, y, z] = temple(share);
      return [side * x, y, z];
    },
    cheek,
    shelter: shelterOf(body, crest),
    palm: anatomy.arms && tip ? onSide(tip, 'l') : null,
    aside: [-half - 0.2, -0.4, marks.mouth * 0.75],
  };
}

/** A robot opens its lid; for the others it is planted behind, and leans over them. */
function shelterOf({ anatomy, trunk }: Body, crest: (x: number, y: number) => number): Shelter {
  const { marks, half } = anatomy;
  const size = Math.max(half / BIP.half, 0.86);
  if (anatomy.slot === 'lid') {
    const foot: Vector = [0, -0.06, crest(0, -0.06)];
    return { out: 'lid', foot, top: [0, -0.06, foot[2] + 0.55], size };
  }
  const behind = skinAlong(trunk, [0, 2, marks.belly], [0, -1, 0], 2);
  const back = 2 - (behind ?? 1.6);
  return {
    out: 'ground',
    foot: [0.04, Math.max(back, 0.3) + 0.14, 0],
    top: [0, 0.16, marks.top + 0.66],
    size,
  };
}
