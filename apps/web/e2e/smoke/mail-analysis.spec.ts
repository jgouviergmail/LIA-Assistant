/**
 * The inbox analysis above the Tools' mailbox, hermetic (2026-11-24, mock-ups v12).
 *
 * The API is played by the spec: one ready Gmail mailbox, and an analysis holding an urgent
 * mail with an overlap, an action, a bill and some noise. Proven: folded, the bar is one line
 * just above the mailbox; unfolded on a 1440 × 900 screen, the panel and the mailbox both stand
 * whole in the window — the page does not scroll —, the table reads its columns, the bills and
 * the noise in their sections; on a 390 px phone in dark, the cards leave nothing past the right
 * edge; axe finds nothing on the bar, the panel and the dialog of « Analyse » (the whole inbox), which
 * says the count and the cost before the person confirms. A mail inviting the reader to dinner
 * on a day it gives opens the calendar's own form prefilled — its day, the place read in the
 * address book for the one contact the name finds — and nothing is written before Save. The
 * unneeded mails shown are deleted in one act, asked first; a mail is classed by the person, its
 * sender remembered; a list is left in one click from one of its mails.
 */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';

import { test, expect } from '../fixtures';
import type { MockRoute } from '../fixtures/api-mock';
import { appConfig } from '../fixtures/dashboard-shell';
import { keepShot } from '../fixtures/evidence';
import { slideFinger } from '../fixtures/touch';
import { expectNoOverflow, prepareTheme } from './overflow-report';

const RAIL = {
  tools: ['mail', 'calendar', 'tasks', 'contacts', 'files', 'lights'].map(tool =>
    tool === 'mail'
      ? {
          tool,
          state: 'ready',
          provider: 'google_gmail',
          features: ['mark_read', 'drafts', 'labels'],
          // As the server publishes it: how many figures one read may name (ADR-414).
          bounds: { search_max_chars: 500, counts_folders_max: 40 },
        }
      : { tool, state: 'not_connected', provider: null, features: [], bounds: {} }
  ),
  limits: {
    page_size: 25,
    bulk_max_items: 50,
    download_max_bytes: 26214400,
    upload_max_bytes: 26214400,
    calendar_window_max_events: 500,
    send_undo_seconds: 0,
    draft_autosave_seconds: 0,
    search_max_chars: 500,
    assist_text_max_chars: 8000,
    assist_instruction_max_chars: 500,
  },
};

/**
 * The instant every journey of this file is played at, and the page's clock (`beforeEach`):
 * a Wednesday at noon in Paris, the account's zone. Dated from the REAL clock, a mail received
 * thirty minutes earlier read « yesterday » from 00:00 to 00:30 Paris and its card missed the
 * « today » this file reads (the v7.0.0 CI run reached it at 00:01). Pinned, a mail's day is
 * the same words whatever hour the suite runs; the clock still flows from there.
 */
const NOW = Date.parse('2026-12-02T11:00:00Z');
const minutesAgo = (minutes: number) => new Date(NOW - minutes * 60_000).toISOString();

test.beforeEach(async ({ page }) => {
  await page.clock.install({ time: NOW });
});

function row(id: string, overrides: Record<string, unknown>) {
  return {
    id,
    message_id: `m-${id}`,
    thread_id: `t-${id}`,
    received_at: minutesAgo(30),
    sender_name: 'Claire Martin',
    sender_address: 'claire.martin@example.org',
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
    label: null as { kind: string; ref: string; name: string } | null,
    ...overrides,
  };
}

const ROWS = [
  row('claire', {
    sender_kind: 'contact',
    sender_contact_name: 'Claire Martin',
    summary:
      'Claire, your colleague in finance, asks you to confirm the budget meeting on Thursday ' +
      'at 2 pm before Wednesday noon, to book the room. You also owe her the Q4 forecast.',
  }),
  row('clinic', {
    received_at: minutesAgo(120),
    sender_name: 'Dr Lefèvre’s practice',
    sender_address: 'appointments@clinic.example.org',
    summary:
      'Your appointment tomorrow moves from 9 am to 11 am; please confirm today. Your 8:15 ' +
      'departure reminder should move too.',
    in_the_way: [
      {
        kind: 'event',
        target: 'e1',
        container: 'primary',
        title: 'Team meeting',
        when: '11:30 – 12:30',
      },
    ],
  }),
  row('thomas', {
    category: 'action',
    priority: 'normal',
    received_at: minutesAgo(60 * 16),
    sender_name: 'Thomas Girard',
    sender_address: 'thomas@example.org',
    summary: 'Thomas invites you to dinner on Saturday at 8 pm and waits for your answer.',
  }),
  row('fibre', {
    category: 'billing',
    nature: 'billing',
    priority: 'normal',
    received_at: minutesAgo(180),
    sender_name: 'Fibre Plus',
    sender_address: 'billing@fibreplus.example.org',
    summary: 'Your November invoice is available.',
    bill: {
      merchant: 'Fibre Plus',
      subject: 'Internet subscription, November',
      direction: 'debit',
      amount: '34.99',
      currency: 'EUR',
      recurrence: 'monthly',
      payment: 'automatic',
    },
  }),
  row('promo', {
    category: 'noise',
    nature: 'noise',
    priority: 'normal',
    received_at: minutesAgo(240),
    sender_name: 'Home & Style',
    sender_address: 'news@homestyle.example.org',
    summary: 'Up to 40 % off the winter collection until Sunday.',
  }),
];

const PANEL = {
  available: true,
  enabled: true,
  since_on: new Date(NOW).toISOString().slice(0, 10),
  whole_inbox: false,
  attachment_text_enabled: true,
  paused: false,
  mailbox: 'connected',
  read: {
    synced_at: minutesAgo(5),
    requested_at: minutesAgo(6),
    failures: 0,
    error_code: null as string | null,
    more_to_read: false,
  },
  today: { mails: 46, cost_eur: 0.009 },
  under_way: 0,
  stopped: false,
  counts: {
    by_category: { urgent: 2, action: 1, important: 0, information: 0, billing: 1, noise: 1 },
    pending: 0,
    failed: 0,
    unjudged: 0,
    total: 5,
  },
  rows: ROWS,
  matching: 5,
  limit: 25,
  offset: 0,
  tracked_max: 1000,
};

const MESSAGES = ROWS.map(item => ({
  id: item.message_id,
  thread_id: item.thread_id,
  sender: { name: item.sender_name, address: item.sender_address },
  subject: item.subject,
  snippet: item.summary,
  received_at: item.received_at,
  is_read: true,
  is_starred: false,
  has_attachments: false,
  label_ids: [],
}));

interface Played {
  /** The paths the panel posted to, in order. */
  posted: string[];
  /** The bodies of « Analyse » (the whole inbox), in order. */
  asked: unknown[];
  /** Every body sent, with its method and path, in order. */
  sent: { method: string; path: string; body: unknown }[];
  /** How many times the panel was read. */
  panelReads: number;
}

/** The panel holding one mail only, its counts said for it. */
const ONE_MAIL = {
  ...PANEL,
  rows: ROWS.slice(0, 1),
  matching: 1,
  counts: {
    by_category: { urgent: 1, action: 0, important: 0, information: 0, billing: 0, noise: 0 },
    pending: 0,
    failed: 0,
    unjudged: 0,
    total: 1,
  },
};

/**
 * The panel once the mails of `left` left the inbox: their rows gone, as the server's listener
 * leaves them (`shared/inbox_moves`, 2026-12-03). The counts are not this journey's oracle.
 */
function withoutMails(
  panel: typeof PANEL,
  left: ReadonlySet<string>,
  labelled: ReadonlySet<string> = new Set()
): typeof PANEL {
  const rows = panel.rows
    .filter(item => !left.has(String(item.message_id)))
    // A label put by the Tools settled the analysis' proposal (`shared/inbox_moves`).
    .map(item => (labelled.has(String(item.message_id)) ? { ...item, label: null } : item));
  return { ...panel, rows, matching: panel.matching - (panel.rows.length - rows.length) };
}

async function playTheApi(
  mockApi: (routes: MockRoute[]) => Promise<void>,
  panel: typeof PANEL = PANEL
): Promise<Played> {
  const played: Played = { posted: [], asked: [], sent: [], panelReads: 0 };
  // What the person's settings say now: turning the analysis off, or stopping it, changes what
  // the API answers; a mail the Tools sent out of the inbox leaves the panel the server reads.
  const state = {
    enabled: panel.enabled,
    stopped: false,
    left: new Set<string>(),
    labelled: new Set<string>(),
  };
  await mockApi([
    {
      url: '**/api/v1/config',
      json: {
        ...appConfig,
        features: { ...appConfig.features, workbench_enabled: true, mail_analysis_enabled: true },
        capabilities: {
          workbench: { enabled: true, family: 'work' },
          mail_analysis: { enabled: true, family: 'work' },
        },
      },
    },
    { url: '**/api/v1/workbench', json: RAIL },
    {
      url: /\/api\/v1\/workbench\/mail\/folders$/,
      json: { folders: [{ id: 'system:inbox', kind: 'system', role: 'inbox', name: null }] },
    },
    {
      url: /\/api\/v1\/workbench\/mail\/counts(\?.*)?$/,
      method: 'GET',
      json: { counts: { 'system:inbox': 0 }, truncated: false },
    },
    {
      url: /\/api\/v1\/workbench\/mail\/messages(\?.*)?$/,
      method: 'GET',
      json: { items: MESSAGES, next_page_token: null, skipped: 0 },
    },
    {
      url: /\/api\/v1\/mail-analysis(\?.*)?$/,
      method: 'GET',
      handler: async route => {
        played.panelReads += 1;
        const now = withoutMails(panel, state.left, state.labelled);
        await route.fulfill({ json: { ...now, enabled: state.enabled, stopped: state.stopped } });
      },
    },
    {
      url: /\/api\/v1\/mail-analysis\/whole-inbox$/,
      method: 'GET',
      json: {
        mails: 120,
        complete: false,
        cost_eur: 0.0018,
        analysed: 40,
        again_cost_eur: 0.0024,
        tracked_max: 1000,
      },
    },
    {
      url: /\/api\/v1\/mail-analysis\/settings$/,
      method: 'PATCH',
      handler: async route => {
        const change = route.request().postDataJSON() as { enabled?: boolean };
        if (typeof change.enabled === 'boolean') state.enabled = change.enabled;
        await route.fulfill({ status: 204, body: '' });
      },
    },
    {
      url: /\/api\/v1\/mail-analysis\/[a-z/-]+$/,
      method: 'POST',
      handler: async route => {
        const path = new URL(route.request().url()).pathname;
        const body: unknown = route.request().postData() ? route.request().postDataJSON() : null;
        played.posted.push(path);
        played.sent.push({ method: 'POST', path, body });
        if (path.endsWith('/whole-inbox')) played.asked.push(body);
        if (path.endsWith('/stop')) state.stopped = true;
        if (path.endsWith('/resume')) state.stopped = false;
        // An act on a selection answers the rows it was done on.
        if (/\/items\/dismiss$/.test(path)) {
          await route.fulfill({ json: body });
          return;
        }
        await route.fulfill({ status: 204, body: '' });
      },
    },
    {
      url: /\/api\/v1\/mail-analysis\/items\/[^/]+\/category$/,
      method: 'PUT',
      handler: async route => {
        const path = new URL(route.request().url()).pathname;
        played.sent.push({ method: 'PUT', path, body: route.request().postDataJSON() });
        await route.fulfill({ status: 204, body: '' });
      },
    },
    { url: /\/api\/v1\/mail-analysis\/rules$/, method: 'GET', json: [] },
    {
      url: /\/api\/v1\/workbench\/mail\/move$/,
      method: 'POST',
      handler: async route => {
        const body = route.request().postDataJSON() as { message_ids?: string[]; to?: string };
        const ids = body.message_ids ?? [];
        played.sent.push({ method: 'POST', path: '/workbench/mail/move', body });
        // The server's act tells the analysis itself: out of the inbox, out of the panel.
        if (body.to !== 'system:inbox') ids.forEach(id => state.left.add(id));
        await route.fulfill({
          json: { done: ids, failed: [], moved: ids.map(id => ({ id, new_id: null })) },
        });
      },
    },
    {
      url: /\/api\/v1\/workbench\/mail\/labels\/apply$/,
      method: 'POST',
      handler: async route => {
        const body = route.request().postDataJSON() as { message_ids?: string[]; add?: string[] };
        played.sent.push({ method: 'POST', path: '/workbench/mail/labels/apply', body });
        if ((body.add ?? []).length > 0)
          (body.message_ids ?? []).forEach(id => state.labelled.add(id));
        await route.fulfill({ status: 204, body: '' });
      },
    },
    {
      url: /\/api\/v1\/workbench\/mail\/message\/unsubscribe\?/,
      method: 'GET',
      json: { web_url: 'https://list.example.org/out', mail_to: null, one_click: true },
    },
    {
      url: /\/api\/v1\/workbench\/mail\/unsubscribe$/,
      method: 'POST',
      handler: async route => {
        played.sent.push({
          method: 'POST',
          path: '/workbench/mail/unsubscribe',
          body: route.request().postDataJSON(),
        });
        await route.fulfill({ status: 204, body: '' });
      },
    },
  ]);
  return played;
}

/** Whether the page scrolls: it must not, the mailbox giving the analysis its height. */
async function pageScrolls(page: Page): Promise<boolean> {
  return page.evaluate(
    () => (document.scrollingElement?.scrollHeight ?? 0) > window.innerHeight + 1
  );
}

async function openTheMailbox(page: Page): Promise<void> {
  await page.goto('/en/dashboard/tools/mail');
  await expect(page.getByRole('button', { name: /^LIA, inbox analysis:/ })).toBeVisible();
}

async function unfold(page: Page) {
  await page.getByRole('button', { name: /^LIA, inbox analysis:/ }).click();
  const region = page.getByRole('region', { name: 'LIA, inbox analysis' });
  await expect(region).toBeVisible();
  await expect(region.getByRole('button', { name: 'Fold the inbox analysis' })).toBeFocused();
  return region;
}

type Box = { x: number; y: number; width: number; height: number };
const middleOf = (box: Box) => box.y + box.height / 2;

async function boxOf(target: ReturnType<Page['locator']>): Promise<Box> {
  const box = await target.boundingBox();
  if (box === null) throw new Error('not drawn');
  return box;
}

/** The analysis a phone's card heads are measured on: a contact, an address alone, a long bill. */
const HEADS = {
  ...PANEL,
  rows: [
    ROWS[0],
    row('alone', {
      category: 'action',
      priority: 'normal',
      sender_name: '',
      sender_address: 'thomas@example.org',
      summary: 'Thomas waits for your answer about Saturday.',
    }),
    row('fibre', {
      category: 'billing',
      nature: 'billing',
      priority: 'normal',
      sender_name: 'Fibre Plus',
      sender_address: 'billing@fibreplus.example.org',
      summary: 'Your yearly invoice is available.',
      bill: {
        merchant: 'Fibre Plus',
        subject: 'Internet subscription, 2027',
        direction: 'debit',
        amount: '1 234.56',
        currency: 'EUR',
        recurrence: 'yearly',
        payment: 'automatic',
      },
    }),
  ],
  matching: 3,
  counts: {
    by_category: { urgent: 1, action: 1, important: 0, information: 0, billing: 1, noise: 0 },
    pending: 0,
    failed: 0,
    unjudged: 0,
    total: 3,
  },
};

/**
 * A phone's card head (owner adjustments 2026-11-27), measured: the category's icon is as tall as
 * the sender's name over its address and centred on them, an address alone sits on its middle, a
 * bill's amount sits beside the icon on its middle, and the « ⋮ » is centred on when it arrived.
 */
for (const width of [390, 320]) {
  test(`a phone card lines its head up at ${width}px`, async ({ page, authenticate, mockApi }) => {
    await page.setViewportSize({ width, height: 844 });
    await authenticate({ language: 'en', timezone: 'Europe/Paris' });
    await playTheApi(mockApi, HEADS);
    await openTheMailbox(page);
    const region = await unfold(page);
    const cardOf = (text: string) =>
      region.getByRole('listitem').filter({ has: page.getByText(text, { exact: true }) });
    const tileOf = (card: ReturnType<typeof cardOf>) => card.locator('button span').first();

    const claire = cardOf('Claire Martin');
    const tile = await boxOf(tileOf(claire));
    const name = claire.getByText('Claire Martin', { exact: true });
    const address = claire.getByText('claire.martin@example.org');
    const [top, bottom] = [await boxOf(name), await boxOf(address)];
    const lineOf = (target: typeof name) =>
      target.evaluate(element => parseFloat(getComputedStyle(element).lineHeight));
    // As tall as one line of the name and one of the address.
    expect(
      Math.abs(tile.height - ((await lineOf(name)) + (await lineOf(address))))
    ).toBeLessThanOrEqual(1);
    expect(
      Math.abs(middleOf(tile) - (top.y + (bottom.y + bottom.height - top.y) / 2))
    ).toBeLessThanOrEqual(2);
    const menu = await boxOf(
      claire.getByRole('button', { name: 'Actions: e-mail from Claire Martin' })
    );
    const today = await boxOf(claire.getByText('today', { exact: true }));
    const time = await boxOf(claire.locator('span.tabular-nums').first());
    expect(
      Math.abs(middleOf(menu) - (time.y + (today.y + today.height - time.y) / 2))
    ).toBeLessThanOrEqual(2);
    expect(time.x + time.width).toBeLessThanOrEqual(menu.x + 1);

    const alone = cardOf('thomas@example.org');
    const aloneTile = await boxOf(tileOf(alone));
    const aloneAddress = await boxOf(alone.getByText('thomas@example.org', { exact: true }));
    expect(Math.abs(middleOf(aloneTile) - middleOf(aloneAddress))).toBeLessThanOrEqual(2);

    const bill = cardOf('Fibre Plus');
    const billTile = await boxOf(tileOf(bill));
    const amount = await boxOf(bill.getByText(/^−1 234\.56/));
    expect(Math.abs(middleOf(amount) - middleOf(billTile))).toBeLessThanOrEqual(2);
    expect(amount.x).toBeGreaterThanOrEqual(billTile.x + billTile.width);
    // On a phone the amount keeps the place beside the icon, its when and its « ⋮ » the head's
    // line; the sender reads whole on the line under it, from the card's edge.
    const billMenu = await boxOf(
      bill.getByRole('button', { name: 'Actions: e-mail from Fibre Plus' })
    );
    expect(Math.abs(middleOf(billMenu) - middleOf(billTile))).toBeLessThanOrEqual(4);
    const merchant = await boxOf(bill.getByText('Fibre Plus', { exact: true }));
    const merchantAddress = await boxOf(bill.getByText('billing@fibreplus.example.org'));
    expect(merchant.y).toBeGreaterThanOrEqual(billTile.y + billTile.height - 1);
    expect(Math.abs(merchant.x - billTile.x)).toBeLessThanOrEqual(6);
    expect(merchantAddress.height).toBeLessThanOrEqual(20);
    await expectNoOverflow(page, `card heads at ${width}px`);
    await page.screenshot({
      path: test.info().outputPath(`card-heads-${width}.png`),
      fullPage: true,
    });
  });
}

/**
 * On a phone a card's delete is in its « ⋮ », and a slide of the card, either way, is the quick
 * one (owner, 2026-12-05: « pareil sur la liste des mails qualifiés »): its mail goes to the trash
 * through the Tools' own act, and the card leaves. A real finger: Chromium's touch input.
 */
test.describe('on a phone, a slide of an analysed mail', () => {
  test.use({ hasTouch: true });

  test('either way puts it in the trash, and its card leaves', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await authenticate({ language: 'en', timezone: 'Europe/Paris' });
    const played = await playTheApi(mockApi, HEADS);
    await openTheMailbox(page);
    const region = await unfold(page);
    const cardOf = (text: string) =>
      region.getByRole('listitem').filter({ has: page.getByText(text, { exact: true }) });
    const moves = () => played.sent.filter(sent => sent.path === '/workbench/mail/move');

    const claire = cardOf('Claire Martin');
    await slideFinger(page, claire, -160);
    await expect.poll(() => moves().length).toBe(1);
    expect(moves()[0].body).toMatchObject({ to: 'system:trash' });
    await expect(claire).toHaveCount(0);

    const thomas = cardOf('thomas@example.org');
    await slideFinger(page, thomas, 160);
    await expect.poll(() => moves().length).toBe(2);
    expect(moves()[1].body).toMatchObject({ message_ids: ['m-alone'], to: 'system:trash' });
    await expect(thomas).toHaveCount(0);
    await expectNoOverflow(page, 'the analysed mails after two slides');
  });
});

test('folded, the analysis is one line just above the mailbox', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await authenticate({ language: 'en', timezone: 'Europe/Paris' });
  const { posted } = await playTheApi(mockApi);
  await openTheMailbox(page);

  const bar = page.getByRole('button', { name: /^LIA, inbox analysis:/ });
  const mailbox = page.getByRole('region', { name: 'Mail' });
  const [barBox, mailBox] = [await bar.boundingBox(), await mailbox.boundingBox()];
  expect(barBox && barBox.height).toBeLessThanOrEqual(40);
  expect(barBox && mailBox && mailBox.y - (barBox.y + barBox.height)).toBeLessThanOrEqual(9);
  // The screen opened with the analysis on: one read of the mailbox is asked.
  await expect.poll(() => posted.filter(path => path.endsWith('/read')).length).toBe(1);
  await page.screenshot({ path: test.info().outputPath('folded-1440.png') });

  const scan = await new AxeBuilder({ page }).include('main').analyze();
  expect(scan.violations).toEqual([]);
});

test('unfolded on a 1440 × 900 screen, the panel and the mailbox stand whole in the window', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await authenticate({ language: 'en', timezone: 'Europe/Paris' });
  await playTheApi(mockApi);
  await openTheMailbox(page);
  const region = await unfold(page);

  await expect(region.getByRole('columnheader', { name: 'What to remember' })).toBeVisible();
  await expect(region.getByRole('region', { name: 'Billing' })).toBeVisible();
  await expect(region.getByText('Overlaps: Team meeting, 11:30 – 12:30')).toBeVisible();
  await expect(region.getByText('46 e-mails analysed today · €0.0090')).toBeVisible();
  // The page does not scroll: the mailbox gave the panel its height.
  expect(await pageScrolls(page)).toBe(false);
  // Full, the panel takes half the room: never taller than the mailbox under it.
  const [panelBox, mailBox] = [
    await region.boundingBox(),
    await page.getByRole('region', { name: 'Mail' }).boundingBox(),
  ];
  expect(panelBox && mailBox && panelBox.height - mailBox.height).toBeLessThanOrEqual(1);
  expect(panelBox && mailBox && mailBox.height - panelBox.height).toBeLessThanOrEqual(1);
  await page.screenshot({ path: test.info().outputPath('unfolded-1440.png') });

  const scan = await new AxeBuilder({ page }).include('section[aria-labelledby]').analyze();
  expect(scan.violations).toEqual([]);
});

test('the whole table gives the page its scroll back, the mailbox kept whole below it', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await authenticate({ language: 'en', timezone: 'Europe/Paris' });
  await playTheApi(mockApi);
  await openTheMailbox(page);
  const region = await unfold(page);

  await region.getByRole('button', { name: 'Show the whole table' }).click();

  await expect(region.getByRole('button', { name: 'Show the whole table' })).toHaveAttribute(
    'aria-pressed',
    'true'
  );
  const mailbox = await page.getByRole('region', { name: 'Mail' }).boundingBox();
  expect(mailbox && mailbox.height).toBeGreaterThanOrEqual(448);
  await page.screenshot({ path: test.info().outputPath('whole-table-1440.png'), fullPage: true });
});

test('a phone in dark reads the analysis as cards, nothing past the right edge', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await prepareTheme(page, 'dark');
  await authenticate({ language: 'en', timezone: 'Europe/Paris' });
  await playTheApi(mockApi);
  await openTheMailbox(page);
  await page.screenshot({ path: test.info().outputPath('folded-390-dark.png') });
  const region = await unfold(page);

  await expect(region.getByRole('columnheader')).toHaveCount(0);
  // « Analyse » takes a line of its own, the whole width of the panel's head, its icon and
  // words centred in it (owner, 2026-12-13).
  const analyse = region.getByRole('button', { name: 'Analyse', exact: true });
  const geometry = await analyse.evaluate(button => {
    const head = button.parentElement!.getBoundingClientRect();
    const own = button.getBoundingClientRect();
    const style = getComputedStyle(button.parentElement!);
    const inner = head.width - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
    const glyph = button.querySelector('svg')!.getBoundingClientRect();
    const words = Array.from(button.childNodes).find(node => node.nodeType === Node.TEXT_NODE)!;
    const range = document.createRange();
    range.selectNodeContents(words);
    const text = range.getBoundingClientRect();
    return {
      width: own.width,
      inner,
      left: glyph.left - own.left,
      right: own.right - text.right,
    };
  });
  expect(Math.abs(geometry.width - geometry.inner)).toBeLessThanOrEqual(1);
  expect(Math.abs(geometry.left - geometry.right)).toBeLessThanOrEqual(2);
  // A phone's card folds its gestures in a « ⋮ » named after the sender (owner, 2026-11-27).
  await expect(region.getByRole('button', { name: /^Actions: e-mail from / })).toHaveCount(5);
  await region.getByRole('button', { name: 'Actions: e-mail from Claire Martin' }).click();
  await expect(page.getByRole('menuitem', { name: 'Open the e-mail' })).toHaveAttribute(
    'href',
    /id=m-claire/
  );
  // Deleting a mail is always offered.
  await expect(page.getByRole('menuitem', { name: 'Delete' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('menu')).toHaveCount(0);
  await expectNoOverflow(page, '390px dark, the analysis unfolded');
  await page.screenshot({ path: test.info().outputPath('unfolded-390-dark.png'), fullPage: true });

  const scan = await new AxeBuilder({ page }).include('section[aria-labelledby]').analyze();
  expect(scan.violations).toEqual([]);
});

test('« Analyse » says the count and the cost before anything is asked', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await authenticate({ language: 'en', timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi);
  await openTheMailbox(page);
  const region = await unfold(page);

  await region.getByRole('button', { name: 'Analyse', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Analyse your whole inbox' });
  const fresh = dialog.getByRole('button', { name: /^The e-mails not analysed yet/ });
  await expect(fresh).toContainText(
    '120 e-mails of your inbox are not analysed yet. About €0.0018.'
  );
  const again = dialog.getByRole('button', { name: /^Analyse everything again/ }).first();
  await expect(again).toContainText('160 e-mails, 40 of them analysed already. About €0.0024.');
  expect(played.asked).toEqual([]);
  await page.screenshot({ path: test.info().outputPath('whole-inbox-dialog.png') });
  const scan = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
  expect(scan.violations).toEqual([]);

  // Everything again: what stays out is said before the person confirms.
  await again.click();
  await expect(dialog.getByText(/Mails you removed, senders you called unneeded/)).toBeVisible();
  await page.screenshot({ path: test.info().outputPath('whole-inbox-again.png') });
  await dialog.getByRole('button', { name: 'Analyse everything again' }).last().click();
  await expect(dialog).toBeHidden();
  expect(played.asked).toEqual([{ again: true }]);
});

test('turned off in the settings, one line says so and turns it on again', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await authenticate({ language: 'en', timezone: 'Europe/Paris' });
  await playTheApi(mockApi, { ...PANEL, enabled: false });
  // Off, there is no bar to wait for: the line saying so stands in its place.
  await page.goto('/en/dashboard/tools/mail');

  await expect(page.getByText('Inbox analysis is off.')).toBeVisible();
  // One line above the mailbox, which gave it its height: the page does not scroll.
  expect(await pageScrolls(page)).toBe(false);
  await page.screenshot({ path: test.info().outputPath('turned-off-1440.png') });

  await page.getByRole('button', { name: 'Turn on' }).click();
  const region = await unfold(page);
  // Its switches are the application settings' alone (owner request 2026-11-25).
  await expect(region.getByRole('button', { name: /settings/i })).toHaveCount(0);
});

test('a read refused is said on two lines: what, then why', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await authenticate({ language: 'en', timezone: 'Europe/Paris' });
  await playTheApi(mockApi, {
    ...PANEL,
    read: { ...PANEL.read, failures: 2, error_code: 'reconnect_required' },
  });
  await openTheMailbox(page);
  const region = await unfold(page);

  const alert = region.getByRole('alert').filter({ hasText: 'Your mailbox could not be read' });
  const what = alert.getByRole('heading', { name: 'Your mailbox could not be read' });
  const why = alert.getByText(
    "Its service no longer accepts LIA's access: reconnect it in Settings."
  );
  await expect(what).toBeVisible();
  await expect(why).toBeVisible();
  const whatBox = await what.boundingBox();
  const whyBox = await why.boundingBox();
  if (!whatBox || !whyBox) throw new Error('the refused read has no box on the page');
  // One under the other from the same edge, never run together on one line (seen
  // 2026-11-25: « …n'a pas pu être lueCet outil n'est pas connecté… »).
  expect(whyBox.y).toBeGreaterThanOrEqual(whatBox.y + whatBox.height - 1);
  expect(Math.abs(whyBox.x - whatBox.x)).toBeLessThanOrEqual(1);
  await page.screenshot({ path: test.info().outputPath('read-refused-1440.png') });
});

test('holding one mail, the panel is as tall as it, and the mailbox takes the rest', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await authenticate({ language: 'en', timezone: 'Europe/Paris' });
  await playTheApi(mockApi, ONE_MAIL);
  await openTheMailbox(page);
  const region = await unfold(page);

  const [panelBox, mailBox] = [
    await region.boundingBox(),
    await page.getByRole('region', { name: 'Mail' }).boundingBox(),
  ];
  expect(panelBox && panelBox.height).toBeLessThan(240);
  expect(panelBox && mailBox && mailBox.height - panelBox.height).toBeGreaterThan(200);
  expect(await pageScrolls(page)).toBe(false);
  await page.screenshot({ path: test.info().outputPath('one-mail-1440.png') });
});

/** The next Saturday after today, as the reader's day (`YYYY-MM-DD`). */
function nextSaturday(): string {
  const day = new Date(NOW);
  day.setUTCDate(day.getUTCDate() + ((6 - day.getUTCDay() + 7) % 7 || 7));
  return day.toISOString().slice(0, 10);
}

test('an invitation opens the calendar prefilled, its place read in the address book', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await authenticate({ language: 'en', timezone: 'Europe/Paris' });
  const saturday = nextSaturday();
  const dinner = {
    kind: 'event',
    title: 'Dinner at the Martins’',
    day: saturday,
    at: null,
    place: '',
    person: 'Paul Martin',
  };
  const flowers = { ...dinner, kind: 'task', title: 'Buy flowers', person: '' };
  await playTheApi(mockApi, {
    ...ONE_MAIL,
    rows: [
      row('invite', {
        category: 'action',
        priority: 'normal',
        sender_name: 'Inès Moreau',
        sender_address: 'ines@example.org',
        subject: 'Evening at the Martins’',
        summary: 'The Martins invite you on Saturday; remember to bring them flowers.',
        needs: ['event', 'task'],
        items: [dinner, flowers],
        event_on: saturday,
        proposals: [
          { kind: 'event_create', record: null, item: dinner },
          { kind: 'task_create', record: null, item: flowers },
        ],
      }),
    ],
    counts: {
      ...ONE_MAIL.counts,
      by_category: { ...ONE_MAIL.counts.by_category, urgent: 0, action: 1 },
    },
  });
  const written: string[] = [];
  // The forms the proposals open: the calendar, the tasks, and the address book they read.
  const PROVIDERS: Record<string, string | undefined> = {
    calendar: 'google_calendar',
    tasks: 'google_tasks',
    contacts: 'google_contacts',
  };
  const ready = (tool: string, provider: string) => ({
    tool,
    state: 'ready',
    provider,
    features: [],
    bounds: { summary_max_chars: 1024, description_max_chars: 8192 },
  });
  await mockApi([
    {
      url: '**/api/v1/workbench',
      json: {
        ...RAIL,
        tools: RAIL.tools.map(item => {
          const provider = PROVIDERS[item.tool];
          return provider ? ready(item.tool, provider) : item;
        }),
      },
    },
    {
      url: /\/api\/v1\/workbench\/contacts\?/,
      method: 'GET',
      json: {
        items: [
          {
            id: 'people/c1',
            name: 'Paul Martin',
            given_name: 'Paul',
            family_name: 'Martin',
            email: null,
            phone: null,
            organization: null,
            name_key: 'paul martin',
          },
        ],
        next_page_token: null,
        truncated: false,
      },
    },
    {
      url: /\/api\/v1\/workbench\/contacts\/contact\?/,
      method: 'GET',
      json: {
        id: 'people/c1',
        name: 'Paul Martin',
        given_name: 'Paul',
        family_name: 'Martin',
        email: null,
        phone: null,
        organization: null,
        name_key: 'paul martin',
        emails: [],
        phones: [],
        addresses: [{ formatted: '12 rue des Lilas\n69003 Lyon', type: 'home' }],
        notes: null,
      },
    },
    {
      url: '**/api/v1/workbench/calendar/calendars',
      method: 'GET',
      json: {
        calendars: [
          {
            id: 'primary',
            name: 'My calendar',
            primary: true,
            writable: true,
            manageable: false,
            color: '#7c3aed',
          },
        ],
      },
    },
    {
      url: '**/api/v1/workbench/calendar/events?*',
      method: 'GET',
      json: {
        calendars: [
          { calendar_id: 'primary', events: [], truncated: false, skipped: 0, error: null },
        ],
      },
    },
    {
      url: /\/api\/v1\/workbench\/(calendar|tasks)\//,
      method: 'POST',
      handler: async route => {
        written.push(new URL(route.request().url()).pathname);
        await route.fulfill({ status: 500, json: {} });
      },
    },
  ]);
  await openTheMailbox(page);
  const region = await unfold(page);

  const proposals = region.getByRole('group', { name: 'What LIA proposes' });
  await expect(
    proposals.getByRole('button', { name: /^Create the task “Buy flowers”/ })
  ).toBeVisible();
  await page.screenshot({ path: test.info().outputPath('proposals-1440.png') });
  const scan = await new AxeBuilder({ page }).include('[aria-label="What LIA proposes"]').analyze();
  expect(scan.violations).toEqual([]);
  await proposals
    .getByRole('button', { name: /^Add “Dinner at the Martins’” to the calendar/ })
    .click();

  await expect(page).toHaveURL(/\/en\/dashboard\/tools\/calendar/);
  const editor = page.getByRole('dialog', { name: 'New event' });
  await expect(editor.getByLabel('Title')).toHaveValue('Dinner at the Martins’');
  await expect(editor.getByLabel('Place')).toHaveValue('12 rue des Lilas, 69003 Lyon');
  // Owner, 2026-11-25: who wrote the mail is the appointment's first guest, by their address.
  await expect(editor.getByLabel('Guests')).toHaveValue('ines@example.org');
  await page.screenshot({ path: test.info().outputPath('invitation-in-calendar.png') });
  // The click opened a form: nothing reaches the calendar before the person saves.
  expect(written).toEqual([]);

  // Owner, 2026-11-25: the description says what to remember of the mail, never a link; once
  // saved, the event keeps the mail as its « Source ».
  await expect(editor.getByLabel('Description')).toHaveValue(
    'The Martins invite you on Saturday; remember to bring them flowers.'
  );
  const kept: unknown[] = [];
  await mockApi([
    {
      url: '**/api/v1/workbench/calendar/events',
      method: 'POST',
      json: {
        id: 'ev-new',
        calendar_id: 'primary',
        summary: 'Dinner at the Martins’',
        all_day: false,
        start: `${saturday}T09:00:00Z`,
        end: `${saturday}T10:00:00Z`,
        location: '12 rue des Lilas, 69003 Lyon',
        recurring: false,
        conference_url: null,
        description: 'The Martins invite you on Saturday; remember to bring them flowers.',
        attendees: [],
        organizer: null,
        link: null,
        reminder_minutes: null,
        busy: true,
        private: false,
        zone: null,
        my_response: null,
      },
    },
    {
      url: '**/api/v1/workbench/record-sources',
      method: 'POST',
      handler: async route => {
        kept.push(route.request().postDataJSON());
        await route.fulfill({ status: 201, json: {} });
      },
    },
  ]);
  // What LIA's record answers of the mails the list shows: the event, once its source is kept.
  const marksAsked: unknown[] = [];
  await mockApi([
    // The mailbox lists the invitation the panel analysed.
    {
      url: /\/api\/v1\/workbench\/mail\/messages(\?.*)?$/,
      json: {
        items: [
          {
            id: 'm-invite',
            thread_id: 't-invite',
            sender: { name: 'Inès Moreau', address: 'ines@example.org' },
            subject: 'Evening at the Martins’',
            snippet: 'The Martins invite you on Saturday.',
            received_at: minutesAgo(30),
            is_read: true,
            is_starred: false,
            has_attachments: false,
            label_ids: [],
          },
        ],
        next_page_token: null,
        skipped: 0,
      },
    },
    {
      url: /\/api\/v1\/workbench\/record-sources\/mail-marks$/,
      method: 'POST',
      handler: async route => {
        marksAsked.push(route.request().postDataJSON());
        await route.fulfill({
          json: { items: kept.length ? [{ id: 'm-invite', kinds: ['event'] }] : [] },
        });
      },
    },
  ]);
  await editor.getByRole('button', { name: 'Create' }).click();

  await expect
    .poll(() => kept)
    .toEqual([
      {
        record: { kind: 'event', container: 'primary', id: 'ev-new' },
        act: 'created',
        message_id: 'm-invite',
      },
    ]);

  // Owner request 2026-12-03: back in the mailbox, the mail's row says an event was made from it,
  // as it does for « Ask LIA » — the list asks LIA's record again when it comes back.
  const asked = marksAsked.length;
  await page.goBack();
  await expect(page).toHaveURL(/\/en\/dashboard\/tools\/mail/);
  await expect.poll(() => marksAsked.length).toBeGreaterThan(asked);
  const mail = page.locator('a[data-mail-row]', { hasText: 'Evening at the Martins’' });
  await expect(mail.getByRole('img', { name: 'Event created from this email' })).toBeVisible();
  await keepShot(page, 'analysis-event-made-mark-1440.png');
});

/** The panel holding two unneeded mails beside an urgent one. */
const WITH_NOISE = {
  ...PANEL,
  rows: [
    ROWS[0],
    row('promo', {
      category: 'noise',
      nature: 'noise',
      priority: 'normal',
      sender_name: 'Home & Style',
      sender_address: 'news@homestyle.example.org',
      summary: 'Up to 40 % off the winter collection until Sunday.',
    }),
    row('digest', {
      category: 'noise',
      nature: 'noise',
      priority: 'normal',
      sender_name: 'CineClub',
      sender_address: 'news@cineclub.example.org',
      summary: 'This week at the cinema.',
    }),
  ],
  matching: 3,
  counts: {
    by_category: { urgent: 1, action: 0, important: 0, information: 0, billing: 0, noise: 2 },
    pending: 0,
    failed: 0,
    unjudged: 0,
    total: 3,
  },
};

test('the unneeded mails shown are deleted in one act, asked first', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await authenticate({ language: 'en', timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi, WITH_NOISE);
  await openTheMailbox(page);
  const region = await unfold(page);

  await region.getByRole('button', { name: 'Delete these 2' }).click();
  const question = page.getByRole('alertdialog', { name: 'Delete these 2 e-mails?' });
  await expect(question).toBeVisible();
  const scan = await new AxeBuilder({ page }).include('[role="alertdialog"]').analyze();
  expect(scan.violations).toEqual([]);
  expect(played.sent.filter(sent => sent.path === '/workbench/mail/move')).toEqual([]);
  await question.getByRole('button', { name: 'Delete' }).click();

  await expect
    .poll(() => played.sent.find(sent => sent.path === '/workbench/mail/move')?.body)
    .toMatchObject({ message_ids: ['m-promo', 'm-digest'] });
  // The Tools' act told the analysis itself (2026-12-03): the panel posts nothing of its own.
  await expect(region.getByText('Up to 40 % off the winter collection until Sunday.')).toHaveCount(
    0
  );
  expect(played.sent.filter(sent => sent.path.includes('/items/'))).toEqual([]);
  await page.screenshot({ path: test.info().outputPath('noise-deleted-1440.png') });
});

for (const width of [1440, 390]) {
  test(`a mail deleted from the list leaves the analysed mails at once at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    // Owner request 2026-12-03: « when I delete a mail in Tools › Mail, it must leave the
    // analysed mails » — deleted from the LIST, not from the panel.
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ language: 'en', timezone: 'Europe/Paris' });
    const played = await playTheApi(mockApi);
    await openTheMailbox(page);
    const region = await unfold(page);
    // An action's mail: its section never folds, on a phone either.
    const told = region.getByText(
      'Thomas invites you to dinner on Saturday at 8 pm and waits for your answer.'
    );
    await expect(told).toHaveCount(1);
    const reads = played.panelReads;

    // The list's own trash, on Thomas's line (every line asks about the same meeting): beside
    // the « ⋮ » on a wide screen, in it on a phone (owner, 2026-12-05).
    const line = page.getByRole('listitem').filter({ hasText: 'Thomas Girard' });
    if (width < 640) {
      await line.getByRole('button', { name: 'Actions: Budget meeting on Thursday?' }).click();
      await page.getByRole('menuitem', { name: 'Delete', exact: true }).click();
    } else {
      await line.getByRole('button', { name: 'Delete: Budget meeting on Thursday?' }).click();
    }

    await expect
      .poll(() => played.sent.find(sent => sent.path === '/workbench/mail/move')?.body)
      .toMatchObject({ message_ids: ['m-thomas'], to: 'system:trash' });
    await expect(told).toHaveCount(0);
    expect(played.panelReads).toBeGreaterThan(reads);
    expect(played.sent.filter(sent => sent.path.includes('/items/'))).toEqual([]);
    await page.screenshot({ path: test.info().outputPath(`list-deletion-${width}.png`) });
  });
}

test('a mail is classed by the person, its sender remembered', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await authenticate({ language: 'en', timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi, WITH_NOISE);
  await openTheMailbox(page);
  const region = await unfold(page);

  await region.getByRole('button', { name: 'Urgent: class the e-mail from Claire Martin' }).click();
  const dialog = page.getByRole('dialog', { name: 'Class this e-mail' });
  await expect(dialog.getByRole('button', { name: 'Urgent' })).toHaveAttribute(
    'aria-current',
    'true'
  );
  await dialog.getByRole('button', { name: 'Important' }).click();
  await dialog.getByRole('switch', { name: 'Always for Claire Martin' }).click();
  await page.screenshot({ path: test.info().outputPath('class-dialog.png') });
  const scan = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
  expect(scan.violations).toEqual([]);
  await dialog.getByRole('button', { name: 'Class', exact: true }).click();

  await expect
    .poll(() => played.sent.find(sent => sent.method === 'PUT'))
    .toEqual({
      method: 'PUT',
      path: '/api/v1/mail-analysis/items/claire/category',
      body: { category: 'important', remember: true },
    });
  await expect(dialog).toBeHidden();
});

test('the row’s own actions class a mail too, by keyboard, at 1440 px and on a phone', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await authenticate({ language: 'en', timezone: 'Europe/Paris' });
  await playTheApi(mockApi, WITH_NOISE);
  await openTheMailbox(page);
  const region = await unfold(page);
  const name = 'Class the e-mail from Claire Martin, or all the e-mails of this sender';

  const action = region.getByRole('button', { name });
  await action.focus();
  await page.keyboard.press('Enter');
  const dialog = page.getByRole('dialog', { name: 'Class this e-mail' });
  await expect(dialog.getByRole('switch', { name: 'Always for Claire Martin' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();
  await expect(action).toBeFocused();
  // One more action in every row: the table still stands whole in the window.
  await expectNoOverflow(page, 'analysis table with the classing action @1440');
  await page.screenshot({ path: test.info().outputPath('row-actions-1440.png') });

  await page.setViewportSize({ width: 390, height: 844 });
  await region.getByRole('button', { name: 'Actions: e-mail from Claire Martin' }).click();
  await page.getByRole('menuitem', { name: 'Class this e-mail or its sender' }).click();
  await expect(dialog.getByRole('switch', { name: 'Always for Claire Martin' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();
  await expectNoOverflow(page, 'analysis cards with the classing action @390');
  await page.screenshot({ path: test.info().outputPath('row-actions-390.png') });
});

test('a list is left in one click from one of its mails', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await authenticate({ language: 'en', timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi, WITH_NOISE);
  await openTheMailbox(page);
  const region = await unfold(page);

  await region.getByRole('button', { name: 'Actions: e-mail from Home & Style' }).click();
  await page.getByRole('menuitem', { name: 'Unsubscribe' }).click();
  const dialog = page.getByRole('dialog', { name: 'Unsubscribe from Home & Style' });
  await expect(dialog.getByText(/LIA asks the sender to stop/)).toBeVisible();
  await page.screenshot({ path: test.info().outputPath('unsubscribe-390.png') });
  await dialog.getByRole('button', { name: 'Unsubscribe', exact: true }).click();

  await expect
    .poll(() => played.sent.find(sent => sent.path === '/workbench/mail/unsubscribe')?.body)
    .toEqual({ message_id: 'm-promo' });
  await expect(dialog).toBeHidden();
});

test('an analysis under way is stopped, its mails waiting, then resumed', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await authenticate({ language: 'en', timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi, {
    ...WITH_NOISE,
    under_way: 2,
    rows: [...WITH_NOISE.rows, row('queued', { category: null, status: 'pending', summary: '' })],
  });
  await openTheMailbox(page);
  const region = await unfold(page);

  await region.getByRole('button', { name: 'Stop', exact: true }).click();
  await expect(region.getByText('Analysis stopped · 2 waiting')).toBeVisible();
  await expect(region.getByText('Waiting', { exact: true })).toBeVisible();
  await expect(region.getByText('Waits until the analysis is resumed.')).toBeVisible();
  expect(played.posted.filter(path => path.endsWith('/stop'))).toHaveLength(1);
  await page.screenshot({ path: test.info().outputPath('stopped-1440.png') });

  await region.getByRole('button', { name: 'Resume' }).click();
  await expect(region.getByRole('button', { name: 'Stop', exact: true })).toBeVisible();
  expect(played.posted.filter(path => path.endsWith('/resume'))).toHaveLength(1);
});

/**
 * The label LIA proposes for an analysed mail (owner request 2026-12-12): one of the person's
 * own, named on its chip, applied only by their press, through the Tools' own act; the proposal
 * is then settled where the mail stays.
 */
for (const sample of [
  { width: 1280, theme: 'light' },
  { width: 390, theme: 'dark' },
] as const) {
  test(`a mail is filed under the label LIA proposes at ${sample.width}px ${sample.theme}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: sample.width, height: 900 });
    await prepareTheme(page, sample.theme);
    await authenticate({ language: 'en', timezone: 'Europe/Paris', theme: sample.theme });
    const proposed = {
      ...PANEL,
      rows: PANEL.rows.map(item =>
        item.id === 'claire'
          ? { ...item, label: { kind: 'label', ref: 'Label_1', name: 'Budget' } }
          : item
      ),
    };
    const played = await playTheApi(mockApi, proposed);
    await openTheMailbox(page);
    const region = await unfold(page);

    const chip = region.getByRole('button', {
      name: 'Apply the label “Budget” to the e-mail from Claire Martin',
    });
    await expect(chip).toBeVisible();
    await expect(chip).toHaveText('Apply the label “Budget”');
    await expectNoOverflow(page, `the label proposed at ${sample.width}px`);
    await region.screenshot({
      path: test.info().outputPath(`analysis-label-${sample.width}-${sample.theme}.png`),
    });

    // By keyboard: the chip that leaves hands the focus on, never to the page's body.
    await chip.focus();
    await page.keyboard.press('Enter');
    const applied = () => played.sent.filter(sent => sent.path === '/workbench/mail/labels/apply');
    await expect.poll(() => applied().length).toBe(1);
    expect(applied()[0].body).toEqual({ message_ids: ['m-claire'], add: ['Label_1'], remove: [] });
    // Filed: the proposal is settled, the mail stays in the panel, and it is said.
    await expect(chip).toHaveCount(0);
    await expect(region.getByText('Claire Martin').first()).toBeVisible();
    await expect(page.getByText('Label “Budget” applied')).toBeVisible();
    expect(await page.evaluate(() => document.activeElement === document.body)).toBe(false);
  });
}
