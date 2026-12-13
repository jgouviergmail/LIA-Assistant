import { afterEach, describe, expect, it, vi } from 'vitest';

afterEach(() => vi.unstubAllEnvs());

/** The route as a server built with this stamp holds it: the stamp is inlined at build. */
async function serverBuiltAs(stamp: string | undefined) {
  vi.stubEnv('NEXT_PUBLIC_BUILD_STAMP', stamp);
  vi.resetModules();
  return (await import('./route')).GET;
}

describe('the build a server serves', () => {
  it('names its stamp, and the answer is never kept', async () => {
    const GET = await serverBuiltAs('20261208T101500Z');

    expect(GET().headers.get('cache-control')).toBe('no-store');
    expect(await GET().json()).toEqual({ build: '20261208T101500Z' });
  });

  it.each([undefined, '', 'two words', 'b2<script>', 'x'.repeat(65)])(
    'names none for a build stamped %j, so that no page compares itself to it',
    async stamp => {
      const GET = await serverBuiltAs(stamp);

      expect(await GET().json()).toEqual({ build: null });
    }
  );
});
