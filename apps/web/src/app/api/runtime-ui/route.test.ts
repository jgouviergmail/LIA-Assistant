import { afterEach, describe, expect, it, vi } from 'vitest';
import { GET } from './route';

afterEach(() => vi.unstubAllEnvs());

describe('runtime UI configuration', () => {
  it.each([undefined, '', ' ', 'https://invalid.example', 'x'.repeat(81)])(
    'does not opt a deployment into a campaign for %j',
    value => {
      vi.stubEnv('AVATAR_STYLE_ROLLOUT_ID', value);
      // A valid style never makes up for a missing or invalid campaign id.
      vi.stubEnv('AVATAR_STYLE_ROLLOUT_STYLE', 'bip3d');
      expect(GET().headers.get('cache-control')).toBe('no-store');
      return expect(GET().json()).resolves.toEqual({
        avatarStyleRolloutId: null,
        avatarStyleRollout: null,
      });
    }
  );

  it.each([undefined, '', '  '])(
    'keeps the meaning a campaign had before naming its style when the style is %j',
    async style => {
      vi.stubEnv('AVATAR_STYLE_ROLLOUT_ID', 'production-bip-v3');
      vi.stubEnv('AVATAR_STYLE_ROLLOUT_STYLE', style);
      // Pages built before campaigns named their style still read the bare id: BIP is
      // exactly what they apply.
      expect(await GET().json()).toEqual({
        avatarStyleRolloutId: 'production-bip-v3',
        avatarStyleRollout: { id: 'production-bip-v3', style: 'bip' },
      });
    }
  );

  it('names another style without showing the campaign to pages that could only apply BIP', async () => {
    vi.stubEnv('AVATAR_STYLE_ROLLOUT_ID', 'production-bip3d-20261219');
    vi.stubEnv('AVATAR_STYLE_ROLLOUT_STYLE', ' bip3d ');
    expect(await GET().json()).toEqual({
      avatarStyleRolloutId: null,
      avatarStyleRollout: { id: 'production-bip3d-20261219', style: 'bip3d' },
    });
  });

  it.each(['bip4d', 'BIP3D', 'https://invalid.example'])(
    'disables a campaign naming the unknown style %j instead of spending its id on another look',
    async style => {
      vi.stubEnv('AVATAR_STYLE_ROLLOUT_ID', 'production-bip3d-20261219');
      vi.stubEnv('AVATAR_STYLE_ROLLOUT_STYLE', style);
      expect(await GET().json()).toEqual({ avatarStyleRolloutId: null, avatarStyleRollout: null });
    }
  );

  it('reads the current server environment on each request and returns only the non-secret options', async () => {
    vi.stubEnv('AVATAR_STYLE_ROLLOUT_ID', '  production-bip-v3  ');
    vi.stubEnv('AVATAR_STYLE_ROLLOUT_STYLE', undefined);
    vi.stubEnv('TEST_SECRET_NOT_EXPOSED', 'private-value');
    expect(await GET().json()).toEqual({
      avatarStyleRolloutId: 'production-bip-v3',
      avatarStyleRollout: { id: 'production-bip-v3', style: 'bip' },
    });
    vi.stubEnv('AVATAR_STYLE_ROLLOUT_ID', 'production-bip3d-20261219');
    vi.stubEnv('AVATAR_STYLE_ROLLOUT_STYLE', 'bip3d');
    expect(await GET().json()).toEqual({
      avatarStyleRolloutId: null,
      avatarStyleRollout: { id: 'production-bip3d-20261219', style: 'bip3d' },
    });
  });
});
