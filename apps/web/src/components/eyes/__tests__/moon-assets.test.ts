/**
 * The night's moon (ADR-294, follow-up of 2026-12-13): the context pack's crescent
 * enlarged with its outline redrawn crisp (`scripts/assets/moon_backdrop_art.py`),
 * one still that stands behind the whole companion, installed by the sheet only
 * once the rig announces the night.
 */
import { createHash } from 'node:crypto';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { webpEnvelope } from '@/components/spirit/__tests__/webp-envelope';

interface MoonManifest {
  total_bytes: number;
  assets: Record<
    string,
    { width: number; height: number; bytes: number; sha256: string; alpha: boolean }
  >;
}
const directory = join(process.cwd(), 'public/avatars/moon/v1');
const manifestBytes = readFileSync(join(directory, 'manifest.json'));
const manifest: MoonManifest = JSON.parse(manifestBytes.toString('utf8'));

describe('the night moon drawing', () => {
  it('is a transparent square still, crisp at the largest companion, matching its manifest', () => {
    const bytes = readFileSync(join(directory, 'moon.webp'));
    const envelope = webpEnvelope(bytes);
    expect(envelope).toMatchObject({
      width: 512,
      height: 512,
      alpha: true,
      animation: false,
      frames: 0,
    });
    expect(bytes.length).toBeLessThanOrEqual(32 * 1024);
    expect(manifest.assets.moon).toEqual({
      width: 512,
      height: 512,
      bytes: bytes.length,
      alpha: true,
      sha256: createHash('sha256').update(bytes).digest('hex'),
    });
  });

  it('ships exactly the drawing and its manifest within 40 KiB', () => {
    expect(readdirSync(directory).sort()).toEqual(['manifest.json', 'moon.webp']);
    expect(Object.keys(manifest.assets)).toEqual(['moon']);
    expect(manifest.total_bytes).toBe(manifest.assets.moon.bytes);
    expect(manifest.total_bytes + manifestBytes.length).toBeLessThanOrEqual(40 * 1024);
  });

  it('is installed by the sheet behind the night announcement alone', () => {
    const sheet = readFileSync(join(process.cwd(), 'src/styles/eyes.css'), 'utf8').replace(
      /\/\*[\s\S]*?\*\//g,
      ''
    );
    const rules = [...sheet.matchAll(/([^{}]+)\{([^{}]*)\}/g)].filter(([, , block]) =>
      block.includes('/avatars/moon/v1/')
    );
    expect(rules).toHaveLength(1);
    for (const [, selectors] of rules)
      for (const selector of selectors.split(','))
        expect(selector.trim()).toBe("[data-weather-props~='night'] .lia-ambient-weather--night");
    // The small crescent the moon was enlarged from is no longer requested by the sheet.
    expect(sheet).not.toContain('/avatars/context/v1/night.webp');
  });
});
