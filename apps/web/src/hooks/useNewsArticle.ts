'use client';

import { useApplicationAccountQuery } from '@/hooks/useApplicationAccountQuery';
import type { Language } from '@/i18n/settings';
import type { NewsArticleView, NewsContentRef } from '@/types/news';

/** The article observation is passive, including language switches and retries. */
export function useNewsArticle(ref: NewsContentRef, lng: Language, enabled: boolean) {
  const endpoint = ref.saved_id
    ? `/news/saved/${ref.saved_id}`
    : `/news/articles/${ref.article_id}`;
  return useApplicationAccountQuery<NewsArticleView>(endpoint, 'NewsArticle', enabled, undefined, {
    params: ref.saved_id ? undefined : { revision_id: ref.revision_id ?? undefined },
    deps: [lng],
  });
}
