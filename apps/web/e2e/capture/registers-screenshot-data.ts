/**
 * The transparency registers (ADR-263) in the public campaign: what LIA did over two days, each
 * act with its outcome and who set it in motion — the person, a routine, or LIA's own
 * initiative — and the integrity seal over the record. Fictional, typed by the API's contract.
 */
import type { EffectEntry, EffectPage } from '../../src/types/effects';
import type { LandingProofRoute } from './landing-proof-data';

export const REGISTERS_NAMES = ['registers'] as const;

/** The mirror of `ChainSeal` (`useChainSeal`): the isolated capture compile has no React. */
interface ChainSeal {
  sealing_enabled: boolean;
  entries: number;
  sealed_until: string | null;
  pending: number;
}

type Act = [
  string,
  Record<string, string | number>,
  string,
  EffectEntry['status'],
  EffectEntry['source'],
  string,
  string | null,
  number | null,
];

/**
 * The label, its values, the capability, outcome, source, instant, approval, and how long the
 * act took (none while it waits): a light switches in a breath, a document takes seconds.
 */
const ACTS: Act[] = [
  [
    'effects.labels.draft.email_reply_named',
    { recipient: 'Studio North', target: 'Supplier delivery — updated schedule' },
    'reply_email_tool',
    'succeeded',
    'user',
    '2026-10-12T07:26:00Z',
    'confirmed',
    1840,
  ],
  [
    'effects.labels.draft.event',
    { target: 'Check-up with Dr. Lemaire' },
    'create_event_tool',
    'succeeded',
    'user',
    '2026-10-12T07:18:00Z',
    'confirmed',
    1310,
  ],
  [
    'effects.labels.proactive_notification',
    { kind: 'moment' },
    'proactive_notification',
    'succeeded',
    'proactive',
    '2026-10-12T07:20:00Z',
    null,
    640,
  ],
  [
    'effects.labels.create_reminder_tool',
    { target: 'Bring the notebook to the design review' },
    'create_reminder_tool',
    'succeeded',
    'user',
    '2026-10-12T07:05:00Z',
    null,
    420,
  ],
  [
    'effects.labels.organize_emails_tool',
    { count: 6 },
    'organize_emails_tool',
    'waiting',
    'scheduled',
    '2026-10-12T06:00:00Z',
    null,
    null,
  ],
  [
    'effects.labels.activate_hue_scene_tool',
    { target: 'Focus' },
    'activate_hue_scene_tool',
    'succeeded',
    'user',
    '2026-10-12T06:55:00Z',
    null,
    290,
  ],
  [
    'effects.labels.generate_document',
    { target: 'Atlas launch review.docx' },
    'generate_document',
    'succeeded',
    'user',
    '2026-10-11T17:40:00Z',
    null,
    6420,
  ],
  [
    'effects.labels.draft.email',
    { recipient: 'Morgan Demo' },
    'send_email_tool',
    'refused',
    'user',
    '2026-10-11T16:12:00Z',
    'cancelled',
    0,
  ],
  [
    'effects.labels.draft.task',
    { target: 'Confirm the supplier delivery date' },
    'create_task_tool',
    'succeeded',
    'user',
    '2026-10-11T16:05:00Z',
    'confirmed',
    760,
  ],
  [
    'effects.labels.update_watchlist_tool_kept_named',
    { target: 'The Long Way Home' },
    'update_watchlist_tool',
    'succeeded',
    'user',
    '2026-10-11T15:30:00Z',
    null,
    350,
  ],
];

const entries: EffectEntry[] = [...ACTS]
  .sort((left, right) => Date.parse(right[5]) - Date.parse(left[5]))
  .map(
    ([label_key, values, tool_name, status, source, claimed_at, approval_kind, took], index) => ({
      id: `00000000-0000-4000-8000-0000000000d${index}`,
      label_key,
      values,
      tool_name,
      mutation_policy: source === 'proactive' ? 'direct' : 'confirm',
      status,
      source,
      execution_mode: 'pipeline',
      approval_kind,
      // ADR-418: the words of the person's message that waived the card; none here.
      approval_words: null,
      error_code: status === 'refused' ? 'user_cancelled' : null,
      claimed_at,
      closed_at: took === null ? null : new Date(Date.parse(claimed_at) + took).toISOString(),
    })
  );

export const REGISTERS_PAGE: EffectPage = { entries, total: 48, limit: 20, offset: 0 };

const SEAL: ChainSeal = {
  sealing_enabled: true,
  entries: 1204,
  sealed_until: '2026-10-12T07:00:00Z',
  pending: 3,
};

export function registersScreenshotRoutes(): LandingProofRoute[] {
  return [
    { url: { regex: '\\/api\\/v1\\/effects\\/journal(?:\\?.*)?$' }, json: REGISTERS_PAGE },
    { url: '**/api/v1/effects/chain/status', json: SEAL },
  ];
}
