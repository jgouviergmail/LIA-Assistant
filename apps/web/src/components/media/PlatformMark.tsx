'use client';

/**
 * A streaming brand as it is shown everywhere in the Media section: its logo, then its name
 * (owner, 2026-12-01).
 *
 * The logo is the source's own picture of the provider (TMDB's, through the image proxy): a
 * work's offers carry it, and a screen that names a brand without a work (a filter, a
 * setting, a group's heading) reads it from the region's reference, published once for the
 * panel (`PlatformLogosProvider`). It is decorative — the name beside it says the brand — and
 * a brand the source pictures nowhere, or a picture that fails, leaves a lettered disc of the
 * same size, so a line never jumps.
 */

import { createContext, useContext, useMemo, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { useStreamPlatforms } from '@/hooks/useMediaStream';
import { offerLogo, referenceLogos, type PlatformLogos } from '@/lib/media/platforms';
import { cn } from '@/lib/utils';
import { apiImageProps } from '@/lib/utils/api-resource-url';
import type { PlatformOffer, ProviderLogo, StreamPlatform } from '@/types/media-stream';

const PlatformLogosContext = createContext<PlatformLogos>({});

/** The region's brand logos, read once for everything a panel draws. */
export function PlatformLogosProvider({
  country,
  enabled = true,
  children,
}: {
  country: string;
  enabled?: boolean;
  children: ReactNode;
}) {
  const reference = useStreamPlatforms(country, enabled);
  const logos = useMemo(() => referenceLogos(reference.data), [reference.data]);
  return <PlatformLogosContext.Provider value={logos}>{children}</PlatformLogosContext.Provider>;
}

/** A brand's logo from the region's reference (none while unread, or outside a provider). */
export function usePlatformLogo(platform: StreamPlatform): string | null {
  return useContext(PlatformLogosContext)[platform] ?? null;
}

/** A brand's mark is drawn as an avatar is: round, at the height of the line it stands on. */
const SIZES = {
  sm: 'size-4 text-[9px]',
  md: 'size-5 text-[10px]',
  lg: 'size-7 text-xs',
} as const;

interface PlatformLogoProps {
  /** The brand's name, whose first letter stands in for a missing picture. */
  name: string;
  src: string | null;
  size?: keyof typeof SIZES;
  className?: string;
}

/** The picture alone: a square of the line's height, never a broken image. */
export function PlatformLogo({ name, src, size = 'sm', className }: PlatformLogoProps) {
  // The failed address, so that another picture (a re-read) is tried again.
  const [failed, setFailed] = useState<string | null>(null);
  const shown = src !== null && src !== failed ? src : null;
  return (
    <span
      aria-hidden="true"
      className={cn(
        'inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full border bg-muted font-semibold uppercase leading-none text-muted-foreground',
        SIZES[size],
        className
      )}
    >
      {shown ? (
        // eslint-disable-next-line @next/next/no-img-element -- a signed picture of the API's image proxy, read with the session: the optimizer's server-side fetch carries no cookie
        <img
          {...apiImageProps(shown)}
          alt=""
          loading="lazy"
          decoding="async"
          onError={() => setFailed(shown)}
          className="size-full object-cover"
        />
      ) : (
        name.trim().charAt(0)
      )}
    </span>
  );
}

interface PlatformMarkProps {
  platform: StreamPlatform;
  /** The work's own picture of the brand; left out, the region's reference is read. */
  logoUrl?: string | null;
  size?: keyof typeof SIZES;
  className?: string;
}

/** A brand: its logo, then its name. */
export function PlatformMark({ platform, logoUrl, size = 'sm', className }: PlatformMarkProps) {
  const { t } = useTranslation();
  const reference = usePlatformLogo(platform);
  const name = t(`media.stream.brands.${platform}`);
  return (
    <span className={cn('inline-flex min-w-0 items-center gap-1.5', className)}>
      <PlatformLogo name={name} src={logoUrl ?? reference} size={size} />
      <span className="min-w-0 break-words">{name}</span>
    </span>
  );
}

/** The brands offering a work, each with its logo; they wrap, and none is cut. */
export function PlatformMarks({
  offers,
  logos,
  className,
}: {
  offers: readonly PlatformOffer[];
  logos: readonly ProviderLogo[];
  className?: string;
}) {
  const { t } = useTranslation();
  if (offers.length === 0) return null;
  return (
    <ul
      aria-label={t('media.stream.available_on')}
      className={cn('flex flex-wrap gap-x-2.5 gap-y-1 text-xs text-muted-foreground', className)}
    >
      {offers.map(offer => (
        <li key={offer.platform} className="min-w-0">
          <PlatformMark platform={offer.platform} logoUrl={offerLogo(offer, logos)} />
        </li>
      ))}
    </ul>
  );
}
