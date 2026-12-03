/** Optional photographic fixtures for visual review; the CI geometry stays hermetic. */
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { gradientPng, PALETTE } from './gradient-png';

export function mediaProofImage(index: number, portrait: boolean) {
  const root = process.env.MEDIA_PROOF_IMAGE_ROOT;
  if (root) {
    const files = readdirSync(root)
      .filter(name => name.startsWith(portrait ? 'film-' : 'tv-') && name.endsWith('.jpg'))
      .sort();
    if (!files.length) throw new Error('The requested Media visual fixtures are missing');
    return {
      contentType: 'image/jpeg',
      body: readFileSync(join(root, files[index % files.length])),
    };
  }
  const [from, to] = PALETTE[index % PALETTE.length];
  return { contentType: 'image/png', body: gradientPng(64, portrait ? 96 : 36, from, to) };
}
