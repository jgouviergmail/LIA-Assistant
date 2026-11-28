/**
 * Writing an SMS (spec 2026-11-18, § 5.4, § 5.6, § 5.7): recipients chosen from the person's
 * mobile lines or typed and read by the server, one submission claimed whole, each recipient's
 * hand-off told as what LIA knows (« handed to your iPhone », never « sent »), a refusal that
 * keeps everything typed, one key per submission, renewed only when what is sent changes.
 *
 * The real hooks run (`useSmsSend`, `useSmsRecipientSuggestions`); only the API client is
 * doubled. Real English copy, so what is read is what a person reads.
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import { createInstance } from 'i18next';
import { I18nextProvider } from 'react-i18next';
import en from '../../../../locales/en/translation.json';
import type { SmsRecipientSuggestions, SmsSendResult, SmsSendingStatus } from '@/types/sms';

const { get, post, assist } = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  // The assists' published bounds: none unless a test offers them.
  assist: { bounds: null as { textMax: number; instructionMax: number; dictates: boolean } | null },
}));
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({
    config: {
      features: { sms_enabled: true, tool_assists_enabled: true },
      capabilities: { sms: { enabled: true }, tool_assists: { enabled: true } },
    },
  }),
}));
// The Tools' writing lines translate through the app's client: the test's English instance.
vi.mock('@/i18n/client', async () => {
  const real = await import('react-i18next');
  return { useTranslation: () => real.useTranslation() };
});
vi.mock('@/components/selection-assist/useWritingAssistBounds', () => ({
  useWritingAssistBounds: () => assist.bounds,
}));
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: { id: 'owner', timezone: 'Europe/Paris' } }),
}));
vi.mock('@/hooks/useDebounce', () => ({ useDebounce: (value: unknown) => value }));
vi.mock(
  'react-i18next',
  async importOriginal => await importOriginal<typeof import('react-i18next')>()
);
vi.mock('@/lib/api-client', async importOriginal => {
  const real = await importOriginal<typeof import('@/lib/api-client')>();
  const client = { get, post };
  return { ...real, default: client, apiClient: client };
});
import { ApiError } from '@/lib/api-client';
import { SmsComposer } from '../SmsComposer';

const send = en.sms.send;
const ALICE = '+33612345678';
const BOB = '+33698765432';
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

function suggestions(query: string): SmsRecipientSuggestions {
  if (query === 'Ali')
    return {
      query,
      suggestions: [{ name: 'Alice', line: ALICE }],
      typed: null,
      truncated: false,
    };
  if (query === '+33 6 98 76 54 32')
    return {
      query,
      suggestions: [],
      typed: { line: BOB, kind: 'mobile', region: 'FR' },
      truncated: false,
    };
  if (query === '01 23 45 67 89')
    return {
      query,
      suggestions: [],
      typed: { line: null, kind: 'fixed', region: 'FR' },
      truncated: false,
    };
  return { query, suggestions: [], typed: null, truncated: false };
}

beforeEach(() => {
  vi.clearAllMocks();
  assist.bounds = null;
  get.mockImplementation(async (path: string, config?: { params?: { q?: string } }) => {
    if (path === '/sms/recipients') return suggestions(config?.params?.q ?? '');
    throw new Error(`unexpected read: ${path}`);
  });
  post.mockImplementation(async (path: string) => {
    if (path !== '/sms/send') throw new Error(`unexpected act: ${path}`);
    const result: SmsSendResult = {
      submission_id: 'submission-1',
      outcomes: [
        { message_id: 'm1', line: ALICE, state: 'emailed', error_code: null },
        { message_id: 'm2', line: BOB, state: 'failed', error_code: 'provider_refused' },
      ],
    };
    return result;
  });
});

async function open(props: Partial<Parameters<typeof SmsComposer>[0]> = {}) {
  const i18n = createInstance();
  await i18n.init({
    lng: 'en',
    resources: { en: { translation: en } },
    interpolation: { escapeValue: false },
  });
  render(
    <I18nextProvider i18n={i18n}>
      <SmsComposer lng="en" status={status} {...props} />
    </I18nextProvider>
  );
}
const field = () => screen.getByRole('combobox', { name: send.recipients_label });
const message = () => screen.getByLabelText(send.message_label);
const submit = () => screen.getByRole('button', { name: send.send_action });

async function choose(typed: string, key: 'ArrowDown' | 'Enter') {
  fireEvent.change(field(), { target: { value: typed } });
  if (key === 'ArrowDown') {
    await screen.findByRole('option', { name: /Alice/ });
    fireEvent.keyDown(field(), { key: 'ArrowDown' });
  } else {
    await waitFor(() =>
      expect(get.mock.calls.some(call => call[1]?.params?.q === typed)).toBe(true)
    );
    await act(async () => {});
  }
  fireEvent.keyDown(field(), { key: 'Enter' });
}

it('sends one submission to two chosen recipients and tells each hand-off as LIA knows it', async () => {
  await open();
  await choose('Ali', 'ArrowDown');
  await choose('+33 6 98 76 54 32', 'Enter');
  const chips = screen.getByRole('list', { name: send.recipients_label });
  expect(
    within(chips)
      .getAllByRole('listitem')
      .map(chip => chip.textContent)
  ).toEqual([expect.stringContaining('Alice'), expect.stringContaining(BOB)]);
  fireEvent.change(message(), { target: { value: 'On se voit à 18 h ?' } });
  fireEvent.click(submit());
  await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
  const [, request] = post.mock.calls[0];
  expect(request).toEqual({
    recipients: [ALICE, BOB],
    body: 'On se voit à 18 h ?',
    idempotency_key: expect.any(String),
  });
  const outcomes = await screen.findByRole('list', { name: send.outcomes_label });
  const rows = within(outcomes).getAllByRole('listitem');
  expect(rows[0]).toHaveTextContent(`${ALICE}${en.sms.state.emailed}`);
  expect(rows[1]).toHaveTextContent(`${BOB}${en.sms.state.failed}`);
  expect(outcomes).not.toHaveTextContent(/\bsent\b/i);
  // A new message starts empty.
  expect(message()).toHaveValue('');
});

it('keeps everything typed when the server refuses, and renews the key only when what is sent changes', async () => {
  post.mockRejectedValueOnce(
    new ApiError('Refused', 409, { detail: { error_code: 'SMS_SEND_DAY_CAP', cap: 50 } })
  );
  await open({ recipient: { line: ALICE, name: 'Alice' } });
  fireEvent.change(message(), { target: { value: 'Coucou' } });
  fireEvent.click(submit());
  expect(await screen.findByRole('alert')).toHaveTextContent(
    send.errors.day_cap.replace('{{cap}}', '50')
  );
  expect(message()).toHaveValue('Coucou');
  const firstKey = post.mock.calls[0][1].idempotency_key;

  post.mockRejectedValueOnce(new Error('offline'));
  fireEvent.click(submit());
  await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
  // The same submission again: the same key, so the server never claims it twice.
  expect(post.mock.calls[1][1].idempotency_key).toBe(firstKey);

  fireEvent.change(message(), { target: { value: 'Coucou !' } });
  fireEvent.click(submit());
  await waitFor(() => expect(post).toHaveBeenCalledTimes(3));
  expect(post.mock.calls[2][1].idempotency_key).not.toBe(firstKey);
});

it('tells why a typed number cannot receive an SMS, and adds nothing by guess', async () => {
  await open();
  fireEvent.change(field(), { target: { value: '01 23 45 67 89' } });
  expect(await screen.findByText(send.line.fixed)).toBeVisible();
  fireEvent.keyDown(field(), { key: 'Enter' });
  expect(screen.queryByRole('list', { name: send.recipients_label })).toBeNull();
  expect(submit()).toHaveAttribute('aria-disabled', 'true');
});

it('gives the focus back to the field when a chip is removed, and Backspace takes the last one back', async () => {
  await open();
  await choose('Ali', 'ArrowDown');
  await choose('+33 6 98 76 54 32', 'Enter');
  const remove = screen.getByRole('button', {
    name: send.remove_recipient.replace('{{name}}', 'Alice'),
  });
  remove.focus();
  fireEvent.click(remove);
  await waitFor(() => expect(field()).toHaveFocus());
  const chips = screen.getByRole('list', { name: send.recipients_label });
  expect(within(chips).getAllByRole('listitem')).toHaveLength(1);
  fireEvent.keyDown(field(), { key: 'Backspace' });
  expect(screen.queryByRole('list', { name: send.recipients_label })).toBeNull();
});

it('announces how many SMS a text takes when that changes, never at each keystroke', async () => {
  await open({ recipient: { line: ALICE, name: 'Alice' } });
  // The visible count describes the field; it is no live region.
  const count = screen.getByText(/characters · about/);
  expect(count).not.toHaveAttribute('aria-live');
  expect(message()).toHaveAccessibleDescription(count.textContent ?? '');
  const announcement = screen.getByRole('status');
  expect(announcement).toHaveTextContent('');
  fireEvent.change(message(), { target: { value: 'a' } });
  expect(announcement).toHaveTextContent(send.segments_one);
  fireEvent.change(message(), { target: { value: 'a'.repeat(160) } });
  expect(announcement).toHaveTextContent(send.segments_one);
  fireEvent.change(message(), { target: { value: 'a'.repeat(161) } });
  expect(announcement).toHaveTextContent(send.segments_other.replace('{{count}}', '2'));
});

it('sends one submission for a double click', async () => {
  const answer = Promise.withResolvers<SmsSendResult>();
  post.mockReturnValueOnce(answer.promise);
  await open({ recipient: { line: ALICE, name: 'Alice' } });
  fireEvent.change(message(), { target: { value: 'Coucou' } });
  fireEvent.click(submit());
  fireEvent.click(submit());
  await act(async () =>
    answer.resolve({
      submission_id: 'submission-1',
      outcomes: [{ message_id: 'm1', line: ALICE, state: 'emailed', error_code: null }],
    })
  );
  expect(post).toHaveBeenCalledTimes(1);
});

it('hands over nothing past the bound an SMS takes, and marks the field as such', async () => {
  // A proposal LIA wrote may run longer than the field lets a person type.
  await open({ recipient: { line: ALICE, name: 'Alice' } });
  fireEvent.change(message(), { target: { value: 'x'.repeat(status.max_body_chars + 1) } });
  expect(message()).toHaveAttribute('aria-invalid', 'true');
  fireEvent.click(submit());
  await act(async () => {});
  expect(post).not.toHaveBeenCalled();

  fireEvent.change(message(), { target: { value: 'x'.repeat(status.max_body_chars) } });
  expect(message()).not.toHaveAttribute('aria-invalid');
  fireEvent.click(submit());
  await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
});

it('offers « Cancel » only where a surface closes the field', async () => {
  await open({ recipient: { line: ALICE, name: 'Alice' } });
  // A thread's answer and « New SMS » have their own way out: no « Cancel » of the composer's.
  expect(screen.queryByRole('button', { name: en.common.cancel })).toBeNull();
});

it('cancels without sending, and never while an answer is leaving', async () => {
  const onCancel = vi.fn();
  await open({ recipient: { line: ALICE, name: 'Alice' }, onCancel });
  const cancel = screen.getByRole('button', { name: en.common.cancel });
  fireEvent.change(message(), { target: { value: 'On se voit ?' } });
  fireEvent.click(cancel);
  expect(onCancel).toHaveBeenCalledTimes(1);
  expect(post).not.toHaveBeenCalled();

  // An answer handed to the server cannot be taken back by closing its field.
  onCancel.mockClear();
  const leaving = Promise.withResolvers<SmsSendResult>();
  post.mockReturnValueOnce(leaving.promise);
  fireEvent.click(submit());
  await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
  expect(cancel).toHaveAttribute('aria-disabled', 'true');
  cancel.focus();
  fireEvent.click(cancel);
  expect(onCancel).not.toHaveBeenCalled();
  // `aria-disabled`, never `disabled`: the control keeps the focus it holds.
  expect(cancel).toHaveFocus();
  await act(async () =>
    leaving.resolve({
      submission_id: 'submission-2',
      outcomes: [{ message_id: 'm3', line: ALICE, state: 'emailed', error_code: null }],
    })
  );
  expect(cancel).not.toHaveAttribute('aria-disabled');
});

it('offers « Suggest a reply » only once the answer has a line to go to', async () => {
  assist.bounds = { textMax: 100, instructionMax: 100, dictates: false };
  const user = userEvent.setup();
  await open({ inReplyTo: 'sms-1', single: true });
  // A sender known by name, no line chosen yet: there is nothing to answer on.
  expect(screen.queryByRole('button', { name: en.workbench.assist.writing.open })).toBeNull();

  await choose('Ali', 'ArrowDown');
  await user.click(await screen.findByRole('button', { name: en.workbench.assist.writing.open }));
  expect(await screen.findByRole('menuitem', { name: en.sms.assist.reply })).toBeVisible();
});
