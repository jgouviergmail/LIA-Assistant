import type { NewsPageData } from '@/types/news';

/**
 * What a page cannot search yet, split as the server counts it (`NewsPage`): the titles a
 * translation still waits for — none yet, in work, or a refusal the automatic pass offers again
 * — and those nothing will prepare by itself, which only the person retries from the article.
 * The feed and the dashboard card read the same split.
 */
export function untranslatedCounts(page: Pick<NewsPageData, 'unsearchable' | 'untranslatable'>): {
  waiting: number;
  untranslatable: number;
} {
  return {
    waiting: Math.max(0, page.unsearchable - page.untranslatable),
    untranslatable: page.untranslatable,
  };
}
