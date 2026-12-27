import { describe, expect, it } from 'vitest';
import { getPathMatch } from 'next/dist/shared/lib/router/utils/path-match';
import { MODEL_CHARACTERS, modelAssets } from '@/components/eyes/model/catalogue';
import config from '../../../next.config';

/** What a browser is told to do with a file: the last rule that matches it wins. */
async function cachingOf(path: string): Promise<string | undefined> {
  const rules = await config.headers!();
  return rules
    .filter(({ source }) => getPathMatch(source, { strict: true })(path) !== false)
    .flatMap(({ headers }) => headers)
    .filter(({ key }) => key === 'Cache-Control')
    .at(-1)?.value;
}

describe('what a browser keeps of the published files', () => {
  it('keeps every shape and picture of a 3D companion for good: a new one is a new address', async () => {
    for (const character of MODEL_CHARACTERS)
      for (const variant of ['female', 'male'] as const)
        for (const file of Object.values(modelAssets(character, variant)))
          expect(await cachingOf(file), file).toBe('public, max-age=31536000, immutable');
  });

  it('says nothing of a file whose address does not name its version', async () => {
    for (const file of ['/avatars/bip3d/model.bin', '/avatars/moss/v1/body.webp', '/icon.svg'])
      expect(await cachingOf(file), file).toBeUndefined();
  });
});
