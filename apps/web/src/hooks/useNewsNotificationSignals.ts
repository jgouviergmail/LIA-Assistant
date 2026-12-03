'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { useApplicationAccountLifetime } from '@/hooks/useApplicationAccountLifetime';
import { publishApplicationResources } from '@/lib/application-resources';
import { NEWS_SIGNAL_SPACING_MS } from '@/lib/constants';
import { NewsSignalGate, NewsSignalInbox } from '@/lib/news/notification';

/**
 * Commit hints and missed-stream recovery refresh authorized reads, never issue commands.
 *
 * Every News read of the page answers to one gate (`NewsSignalGate`): at most one re-read
 * per spacing, whatever the rate of hints.
 */
export function useNewsNotificationSignals(ownerId: string | undefined) {
  const { isCurrent } = useApplicationAccountLifetime(ownerId);
  const inbox = useMemo(() => new NewsSignalInbox(ownerId), [ownerId]);
  const [gate] = useState(() => new NewsSignalGate(NEWS_SIGNAL_SPACING_MS));
  // Another account starts with an open gate, and nothing of the previous one's is read.
  useEffect(() => () => gate.dispose(), [gate, ownerId]);
  const refreshNews = useCallback(() => {
    gate.request(() => {
      if (ownerId && isCurrent()) publishApplicationResources(ownerId, new Set(['news']));
    });
  }, [gate, ownerId, isCurrent]);
  const receiveNews = useCallback(
    (payload: unknown) => {
      if (isCurrent() && inbox.accept(payload)) refreshNews();
    },
    [isCurrent, inbox, refreshNews]
  );
  return { receiveNews, refreshNews };
}
