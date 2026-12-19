/**
 * The bones of a 3D companion: each is posed in its own frame, its parent carries it, and
 * every vertex of the model belongs to exactly one. The hip sleeves are the one exception:
 * they stretch from the leg that stands to the body that moves.
 */
import type { BodyHeader } from './geometry-file';
import {
  carried,
  compose,
  identity,
  invertRigid,
  multiply,
  POSE_AT_REST,
  poseAtRest,
  type Matrix,
  type Pose,
} from './matrix';

export interface Skeleton {
  /** The pose of one bone, to be written before `solve`. */
  bone(name: string): Pose;
  /** Every bone back to its rest pose. */
  relax(): void;
  /** Where each bone carries its vertices: three rows of four numbers a bone, in order. */
  solve(): Matrix;
  /** Where one bone carries a point of the model at rest (a live view of `solve`). */
  carrier(name: string): Readonly<Matrix>;
}

const SIDES = ['L', 'R'] as const;
type Vector = [number, number, number];

const length = (v: Readonly<Vector>) => Math.hypot(v[0], v[1], v[2]) || 1;
const scaled = (v: Readonly<Vector>, k: number): Vector => [v[0] * k, v[1] * k, v[2] * k];

/** A sleeve at `foot`, its far end drawn to where the body now is. */
function stretched(
  out: Matrix,
  rest: readonly number[],
  anchor: readonly number[],
  foot: Readonly<Matrix>,
  body: Readonly<Matrix>
): Matrix {
  const start: Vector = [0, 1, 2].map(row =>
    carried(foot, row, rest[3], rest[7], rest[11])
  ) as Vector;
  const end: Vector = [0, 1, 2].map(row =>
    carried(body, row, anchor[0], anchor[1], anchor[2])
  ) as Vector;
  const reach: Vector = [end[0] - start[0], end[1] - start[1], end[2] - start[2]];
  const span = length(reach);
  const along = scaled(reach, 1 / span);
  const restSpan = Math.hypot(anchor[0] - rest[3], anchor[1] - rest[7], anchor[2] - rest[11]);
  const turned = [0, 1, 2].map(
    row => foot[row * 4] * rest[0] + foot[row * 4 + 1] * rest[4] + foot[row * 4 + 2] * rest[8]
  );
  const lean = turned[0] * along[0] + turned[1] * along[1] + turned[2] * along[2];
  const across: Vector = [
    turned[0] - lean * along[0],
    turned[1] - lean * along[1],
    turned[2] - lean * along[2],
  ];
  const side = scaled(across, 1 / length(across));
  const front: Vector = [
    side[1] * along[2] - side[2] * along[1],
    side[2] * along[0] - side[0] * along[2],
    side[0] * along[1] - side[1] * along[0],
  ];
  for (let row = 0; row < 3; row += 1) {
    out[row * 4] = side[row];
    out[row * 4 + 1] = (along[row] * span) / restSpan;
    out[row * 4 + 2] = front[row];
    out[row * 4 + 3] = start[row];
  }
  return out;
}

export function createSkeleton(header: BodyHeader): Skeleton {
  const { bones, hipAnchors } = header;
  const index = new Map(bones.map((bone, at) => [bone.name, at]));
  const at = (name: string) => {
    const found = index.get(name);
    if (found === undefined) throw new Error(`no bone named ${name}`);
    return found;
  };
  const poses = bones.map(poseAtRest);
  const unrest = bones.map(bone => invertRigid(bone.rest));
  // A bone at rest, seen from the one that carries it.
  const offsets = bones.map((bone, i) =>
    bone.parent < 0
      ? new Float32Array(bone.rest)
      : multiply(identity(), unrest[bone.parent], new Float32Array(bones[i].rest))
  );
  const joints = bones.map(identity);
  const packed: Matrix = new Float32Array(bones.length * 12);
  const carriers = bones.map((_, i) => packed.subarray(i * 12, i * 12 + 12));
  const local = identity(),
    placed = identity();
  const sleeves = SIDES.map(side => ({
    at: at(`hip.${side}`),
    foot: at(`foot.${side}`),
    anchor: hipAnchors[side],
  }));
  const body = at('body');
  const isSleeve = new Set(sleeves.map(sleeve => sleeve.at));

  return {
    bone: name => poses[at(name)],
    relax() {
      for (const pose of poses) pose.set(POSE_AT_REST);
    },
    solve() {
      bones.forEach((bone, i) => {
        if (isSleeve.has(i)) return;
        multiply(placed, offsets[i], compose(local, poses[i], bone.order));
        if (bone.parent < 0) joints[i].set(placed);
        else multiply(joints[i], joints[bone.parent], placed);
        multiply(carriers[i], joints[i], unrest[i]);
      });
      for (const { at: i, foot, anchor } of sleeves)
        multiply(
          carriers[i],
          stretched(placed, bones[i].rest, anchor, carriers[foot], carriers[body]),
          unrest[i]
        );
      return packed;
    },
    carrier: name => carriers[at(name)],
  };
}
