/**
 * One self-described geometry file, as `scripts/assets/export_bip3d.py` writes it: the
 * letters LIA3, the length of a JSON header, the header, the vertices, then the triangles.
 *
 * A vertex is a position (three signed 16-bit numbers), a bone, a material, a normal
 * (three signed bytes) and the share of the sky the point sees; a prop adds two
 * coordinates (16 bits each). Nothing is decoded here: the graphics card reads the bytes.
 */

import { readPublicAssetResponse } from '@/lib/api-client';

const MAGIC = 'LIA3';
const PREAMBLE_BYTES = 8;
const INDEX_BYTES = 2;
export const BODY_STRIDE = 12;
export const PROP_STRIDE = 16;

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

export interface BodyHeader extends GeometryHeader {
  readonly kind: 'body';
  readonly bones: readonly BoneRecord[];
  /** The point of the body each hip sleeve stretches to. */
  readonly hipAnchors: Readonly<Record<'L' | 'R', readonly number[]>>;
}

export interface PropsHeader extends GeometryHeader {
  readonly kind: 'props';
  readonly uvScale: number;
  /** Which triangles are whose: the first index and how many. */
  readonly parts: Readonly<Record<string, readonly [first: number, count: number]>>;
}

export interface Geometry<Header> {
  readonly header: Header;
  readonly vertices: Uint8Array<ArrayBuffer>;
  readonly triangles: Uint8Array<ArrayBuffer>;
}

function readGeometry<Header extends BodyHeader | PropsHeader>(
  bytes: ArrayBuffer,
  kind: Header['kind'],
  stride: number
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
  const vertexBytes = header.vertices * stride;
  const triangleBytes = header.indices * INDEX_BYTES;
  if (bytes.byteLength !== start + vertexBytes + triangleBytes)
    throw new Error(`truncated ${kind} geometry`);
  return {
    header,
    vertices: new Uint8Array(bytes, start, vertexBytes),
    triangles: new Uint8Array(bytes, start + vertexBytes, triangleBytes),
  };
}

export const readBody = (bytes: ArrayBuffer) =>
  readGeometry<BodyHeader>(bytes, 'body', BODY_STRIDE);
export const readProps = (bytes: ArrayBuffer) =>
  readGeometry<PropsHeader>(bytes, 'props', PROP_STRIDE);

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
