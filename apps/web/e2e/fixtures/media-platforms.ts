/**
 * The region's streaming platforms with their marks, and where a kept work can be watched.
 *
 * The marks are drawn here (a tinted square and an initial): no provider asset, no external
 * fetch. Every Stream surface reads these two routes; a spec that mounts one installs them.
 */
import type {
  StreamPlatform,
  StreamPlatforms,
  WorklistOffers,
  WorkRef,
} from '../../src/types/media-stream';
import type { MockRoute } from './api-mock';

/** [key, name as the provider spells it, provider id, hue] */
const PLATFORMS: readonly (readonly [StreamPlatform, string, number, number])[] = [
  ['netflix', 'Netflix', 8, 0],
  ['canal', 'Canal+', 381, 220],
  ['prime', 'Prime Video', 119, 195],
  ['disney', 'Disney+', 337, 235],
  ['apple', 'Apple TV', 350, 260],
  ['max', 'HBO Max', 1899, 280],
  ['arte', 'ARTE', 234, 20],
  ['france', 'France.tv', 236, 210],
];

const logoUrl = (key: StreamPlatform) => `/api/v1/media/images/platform-${key}`;

export const streamPlatforms: StreamPlatforms = {
  country: 'FR',
  platforms: PLATFORMS.map(([key, name, provider]) => ({
    key,
    name,
    provider_ids: [provider],
    monetizations: key === 'arte' || key === 'france' ? ['free'] : ['flatrate'],
    variants: [{ provider_id: provider, name, logo_url: logoUrl(key) }],
  })),
  sources: { movie: 'used', tv: 'used' },
};

function mark(key: string): string {
  const found = PLATFORMS.find(([platform]) => platform === key);
  const [, name, , hue] = found ?? ['netflix', '?', 0, 0];
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<rect width="64" height="64" fill="hsl(${hue} 70% 42%)"/>
<text x="32" y="43" text-anchor="middle" font-family="sans-serif" font-size="30" font-weight="700" fill="white">${name.charAt(0)}</text>
</svg>`;
}

/**
 * The two reads of platforms. `kept` names the works of « My list » and, for each, the
 * platform it is observed on (`null`: on none of the followed ones; left out: not verified).
 */
export function platformRoutes(
  kept: () => readonly { ref: WorkRef; platform?: StreamPlatform | null }[] = () => []
): MockRoute[] {
  return [
    { url: /\/api\/v1\/media\/stream\/platforms(\?.*)?$/, json: streamPlatforms },
    {
      url: /\/api\/v1\/media\/images\/platform-[a-z]+(\?.*)?$/,
      handler: route =>
        route.fulfill({
          contentType: 'image/svg+xml',
          body: mark(new URL(route.request().url()).pathname.split('platform-')[1] ?? ''),
          headers: { 'Cross-Origin-Resource-Policy': 'cross-origin' },
        }),
    },
    {
      url: /\/api\/v1\/media\/watchlist\/works\/offers(\?.*)?$/,
      handler: route => {
        const answer: WorklistOffers = {
          country: 'FR',
          pending: 0,
          items: kept().map(({ ref, platform }) => {
            const provider = PLATFORMS.find(([key]) => key === platform)?.[2];
            return {
              ref,
              state: platform === undefined ? 'unknown' : 'known',
              platforms:
                platform && provider
                  ? [{ platform, provider_ids: [provider], monetizations: ['flatrate'] }]
                  : [],
              provider_logos:
                platform && provider
                  ? [{ provider_id: provider, logo_url: logoUrl(platform) }]
                  : [],
              observed_at: platform === undefined ? null : '2026-12-01T09:00:00Z',
            };
          }),
        };
        return route.fulfill({ json: answer });
      },
    },
  ];
}
