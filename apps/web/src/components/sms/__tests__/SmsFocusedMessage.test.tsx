import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { publishApplicationResources } from '@/lib/application-resources';
import type { SmsMessage, SmsSendResult, SmsSendingStatus } from '@/types/sms';

const { get, post, config } = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  config: {
    current: {
      features: { sms_enabled: true },
      capabilities: { sms: { enabled: true } } as Record<string, { enabled: boolean }>,
    },
  },
}));
vi.mock('@/hooks/useAppConfig', () => ({ useAppConfig: () => ({ config: config.current }) }));
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({
    user: {
      direction: 'in' as const,
      state: null,
      author: null,
      in_reply_to_id: null,
      error_code: null,
      id: 'owner',
      timezone: 'Europe/Paris',
    },
  }),
}));
vi.mock('@/lib/api-client', async importOriginal => {
  const real = await importOriginal<typeof import('@/lib/api-client')>();
  const client = { get, post };
  return { ...real, default: client, apiClient: client };
});
import { SmsFocusedMessage } from '../SmsFocusedMessage';
import { SmsSendingProvider } from '../SmsSendingContext';

const LINE = '+33612345678';
const sending: SmsSendingStatus = {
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
const handedOver: SmsSendResult = {
  submission_id: 'submission-1',
  outcomes: [{ message_id: 'sent-1', line: LINE, state: 'emailed', error_code: null }],
};

const message: SmsMessage = {
  direction: 'in' as const,
  state: null,
  author: null,
  in_reply_to_id: null,
  error_code: null,
  id: 'df63b582-413f-4fd4-9f63-df30d1d3a4a2',
  sender: 'Camille',
  display_name: 'Camille',
  identity_source: 'raw',
  identity_state: 'unresolved',
  relation_key: null,
  body: 'Original source text',
  received_at: '2026-10-19T12:00:00Z',
  date_kind: 'received',
  origin: 'iphone',
};
beforeEach(() => {
  vi.clearAllMocks();
  config.current = { features: { sms_enabled: true }, capabilities: { sms: { enabled: true } } };
  get.mockReset();
  get.mockResolvedValue(message);
  post.mockReset();
});

it('does not take focus from a control used while the initial message is loading', async () => {
  const pending = Promise.withResolvers<SmsMessage>();
  get.mockReturnValueOnce(pending.promise);
  render(
    <>
      <button>Keep focus here</button>
      <SmsFocusedMessage messageId={message.id} lng="en" />
    </>
  );
  const control = screen.getByRole('button', { name: 'Keep focus here' });
  control.focus();
  await act(async () => pending.resolve(message));
  await screen.findByText(message.body);
  expect(control).toHaveFocus();
});

it('re-reads a focused message in place on source changes, without stealing focus', async () => {
  render(
    <>
      <button>Keep focus here</button>
      <SmsFocusedMessage messageId={message.id} lng="en" />
    </>
  );
  await screen.findByText(message.body);
  const next = Promise.withResolvers<SmsMessage>();
  get.mockReturnValueOnce(next.promise);
  const button = screen.getByRole('button', { name: 'Keep focus here' });
  button.focus();
  act(() => publishApplicationResources('owner', new Set(['sms'])));
  // The text stays until the fresh answer replaces it (owner rule 2026-10-21):
  // a refresh is never a visible reload. An erased message still leaves —
  // see the next test.
  expect(screen.getByText(message.body)).toBeInTheDocument();
  await act(async () => next.resolve({ ...message, body: 'Fresh source text' }));
  expect(await screen.findByText('Fresh source text')).toBeVisible();
  expect(screen.queryByText(message.body)).not.toBeInTheDocument();
  expect(button).toHaveFocus();
});

it('does not retain a focused message after its source has been erased', async () => {
  render(<SmsFocusedMessage messageId={message.id} lng="en" />);
  await screen.findByText(message.body);
  get.mockRejectedValueOnce(new Error('not found'));
  act(() => publishApplicationResources('owner', new Set(['sms'])));
  expect(await screen.findByRole('alert')).toHaveTextContent('sms.unavailable');
  expect(screen.queryByText(message.body)).not.toBeInTheDocument();
});

/** A received SMS from a number, sending offered and on: the answer goes to that number. */
function answerable(props: { reply?: boolean; onReplyClosed?: () => void } = {}) {
  config.current = {
    features: { sms_enabled: true },
    capabilities: { sms: { enabled: true }, sms_sending: { enabled: true } },
  };
  get.mockResolvedValue({ ...message, sender: LINE, display_name: 'Camille' });
  render(
    <SmsSendingProvider value={sending}>
      <SmsFocusedMessage messageId={message.id} lng="en" {...props} />
    </SmsSendingProvider>
  );
}

async function answer(text: string) {
  fireEvent.change(await screen.findByLabelText('sms.send.message_label'), {
    target: { value: text },
  });
  const submit = screen.getByRole('button', { name: 'sms.send.reply_action' });
  submit.focus();
  fireEvent.click(submit);
}

it('closes the answer a notification opened once it is handed over, and says what became of it', async () => {
  post.mockResolvedValue(handedOver);
  const onReplyClosed = vi.fn();
  answerable({ reply: true, onReplyClosed });
  await answer('Oui !');

  const outcomes = await screen.findByRole('list', { name: 'sms.send.outcomes_label' });
  expect(post).toHaveBeenCalledTimes(1);
  expect(outcomes).toHaveTextContent(LINE);
  expect(outcomes).toHaveTextContent('sms.state.emailed');
  // The field and its send button leave: nothing of the answer stands over the screen.
  expect(screen.queryByLabelText('sms.send.message_label')).toBeNull();
  expect(screen.queryByRole('button', { name: 'sms.send.reply_action' })).toBeNull();
  // The focus the send button held lands on what became of the answer, never on the page.
  await waitFor(() => expect(outcomes.parentElement).toHaveFocus());
  expect(onReplyClosed).toHaveBeenCalledTimes(1);

  // Answering again is the message's own « Reply »: an empty field, the last outcome withdrawn.
  fireEvent.click(screen.getByRole('button', { name: 'sms.send.reply_open' }));
  expect(screen.getByLabelText('sms.send.message_label')).toHaveValue('');
  expect(screen.queryByRole('list', { name: 'sms.send.outcomes_label' })).toBeNull();
});

it('closes an answer opened by its own « Reply » once it is handed over', async () => {
  post.mockResolvedValue(handedOver);
  answerable();
  // ONE reply door on the message a notification opens: its own, under the text, never the
  // list's icon beside the deletion as well.
  expect(await screen.findAllByRole('button', { name: /sms\.send\.reply_open/ })).toHaveLength(1);
  fireEvent.click(await screen.findByRole('button', { name: 'sms.send.reply_open' }));
  await answer('Oui !');

  expect(await screen.findByRole('list', { name: 'sms.send.outcomes_label' })).toBeVisible();
  expect(screen.queryByLabelText('sms.send.message_label')).toBeNull();
});

it('keeps the answer open, its words intact, when the send is refused', async () => {
  post.mockRejectedValue(new Error('refused'));
  const onReplyClosed = vi.fn();
  answerable({ reply: true, onReplyClosed });
  await answer('Oui !');

  expect(await screen.findByRole('alert')).toBeVisible();
  expect(screen.getByLabelText('sms.send.message_label')).toHaveValue('Oui !');
  expect(screen.queryByRole('list', { name: 'sms.send.outcomes_label' })).toBeNull();
  expect(onReplyClosed).not.toHaveBeenCalled();
});

it('closes an answer the person gives up on: nothing leaves, the focus is back on « Reply »', async () => {
  const onReplyClosed = vi.fn();
  answerable({ reply: true, onReplyClosed });
  fireEvent.change(await screen.findByLabelText('sms.send.message_label'), {
    target: { value: 'Finalement non' },
  });
  const cancel = screen.getByRole('button', { name: 'common.cancel' });
  cancel.focus();
  fireEvent.click(cancel);

  expect(screen.queryByLabelText('sms.send.message_label')).toBeNull();
  expect(screen.queryByRole('button', { name: 'common.cancel' })).toBeNull();
  // Nothing was handed over, so nothing says what became of it.
  expect(screen.queryByRole('list', { name: 'sms.send.outcomes_label' })).toBeNull();
  expect(post).not.toHaveBeenCalled();
  // The focus the closed field held lands on what reopens it, never on the page.
  await waitFor(() =>
    expect(screen.getByRole('button', { name: 'sms.send.reply_open' })).toHaveFocus()
  );
  // The surface that opened it from a link lets the link's `reply` go.
  expect(onReplyClosed).toHaveBeenCalledTimes(1);

  // Reopened, the field starts empty: what was given up is not kept.
  fireEvent.click(screen.getByRole('button', { name: 'sms.send.reply_open' }));
  expect(screen.getByLabelText('sms.send.message_label')).toHaveValue('');
});

it('reads nothing and shows nothing while the instance switched SMS off', async () => {
  config.current = { features: { sms_enabled: true }, capabilities: { sms: { enabled: false } } };
  const { container } = render(<SmsFocusedMessage messageId={message.id} lng="en" />);
  await act(async () => {
    await new Promise(resolve => setTimeout(resolve, 0));
  });
  expect(container).toBeEmptyDOMElement();
  expect(get).not.toHaveBeenCalled();
});
