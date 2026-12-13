/**
 * The inbox analysis (ADR-399) in the public campaign: the panel above the Tools' mailbox,
 * rendered by the real components over fictional, typed answers. No model, provider or account
 * is involved; the counts are computed from the rows they describe.
 *
 * The rows judge the campaign's own mailbox (`workflow-screenshot-data.ts`), then a few mails of
 * the same inbox the first page does not list: three bills, two promotions, a moved appointment
 * and one mail still being analysed. Every capability of the panel has a row that shows it: the
 * six categories, a deadline, an answer given, a conflict with the calendar, the four kinds of
 * proposal, money in and out with its recurrence, a category the person corrected for a sender.
 */
import type {
  MailAnalysisMarks,
  MailAnalysisPanel,
  MailAnalysisRow,
  MailAnalysisRule,
  MailAnalysisSettings,
  MailCategory,
  MailItem,
} from '../../src/types/mail-analysis';
import type { LandingProofRoute } from './landing-proof-data';

export const MAIL_ANALYSIS_NAMES = [
  'tools-mail-analysis',
  'tools-mail-analysis-classify',
  'tools-mail-analysis-phone',
] as const;

/** The sender whose category the classify capture corrects, for every mail of theirs. */
export const MAIL_ANALYSIS_CLASSIFIED_SENDER = 'Shopmania';

const BLANK: Omit<MailAnalysisRow, 'id' | 'message_id' | 'received_at' | 'sender_name'> = {
  thread_id: null,
  sender_address: '',
  subject: '',
  status: 'ready',
  category: null,
  corrected: false,
  nature: null,
  priority: null,
  deadline_on: null,
  event_start: null,
  event_on: null,
  event_was_at: null,
  event_was_on: null,
  summary: '',
  briefed: true,
  needs: [],
  items: [],
  proposals: [],
  bill: null,
  in_the_way: [],
  sender_kind: 'unknown',
  sender_contact_name: '',
  answered_at: null,
  error_code: null,
  label: null,
};

function row(
  index: number,
  fields: Partial<MailAnalysisRow> &
    Pick<MailAnalysisRow, 'message_id' | 'received_at' | 'sender_name' | 'subject'>
): MailAnalysisRow {
  return {
    ...BLANK,
    id: `00000000-0000-4000-8000-0000000a${String(index).padStart(4, '0')}`,
    ...fields,
  };
}

const supplierTask: MailItem = {
  kind: 'task',
  title: 'Confirm the delivery with Studio North',
  day: '2026-10-12',
  at: '17:00:00',
  place: '',
  person: 'Studio North',
};
const walk: MailItem = {
  kind: 'event',
  title: 'Walk with Sam',
  day: '2026-10-18',
  at: '09:30:00',
  place: 'Place Bellecour',
  person: 'Sam Demo',
};
const dentist: MailItem = {
  kind: 'event',
  title: 'Check-up with Dr. Lemaire',
  day: '2026-10-14',
  at: '14:00:00',
  place: 'Lemaire dental practice',
  person: 'Dr. Lemaire',
};
const renewal: MailItem = {
  kind: 'reminder',
  title: 'Keep or cancel the Streamly plan',
  day: '2026-10-30',
  at: '18:00:00',
  place: '',
  person: '',
};

/** The rows, most pressing first, as the panel orders them. */
const ROWS: MailAnalysisRow[] = [
  row(1, {
    message_id: 'capture-mail-2',
    thread_id: 'capture-mail-2',
    received_at: '2026-10-12T05:10:00Z',
    sender_name: 'Studio North',
    sender_address: 'studio@example.test',
    subject: 'Supplier delivery — updated schedule',
    category: 'urgent',
    nature: 'action',
    priority: 'urgent',
    deadline_on: '2026-10-12',
    summary:
      'Delivery moves to 22 October. Studio North keeps the slot only if you confirm by 17:00 today.',
    needs: ['reply', 'task'],
    items: [supplierTask],
    proposals: [
      { kind: 'reply', record: null, item: null },
      { kind: 'task_create', record: null, item: supplierTask },
    ],
    sender_kind: 'contact',
    sender_contact_name: 'Studio North',
  }),
  row(2, {
    message_id: 'capture-mail-0',
    thread_id: 'capture-mail-0',
    received_at: '2026-10-12T07:10:00Z',
    sender_name: 'Morgan Demo',
    sender_address: 'morgan@example.test',
    subject: 'Atlas launch — decisions for Monday',
    category: 'action',
    nature: 'action',
    priority: 'important',
    deadline_on: '2026-10-12',
    summary:
      'Morgan needs three decisions before the 10:00 design review: the delivery date, the €4,800 budget and the accessibility sign-off.',
    needs: ['reply'],
    proposals: [{ kind: 'reply', record: null, item: null }],
    sender_kind: 'contact',
    sender_contact_name: 'Morgan Demo',
  }),
  row(3, {
    message_id: 'capture-mail-6',
    thread_id: 'capture-mail-6',
    received_at: '2026-10-11T11:10:00Z',
    sender_name: 'Sam Demo',
    sender_address: 'sam@example.test',
    subject: 'Weekend walk — meeting at Bellecour',
    category: 'action',
    nature: 'action',
    priority: 'normal',
    event_start: '2026-10-18T07:30:00Z',
    event_on: '2026-10-18',
    summary: 'Sam suggests Sunday at 09:30 at Place Bellecour, then a walk along the river.',
    needs: ['reply', 'event'],
    items: [walk],
    proposals: [
      { kind: 'reply', record: null, item: null },
      { kind: 'event_create', record: null, item: walk },
    ],
    sender_kind: 'contact',
    sender_contact_name: 'Sam Demo',
  }),
  row(4, {
    message_id: 'capture-mail-1',
    thread_id: 'capture-mail-1',
    received_at: '2026-10-12T06:10:00Z',
    sender_name: 'Sam Demo',
    sender_address: 'sam@example.test',
    subject: 'Design review — annotated prototype',
    category: 'important',
    nature: 'information',
    priority: 'important',
    summary:
      'Sam finished the keyboard and mobile checks; two notes on the navigation wait for your review.',
    sender_kind: 'contact',
    sender_contact_name: 'Sam Demo',
    answered_at: '2026-10-12T06:40:00Z',
  }),
  row(5, {
    message_id: 'capture-mail-a1',
    received_at: '2026-10-11T15:00:00Z',
    sender_name: 'Lemaire dental practice',
    sender_address: 'lemaire-dental@example.test',
    subject: 'Your check-up moves to Wednesday at 14:00',
    category: 'important',
    nature: 'action',
    priority: 'important',
    event_start: '2026-10-14T12:00:00Z',
    event_on: '2026-10-14',
    event_was_on: '2026-10-13',
    summary: 'Your check-up moves from Tuesday to Wednesday 14 October at 14:00.',
    needs: ['event'],
    items: [dentist],
    proposals: [{ kind: 'event_create', record: null, item: dentist }],
    in_the_way: [
      {
        kind: 'event',
        target: 'capture-event-5',
        container: 'primary',
        title: 'Lunch with Sam',
        when: '2026-10-14 14:00–15:00',
      },
    ],
  }),
  row(6, {
    message_id: 'capture-mail-4',
    thread_id: 'capture-mail-4',
    received_at: '2026-10-11T13:10:00Z',
    sender_name: 'City Gallery',
    sender_address: 'gallery@example.test',
    subject: 'Your photography workshop on Saturday',
    category: 'important',
    nature: 'information',
    priority: 'important',
    event_start: '2026-10-17T08:00:00Z',
    event_on: '2026-10-17',
    summary:
      'Your place is confirmed for Saturday’s 10:00 session: bring your camera and a charged battery.',
    proposals: [
      {
        kind: 'event_update',
        record: {
          kind: 'event',
          target: 'capture-event-10',
          container: 'primary',
          title: 'Photography workshop',
          when: '2026-10-17 10:00–12:00',
        },
        item: null,
      },
    ],
  }),
  row(7, {
    message_id: 'capture-mail-3',
    thread_id: 'capture-mail-3',
    received_at: '2026-10-12T04:10:00Z',
    sender_name: 'Alex Demo',
    sender_address: 'alex@example.test',
    subject: 'Friday review — minutes and next steps',
    category: 'information',
    nature: 'information',
    priority: 'normal',
    summary: 'Your own minutes: three decisions, their owners and the updated checklist.',
    sender_kind: 'reader',
  }),
  row(8, {
    message_id: 'capture-mail-5',
    thread_id: 'capture-mail-0',
    received_at: '2026-10-11T12:10:00Z',
    sender_name: 'Morgan Demo',
    sender_address: 'morgan@example.test',
    subject: 'Re: Atlas launch — decisions for Monday',
    category: 'information',
    nature: 'information',
    priority: 'normal',
    summary:
      'Morgan attached the revised launch budget: €4,800, the photography workshop included.',
    sender_kind: 'contact',
    sender_contact_name: 'Morgan Demo',
  }),
  row(9, {
    message_id: 'capture-mail-7',
    thread_id: 'capture-mail-7',
    received_at: '2026-10-11T10:10:00Z',
    sender_name: 'Demo Library',
    sender_address: 'library@example.test',
    subject: 'Your reading list for October',
    category: 'information',
    corrected: true,
    nature: 'noise',
    priority: 'normal',
    summary: 'Three new titles on design, photography and urban nature, ready to borrow.',
  }),
  row(10, {
    message_id: 'capture-mail-b1',
    received_at: '2026-10-11T08:00:00Z',
    sender_name: 'Northwind Energy',
    sender_address: 'northwind-energy@example.test',
    subject: 'Your October electricity bill',
    category: 'billing',
    nature: 'billing',
    priority: 'normal',
    deadline_on: '2026-10-20',
    summary: '€84.20 will be taken by direct debit on 20 October.',
    bill: {
      merchant: 'Northwind Energy',
      subject: 'Electricity — October',
      direction: 'debit',
      amount: '84.20',
      currency: 'EUR',
      recurrence: 'monthly',
      payment: 'automatic',
    },
  }),
  row(11, {
    message_id: 'capture-mail-b2',
    received_at: '2026-10-10T19:30:00Z',
    sender_name: 'Streamly',
    sender_address: 'streamly@example.test',
    subject: 'Your Premium plan renews on 1 November',
    category: 'billing',
    nature: 'billing',
    priority: 'normal',
    summary: 'The Premium plan renews on 1 November for €12.99, unless you cancel before.',
    needs: ['reminder'],
    items: [renewal],
    proposals: [{ kind: 'reminder_create', record: null, item: renewal }],
    bill: {
      merchant: 'Streamly',
      subject: 'Premium plan',
      direction: 'debit',
      amount: '12.99',
      currency: 'EUR',
      recurrence: 'monthly',
      payment: 'automatic',
    },
  }),
  row(12, {
    message_id: 'capture-mail-b3',
    received_at: '2026-10-10T16:45:00Z',
    sender_name: 'Parcel Hub',
    sender_address: 'parcel-hub@example.test',
    subject: 'Refund issued for order #4821',
    category: 'billing',
    nature: 'billing',
    priority: 'normal',
    summary: '€35.00 refunded to your card for the returned lamp.',
    bill: {
      merchant: 'Parcel Hub',
      subject: 'Order #4821 refund',
      direction: 'credit',
      amount: '35.00',
      currency: 'EUR',
      recurrence: 'one_off',
      payment: 'paid',
    },
  }),
  row(13, {
    message_id: 'capture-mail-n1',
    received_at: '2026-10-11T06:00:00Z',
    sender_name: 'Shopmania',
    sender_address: 'shopmania@example.test',
    subject: 'Flash sale: 40% off everything this weekend',
    category: 'noise',
    nature: 'noise',
    priority: 'normal',
    summary: 'A weekend promotion; nothing for you to do.',
  }),
  row(14, {
    message_id: 'capture-mail-n2',
    received_at: '2026-10-10T21:15:00Z',
    sender_name: 'Social Buzz',
    sender_address: 'social-buzz@example.test',
    subject: 'You have 12 new notifications',
    category: 'noise',
    nature: 'noise',
    priority: 'normal',
    summary: 'A digest of likes and follows.',
  }),
  row(15, {
    message_id: 'capture-mail-p1',
    received_at: '2026-10-12T07:24:00Z',
    sender_name: 'Bike Repair Co',
    sender_address: 'bike-repair@example.test',
    subject: 'Your bike is ready for pickup',
    status: 'pending',
    briefed: false,
  }),
];

function byCategory(): Record<MailCategory, number> {
  const counts: Record<MailCategory, number> = {
    urgent: 0,
    action: 0,
    important: 0,
    information: 0,
    billing: 0,
    noise: 0,
  };
  for (const item of ROWS) if (item.status !== 'pending' && item.category) counts[item.category]++;
  return counts;
}

const counts = byCategory();
const pending = ROWS.filter(item => item.status === 'pending').length;

export const MAIL_ANALYSIS_PANEL: MailAnalysisPanel = {
  available: true,
  enabled: true,
  since_on: '2026-10-05',
  whole_inbox: false,
  attachment_text_enabled: true,
  paused: false,
  stopped: false,
  mailbox: 'connected',
  read: {
    synced_at: '2026-10-12T07:25:00Z',
    requested_at: null,
    failures: 0,
    error_code: null,
    more_to_read: false,
  },
  today: { mails: ROWS.length - pending, cost_eur: 0.071 },
  under_way: pending,
  counts: {
    by_category: counts,
    pending,
    failed: 0,
    unjudged: 0,
    total: ROWS.length,
  },
  rows: ROWS,
  matching: ROWS.length,
  limit: 25,
  offset: 0,
  tracked_max: 200,
};

/** The mailbox's own page, as its sort chip reads it. */
const MARKS: MailAnalysisMarks = {
  covers: true,
  items: ROWS.filter(item => /^capture-mail-\d$/.test(item.message_id)).map(item => ({
    message_id: item.message_id,
    category: item.category,
  })),
};

const RULES: MailAnalysisRule[] = [
  {
    id: '00000000-0000-4000-8000-0000000ab001',
    sender_address: 'library@example.test',
    category: 'information',
    created_at: '2026-10-09T18:20:00Z',
  },
];

const SETTINGS: MailAnalysisSettings = {
  available: true,
  enabled: true,
  attachment_text_enabled: true,
};

export function mailAnalysisRoutes(): LandingProofRoute[] {
  return [
    // Anchored: a glob's `?` would also take `/marks` or `/rules` for the panel.
    { url: { regex: '\\/api\\/v1\\/mail-analysis(?:\\?.*)?$' }, json: MAIL_ANALYSIS_PANEL },
    { url: { regex: '\\/api\\/v1\\/mail-analysis\\/marks(?:\\?.*)?$' }, json: MARKS },
    { url: '**/api/v1/mail-analysis/rules', json: RULES },
    { url: '**/api/v1/mail-analysis/settings', json: SETTINGS },
    // The panel asks a read of the mailbox when it opens: accepted, nothing runs.
    { url: '**/api/v1/mail-analysis/read', json: null, status: 202 },
  ];
}
