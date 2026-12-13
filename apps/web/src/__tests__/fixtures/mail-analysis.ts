/**
 * The inbox analysis' API payloads, built for a test: a row, the counts, a panel.
 *
 * Each builder takes the fields a test cares about and returns the whole declared type.
 */
import type {
  MailAnalysisCounts,
  MailAnalysisPanel,
  MailAnalysisRow,
  MailCategory,
} from '@/types/mail-analysis';

/** The instant the tests stand at (a Tuesday, in UTC). */
export const ANALYSIS_NOW = new Date('2026-11-24T10:00:00Z');

export function mailAnalysisRowFixture(overrides: Partial<MailAnalysisRow> = {}): MailAnalysisRow {
  return {
    id: 'row-1',
    message_id: 'm-1',
    thread_id: 't-1',
    received_at: '2026-11-24T09:14:00Z',
    sender_name: 'Claire Martin',
    sender_address: 'claire@example.com',
    subject: 'Budget meeting on Thursday?',
    status: 'ready',
    category: 'urgent',
    corrected: false,
    nature: 'action',
    priority: 'urgent',
    deadline_on: null,
    event_start: null,
    event_on: null,
    event_was_at: null,
    event_was_on: null,
    summary: 'Claire asks you to confirm the budget meeting before Wednesday noon.',
    briefed: true,
    needs: ['reply'],
    items: [],
    proposals: [{ kind: 'reply', record: null, item: null }],
    bill: null,
    in_the_way: [],
    sender_kind: 'contact',
    sender_contact_name: 'Claire Martin',
    answered_at: null,
    error_code: null,
    label: null,
    ...overrides,
  };
}

export function mailAnalysisCountsFixture(
  byCategory: Partial<Record<MailCategory, number>> = {},
  rest: Partial<Omit<MailAnalysisCounts, 'by_category' | 'total'>> = {}
): MailAnalysisCounts {
  const by_category: Record<MailCategory, number> = {
    urgent: 0,
    action: 0,
    important: 0,
    information: 0,
    billing: 0,
    noise: 0,
    ...byCategory,
  };
  const pending = rest.pending ?? 0;
  const failed = rest.failed ?? 0;
  const unjudged = rest.unjudged ?? 0;
  const judged = Object.values(by_category).reduce((sum, count) => sum + count, 0);
  return { by_category, pending, failed, unjudged, total: judged + pending + failed + unjudged };
}

export function mailAnalysisPanelFixture(
  overrides: Partial<MailAnalysisPanel> = {}
): MailAnalysisPanel {
  const rows = overrides.rows ?? [mailAnalysisRowFixture()];
  return {
    available: true,
    enabled: true,
    since_on: '2026-11-24',
    whole_inbox: false,
    attachment_text_enabled: true,
    paused: false,
    stopped: false,
    mailbox: 'connected',
    read: {
      synced_at: '2026-11-24T09:16:00Z',
      requested_at: '2026-11-24T09:15:00Z',
      failures: 0,
      error_code: null,
      more_to_read: false,
    },
    today: { mails: 46, cost_eur: 0.009 },
    under_way: 0,
    counts: mailAnalysisCountsFixture({ urgent: 1 }),
    rows,
    matching: rows.length,
    limit: 25,
    offset: 0,
    tracked_max: 1000,
    ...overrides,
  };
}
