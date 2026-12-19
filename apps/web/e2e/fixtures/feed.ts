/**
 * The feed's API as the server answers it (ADR-422, `apps/api/src/domains/feed/schemas.py`): every
 * field `FeedResponse`, `FeedCard`, `FeedKindTotal`, `FeedIllustration` and `FeedPreferences`
 * serialize — `variant`, `occurred_at`, an illustration's `url` included —, never only what the
 * page's schema reads (ADR-411). A small state holds what the journey does: the cards removed and
 * put back, the forced refresh (a second one too soon), the settings saved — and what the server
 * does meanwhile: a card an update added, an answer it is slow to give.
 */
import { waitForMockGate, type MockRoute } from './api-mock';

/** The instant the feed was updated: 10:00 in Paris on Monday 14 December 2026. */
export const FEED_BUILT_AT = '2026-12-14T09:00:00Z';

const ADDED_NOW = '2026-12-14T08:55:00Z';
const ADDED_EARLIER = '2026-12-14T07:30:00Z';
const ADDED_YESTERDAY = '2026-12-13T07:00:00Z';

/** What the server serializes for a card, in its field order. */
export interface ServerFeedCard {
  kind: string;
  item_key: string;
  variant: string | null;
  occurred_at: string | null;
  title: string;
  excerpt: string | null;
  facts: {
    label_key: string;
    values: Record<string, string | number | boolean | string[] | null>;
  }[];
  illustration: { type: string; url: string | null; data: Record<string, unknown> } | null;
  links: { label: string; url: string }[];
  /** What the read the card shows cost the platform (`RunCost`), where that read is billed. */
  cost: {
    tokens_in: number;
    tokens_out: number;
    tokens_cache: number;
    google_requests: number;
    cost_eur: number;
  } | null;
  target: { type: string; params: Record<string, string> } | null;
  added_at: string;
}

const MAIL: ServerFeedCard = {
  kind: 'email',
  item_key: 'ma:5b0c2a4e-1c1d-4f7e-9a51-6a0d3c1e7f10',
  variant: null,
  occurred_at: '2026-12-14T08:40:00Z',
  title: 'Contract renewal: your signature is needed',
  excerpt: 'The supplier asks for the signed renewal before Tuesday noon.',
  facts: [
    {
      label_key: 'mail',
      values: {
        sender: 'Ana Lopez',
        received_at: '2026-12-14T08:40:00+00:00',
        priority: 'urgent',
        deadline: '2026-12-15',
        reply_expected: true,
        answered_at: null,
      },
    },
  ],
  illustration: null,
  links: [],
  cost: null,
  target: { type: 'mail', params: { id: '18c2f0a9d4e1b7' } },
  added_at: ADDED_NOW,
};

const WEATHER: ServerFeedCard = {
  kind: 'weather',
  item_key: 'day:2026-12-14:today',
  variant: 'day',
  occurred_at: '2026-12-13T23:00:00Z',
  title: '',
  excerpt: 'Sunny spells, a light wind from the west.',
  facts: [
    {
      label_key: 'weather_day',
      values: { on: '2026-12-14', low_c: 3.2, high_c: 9.8, rain_percent: 10 },
    },
  ],
  illustration: { type: 'weather', url: null, data: { condition: 'Clouds' } },
  links: [],
  // The days' read billed one Google Weather request (`RunCost`, the chat meter's figures).
  cost: { tokens_in: 0, tokens_out: 0, tokens_cache: 0, google_requests: 1, cost_eur: 0.004275 },
  target: { type: 'weather', params: {} },
  added_at: ADDED_NOW,
};

const EVENT: ServerFeedCard = {
  kind: 'event',
  item_key: 'ev-team-review:2026-12-14T13:00:00+00:00',
  variant: null,
  occurred_at: '2026-12-14T13:00:00Z',
  title: 'Team review',
  excerpt: 'Room 4, second floor',
  facts: [
    {
      label_key: 'event',
      values: {
        start: '2026-12-14T13:00:00+00:00',
        end: '2026-12-14T14:00:00+00:00',
        all_day: false,
      },
    },
  ],
  illustration: null,
  links: [],
  cost: null,
  target: {
    type: 'calendar_event',
    params: {
      id: 'ev-team-review',
      calendar_id: 'primary',
      start_at: '2026-12-14T13:00:00+00:00',
    },
  },
  added_at: ADDED_NOW,
};

const NEWS: ServerFeedCard = {
  kind: 'news',
  item_key: '7d4e2b10-9a3c-4c55-8e21-0b6f5a2d9c31', // gitleaks:allow
  variant: null,
  occurred_at: '2026-12-14T06:10:00Z',
  title: 'Night trains return on three European routes',
  excerpt:
    'Operators confirm new sleeper services from spring, with a long list of stops announced for the first season.',
  facts: [{ label_key: 'news', values: { source: 'Rail Daily', category: 'economy' } }],
  illustration: {
    type: 'news',
    url: null,
    data: {
      ref: {
        article_id: '7d4e2b10-9a3c-4c55-8e21-0b6f5a2d9c31',
        revision_id: '0e9a7c55-3b1d-4f20-a6c4-2d8e1f0b7a92',
        saved_id: null,
      },
      available: false,
    },
  },
  links: [],
  cost: null,
  target: {
    type: 'news_article',
    params: {
      article_id: '7d4e2b10-9a3c-4c55-8e21-0b6f5a2d9c31',
      revision_id: '0e9a7c55-3b1d-4f20-a6c4-2d8e1f0b7a92',
    },
  },
  added_at: ADDED_EARLIER,
};

const INITIATIVE: ServerFeedCard = {
  kind: 'initiative',
  item_key: '3a91c6f2-8b4d-4e7a-9c15-5f2e0d7b8a46', // gitleaks:allow
  variant: null,
  occurred_at: '2026-12-14T07:20:00Z',
  title: 'Your train leaves earlier tomorrow',
  excerpt: 'The 8:12 now leaves at 8:02: you may want to set your alarm ten minutes earlier.',
  facts: [],
  illustration: null,
  links: [],
  cost: null,
  target: null,
  added_at: ADDED_EARLIER,
};

const HEALTH: ServerFeedCard = {
  kind: 'health',
  item_key: 'day:2026-12-12',
  variant: null,
  occurred_at: '2026-12-11T23:00:00Z',
  title: '',
  excerpt: null,
  facts: [
    {
      label_key: 'health_day',
      values: { date: '2026-12-12', steps: 8421, heart_rate: 68.4, steps_vs_previous_pct: 12 },
    },
  ],
  illustration: {
    type: 'health_series',
    url: null,
    data: {
      focus: '2026-12-12',
      days: [
        { date: '2026-12-06', steps: 6120, heart_rate: 70.1 },
        { date: '2026-12-07', steps: 9800, heart_rate: 67.9 },
        { date: '2026-12-08', steps: 7400, heart_rate: 69.2 },
        { date: '2026-12-09', steps: 5300, heart_rate: 71.0 },
        { date: '2026-12-10', steps: 7700, heart_rate: 68.8 },
        { date: '2026-12-11', steps: 7500, heart_rate: 69.5 },
        { date: '2026-12-12', steps: 8421, heart_rate: 68.4 },
      ],
    },
  },
  links: [],
  cost: null,
  target: { type: 'health', params: {} },
  added_at: ADDED_YESTERDAY,
};

/** The feed's cards in the server's order: added last first, the kinds of one update mixed. */
export const FEED_CARDS: readonly ServerFeedCard[] = [
  MAIL,
  WEATHER,
  EVENT,
  NEWS,
  INITIATIVE,
  HEALTH,
];

/** What each source answered: SMS could not be read, the streaming catalogue is not ready. */
const TOTALS = [
  { kind: 'email', status: 'used', total: 1, truncated: false, note: null },
  { kind: 'event', status: 'used', total: 1, truncated: false, note: null },
  { kind: 'sms', status: 'unavailable', total: null, truncated: false, note: null },
  { kind: 'weather', status: 'used', total: 1, truncated: false, note: null },
  { kind: 'stream', status: 'empty', total: 0, truncated: false, note: 'preparing' },
  { kind: 'news', status: 'used', total: 1, truncated: false, note: null },
  { kind: 'health', status: 'used', total: 1, truncated: false, note: null },
  { kind: 'initiative', status: 'used', total: 1, truncated: false, note: null },
];

export interface FeedApiState {
  /** `kind:item_key` of every card removed, in order. */
  dismissed: string[];
  /** `kind:item_key` of every card put back, in order. */
  restored: string[];
  /** How many forced updates were asked. */
  refreshes: number;
  /** The settings each PUT asked. */
  saved: Record<string, unknown>[];
  /** The `up_to` each `seen` told. */
  seen: string[];
  /** Cards an update added since, newest first: every later answer opens with them. */
  arrived: ServerFeedCard[];
  /** While set, a read of the feed waits for it: the server is slow to answer. */
  held: Promise<void> | null;
  /** How many reads of the feed the page sent. */
  reads: number;
}

function keyOf(body: { kind: string; item_key: string }): string {
  return `${body.kind}:${body.item_key}`;
}

/**
 * The feed's routes for one journey, and what the journey asked of them.
 *
 * @param options.seenAt - When the newest card already seen was added (the « last visit »).
 */
export function feedApi({ seenAt = '2026-12-14T08:00:00Z' }: { seenAt?: string | null } = {}): {
  routes: MockRoute[];
  state: FeedApiState;
} {
  const state: FeedApiState = {
    dismissed: [],
    restored: [],
    refreshes: 0,
    saved: [],
    seen: [],
    arrived: [],
    held: null,
    reads: 0,
  };
  let builtAt = FEED_BUILT_AT;
  const preferences = {
    refresh_minutes: 60,
    depth_days: 14,
    hidden_kinds: [] as string[],
    seen_at: seenAt,
    // Every kind, as the server completes it: the defaults until the person chooses.
    grounds: Object.fromEntries(
      [
        'email',
        'event',
        'task',
        'sms',
        'reminder',
        'birthday',
        'weather',
        'tv',
        'cinema',
        'stream',
        'news',
        'meeting',
        'workboard',
        'health',
        'initiative',
        'discussion',
        'interest',
        'routine',
        'peer_message',
        'peer_share',
      ].map(kind => [
        kind,
        kind === 'initiative' || kind === 'reminder'
          ? 'red'
          : kind === 'discussion'
            ? 'blue'
            : 'none',
      ])
    ) as Record<string, string>,
  };
  const removed = new Set<string>();
  const answer = () => ({
    cards: [...state.arrived, ...FEED_CARDS].filter(card => !removed.has(keyOf(card))),
    totals: TOTALS,
    built_at: builtAt,
    next_refresh_at: new Date(Date.parse(builtAt) + 60 * 60_000).toISOString(),
    seen_at: preferences.seen_at,
    refresh_minutes: preferences.refresh_minutes,
    depth_days: preferences.depth_days,
    cut: false,
    grounds: preferences.grounds,
  });
  const routes: MockRoute[] = [
    {
      url: '**/api/v1/config',
      json: {
        sse: { heartbeat_interval_seconds: 30 },
        rate_limits: { enabled: false, per_minute: 60, burst: 10 },
        i18n: { supported_languages: ['en', 'fr', 'de', 'es', 'it', 'zh'], default_language: 'en' },
        // As a server offering Streaming publishes it: Media is on (its page prepares the catalogue).
        features: {
          feed_enabled: true,
          news_enabled: true,
          workbench_enabled: true,
          media_enabled: true,
        },
        capabilities: {
          feed: { enabled: true, family: 'media' },
          workbench: { enabled: true, family: 'work' },
          media: { enabled: true, family: 'media' },
        },
        api_version: 'v1',
      },
    },
    {
      url: '**/api/v1/feed',
      method: 'GET',
      handler: async (route, signal) => {
        state.reads += 1;
        const held = state.held;
        if (held && !(await waitForMockGate(held, signal))) return;
        await route.fulfill({ json: answer() });
      },
    },
    {
      url: '**/api/v1/feed/refresh',
      method: 'POST',
      handler: async route => {
        state.refreshes += 1;
        if (state.refreshes > 1) {
          await route.fulfill({ status: 429, json: { detail: 'Rate limit exceeded' } });
          return;
        }
        builtAt = '2026-12-14T09:05:00Z';
        await route.fulfill({ json: answer() });
      },
    },
    {
      url: '**/api/v1/feed/entries/dismiss',
      method: 'POST',
      handler: async route => {
        const key = keyOf(route.request().postDataJSON() as { kind: string; item_key: string });
        state.dismissed.push(key);
        removed.add(key);
        await route.fulfill({ status: 204, body: '' });
      },
    },
    {
      url: '**/api/v1/feed/entries/restore',
      method: 'POST',
      handler: async route => {
        const key = keyOf(route.request().postDataJSON() as { kind: string; item_key: string });
        state.restored.push(key);
        removed.delete(key);
        await route.fulfill({ status: 204, body: '' });
      },
    },
    {
      url: '**/api/v1/feed/dismissed',
      method: 'GET',
      handler: route =>
        route.fulfill({ json: { cards: FEED_CARDS.filter(card => removed.has(keyOf(card))) } }),
    },
    {
      url: '**/api/v1/feed/preferences',
      handler: async route => {
        if (route.request().method() === 'PUT') {
          const change = route.request().postDataJSON() as Record<string, unknown>;
          state.saved.push(change);
          // The server merges a ground change over the others.
          const { grounds, ...rest } = change as { grounds?: Record<string, string> };
          Object.assign(preferences, rest);
          if (grounds) preferences.grounds = { ...preferences.grounds, ...grounds };
        }
        await route.fulfill({ json: preferences });
      },
    },
    {
      url: '**/api/v1/feed/seen',
      method: 'POST',
      handler: async route => {
        state.seen.push((route.request().postDataJSON() as { up_to: string }).up_to);
        await route.fulfill({ status: 204, body: '' });
      },
    },
  ];
  return { routes, state };
}
