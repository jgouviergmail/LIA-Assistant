'use client';

/**
 * A picture of the Media section: a poster, a still, a channel's logo.
 *
 * Every picture comes through the API's image proxy (`/api/v1/media/images/…`),
 * resolved against the API origin with its credentials (`apiImageProps`: under
 * COEP `credentialless` a bare cross-origin `<img>` carries no cookie). A guide's
 * picture names the FRAME it is drawn for (`variant`): the server composes it for
 * that frame — a still fills it, a portrait poster is shown whole over its own
 * blurred fill, a logo is fitted — and what arrives weighs a few kilobytes. A
 * picture drawn at two sizes names both frames (`variant` on a phone, `wideVariant`
 * from `sm`): the browser fetches the one its width calls for, never both. A
 * picture is decorative: the title beside it says what it shows. One that is
 * absent or fails to load leaves its frame and a glyph in place, so a list never
 * jumps nor shows a broken image; one that loads fades in.
 */

import { useState } from 'react';
import type { LucideIcon } from '@/lib/icons';
import { cn } from '@/lib/utils';
import { apiImageProps } from '@/lib/utils/api-resource-url';
import type { MediaImageVariant } from '@/types/media';

interface MediaImageProps {
  src: string | null;
  /** The glyph standing in when there is no picture. */
  icon: LucideIcon;
  /** `cover` fills its frame (a still, a poster); `contain` keeps it whole (a logo). */
  fit?: 'cover' | 'contain';
  /** The frame the server draws it for (a guide's still or logo); none for a sized poster. */
  variant?: MediaImageVariant;
  /** The frame asked from `sm` up, where the picture is drawn smaller beside its text. */
  wideVariant?: MediaImageVariant;
  /** Load as soon as the page opens (the first posters), not when scrolled to. */
  eager?: boolean;
  className?: string;
}

/** The picture's address for a named frame. */
export function framedImage(src: string, variant: MediaImageVariant | undefined): string {
  if (!variant) return src;
  return `${src}${src.includes('?') ? '&' : '?'}variant=${variant}`;
}

/** Tailwind's `sm`: where a card's picture moves beside its text. */
const WIDE_SCREEN = '(min-width: 40rem)';

export function MediaImage({
  src,
  icon: Icon,
  fit = 'cover',
  variant,
  wideVariant,
  eager = false,
  className,
}: MediaImageProps) {
  // The failed address, so that a new picture (the list re-read) is tried again.
  const [failed, setFailed] = useState<string | null>(null);
  // The address whose picture is painted: another one starts transparent again.
  const [painted, setPainted] = useState<string | null>(null);
  const shown = src !== null && src !== failed ? src : null;
  return (
    <span className={cn('relative block overflow-hidden bg-muted', className)} aria-hidden="true">
      {shown ? (
        // `contents`: the picture element is no box of its own, the image fills the frame.
        <picture className="contents">
          {wideVariant ? (
            <source
              media={WIDE_SCREEN}
              srcSet={apiImageProps(framedImage(shown, wideVariant)).src}
            />
          ) : null}
          {/* A plain image, never the optimizer's: a proxied API picture (a signed,
              short-lived reference) it could not fetch with the session. */}
          <img
            {...apiImageProps(framedImage(shown, variant))}
            alt=""
            loading={eager ? 'eager' : 'lazy'}
            decoding="async"
            // A picture already in the browser's cache is complete before React listens.
            ref={node => {
              if (node?.complete && node.naturalWidth > 0) setPainted(shown);
            }}
            onLoad={() => setPainted(shown)}
            onError={() => setFailed(shown)}
            className={cn(
              'h-full w-full transition-opacity duration-300 motion-reduce:transition-none',
              fit === 'cover' ? 'object-cover' : 'object-contain',
              painted === shown ? 'opacity-100' : 'opacity-0'
            )}
          />
        </picture>
      ) : (
        <span className="flex h-full w-full items-center justify-center text-muted-foreground">
          <Icon className="h-1/3 max-h-8 w-1/3 max-w-8" />
        </span>
      )}
    </span>
  );
}
