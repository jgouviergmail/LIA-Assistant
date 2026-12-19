/** Affine transforms as three rows of four numbers: the layout the shaders read. */

export type Matrix = Float32Array<ArrayBuffer>;

/** Location, three rotations in radians, then scale: what animates a bone or a prop. */
export type Pose = Float32Array<ArrayBuffer>;
export const POSE_AT_REST = [0, 0, 0, 0, 0, 0, 1, 1, 1] as const;

export const identity = (): Matrix => new Float32Array([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]);
export const poseAtRest = (): Pose => new Float32Array(POSE_AT_REST);

/** `out = a · b`; `out` may be neither of them. */
export function multiply(out: Matrix, a: Readonly<Matrix>, b: Readonly<Matrix>): Matrix {
  for (let row = 0; row < 12; row += 4) {
    const x = a[row],
      y = a[row + 1],
      z = a[row + 2];
    for (let column = 0; column < 4; column += 1)
      out[row + column] = x * b[column] + y * b[4 + column] + z * b[8 + column];
    out[row + 3] += a[row + 3];
  }
  return out;
}

/** The inverse of a turn and a move: the axes are transposed, the offset turned back. */
export function invertRigid(m: ArrayLike<number>): Matrix {
  const out = identity();
  for (let row = 0; row < 3; row += 1) {
    for (let column = 0; column < 3; column += 1) out[row * 4 + column] = m[column * 4 + row];
    out[row * 4 + 3] = -(m[row] * m[3] + m[4 + row] * m[7] + m[8 + row] * m[11]);
  }
  return out;
}

/** Write a pose as a matrix. `XYZ` turns around X first, `YXZ` around Y first. */
export function compose(out: Matrix, pose: Readonly<Pose>, order: 'XYZ' | 'YXZ'): Matrix {
  const sx = Math.sin(pose[3]),
    cx = Math.cos(pose[3]),
    sy = Math.sin(pose[4]),
    cy = Math.cos(pose[4]),
    sz = Math.sin(pose[5]),
    cz = Math.cos(pose[5]);
  if (order === 'XYZ') {
    out[0] = cz * cy;
    out[1] = cz * sy * sx - sz * cx;
    out[2] = cz * sy * cx + sz * sx;
    out[4] = sz * cy;
    out[5] = sz * sy * sx + cz * cx;
    out[6] = sz * sy * cx - cz * sx;
    out[8] = -sy;
    out[9] = cy * sx;
    out[10] = cy * cx;
  } else {
    out[0] = cz * cy - sz * sx * sy;
    out[1] = -sz * cx;
    out[2] = cz * sy + sz * sx * cy;
    out[4] = sz * cy + cz * sx * sy;
    out[5] = cz * cx;
    out[6] = sz * sy - cz * sx * cy;
    out[8] = -cx * sy;
    out[9] = sx;
    out[10] = cx * cy;
  }
  for (let row = 0; row < 3; row += 1) {
    for (let column = 0; column < 3; column += 1) out[row * 4 + column] *= pose[6 + column];
    out[row * 4 + 3] = pose[row];
  }
  return out;
}

/** One coordinate of a point carried by a matrix. */
export const carried = (m: Readonly<Matrix>, row: number, x: number, y: number, z: number) =>
  m[row * 4] * x + m[row * 4 + 1] * y + m[row * 4 + 2] * z + m[row * 4 + 3];
