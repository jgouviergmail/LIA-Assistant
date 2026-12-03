'use client';

import { useCallback, useEffect, useState } from 'react';
import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import { subscribeApplicationResource } from '@/lib/application-resources';
import { NEWS_FEED_SETTLE_MS } from '@/lib/constants';
import { settleNewsPage } from '@/lib/news/feed-settle';
import type { Language } from '@/i18n/settings';
import type { NewsPageData, NewsQuery } from '@/types/news';

/**
 * The feed's page, and what a hint does to it.
 *
 * A hint never moves the list under the reader, and never leaves a row stale either: the
 * page takes a second look at its own request, shows at once what became of the rows on
 * screen (their words prepared, their categories filed), and only says that the list itself
 * changed, to be applied when asked (`lib/news/feed-settle.ts`).
 */
export function useNewsFeed(filters: NewsQuery, lng: Language, enabled: boolean) {
  const request = { read: { method: 'POST' as const, body: filters }, deps: [lng] };
  const query = useApplicationAccountQuery<NewsPageData>(
    '/news/query',
    'NewsFeed',
    enabled,
    undefined,
    request
  );
  const [changed, setChanged] = useState(false);
  const { ownerId, refetch, acceptData, data: shown } = query;
  // While the page itself is being read, its own answer is the fresh one.
  const reading = query.loading || query.refreshing;
  const settle = useCallback(
    (fresh: NewsPageData) => {
      if (!shown || reading) return;
      const settled = settleNewsPage(shown, fresh);
      acceptData(settled.page);
      if (settled.moved) setChanged(true);
    },
    [shown, reading, acceptData]
  );
  // The second look: the same request, asked only when a hint arrives.
  const look = useApplicationAccountQuery<NewsPageData>(
    '/news/query',
    'NewsFeedLook',
    enabled,
    settle,
    {
      ...request,
      autoFetch: false,
    }
  );
  const { refetch: lookAgain } = look;
  useEffect(() => {
    if (!ownerId || !enabled) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const unsubscribe = subscribeApplicationResource(ownerId, 'news', () => {
      clearTimeout(timer);
      // A look that fails says what a hint always said: the feed changed.
      timer = setTimeout(() => void lookAgain().catch(() => setChanged(true)), NEWS_FEED_SETTLE_MS);
    });
    return () => {
      clearTimeout(timer);
      unsubscribe();
    };
  }, [ownerId, enabled, lookAgain]);
  const refresh = useCallback(async () => {
    setChanged(false);
    try {
      await refetch();
    } catch {
      setChanged(true);
    }
  }, [refetch]);
  return { ...query, changed, refresh, acknowledgeChange: () => setChanged(false) };
}
