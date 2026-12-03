/** Public News wire fixtures; every request remains behind the hermetic API guard. */
import type { NewsLimits, NewsPreferences, NewsSource } from '../../src/types/news';
import { EVERY_DESTINATION } from './dashboard-features';
import type { MockRoute } from './api-mock';
import { appConfig } from './app-config';
import { idleNotificationStream } from './api-mock';

export const newsLimits: NewsLimits = {
  sources: 20,
  topics: 10,
  topics_max_bound: 100,
  retention_max_days: 3650,
  sweep_min_seconds: 5,
  sweep_max_seconds: 900,
  account_daily_max_eur: '9999999999.9999999999',
  terms_per_topic: 20,
  topic_whole_word_characters: 3,
  label_characters: 200,
  source_url_characters: 4096,
  frequency_min_minutes: 15,
  frequency_max_minutes: 10080,
  frequency_default_minutes: 60,
  saved_articles: 500,
  saved_bytes: 50000000,
  retention_days: 30,
  search_characters: 300,
  page_size: 100,
  account_daily_eur: '0.25',
  background_share: '0.5',
  optional_share: '0.1',
};
export const newsPreferences: NewsPreferences = {
  version: 1,
  enabled: true,
  frequency_minutes: 60,
  digest_enabled: false,
  topics_enabled: false,
  grouping_enabled: false,
  categories_enabled: true,
  curation_enabled: false,
  favourite_categories: [],
  topics_max: 10,
  retention_days: 30,
  tombstone_days: 90,
  sweep_seconds: 60,
  account_daily_eur: '0.25',
};
export const newsSource: NewsSource = {
  id: 'b98e31bf-359b-4a46-8890-b0bd50f7bc47',
  source_id: 'a0daa43e-408a-45e8-a3aa-e7cc432655e2',
  version: 1,
  label: 'Science and discovery',
  url: 'https://science.example/publications/feed',
  kind: 'rss',
  paused: false,
  frequency_minutes: null,
  state: 'healthy',
  last_attempt_at: '2026-12-01T09:00:00Z',
  last_success_at: '2026-12-01T09:00:00Z',
  retry_at: null,
  article_count: 7,
  refresh_requested_at: null,
};

/**
 * @param open - Whether the instance offers News.
 * @param writes - Receives every preferences command.
 * @param ai - Whether the section's AI is on.
 * @param labelling - Whether the instance files articles under categories and judges
 *   advertising now.
 */
export function newsRoutes(
  open = true,
  writes: unknown[] = [],
  ai = false,
  labelling = false
): MockRoute[] {
  let preferences = { ...newsPreferences };
  return [
    idleNotificationStream,
    {
      url: '**/api/v1/system-settings/debug-panel-status',
      json: { enabled: false, user_access_available: false },
    },
    { url: '**/api/v1/live/connectors', json: { connectors: [], active_provider: null } },
    {
      url: '**/api/v1/config',
      json: {
        ...appConfig,
        features: {
          ...appConfig.features,
          ...EVERY_DESTINATION,
          news_enabled: open,
          news_ai_enabled: ai,
          radio_enabled: true,
          live_enabled: true,
        },
        capabilities: {
          news: { enabled: open, family: 'knowledge' },
          news_ai: { enabled: ai, family: 'knowledge' },
        },
      },
    },
    {
      url: '**/api/v1/news/limits',
      json: { ...newsLimits, labelling, labelling_daily_articles: 1000 },
    },
    // What LIA wrote from the feed: nothing yet, unless a spec says otherwise.
    { url: '**/api/v1/news/assists/feed', json: [] },
    // The day's AI use, at the foot of the page: nothing spent yet, unless a spec says so.
    {
      url: '**/api/v1/news/usage/today',
      json: {
        day_start: '2026-12-02T00:00:00Z',
        resets_at: '2026-12-03T00:00:00Z',
        lines: [],
        calls: 0,
        input_tokens: 0,
        output_tokens: 0,
        cost_eur: '0',
        allowance_eur: '0.25',
      },
    },
    { url: '**/api/v1/news/sources', json: [newsSource] },
    { url: '**/api/v1/news/topics', json: [] },
    {
      url: '**/api/v1/news/preferences',
      handler: async route => {
        if (route.request().method() === 'PATCH') {
          const command = route.request().postDataJSON();
          writes.push(command);
          preferences = { ...preferences, ...command.patch, version: preferences.version + 1 };
        }
        await route.fulfill({ json: preferences });
      },
    },
  ];
}
