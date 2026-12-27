/** The very files the application serves, read from disk: the oracle of the model's suites. */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { castOf, type Wearer } from '../cast';
import { MODEL_CHARACTERS, modelAssets, MODELS } from '../catalogue';
import {
  readBody,
  readProps,
  STRIDE,
  type BodyHeader,
  type Geometry,
  type PropsHeader,
} from '../geometry-file';
import { readBodyOf } from '../theatre/anatomy';

export function publishedBytes(url: string): ArrayBuffer {
  // Copied: a Buffer may be a window on a larger, shared allocation.
  return new Uint8Array(readFileSync(join(process.cwd(), 'public', url))).buffer;
}

export const BIP: Wearer = { character: 'bip3d', variant: 'male' };
/** Every companion, once for each body it really has. */
export const EVERYONE: readonly Wearer[] = MODEL_CHARACTERS.flatMap(character =>
  (MODELS[character].bodies === 'one' ? (['male'] as const) : (['female', 'male'] as const)).map(
    variant => ({ character, variant })
  )
);
/** Every published body, once: the six screens share theirs. */
export const EVERY_BODY = EVERYONE.filter(
  ({ character }) => MODELS[character].body !== 'monitor' || character === 'cozmo3d'
);
export const nameOf = ({ character, variant }: Wearer) => `${character} ${variant}`;

export const publishedBody = ({ character, variant }: Wearer = BIP) =>
  readBody(publishedBytes(modelAssets(character, variant).body));
export const publishedGarments = ({ character, variant }: Wearer = BIP) =>
  readProps(publishedBytes(modelAssets(character, variant).garments));
export const publishedProps = (name: 'weather' | 'theatre') =>
  readProps(publishedBytes(modelAssets(BIP.character, BIP.variant)[name]));

/** A body as the theatre reads it. */
export function bodyOf(wearer: Wearer) {
  const { name, look } = castOf(wearer);
  return readBodyOf(name, publishedBody(wearer), look.face);
}

export interface Vertex {
  readonly at: readonly [number, number, number];
  readonly bone: number;
  readonly material: number;
  readonly normal: readonly [number, number, number];
  readonly sky: number;
}

/** Vertices as the shaders read them. */
export function verticesOf(geometry: Geometry<BodyHeader> | Geometry<PropsHeader>): Vertex[] {
  const { buffer, byteOffset } = geometry.vertices;
  const view = new DataView(buffer, byteOffset, geometry.header.vertices * STRIDE);
  const unit = (offset: number) => (view.getInt16(offset, true) / 32767) * geometry.header.scale;
  return Array.from({ length: geometry.header.vertices }, (_, i) => {
    const from = i * STRIDE;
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
