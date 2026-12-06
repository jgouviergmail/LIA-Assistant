'use client';

/**
 * An article's picture, in the frame its list gives it.
 *
 * The picture is the publisher's, read through the API's bounded proxy; it is decorative —
 * the title beside it says what it shows — and fills its frame. An article without a picture,
 * or whose picture does not load, wears ONE neutral cover (owner, 2026-12-01): a small page
 * drawn in the application's own tints, the same for every source, so that a list of
 * articles reads as one set whatever each publisher supplied. The cover never says « no
 * illustration »: nothing is missing from the article.
 */

import { useState } from 'react';
import { apiImageProps } from '@/lib/utils/api-resource-url';
import { cn } from '@/lib/utils';
import type { NewsContentRef } from '@/types/news';

/** The proxy address of an article's picture, for a live revision or a kept copy. */
export function newsImageUrl(reference: NewsContentRef): string {
  return reference.saved_id
    ? `/api/v1/news/saved/${reference.saved_id}/image`
    : `/api/v1/news/articles/${reference.article_id}/image?revision_id=${reference.revision_id}`;
}

/** The neutral cover: a front page reduced to its shapes, scaled by the frame's height. */
export function NewsCoverPlaceholder() {
  return (
    <span
      data-news-cover="placeholder"
      // The ground carries the person's accent, as the application's chrome does: beside
      // publishers' pictures a cover reads as one of them, not as a hole.
      className="absolute inset-0 flex items-center justify-center bg-muted bg-gradient-to-br from-primary/20 via-primary/5 to-primary/15"
    >
      <span className="flex aspect-[4/5] h-[68%] flex-col gap-[7%] rounded-lg border bg-card p-[9%] shadow-[var(--lia-shadow-md)]">
        <span className="h-[12%] w-2/3 rounded-full bg-primary/45" />
        <span className="h-[36%] w-full rounded-lg bg-gradient-to-br from-primary/30 to-primary/10" />
        <span className="h-[5%] w-full rounded-full bg-foreground/15" />
        <span className="h-[5%] w-5/6 rounded-full bg-foreground/15" />
        <span className="h-[5%] w-3/5 rounded-full bg-foreground/15" />
      </span>
    </span>
  );
}

interface NewsIllustrationProps {
  reference: NewsContentRef;
  /**
   * Whether the source declares a picture; `null` when not indexed (an older record, or a
   * whole text read from the publisher's page): the picture is asked for, the door decides.
   */
  available: boolean | null;
  /** Load as soon as the page opens (the first articles), not when scrolled to. */
  eager?: boolean;
  /** The frame: its ratio, its width, its corners. */
  className?: string;
}

export function NewsIllustration({
  reference,
  available,
  eager = false,
  className,
}: NewsIllustrationProps) {
  const src = newsImageUrl(reference);
  // The failed address, so that another article's picture is tried.
  const [failed, setFailed] = useState<string | null>(null);
  // The address whose picture is painted: another one starts transparent again.
  const [painted, setPainted] = useState<string | null>(null);
  const shown = available !== false && failed !== src;
  return (
    <span aria-hidden="true" className={cn('relative block overflow-hidden bg-muted', className)}>
      {/* The cover stands under a picture still loading: a slow publisher never leaves a hole. */}
      {!shown || painted !== src ? <NewsCoverPlaceholder /> : null}
      {shown ? (
        // eslint-disable-next-line @next/next/no-img-element -- a proxied API picture read with the session: the optimizer's server-side fetch carries no cookie
        <img
          {...apiImageProps(src)}
          alt=""
          loading={eager ? 'eager' : 'lazy'}
          decoding="async"
          referrerPolicy="no-referrer"
          ref={node => {
            if (node?.complete && node.naturalWidth > 0) setPainted(src);
          }}
          onLoad={() => setPainted(src)}
          onError={() => setFailed(src)}
          className={cn(
            // A picture taller than its frame keeps its upper part: a face, a headline. It is
            // out of the flow: a picture never sizes its frame (owner, 2026-12-05: a portrait
            // photograph made a list row taller than the words beside it).
            'absolute inset-0 h-full w-full object-cover object-[50%_30%] transition-opacity duration-300 motion-reduce:transition-none',
            painted === src ? 'opacity-100' : 'opacity-0'
          )}
        />
      ) : null}
    </span>
  );
}
