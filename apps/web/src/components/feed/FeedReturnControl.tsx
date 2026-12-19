'use client';

/**
 * The way back to the feed the dashboard's frame draws at the top of the page a card opened
 * (ADR-422 amendment 2026-12-17), while nothing on that page claims the way back for itself: on
 * iOS an installed page and the native shell have no back of their own. The look of the News
 * reader's way back; a link, so it opens where any link does.
 */
import Link from 'next/link';

import { useFeedFrameReturn } from '@/components/feed/FeedVisit';
import { Button } from '@/components/ui/button';
import { ArrowLeft } from '@/lib/icons';

export function FeedReturnControl() {
  const back = useFeedFrameReturn();
  if (!back) return null;
  return (
    <div className="mb-3" data-slot="feed-return">
      <Button
        variant="ghost"
        asChild
        className="-ml-3 h-auto min-h-10 max-w-full whitespace-normal text-left"
      >
        {/* The feed comes back to the card itself: the frame keeps the page where it is. */}
        <Link href={back.href} scroll={false}>
          <ArrowLeft aria-hidden="true" />
          {back.label}
        </Link>
      </Button>
    </div>
  );
}
