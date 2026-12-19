/**
 * What a sent SMS offers and where an answer goes (spec 2026-11-18, § 5.4, § 5.7).
 *
 * A hand-off that certainly never left is handed over again (« Retry », the same message);
 * one that may have left is never sent twice by itself — « Send again » is a NEW submission of
 * the same text to the same number. An answer goes to the line that texted: a number is
 * answered on itself, a name on ONE mobile line the person chooses (the thread's own line when
 * it has one), a thread that only holds sent SMS on its line; while sending is not set up, the
 * answer is a link to its settings.
 */
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { createInstance } from 'i18next';
import { I18nextProvider } from 'react-i18next';
import en from '../../../../locales/en/translation.json';
import type {
  SmsMessage,
  SmsOutgoingState,
  SmsRecipientOutcome,
  SmsSendResult,
  SmsSendingStatus,
} from '@/types/sms';

const { get, post, config, toast } = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  config: { current: {} as object },
  toast: { success: vi.fn(), error: vi.fn(), warning: vi.fn(), message: vi.fn() },
}));
vi.mock('sonner', () => ({ toast }));
vi.mock('@/hooks/useAppConfig', () => ({ useAppConfig: () => ({ config: config.current }) }));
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
import { settingsSectionHref } from '@/lib/settings-sections';
import { SmsMessageCard } from '../SmsMessageList';
import { SmsReply } from '../SmsReply';
import { SmsSendingProvider } from '../SmsSendingContext';
import { SmsSentActions } from '../SmsSentActions';

const ALICE = '+33612345678';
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

function sms(overrides: Partial<SmsMessage> = {}): SmsMessage {
  return {
    id: 'sms-1',
    direction: 'out',
    state: 'failed',
    author: 'person',
    in_reply_to_id: null,
    error_code: 'provider_refused',
    received_at: '2026-11-19T08:00:00Z',
    body: 'On se voit à 18 h ?',
    sender: ALICE,
    display_name: 'Alice',
    identity_source: 'contact',
    identity_state: 'resolved',
    relation_key: null,
    date_kind: 'captured',
    origin: 'lia',
    ...overrides,
  };
}

async function draw(node: React.ReactNode) {
  const i18n = createInstance();
  await i18n.init({
    lng: 'en',
    resources: { en: { translation: en } },
    interpolation: { escapeValue: false },
  });
  render(<I18nextProvider i18n={i18n}>{node}</I18nextProvider>);
}

beforeEach(() => {
  vi.clearAllMocks();
  config.current = {
    features: { sms_enabled: true },
    capabilities: { sms: { enabled: true }, sms_sending: { enabled: true } },
  };
  get.mockImplementation(async (path: string, config?: { params?: { q?: string } }) => {
    if (path === '/sms/recipients')
      return { query: config?.params?.q ?? '', suggestions: [], typed: null, truncated: false };
    throw new Error(`unexpected read: ${path}`);
  });
  post.mockImplementation(async (path: string) => {
    const outcome: SmsRecipientOutcome = {
      message_id: 'sms-2',
      line: ALICE,
      state: 'emailed',
      error_code: null,
    };
    if (path === '/sms/sms-1/retry') return outcome;
    if (path === '/sms/send') {
      const result: SmsSendResult = { submission_id: 's', outcomes: [outcome] };
      return result;
    }
    throw new Error(`unexpected act: ${path}`);
  });
});

/** A sent SMS on the SMS page, sending offered and on unless said otherwise. */
function sent(message: SmsMessage, sending: SmsSendingStatus | null = status) {
  if (sending === null) return <SmsSentActions message={message} />;
  return (
    <SmsSendingProvider value={sending}>
      <SmsSentActions message={message} />
    </SmsSendingProvider>
  );
}

describe('SmsSentActions', () => {
  it('hands a hand-off that certainly never left over again, as the same message', async () => {
    await draw(sent(sms()));
    fireEvent.click(screen.getByRole('button', { name: en.sms.state.retry }));
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post.mock.calls[0][0]).toBe('/sms/sms-1/retry');
  });

  it('never sends twice by itself what may have left: « Send again » is a new submission', async () => {
    await draw(sent(sms({ state: 'unknown', error_code: 'outcome_unknown' })));
    expect(screen.getByText(en.sms.state.unknown_hint)).toBeVisible();
    expect(screen.queryByRole('button', { name: en.sms.state.retry })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: en.sms.state.send_again }));
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post.mock.calls[0]).toEqual([
      '/sms/send',
      { recipients: [ALICE], body: 'On se voit à 18 h ?', idempotency_key: expect.any(String) },
      undefined,
    ]);
  });

  it.each<SmsOutgoingState>(['queued', 'sending', 'emailed'])(
    'offers nothing for a hand-off that is %s',
    async state => {
      await draw(sent(sms({ state, error_code: null })));
      expect(screen.queryByRole('button')).toBeNull();
    }
  );

  it.each<[string, SmsSendingStatus | null]>([
    ['outside the SMS page', null],
    ['switched off by the operator', { ...status, offered: false }],
    ['turned off by the person', { ...status, enabled: false }],
  ])(
    'offers nothing while sending is not on (%s): an act only a refusal answers',
    async (_, sending) => {
      await draw(sent(sms(), sending));
      expect(screen.queryByRole('button')).toBeNull();
      // The record stays: only the act is withdrawn (ADR-280).
      expect(post).not.toHaveBeenCalled();
    }
  );

  it('offers nothing while the instance switched sending off, its status not read yet', async () => {
    config.current = {
      features: { sms_enabled: true },
      capabilities: { sms: { enabled: true }, sms_sending: { enabled: false } },
    };
    await draw(sent(sms()));
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('tells a refusal where it happened', async () => {
    post.mockRejectedValueOnce(
      new ApiError('Refused', 409, { detail: { error_code: 'SMS_NOT_RETRYABLE' } })
    );
    await draw(sent(sms()));
    fireEvent.click(screen.getByRole('button', { name: en.sms.state.retry }));
    expect(await screen.findByRole('alert')).toHaveTextContent(en.sms.send.errors.not_retryable);
  });
});

describe('a received SMS on the page', () => {
  const received = sms({
    id: 'in-1',
    direction: 'in',
    state: null,
    author: null,
    error_code: null,
    date_kind: 'received',
    origin: 'iphone',
  });
  const replyName = `${en.sms.send.reply_open} · Alice`;
  const card = (message: SmsMessage, sending: SmsSendingStatus = status) => (
    <SmsSendingProvider value={sending}>
      <SmsMessageCard message={message} lng="en" timezone="Europe/Paris" />
    </SmsSendingProvider>
  );

  it('offers to reply on its last line, and opens the answer with who texted named', async () => {
    await draw(card(received));
    const reply = screen.getByRole('button', { name: replyName });
    // On the body's last line, where the deletion stands at its right on the page (the
    // erasure's own context draws it; the browser proof holds the two side by side).
    expect(reply.parentElement).toContainElement(screen.getByText(received.body));

    fireEvent.click(reply);
    const dialog = await screen.findByRole('dialog', { name: en.sms.send.reply_open });
    expect(dialog).toHaveTextContent(en.sms.send.reply_to.replace('{{name}}', 'Alice'));
    fireEvent.change(screen.getByLabelText(en.sms.send.message_label), {
      target: { value: 'Oui !' },
    });
    fireEvent.click(screen.getByRole('button', { name: en.sms.send.reply_action }));
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post.mock.calls[0][1]).toMatchObject({ recipients: [ALICE], in_reply_to: 'in-1' });
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('offers no reply on an SMS the person sent, nor where sending is not offered', async () => {
    await draw(card(sms({ state: 'emailed', error_code: null })));
    expect(screen.queryByRole('button', { name: replyName })).toBeNull();
    cleanup();
    await draw(card(received, { ...status, offered: false }));
    expect(screen.queryByRole('button', { name: replyName })).toBeNull();
  });
});

describe('SmsReply', () => {
  const received = sms({
    id: 'in-1',
    direction: 'in',
    state: null,
    author: null,
    error_code: null,
    date_kind: 'received',
    origin: 'iphone',
  });

  it('is nothing where sending is not offered, and a way to set it up where it is off', async () => {
    await draw(
      <SmsSendingProvider value={{ ...status, offered: false }}>
        <SmsReply lng="en" name="Alice" received={received} />
      </SmsSendingProvider>
    );
    expect(screen.queryByRole('link')).toBeNull();
    expect(screen.queryByRole('textbox')).toBeNull();
  });

  it('leads to the settings while sending is off', async () => {
    await draw(
      <SmsSendingProvider value={{ ...status, enabled: false }}>
        <SmsReply lng="en" name="Alice" received={received} />
      </SmsSendingProvider>
    );
    expect(screen.getByRole('link', { name: en.sms.send.setup_link })).toHaveAttribute(
      'href',
      settingsSectionHref('en', 'sms')
    );
  });

  it('answers a number on itself, naming the SMS answered', async () => {
    await draw(
      <SmsSendingProvider value={status}>
        <SmsReply lng="en" name="Alice" received={received} />
      </SmsSendingProvider>
    );
    expect(screen.getByText(en.sms.send.reply_to.replace('{{name}}', 'Alice'))).toBeVisible();
    expect(screen.queryByRole('combobox')).toBeNull();
    fireEvent.change(screen.getByLabelText(en.sms.send.message_label), {
      target: { value: 'Oui !' },
    });
    fireEvent.click(screen.getByRole('button', { name: en.sms.send.reply_action }));
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post.mock.calls[0][1]).toEqual({
      recipients: [ALICE],
      body: 'Oui !',
      in_reply_to: 'in-1',
      idempotency_key: expect.any(String),
    });
  });

  it("answers a name on the thread's own line, one recipient at most", async () => {
    await draw(
      <SmsSendingProvider value={status}>
        <SmsReply
          lng="en"
          name="Maman"
          received={{ ...received, sender: 'Maman' }}
          sentLine={ALICE}
        />
      </SmsSendingProvider>
    );
    expect(screen.getByRole('list', { name: en.sms.send.recipients_label })).toHaveTextContent(
      'Maman'
    );
    expect(screen.getByRole('combobox', { name: en.sms.send.recipients_label })).toHaveAttribute(
      'aria-disabled',
      'true'
    );
  });

  it('answers a name with no known line by searching the contacts by that name', async () => {
    await draw(
      <SmsSendingProvider value={status}>
        <SmsReply lng="en" name="Maman" received={{ ...received, sender: 'Maman' }} />
      </SmsSendingProvider>
    );
    expect(await screen.findByRole('combobox', { name: en.sms.send.recipients_label })).toHaveValue(
      'Maman'
    );
    await waitFor(() =>
      expect(get.mock.calls.some(call => call[1]?.params?.q === 'Maman')).toBe(true)
    );
  });

  it('answers a name its contacts know by ONE line with that line already chosen', async () => {
    // What an iPhone gives for a contact it knows is a name: the answer's contact stands
    // validated, shown with its line, ready to send (owner, 2026-12-14).
    get.mockImplementation(async (path: string, options?: { params?: { q?: string } }) => {
      if (path !== '/sms/recipients') throw new Error(`unexpected read: ${path}`);
      return {
        query: options?.params?.q ?? '',
        suggestions: [{ name: 'Maman', line: ALICE }],
        typed: null,
        truncated: false,
      };
    });
    await draw(
      <SmsSendingProvider value={status}>
        <SmsReply lng="en" name="Maman" received={{ ...received, sender: 'Maman' }} />
      </SmsSendingProvider>
    );
    const chosen = await screen.findByRole('list', { name: en.sms.send.recipients_label });
    expect(chosen).toHaveTextContent('Maman');
    expect(chosen).toHaveTextContent(ALICE);
    expect(screen.getByRole('combobox', { name: en.sms.send.recipients_label })).toHaveAttribute(
      'aria-disabled',
      'true'
    );
    fireEvent.change(screen.getByLabelText(en.sms.send.message_label), {
      target: { value: 'Oui !' },
    });
    fireEvent.click(screen.getByRole('button', { name: en.sms.send.reply_action }));
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post.mock.calls[0][1]).toMatchObject({ recipients: [ALICE], in_reply_to: 'in-1' });
  });

  it('chooses nothing when the name finds several lines, or a list the server cut', async () => {
    for (const found of [
      {
        suggestions: [
          { name: 'Maman', line: ALICE },
          { name: 'Maman', line: '+33698765432' },
        ],
        truncated: false,
      },
      { suggestions: [{ name: 'Maman', line: ALICE }], truncated: true },
    ]) {
      get.mockImplementation(async (path: string, options?: { params?: { q?: string } }) => {
        if (path !== '/sms/recipients') throw new Error(`unexpected read: ${path}`);
        return { query: options?.params?.q ?? '', typed: null, ...found };
      });
      await draw(
        <SmsSendingProvider value={status}>
          <SmsReply lng="en" name="Maman" received={{ ...received, sender: 'Maman' }} />
        </SmsSendingProvider>
      );
      // Never a guess: the field opens on the search for the person to choose.
      expect(
        await screen.findByRole('combobox', { name: en.sms.send.recipients_label })
      ).toHaveValue('Maman');
      expect(screen.queryByRole('list', { name: en.sms.send.recipients_label })).toBeNull();
      cleanup();
    }
  });

  it('says what became of an answer once it leaves, then lets its surface close it', async () => {
    const onSent = vi.fn();
    await draw(
      <SmsSendingProvider value={status}>
        <SmsReply lng="en" name="Alice" received={received} onSent={onSent} />
      </SmsSendingProvider>
    );
    fireEvent.change(screen.getByLabelText(en.sms.send.message_label), {
      target: { value: 'Oui !' },
    });
    fireEvent.click(screen.getByRole('button', { name: en.sms.send.reply_action }));

    await waitFor(() => expect(onSent).toHaveBeenCalledTimes(1));
    // « handed to your iPhone », never « sent »: the state's own words.
    expect(toast.success).toHaveBeenCalledWith(en.sms.state.emailed);
  });

  it('writes to the line of a thread that only holds sent SMS, answering nothing', async () => {
    await draw(
      <SmsSendingProvider value={status}>
        <SmsReply lng="en" name="Alice" sentLine={ALICE} />
      </SmsSendingProvider>
    );
    expect(screen.getByText(en.sms.send.to.replace('{{name}}', 'Alice'))).toBeVisible();
    fireEvent.change(screen.getByLabelText(en.sms.send.message_label), {
      target: { value: 'Coucou' },
    });
    fireEvent.click(screen.getByRole('button', { name: en.sms.send.send_action }));
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post.mock.calls[0][1]).not.toHaveProperty('in_reply_to');
  });
});
