'use client';

/**
 * `/dashboard/media` — the TV guide and the cinema of the person's country.
 *
 * A thin route shell: the body lives in `MediaPage`, testable without a router.
 * The page reads its address (`useSearchParams`), so it renders inside a
 * Suspense boundary: a prerendered shell cannot know the query it is opened with.
 */

import { Suspense } from 'react';
import { FeatureErrorBoundary } from '@/components/errors';
import { MediaPage } from '@/components/media/MediaPage';
import { Skeleton } from '@/components/ui/skeleton';
import { useAppConfig } from '@/hooks/useAppConfig';
import { mediaAiAvailable, mediaAvailable } from '@/lib/media/availability';

export default function MediaRoute() {
  const { config } = useAppConfig();
  return (
    <FeatureErrorBoundary feature="media">
      <Suspense fallback={<Skeleton className="h-96 w-full rounded-surface" />}>
        <MediaPage
          available={config === null ? null : mediaAvailable(config)}
          aiAvailable={config !== null && mediaAiAvailable(config)}
        />
      </Suspense>
    </FeatureErrorBoundary>
  );
}
