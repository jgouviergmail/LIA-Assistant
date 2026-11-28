/**
 * Settings › SMS › « Sending SMS » (spec 2026-11-18, § 5.2, § 5.7): what the person reads
 * before turning it on, the switch, the code shown only when asked and replaced only once
 * confirmed, the Shortcut with the values to copy, a test whose answer says where the hand-off
 * stands, the address the iPhone receives proven by a code before it serves (amendment
 * 2026-11-19) — and the honesty cases: a status that cannot be read is said, a mailbox nobody
 * named is never given a name, and nothing is offered that needs a mailbox the account lacks.
 *
 * The real hooks run (`useSmsSending`, `useTelephonyIdentity`); only the API client is doubled,
 * by a small server that answers the way the sending routes do.
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { createInstance } from 'i18next';
import { I18nextProvider } from 'react-i18next';
import en from '../../../../locales/en/translation.json';
import fr from '../../../../locales/fr/translation.json';
import type { SmsSendResult, SmsSendingStatus } from '@/types/sms';
import type { TelephonyIdentity } from '@/types/telephony';

const { get, post, patch, del, toast } = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
  del: vi.fn(),
  toast: { success: vi.fn(), error: vi.fn() },
}));
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ user: { id: 'owner', timezone: 'Europe/Paris' } }),
}));
vi.mock('@/i18n/client', async () => {
  const real = await import('react-i18next');
  return { useTranslation: () => real.useTranslation() };
});
vi.mock(
  'react-i18next',
  async importOriginal => await importOriginal<typeof import('react-i18next')>()
);
vi.mock('@/lib/api-client', async importOriginal => {
  const real = await importOriginal<typeof import('@/lib/api-client')>();
  // The status, the acts and the test leave through the default export, the code reveal
  // through the named one: one client, so both name the same doubles.
  const client = { get, post, patch, delete: del };
  return { ...real, default: client, apiClient: client };
});
vi.mock('sonner', () => ({ toast }));
const { config } = vi.hoisted(() => ({ config: { current: {} as object } }));
vi.mock('@/hooks/useAppConfig', () => ({ useAppConfig: () => ({ config: config.current }) }));
import { ApiError } from '@/lib/api-client';
import { SmsSendingSettings } from '../SmsSendingSettings';

const copy = en.sms.sending;
const CODE = 'Ab3dEf6hIj9kLm2nOp5qRs8tUv1wXy4z';
const NEW_CODE = 'Zy9xWv8uTs7rQp6oNm5lKj4iHg3fEd2c';
const PHONE_MAILBOX = 'jeanne.phone@outlook.example';
const PROOF = '123456';
// 10:15 UTC is 11:15 in the account's zone (Europe/Paris, winter time).
const UNTIL = '2026-11-19T10:15:00Z';

function sendingStatus(overrides: Partial<SmsSendingStatus> = {}): SmsSendingStatus {
  return {
    offered: true,
    enabled: false,
    assistant_reads: true,
    connector: 'ready',
    provider: 'google',
    address: 'me@example.com',
    destination_changed: false,
    has_code: false,
    sent_today: 0,
    failed_today: 0,
    uncertain_today: 0,
    region: 'FR',
    destination: 'me@example.com',
    destination_custom: false,
    destination_pending: null,
    destination_pending_until: null,
    destination_code_length: 6,
    max_recipients: 10,
    max_body_chars: 1000,
    recipient_query_min_chars: 2,
    ...overrides,
  };
}
function identity(overrides: Partial<TelephonyIdentity> = {}): TelephonyIdentity {
  return {
    phone_number: '+33612345678',
    verified: true,
    verified_at: '2026-11-01T09:00:00Z',
    rich_context_enabled: false,
    disabled_domains: [],
    available_domains: [],
    verification_pending: false,
    call_mode: 'delegated',
    call_mode_effective: 'delegated',
    live_available: true,
    live_unavailable_reason: null,
    ...overrides,
  };
}

let served: SmsSendingStatus;
let person: TelephonyIdentity;
beforeEach(() => {
  vi.clearAllMocks();
  config.current = {
    features: { sms_enabled: true, telephony_enabled: true },
    capabilities: {
      sms: { enabled: true },
      sms_sending: { enabled: true },
      telephony: { enabled: true },
    },
  };
  served = sendingStatus();
  person = identity();
  get.mockImplementation(async (path: string) => {
    if (path === '/sms/sending') return served;
    if (path === '/telephony/identity') return person;
    if (path === '/sms/sending/code') return { code: CODE };
    throw new Error(`unexpected read: ${path}`);
  });
  post.mockImplementation(async (path: string, body?: { address?: string; code?: string }) => {
    if (path === '/sms/sending/activate') {
      served = { ...served, enabled: true, has_code: true };
      return served;
    }
    if (path === '/sms/sending/destination/confirm') {
      served = { ...served, destination_changed: false };
      return served;
    }
    if (path === '/sms/sending/code/regenerate') return { code: NEW_CODE };
    if (path === '/sms/sending/destination') {
      served = {
        ...served,
        destination_pending: body?.address ?? null,
        destination_pending_until: UNTIL,
      };
      return served;
    }
    if (path === '/sms/sending/destination/verify') {
      if (body?.code !== PROOF)
        throw new ApiError('Refused', 409, {
          detail: { error_code: 'SMS_DESTINATION_CODE_WRONG' },
        });
      served = {
        ...served,
        destination: served.destination_pending,
        destination_custom: true,
        destination_pending: null,
        destination_pending_until: null,
        destination_changed: served.enabled,
      };
      return served;
    }
    throw new Error(`unexpected act: ${path}`);
  });
  del.mockImplementation(async (path: string) => {
    if (path === '/sms/sending/destination/pending') {
      served = { ...served, destination_pending: null, destination_pending_until: null };
      return served;
    }
    if (path === '/sms/sending/destination') {
      served = {
        ...served,
        destination: served.address,
        destination_custom: false,
        destination_pending: null,
        destination_pending_until: null,
      };
      return served;
    }
    throw new Error(`unexpected removal: ${path}`);
  });
});
afterEach(() => {
  Reflect.deleteProperty(navigator, 'clipboard');
});

async function open(language: 'en' | 'fr' = 'en') {
  const i18n = createInstance();
  await i18n.init({
    lng: language,
    resources: { en: { translation: en }, fr: { translation: fr } },
    interpolation: { escapeValue: false },
  });
  render(
    <I18nextProvider i18n={i18n}>
      <SmsSendingSettings lng={language} />
    </I18nextProvider>
  );
}
async function unfold(title: string) {
  const summary = await screen.findByText(title, { selector: 'summary span' });
  const details = summary.closest('details');
  if (!details) throw new Error(`Missing disclosure: ${title}`);
  details.open = true;
  fireEvent(details, new Event('toggle'));
  return details;
}
function fill(template: string, values: Record<string, string>): string {
  return Object.entries(values).reduce(
    (text, [key, value]) => text.replaceAll(`{{${key}}}`, value),
    template
  );
}
const paths = (double: typeof get) => double.mock.calls.map(call => String(call[0]));

it.each(['en', 'fr'] as const)(
  'explains the hand-off before anything is on, in %s, and reads nothing but the status',
  async language => {
    const text = (language === 'fr' ? fr : en).sms.sending;
    await open(language);
    const fold = await unfold(text.title);
    expect(within(fold).getByText(text.intro)).toBeVisible();
    expect(within(fold).getAllByRole('listitem').map(item => item.textContent)).toEqual([
      text.steps.write,
      text.steps.mail,
      text.steps.shortcut,
      text.steps.handed,
    ]);
    expect(
      within(fold).getByText(
        fill(text.connector_ready, { provider: text.providers.google, address: 'me@example.com' })
      )
    ).toBeVisible();
    const toggle = screen.getByRole('switch', { name: text.switch });
    // A line of the page, as the push's is: never hidden inside the fold.
    expect(toggle.closest('details')).toBeNull();
    expect(toggle).toHaveAttribute('aria-checked', 'false');
    expect(toggle).toHaveAccessibleDescription(text.switch_hint);
    expect(within(fold).queryByText(text.code_label)).toBeNull();
    expect(screen.queryByText(text.shortcut_title, { selector: 'summary span' })).toBeNull();
    expect(within(fold).queryByLabelText(text.test_label)).toBeNull();
    expect(new Set(paths(get))).toEqual(new Set(['/sms/sending']));
  }
);

it('turns sending on from the switch, then shows the masked code, the Shortcut and a test aimed at the verified number', async () => {
  await open();
  const fold = await unfold(copy.title);
  const toggle = screen.getByRole('switch', { name: copy.switch });
  toggle.focus();
  fireEvent.click(toggle);
  await waitFor(() => expect(toggle).toHaveAttribute('aria-checked', 'true'));
  expect(paths(post)).toEqual(['/sms/sending/activate']);
  expect(toggle).toHaveFocus();
  expect(within(fold).getByText(copy.code_label)).toBeVisible();
  expect(within(fold).getByText(copy.code_masked)).toBeVisible();
  // Nobody asked to see it: the code was never read.
  expect(paths(get)).not.toContain('/sms/sending/code');
  const guide = await unfold(copy.shortcut_title);
  expect(
    within(guide).getByText(
      fill(copy.shortcut.automation, {
        sender: 'me@example.com',
        destination: 'me@example.com',
        code: copy.code_placeholder,
      })
    )
  ).toBeVisible();
  expect(within(guide).getByText(copy.latency.google)).toBeVisible();
  await waitFor(() =>
    expect(within(fold).getByLabelText(copy.test_label)).toHaveValue('+33612345678')
  );
  expect(
    within(fold).getByText(fill(copy.counts_other, { count: '0', failed: '0', uncertain: '0' }))
  ).toBeVisible();
});

it('shows the code only when asked, hides it again, and replaces it only once confirmed', async () => {
  served = sendingStatus({ enabled: true, has_code: true });
  await open();
  const fold = await unfold(copy.title);
  expect(within(fold).getByText(copy.code_masked)).toBeVisible();
  fireEvent.click(within(fold).getByRole('button', { name: copy.code_show }));
  expect(await within(fold).findByText(CODE)).toBeVisible();
  const guide = await unfold(copy.shortcut_title);
  // Shown, the code fills the Shortcut's values; hidden, a placeholder stands in its place.
  expect(within(guide).getByText(fill(copy.shortcut.check, { code: CODE }))).toBeVisible();
  fireEvent.click(within(fold).getByRole('button', { name: copy.code_hide }));
  expect(screen.queryByText(CODE)).toBeNull();
  expect(
    within(guide).getByText(fill(copy.shortcut.check, { code: copy.code_placeholder }))
  ).toBeVisible();

  fireEvent.click(within(fold).getByRole('button', { name: copy.code_regenerate }));
  const doubt = await screen.findByRole('alertdialog', { name: copy.regenerate_title });
  expect(doubt).toHaveAccessibleDescription(copy.regenerate_body);
  fireEvent.click(within(doubt).getByRole('button', { name: en.common.cancel }));
  await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
  expect(paths(post)).not.toContain('/sms/sending/code/regenerate');

  fireEvent.click(within(fold).getByRole('button', { name: copy.code_regenerate }));
  const confirm = await screen.findByRole('alertdialog', { name: copy.regenerate_title });
  fireEvent.click(within(confirm).getByRole('button', { name: copy.regenerate_confirm }));
  expect(await within(fold).findByText(NEW_CODE)).toBeVisible();
  expect(paths(post)).toEqual(['/sms/sending/code/regenerate']);
});

it('copies the code it reads on demand, and says so when the browser has no clipboard', async () => {
  served = sendingStatus({ enabled: true, has_code: true });
  const writeText = vi.fn(async (_text: string) => undefined);
  Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
  await open();
  const fold = await unfold(copy.title);
  fireEvent.click(within(fold).getByRole('button', { name: copy.code_copy }));
  await waitFor(() => expect(writeText).toHaveBeenCalledWith(CODE));
  expect(toast.success).toHaveBeenCalledWith(copy.code_copied);

  // A plain-HTTP install has no Clipboard API: the copy fails out loud, never silently.
  Reflect.deleteProperty(navigator, 'clipboard');
  fireEvent.click(within(fold).getByRole('button', { name: copy.code_copy }));
  await waitFor(() => expect(toast.error).toHaveBeenCalledWith(copy.code_copy_failed));
});

it.each(['en', 'fr'] as const)(
  'says the sending setting cannot be read rather than hiding it, in %s',
  async language => {
    const text = (language === 'fr' ? fr : en).sms.sending;
    get.mockRejectedValue(new ApiError('Service unavailable', 503));
    await open(language);
    expect(await screen.findByRole('alert')).toHaveTextContent(text.unavailable);
    expect(screen.queryByRole('switch')).toBeNull();
  }
);

it('renders nothing where the instance does not offer sending', async () => {
  served = sendingStatus({ offered: false });
  await open();
  await waitFor(() => expect(paths(get)).toContain('/sms/sending'));
  await act(async () => {});
  expect(screen.queryByText(copy.title)).toBeNull();
  expect(screen.queryByRole('alert')).toBeNull();
});

it('reads nothing of sending while the operator switched it off', async () => {
  config.current = {
    features: { sms_enabled: true, telephony_enabled: true },
    capabilities: { sms: { enabled: true }, sms_sending: { enabled: false } },
  };
  await open();
  await act(async () => {
    await new Promise(resolve => setTimeout(resolve, 0));
  });
  expect(get).not.toHaveBeenCalled();
  expect(screen.queryByText(copy.title)).toBeNull();
  expect(screen.queryByRole('alert')).toBeNull();
});

it('asks telephony nothing where it is not offered: the test number stays the person’s to type', async () => {
  config.current = {
    features: { sms_enabled: true, telephony_enabled: true },
    capabilities: {
      sms: { enabled: true },
      sms_sending: { enabled: true },
      telephony: { enabled: false },
    },
  };
  served = sendingStatus({ enabled: true, has_code: true });
  await open();
  await unfold(copy.title);
  expect(await screen.findByRole('textbox', { name: copy.test_label })).toHaveValue('');
  expect(paths(get)).not.toContain('/telephony/identity');
});

it('says where a ready mailbox sends without inventing its provider or its delay', async () => {
  served = sendingStatus({ enabled: true, has_code: true, provider: null });
  await open();
  const fold = await unfold(copy.title);
  expect(
    within(fold).getByText(fill(copy.connector_ready_unnamed, { address: 'me@example.com' }))
  ).toBeVisible();
  const guide = await unfold(copy.shortcut_title);
  for (const latency of Object.values(copy.latency)) {
    expect(within(guide).queryByText(latency)).toBeNull();
  }
  for (const name of Object.values(copy.providers)) {
    expect(within(fold).queryByText(new RegExp(name))).toBeNull();
  }
});

it.each([
  ['none', copy.connector_none],
  ['no_address', copy.connector_no_address],
] as const)(
  'offers neither the Shortcut nor a test while the mailbox is %s, and says why',
  async (connector, reason) => {
    served = sendingStatus({
      enabled: true,
      has_code: true,
      connector,
      provider: connector === 'none' ? null : 'microsoft',
      address: null,
    });
    await open();
    const fold = await unfold(copy.title);
    expect(within(fold).getByText(reason)).toBeVisible();
    expect(screen.queryByText(copy.shortcut_title, { selector: 'summary span' })).toBeNull();
    expect(within(fold).queryByLabelText(copy.test_label)).toBeNull();
    // The person's switch and code stay theirs: turning off, or replacing the code, needs none.
    expect(screen.getByRole('switch', { name: copy.switch })).toBeVisible();
    expect(within(fold).getByText(copy.code_label)).toBeVisible();
  }
);

it('aims the test only at a typed number and states its hand-off as handed over, never as sent', async () => {
  served = sendingStatus({ enabled: true, has_code: true });
  person = identity({ phone_number: null, verified: false, verified_at: null });
  post.mockImplementation(async (path: string) => {
    if (path !== '/sms/sending/test') throw new Error(`unexpected act: ${path}`);
    const result: SmsSendResult = {
      submission_id: 'submission-1',
      outcomes: [
        { message_id: 'message-1', line: '+33612345678', state: 'emailed', error_code: null },
      ],
    };
    return result;
  });
  await open();
  const fold = await unfold(copy.title);
  await waitFor(() => expect(paths(get)).toContain('/telephony/identity'));
  const field = within(fold).getByLabelText(copy.test_label);
  expect(field).toHaveValue('');
  const action = within(fold).getByRole('button', { name: copy.test_action });
  expect(action).toHaveAttribute('aria-disabled', 'true');
  fireEvent.click(action);
  expect(post).not.toHaveBeenCalled();

  fireEvent.change(field, { target: { value: ' +33612345678 ' } });
  fireEvent.click(action);
  await waitFor(() => expect(paths(post)).toEqual(['/sms/sending/test']));
  expect(post.mock.calls[0][1]).toEqual({
    recipient: '+33612345678',
    idempotency_key: expect.any(String),
  });
  expect(
    await within(fold).findByText(`+33612345678 · ${en.sms.state.emailed}`)
  ).toBeVisible();
});

it('keeps the switch off, focused and explained when the server refuses to turn sending on', async () => {
  post.mockRejectedValueOnce(
    new ApiError('Refused', 409, { detail: { error_code: 'MAIL_CONNECTOR_NONE' } })
  );
  await open();
  const toggle = await screen.findByRole('switch', { name: copy.switch });
  toggle.focus();
  fireEvent.click(toggle);
  const refused = await screen.findByRole('alert');
  expect(refused).toHaveTextContent(en.sms.send.errors.mail_connector_none);
  expect(refused.closest('details')).toBeNull();
  expect(toggle).toHaveAttribute('aria-checked', 'false');
  expect(toggle).toHaveFocus();
  // Nothing to set up after a refusal: the fold opens only on a sending that is on.
  expect(
    screen.getByText(copy.title, { selector: 'summary span' }).closest('details')
  ).not.toHaveAttribute('open');
});

it('pauses on a changed mailbox until the person confirms their iPhone watches it', async () => {
  served = sendingStatus({
    enabled: true,
    has_code: true,
    destination_changed: true,
    address: 'new@example.com',
    destination: PHONE_MAILBOX,
    destination_custom: true,
  });
  await open();
  const fold = await unfold(copy.title);
  const notice = screen.getByRole('alert');
  expect(notice.closest('details')).toBeNull();
  expect(notice).toHaveTextContent(
    fill(copy.destination_changed, { sender: 'new@example.com', destination: PHONE_MAILBOX })
  );
  fireEvent.click(within(notice).getByRole('button', { name: copy.destination_confirm }));
  await waitFor(() => expect(within(fold).queryByRole('alert')).toBeNull());
  expect(paths(post)).toEqual(['/sms/sending/destination/confirm']);
});

it.each(['en', 'fr'] as const)(
  "says where the iPhone receives the commands — the mailbox's own address by default, in %s",
  async language => {
    const text = (language === 'fr' ? fr : en).sms.sending;
    await open(language);
    const fold = await unfold(text.title);
    const inbox = within(fold).getByRole('region', { name: text.inbox.title });
    expect(
      within(inbox).getByText(fill(text.inbox.own, { address: 'me@example.com' }))
    ).toBeVisible();
    expect(within(inbox).getByRole('button', { name: text.inbox.change })).toBeVisible();
    expect(within(inbox).queryByRole('button', { name: text.inbox.back })).toBeNull();
  }
);

it('proves another address by a code before it serves, keeping the focus where the person works', async () => {
  served = sendingStatus({ enabled: true, has_code: true });
  await open();
  const fold = await unfold(copy.title);
  const inbox = within(fold).getByRole('region', { name: copy.inbox.title });
  fireEvent.click(within(inbox).getByRole('button', { name: copy.inbox.change }));
  const field = within(inbox).getByLabelText(copy.inbox.label);
  await waitFor(() => expect(field).toHaveFocus());
  expect(field).toHaveAccessibleDescription(copy.inbox.hint);
  fireEvent.change(field, { target: { value: ` ${PHONE_MAILBOX} ` } });
  fireEvent.click(within(inbox).getByRole('button', { name: copy.inbox.send_code }));
  await waitFor(() => expect(paths(post)).toEqual(['/sms/sending/destination']));
  expect(post.mock.calls[0][1]).toEqual({ address: PHONE_MAILBOX });

  // The code's validity is told in the account's zone, never in UTC.
  const sentence = await within(inbox).findByText(
    fill(copy.inbox.pending, {
      address: PHONE_MAILBOX,
      time: new Intl.DateTimeFormat('en', { timeZone: 'Europe/Paris', timeStyle: 'short' }).format(
        new Date(UNTIL)
      ),
    })
  );
  expect(sentence).toHaveTextContent(/11:15/);
  const proof = within(inbox).getByLabelText(copy.inbox.code_label);
  await waitFor(() => expect(proof).toHaveFocus());

  // An incomplete code never spends one of the few attempts.
  const confirm = within(inbox).getByRole('button', { name: copy.inbox.confirm });
  fireEvent.change(proof, { target: { value: '12345' } });
  expect(confirm).toHaveAttribute('aria-disabled', 'true');
  fireEvent.click(confirm);
  expect(paths(post)).toEqual(['/sms/sending/destination']);

  fireEvent.change(proof, { target: { value: '123 456' } });
  expect(confirm).not.toHaveAttribute('aria-disabled');
  fireEvent.click(confirm);
  await waitFor(() =>
    expect(paths(post)).toEqual(['/sms/sending/destination', '/sms/sending/destination/verify'])
  );
  expect(post.mock.calls[1][1]).toEqual({ code: PROOF });
  expect(
    await within(inbox).findByText(fill(copy.inbox.custom, { address: PHONE_MAILBOX }))
  ).toBeVisible();
  expect(within(inbox).getByRole('button', { name: copy.inbox.back })).toBeVisible();
  // Sending waits for the person's word that the Shortcut follows the new route: said at
  // the head, beside the switch, where nobody has to open the fold to learn it.
  expect(await screen.findByRole('alert')).toHaveTextContent(
    fill(copy.destination_changed, { sender: 'me@example.com', destination: PHONE_MAILBOX })
  );
});

it('tells a wrong code beside its field once, and keeps what was typed', async () => {
  served = sendingStatus({
    destination_pending: PHONE_MAILBOX,
    destination_pending_until: UNTIL,
  });
  await open();
  const fold = await unfold(copy.title);
  const inbox = within(fold).getByRole('region', { name: copy.inbox.title });
  const proof = within(inbox).getByLabelText(copy.inbox.code_label);
  fireEvent.change(proof, { target: { value: '654321' } });
  fireEvent.click(within(inbox).getByRole('button', { name: copy.inbox.confirm }));
  // The field's own error, as the primitive ties it: invalid, and described by the reason.
  await waitFor(() => expect(proof).toHaveAttribute('aria-invalid', 'true'));
  expect(proof).toHaveAccessibleDescription(
    expect.stringContaining(en.sms.send.errors.destination_code_wrong)
  );
  expect(proof).toHaveValue('654321');
  expect(
    screen
      .getAllByRole('alert')
      .filter(alert => alert.textContent?.includes(en.sms.send.errors.destination_code_wrong))
  ).toHaveLength(1);
});

it('refuses what is not one address beside the field, and keeps the form open', async () => {
  post.mockRejectedValueOnce(
    new ApiError('Refused', 422, {
      detail: { type: 'sms_destination_invalid', loc: ['body', 'address'], msg: 'x', ctx: {} },
    })
  );
  await open();
  const fold = await unfold(copy.title);
  const inbox = within(fold).getByRole('region', { name: copy.inbox.title });
  fireEvent.click(within(inbox).getByRole('button', { name: copy.inbox.change }));
  const field = within(inbox).getByLabelText(copy.inbox.label);
  fireEvent.change(field, { target: { value: 'jeanne@outlook' } });
  fireEvent.click(within(inbox).getByRole('button', { name: copy.inbox.send_code }));
  await waitFor(() => expect(field).toHaveAttribute('aria-invalid', 'true'));
  expect(field).toHaveAccessibleDescription(
    expect.stringContaining(en.sms.send.errors.destination_invalid)
  );
  expect(field).toHaveValue('jeanne@outlook');
});

it('calls off a change in flight and gives the focus back to where it started', async () => {
  served = sendingStatus({
    destination_pending: PHONE_MAILBOX,
    destination_pending_until: UNTIL,
  });
  await open();
  const fold = await unfold(copy.title);
  const inbox = within(fold).getByRole('region', { name: copy.inbox.title });
  fireEvent.click(within(inbox).getByRole('button', { name: copy.inbox.call_off }));
  await waitFor(() => expect(paths(del)).toEqual(['/sms/sending/destination/pending']));
  const change = await within(inbox).findByRole('button', { name: copy.inbox.change });
  await waitFor(() => expect(change).toHaveFocus());
  expect(within(inbox).queryByLabelText(copy.inbox.code_label)).toBeNull();
});

it("goes back to the mailbox's own address, and the guide stops naming the other one", async () => {
  served = sendingStatus({
    enabled: true,
    has_code: true,
    destination: PHONE_MAILBOX,
    destination_custom: true,
  });
  await open();
  const fold = await unfold(copy.title);
  const guide = await unfold(copy.shortcut_title);
  expect(
    within(guide).getByText(
      fill(copy.shortcut.automation, {
        sender: 'me@example.com',
        destination: PHONE_MAILBOX,
        code: copy.code_placeholder,
      })
    )
  ).toBeVisible();
  // How fast another mailbox reaches the iPhone is not the sender's to tell.
  for (const latency of Object.values(copy.latency)) {
    expect(within(guide).queryByText(latency)).toBeNull();
  }
  const inbox = within(fold).getByRole('region', { name: copy.inbox.title });
  fireEvent.click(within(inbox).getByRole('button', { name: copy.inbox.back }));
  await waitFor(() => expect(paths(del)).toEqual(['/sms/sending/destination']));
  expect(
    await within(inbox).findByText(fill(copy.inbox.own, { address: 'me@example.com' }))
  ).toBeVisible();
  expect(within(guide).getByText(copy.latency.google)).toBeVisible();
});

it('offers no other address while no mailbox can send the code', async () => {
  served = sendingStatus({ connector: 'none', provider: null, address: null, destination: null });
  await open();
  const fold = await unfold(copy.title);
  const inbox = within(fold).getByRole('region', { name: copy.inbox.title });
  expect(within(inbox).queryByRole('button', { name: copy.inbox.change })).toBeNull();
});

it('stands under the push as a line of its own, the fold closed while nothing asks to open it', async () => {
  await open();
  const toggle = await screen.findByRole('switch', { name: copy.switch });
  expect(toggle.closest('details')).toBeNull();
  const summary = await screen.findByText(copy.title, { selector: 'summary span' });
  expect(summary.closest('details')?.open).toBe(false);
  // The switch comes before the fold, in reading order.
  expect(toggle.compareDocumentPosition(summary) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

it('opens the fold on what comes next once sending is on: the code and the Shortcut', async () => {
  await open();
  const toggle = await screen.findByRole('switch', { name: copy.switch });
  toggle.focus();
  fireEvent.click(toggle);
  await waitFor(() => expect(toggle).toHaveAttribute('aria-checked', 'true'));
  const summary = screen.getByText(copy.title, { selector: 'summary span' });
  await waitFor(() => expect(summary.closest('details')?.open).toBe(true));
  expect(screen.getByText(copy.code_label)).toBeVisible();
  expect(toggle).toHaveFocus();
});

it('opens the fold by itself on an address that is not the mailbox\'s own', async () => {
  served = sendingStatus({
    enabled: true,
    has_code: true,
    destination: PHONE_MAILBOX,
    destination_custom: true,
  });
  await open();
  const summary = await screen.findByText(copy.title, { selector: 'summary span' });
  expect(summary.closest('details')?.open).toBe(true);
});
