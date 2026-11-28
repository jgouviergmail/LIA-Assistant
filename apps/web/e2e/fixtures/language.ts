/** Browser routes over the shared, typed Language Quarter payloads. */
import type { LanguageLearner, ReviewQueue } from '../../src/types/language';
import type { MockRoute } from './api-mock';
import { LANGUAGE_CATALOG, ITALIAN_QUARTER, reviewQueue } from './language-data';
export * from './language-data';

/**
 * The learning store's reads: the catalogue, the profiles (read live from `people`, so a
 * journey can change them), the Italian quarter and the review queue (read live too when a
 * journey reviews or changes the notebook).
 */
export function languageStoreRoutes(
  people: { learners: LanguageLearner[] },
  options: { catalog?: MockRoute; queue?: ReviewQueue | (() => ReviewQueue) } = {}
): MockRoute[] {
  const { queue = reviewQueue() } = options;
  return [
    options.catalog ?? { url: '**/api/v1/language/catalog', json: LANGUAGE_CATALOG },
    {
      url: /\/api\/v1\/language\/learners$/,
      method: 'GET',
      handler: route => route.fulfill({ json: { learners: people.learners, goals_chars: 600 } }),
    },
    { url: /\/api\/v1\/language\/quarter\?/, json: ITALIAN_QUARTER },
    {
      url: /\/api\/v1\/language\/review-queue\?/,
      handler: route => route.fulfill({ json: typeof queue === 'function' ? queue() : queue }),
    },
  ];
}
