/**
 * Sending SMS through the person's iPhone (spec 2026-11-18, § 5.2, § 5.4, § 5.7; amendment
 * 2026-11-19), keyboard only, at a phone's width and a desk's:
 *
 * - Settings › SMS: the switch turns sending on, the code is shown only when asked, another
 *   address is proven by the code it receives, and sending waits for the person's word that the
 *   Shortcut follows — the Shortcut's values then name both addresses;
 * - the SMS page: « New SMS » chooses a contact's mobile line, sends, and tells each hand-off
 *   as « handed to your iPhone », never « sent »;
 * - a person's thread reads newest first like every SMS list, older pages below (owner,
 *   2026-11-19), and carries no answer field of its own (owner, 2026-11-24);
 * - a received SMS's « Reply » (`?reply=1`, a notification's button): once the answer is handed
 *   over, the page returns to its normal display — the message lets go of the address, what
 *   became of the answer is said by a notice, the keyboard lands on the archive, and a reload
 *   never reopens anything (owner, 2026-12-14).
 */
import { test, expect, idleNotificationStream } from '../fixtures';
import { appConfig } from '../fixtures/dashboard-shell';
import type { MockRoute } from '../fixtures/api-mock';
import { smsSendingStatus } from '../fixtures/sms-sending';
import { scanPage } from '../a11y/scan';
import { keepShot } from '../fixtures/evidence';
import { expectNoOverflow } from './overflow-report';
import type { SmsSendingStatus } from '../../src/types/sms';

const STAMP = '2026-11-19T08:00:00Z';
const CODE = 'Ab3dEf6hIj9kLm2nOp5qRs8tUv1wXy4z';
const PROOF = '123456';
const PHONE_MAILBOX = 'jeanne.phone@icloud.example';

const smsShell: MockRoute[] = [
  idleNotificationStream,
  {
    url: '**/api/v1/config',
    json: {
      ...appConfig,
      features: { ...appConfig.features, sms_enabled: true },
      // As the server publishes them: every capability, sending included (its own switch).
      capabilities: {
        sms: { enabled: true, family: 'knowledge' },
        sms_sending: { enabled: true, family: 'knowledge' },
      },
    },
  },
  {
    url: '**/api/v1/sms/senders**',
    json: { items: [], total: 0, as_of: STAMP, revision: 1, next_cursor: null },
  },
  {
    url: '**/api/v1/sms/search',
    method: 'POST',
    json: { items: [], total: 0, revision: 1, as_of: STAMP, next_cursor: null },
  },
  {
    url: '**/api/v1/sms/display-search',
    method: 'POST',
    json: { items: [], total: 0, revision: 1, as_of: STAMP, next_cursor: null },
  },
  {
    url: '**/api/v1/sms/settings',
    json: {
      preferences: { ingestion_enabled: true, assistant_enabled: false },
      usage: {
        message_count: 0,
        receipt_count: 0,
        logical_bytes: 0,
        max_logical_bytes: 2048,
        max_receipts: 100,
        last_received_at: null,
      },
      device_deliveries: { pending: 0, sending: 0, sent: 0, failed: 0, unknown: 0, cancelled: 0 },
      sent: { total: 3, emailed: 2, failed: 0, unknown: 1, in_progress: 0 },
    },
  },
  {
    url: '**/api/v1/sms/tokens**',
    json: { tokens: [], total: 0, as_of: STAMP, next_cursor: null },
  },
  {
    url: '**/api/v1/sms/blocked-senders**',
    json: { blocks: [], total: 0, as_of: STAMP, next_cursor: null },
  },
  // Telephony is off on this instance: the test number is typed, never prefilled.
  { url: '**/api/v1/telephony/identity', status: 404, json: { detail: 'Not Found' } },
];

/** The received SMS a notification's « Reply » opens on, from a number LIA can answer. */
const REPLY_LINE = '+33612345678';
const REPLY_ID = '00000000-0000-4000-8000-0000000000a1';

/** The SMS page with sending set up, that SMS, and the send route recording what leaves. */
function replyRoutes(sent: unknown[]): MockRoute[] {
  return [
    ...smsShell,
    { url: '**/api/v1/sms/sending', json: smsSendingStatus({ enabled: true, has_code: true }) },
    {
      url: `**/api/v1/sms/${REPLY_ID}`,
      json: {
        id: REPLY_ID,
        direction: 'in',
        state: null,
        author: null,
        in_reply_to_id: null,
        error_code: null,
        received_at: STAMP,
        body: 'Are we still on for lunch?',
        sender: REPLY_LINE,
        display_name: 'Alice',
        identity_source: 'contact',
        identity_state: 'resolved',
        relation_key: 'alice',
        date_kind: 'received',
        origin: 'iphone',
      },
    },
    {
      url: '**/api/v1/sms/send',
      method: 'POST',
      handler: route => {
        sent.push(route.request().postDataJSON());
        return route.fulfill({
          json: {
            submission_id: 'submission-1',
            outcomes: [{ message_id: 'm1', line: REPLY_LINE, state: 'emailed', error_code: null }],
          },
        });
      },
    },
  ];
}

for (const width of [390, 1280]) {
  test(`SMS sending set up and proven, keyboard only @ ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.setViewportSize({ width, height: 950 });
    await authenticate({ language: 'en', timezone: 'Europe/Paris' });
    let status: SmsSendingStatus = smsSendingStatus();
    const acts: { path: string; body: unknown }[] = [];
    const record = (path: string, body: unknown) => acts.push({ path, body });
    await mockApi([
      ...smsShell,
      { url: '**/api/v1/sms/sending', handler: route => route.fulfill({ json: status }) },
      {
        url: '**/api/v1/sms/sending/activate',
        method: 'POST',
        handler: route => {
          record('activate', null);
          status = { ...status, enabled: true, has_code: true };
          return route.fulfill({ json: status });
        },
      },
      { url: '**/api/v1/sms/sending/code', json: { code: CODE } },
      {
        url: '**/api/v1/sms/sending/destination',
        method: 'POST',
        handler: route => {
          const body: unknown = route.request().postDataJSON();
          record('destination', body);
          status = {
            ...status,
            destination_pending: PHONE_MAILBOX,
            destination_pending_until: '2026-11-19T10:15:00Z',
          };
          return route.fulfill({ json: status });
        },
      },
      {
        url: '**/api/v1/sms/sending/destination/verify',
        method: 'POST',
        handler: route => {
          const body: unknown = route.request().postDataJSON();
          record('verify', body);
          status = {
            ...status,
            destination: PHONE_MAILBOX,
            destination_custom: true,
            destination_pending: null,
            destination_pending_until: null,
            destination_changed: true,
          };
          return route.fulfill({ json: status });
        },
      },
      {
        url: '**/api/v1/sms/sending/destination/confirm',
        method: 'POST',
        handler: route => {
          record('confirm', null);
          status = { ...status, destination_changed: false };
          return route.fulfill({ json: status });
        },
      },
    ]);
    await page.goto('/en/dashboard/settings?section=sms');
    const section = page.locator('#settings-section-sms');
    // The statistics count what LIA handed over beside what arrived (owner, 2026-11-19).
    await expect(section.getByText('0 SMS received', { exact: true })).toBeVisible();
    await expect(section.getByText('3 SMS sent from LIA', { exact: true })).toBeVisible();
    await expect(
      section.getByText(
        'Handed to your iPhone: 2 · Not handed over: 0 · Uncertain: 1 · On the way: 0',
        { exact: true }
      )
    ).toBeVisible();
    // The page's own line, right under the push's: no fold to open first (owner, 2026-11-19).
    const toggle = section.getByRole('switch', { name: 'Send SMS from LIA', exact: true });
    await expect(toggle).toBeVisible();
    await toggle.focus();
    await page.keyboard.press('Space');
    await expect(toggle).toBeChecked();
    await expect(toggle).toBeFocused();
    // The fold opened by itself on what comes next.
    await expect(section.getByText('Your sending code')).toBeVisible();
    await expect(section.getByText(CODE)).toHaveCount(0);
    await section.getByRole('button', { name: 'Show', exact: true }).focus();
    await page.keyboard.press('Enter');
    await expect(section.getByText(CODE, { exact: true })).toBeVisible();

    const inbox = section.getByRole('region', { name: 'Where your iPhone receives the commands' });
    await inbox.getByRole('button', { name: 'Use another address' }).focus();
    await page.keyboard.press('Enter');
    const address = inbox.getByRole('textbox', { name: 'Address your iPhone receives' });
    await expect(address).toBeFocused();
    await page.keyboard.type(PHONE_MAILBOX);
    await page.keyboard.press('Enter');
    await expect(inbox.getByText(`A code was sent to ${PHONE_MAILBOX}`)).toBeVisible();
    const proof = inbox.getByRole('textbox', { name: 'Code received' });
    await expect(proof).toBeFocused();
    await page.keyboard.type(PROOF);
    await page.keyboard.press('Enter');
    await expect(inbox.getByText(`${PHONE_MAILBOX}, an address you proved yours.`)).toBeVisible();

    const paused = section.getByRole('alert').filter({ hasText: 'Commands now go from' });
    await expect(paused).toBeVisible();
    await paused.getByRole('button', { name: 'My Shortcut follows' }).focus();
    await page.keyboard.press('Enter');
    await expect(paused).toHaveCount(0);

    const guide = section.locator('summary').filter({ hasText: 'Shortcut, step by step' });
    await guide.focus();
    await page.keyboard.press('Enter');
    await expect(
      section.getByText(
        `Sender jeanne@outlook.example, Recipient ${PHONE_MAILBOX}, Subject contains ${CODE}`,
        { exact: false }
      )
    ).toBeVisible();

    expect(acts).toEqual([
      { path: 'activate', body: null },
      { path: 'destination', body: { address: PHONE_MAILBOX } },
      { path: 'verify', body: { code: PROOF } },
      { path: 'confirm', body: null },
    ]);
    const { blocking, summary } = await scanPage(page, testInfo, `sms-sending-settings-${width}`);
    expect(blocking, summary).toHaveLength(0);
    await expectNoOverflow(page, `sms-sending-settings-${width}`);
    expect(errors).toEqual([]);
  });

  test(`A new SMS to a contact's mobile line, keyboard only @ ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.setViewportSize({ width, height: 950 });
    await authenticate({ language: 'en', timezone: 'Europe/Paris' });
    const sent: unknown[] = [];
    await mockApi([
      ...smsShell,
      {
        url: '**/api/v1/sms/sending',
        json: smsSendingStatus({ enabled: true, has_code: true }),
      },
      {
        url: '**/api/v1/sms/recipients**',
        handler: route => {
          const query = new URL(route.request().url()).searchParams.get('q') ?? '';
          return route.fulfill({
            json: {
              query,
              suggestions: query === 'Ali' ? [{ name: 'Alice', line: '+33612345678' }] : [],
              typed: null,
              truncated: false,
            },
          });
        },
      },
      {
        url: '**/api/v1/sms/send',
        method: 'POST',
        handler: route => {
          sent.push(route.request().postDataJSON());
          return route.fulfill({
            json: {
              submission_id: 'submission-1',
              outcomes: [
                { message_id: 'm1', line: '+33612345678', state: 'emailed', error_code: null },
              ],
            },
          });
        },
      },
    ]);
    await page.goto('/en/dashboard/sms');
    const open = page.getByRole('button', { name: 'New SMS', exact: true });
    await open.focus();
    await page.keyboard.press('Enter');
    const dialog = page.getByRole('dialog', { name: 'New SMS' });
    await expect(dialog).toBeVisible();
    const recipients = dialog.getByRole('combobox', { name: 'Recipients' });
    await recipients.focus();
    await page.keyboard.type('Ali');
    await expect(dialog.getByRole('option', { name: /Alice/ })).toBeVisible();
    await page.keyboard.press('ArrowDown');
    await page.keyboard.press('Enter');
    await expect(dialog.getByRole('list', { name: 'Recipients' })).toContainText('Alice');
    await dialog.getByRole('textbox', { name: 'Message' }).focus();
    await page.keyboard.type('On se voit à 18 h ?');
    await dialog.getByRole('button', { name: 'Send', exact: true }).focus();
    await page.keyboard.press('Enter');
    const outcomes = dialog.getByRole('list', { name: 'What became of each SMS' });
    await expect(outcomes).toContainText('Handed to your iPhone');
    await expect(outcomes).not.toContainText(/\bsent\b/i);
    expect(sent).toEqual([
      {
        recipients: ['+33612345678'],
        body: 'On se voit à 18 h ?',
        idempotency_key: expect.any(String),
      },
    ]);
    const { blocking, summary } = await scanPage(page, testInfo, `sms-new-${width}`);
    expect(blocking, summary).toHaveLength(0);
    await expectNoOverflow(page, `sms-new-${width}`);
    expect(errors).toEqual([]);
  });

  test(`A thread reads newest first, with no answer field, keyboard only @ ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.setViewportSize({ width, height: 950 });
    await authenticate({ language: 'en', timezone: 'Europe/Paris' });
    const line = '+33612345678';
    const message = (id: number, direction: 'in' | 'out', at: string, body: string) => ({
      id: `00000000-0000-4000-8000-00000000000${id}`,
      direction,
      state: direction === 'out' ? 'emailed' : null,
      author: direction === 'out' ? 'person' : null,
      in_reply_to_id: null,
      error_code: null,
      received_at: at,
      body,
      sender: line,
      display_name: 'Alice',
      identity_source: 'contact',
      identity_state: 'resolved',
      relation_key: 'alice',
      date_kind: direction === 'out' ? 'captured' : 'received',
      origin: direction === 'out' ? 'lia' : 'iphone',
    });
    // The server pages newest first; the page keeps that order (owner, 2026-11-19).
    const latest = [
      message(3, 'out', '2026-11-19T09:00:00Z', 'Got it, see you there'),
      message(2, 'in', '2026-11-19T08:00:00Z', 'Are we still on for lunch?'),
      message(1, 'in', '2026-11-18T17:00:00Z', 'Hello from Alice'),
    ];
    const older = [message(0, 'in', '2026-11-17T10:00:00Z', 'Are you around?')];
    await mockApi([
      ...smsShell,
      { url: '**/api/v1/sms/sending', json: smsSendingStatus({ enabled: true, has_code: true }) },
      {
        url: '**/api/v1/sms/senders**',
        json: {
          items: [
            {
              id: latest[0].id,
              sender: line,
              display_name: 'Alice',
              identity_source: 'contact',
              identity_state: 'resolved',
              relation_key: 'alice',
              total: 4,
              latest_at: latest[0].received_at,
              senders: [line],
              latest_direction: 'out',
              grouped: true,
            },
          ],
          total: 1,
          as_of: STAMP,
          revision: 1,
          next_cursor: null,
        },
      },
      {
        url: '**/api/v1/sms/search',
        method: 'POST',
        handler: route => {
          const body: unknown = route.request().postDataJSON();
          const paged = typeof body === 'object' && body !== null && 'cursor' in body;
          return route.fulfill({
            json: paged
              ? { items: older, total: 4, revision: 1, as_of: STAMP, next_cursor: null }
              : { items: latest, total: 4, revision: 1, as_of: STAMP, next_cursor: 'older' },
          });
        },
      },
    ]);
    await page.goto('/en/dashboard/sms');
    const main = page.locator('main');
    const bySender = main.getByRole('button', { name: 'By sender', exact: true });
    await bySender.focus();
    await page.keyboard.press('Enter');
    const thread = main.locator('summary').filter({ hasText: 'Alice' });
    await thread.focus();
    await page.keyboard.press('Enter');
    const top = async (text: string) => {
      const box = await main.getByText(text, { exact: true }).boundingBox();
      expect(box, text).not.toBeNull();
      return box!.y;
    };
    await expect(main.getByText('Got it, see you there', { exact: true })).toBeVisible();
    const [newest, middle, oldest] = [
      await top('Got it, see you there'),
      await top('Are we still on for lunch?'),
      await top('Hello from Alice'),
    ];
    expect(newest).toBeLessThan(middle);
    expect(middle).toBeLessThan(oldest);
    // No answer field under a thread (owner, 2026-11-24); older pages come below.
    const answer = main.getByRole('textbox', { name: 'Message', exact: true });
    await expect(answer).toHaveCount(0);
    const olderButton = main.getByRole('button', { name: 'Older messages', exact: true });
    expect((await olderButton.boundingBox())!.y).toBeGreaterThan(oldest);
    const { blocking, summary } = await scanPage(page, testInfo, `sms-thread-${width}`);
    expect(blocking, summary).toHaveLength(0);
    await expectNoOverflow(page, `sms-thread-${width}`);

    await olderButton.focus();
    await page.keyboard.press('Enter');
    await expect(main.getByText('Are you around?', { exact: true })).toBeVisible();
    await expect(answer).toHaveCount(0);
    const latestButton = main.getByRole('button', { name: 'Latest messages', exact: true });
    expect((await latestButton.boundingBox())!.y).toBeLessThan(await top('Are you around?'));
    await latestButton.focus();
    await page.keyboard.press('Enter');
    await expect(main.getByText('Got it, see you there', { exact: true })).toBeVisible();
    await expect(answer).toHaveCount(0);
    expect(errors).toEqual([]);
  });

  test(`A notification's « Reply » returns to the page once answered, keyboard only @ ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.setViewportSize({ width, height: 950 });
    await authenticate({ language: 'en', timezone: 'Europe/Paris' });
    const line = REPLY_LINE;
    const id = REPLY_ID;
    const sent: unknown[] = [];
    await mockApi(replyRoutes(sent));
    // The address a received SMS's notification opens on « Reply ».
    await page.goto(`/en/dashboard/sms?message=${id}&reply=1`);
    const focused = page.locator('main div[tabindex="-1"][aria-label="My SMS"]');
    const field = focused.getByRole('textbox', { name: 'Message', exact: true });
    await expect(field).toBeVisible();
    await field.focus();
    await page.keyboard.type('Yes, see you at noon');
    await focused.locator('button[type="submit"]').focus();
    await page.keyboard.press('Enter');

    // What became of the answer is said once: « handed to your iPhone », never « sent ».
    await expect(page.getByText('Handed to your iPhone', { exact: true })).toBeVisible();
    expect(sent).toEqual([
      {
        recipients: [line],
        body: 'Yes, see you at noon',
        in_reply_to: id,
        idempotency_key: expect.any(String),
      },
    ]);
    // The message the notification named leaves with its answer: the page's normal display, the
    // keyboard on the archive, never on the page.
    await expect(focused).toHaveCount(0);
    await expect(field).toHaveCount(0);
    await expect(page.locator('main div[tabindex="-1"][aria-label="View my SMS"]')).toBeFocused();
    // The address lets go of what named the message: a reload shows the page as it is.
    await expect(page).toHaveURL(/\/en\/dashboard\/sms$/);
    const { blocking, summary } = await scanPage(page, testInfo, `sms-reply-closed-${width}`);
    expect(blocking, summary).toHaveLength(0);
    await expectNoOverflow(page, `sms-reply-closed-${width}`);
    await keepShot(page, `sms-reply-returned-${width}.png`);
    await page.reload();
    await expect(page.locator('main div[tabindex="-1"][aria-label="View my SMS"]')).toBeVisible();
    await expect(focused).toHaveCount(0);
    await expect(field).toHaveCount(0);
    expect(errors).toEqual([]);
  });

  test(`A notification's « Reply » given up on closes with « Cancel », keyboard only @ ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.setViewportSize({ width, height: 950 });
    await authenticate({ language: 'en', timezone: 'Europe/Paris' });
    const sent: unknown[] = [];
    await mockApi(replyRoutes(sent));
    await page.goto(`/en/dashboard/sms?message=${REPLY_ID}&reply=1`);
    const focused = page.locator('main div[tabindex="-1"][aria-label="My SMS"]');
    const field = focused.getByRole('textbox', { name: 'Message', exact: true });
    await expect(field).toBeVisible();
    await field.focus();
    await page.keyboard.type('Actually, never mind');
    const cancel = focused.getByRole('button', { name: 'Cancel', exact: true });
    const send = focused.locator('button[type="submit"]');
    // In reading order « Cancel », then the act; on a phone the act stands on top.
    const cancelBox = await cancel.boundingBox();
    const sendBox = await send.boundingBox();
    expect(cancelBox, 'Cancel').not.toBeNull();
    expect(sendBox, 'Reply').not.toBeNull();
    if (width < 640) expect(sendBox!.y).toBeLessThan(cancelBox!.y);
    else expect(cancelBox!.x).toBeLessThan(sendBox!.x);
    const { blocking, summary } = await scanPage(page, testInfo, `sms-reply-cancel-${width}`);
    expect(blocking, summary).toHaveLength(0);
    await expectNoOverflow(page, `sms-reply-cancel-${width}`);

    await cancel.focus();
    await page.keyboard.press('Enter');
    // Nothing left and nothing is said of it: the field is gone, the focus on what reopens it.
    await expect(field).toHaveCount(0);
    await expect(cancel).toHaveCount(0);
    const reopen = focused.getByRole('button', { name: 'Reply', exact: true });
    await expect(reopen).toBeFocused();
    await expect(focused.getByRole('list', { name: 'What became of each SMS' })).toHaveCount(0);
    expect(sent).toEqual([]);
    // The address lets `reply` go here too: a reload never reopens a field given up on.
    await expect(page).toHaveURL(new RegExp(`/en/dashboard/sms\\?message=${REPLY_ID}$`));

    // Reopened from the keyboard, the field starts empty.
    await page.keyboard.press('Enter');
    await expect(field).toBeVisible();
    await expect(field).toHaveValue('');
    await page.reload();
    await expect(focused.getByText('Are we still on for lunch?', { exact: true })).toBeVisible();
    await expect(field).toHaveCount(0);
    expect(errors).toEqual([]);
  });
}
