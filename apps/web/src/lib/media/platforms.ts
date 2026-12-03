/**
 * The streaming brands of the Media section: their logo on a work, and a list laid out under
 * each of them.
 *
 * A logo is the SOURCE's (TMDB's provider picture, through the image proxy), read from the
 * work's own offers or from the regional reference; a brand with none is still named. A list
 * grouped by platform shows a work under EVERY brand offering it — it is true of each — and
 * keeps apart what no followed brand offers and what could not be verified, last.
 */

import { getIntlLocale, type Language } from '@/i18n/settings';
import type {
  PlatformOffer,
  ProviderLogo,
  StreamPlatform,
  StreamPlatforms,
} from '@/types/media-stream';

/** The logo of a brand on a work: its first admitted provider the source pictures. */
export function offerLogo(offer: PlatformOffer, logos: readonly ProviderLogo[]): string | null {
  for (const identifier of offer.provider_ids) {
    const found = logos.find(logo => logo.provider_id === identifier)?.logo_url;
    if (found) return found;
  }
  return null;
}

export type PlatformLogos = Partial<Record<StreamPlatform, string | null>>;

/** Each brand's logo from a region's reference: its first variant the source pictures. */
export function referenceLogos(reference: StreamPlatforms | undefined): PlatformLogos {
  const logos: PlatformLogos = {};
  for (const platform of reference?.platforms ?? []) {
    logos[platform.key] = platform.variants.find(variant => variant.logo_url)?.logo_url ?? null;
  }
  return logos;
}

/** What a list's item says of its offers: the brands, or that they are not known. */
export interface PlatformStanding {
  platforms: readonly PlatformOffer[];
  /** Whether the offers were read: an unread work is never said « on no platform ». */
  known: boolean;
}

export type PlatformGroupKey = StreamPlatform | 'none' | 'unverified';

export interface PlatformGroup<T> {
  key: PlatformGroupKey;
  items: T[];
}

/**
 * A list under each brand, the brands in the ascending alphanumeric order of their names in
 * the reader's language; then what no followed brand offers, then what is not verified.
 */
export function groupByPlatform<T>(
  items: readonly T[],
  standingOf: (item: T) => PlatformStanding,
  nameOf: (platform: StreamPlatform) => string,
  lng: Language
): PlatformGroup<T>[] {
  const brands = new Map<StreamPlatform, T[]>();
  const none: T[] = [];
  const unverified: T[] = [];
  for (const item of items) {
    const standing = standingOf(item);
    if (!standing.known) {
      unverified.push(item);
      continue;
    }
    if (standing.platforms.length === 0) {
      none.push(item);
      continue;
    }
    for (const offer of standing.platforms) {
      const group = brands.get(offer.platform);
      if (group) group.push(item);
      else brands.set(offer.platform, [item]);
    }
  }
  const collator = new Intl.Collator(getIntlLocale(lng), { numeric: true, sensitivity: 'base' });
  const groups: PlatformGroup<T>[] = [...brands.entries()]
    .sort(([left], [right]) => collator.compare(nameOf(left), nameOf(right)))
    .map(([key, grouped]) => ({ key, items: grouped }));
  if (none.length) groups.push({ key: 'none', items: none });
  if (unverified.length) groups.push({ key: 'unverified', items: unverified });
  return groups;
}
