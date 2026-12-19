/** The very files the application serves, read from disk: the oracle of the model's suites. */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { modelAssets, type ModelCharacter } from '../catalogue';
import {
  BODY_STRIDE,
  PROP_STRIDE,
  readBody,
  readProps,
  type BodyHeader,
  type Geometry,
  type PropsHeader,
} from '../geometry-file';

export function publishedBytes(url: string): ArrayBuffer {
  // Copied: a Buffer may be a window on a larger, shared allocation.
  return new Uint8Array(readFileSync(join(process.cwd(), 'public', url))).buffer;
}
export const publishedBody = (character: ModelCharacter = 'bip3d') =>
  readBody(publishedBytes(modelAssets(character).body));
export const publishedProps = (character: ModelCharacter = 'bip3d') =>
  readProps(publishedBytes(modelAssets(character).props));

export interface Vertex {
  readonly at: readonly [number, number, number];
  readonly bone: number;
  readonly material: number;
  readonly normal: readonly [number, number, number];
  readonly sky: number;
}

/** Vertices as the shaders read them. */
export function verticesOf(geometry: Geometry<BodyHeader> | Geometry<PropsHeader>): Vertex[] {
  const stride = geometry.header.kind === 'body' ? BODY_STRIDE : PROP_STRIDE;
  const { buffer, byteOffset } = geometry.vertices;
  const view = new DataView(buffer, byteOffset, geometry.header.vertices * stride);
  const unit = (offset: number) => (view.getInt16(offset, true) / 32767) * geometry.header.scale;
  return Array.from({ length: geometry.header.vertices }, (_, i) => {
    const from = i * stride;
    return {
      at: [unit(from), unit(from + 2), unit(from + 4)],
      bone: view.getUint8(from + 6),
      material: view.getUint8(from + 7),
      normal: [
        view.getInt8(from + 8) / 127,
        view.getInt8(from + 9) / 127,
        view.getInt8(from + 10) / 127,
      ],
      sky: view.getUint8(from + 11) / 255,
    };
  });
}

export function trianglesOf(geometry: Geometry<BodyHeader> | Geometry<PropsHeader>): number[] {
  const { buffer, byteOffset, byteLength } = geometry.triangles;
  const view = new DataView(buffer, byteOffset, byteLength);
  return Array.from({ length: geometry.header.indices }, (_, i) => view.getUint16(i * 2, true));
}
