/**
 * The SMS of the instance the gallery shows: two days received on Alex's iPhone and relayed to
 * LIA, and three sent from LIA — one written by Alex, one LIA's confirmed card handed to the
 * iPhone, read as « Handed to your iPhone » and never « sent » (ADR-394). Every surface that
 * reads them (the « My SMS » page, the home card, the hub) reads these, so no picture
 * contradicts another.
 *
 * Fictional: the numbers are in the range ARCEP reserves for fiction (06 39 98), the businesses
 * are invented. The SMS read models live beside account-bound hooks; the isolated capture
 * compile has no React, so the mirrors below hold the exact wire fields the page reads
 * (`src/types/sms.ts`), as `e2e/smoke/sms-*.spec.ts` do.
 */
import type { MockRoute } from '../fixtures/api-mock';

export const SMS_NAMES = ['sms'] as const;

type Direction = 'in' | 'out';
type IdentitySource = 'contact' | 'relation' | 'raw';

interface SmsMessage {
  id: string;
  direction: Direction;
  sender: string;
  display_name: string;
  identity_source: IdentitySource;
  identity_state: string;
  relation_key: string | null;
  body: string;
  received_at: string;
  date_kind: string;
  origin: string;
  state: 'emailed' | null;
  author: 'person' | 'assistant' | null;
  in_reply_to_id: string | null;
  error_code: string | null;
}
interface SmsSender {
  id: string;
  sender: string;
  display_name: string;
  identity_source: IdentitySource;
  identity_state: string;
  relation_key: string | null;
  total: number;
  latest_at: string;
  senders: string[];
  latest_direction: Direction;
  grouped: boolean;
}

/** Who writes, as the archive resolves them: a contact, or a business's own sender name. */
const PEOPLE = {
  camille: { line: '+33639980012', name: 'Camille Demo', source: 'contact' },
  sam: { line: '+33639980045', name: 'Sam Demo', source: 'contact' },
  morgan: { line: '+33639980078', name: 'Morgan Demo', source: 'contact' },
  dentist: { line: 'LemaireDent', name: 'LemaireDent', source: 'raw' },
  garage: { line: 'GarageMrtn', name: 'GarageMrtn', source: 'raw' },
} as const;
type Who = keyof typeof PEOPLE;

const id = (index: number) => `00000000-0000-4000-8000-0000000005${String(index).padStart(2, '0')}`;

function sms(
  index: number,
  who: Who,
  direction: Direction,
  at: string,
  body: string,
  author: SmsMessage['author'] = null
): SmsMessage {
  const person = PEOPLE[who];
  const known = person.source !== 'raw';
  return {
    id: id(index),
    direction,
    sender: person.line,
    display_name: person.name,
    identity_source: person.source,
    identity_state: known ? 'resolved' : 'unresolved',
    relation_key: known ? who : null,
    body,
    received_at: at,
    // What arrived carries the iPhone's own date; what LIA handed over, the moment it did.
    date_kind: direction === 'in' ? 'received' : 'captured',
    origin: direction === 'in' ? 'iphone' : 'lia',
    state: direction === 'out' ? 'emailed' : null,
    author: direction === 'out' ? (author ?? 'person') : null,
    in_reply_to_id: null,
    error_code: null,
  };
}

/** Newest first, as the server pages them. */
const MESSAGES: SmsMessage[] = [
  sms(
    1,
    'camille',
    'in',
    '2026-10-12T07:12:00Z',
    'Running ten minutes late for the review — start without me, I’ll read the prototype notes on the way.'
  ),
  sms(
    2,
    'sam',
    'out',
    '2026-10-12T06:58:00Z',
    'Happy birthday Sam! See you at ten — the coffee is on me.',
    'assistant'
  ),
  sms(
    3,
    'dentist',
    'in',
    '2026-10-12T06:40:00Z',
    'Reminder: your check-up with Dr Lemaire is on Wednesday 14 October at 08:30. Reply YES to confirm.'
  ),
  sms(
    4,
    'morgan',
    'in',
    '2026-10-12T05:48:00Z',
    'Printed the three questions for the review. Can you bring the annotated prototype?'
  ),
  sms(
    5,
    'garage',
    'in',
    '2026-10-11T16:05:00Z',
    'Your car is ready: winter service done, tyres checked. Pick-up Monday from 08:00 to 19:00.'
  ),
  sms(6, 'camille', 'out', '2026-10-11T15:52:00Z', 'Count me in — I’ll bring the camera.'),
  sms(
    7,
    'camille',
    'in',
    '2026-10-11T15:40:00Z',
    'Are you in for the photography workshop on Saturday? Two places left.'
  ),
  sms(8, 'sam', 'in', '2026-10-11T10:15:00Z', 'Thanks for the notes. All clear for Monday.'),
];

/** Older than the archive's first page: what a thread holds beyond it. */
const OLDER: SmsMessage[] = [
  sms(9, 'morgan', 'out', '2026-10-09T16:12:00Z', 'Yes — I’ll call them before the review.'),
  sms(
    10,
    'morgan',
    'in',
    '2026-10-09T16:05:00Z',
    'Studio North is still silent on the date. Shall we ask them together on Monday?'
  ),
];

/** The archive holds more than its first page: the older ones come below, on demand. */
const ARCHIVE_TOTAL = 214;
const AS_OF = '2026-10-12T07:25:00Z';

const PAGE = {
  items: MESSAGES,
  total: ARCHIVE_TOTAL,
  revision: 3,
  as_of: AS_OF,
  next_cursor: 'older',
};

/** How many SMS the archive holds with Morgan, the relationship card's count. */
const MORGAN_TOTAL = 38;

/**
 * A relationship's SMS as its card reads them: the newest of that person's thread, from the
 * same archive the « My SMS » page pages through.
 */
export function relationSms(who: Who) {
  const line = PEOPLE[who].line;
  const sms = [...MESSAGES, ...OLDER].filter(message => message.sender === line);
  if (who !== 'morgan') throw new Error(`Only Morgan's thread is counted: ${who}`);
  return { sms, sms_total: MORGAN_TOTAL, sms_available: true };
}

function thread(who: Who, total: number): SmsSender {
  const person = PEOPLE[who];
  const latest = MESSAGES.find(message => message.sender === person.line);
  if (!latest) throw new Error(`No SMS for ${who}`);
  const known = person.source !== 'raw';
  return {
    id: `00000000-0000-4000-8000-0000000006${String(Object.keys(PEOPLE).indexOf(who)).padStart(2, '0')}`,
    sender: person.line,
    display_name: person.name,
    identity_source: person.source,
    identity_state: known ? 'resolved' : 'unresolved',
    relation_key: known ? who : null,
    total,
    latest_at: latest.received_at,
    senders: [person.line],
    latest_direction: latest.direction,
    grouped: true,
  };
}

const SENDERS = {
  items: [
    thread('camille', 64),
    thread('sam', 41),
    thread('dentist', 6),
    thread('morgan', MORGAN_TOTAL),
    thread('garage', 9),
  ],
  total: 5,
  revision: 3,
  as_of: AS_OF,
  next_cursor: null,
};

/** Sending is set up: Alex's own mailbox carries each command, the iPhone's Shortcut sends. */
const SENDING = {
  offered: true,
  enabled: true,
  assistant_reads: true,
  connector: 'ready',
  provider: 'google',
  address: 'alex@example.test',
  destination: 'alex@example.test',
  destination_custom: false,
  destination_pending: null,
  destination_pending_until: null,
  destination_code_length: 6,
  destination_changed: false,
  has_code: true,
  sent_today: 1,
  failed_today: 0,
  uncertain_today: 0,
  region: 'FR',
  max_recipients: 10,
  max_body_chars: 1000,
  recipient_query_min_chars: 2,
};

const SETTINGS = {
  preferences: { ingestion_enabled: true, assistant_enabled: true, push_enabled: true },
  usage: {
    message_count: ARCHIVE_TOTAL,
    receipt_count: ARCHIVE_TOTAL,
    logical_bytes: 96_512,
    max_logical_bytes: 52_428_800,
    max_receipts: 20_000,
    last_received_at: MESSAGES[0].received_at,
  },
  device_deliveries: { pending: 0, sending: 0, sent: 3, failed: 0, unknown: 0, cancelled: 0 },
};

export function smsScreenshotRoutes(): MockRoute[] {
  return [
    { url: '**/api/v1/sms/sending', json: SENDING },
    { url: '**/api/v1/sms/settings', json: SETTINGS },
    { url: '**/api/v1/sms/search', json: PAGE },
    { url: '**/api/v1/sms/display-search', json: PAGE },
    { url: '**/api/v1/sms/senders**', json: SENDERS },
    {
      url: '**/api/v1/sms/tokens**',
      json: { tokens: [], total: 0, as_of: AS_OF, next_cursor: null },
    },
    {
      url: '**/api/v1/sms/blocked-senders**',
      json: { blocks: [], total: 0, as_of: AS_OF, next_cursor: null },
    },
  ];
}
