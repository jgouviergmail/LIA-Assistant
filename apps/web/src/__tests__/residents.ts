/**
 * What the server answers of the accounts a model lives in, for the tests of their screens:
 * one account's row, one session of its journal, and what `/config` publishes of the
 * capability — the deployment's ceiling, and the operator's switch over it.
 */
import type { AppConfig } from '@/hooks/useAppConfig';
import type { ResidentAdminRow, ResidentSessionRow } from '@/types/residents';

/** One declared account, resting. */
export function residentRow(id: string, over: Partial<ResidentAdminRow> = {}): ResidentAdminRow {
  return {
    user_id: id,
    email: `${id}@example.com`,
    full_name: id,
    enabled: true,
    state: 'asleep',
    paused_at: null,
    pause_note: null,
    next_wake_at: '2026-12-25T08:05:00Z',
    wake_trigger: null,
    sessions_today: 2,
    last_ending: 'rested',
    last_ended_at: '2026-12-25T06:00:00Z',
    cycle_cost_eur: '1.20',
    own_model_cost_eur: '0.80',
    ...over,
  };
}

/** One session that ended as sessions do. */
export function residentSession(
  id: string,
  over: Partial<ResidentSessionRow> = {}
): ResidentSessionRow {
  return {
    id,
    trigger: 'clock',
    started_at: '2026-12-25T05:54:48Z',
    ended_at: '2026-12-25T06:00:00Z',
    ending: 'rested',
    steps: 12,
    turns: 3,
    cards: 1,
    ...over,
  };
}

/** The layout's configuration: whether the deployment has such accounts, and lets them run. */
export function residentConfig(mounted: boolean, offered = true): AppConfig {
  return {
    sse: { heartbeat_interval_seconds: 15 },
    rate_limits: { enabled: false, per_minute: 60, burst: 10 },
    i18n: { supported_languages: ['en'], default_language: 'en' },
    features: {
      tool_approval_enabled: true,
      attachments_enabled: true,
      rag_spaces_enabled: true,
      rag_spaces_embedding_model: 'model',
      journals_enabled: true,
      resident_enabled: mounted,
    },
    capabilities: { resident: { enabled: mounted && offered, family: 'work' } },
    api_version: '1',
  };
}
