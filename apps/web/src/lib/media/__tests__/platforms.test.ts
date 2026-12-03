import { describe, expect, it } from 'vitest';
import { groupByPlatform, offerLogo, referenceLogos } from '@/lib/media/platforms';
import type { PlatformOffer, StreamPlatform, StreamPlatforms } from '@/types/media-stream';

const offer = (platform: StreamPlatform, ...provider_ids: number[]): PlatformOffer => ({
  platform,
  provider_ids,
  monetizations: ['flatrate'],
});

const NAMES: Record<StreamPlatform, string> = {
  netflix: 'Netflix',
  canal: 'Canal+',
  prime: 'Prime Video',
  disney: 'Disney+',
  apple: 'Apple TV+',
  max: 'Max',
  arte: 'Arte',
  france: 'France.tv',
};

interface Kept {
  title: string;
  platforms: PlatformOffer[];
  known: boolean;
}

describe('a brand’s logo on a work', () => {
  it('is its first admitted provider the source pictures', () => {
    const logos = [
      { provider_id: 119, logo_url: null },
      { provider_id: 2100, logo_url: '/api/v1/media/images/prime' },
    ];
    expect(offerLogo(offer('prime', 119, 2100), logos)).toBe('/api/v1/media/images/prime');
    expect(offerLogo(offer('netflix', 8), logos)).toBeNull();
  });

  it('reads a region’s reference brand by brand, a brand without a picture staying named', () => {
    const reference: StreamPlatforms = {
      country: 'FR',
      sources: { movie: 'used', tv: 'used' },
      platforms: [
        {
          key: 'netflix',
          name: 'Netflix',
          provider_ids: [8, 1796],
          monetizations: ['flatrate'],
          variants: [
            { provider_id: 8, name: 'Netflix', logo_url: null },
            { provider_id: 1796, name: 'Netflix basic', logo_url: '/api/v1/media/images/n' },
          ],
        },
        { key: 'arte', name: 'ARTE', provider_ids: [234], monetizations: ['free'], variants: [] },
      ],
    };
    expect(referenceLogos(reference)).toEqual({ netflix: '/api/v1/media/images/n', arte: null });
    expect(referenceLogos(undefined)).toEqual({});
  });
});

describe('a list laid out by platform', () => {
  const kept: Kept[] = [
    { title: 'Series A', platforms: [offer('prime', 119), offer('netflix', 8)], known: true },
    { title: 'Film B', platforms: [offer('apple', 350)], known: true },
    { title: 'Film C', platforms: [], known: true },
    { title: 'Film D', platforms: [], known: false },
    { title: 'Film E', platforms: [offer('netflix', 8)], known: true },
  ];
  const groups = groupByPlatform(
    kept,
    item => item,
    platform => NAMES[platform],
    'fr'
  );

  it('orders the brands by their name, ascending, then what no brand offers, then the unverified', () => {
    expect(groups.map(group => group.key)).toEqual([
      'apple',
      'netflix',
      'prime',
      'none',
      'unverified',
    ]);
  });

  it('shows a work under every brand offering it and keeps the list’s order inside a brand', () => {
    const titles = (key: string) =>
      groups.find(group => group.key === key)?.items.map(item => item.title);
    expect(titles('netflix')).toEqual(['Series A', 'Film E']);
    expect(titles('prime')).toEqual(['Series A']);
    expect(titles('none')).toEqual(['Film C']);
    expect(titles('unverified')).toEqual(['Film D']);
  });

  it('orders names with figures as a reader counts them', () => {
    const numbered = groupByPlatform(
      [
        { platforms: [offer('max', 1)], known: true },
        { platforms: [offer('arte', 2)], known: true },
        { platforms: [offer('canal', 3)], known: true },
      ],
      item => item,
      platform => ({ max: 'Chaîne 10', arte: 'Chaîne 2', canal: 'chaîne 1' })[platform as 'max'],
      'fr'
    );
    expect(numbered.map(group => group.key)).toEqual(['canal', 'arte', 'max']);
  });

  it('draws no empty group', () => {
    expect(
      groupByPlatform(
        [],
        (item: Kept) => item,
        platform => NAMES[platform],
        'en'
      )
    ).toEqual([]);
  });
});
