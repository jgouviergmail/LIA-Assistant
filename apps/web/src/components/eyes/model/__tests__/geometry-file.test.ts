/** The published shapes of the 3D companions, and the door that reads them. */
import { createHash } from 'node:crypto';
import { readFileSync, readdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { gzipSync } from 'node:zlib';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { webpEnvelope } from '@/components/spirit/__tests__/webp-envelope';
import { castOf } from '../cast';
import { modelAssets } from '../catalogue';
import { loadBody, readBody, readProps } from '../geometry-file';
import { PROP_PAINTS } from '../prop-paints';
import { PROP_NAMES, THEATRE_PROP_NAMES } from '../scene/draws';
import {
  BIP,
  EVERY_BODY,
  EVERYONE,
  nameOf,
  publishedBody,
  publishedBytes,
  publishedGarments,
  publishedProps,
  trianglesOf,
  verticesOf,
} from './published';

interface ModelManifest {
  character: string;
  version: number;
  total_bytes: number;
  assets: Record<string, { bytes: number; sha256: string }>;
}
const onDisk = (url: string) => join(process.cwd(), 'public', url);
const FOLDERS = [
  ...new Set(
    EVERYONE.flatMap(({ character, variant }) =>
      Object.values(modelAssets(character, variant)).map(dirname)
    )
  ),
];
const SHAPES = [
  ...EVERY_BODY.flatMap(wearer => [
    [nameOf(wearer), publishedBody(wearer)] as const,
    [`what is cut to ${nameOf(wearer)}`, publishedGarments(wearer)] as const,
  ]),
  ['the weather', publishedProps('weather')] as const,
  ['the theatre', publishedProps('theatre')] as const,
];

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('the published folders', () => {
  it('are ten: one for each body, and one for what they share', () => {
    expect(FOLDERS).toHaveLength(10);
  });

  it.each(FOLDERS)(
    '%s holds what its manifest says, and nothing the page never asks for',
    folder => {
      const files = readdirSync(onDisk(folder)).sort();
      const manifest: ModelManifest = JSON.parse(
        readFileSync(join(onDisk(folder), 'manifest.json'), 'utf8')
      );
      expect(folder).toBe(`/avatars/${manifest.character}/v${manifest.version}`);
      expect(files).toEqual([...Object.keys(manifest.assets), 'manifest.json'].sort());
      let total = 0;
      for (const [file, said] of Object.entries(manifest.assets)) {
        const bytes = readFileSync(join(onDisk(folder), file));
        total += bytes.length;
        expect(said, file).toEqual({
          bytes: bytes.length,
          sha256: createHash('sha256').update(bytes).digest('hex'),
        });
      }
      expect(manifest.total_bytes).toBe(total);
      const asked = new Set(
        EVERYONE.flatMap(({ character, variant }) => Object.values(modelAssets(character, variant)))
      );
      for (const file of Object.keys(manifest.assets)) expect(asked).toContain(`${folder}/${file}`);
    }
  );

  it('stay light on the wire: a body for every visit, the rest when a picture needs it', () => {
    const weight = (url: string) => gzipSync(new Uint8Array(publishedBytes(url))).length / 1024;
    for (const { character, variant } of EVERY_BODY) {
      const { body, garments } = modelAssets(character, variant);
      // Oscar is dressed and combed strand by strand: nobody else weighs as much.
      expect(weight(body), body).toBeLessThanOrEqual(character === 'oscar3d' ? 470 : 280);
      expect(weight(garments), garments).toBeLessThanOrEqual(75);
    }
    const { weather, theatre } = modelAssets(BIP.character, BIP.variant);
    expect(weight(weather)).toBeLessThanOrEqual(150);
    expect(weight(theatre)).toBeLessThanOrEqual(200);
  });

  it.each(EVERYONE.map(one => [nameOf(one), one] as const))(
    '%s has its still picture, on nothing',
    (_name, { character, variant }) => {
      const still = readFileSync(onDisk(modelAssets(character, variant).still));
      expect(still.length).toBeLessThanOrEqual(32 * 1024);
      const envelope = webpEnvelope(still);
      expect(envelope).toMatchObject({ alpha: true, animation: false, frames: 0 });
      expect(envelope.width).toBe(envelope.height);
    }
  );
});

describe('the published shapes', () => {
  it.each(SHAPES)(
    '%s: every vertex has a known bone, a material, a unit normal and a use',
    (_name, geometry) => {
      const { header } = geometry;
      const vertices = verticesOf(geometry);
      const used = new Set(trianglesOf(geometry));
      expect(Math.max(...used)).toBe(header.vertices - 1);
      expect(used.size).toBe(header.vertices);
      const bones = header.kind === 'body' ? header.bones.length : 1;
      const odd = vertices.filter(
        v =>
          v.bone >= bones ||
          v.material >= header.materials.length ||
          Math.abs(Math.hypot(...v.normal) - 1) > 0.03
      );
      expect(odd).toEqual([]);
    }
  );

  it.each(EVERY_BODY.map(one => [nameOf(one), one] as const))(
    '%s names bones the parent of which comes first, and is painted whole',
    (_name, wearer) => {
      const { header } = publishedBody(wearer);
      header.bones.forEach((bone, i) => expect(bone.parent).toBeLessThan(i));
      const names = header.bones.map(bone => bone.name);
      for (const bone of ['root', 'body', 'head']) expect(names).toContain(bone);
      // a hand, a foot, on both sides or on none
      for (const limb of ['arm', 'hand', 'foot', 'hip'])
        expect(names.includes(`${limb}.L`)).toBe(names.includes(`${limb}.R`));
      const { palette } = castOf(wearer).look;
      for (const material of header.materials) expect(palette).toHaveProperty(material);
      expect(Object.keys(header.volumes.of)).toContain('head');
    }
  );

  it('hold everything that may be put around a companion, each thing once', () => {
    const files = [publishedGarments(), publishedProps('weather'), publishedProps('theatre')];
    const parts = files.flatMap(({ header }) => Object.keys(header.parts));
    expect(parts.slice().sort()).toEqual([...PROP_NAMES, ...THEATRE_PROP_NAMES].sort());
    for (const { header } of files) {
      let next = 0;
      for (const [first, count] of Object.values(header.parts)) {
        expect(first).toBe(next);
        expect(count).toBeGreaterThan(0);
        next += count;
      }
      expect(next).toBe(header.indices);
    }
    const painted = new Set(files.flatMap(({ header }) => header.materials));
    expect(Object.keys(PROP_PAINTS).sort()).toEqual([...painted].sort());
  });

  it.each(EVERY_BODY.map(one => [nameOf(one), one] as const))(
    '%s has a scarf and a crown of its own, and the places they are tied at',
    (_name, wearer) => {
      const { header } = publishedGarments(wearer);
      expect(Object.keys(header.parts).sort()).toEqual(['crown', 'scarf']);
      expect(Object.keys(header.places).sort()).toEqual(['band', 'ends', 'knot']);
      const { knot, ends, band } = header.places;
      // tied before it, on the viewer's right, under the frost
      expect(knot[0]).toBeGreaterThan(0);
      expect(knot[1]).toBeLessThan(0);
      expect(band[2]).toBeGreaterThan(knot[2]);
      expect(ends[0]).toBeGreaterThanOrEqual(0);
      expect(ends[1]).toBeGreaterThan(0.5);
    }
  );
});

describe('reading a geometry file', () => {
  const { body: bodyUrl, weather } = modelAssets(BIP.character, BIP.variant);
  const body = publishedBytes(bodyUrl);
  const props = publishedBytes(weather);

  it('refuses what is not one, what is another kind, and what came back cut', () => {
    expect(() => readBody(new TextEncoder().encode('<!doctype html><title>').buffer)).toThrow(
      'not a LIA geometry file'
    );
    expect(() => readBody(props)).toThrow('expected body geometry');
    expect(() => readProps(body)).toThrow('expected props geometry');
    expect(() => readBody(body.slice(0, -2))).toThrow('truncated');
  });

  it('asks the server once for any number of companions', async () => {
    const answer = vi.fn(async () => new Response(body.slice(0)));
    vi.stubGlobal('fetch', answer);
    const [first, second] = await Promise.all([loadBody('/once.bin'), loadBody('/once.bin')]);
    expect(second).toBe(first);
    expect(answer).toHaveBeenCalledTimes(1);
  });

  it('forgets a failure, so that the next companion asks again', async () => {
    const answer = vi
      .fn<() => Promise<Response>>()
      .mockResolvedValueOnce(new Response(null, { status: 503 }))
      .mockResolvedValueOnce(new Response(body.slice(0)));
    vi.stubGlobal('fetch', answer);
    await expect(loadBody('/again.bin')).rejects.toThrow('503');
    expect((await loadBody('/again.bin')).header.kind).toBe('body');
    expect(answer).toHaveBeenCalledTimes(2);
  });
});
