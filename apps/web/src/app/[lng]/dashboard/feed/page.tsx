'use client';

/**
 * `/dashboard/feed` — the feed (ADR-422).
 *
 * A thin route shell, like the activity timeline's: the body lives in `FeedPage` so the page
 * stays the routing concern and the component stays testable without a router.
 */

import { FeatureErrorBoundary } from '@/components/errors';
import { FeedPage } from '@/components/feed/FeedPage';
import { useLanguageParam } from '@/hooks/useLanguageParam';

export default function FeedRoute({ params }: { params: Promise<{ lng: string }> }) {
  const lng = useLanguageParam(params);

  return (
    <FeatureErrorBoundary feature="feed">
      <FeedPage lng={lng} />
    </FeatureErrorBoundary>
  );
}
