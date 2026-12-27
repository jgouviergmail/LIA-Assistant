/**
 * One self-described geometry file, as `scripts/assets/export_companion.py` (a body and what
 * is cut to it) and `scripts/assets/export_props.py` write it: the letters LIA3, the length of a
 * JSON header, the header, the vertices, then the triangles. A body ends with the volumes its
 * limbs go around.
 *
 * A vertex is sixteen bytes: a position (three signed 16-bit numbers), a bone, a material, a
 * normal (three signed bytes), the share of the sky the point sees, then two coordinates, a
 * tint and how worn it is (a body, one byte each) or two coordinates of 16 bits (a prop).
 * Nothing is decoded here: the graphics card reads the bytes.
 */

import { readPublicAssetResponse } from '@/lib/api-client';

const MAGIC = 'LIA3';
const PREAMBLE_BYTES = 8;
const INDEX_BYTES = 2;
export const STRIDE = 16;

export interface BoneRecord {
  readonly name: string;
  /** Index of the bone that carries it, -1 for the first; parents always come first. */
  readonly parent: number;
  /** The order in which its three rotations apply. */
  readonly order: 'XYZ' | 'YXZ';
  /** Three rows of four numbers: the bone's axes, then its head, at rest. */
  readonly rest: readonly number[];
}

interface GeometryHeader {
  readonly scale: number;
  readonly materials: readonly string[];
  readonly vertices: number;
  readonly indices: number;
}

/** A point of the body at rest, on the viewer's right: X across, Y away, Z up. */
export type BodyPoint = readonly [number, number, number];
export type JointName = 'neck' | 'hip' | 'foot' | 'shoulder' | 'elbow' | 'wrist' | 'tip';

/** The distance to one part of the body, on a coarse grid of signed bytes. */
export interface VolumeRecord {
  readonly low: BodyPoint;
  readonly dims: readonly [number, number, number];
  /** Where its bytes start in the grids of the file. */
  readonly first: number;
}

export interface BodyHeader extends GeometryHeader {
  readonly kind: 'body';
  readonly version: 2;
  readonly bones: readonly BoneRecord[];
  /** The points two parts share: nothing ever moves them apart. */
  readonly joints: Readonly<Partial<Record<JointName, BodyPoint>>>;
  /** Half the thickness of the parts of an arm. */
  readonly girth: Readonly<Partial<Record<'arm' | 'forearm' | 'hand', number>>>;
  /** Around the middle of a sole: half its width, its front and its back; `null` without feet. */
  readonly sole: readonly [half: number, front: number, back: number] | null;
  readonly volumes: {
    readonly step: number;
    /** What one unit of the model counts for in a byte. */
    readonly unit: number;
    readonly of: Readonly<Record<string, VolumeRecord>>;
  };
  readonly grids: number;
}

export interface PropsHeader extends GeometryHeader {
  readonly kind: 'props';
  readonly uvScale: number;
  /** Which triangles are whose: the first index and how many. */
  readonly parts: Readonly<Record<string, readonly [first: number, count: number]>>;
  /** Points a garment is tied at, on the body it was cut to. */
  readonly places: Readonly<Record<string, BodyPoint>>;
}

export interface Geometry<Header> {
  readonly header: Header;
  readonly vertices: Uint8Array<ArrayBuffer>;
  readonly triangles: Uint8Array<ArrayBuffer>;
  /** The volumes of a body (`BodyHeader.volumes`); nothing for the props. */
  readonly grids: Int8Array<ArrayBuffer>;
}

function readGeometry<Header extends BodyHeader | PropsHeader>(
  bytes: ArrayBuffer,
  kind: Header['kind']
): Geometry<Header> {
  const view = new DataView(bytes);
  const letters = new TextDecoder().decode(bytes.slice(0, MAGIC.length));
  if (letters !== MAGIC) throw new Error('not a LIA geometry file');
  const headerBytes = view.getUint32(MAGIC.length, true);
  const header: Header = JSON.parse(
    new TextDecoder().decode(new Uint8Array(bytes, PREAMBLE_BYTES, headerBytes))
  );
  if (header.kind !== kind) throw new Error(`expected ${kind} geometry, read ${header.kind}`);
  const start = PREAMBLE_BYTES + headerBytes;
  const vertexBytes = header.vertices * STRIDE;
  const triangleBytes = header.indices * INDEX_BYTES;
  const gridBytes = header.kind === 'body' ? header.grids : 0;
  if (bytes.byteLength !== start + vertexBytes + triangleBytes + gridBytes)
    throw new Error(`truncated ${kind} geometry`);
  return {
    header,
    vertices: new Uint8Array(bytes, start, vertexBytes),
    triangles: new Uint8Array(bytes, start + vertexBytes, triangleBytes),
    grids: new Int8Array(bytes, start + vertexBytes + triangleBytes, gridBytes),
  };
}

export const readBody = (bytes: ArrayBuffer) => readGeometry<BodyHeader>(bytes, 'body');
export const readProps = (bytes: ArrayBuffer) => readGeometry<PropsHeader>(bytes, 'props');

/** A file that takes longer than this is given up, to be asked for again later. */
const PATIENCE_MS = 30_000;

/** A page reads each file once, whatever the number of companions it shows. A failed
 * read is forgotten: the next companion that mounts asks again. */
function sharedReader<T>(read: (bytes: ArrayBuffer) => T) {
  const known = new Map<string, Promise<T>>();
  return (url: string): Promise<T> => {
    const held = known.get(url);
    if (held) return held;
    const loading = readPublicAssetResponse(url, AbortSignal.timeout(PATIENCE_MS))
      .then(response => response.arrayBuffer())
      .then(read);
    known.set(url, loading);
    loading.catch(() => known.delete(url));
    return loading;
  };
}

export const loadBody = sharedReader(readBody);
export const loadProps = sharedReader(readProps);
