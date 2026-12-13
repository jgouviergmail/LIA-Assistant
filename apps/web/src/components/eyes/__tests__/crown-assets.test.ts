/**
 * The frost crown's drawing (ADR-294, follow-up of 2026-12-08): one still, half the
 * ring's circumference, read by the native garment and its fallback alike, and
 * installed by the sheet only once the rig announces a freezing weather.
 */
import { createHash } from 'node:crypto';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { webpEnvelope } from '@/components/spirit/__tests__/webp-envelope';
import { CROWN_ART } from '../volume/crown-fit';

interface CrownManifest {
  total_bytes: number;
  assets: Record<
    string,
    { width: number; height: number; bytes: number; sha256: string; alpha: boolean }
  >;
}
const directory = join(process.cwd(), 'public/avatars/crown/v1');
const manifestBytes = readFileSync(join(directory, 'manifest.json'));
const manifest: CrownManifest = JSON.parse(manifestBytes.toString('utf8'));
const isPowerOfTwo = (value: number) => value > 0 && (value & (value - 1)) === 0;

describe('the frost crown drawing', () => {
  it('is the transparent still the garments read, matching its manifest', () => {
    expect(CROWN_ART.url).toBe('/avatars/crown/v1/crown.webp');
    const bytes = readFileSync(join(directory, 'crown.webp'));
    const envelope = webpEnvelope(bytes);
    expect(envelope).toMatchObject({ alpha: true, animation: false, frames: 0 });
    // Half a circumference keeps the drawing's aspect; both sides are powers of
    // two, because the native texture is mipmapped.
    expect(envelope.width / envelope.height).toBe(CROWN_ART.aspect);
    expect(isPowerOfTwo(envelope.width) && isPowerOfTwo(envelope.height)).toBe(true);
    expect(manifest.assets.crown).toEqual({
      width: envelope.width,
      height: envelope.height,
      bytes: bytes.length,
      alpha: true,
      sha256: createHash('sha256').update(bytes).digest('hex'),
    });
  });

  it('ships exactly the drawing and its manifest within 48 KiB', () => {
    expect(readdirSync(directory).sort()).toEqual(['crown.webp', 'manifest.json']);
    expect(Object.keys(manifest.assets)).toEqual(['crown']);
    expect(manifest.total_bytes).toBe(manifest.assets.crown.bytes);
    expect(manifest.total_bytes + manifestBytes.length).toBeLessThanOrEqual(48 * 1024);
  });

  it('is installed by the sheet behind the freezing announcement alone', () => {
    const sheet = readFileSync(join(process.cwd(), 'src/styles/eyes.css'), 'utf8').replace(
      /\/\*[\s\S]*?\*\//g,
      ''
    );
    const rules = [...sheet.matchAll(/([^{}]+)\{([^{}]*)\}/g)].filter(([, , block]) =>
      block.includes('/avatars/crown/v1/')
    );
    expect(rules).toHaveLength(1);
    for (const [, selectors] of rules)
      for (const selector of selectors.split(','))
        expect(selector.trim()).toMatch(/^\[data-weather-props~='freezing'\] /);
    // The laurel the ring replaced is no longer requested by the sheet.
    expect(sheet).not.toContain('/avatars/context/v1/freezing.webp');
  });
});
