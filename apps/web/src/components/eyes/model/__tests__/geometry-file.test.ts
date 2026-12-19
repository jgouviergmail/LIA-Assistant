/** The published shapes of the 3D companions, and the door that reads them. */
import { createHash } from 'node:crypto';
import { readFileSync, readdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { gzipSync } from 'node:zlib';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { webpEnvelope } from '@/components/spirit/__tests__/webp-envelope';
import { MODEL_CHARACTERS, modelAssets } from '../catalogue';
import { loadBody, readBody, readProps } from '../geometry-file';
import { PROP_PAINTS } from '../prop-paints';
import { PROP_NAMES } from '../scene/draws';
import { BODY_MATERIALS } from '../shaders/body';
import {
  publishedBody,
  publishedBytes,
  publishedProps,
  trianglesOf,
  verticesOf,
} from './published';

interface ModelManifest {
  character: string;
  total_bytes: number;
  assets: Record<string, { bytes: number; sha256: string }>;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe.each(MODEL_CHARACTERS)('the published shapes of %s', character => {
  const assets = modelAssets(character);

  it('ships the body, its props, one still picture and a manifest that matches them', () => {
    const directory = join(process.cwd(), 'public', dirname(assets.body));
    expect(readdirSync(directory).sort()).toEqual([
      'manifest.json',
      'model.bin',
      'props.bin',
      'still.webp',
    ]);
    const manifest: ModelManifest = JSON.parse(
      readFileSync(join(directory, 'manifest.json'), 'utf8')
    );
    expect(manifest.character).toBe(character);
    let total = 0;
    for (const file of ['model.bin', 'props.bin', 'still.webp']) {
      const bytes = readFileSync(join(directory, file));
      total += bytes.length;
      expect(manifest.assets[file]).toEqual({
        bytes: bytes.length,
        sha256: createHash('sha256').update(bytes).digest('hex'),
      });
    }
    expect(manifest.total_bytes).toBe(total);
  });

  it('stays light on the wire: a body for every visit, the props only with a weather or a sign', () => {
    const weight = (url: string) => gzipSync(new Uint8Array(publishedBytes(url))).length;
    expect(weight(assets.body)).toBeLessThanOrEqual(112 * 1024);
    expect(weight(assets.props)).toBeLessThanOrEqual(190 * 1024);
    const still = readFileSync(join(process.cwd(), 'public', assets.still));
    expect(still.length).toBeLessThanOrEqual(24 * 1024);
    const envelope = webpEnvelope(still);
    expect(envelope).toMatchObject({ alpha: true, animation: false, frames: 0 });
    expect(envelope.width).toBe(envelope.height);
  });

  it('names bones the parent of which comes first, and materials the shader paints', () => {
    const { header } = publishedBody(character);
    expect(header.materials).toEqual([...BODY_MATERIALS]);
    header.bones.forEach((bone, i) => expect(bone.parent).toBeLessThan(i));
    for (const bone of ['root', 'body', 'head', 'arm.L', 'arm.R', 'hand.R', 'foot.L', 'hip.R'])
      expect(header.bones.map(b => b.name)).toContain(bone);
  });

  it('gives every vertex a known bone, a known material, a unit normal and a place it is used', () => {
    for (const geometry of [publishedBody(character), publishedProps(character)]) {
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
  });

  it('holds every prop the scene may ask for, and a paint for every material', () => {
    const { header } = publishedProps(character);
    expect(Object.keys(header.parts).sort()).toEqual([...PROP_NAMES].sort());
    let next = 0;
    for (const [first, count] of Object.values(header.parts)) {
      expect(first).toBe(next);
      expect(count).toBeGreaterThan(0);
      next += count;
    }
    expect(next).toBe(header.indices);
    for (const material of header.materials) expect(PROP_PAINTS).toHaveProperty(material);
    expect(Object.keys(PROP_PAINTS).sort()).toEqual([...header.materials].sort());
  });
});

describe('reading a geometry file', () => {
  const body = publishedBytes(modelAssets('bip3d').body);
  const props = publishedBytes(modelAssets('bip3d').props);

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
