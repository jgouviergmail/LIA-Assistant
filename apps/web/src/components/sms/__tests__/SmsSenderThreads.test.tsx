/**
 * A person's thread (spec 2026-11-18, § 5.7, owner 2026-11-19 and 2026-11-24): received and sent
 * SMS read newest first, like every SMS list, older pages below; it carries no answer field (« New
 * SMS » writes to anyone, a received SMS keeps its « Reply »); and it re-reads in place when an
 * SMS arrives meanwhile.
 */
import { act, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import type { SmsMessage, SmsPage, SmsSender, SmsSendingStatus } from '@/types/sms';

const { get, post } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: { id: 'owner', timezone: 'Europe/Paris' } }),
}));
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({
    config: {
      features: { sms_enabled: true },
      capabilities: { sms: { enabled: true }, sms_sending: { enabled: true } },
    },
  }),
}));
vi.mock('@/lib/api-client', async importOriginal => {
  const real = await importOriginal<typeof import('@/lib/api-client')>();
  const client = { get, post };
  return { ...real, default: client, apiClient: client };
});
import { publishApplicationResources } from '@/lib/application-resources';
import { SmsSendingProvider } from '../SmsSendingContext';
import { SmsSenderThreads } from '../SmsSenderThreads';

const ALICE = '+33612345678';
const sender: SmsSender = {
  id: 'thread-alice',
  sender: ALICE,
  display_name: 'Alice',
  identity_source: 'contact',
  identity_state: 'resolved',
  relation_key: null,
  total: 3,
  latest_at: '2026-11-19T09:00:00Z',
  senders: [ALICE],
  latest_direction: 'out',
  grouped: true,
};
const status: SmsSendingStatus = {
  offered: true,
  enabled: true,
  assistant_reads: true,
  connector: 'ready',
  provider: 'google',
  address: 'me@example.com',
  destination: 'me@example.com',
  destination_custom: false,
  destination_pending: null,
  destination_pending_until: null,
  destination_code_length: 6,
  destination_changed: false,
  has_code: true,
  sent_today: 0,
  failed_today: 0,
  uncertain_today: 0,
  region: 'FR',
  max_recipients: 10,
  max_body_chars: 1000,
  recipient_query_min_chars: 2,
};

function sms(id: string, direction: 'in' | 'out', at: string, body: string): SmsMessage {
  return {
    id,
    direction,
    state: direction === 'out' ? 'emailed' : null,
    author: direction === 'out' ? 'person' : null,
    in_reply_to_id: null,
    error_code: null,
    received_at: at,
    body,
    sender: ALICE,
    display_name: 'Alice',
    identity_source: 'contact',
    identity_state: 'resolved',
    relation_key: null,
    date_kind: direction === 'out' ? 'captured' : 'received',
    origin: direction === 'out' ? 'lia' : 'iphone',
  };
}
// The server pages newest first.
const LATEST: SmsPage = {
  items: [
    sms('m3', 'out', '2026-11-19T09:00:00Z', 'Bien reçu'),
    sms('m2', 'in', '2026-11-19T08:00:00Z', 'On se voit ?'),
    sms('m1', 'in', '2026-11-18T17:00:00Z', 'Coucou'),
  ],
  total: 4,
  as_of: '2026-11-19T09:00:00Z',
  revision: 1,
  next_cursor: 'older',
};
const OLDER: SmsPage = {
  items: [sms('m0', 'in', '2026-11-17T10:00:00Z', 'Tu es là ?')],
  total: 4,
  as_of: '2026-11-19T09:00:00Z',
  revision: 1,
  next_cursor: null,
};

beforeEach(() => {
  vi.clearAllMocks();
  get.mockResolvedValue({ query: '', suggestions: [], typed: null, truncated: false });
  post.mockImplementation(async (path: string, body?: { cursor?: string }) => {
    if (path === '/sms/search') return body?.cursor === 'older' ? OLDER : LATEST;
    throw new Error(`unexpected act: ${path}`);
  });
});

async function openThread() {
  render(
    <SmsSendingProvider value={status}>
      <SmsSenderThreads senders={[sender]} lng="en" timezone="Europe/Paris" />
    </SmsSendingProvider>
  );
  const details = screen.getByText('Alice', { selector: 'summary span' }).closest('details');
  if (!details) throw new Error('Missing thread');
  details.open = true;
  fireEvent(details, new Event('toggle'));
  await screen.findByText('Bien reçu');
}
const bodies = () =>
  ['Tu es là ?', 'Coucou', 'On se voit ?', 'Bien reçu'].filter(text => screen.queryByText(text));

/** Whether `first` stands before `second` in the page. */
function before(first: Element, second: Element): boolean {
  return (first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0;
}

it('reads the thread newest first, like every SMS list, older pages below', async () => {
  await openThread();
  const order = ['Bien reçu', 'On se voit ?', 'Coucou'].map(text => screen.getByText(text));
  expect(before(order[0], order[1])).toBe(true);
  expect(before(order[1], order[2])).toBe(true);
  expect(before(order[2], screen.getByRole('button', { name: 'sms.load_older' }))).toBe(true);
});

it('carries no answer field, on the latest page or an older one', async () => {
  await openThread();
  expect(screen.queryByLabelText('sms.send.message_label')).toBeNull();
  fireEvent.click(screen.getByRole('button', { name: 'sms.load_older' }));
  await screen.findByText('Tu es là ?');
  expect(bodies()).toEqual(['Tu es là ?']);
  expect(screen.queryByLabelText('sms.send.message_label')).toBeNull();
  // Back to the newest, from above the history.
  const latest = screen.getByRole('button', { name: 'sms.load_latest' });
  expect(before(latest, screen.getByText('Tu es là ?'))).toBe(true);
  fireEvent.click(latest);
  await screen.findByText('Bien reçu');
});

it('re-reads in place when an SMS arrives meanwhile', async () => {
  await openThread();
  post.mockImplementation(async (path: string) => {
    if (path !== '/sms/search') throw new Error(`unexpected act: ${path}`);
    return {
      ...LATEST,
      items: [sms('m4', 'in', '2026-11-19T09:30:00Z', 'Tu arrives ?'), ...LATEST.items],
      revision: 2,
    };
  });
  act(() => publishApplicationResources('owner', new Set(['sms'])));
  await screen.findByText('Tu arrives ?');
  expect(screen.getByText('Bien reçu')).toBeVisible();
});
