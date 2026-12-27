/**
 * A server with accounts a model lives in, for the journeys of their screens (spec 2026-12-22).
 *
 * It keeps its accounts as the real one does: an act changes the account's row, and its answer
 * alone says so; a session's journal is served a page at a time beside its exact total. Every
 * instant is written from the suite's present.
 */
import { readFileSync } from 'node:fs';
import path from 'node:path';

import type { Route } from '@playwright/test';

import { residentRow, residentSession } from '../../src/__tests__/residents';
import type { AdminUserSwitch } from '../../src/components/settings/admin-users/columns';
import type { AdminUserRow } from '../../src/components/settings/AdminUsersSection';
import type { ResidentAdminRow, ResidentSessionRow } from '../../src/types/residents';
import type { MockRoute } from './api-mock';
import { appConfig } from './app-config';
import { e2eIso, suiteIso } from './clock';

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;

/** The account's language, as the server spells it. */
export const READING_LANGUAGES = ['de', 'en', 'es', 'fr', 'it', 'zh-CN'] as const;

/** The same language in an address and in the locales' folder. */
export const routeLanguage = (language: string) => (language === 'zh-CN' ? 'zh' : language);

/**
 * The sentences a reader of this language sees, read from the file the page renders from.
 *
 * @param language - The account's language.
 * @returns What a key says once its values are in place; a key with no sentence is refused.
 */
export function wordsOf(
  language: string
): (key: string, values?: Record<string, string | number>) => string {
  const file = path.join(__dirname, '../../locales', routeLanguage(language), 'translation.json');
  const dictionary: unknown = JSON.parse(readFileSync(file, 'utf8'));
  return (key, values = {}) => {
    let said: unknown = dictionary;
    for (const part of key.split('.')) {
      said = said && typeof said === 'object' ? (said as Record<string, unknown>)[part] : undefined;
    }
    if (typeof said !== 'string') throw new Error(`No sentence for ${key} (${language})`);
    return said.replace(/{{(\w+)}}/g, (_, name: string) => {
      if (!(name in values)) throw new Error(`${key} needs « ${name} »`);
      return String(values[name]);
    });
  };
}

const ADA = '11111111-1111-4111-8111-111111111111';
const BRUNO = '22222222-2222-4222-8222-222222222222';
const CHLOE = '33333333-3333-4333-8333-333333333333';
const DARIO = '44444444-4444-4444-8444-444444444444';
const ELSA = '55555555-5555-4555-8555-555555555555';

/** One account in each state, one of them with the longest names a card may meet. */
export function residentsOfEveryState(): ResidentAdminRow[] {
  return [
    residentRow(ADA, {
      email: 'ada@example.org',
      full_name: 'Ada',
      next_wake_at: e2eIso(25 * MINUTE),
      sessions_today: 3,
      last_ended_at: e2eIso(-35 * MINUTE),
      cycle_cost_eur: '1.204300',
      own_model_cost_eur: '0.801200',
    }),
    residentRow(BRUNO, {
      email: 'bruno@example.org',
      full_name: 'Bruno',
      state: 'in_session',
      next_wake_at: null,
      last_ending: 'step_cap',
      last_ended_at: e2eIso(-3 * HOUR),
    }),
    residentRow(CHLOE, {
      email: 'chloe.schwarzenberger-oberhauser@verwaltung.example.org',
      full_name: 'Chloé Schwarzenberger-Oberhauser',
      state: 'paused',
      paused_at: e2eIso(-2 * HOUR),
      pause_note: 'Trop de messages envoyés ce matin.\nÀ reprendre après la réunion.',
      next_wake_at: e2eIso(2 * HOUR),
      last_ending: 'stopped',
      last_ended_at: e2eIso(-2 * HOUR),
    }),
    residentRow(DARIO, {
      email: 'dario@example.org',
      full_name: 'Dario',
      state: 'blocked',
      wake_trigger: 'arrival',
      last_ending: 'quota_blocked',
      last_ended_at: e2eIso(-5 * HOUR),
      cycle_cost_eur: '10.000000',
      own_model_cost_eur: '9.120000',
    }),
    residentRow(ELSA, {
      email: 'elsa@example.org',
      full_name: null,
      enabled: false,
      state: 'off',
      next_wake_at: null,
      sessions_today: 0,
      last_ending: 'abandoned',
      last_ended_at: e2eIso(-26 * HOUR),
      cycle_cost_eur: '0.000000',
      own_model_cost_eur: '0.000000',
    }),
  ];
}

/** Twelve sessions, newest first: two pages of the journal, every shape of an ending. */
function journal(): ResidentSessionRow[] {
  const endings = ['rested', 'step_cap', 'no_gesture', 'refused', 'truncated', 'failed'] as const;
  const triggers = ['clock', 'arrival', 'mail', 'manual', 'birth'] as const;
  return Array.from({ length: 12 }, (_, index) => {
    const started = -(index + 1) * HOUR;
    return residentSession(`session-${index}`, {
      trigger: triggers[index % triggers.length],
      started_at: e2eIso(started),
      ended_at: e2eIso(started + 5 * MINUTE + 12_000),
      ending: endings[index % endings.length],
      steps: 12 - index,
    });
  });
}

/** What reached the server, in order: which act, on whom, carrying what. */
interface Sent {
  act: string;
  id: string;
  body: unknown;
}

export interface ResidentServer {
  routes: MockRoute[];
  sent: Sent[];
}

/**
 * The administration's routes over these accounts.
 *
 * @param rows - The accounts declared when the journey begins.
 * @param offered - Whether the operator lets sessions start.
 */
export function residentServer(rows: ResidentAdminRow[], offered = true): ResidentServer {
  const accounts = new Map(rows.map(row => [row.user_id, row]));
  const sent: Sent[] = [];
  const json = (route: Route, body: unknown) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(body),
    });

  const applied = (row: ResidentAdminRow, act: string, body: unknown): ResidentAdminRow => {
    const carried = (body ?? {}) as { enabled?: boolean; note?: string | null };
    if (act === 'pause') {
      return {
        ...row,
        state: 'paused',
        paused_at: suiteIso(),
        pause_note: carried.note ?? null,
      };
    }
    if (act === 'resume') return { ...row, state: 'asleep', paused_at: null, pause_note: null };
    if (act === 'wake') return { ...row, next_wake_at: suiteIso(), wake_trigger: 'manual' };
    return carried.enabled
      ? { ...row, enabled: true, state: 'asleep', next_wake_at: suiteIso(), wake_trigger: 'birth' }
      : { ...row, enabled: false, state: 'off', next_wake_at: null, wake_trigger: null };
  };

  const act = async (route: Route) => {
    const [, id, name = 'switch'] =
      /\/residents\/admin\/([^/?]+)(?:\/(\w+))?/.exec(route.request().url()) ?? [];
    const body: unknown = route.request().postDataJSON();
    sent.push({ act: name, id, body });
    const held =
      accounts.get(id) ??
      residentRow(id, {
        email: userRows().find(user => user.id === id)?.email,
        full_name: null,
        sessions_today: 0,
        last_ending: null,
        last_ended_at: null,
        cycle_cost_eur: '0',
        own_model_cost_eur: '0',
      });
    const row = applied(held, name, body);
    accounts.set(id, row);
    await json(route, row);
  };

  const sessions = async (route: Route) => {
    const asked = new URL(route.request().url()).searchParams;
    const page = Number(asked.get('page'));
    const size = Number(asked.get('page_size'));
    const all = journal();
    await json(route, {
      items: all.slice((page - 1) * size, page * size),
      total: all.length,
      page,
      page_size: size,
    });
  };

  return {
    sent,
    routes: [
      {
        url: '**/api/v1/config',
        json: {
          ...appConfig,
          features: { ...appConfig.features, resident_enabled: true },
          capabilities: { resident: { enabled: offered, family: 'work' } },
        },
      },
      // The administrator's own account: a person's.
      { url: '**/api/v1/residents/me', json: { lived_in: false } },
      {
        url: '**/api/v1/residents/admin',
        method: 'GET',
        handler: route => json(route, { items: [...accounts.values()], total: accounts.size }),
      },
      { url: /\/api\/v1\/residents\/admin\/[^/?]+$/, method: 'PUT', handler: act },
      {
        url: /\/api\/v1\/residents\/admin\/[^/?]+\/(pause|resume|wake)$/,
        method: 'POST',
        handler: act,
      },
      { url: /\/api\/v1\/residents\/admin\/[^/?]+\/sessions\?/, method: 'GET', handler: sessions },
      {
        url: /\/api\/v1\/users\/admin\/search\?/,
        handler: route =>
          json(route, {
            users: userRows(),
            total: userRows().length,
            page: 1,
            page_size: 20,
            total_pages: 1,
          }),
      },
    ],
  };
}

const SWITCHES_OFF: Record<AdminUserSwitch, boolean> = {
  memory_enabled: false,
  exchange_history_enabled: false,
  psyche_enabled: false,
  psyche_display_avatar: false,
  habits_enabled: false,
  journals_enabled: false,
  journal_consolidation_enabled: false,
  journal_consolidation_with_history: false,
  voice_enabled: false,
  speaking_avatar_enabled: false,
  voice_mode_enabled: false,
  phone_rich_context_enabled: false,
  writing_style_enabled: false,
  heartbeat_enabled: false,
  interests_enabled: false,
  relation_debrief_enabled: false,
  image_generation_enabled: false,
  image_generation_prompt_enhancement: false,
  discovery_enabled: false,
  peer_email_visible: false,
  use_last_known_location: false,
  login_notifications_enabled: false,
  health_metrics_agents_enabled: false,
  tokens_display_enabled: false,
  debug_panel_enabled: false,
};

function userRow(id: string, email: string, over: Partial<AdminUserRow> = {}): AdminUserRow {
  return {
    ...SWITCHES_OFF,
    id,
    email,
    full_name: null,
    is_active: true,
    is_verified: true,
    is_superuser: false,
    created_at: '2026-02-03T10:00:00Z',
    language: 'fr',
    personality_id: null,
    last_login: null,
    last_message_at: null,
    total_messages: 120,
    total_tokens: 450_000,
    tokens_in: 300_000,
    tokens_out: 100_000,
    tokens_cache: 50_000,
    total_cost_eur: 12.5,
    total_google_api_requests: 40,
    cycle_messages: 12,
    cycle_tokens: 45_000,
    cycle_google_api_requests: 4,
    cycle_cost_eur: 1.25,
    active_connectors_count: 3,
    memories_count: 12,
    interests_count: 2,
    skills_count: 1,
    mcp_servers_count: 0,
    scheduled_actions_count: 4,
    rag_spaces_count: 1,
    is_usage_blocked: false,
    deleted_at: null,
    is_deleted: false,
    ...over,
  };
}

/** The accounts of the users' table: a person's, one a model may live in, an administrator's. */
function userRows(): AdminUserRow[] {
  return [
    userRow(ADA, 'ada@example.org', { full_name: 'Ada' }),
    userRow('66666666-6666-4666-8666-666666666666', 'fanny@example.org', { full_name: 'Fanny' }),
    userRow('77777777-7777-4777-8777-777777777777', 'root@example.org', {
      full_name: 'Root',
      is_superuser: true,
    }),
  ];
}
