/** Real wire payloads for the neutral-surface browser proof; no provider calls. */
import type { MockRoute } from './api-mock';
import { appConfig } from './dashboard-shell';
import { radioOptions, radioPreferences } from '../../src/lib/radio/__tests__/fixtures';

const stamp = '2026-10-16T08:00:00Z';
export const surfacePeerName = 'Camille Surface Fixture';
export const surfaceJournalTitle =
  'A fictional observation about a long conversation and a shared project';
export const surfaceBookmarkAnswer = 'A fictional preserved answer';

export const surfaceMemoryCategories = [
  'preference',
  'personal',
  'relationship',
  'event',
  'pattern',
  'sensitivity',
  'procedural',
] as const;
/** The bounds the list publishes (`MemoryLimits` in useMemories.ts). */
export const surfaceMemoryLimits = {
  content_min_chars: 3,
  content_max_chars: 500,
  trigger_topic_max_chars: 100,
  usage_nuance_max_chars: 300,
  import_max_memories: 500,
  import_max_file_kb: 2048,
};
/** The one category whose fixture memory lasts: the part of the lasting facts holds it. */
export const surfaceLastingCategory = 'personal';
/**
 * Mirrors the pure MemoryListResponse wire fields in useMemories.ts: one memory a
 * category, so the screen's three parts each hold something — the rule (always
 * pinned), one fact that lasts, five that pass — at the exact sizes the API states.
 */
const surfaceMemories = {
  items: surfaceMemoryCategories.map((category, index) => ({
    id: `00000000-0000-4000-8000-${String(index + 301).padStart(12, '0')}`,
    content: 'A fictional preserved memory.',
    category,
    emotional_weight: 0,
    trigger_topic: 'fiction',
    usage_nuance: '',
    importance: 0.5,
    pinned: category === 'procedural' || category === surfaceLastingCategory,
  })),
  total: surfaceMemoryCategories.length,
  by_category: Object.fromEntries(surfaceMemoryCategories.map(category => [category, 1])),
  parts: { directives: 1, lasting: 1, passing: surfaceMemoryCategories.length - 2 },
  limits: surfaceMemoryLimits,
  // The search over every memory reads as many characters as the chat's search.
  search_min_chars: 2,
  search_max_chars: 200,
};

/**
 * The memory screen's lifetimes (ADR-415). Mirrors `MemorySettingsResponse` and
 * `ForgottenMemoriesResponse` as the API sends them (`lib/memories/lifetimes.ts`): the
 * default count of days, one directive read whole, nothing faded.
 */
export const memoryLifetimeRoutes = [
  {
    url: '**/api/v1/memories/settings',
    json: {
      passing_retention_days: 180,
      passing_retention_days_min: 1,
      passing_retention_days_max: 36500,
      forgotten_retention_days: 90,
      directives: { count: 1, total_chars: 29, max_chars: 12000, read_whole: true },
    },
  },
  { url: '**/api/v1/memories/forgotten', json: { items: [], total: 0 } },
  // Plain string globs: the capture scripts hand their routes to a page as JSON,
  // where a `RegExp` (which `MockRoute` also admits) would not travel.
] satisfies MockRoute[];

/**
 * One exchange as `GET /exchange-history` lists it (`ExchangeListItem`): who said it,
 * when, and the words — an answer being kept as Markdown, and cut where it is long.
 */
export const surfaceExchanges = [
  {
    id: '00000000-0000-4000-8000-000000000416',
    author: 'lia',
    written_at: '2026-12-01T09:31:00Z',
    words:
      'For a terrace open to the wind, the **copper lantern** holds best: its glass is thick, ' +
      'and its base is weighted. The paper one is lighter and asks for a sheltered corner',
    cut_before: false,
    cut_after: true,
    automated: false,
  },
  {
    id: '00000000-0000-4000-8000-000000000415',
    author: 'person',
    written_at: '2026-12-01T09:30:00Z',
    words: 'Which lantern suits a terrace open to the wind?',
    cut_before: false,
    cut_after: false,
    automated: false,
  },
] as const;
/** Where the page after `surfaceExchanges` resumes: opaque to the page, as the API's is. */
export const surfaceExchangesCursor = 'surface-exchanges-page-2';

/**
 * The exchange history of the memory screen (ADR-416), `ExchangeHistorySettingsResponse`
 * and `ExchangeListResponse` as the API sends them (`lib/memories/exchange-history.ts`):
 * kept, the default count of days, a few exchanges held, and one page of them.
 */
export const exchangeHistoryRoutes = [
  {
    url: '**/api/v1/exchange-history/settings',
    json: {
      enabled: true,
      retention_days: 90,
      retention_days_min: 1,
      retention_days_max: 36500,
      search_min_chars: 2,
      search_max_chars: 200,
      total: 134,
    },
  },
  // The list, with and without a query: read only once its part is opened. Its first
  // page of many, as the size above says; a journey that asks for the next one serves it.
  ...['**/api/v1/exchange-history', '**/api/v1/exchange-history?*'].map(url => ({
    url,
    json: { items: surfaceExchanges, has_more: true, next_cursor: surfaceExchangesCursor },
  })),
] satisfies MockRoute[];

export const surfaceRoutes: MockRoute[] = [
  { url: /\/api\/v1\/memories(?:\?.*)?$/, json: surfaceMemories },
  ...memoryLifetimeRoutes,
  ...exchangeHistoryRoutes,
  {
    url: '**/api/v1/memories/categories',
    json: {
      categories: surfaceMemoryCategories.map(name => ({
        name,
        label: name,
        description: 'Fictional category',
        icon: '',
      })),
    },
  },
  { url: '**/api/v1/psyche/summary', json: { summary: 'A fictional calm perspective about LIA.' } },
  { url: '**/api/v1/psyche/history**', json: [] },
  { url: '**/api/v1/notifications/broadcasts/unread', json: { broadcasts: [] } },
  { url: '**/api/v1/agents/runs/active', json: { active: false } },
  {
    url: '**/api/v1/system-settings/debug-panel-status',
    json: { enabled: false, user_access_available: false },
  },
  { url: '**/api/v1/habits/presence', method: 'POST', status: 204 },
  {
    url: '**/api/v1/radio/budget',
    json: { limit_eur: 0, spent_eur: 0, window_hours: 24, lifts_at: null },
  },
  {
    url: '**/api/v1/voice/lia-voices',
    json: {
      available: true,
      engine: 'edge/edge-tts',
      provider: 'edge',
      male: null,
      female: null,
      voices: [
        { voice_id: 'fixture-male', label: 'Fixture male voice', gender: 'male', language: 'en' },
        {
          voice_id: 'fixture-female',
          label: 'Fixture female voice',
          gender: 'female',
          language: 'en',
        },
      ],
      default_male: {
        voice_id: 'fixture-male',
        label: 'Fixture male voice',
        gender: 'male',
        language: 'en',
      },
      default_female: {
        voice_id: 'fixture-female',
        label: 'Fixture female voice',
        gender: 'female',
        language: 'en',
      },
    },
  },

  {
    url: '**/api/v1/config',
    json: {
      ...appConfig,
      features: {
        ...appConfig.features,
        radio_enabled: true,
        peers_enabled: true,
        journals_enabled: true,
        bookmarks_enabled: true,
        health_metrics_enabled: true,
        image_generation_enabled: true,
      },
    },
  },
  {
    url: '**/api/v1/auth/me/voice-mode-preference',
    json: {
      voice_mode_enabled: false,
      voice_stt_mode: 'remote',
      stt_remote_available: true,
      stt_remote_provider: 'openai',
    },
  },
  {
    url: '**/api/v1/image-generation/options',
    json: {
      active_model: 'fixture-image-model',
      provider: 'openai',
      qualities: [
        { value: 'low', min_cost_usd: 0.01, max_cost_usd: 0.01 },
        { value: 'high', min_cost_usd: 0.04, max_cost_usd: 0.04 },
      ],
      sizes: [
        {
          value: '1024x1024',
          orientation: 'square',
          tier: null,
          label_key: 'settings.image_generation.size_square',
        },
      ],
      effective_quality: 'low',
      effective_size: '1024x1024',
      prompt_enhancement_available: true,
    },
  },
  { url: '**/api/v1/radio/options', json: radioOptions() },
  { url: '**/api/v1/radio/preferences', json: radioPreferences({ station_name: 'Fixture Radio' }) },
  { url: '**/api/v1/radio/sources', json: [] },
  {
    url: '**/api/v1/health-metrics/aggregate?*',
    json: {
      period: 'day',
      from_ts: '2026-10-15T00:00:00Z',
      to_ts: stamp,
      points: [
        {
          bucket: stamp,
          heart_rate_avg: 72,
          heart_rate_min: 60,
          heart_rate_max: 94,
          steps_total: 4800,
          has_data: true,
        },
      ],
      averages: { heart_rate_avg: 72, steps_per_day_avg: 4800 },
    },
  },
  { url: '**/api/v1/health-metrics/tokens', json: { tokens: [] } },
  {
    url: '**/api/v1/psyche/settings',
    json: {
      psyche_enabled: true,
      psyche_display_avatar: false,
      psyche_sensitivity: 50,
      psyche_stability: 50,
    },
  },
  { url: '**/api/v1/peers/me', json: { discovery_enabled: true, email_visible: false } },
  { url: '**/api/v1/peers/requests', json: [] },
  { url: '**/api/v1/peers/blocks', json: [] },
  { url: '**/api/v1/peers/access-log', json: [] },
  {
    url: '**/api/v1/peers/connections',
    json: [
      {
        id: '00000000-0000-4000-8000-000000000102',
        peer_id: '00000000-0000-4000-8000-000000000202',
        peer_display_name: surfacePeerName,
        peer_email_hint: 'c•••@example.test',
        peer_email: 'camille@example.test',
        status: 'accepted',
        direction: null,
        requested_at: stamp,
        responded_at: stamp,
        context_message: null,
        my_shares: [{ domain: 'calendar', level: 'availability' }],
        their_shares: [{ domain: 'calendar', level: 'details' }],
      },
    ],
  },
  {
    url: /\/api\/v1\/bookmarks\?/,
    json: {
      items: [
        {
          id: '00000000-0000-4000-8000-000000000301',
          message_id: null,
          conversation_id: null,
          content: `**${surfaceBookmarkAnswer}**`,
          request_content: 'A fictional request',
          answered_at: stamp,
          created_at: stamp,
        },
      ],
      total: 1,
      limit: 24,
      offset: 0,
      max_limit: 100,
      max_per_user: 500,
    },
  },
  { url: /\/api\/v1\/generated-assets\?/, json: { items: [], total: 0, limit: 24, offset: 0 } },
  {
    url: /\/api\/v1\/journals$/,
    json: {
      entries: [
        {
          id: '00000000-0000-4000-8000-000000000401',
          theme: 'self_reflection',
          title: surfaceJournalTitle,
          content: 'A quiet fictional observation.',
          mood: 'reflective',
          status: 'active',
          source: 'conversation',
          personality_code: null,
          char_count: 30,
          search_hints: null,
          injection_count: 0,
          last_injected_at: null,
          confidence: 'medium',
          evidence_count: 0,
          contradiction_count: 0,
          level: 'L0',
          created_at: stamp,
          updated_at: stamp,
        },
      ],
      by_theme: [{ theme: 'self_reflection', count: 1 }],
      total: 1,
      total_chars: 30,
      max_total_chars: 100000,
      usage_pct: 0.03,
    },
  },
  {
    url: '**/api/v1/journals/settings',
    json: {
      journals_enabled: true,
      journal_consolidation_enabled: false,
      journal_consolidation_with_history: false,
      journal_max_total_chars: 100000,
      journal_context_max_chars: 5000,
      journal_max_entry_chars: 1000,
      journal_context_max_results: 5,
      size_info: { total_chars: 30, max_total_chars: 100000, usage_pct: 0.03 },
      last_cost: {
        tokens_in: null,
        tokens_out: null,
        cost_eur: null,
        timestamp: null,
        source: null,
      },
    },
  },
  {
    url: '**/api/v1/journals/themes',
    json: {
      themes: [
        { code: 'self_reflection', label: 'Self-reflection' },
        { code: 'user_observations', label: 'User observations' },
        { code: 'ideas_analyses', label: 'Ideas and analyses' },
        { code: 'learnings', label: 'Learnings' },
      ],
    },
  },
];
