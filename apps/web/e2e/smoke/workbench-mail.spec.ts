/**
 * The « Tools » mail screen, hermetic (ADR-369, Task 4.7).
 *
 * The API is played by the spec: one ready Gmail mailbox, its folders and a
 * label, a page that says more exists and one hit it could not read, an unread
 * and a starred message, a message with an attachment. Proven at 1280 (three
 * panes) and 390 px, in light, dark and OLED: no horizontal scroll, axe clean
 * on the list and on the reader; a selection is trashed and what could not be
 * is said; a message is sent once; when nobody knows whether it left, the words
 * stay and the person is told to look in Sent; the keyboard walks the list,
 * opens a message and gets its row back when Escape closes it. A conversation
 * is walked from the band above the message, the focus staying on its link, and
 * the list draws one as a line whose acts reach every message loaded under it.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import AxeBuilder from '@axe-core/playwright';
import type { Locator, Page } from '@playwright/test';
import type { MailDraftSendBody } from '../../src/hooks/useWorkbenchMailWriting';

import { test, expect, waitForHydration, waitForMockGate } from '../fixtures';
import type { MockRoute } from '../fixtures/api-mock';
import { appConfig } from '../fixtures/dashboard-shell';
import { keepShot } from '../fixtures/evidence';
import { slideFinger } from '../fixtures/touch';
import { expectNoOverflow, prepareTheme } from './overflow-report';
import { theatreWorkspace } from '../fixtures/training';
import { EARLIER_GOAL, REVIEW_OVERALL, reviewAttempt } from '../fixtures/theatre-review';
import fr from '../../locales/fr/translation.json';
import {
  expectInside,
  expectLinesCentredIn,
  expectOnOneLine,
  expectSameCentre,
  expectSameEnd,
  expectNoZoomOnFocus,
  expectSameStart,
  expectStackedWhole,
  expectUnder,
  wordStartOf,
} from './phone-lines';
import { E2E_NOW, suiteIso } from '../fixtures/clock';

const RAIL = {
  tools: ['mail', 'calendar', 'tasks', 'contacts', 'files', 'lights'].map(tool =>
    tool === 'mail'
      ? {
          tool,
          state: 'ready',
          provider: 'google_gmail',
          features: [
            'mark_read',
            'drafts',
            'attachments',
            'attachment_filter',
            'labels',
            'vacation',
            'vacation_subject',
            'vacation_open_end',
            'filters',
            'filter_words',
          ],
          bounds: {
            search_max_chars: 500,
            assist_text_max_chars: 8000,
            assist_instruction_max_chars: 500,
            recipient_query_min_chars: 2,
            recipients_max: 100,
            recipient_max_chars: 320,
            subject_max_chars: 998,
            body_max_chars: 100000,
            attachments_max: 10,
            attachments_max_bytes: 26214400,
            // As the server publishes it: how many figures one read may name (ADR-414).
            counts_folders_max: 40,
          },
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

const FOLDERS = {
  folders: [
    { id: 'system:inbox', kind: 'system', role: 'inbox', name: null },
    { id: 'system:starred', kind: 'system', role: 'starred', name: null },
    { id: 'system:sent', kind: 'system', role: 'sent', name: null },
    { id: 'system:drafts', kind: 'system', role: 'drafts', name: null },
    { id: 'system:spam', kind: 'system', role: 'spam', name: null },
    { id: 'system:trash', kind: 'system', role: 'trash', name: null },
    { id: 'Label_7', kind: 'user', role: null, name: 'Work' },
    { id: 'Label_8', kind: 'user', role: null, name: 'Home' },
  ],
};

const NOW = E2E_NOW;
const hoursAgo = (hours: number) => new Date(NOW - hours * 3600_000).toISOString();

const ROWS = [
  {
    id: 'm1',
    thread_id: 'm1',
    sender: { name: 'Camille Martin', address: 'camille@example.org' },
    subject: 'Committee agenda for Thursday',
    snippet: 'Hello everyone, here is the proposed agenda…',
    received_at: hoursAgo(1),
    is_read: false,
    is_starred: true,
    has_attachments: true,
    label_ids: ['Label_7'],
  },
  {
    id: 'm2',
    thread_id: 'm2',
    sender: { name: 'Horizon Bank', address: 'statements@example.org' },
    subject: 'Your October statement is available',
    snippet: 'Your account statement for October…',
    received_at: hoursAgo(3),
    is_read: false,
    is_starred: false,
    has_attachments: false,
    label_ids: [],
  },
  {
    id: 'm3',
    thread_id: 'm3',
    sender: { name: 'Product team', address: 'product@example.org' },
    subject: 'Minutes — sprint review 22',
    snippet: 'Thanks to all for the demo. The three topics…',
    received_at: hoursAgo(30),
    is_read: true,
    is_starred: false,
    has_attachments: false,
    label_ids: ['Label_7'],
  },
  {
    id: 'm4',
    thread_id: 'm4',
    sender: { name: 'Theo Lambert', address: 'theo@example.org' },
    subject: 'Re: Mountain weekend',
    snippet: 'Perfect for the hut! I am booking the places…',
    received_at: hoursAgo(50),
    is_read: true,
    is_starred: false,
    has_attachments: false,
    label_ids: ['Label_8'],
  },
];

const MESSAGE = {
  ...ROWS[0],
  reply_to: [],
  to: [{ name: '', address: 'me@example.org' }],
  cc: [{ name: 'Theo Lambert', address: 'theo@example.org' }],
  body: 'Hello everyone,\n\nHere is the proposed agenda for Thursday, 3 pm:\n1. Quarter review\n2. 2027 budget\n3. Delivery calendar\n\nTell me by Wednesday evening if anything is missing.',
  attachments: [
    { id: 'ANGj1', filename: 'agenda.pdf', mime_type: 'application/pdf', size: 186368 },
    {
      id: 'ANGj2',
      filename: 'budget-2027.xlsx',
      mime_type: 'application/vnd.ms-excel',
      size: 65536,
      previewable: true,
    },
  ],
};

interface Played {
  sends: number;
  /** Each move the screen asked, in order. */
  moves: { message_ids: string[]; to: string; origin?: string }[];
  /** What each send, reply and draft save carried. */
  bodies: Record<string, unknown>[];
  replies: Record<string, unknown>[];
  drafts: Record<string, unknown>[];
  signature: string;
  /** The rows each read of the reply marks named. */
  marksAsked: { id: string; thread_id: string }[][];
  /** The rows each read of what was made from them named (owner, 2026-12-02). */
  madeAsked: { id: string; rfc_id: string | null }[][];
  /** Each read of the figures, in order: the folders it named, `null` for them all (ADR-414). */
  figures: (string[] | null)[];
  /** The most reads of the figures the server held at once. */
  figuresMostAtOnce: number;
}

/** What the mailbox leaves unread on arrival. */
const UNREAD: Readonly<Record<string, number>> = { 'system:inbox': 2, Label_7: 1 };

/**
 * What the mailbox leaves unread now, as the server would read it: the figures on arrival, less
 * the unread messages moved out since; only those it was asked, when it was asked some.
 */
function unreadNow(
  rows: typeof ROWS,
  moved: ReadonlySet<string>,
  named: readonly string[]
): Record<string, number> {
  const left = rows.filter(row => !row.is_read && moved.has(row.id));
  const figures = Object.entries(UNREAD).map(([folder, figure]): [string, number] => {
    const out = left.filter(row => folder === 'system:inbox' || row.label_ids.includes(folder));
    return [folder, Math.max(0, figure - out.length)];
  });
  return Object.fromEntries(
    named.length > 0 ? figures.filter(([folder]) => named.includes(folder)) : figures
  );
}

async function playTheApi(
  mockApi: (routes: MockRoute[]) => Promise<void>,
  options: {
    send?: 'ok' | 'unknown';
    html?: string;
    undoSeconds?: number;
    autosaveSeconds?: number;
    rows?: typeof ROWS;
    conversation?: { items: typeof ROWS; truncated: boolean };
    assists?: boolean;
    /** The mailbox offers the reply marks, and these are the ones it answers (ADR-379). */
    marks?: { id: string; status: string }[];
    /** What was made from each mail, as LIA's record answers it (none by default). */
    made?: { id: string; kinds: string[] }[];
    /** A read of some figures is answered once this settles (all of them are never held). */
    figuresHeld?: Promise<void>;
  } = {}
): Promise<Played> {
  const played: Played = {
    sends: 0,
    moves: [],
    bodies: [],
    replies: [],
    drafts: [],
    signature: '',
    marksAsked: [],
    madeAsked: [],
    figures: [],
    figuresMostAtOnce: 0,
  };
  // The messages the server moved, and the reads of the figures it holds now.
  const moved = new Set<string>();
  let figuresInFlight = 0;
  await mockApi([
    {
      url: '**/api/v1/config',
      json: {
        ...appConfig,
        features: {
          ...appConfig.features,
          workbench_enabled: true,
          tool_assists_enabled: options.assists ?? false,
        },
        capabilities: {
          workbench: { enabled: true, family: 'work' },
          tool_assists: { enabled: options.assists ?? false, family: 'work' },
        },
      },
    },
    {
      url: '**/api/v1/workbench',
      json: {
        ...RAIL,
        limits: {
          ...RAIL.limits,
          send_undo_seconds: options.undoSeconds ?? 0,
          draft_autosave_seconds: options.autosaveSeconds ?? 0,
          search_max_chars: 500,
          assist_text_max_chars: 8000,
          assist_instruction_max_chars: 500,
        },
        tools: RAIL.tools.map(tool =>
          tool.tool === 'mail'
            ? {
                ...tool,
                features: [
                  ...tool.features,
                  ...(options.html !== undefined ? ['html'] : []),
                  ...(options.marks !== undefined ? ['reply_marks'] : []),
                ],
              }
            : tool
        ),
      },
    },
    { url: /\/api\/v1\/workbench\/mail\/folders$/, json: FOLDERS },
    {
      url: /\/api\/v1\/workbench\/mail\/counts(\?.*)?$/,
      method: 'GET',
      handler: async (route, signal) => {
        const named = new URL(route.request().url()).searchParams.getAll('folder');
        played.figures.push(named.length > 0 ? named : null);
        figuresInFlight += 1;
        played.figuresMostAtOnce = Math.max(played.figuresMostAtOnce, figuresInFlight);
        try {
          const held = named.length > 0 ? options.figuresHeld : undefined;
          if (held && !(await waitForMockGate(held, signal))) return;
          const counts = unreadNow(options.rows ?? ROWS, moved, named);
          await route.fulfill({ json: { counts, truncated: false } });
        } finally {
          figuresInFlight -= 1;
        }
      },
    },
    {
      url: /\/api\/v1\/workbench\/mail\/messages(\?.*)?$/,
      method: 'GET',
      json: { items: options.rows ?? ROWS, next_page_token: 'p2', skipped: 1 },
    },
    { url: /\/api\/v1\/workbench\/mail\/message\?/, method: 'GET', json: MESSAGE },
    {
      url: /\/api\/v1\/workbench\/mail\/conversation\?/,
      method: 'GET',
      json: options.conversation ?? { items: [], truncated: false },
    },
    {
      url: /\/api\/v1\/workbench\/mail\/message\/html\?/,
      method: 'GET',
      json: { html: options.html ?? null, truncated: false },
    },
    {
      url: /\/api\/v1\/workbench\/mail\/reply-marks$/,
      method: 'POST',
      handler: async route => {
        const asked = route.request().postDataJSON() as { messages: Played['marksAsked'][number] };
        played.marksAsked.push(asked.messages);
        await route.fulfill({ json: { items: options.marks ?? [] } });
      },
    },
    {
      url: /\/api\/v1\/workbench\/record-sources\/mail-marks$/,
      method: 'POST',
      handler: async route => {
        const asked = route.request().postDataJSON() as { messages: Played['madeAsked'][number] };
        played.madeAsked.push(asked.messages);
        await route.fulfill({ json: { items: options.made ?? [] } });
      },
    },
    {
      url: /\/api\/v1\/workbench\/mail\/read-state$/,
      method: 'POST',
      handler: async route => {
        const asked = route.request().postDataJSON() as { message_ids: string[] };
        await route.fulfill({ json: { done: asked.message_ids, failed: [] } });
      },
    },
    {
      url: /\/api\/v1\/workbench\/mail\/move$/,
      method: 'POST',
      handler: async route => {
        const body = route.request().postDataJSON() as { message_ids: string[]; to: string };
        played.moves.push(body);
        const failed = body.message_ids.includes('m2') && body.message_ids.length > 1;
        const done = body.message_ids.filter(id => !(failed && id === 'm2'));
        if (body.to !== 'system:inbox') done.forEach(id => moved.add(id));
        await route.fulfill({
          json: {
            done,
            failed: failed ? [{ id: 'm2', status: 'failed' }] : [],
            moved: done.map(id => ({ id, new_id: `${id}-moved` })),
          },
        });
      },
    },
    {
      url: /\/api\/v1\/workbench\/mail\/recipients\?/,
      method: 'GET',
      handler: async route => {
        const query = new URL(route.request().url()).searchParams.get('q') ?? '';
        await route.fulfill({
          json: {
            query,
            suggestions: [{ name: 'Ana Lima', email: 'ana@example.org' }],
            truncated: false,
          },
        });
      },
    },
    {
      url: /\/api\/v1\/workbench\/mail\/signature$/,
      handler: async route => {
        if (route.request().method() === 'PUT') {
          played.signature = (route.request().postDataJSON() as { text: string }).text;
        }
        const text = played.signature;
        await route.fulfill({ json: { text, block: text ? `\n\n-- \n${text}` : '' } });
      },
    },
    {
      url: /\/api\/v1\/workbench\/mail\/reply-recipients\?/,
      method: 'GET',
      json: {
        to: [{ name: 'Ana', address: 'ana@example.org' }],
        cc: [{ name: '', address: 'carl@example.org' }],
      },
    },
    {
      url: /\/api\/v1\/workbench\/mail\/reply$/,
      method: 'POST',
      handler: async route => {
        played.replies.push(route.request().postDataJSON() as Record<string, unknown>);
        await route.fulfill({ json: { id: 's2', thread_id: 't9' } });
      },
    },
    {
      url: /\/api\/v1\/workbench\/mail\/files$/,
      method: 'POST',
      handler: async route => {
        await route.fulfill({
          status: 201,
          json: {
            id: '11111111-1111-4111-8111-111111111111',
            filename: 'notes.txt',
            mime_type: 'text/plain',
            size: 5,
            origin: 'upload',
            expires_at: null,
          },
        });
      },
    },
    {
      url: /\/api\/v1\/workbench\/mail\/drafts$/,
      method: 'POST',
      handler: async route => {
        played.drafts.push(route.request().postDataJSON() as Record<string, unknown>);
        await route.fulfill({
          json: {
            id: 'd1',
            revision: `r${played.drafts.length}`,
            sender: null,
            to: [],
            cc: [],
            bcc: [],
            subject: '',
            body: '',
            attachments: [],
            updated_at: null,
          },
        });
      },
    },
    {
      url: /\/api\/v1\/workbench\/mail\/send$/,
      method: 'POST',
      handler: async route => {
        played.sends += 1;
        played.bodies.push(route.request().postDataJSON() as Record<string, unknown>);
        if (options.send === 'unknown') {
          await route.fulfill({ status: 504, json: { detail: { code: 'outcome_unknown' } } });
          return;
        }
        await route.fulfill({ json: { id: 's1', thread_id: 't9' } });
      },
    },
  ]);
  return played;
}

for (const sample of [
  { width: 1280, theme: 'light' },
  { width: 1280, theme: 'dark' },
  { width: 390, theme: 'oled' },
] as const) {
  test(`mail screen at ${sample.width}px in ${sample.theme}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: sample.width, height: 900 });
    await prepareTheme(page, sample.theme);
    await authenticate({ timezone: 'Europe/Paris' });
    await playTheApi(mockApi);

    await page.goto('/en/dashboard/tools/mail');
    await waitForHydration(page, 'a[data-mail-row]');
    await expect(page.getByText('Your October statement is available')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Older messages' })).toBeVisible();
    await expect(
      page.getByText('1 message could not be read: this page is partial.')
    ).toBeVisible();
    await expectNoOverflow(page, `list ${sample.width}px ${sample.theme}`);
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);

    await page.goto('/en/dashboard/tools/mail?id=m1');
    const reader = page.getByRole('article', { name: 'Committee agenda for Thursday' });
    await expect(reader.getByText('Quarter review', { exact: false })).toBeVisible();
    await expect(reader.getByRole('link', { name: /agenda\.pdf/ })).toBeVisible();
    await expectNoOverflow(page, `reader ${sample.width}px ${sample.theme}`);
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  });
}

test('the original layout opens a link in a tab of its own and stays where it is', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi, {
    html:
      '<p>Readable original</p>' +
      '<a href="https://www.example.org/mail-link-probe" target="_self">Explicit target</a>' +
      '<a href="javascript:window.parent.postMessage(1,\'*\')" target="_top">Script link</a>' +
      '<script>window.parent.postMessage("mail-script-ran", "*")</script>',
  });
  await page
    .context()
    .route('https://www.example.org/mail-link-probe', route =>
      route.fulfill({ contentType: 'text/html', body: '<title>Opened</title>' })
    );
  await page.goto('/en/dashboard/tools/mail?id=m1');
  const original = page.frameLocator('iframe[sandbox]');
  await expect(original.getByText('Readable original')).toBeVisible();

  const tab = page.context().waitForEvent('page');
  await original.getByText('Explicit target', { exact: true }).click();
  const opened = await tab;
  await expect(opened).toHaveTitle('Opened');
  expect(await opened.evaluate(() => window.opener)).toBeNull();
  expect(await opened.evaluate(() => document.referrer)).toBe('');
  await opened.close();

  await original.getByText('Script link', { exact: true }).click();
  await expect(original.getByText('Readable original')).toBeVisible();
  expect(page.context().pages()).toHaveLength(1);
});

test('a remote image leaves only on the person’s click, and the screen offers just that', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi, {
    html: '<p>Readable original</p><img alt="logo" src="https://www.example.org/mail-image-probe">',
  });
  const requests: string[] = [];
  await page.context().route('https://www.example.org/mail-image-probe', async route => {
    requests.push(route.request().url());
    await route.fulfill({
      contentType: 'image/gif',
      body: Buffer.from('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7', 'base64'),
    });
  });
  await page.goto('/en/dashboard/tools/mail?id=m1');
  const original = page.frameLocator('iframe[sandbox]');
  await expect(original.getByText('Readable original')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Show the images' })).toBeVisible();
  await expect(page.getByText(/Remote images are/)).toHaveCount(0);
  expect(requests).toEqual([]);
  const drawnWidth = () =>
    original
      .getByRole('img', { name: 'logo' })
      .evaluate(image => (image as HTMLImageElement).naturalWidth);
  expect(await drawnWidth()).toBe(0);

  await page.getByRole('button', { name: 'Show the images' }).click();

  await expect.poll(() => requests.length).toBeGreaterThan(0);
  await expect.poll(drawnWidth).toBe(1);
  // The offer stays where it stood, greyed: the page does not jump, and it says it was taken.
  await expect(page.getByRole('button', { name: 'Show the images' })).toBeDisabled();
  await expect(page.getByText(/Remote images are/)).toHaveCount(0);
  await expect(page.locator('iframe[sandbox]')).toBeFocused();
});

/** Owner request (2026-11-05): an attachment read before it is saved, as a drive's file is. */
test('an attachment is read in a window of the page, its download beside it', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);
  const asked: string[] = [];
  await page.route('**/api/v1/workbench/mail/attachment/preview?*', async route => {
    asked.push(new URL(route.request().url()).searchParams.get('filename') ?? '');
    await route.fulfill({
      contentType: 'application/json',
      headers: { 'X-Preview-Truncated': 'false' },
      body: JSON.stringify({ sheets: [{ name: 'Budget', rows: [['Rent', '700']], cut: false }] }),
    });
  });

  await page.goto('/en/dashboard/tools/mail?id=m1');
  await page.getByRole('button', { name: 'Look at budget-2027.xlsx' }).click();

  const window = page.getByRole('dialog');
  await expect(window.getByRole('cell', { name: 'Rent' })).toBeVisible();
  expect(asked).toEqual(['budget-2027.xlsx']);
  expect((await new AxeBuilder({ page }).include('[role="dialog"]').analyze()).violations).toEqual(
    []
  );
});

test('a PDF attachment is read whole in the window, a phone included', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);
  await page.route('**/api/v1/workbench/mail/attachment/preview?*', async route => {
    await route.fulfill({
      contentType: 'application/pdf',
      headers: { 'X-Preview-Truncated': 'false' },
      body: readFileSync(join(__dirname, '../fixtures/viewers/report.pdf')),
    });
  });

  await page.goto('/en/dashboard/tools/mail?id=m1');
  await page.getByRole('button', { name: 'Look at budget-2027.xlsx' }).click();

  const window = page.getByRole('dialog');
  await expect(window.getByText('3 pages')).toBeVisible();
  await expect(window.getByText('First page of proof')).toBeAttached();
  const sheet = await window.getByRole('group', { name: 'Page 1' }).boundingBox();
  const box = await window.boundingBox();
  expect(sheet?.width ?? 0).toBeGreaterThan(200);
  expect(sheet?.width ?? 0).toBeLessThanOrEqual(box?.width ?? 0);
});

/** Audit 2026-11-06: only the first line shares its width with the row's menu. */
test('on a phone a subject reads to the edge of its row, under the menu', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail');

  const row = page.getByRole('listitem').filter({ hasText: 'Camille Martin' }).first();
  const menu = await row
    .getByRole('button', { name: /Actions|actions/ })
    .first()
    .boundingBox();
  const subject = await row.getByText('Committee agenda for Thursday').boundingBox();
  if (menu === null || subject === null) throw new Error('not drawn');
  expect(subject.x + subject.width).toBeGreaterThan(menu.x + menu.width / 2);
  expect(subject.y).toBeGreaterThanOrEqual(menu.y + menu.height - 12);
  await expectNoOverflow(page, 'the mail list at 390px');
});

// The chips of the mailbox (unread, attachment, period, sort) share ONE line on a phone,
// in French, whose words are the longest of the six (owner request 2026-11-24).
for (const width of [390, 360]) {
  test(`on a phone the mailbox's chips hold on one line at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 844 });
    await authenticate({ language: 'fr', timezone: 'Europe/Paris' });
    await playTheApi(mockApi);

    await page.goto('/fr/dashboard/tools/mail');
    const toggle = page.locator('form[role="search"] button[aria-expanded]');
    await toggle.click();
    const chips = page.locator(`[id="${await toggle.getAttribute('aria-controls')}"] > button`);
    await expect(chips.first()).toBeVisible();
    const tops = await chips.evaluateAll(nodes =>
      nodes.map(node => Math.round(node.getBoundingClientRect().top))
    );
    expect(tops.length).toBeGreaterThanOrEqual(3);
    expect(new Set(tops).size, 'the chips share one line').toBe(1);
    await expectNoOverflow(page, `the mailbox's chips at ${width}px`);
  });
}

/** The mean of each colour of a picture, from 0 to 1, read on a blank page's canvas. */
async function paintOf(page: Page, shot: Buffer): Promise<[number, number, number]> {
  const reader = await page.context().newPage();
  const paint = await reader.evaluate(
    async source => {
      const bitmap = await createImageBitmap(await (await fetch(source)).blob());
      const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
      const drawing = canvas.getContext('2d');
      if (drawing === null) throw new Error('no canvas');
      drawing.drawImage(bitmap, 0, 0);
      const { data } = drawing.getImageData(0, 0, bitmap.width, bitmap.height);
      const sums = [0, 0, 0];
      for (let index = 0; index < data.length; index += 4) {
        for (const channel of [0, 1, 2]) sums[channel] += data[index + channel] ?? 0;
      }
      const pixels = data.length / 4;
      return sums.map(sum => sum / pixels / 255);
    },
    `data:image/png;base64,${shot.toString('base64')}`
  );
  await reader.close();
  return [paint[0] ?? 0, paint[1] ?? 0, paint[2] ?? 0];
}

const lightOf = ([red, green, blue]: [number, number, number]) =>
  0.2126 * red + 0.7152 * green + 0.0722 * blue;

/** A pixel of pure red, drawn large. */
const RED_PIXEL = 'data:image/gif;base64,R0lGODlhAQABAIAAAP8AAAAAACwAAAAAAQABAAACAkQBADs=';

/**
 * Owner request (2026-11-05): a mail follows the dark theme. Read on the pixels: whatever colours
 * its author wrote, the paper turns down; a picture keeps its colours; the sender's come back on
 * a click.
 */
test('a mail turns down with a dark theme, its picture keeping its colours', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await prepareTheme(page, 'dark');
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi, {
    html:
      '<body style="margin:0;background:#ffffff;color:#111111">' +
      '<table bgcolor="#fafafa" width="100%"><tr><td height="300">Readable original</td></tr></table>' +
      `<img alt="photo" width="160" height="160" src="${RED_PIXEL}"></body>`,
  });

  await page.goto('/en/dashboard/tools/mail?id=m1');
  const frame = page.locator('iframe[sandbox]');
  const original = page.frameLocator('iframe[sandbox]');
  await expect(original.getByText('Readable original')).toBeVisible();

  expect(lightOf(await paintOf(page, await frame.screenshot()))).toBeLessThan(0.3);
  const [red, green, blue] = await paintOf(
    page,
    await original.getByRole('img', { name: 'photo' }).screenshot()
  );
  // The two filters clip a colour at full saturation: it stays red, a little paler.
  expect(red).toBeGreaterThan(0.6);
  expect(red).toBeGreaterThan(2 * green);
  expect(red).toBeGreaterThan(2 * blue);

  await page.getByRole('button', { name: 'Show original' }).click();
  await expect(original.getByText('Readable original')).toBeVisible();
  await expect
    .poll(async () => lightOf(await paintOf(page, await frame.screenshot())))
    .toBeGreaterThan(0.7);

  await page.getByRole('button', { name: 'Follow the theme' }).click();
  await expect
    .poll(async () => lightOf(await paintOf(page, await frame.screenshot())))
    .toBeLessThan(0.3);
});

/**
 * From `xl` the reader always shows a message (owner request 2026-11-27): the list stands
 * alone, its rows laid out in full, at `lg`, where the reader opens only when asked.
 */
const LIST_ALONE = 1200;

type Box = { x: number; y: number; width: number; height: number };
const middleOf = (box: Box) => box.y + box.height / 2;

async function boxOf(target: Locator): Promise<Box> {
  const box = await target.boundingBox();
  if (box === null) throw new Error('not drawn');
  return box;
}

/** A control is in reach of the hand: what its middle meets is itself, never a notice over it. */
async function expectInReach(control: Locator, what: string): Promise<void> {
  const reached = await control.evaluate(element => {
    const box = element.getBoundingClientRect();
    const met = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
    return met !== null && element.contains(met);
  });
  expect(reached, `${what} lies under something`).toBe(true);
}

const rowOf = (page: Page, subject: string) =>
  page.getByRole('listitem').filter({ has: page.getByText(subject, { exact: true }) });

/**
 * Read alone, a message cannot say whether it was answered (ADR-379). The marks of the rows
 * shown are read apart from the listing, which never waits for them, and a row says what
 * happened — answered, an answer drafted, a reply received — beside its other marks, laid out
 * in full, narrowed by the open message or on a phone.
 */
for (const sample of [
  { width: LIST_ALONE, theme: 'light', address: '' },
  { width: 1280, theme: 'dark', address: '?id=m1' },
  { width: 390, theme: 'oled', address: '' },
] as const) {
  test(`a row says where it stands in its conversation at ${sample.width}px in ${sample.theme}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: sample.width, height: 900 });
    await prepareTheme(page, sample.theme);
    await authenticate({ timezone: 'Europe/Paris' });
    const played = await playTheApi(mockApi, {
      marks: [
        { id: 'm2', status: 'answered' },
        { id: 'm3', status: 'answer_drafted' },
        { id: 'm4', status: 'reply_received' },
      ],
    });
    await page.goto(`/en/dashboard/tools/mail${sample.address}`);
    await waitForHydration(page, 'a[data-mail-row]');

    const markOf = (subject: string, name: string | RegExp) =>
      rowOf(page, subject).getByRole('img', { name });
    await expect(markOf('Your October statement is available', 'Answered')).toBeVisible();
    await expect(markOf('Minutes — sprint review 22', 'Reply drafted, not sent')).toBeVisible();
    await expect(markOf('Re: Mountain weekend', 'Reply received')).toBeVisible();
    await expect(markOf('Committee agenda for Thursday', /Answered|Reply/)).toHaveCount(0);
    // One read for the page shown, each row named with its conversation.
    expect(played.marksAsked).toEqual([
      ROWS.map(row => ({ id: row.id, thread_id: row.thread_id })),
    ]);
    await expectNoOverflow(page, `reply marks ${sample.width}px ${sample.theme}`);
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  });
}

/**
 * A night in Paris, fixed: the label of a message depends on the day it is read, and the journey
 * must not depend on the hour it runs at (CI read « 11:07 PM yesterday » at 00:07 in Paris).
 */
const PARIS_NIGHT = Date.parse('2026-11-28T23:30:00Z');
/**
 * Every row dated from that night: yesterday's late message (its longest English label, unread,
 * a file and a star), one of today, and two of earlier days.
 */
const NIGHT_RECEIVED: Record<string, string> = {
  m1: '2026-11-28T22:07:00Z',
  m2: '2026-11-28T23:10:00Z',
  m3: '2026-11-27T17:30:00Z',
  m4: '2026-11-26T21:30:00Z',
};
const NIGHT_ROWS: typeof ROWS = ROWS.map(row => ({
  ...row,
  received_at: NIGHT_RECEIVED[row.id] ?? row.received_at,
}));

/**
 * Owner adjustments (2026-11-27), measured: beside the open message a row carries what it says of
 * itself before the sender, its time before its day, its delete and its « ⋮ » at the end of the
 * first line, centred on that time, whatever the label says. A phone draws its own row (owner,
 * 2026-12-05), as the inbox analysis draws a mail: the name over its address, the time over its
 * day beside them, then the « ⋮ » centred on them, every act in it, the delete included (owner,
 * 2026-12-05 evening: a slide of the row is the quick one); what the row says of itself opens the
 * subject's line, which reads to the row's edge under it.
 */
for (const sample of [
  { width: 1280, theme: 'light' },
  { width: 390, theme: 'dark' },
  { width: 320, theme: 'oled' },
] as const) {
  test(`a folded row lines its first line up at ${sample.width}px in ${sample.theme}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: sample.width, height: 900 });
    const phone = sample.width < 640;
    await page.clock.setFixedTime(PARIS_NIGHT);
    await prepareTheme(page, sample.theme);
    await authenticate({ timezone: 'Europe/Paris' });
    await playTheApi(mockApi, { rows: NIGHT_ROWS });
    await page.goto('/en/dashboard/tools/mail');
    await waitForHydration(page, 'a[data-mail-row]');

    for (const [subject, sender, label] of [
      ['Committee agenda for Thursday', 'Camille Martin', /^11:07\s?PM\s+yesterday$/],
      ['Your October statement is available', 'Horizon Bank', /^12:10\s?AM$/],
    ] as const) {
      const line = rowOf(page, subject);
      await expect(line.locator('time')).toHaveText(label);
      const time = await boxOf(line.locator('time'));
      const menu = await boxOf(line.getByRole('button', { name: `Actions: ${subject}` }));
      // The « ⋮ » on the first line, centred on the time, at every width.
      expect(Math.abs(middleOf(menu) - middleOf(time))).toBeLessThanOrEqual(2);
      if (phone) {
        // On a phone the delete is in the « ⋮ »: no square beside it.
        await expect(line.getByRole('button', { name: `Delete: ${subject}` })).toBeHidden();
        expect(time.x + time.width).toBeLessThanOrEqual(menu.x);
      } else {
        // Wider, the delete stays beside the « ⋮ », centred on the time too.
        const drop = await boxOf(line.getByRole('button', { name: `Delete: ${subject}` }));
        expect(Math.abs(middleOf(drop) - middleOf(time))).toBeLessThanOrEqual(2);
        expect(time.x + time.width).toBeLessThanOrEqual(drop.x);
        expect(drop.x + drop.width).toBeLessThanOrEqual(menu.x);
      }
      // The label never takes the sender's place: at 320 px yesterday's left it none.
      const who = await boxOf(line.getByText(sender, { exact: true }).locator('xpath=..'));
      expect(who.width).toBeGreaterThanOrEqual(40);
      expect(who.x + who.width).toBeLessThanOrEqual(time.x);
    }

    const row = rowOf(page, 'Committee agenda for Thursday');
    const files = await boxOf(row.getByRole('img', { name: 'Has attachments' }));
    const star = await boxOf(row.getByRole('img', { name: 'Starred' }));
    // Before the sender on its line; on a phone, before the subject on the subject's line.
    const beside = await boxOf(
      phone ? row.getByText('Committee agenda for Thursday') : row.getByText('Camille Martin')
    );
    expect(files.x + files.width).toBeLessThanOrEqual(star.x);
    expect(star.x + star.width).toBeLessThanOrEqual(beside.x);
    expect(Math.abs(middleOf(files) - middleOf(beside))).toBeLessThanOrEqual(3);
    if (phone) {
      // The unread dot stands in the row's margin, 10 px clear of the name (owner, 2026-12-05).
      const name = await boxOf(row.getByText('Camille Martin'));
      const dot = await row.evaluate(element => {
        const mark = element.querySelector('span.rounded-full.bg-primary');
        const box = mark?.getBoundingClientRect();
        return box ? { x: box.x, width: box.width } : null;
      });
      if (dot) expect(name.x - (dot.x + dot.width)).toBeGreaterThanOrEqual(9);
      await keepShot(page, `mail-phone-row-${sample.width}-${sample.theme}.png`);
    }

    // A message of an earlier day tells its time, then its day.
    await expect(rowOf(page, 'Re: Mountain weekend').locator('time')).toHaveText(
      /^\d{2}:\d{2}\s?(AM|PM)?\s+\S+/
    );
    await expectNoOverflow(page, `a folded row at ${sample.width}px`);
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  });
}

/**
 * Owner, 2026-12-02: what was created from a mail — an event, a task, a reminder, through « Ask
 * LIA » or the inbox analysis — marks its row before the sender, as its files and its star do,
 * one glyph per kind, read apart from the listing in LIA's own record (each row with its
 * Message-ID), in full, beside the open message and on a phone.
 */
for (const sample of [
  { width: LIST_ALONE, theme: 'light', address: '' },
  { width: 1280, theme: 'dark', address: '?id=m1' },
  { width: 390, theme: 'oled', address: '' },
  { width: 320, theme: 'light', address: '' },
] as const) {
  test(`a row says what was made from its mail at ${sample.width}px in ${sample.theme}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: sample.width, height: 900 });
    await prepareTheme(page, sample.theme);
    await authenticate({ timezone: 'Europe/Paris' });
    const rows = ROWS.map(row => ({ ...row, rfc_id: `<${row.id}@mail.example.org>` }));
    const played = await playTheApi(mockApi, {
      rows,
      made: [
        { id: 'm1', kinds: ['event', 'task', 'reminder'] },
        { id: 'm3', kinds: ['reminder'] },
      ],
    });
    await page.goto(`/en/dashboard/tools/mail${sample.address}`);
    await waitForHydration(page, 'a[data-mail-row]');

    const first = rowOf(page, 'Committee agenda for Thursday');
    const event = first.getByRole('img', { name: 'Event created from this email' });
    const task = first.getByRole('img', { name: 'Task created from this email' });
    const reminder = first.getByRole('img', { name: 'Reminder created from this email' });
    for (const mark of [event, task, reminder]) await expect(mark).toBeVisible();
    await expect(event).toHaveAttribute('title', 'Event created from this email');
    // The sender as it is SEEN: the box its name is cut to, not the name's own width.
    const sender = await boxOf(first.getByText('Camille Martin').locator('xpath=..'));
    const files = await boxOf(first.getByRole('img', { name: 'Has attachments' }));
    const boxes = [await boxOf(event), await boxOf(task), await boxOf(reminder)];
    // In one order, before the files, the star and the sender.
    expect(boxes[0].x + boxes[0].width).toBeLessThanOrEqual(boxes[1].x + 0.5);
    expect(boxes[1].x + boxes[1].width).toBeLessThanOrEqual(boxes[2].x + 0.5);
    expect(boxes[2].x + boxes[2].width).toBeLessThanOrEqual(files.x + 0.5);
    // On the sender's line where it leaves the sender room, else on a line of their own before
    // it: five marks never squeeze the name out (at 320 px it was gone, 59 px at 390 px, 19 px
    // beside the open message at 1280 px, 2026-12-03). A phone's row gives the name its whole
    // line and opens the subject's line with them (owner, 2026-12-05).
    expect(sender.width).toBeGreaterThanOrEqual(64);
    const subject = await boxOf(first.getByText('Committee agenda for Thursday'));
    for (const box of boxes) {
      const sameLine = Math.abs(middleOf(box) - middleOf(sender)) <= 3;
      const lineBefore = box.y + box.height <= sender.y + 1;
      const subjectLine =
        sample.width < 640 && Math.abs(middleOf(box) - middleOf(subject)) <= 3 && box.x < subject.x;
      expect(sameLine || lineBefore || subjectLine).toBe(true);
    }
    await expect(
      rowOf(page, 'Minutes — sprint review 22').getByRole('img', {
        name: 'Reminder created from this email',
      })
    ).toBeVisible();
    await expect(
      rowOf(page, 'Your October statement is available').getByRole('img', {
        name: /created from this email/,
      })
    ).toHaveCount(0);
    // One read for the page shown, each mail with its Message-ID.
    expect(played.madeAsked).toEqual([rows.map(row => ({ id: row.id, rfc_id: row.rfc_id }))]);
    await expectNoOverflow(page, `made marks ${sample.width}px ${sample.theme}`);
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
    await keepShot(page, `mail-made-marks-${sample.width}-${sample.theme}.png`);
  });
}

test('a mailbox that offers no reply mark is asked for none', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi);
  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await expect(page.getByText('Your October statement is available')).toBeVisible();

  expect(played.marksAsked).toEqual([]);
});

/**
 * Owner requests (2026-11-05, 2026-11-27): laid out in full, a row's acts start at its left, on
 * the line of its checkbox and above the sender; what the row says of itself stands before the
 * sender, on the sender's line.
 */
test('a row’s acts start at its left, on the line of its checkbox, above the sender', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: LIST_ALONE, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);
  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');

  const row = rowOf(page, 'Committee agenda for Thursday');
  const tick = await boxOf(row.getByRole('checkbox'));
  const act = await boxOf(row.getByRole('button', { name: /^Mark as read/ }));
  const link = await boxOf(row.locator('a[data-mail-row]'));

  expect(Math.abs(middleOf(act) - middleOf(tick))).toBeLessThanOrEqual(1);
  expect(act.x - (tick.x + tick.width)).toBeLessThanOrEqual(16);
  expect(act.y + act.height).toBeLessThanOrEqual(link.y + 1);
  const files = await boxOf(row.getByRole('img', { name: 'Has attachments' }));
  const sender = await boxOf(row.getByText('Camille Martin'));
  expect(files.x + files.width).toBeLessThanOrEqual(sender.x);
  expect(Math.abs(middleOf(files) - middleOf(sender))).toBeLessThanOrEqual(3);
});

/**
 * A compact line needs a list that stands alone: on a phone (no toggle there) and beside the open
 * message (always, from `xl`) every row is drawn in full, whatever density was chosen (measured
 * 2026-11-29: the compact row laid its 160-px sender column over its subject and its time under
 * its acts, at 320 px and in the 132-px link of the list folded at 1280 px).
 */
for (const width of [390, 320, 1280]) {
  test(`rows are drawn in full where a compact line cannot stand, at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.clock.setFixedTime(PARIS_NIGHT);
    await page.addInitScript(() => localStorage.setItem('lia_workbench_mail_density', 'compact'));
    await authenticate({ timezone: 'Europe/Paris' });
    await playTheApi(mockApi, { rows: NIGHT_ROWS });
    await page.goto('/en/dashboard/tools/mail');
    await waitForHydration(page, 'a[data-mail-row]');

    const subject = 'Committee agenda for Thursday';
    const line = rowOf(page, subject);
    const who = await boxOf(line.getByText('Camille Martin', { exact: true }));
    const what = await boxOf(line.getByText(subject, { exact: true }));
    const time = await boxOf(line.locator('time'));
    // From `sm` the delete stands among the row's acts; a phone keeps it in the row's « ⋮ »
    // (owner, 2026-12-05: its row slides to delete it).
    const acts = await boxOf(
      width < 640
        ? line.getByRole('button', { name: `Actions: ${subject}` })
        : line.getByRole('button', { name: `Delete: ${subject}` })
    );
    // In full: the subject stands on its own line under the sender, the time before the acts.
    expect(what.y).toBeGreaterThanOrEqual(who.y + who.height - 1);
    expect(time.x + time.width).toBeLessThanOrEqual(acts.x);
    await expectNoOverflow(page, `rows in full at ${width}px`);
  });
}

/** The list's width at every frame, until the reader has been gone for twenty of them. */
function filmOfTheListWidth(page: Page): Promise<number[]> {
  return page.evaluate(
    () =>
      new Promise<number[]>(resolve => {
        const widths: number[] = [];
        let framesWithoutTheReader = 0;
        const frame = () => {
          const list = document.querySelector('ul:has(a[data-mail-row])');
          widths.push(list?.getBoundingClientRect().width ?? 0);
          if (document.querySelector('article') === null) framesWithoutTheReader += 1;
          if (framesWithoutTheReader < 20) requestAnimationFrame(frame);
          else resolve(widths);
        };
        requestAnimationFrame(frame);
      })
  );
}

/**
 * This suite runs as a person who asked for less motion, and that person gets the final layout at
 * once. A transition of any duration, however short, paints a frame at the old value: the list at
 * no width at all, once its reader closes.
 */
test('a closing reader gives the list its room in one step', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: LIST_ALONE, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);
  await page.goto('/en/dashboard/tools/mail?id=m1');
  await waitForHydration(page, 'a[data-mail-row]');
  const reader = page.getByRole('article', { name: 'Committee agenda for Thursday' });
  await expect(reader).toBeVisible();

  const film = filmOfTheListWidth(page);
  await reader.getByRole('button', { name: 'Inbox' }).click();
  await expect(page.getByRole('article')).toHaveCount(0);
  const widths = await film;

  const [before, after] = [widths[0], widths[widths.length - 1]];
  expect(after).toBeGreaterThan(before);
  expect(Math.min(...widths)).toBeGreaterThanOrEqual(before);
});

/** Owner request (2026-11-05): the unread dot stands before the sender, whatever the width. */
for (const width of [1280, 390]) {
  test(`the unread dot stands before the sender at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ timezone: 'Europe/Paris' });
    await playTheApi(mockApi);
    await page.goto('/en/dashboard/tools/mail');
    await waitForHydration(page, 'a[data-mail-row]');

    const unread = rowOf(page, 'Committee agenda for Thursday');
    const dot = await boxOf(unread.locator('a[data-mail-row] .bg-primary'));
    const name = await boxOf(unread.getByText('Camille Martin'));
    expect(dot.x + dot.width).toBeLessThanOrEqual(name.x);
    expect(name.x - (dot.x + dot.width)).toBeLessThanOrEqual(12);
    expect(Math.abs(middleOf(dot) - middleOf(name))).toBeLessThanOrEqual(3);

    const read = rowOf(page, 'Minutes — sprint review 22');
    await expect(read.locator('a[data-mail-row] .bg-primary')).toHaveCount(0);
    const sender = await boxOf(read.getByText('Product team'));
    const subject = await boxOf(read.getByText('Minutes — sprint review 22'));
    expect(sender.x).toBe(subject.x);
  });
}

test('in the compact density the names line up, read or not', async ({
  page,
  authenticate,
  mockApi,
}) => {
  // The list stands alone below `xl`: from there it always stands beside the open message,
  // where its rows are drawn in full.
  await page.setViewportSize({ width: 1200, height: 900 });
  await page.addInitScript(() => localStorage.setItem('lia_workbench_mail_density', 'compact'));
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);
  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');

  const unread = rowOf(page, 'Committee agenda for Thursday');
  const dot = await boxOf(unread.locator('a[data-mail-row] .bg-primary'));
  const name = await boxOf(unread.getByText('Camille Martin'));
  const other = await boxOf(rowOf(page, 'Minutes — sprint review 22').getByText('Product team'));

  expect(dot.x + dot.width).toBeLessThanOrEqual(name.x);
  expect(other.x).toBe(name.x);
});

/**
 * Owner request (2026-11-05): where a row's acts are laid out their star says it all; folded in
 * a menu, on a phone or beside the open message, the mark is the only one left to see.
 */
for (const sample of [
  { width: LIST_ALONE, address: '', mark: false },
  { width: 1280, address: '?id=m2', mark: true },
  { width: 390, address: '', mark: true },
]) {
  test(`a starred row shows one star at ${sample.width}px on ${sample.address || 'the list'}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: sample.width, height: 900 });
    await authenticate({ timezone: 'Europe/Paris' });
    await playTheApi(mockApi);
    await page.goto(`/en/dashboard/tools/mail${sample.address}`);
    await waitForHydration(page, 'a[data-mail-row]');

    const row = rowOf(page, 'Committee agenda for Thursday');
    const mark = row.getByRole('img', { name: 'Starred' });
    const act = row.getByRole('button', { name: /^Remove the star/ });
    await expect(sample.mark ? mark : act).toBeVisible();
    await expect(sample.mark ? act : mark).toBeHidden();
  });
}

/**
 * On a phone a row's delete is in its « ⋮ », and a slide of the row, either way, is the quick one
 * (owner, 2026-12-05): past a third of the row the mail goes to the trash and the row leaves; a
 * short slide comes back, opening and deleting nothing. A real finger: Chromium's touch input.
 */
test.describe('on a phone, a slide of a mail', () => {
  test.use({ hasTouch: true });

  test('either way puts it in the trash, a short one doing nothing', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await authenticate({ timezone: 'Europe/Paris' });
    const played = await playTheApi(mockApi);
    await page.goto('/en/dashboard/tools/mail');
    await waitForHydration(page, 'a[data-mail-row]');

    const first = rowOf(page, 'Committee agenda for Thursday');
    await first.getByRole('button', { name: 'Actions: Committee agenda for Thursday' }).click();
    await expect(page.getByRole('menuitem', { name: 'Delete', exact: true })).toBeVisible();
    await page.keyboard.press('Escape');

    await slideFinger(page, first, -60);
    await expect(first).toBeVisible();
    await expect(first.locator('[data-swipe-surface]')).not.toHaveAttribute('style', /translateX/);
    expect(played.moves).toEqual([]);
    expect(new URL(page.url()).searchParams.get('id')).toBeNull();

    await slideFinger(page, first, -160);
    await expect.poll(() => played.moves.length).toBe(1);
    expect(played.moves[0]).toMatchObject({ message_ids: ['m1'], to: 'system:trash' });
    await expect(page.getByText('Committee agenda for Thursday', { exact: true })).toHaveCount(0);

    const second = rowOf(page, 'Your October statement is available');
    await slideFinger(page, second, 160);
    await expect.poll(() => played.moves.length).toBe(2);
    expect(played.moves[1]).toMatchObject({ message_ids: ['m2'], to: 'system:trash' });
    await expect(
      page.getByText('Your October statement is available', { exact: true })
    ).toHaveCount(0);
    expect(new URL(page.url()).searchParams.get('id')).toBeNull();
    await expectNoOverflow(page, 'the mail list after two slides');
  });
});

test('a selection is trashed and what could not be is said', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: LIST_ALONE, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page
    .getByRole('checkbox', {
      name: 'Select the message from Camille Martin: Committee agenda for Thursday',
    })
    .check();
  await page
    .getByRole('checkbox', {
      name: 'Select the message from Horizon Bank: Your October statement is available',
    })
    .check();
  const bar = page.getByRole('region', { name: 'Selected messages' });
  await expect(bar.getByText('2 selected')).toBeVisible();
  await bar.getByRole('button', { name: 'Delete' }).click();

  await expect(page.getByText('Done for 1, not for 1: those stay listed.')).toBeVisible();
  await expect(page.getByText('Committee agenda for Thursday')).toHaveCount(0);
  await expect(page.getByText('Your October statement is available')).toBeVisible();
});

/**
 * The acts of a selection hold on ONE line (owner, 2026-11-11): nine buttons in words took the
 * list's first screen once a message was open beside it. What a sorting uses most stands in the
 * bar while the bar holds it; where the list is narrow it joins « … » instead of taking a line.
 */
test('the acts of a selection hold on one line, and fold behind « … » where the list is narrow', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: LIST_ALONE, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  for (const name of [
    'Select the message from Camille Martin: Committee agenda for Thursday',
    'Select the message from Product team: Minutes — sprint review 22',
  ]) {
    await page.getByRole('checkbox', { name }).check();
  }

  const bar = page.getByRole('region', { name: 'Selected messages' });
  const count = bar.getByText('2 selected');
  const out = bar.getByRole('button', { name: 'Clear the selection' });
  const read = bar.getByRole('button', { name: 'Mark as read' });
  const more = bar.getByRole('button', { name: 'More actions' });
  const drop = bar.getByRole('button', { name: 'Delete' });
  // One line of icons is a count's height and a little air, never a second row.
  const oneLine = 56;

  // The list alone is wide: marking read and archiving stand in the bar.
  await expectOnOneLine(count, out, read, bar.getByRole('button', { name: 'Archive' }), more, drop);
  expect((await boxOf(bar)).height).toBeLessThanOrEqual(oneLine);
  expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);

  // A large screen shows a message beside it, which narrows the list: the icons join « … »,
  // the bar keeps its line.
  await page.setViewportSize({ width: 1280, height: 900 });
  await expect(page.getByRole('article')).toBeVisible();
  await expect(read).toHaveCount(0);
  await expectOnOneLine(count, out, more, drop);
  await expectInside(bar, drop);
  expect((await boxOf(bar)).height).toBeLessThanOrEqual(oneLine);
  expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);

  await more.click();
  await expect(page.getByRole('menuitem')).toHaveText([
    'Mark as read',
    'Mark as unread',
    'Star',
    'Archive',
    'Move to…',
    'Report as spam',
    'Labels',
  ]);
  // The labels stand under their own line, each stating what is true of the selection.
  await page.getByRole('menuitem', { name: 'Labels' }).click();
  await expect(page.getByRole('menuitemcheckbox', { name: 'Work' })).toHaveAttribute(
    'aria-checked',
    'true'
  );
  await expect(page.getByRole('menuitemcheckbox', { name: 'Home' })).toHaveAttribute(
    'aria-checked',
    'false'
  );
  await expectNoOverflow(page, 'the labels of a selection, the list narrow');
  await page.keyboard.press('ArrowLeft');
  await page.getByRole('menuitem', { name: 'Archive' }).click();

  await expect
    .poll(() => played.moves.at(-1))
    .toEqual({ message_ids: ['m1', 'm3'], to: 'system:archive', origin: 'system:inbox' });
});

test('a phone holds the acts of a selection on one line too', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page.getByRole('button', { name: 'Select', exact: true }).click();
  await page
    .getByRole('checkbox', {
      name: 'Select the message from Camille Martin: Committee agenda for Thursday',
    })
    .check();

  const bar = page.getByRole('region', { name: 'Selected messages' });
  await expectOnOneLine(
    bar.getByText('1 selected'),
    bar.getByRole('button', { name: 'Clear the selection' }),
    bar.getByRole('button', { name: 'More actions' }),
    bar.getByRole('button', { name: 'Delete' })
  );
  expect((await boxOf(bar)).height).toBeLessThanOrEqual(56);
  await expectNoOverflow(page, 'a selection at 360px');
  expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
});

test('a message archived comes back by the toast, under the id it left with', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: LIST_ALONE, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page.getByRole('button', { name: 'Archive “Your October statement is available”' }).click();

  await expect(page.getByText('1 message archived')).toBeVisible();
  await page.getByRole('button', { name: 'Undo' }).click();

  await expect(page.getByText('1 message back')).toBeVisible();
  expect(played.moves).toEqual([
    { message_ids: ['m2'], to: 'system:archive', origin: 'system:inbox' },
    { message_ids: ['m2-moved'], to: 'system:inbox', origin: 'system:archive' },
  ]);
});

test('a row dragged to a folder lands there, and a short press still opens it', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  const row = page.locator('a[data-mail-row]').filter({ hasText: 'Your October statement' });
  const folder = page.locator('a[data-folder="Label_8"]');
  const from = (await row.boundingBox())!;
  const to = (await folder.boundingBox())!;

  await page.mouse.move(from.x + 40, from.y + 10);
  await page.mouse.down();
  await page.mouse.move(from.x + 20, from.y + 10, { steps: 4 });
  await page.mouse.move(to.x + 30, to.y + 10, { steps: 8 });
  await expect(page.getByText('1 message', { exact: true })).toBeVisible();
  await page.mouse.up();

  await expect(page.getByText('1 message moved')).toBeVisible();
  expect(played.moves).toEqual([{ message_ids: ['m2'], to: 'Label_8', origin: 'system:inbox' }]);
  await expect(page).not.toHaveURL(/id=/);
});

test('on a phone every act of the open message stays within reach', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail?id=m1');
  const reader = page.getByRole('article');
  await expect(reader.getByRole('button', { name: 'Ask LIA' })).toBeVisible();

  for (const button of await reader.getByRole('button').all()) {
    const box = await button.boundingBox();
    if (box) expect(box.x + box.width).toBeLessThanOrEqual(390);
  }
  await reader.getByRole('button', { name: 'More actions' }).click();
  await expect(page.getByRole('menuitem', { name: 'Archive' })).toBeVisible();
  await expect(page.getByRole('menuitem', { name: 'Move to…' })).toBeVisible();
  await expect(page.getByRole('menuitem', { name: 'Report as spam' })).toBeVisible();
});

/*
 * AN OPEN MESSAGE'S BAR: « … », then the trash, then the question (owner, 2026-11-06); on a large
 * screen « Move to » and « Report spam » stand before « … » (owner, 2026-11-27).
 */
for (const width of [1280, 390]) {
  test(`a message's bar ends on the trash and the question at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 844 });
    await authenticate({ timezone: 'Europe/Paris' });
    await playTheApi(mockApi);

    await page.goto('/en/dashboard/tools/mail?id=m1');
    const reader = page.getByRole('article', { name: 'Committee agenda for Thursday' });
    await expectOnOneLine(
      reader.getByRole('button', { name: 'More actions' }),
      reader.getByRole('button', { name: 'Delete' }),
      reader.getByRole('button', { name: 'Ask LIA' })
    );
    await expect(reader.getByRole('button', { name: 'Archive' })).toHaveCount(0);
    if (width >= 1024) {
      await expectOnOneLine(
        reader.getByRole('button', { name: 'Move to…' }),
        reader.getByRole('button', { name: 'Report as spam' }),
        reader.getByRole('button', { name: 'More actions' })
      );
    } else {
      await expect(reader.getByRole('button', { name: 'Report as spam' })).toHaveCount(0);
      await expect(reader.getByRole('button', { name: 'Move to…' })).toHaveCount(0);
    }
    await expectInside(reader, reader.getByRole('button', { name: 'Ask LIA' }));
    await expectNoOverflow(page, `the message's bar at ${width}px`);
  });
}

/*
 * THE READER OF A LARGE SCREEN: never empty, the list's first message while none is asked
 * (owner, 2026-11-06, then 2026-11-27).
 */
test('a large screen opens on the newest message, unread until the person opens it', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);
  const marks: unknown[] = [];
  page.on('request', request => {
    if (request.url().endsWith('/workbench/mail/read-state')) marks.push(request.postDataJSON());
  });

  await page.goto('/en/dashboard/tools/mail');
  const reader = page.getByRole('article', { name: 'Committee agenda for Thursday' });
  await expect(reader.getByText('Quarter review', { exact: false })).toBeVisible();

  expect(new URL(page.url()).search).toBe('');
  await page.waitForTimeout(1500);
  expect(marks).toEqual([]);

  await page.locator('a[data-mail-row]').first().click();
  await expect.poll(() => new URL(page.url()).searchParams.get('id')).toBe('m1');
  await expect.poll(() => marks.length, { timeout: 5000 }).toBe(1);
});

test('a large screen never leaves its reader empty, and Escape gives the list the keyboard', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1600, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail');
  const first = page.getByRole('article', { name: 'Committee agenda for Thursday' });
  await expect(first).toBeVisible();
  await expect(first.getByRole('button', { name: 'Close the message' })).toHaveCount(0);

  // Shown by the screen itself, it has nothing to close to: its row takes the keyboard.
  await first.getByRole('button', { name: 'Ask LIA' }).focus();
  await page.keyboard.press('Escape');
  await expect(page.locator('a[data-mail-row]').first()).toBeFocused();
  await expect(first).toBeVisible();

  // The person's own message closes back to the first, its row keeping the keyboard (the API
  // played here answers one message whatever the id: the address says which one is asked).
  await page.getByRole('link', { name: /Minutes — sprint review 22/ }).click();
  await expect.poll(() => new URL(page.url()).searchParams.get('id')).toBe('m3');
  await page.getByRole('article').getByRole('button', { name: 'Ask LIA' }).focus();
  await page.keyboard.press('Escape');
  await expect.poll(() => new URL(page.url()).searchParams.get('id')).toBeNull();
  await expect(first).toBeVisible();
  await expect(page.getByRole('link', { name: /Minutes — sprint review 22/ })).toBeFocused();

  // Another folder shows its own first message.
  await page.locator('a[data-folder="Label_7"]').click();
  await expect.poll(() => new URL(page.url()).searchParams.get('folder')).toBe('Label_7');
  await expect(page.getByRole('article')).toHaveCount(1);
  await page.getByRole('button', { name: 'Refresh' }).click();
  await expect(page.getByRole('article')).toHaveCount(1);
});

for (const width of [1024, 390]) {
  test(`at ${width}px the mailbox opens on its list, the folders still in reach`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 844 });
    await authenticate({ timezone: 'Europe/Paris' });
    await playTheApi(mockApi);

    await page.goto('/en/dashboard/tools/mail');
    await waitForHydration(page, 'a[data-mail-row]');
    await expect(page.locator('a[data-mail-row]').first()).toBeVisible();
    await expect(page.getByRole('article')).toHaveCount(0);
  });
}

test('the pane and the pill say what the mailbox leaves unread', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');

  await expect(page.getByRole('link', { name: 'Inbox (2 unread)' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Work (1 unread)' })).toBeVisible();
  await expect(page.getByText('2 unread messages')).toBeAttached();
  await expect(page.getByRole('img', { name: 'Has attachments' }).first()).toBeVisible();
});

test('deletions in a row each act at once, the figures they touched read again one read at a time', async ({
  page,
  authenticate,
  mockApi,
}) => {
  // Incident 2026-12-09 (ADR-414): a few quick deletions stalled the Tools for seconds, each one
  // reading every figure of the mailbox again. The first read of the figures is held here until
  // every deletion is done: none waits for it, and what the later ones touched is read once after.
  let release: () => void = () => undefined;
  const figuresHeld = new Promise<void>(resolve => {
    release = resolve;
  });
  await page.setViewportSize({ width: 1024, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi, { figuresHeld });

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await expect(page.getByRole('link', { name: 'Inbox (2 unread)' })).toBeVisible();
  expect(played.figures).toEqual([null]);

  for (const row of ROWS) {
    const control = page.getByRole('button', { name: `Delete: ${row.subject}` });
    await expectInReach(control, `the delete of « ${row.subject} »`);
    await control.click();
  }

  await expect
    .poll(() => played.moves.map(move => [move.message_ids, move.to]))
    .toEqual(ROWS.map(row => [[row.id], 'system:trash']));
  await expect(page.locator('a[data-mail-row]')).toHaveCount(0);
  // Only the figures a deletion touched, and only those on screen: the inbox and the label of
  // the first mail, never the trash, the spam or « Home », which shows none. A figure is read,
  // never estimated: until its read lands, the pane keeps the one it had.
  expect(played.figures).toEqual([null, ['system:inbox', 'Label_7']]);
  await expect(page.getByRole('link', { name: 'Inbox (2 unread)' })).toBeVisible();

  release();

  await expect.poll(() => played.figures.length).toBe(3);
  expect([...(played.figures[2] ?? [])].sort()).toEqual(['Label_7', 'system:inbox']);
  expect(played.figuresMostAtOnce).toBe(1);
  await expect(page.getByRole('link', { name: 'Inbox', exact: true })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Work', exact: true })).toBeVisible();
  // Nothing is read again once what the deletions touched has been.
  await page.waitForTimeout(500);
  expect(played.figures).toHaveLength(3);
});

for (const width of [390, 1280]) {
  test(`deletions in a row leave the next one in reach at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    // Incident 2026-12-09: unfolded, the notices of three deletions lay over the fourth one's
    // control for five seconds (390, 1024 and 1280 px measured). Folded, they stay above the list.
    const phone = width < 640;
    await page.setViewportSize({ width, height: phone ? 844 : 900 });
    await authenticate({ timezone: 'Europe/Paris' });
    await playTheApi(mockApi);
    await page.goto('/en/dashboard/tools/mail');
    await waitForHydration(page, 'a[data-mail-row]');

    for (const [done, row] of ROWS.entries()) {
      // Every earlier deletion said itself before the next one is looked at.
      await expect(page.locator('[data-sonner-toast]')).toHaveCount(done);
      const control = page.getByRole('button', {
        name: `${phone ? 'Actions' : 'Delete'}: ${row.subject}`,
      });
      await expectInReach(control, `deletion ${done + 1}`);
      await control.click();
      if (phone) await page.getByRole('menuitem', { name: 'Delete', exact: true }).click();
      await expect(control).toHaveCount(0);
    }
    // The newest one, in front, still offers to give its message back.
    await expect(
      page.locator('[data-sonner-toast][data-front="true"]').getByRole('button', { name: 'Undo' })
    ).toBeVisible();
  });
}

test('a filter is deleted after the question says what it does', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);
  let filters = [
    {
      id: 'f1',
      sender: 'news@example.org',
      recipient: null,
      subject: null,
      query: null,
      has_attachment: false,
      add_label_ids: [],
      archive: true,
      mark_read: false,
      forward: null,
    },
  ];
  await mockApi([
    {
      url: /\/api\/v1\/workbench\/mail\/vacation$/,
      json: { enabled: false, subject: '', body: '', start_date: null, end_date: null },
    },
    {
      url: /\/api\/v1\/workbench\/mail\/filters(\?.*)?$/,
      handler: async route => {
        if (route.request().method() === 'DELETE') {
          filters = [];
          await route.fulfill({ status: 204 });
          return;
        }
        await route.fulfill({ json: { filters } });
      },
    },
  ]);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page.getByRole('button', { name: 'Mailbox settings' }).click();
  await page.getByRole('tab', { name: 'Filters' }).click();
  await page.getByRole('button', { name: /^Delete the filter/ }).click();

  const question = page.getByRole('alertdialog');
  await expect(question).toContainText('news@example.org');
  await expect(question).toContainText('Archives');
  await question.getByRole('button', { name: 'Delete' }).click();

  await expect(page.getByText('Filter deleted')).toBeVisible();
  await expect(page.getByRole('button', { name: /^Delete the filter/ })).toHaveCount(0);
});

test('a message is sent once, and the composer closes saying it left', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page
    .getByRole('navigation', { name: 'Folders' })
    .getByRole('button', { name: 'New email' })
    .click();
  const dialog = page.getByRole('dialog', { name: 'New email' });
  await dialog.getByRole('combobox', { name: 'To' }).fill('ana@example.org');
  await dialog.getByRole('textbox', { name: 'Subject' }).fill('Thursday');
  await dialog.getByRole('textbox', { name: 'Message' }).fill('See you there.');
  await dialog.getByRole('button', { name: 'Send' }).dblclick();

  // The toast, not the « Sent » folder of the same name.
  await expect(
    page.locator('[data-sonner-toast]').getByText('Sent', { exact: true })
  ).toBeVisible();
  await expect(dialog).toHaveCount(0);
  expect(played.sends).toBe(1);
});

test('« Send » holds the message a moment, and « Undo » gives it back unsent', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi, { undoSeconds: 5 });

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page
    .getByRole('navigation', { name: 'Folders' })
    .getByRole('button', { name: 'New email' })
    .click();
  const dialog = page.getByRole('dialog', { name: 'New email' });
  await dialog.getByRole('combobox', { name: 'To' }).fill('ana@example.org');
  await dialog.getByRole('textbox', { name: 'Message' }).fill('See you there.');
  await dialog.getByRole('button', { name: 'Send' }).click();

  const undo = page.getByRole('button', { name: 'Undo' });
  await expect(undo).toBeFocused();
  await expect(dialog).toBeHidden();
  await undo.click();

  await expect(dialog.getByRole('textbox', { name: 'Message' })).toHaveValue('See you there.');
  await expect(dialog.getByRole('textbox', { name: 'Message' })).toBeFocused();
  expect(played.sends).toBe(0);
});

/** Opens the composer on a new message, the mail screen read. */
async function newMessage(page: Page, width = 1280) {
  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  const pane = width < 1024 ? page : page.getByRole('navigation', { name: 'Folders' });
  await pane.getByRole('button', { name: 'New email' }).first().click();
  return page.getByRole('dialog', { name: 'New email' });
}

test('words marked in the browser leave with their marks, and the dialog stays clean', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi);

  const dialog = await newMessage(page);
  await dialog.getByRole('combobox', { name: 'To' }).fill('ana@example.org');
  await dialog.getByRole('button', { name: 'Formatting' }).click();
  const words = dialog.getByRole('textbox', { name: 'Message' });
  await words.click();
  await page.keyboard.type('Important');
  await page.keyboard.press('ControlOrMeta+a');
  await dialog.getByRole('button', { name: 'Bold' }).click();
  await expect(words.locator('b, strong')).toHaveText('Important');

  const scan = await new AxeBuilder({ page }).include('[role="dialog"]').analyze();
  expect(scan.violations).toEqual([]);

  await dialog.getByRole('button', { name: 'Send' }).click();

  await expect(dialog).toHaveCount(0);
  expect(String(played.bodies[0]?.html)).toMatch(/<(b|strong)>Important<\/(b|strong)>/);
  expect(played.bodies[0]?.body).toBe('Important');
});

test('what is pasted arrives as words, whatever the page it came from', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);

  const dialog = await newMessage(page);
  await dialog.getByRole('button', { name: 'Formatting' }).click();
  const words = dialog.getByRole('textbox', { name: 'Message' });
  await words.click();
  await words.evaluate(field => {
    const data = new DataTransfer();
    const plain = 'plain words';
    const html = '<img src=x onerror=alert(1)><b>marked</b>';
    data.setData('text/plain', plain);
    data.setData('text/html', html);
    const event = new ClipboardEvent('paste', { bubbles: true, cancelable: true });
    // Firefox discards clipboardData in a synthetic event's constructor.
    // Supply this event's real DataTransfer without replacing the paste handler.
    Object.defineProperty(event, 'clipboardData', { value: data });
    if (
      event.clipboardData?.getData('text/plain') !== plain ||
      event.clipboardData?.getData('text/html') !== html
    ) {
      throw new Error('The synthetic paste must carry both plain text and HTML.');
    }
    field.dispatchEvent(event);
  });

  await expect(words).toHaveText('plain words');
  await expect(words.locator('img, b')).toHaveCount(0);
});

test('a link is made of the selection, and an address nobody should follow is refused', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);

  const dialog = await newMessage(page);
  await dialog.getByRole('button', { name: 'Formatting' }).click();
  const words = dialog.getByRole('textbox', { name: 'Message' });
  await words.click();
  await page.keyboard.type('site');
  await page.keyboard.press('ControlOrMeta+a');
  await dialog.getByRole('button', { name: 'Link' }).click();
  const address = page.getByRole('textbox', { name: 'Address' });

  await address.fill('javascript:alert(1)');
  await page.getByRole('button', { name: 'Add', exact: true }).click();
  await expect(page.getByText('This address cannot be a link')).toBeVisible();

  await address.fill('example.org');
  await page.getByRole('button', { name: 'Add', exact: true }).click();

  await expect(words.getByRole('link', { name: 'site' })).toHaveAttribute(
    'href',
    'https://example.org'
  );
});

test('a reply shows whom it reaches and leaves to whom the person left', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page.locator('a[data-mail-row]').first().click();
  await page.getByRole('button', { name: 'Reply', exact: true }).first().click();
  const dialog = page.getByRole('dialog', { name: 'Reply' });
  const copies = dialog.getByRole('combobox', { name: 'Cc' });
  await expect(dialog.getByRole('combobox', { name: 'To' })).toHaveValue('ana@example.org');
  await expect(copies).toHaveValue('carl@example.org');

  await copies.fill('');
  await dialog.getByRole('textbox', { name: 'Message' }).fill('Thanks');
  await dialog.getByRole('button', { name: 'Send' }).click();

  await expect(dialog).toHaveCount(0);
  expect(played.replies[0]).toMatchObject({ to: ['ana@example.org'], cc: [], body: 'Thanks' });
});

/** Owner question (2026-11-06): an answer can be kept for later, as a new message can. */
test('a reply is kept as a draft of its thread, and the composer closes on it', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page.locator('a[data-mail-row]').first().click();
  await page.getByRole('button', { name: 'Reply', exact: true }).first().click();
  const dialog = page.getByRole('dialog', { name: 'Reply' });
  await expect(dialog.getByRole('combobox', { name: 'To' })).toHaveValue('ana@example.org');
  await dialog.getByRole('textbox', { name: 'Message' }).fill('Later');
  await dialog.getByRole('button', { name: 'Draft' }).click();

  await expect(dialog).toHaveCount(0);
  await expect(page.getByText('Draft saved')).toBeVisible();
  expect(played.drafts).toHaveLength(1);
  expect(played.drafts[0]).toMatchObject({
    origin: { kind: 'reply' },
    body: 'Later',
    to: ['ana@example.org'],
    cc: ['carl@example.org'],
  });
  expect(played.replies).toHaveLength(0);
});

test('a forward asks whom it goes to before it is kept', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page.locator('a[data-mail-row]').first().click();
  await page.getByRole('button', { name: 'Forward' }).first().click();
  const dialog = page.getByRole('dialog', { name: 'Forward' });
  await dialog.getByRole('button', { name: 'Draft' }).click();

  await expect(dialog.getByRole('alert')).toBeVisible();
  expect(played.drafts).toHaveLength(0);
  await dialog.getByRole('combobox', { name: 'To' }).fill('ana@example.org');
  await dialog.getByRole('button', { name: 'Draft' }).click();

  await expect(dialog).toHaveCount(0);
  expect(played.drafts[0]).toMatchObject({ origin: { kind: 'forward' }, to: ['ana@example.org'] });
});

/** Owner requests (2026-11-06): one column, its words at one edge, LIA at the other. */
for (const width of [390, 1280]) {
  test(`a new email lines its fields up at ${width}px`, async ({ page, authenticate, mockApi }) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate({ timezone: 'Europe/Paris' });
    await playTheApi(mockApi, { assists: true });

    const dialog = await newMessage(page, width);
    const copies = dialog.getByRole('button', { name: 'Cc / Bcc' });
    const toLabel = dialog.getByText('To', { exact: true });
    const toBox = await toLabel.boundingBox();
    expect(Math.abs((await wordStartOf(copies)) - (toBox?.x ?? 0))).toBeLessThanOrEqual(1);

    const subject = dialog.getByRole('textbox', { name: 'Subject' });
    const body = dialog.getByRole('textbox', { name: 'Message' });
    const writes = dialog.getByRole('button', { name: 'Write with LIA' });
    await expect(writes).toHaveCount(2);
    await expectSameEnd(writes.first().locator('svg'), subject);
    await expectSameEnd(writes.last().locator('svg'), body);

    const send = dialog.getByRole('button', { name: 'Send' });
    const draft = dialog.getByRole('button', { name: 'Draft' });
    const cancel = dialog.getByRole('button', { name: 'Cancel' });
    if (width === 390) await expectStackedWhole(send, draft, cancel);
    else await expectOnOneLine(cancel, draft, send);
    await expectNoOverflow(page, `the composer at ${width}px`);
  });
}

/** Owner request (2026-11-06): the menu names the acts; its trigger has named the message. */
test('a row’s menu on a phone says what it does, not which message again', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  // The delete joined the « ⋮ » (owner, 2026-12-05: the row slides to delete it): the row
  // draws no delete of its own, and the menu names every act in words, the delete among them.
  await expect(
    rowOf(page, 'Committee agenda for Thursday').getByRole('button', {
      name: 'Delete: Committee agenda for Thursday',
    })
  ).toHaveCount(0);
  await page.getByRole('button', { name: 'Actions: Committee agenda for Thursday' }).click();

  const lines = await page.getByRole('menuitem').allTextContents();
  expect(lines).toContain('Archive');
  expect(lines).toContain('Delete');
  expect(lines.filter(line => line.includes('Committee agenda'))).toEqual([]);
});

test.describe('on a touch screen', () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 390, height: 844 } });
  test.skip(({ browserName }) => browserName === 'firefox', 'no mobile emulation');

  /** Owner report (2026-11-06): iOS zoomed into a small field and stayed there. */
  test('no field of a message is one iOS would zoom into, plain or formatted', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ timezone: 'Europe/Paris' });
    await playTheApi(mockApi);

    await page.goto('/en/dashboard/tools/mail');
    await waitForHydration(page, 'a[data-mail-row]');
    await expectNoZoomOnFocus(page);
    await page.getByRole('button', { name: 'New email' }).first().click();
    const dialog = page.getByRole('dialog', { name: 'New email' });
    await dialog.getByRole('button', { name: 'Cc / Bcc' }).click();
    await expectNoZoomOnFocus(page);
    await dialog.getByRole('button', { name: 'Formatting' }).click();
    await expect(dialog.getByRole('textbox', { name: 'Message' })).toHaveAttribute(
      'contenteditable',
      'true'
    );
    await expectNoZoomOnFocus(page);
  });
});

test('a file of the device leaves with the message, and nothing leaves before it arrives', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await authenticate({ timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page.getByRole('button', { name: 'New email' }).first().click();
  const dialog = page.getByRole('dialog', { name: 'New email' });
  await dialog.getByRole('combobox', { name: 'To' }).fill('ana@example.org');
  await dialog.getByLabel('From this device').setInputFiles({
    name: 'notes.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from('hello'),
  });

  await expect(dialog.getByText('notes.txt')).toBeVisible();
  await dialog.getByRole('button', { name: 'Send' }).click();

  await expect(dialog).toHaveCount(0);
  expect(played.bodies[0]?.attachment_ids).toEqual(['11111111-1111-4111-8111-111111111111']);
});

test('a quiet composer saves by itself and says so, and sends that draft', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi, { autosaveSeconds: 1 });

  const dialog = await newMessage(page);
  await dialog.getByRole('textbox', { name: 'Message' }).fill('Later');

  await expect(dialog.getByText('Saved in your drafts')).toBeVisible();
  expect(played.drafts).toHaveLength(1);
  expect(played.drafts[0]).toMatchObject({ body: 'Later' });
});

test('a signature written in the settings closes the next message', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page.getByRole('button', { name: 'Mailbox settings' }).click();
  await page.getByRole('tab', { name: 'Signature' }).click();
  await page.getByRole('textbox', { name: 'Your signature' }).fill('Ana Lima');
  await page.getByRole('button', { name: 'Save' }).click();
  await expect(page.locator('[data-sonner-toast]').getByText('Signature saved')).toBeVisible();
  await page.keyboard.press('Escape');

  await page
    .getByRole('navigation', { name: 'Folders' })
    .getByRole('button', { name: 'New email' })
    .click();

  await expect(
    page.getByRole('dialog', { name: 'New email' }).getByRole('textbox', { name: 'Message' })
  ).toHaveValue('\n\n-- \nAna Lima');
});

test('the composer leaves the mail usable behind it', async ({ page, authenticate, mockApi }) => {
  await page.setViewportSize({ width: 1600, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page
    .getByRole('navigation', { name: 'Folders' })
    .getByRole('button', { name: 'New email' })
    .click();
  await expect(page.getByRole('dialog', { name: 'New email' })).toBeVisible();

  await page.locator('a[data-mail-row]').first().click();

  await expect(page).toHaveURL(/id=/);
  await expect(page.getByRole('dialog', { name: 'New email' })).toBeVisible();
  const scan = await new AxeBuilder({ page }).include('main').analyze();
  expect(scan.violations).toEqual([]);
});

test('on a phone the first message comes in the first half of the screen', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');

  const box = await page.locator('a[data-mail-row]').first().boundingBox();
  expect(box?.y ?? Number.POSITIVE_INFINITY).toBeLessThan(330);
  await expectNoOverflow(page, 'mail list at 390px');
});

test('an image the message carries is drawn in its frame, with no click and nothing asked', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1600, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi, { html: '<p>Hello</p><img src="cid:logo@x" alt="logo">' });
  await mockApi([
    {
      url: /\/api\/v1\/workbench\/mail\/message\/images/,
      json: {
        images: [
          {
            cid: 'logo@x',
            data_url:
              'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7',
          },
        ],
        skipped: 0,
      },
    },
  ]);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page.locator('a[data-mail-row]').first().click();

  const frame = page.frameLocator('iframe[title]');
  await expect
    .poll(() =>
      frame
        .getByRole('img', { name: 'logo' })
        .evaluate(image => (image as HTMLImageElement).naturalWidth)
    )
    .toBe(1);
  await expect(page.getByText(/Remote images are hidden/)).toHaveCount(0);
});

test('one click leaves a list after a question, by the message alone', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1600, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);
  const posts: unknown[] = [];
  await mockApi([
    {
      url: /\/api\/v1\/workbench\/mail\/message\/unsubscribe/,
      json: { web_url: 'https://example.org/leave', mail_to: null, one_click: true },
    },
    {
      url: /\/api\/v1\/workbench\/mail\/unsubscribe$/,
      method: 'POST',
      handler: async route => {
        posts.push(route.request().postDataJSON());
        await route.fulfill({ status: 204, body: '' });
      },
    },
  ]);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page.locator('a[data-mail-row]').first().click();
  await page.getByRole('button', { name: 'Unsubscribe' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Unsubscribe' }).click();

  await expect(page.getByText('Unsubscribe request sent')).toBeVisible();
  expect(posts).toHaveLength(1);
  expect(Object.keys(posts[0] as object)).toEqual(['message_id']);
});

test('when nobody knows whether it left, the words stay and Sent is named', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await authenticate({ timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi, { send: 'unknown' });

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page.getByRole('button', { name: 'New email' }).first().click();
  const dialog = page.getByRole('dialog', { name: 'New email' });
  await dialog.getByRole('combobox', { name: 'To' }).fill('ana@example.org');
  await dialog.getByRole('textbox', { name: 'Message' }).fill('See you there.');
  await dialog.getByRole('button', { name: 'Send' }).click();

  await expect(dialog.getByRole('alert')).toContainText('Look in Sent');
  await expect(dialog.getByRole('textbox', { name: 'Message' })).toHaveValue('See you there.');
  // The same words are not sent again while nobody knows whether they left: the
  // button says so (aria-disabled), and a click on it sends nothing.
  const send = dialog.getByRole('button', { name: 'Send' });
  await expect(send).toHaveAttribute('aria-disabled', 'true');
  await send.click({ force: true });
  expect(played.sends).toBe(1);
  await expectNoOverflow(page, 'composer at 390px');
});

test('a conversation is walked from above the message, the focus staying on its link', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1600, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi, { conversation: { items: [ROWS[3], ROWS[0]], truncated: false } });

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page.locator('a[data-mail-row]').first().click();

  await page.getByRole('button', { name: '2 messages in this conversation' }).click();
  const walked = page.getByRole('list', { name: 'Messages of this conversation' });
  await expect(walked.getByRole('link', { name: /Camille Martin/ })).toHaveAttribute(
    'aria-current',
    'true'
  );
  const scan = await new AxeBuilder({ page }).include('main').analyze();
  expect(scan.violations).toEqual([]);

  const older = walked.getByRole('link', { name: /Theo Lambert/ });
  await older.focus();
  await page.keyboard.press('Enter');

  await expect(page).toHaveURL(/id=m4/);
  await expect(older).toHaveAttribute('aria-current', 'true');
  await expect(older).toBeFocused();
});

test('a phone keeps a long conversation inside its width', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi, { conversation: { items: ROWS, truncated: true } });

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page.locator('a[data-mail-row]').first().click();
  await page.getByRole('button', { name: 'The latest 4 messages of this conversation' }).click();

  await expect(page.getByRole('list', { name: 'Messages of this conversation' })).toBeVisible();
  await expectNoOverflow(page, 'conversation at 390px');
});

test('a list by conversation draws one line, acts on all of it and is remembered', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1600, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi, {
    rows: [ROWS[0], ROWS[1], { ...ROWS[3], thread_id: 'm1' }],
  });

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await expect(page.locator('a[data-mail-row]')).toHaveCount(3);

  await page.getByRole('button', { name: 'Group by conversation' }).click();

  await expect(page.locator('a[data-mail-row]')).toHaveCount(2);
  await expect(page.getByRole('img', { name: 'Several messages of a conversation' })).toBeVisible();
  const scan = await new AxeBuilder({ page }).include('main').analyze();
  expect(scan.violations).toEqual([]);

  await page.reload();
  await waitForHydration(page, 'a[data-mail-row]');
  await expect(page.locator('a[data-mail-row]')).toHaveCount(2);

  await page.getByRole('checkbox', { name: /Committee agenda/ }).click();
  await page
    .getByRole('region', { name: 'Selected messages' })
    .getByRole('button', { name: 'Delete' })
    .click();

  await expect.poll(() => played.moves.at(-1)?.message_ids).toEqual(['m1', 'm4']);
});

test('a line dragged to a folder carries every message loaded under it', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  const played = await playTheApi(mockApi, {
    rows: [ROWS[0], ROWS[1], { ...ROWS[3], thread_id: 'm1' }],
  });

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page.getByRole('button', { name: 'Group by conversation' }).click();
  await expect(page.locator('a[data-mail-row]')).toHaveCount(2);
  const row = page.locator('a[data-mail-row]').filter({ hasText: 'Committee agenda' });
  const folder = page.locator('a[data-folder="Label_8"]');
  const from = (await row.boundingBox())!;
  const to = (await folder.boundingBox())!;

  await page.mouse.move(from.x + 40, from.y + 10);
  await page.mouse.down();
  await page.mouse.move(from.x + 20, from.y + 10, { steps: 4 });
  await page.mouse.move(to.x + 30, to.y + 10, { steps: 8 });
  await expect(page.getByText('2 messages', { exact: true })).toBeVisible();
  await page.mouse.up();

  await expect.poll(() => played.moves.at(-1)?.message_ids).toEqual(['m1', 'm4']);
});

test('Escape gives the focus back to the line, whichever of its messages was open', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1600, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi, {
    rows: [ROWS[0], { ...ROWS[3], thread_id: 'm1' }],
    conversation: { items: [ROWS[3], ROWS[0]], truncated: false },
  });

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page.getByRole('button', { name: 'Group by conversation' }).click();
  await expect(page.locator('a[data-mail-row]')).toHaveCount(1);
  const line = page.locator('a[data-mail-row]');
  await line.click();
  await page.getByRole('button', { name: '2 messages in this conversation' }).click();
  await page
    .getByRole('list', { name: 'Messages of this conversation' })
    .getByRole('link', { name: /Theo Lambert/ })
    .click();
  await expect(page).toHaveURL(/id=m4/);

  await page.keyboard.press('Escape');

  await expect(page).not.toHaveURL(/id=/);
  await expect(line).toBeFocused();
});

/** Owner request (2026-11-05): the list's toggles say their state to the eye, not to a reader alone. */
test('the toggles of the list show whether they are on', async ({
  page,
  authenticate,
  mockApi,
}) => {
  // Where the list stands alone: from `xl` it stands beside the open message, where rows are
  // drawn in full and the density is not offered.
  await page.setViewportSize({ width: 1200, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);
  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');

  for (const name of ['Group by conversation', 'Compact list']) {
    const toggle = page.getByRole('button', { name });
    const painted = () => toggle.evaluate(node => getComputedStyle(node).backgroundColor);
    await page.mouse.move(0, 0);
    const off = await painted();

    await toggle.click();
    await expect(toggle).toHaveAttribute('aria-pressed', 'true');
    await page.mouse.move(0, 0);

    await expect.poll(painted).not.toBe(off);
  }
});

test('a phone offers the grouping without losing its width', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi, { rows: [ROWS[0], { ...ROWS[3], thread_id: 'm1' }] });

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page.getByRole('button', { name: 'Group by conversation' }).click();

  await expect(page.locator('a[data-mail-row]')).toHaveCount(1);
  await expectNoOverflow(page, 'list by conversation at 390px');
});

test('the keyboard walks the list, opens a message and gets its row back on Escape', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page.getByRole('link', { name: /Committee agenda for Thursday/ }).focus();
  await page.keyboard.press('ArrowDown');
  await expect(page.getByRole('link', { name: /Your October statement/ })).toBeFocused();
  await page.keyboard.press('ArrowUp');
  await page.keyboard.press('Enter');

  await expect(page).toHaveURL(/\/en\/dashboard\/tools\/mail\?id=m1$/);
  const reader = page.getByRole('article', { name: 'Committee agenda for Thursday' });
  await reader.getByRole('button', { name: 'Ask LIA' }).focus();
  await page.keyboard.press('Escape');

  await expect(page).toHaveURL(/\/en\/dashboard\/tools\/mail$/);
  await expect(page.getByRole('link', { name: /Committee agenda for Thursday/ })).toBeFocused();
});

/* PHONE LINES: the owner's remarks of 2026-11-06. */
const LONG_LABEL = 'Clients and suppliers of the second half of the year, by region';

for (const width of [390, 360]) {
  test(`a phone reads the mail's header and its folders line by line at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 844 });
    await authenticate({ timezone: 'Europe/Paris' });
    await playTheApi(mockApi);
    await mockApi([
      {
        url: /\/api\/v1\/workbench\/mail\/folders$/,
        json: {
          folders: [
            ...FOLDERS.folders,
            { id: 'Label_9', kind: 'user', role: null, name: LONG_LABEL },
          ],
        },
      },
    ]);

    await page.goto('/en/dashboard/tools/mail');
    await waitForHydration(page, 'a[data-mail-row]');
    const tool = page.getByRole('region', { name: 'Mail' });
    const search = page.getByRole('button', { name: 'Search across your tools' });
    const refresh = page.getByRole('button', { name: 'Refresh' });
    const grouping = page.getByRole('button', { name: 'Group by conversation' });
    const select = page.getByRole('button', { name: 'Select', exact: true });
    const write = page.getByRole('button', { name: 'New email' }).first();
    await expect(write).toHaveText('New email');
    await expectOnOneLine(search, refresh, grouping, select, write);
    await expectSameStart(search, tool);
    await expectSameEnd(write, tool);
    for (const square of [search, refresh, grouping, select]) {
      await expect(square).toHaveCSS('width', '40px');
      await expect(square).toHaveCSS('height', '40px');
      await expect(square).toHaveCSS('border-top-width', '2px');
    }
    // On, the toggle says so to the eye: its ground is no longer the field's.
    const off = await select.evaluate(element => getComputedStyle(element).backgroundColor);
    await select.click();
    await expect(select).toHaveAttribute('aria-pressed', 'true');
    // Away from it: a pointer resting there would answer for the toggle.
    await page.mouse.move(0, 0);
    await expect
      .poll(() => select.evaluate(e => getComputedStyle(e).backgroundColor))
      .not.toBe(off);

    const list = page.getByRole('combobox', { name: 'Folder' });
    // An open list hides the page from the tree: its trigger is measured before.
    const trigger = await list.boundingBox();
    await list.click();
    const options = page.getByRole('listbox');
    await expect(options).toBeVisible();
    const opened = await options.boundingBox();
    expect(
      Math.abs((opened?.width ?? 0) - (trigger?.width ?? 0)),
      'as wide as the pane'
    ).toBeLessThanOrEqual(1);
    const long = options.getByRole('option', { name: LONG_LABEL });
    await long.scrollIntoViewIfNeeded();
    await expect(long.getByText(LONG_LABEL).first()).toBeVisible();
    expect(
      await long.evaluate(option => option.scrollWidth <= option.clientWidth),
      'a long label breaks on its lines and reads whole'
    ).toBe(true);
    await options.getByRole('option', { name: /^Sent/ }).click();
    await expect(page).toHaveURL(/folder=/);
    await expectNoOverflow(page, `the folders at ${width}px`);
  });

  test(`a phone reads a message line by line at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width, height: 844 });
    await prepareTheme(page, 'dark');
    await authenticate({ timezone: 'Europe/Paris' });
    await playTheApi(mockApi, {
      html: '<p>Readable original</p><img alt="far" src="https://images.example.org/p.png">',
    });

    await page.goto('/en/dashboard/tools/mail?id=m1');
    const reader = page.getByRole('article', { name: 'Committee agenda for Thursday' });
    await expect(page.frameLocator('iframe[sandbox]').getByText('Readable original')).toBeVisible();
    const answers = reader.getByRole('group', { name: 'Answer the message' }).first();
    const text = reader.getByRole('button', { name: 'Show the text' });
    const images = reader.getByRole('button', { name: 'Show the images' });
    const original = reader.getByRole('button', { name: 'Show original' });
    await expectOnOneLine(
      answers.getByRole('button', { name: 'Reply', exact: true }),
      answers.getByRole('button', { name: 'Reply all' }),
      answers.getByRole('button', { name: 'Forward' })
    );
    await expectOnOneLine(text, images, original);
    const frame = page.locator('iframe[sandbox]');
    await expectSameStart(text, frame);
    await expectSameCentre(images, frame);
    await expectSameEnd(original, frame);
    await expectUnder(answers, text);
    // Where the page ends, the same three glyphs as above the message, side by side in one
    // frame as tall (owner, 2026-12-05; one answer per line since 2026-11-06).
    const ending = reader.getByRole('group', { name: 'Answer the message' }).last();
    await expectOnOneLine(
      ending.getByRole('button', { name: 'Reply', exact: true }),
      ending.getByRole('button', { name: 'Reply all' }),
      ending.getByRole('button', { name: 'Forward' })
    );
    const [top, foot] = [await boxOf(answers), await boxOf(ending)];
    expect(Math.abs(top.height - foot.height), 'the two bars as tall').toBeLessThanOrEqual(1);
    expect(Math.abs(top.width - foot.width), 'the two bars as wide').toBeLessThanOrEqual(1);
    await expect(reader.getByRole('navigation', { name: 'Answer the message' })).toBeHidden();
    await expectInside(reader, reader.getByRole('button', { name: 'More actions' }));
    await expectNoOverflow(page, `the message at ${width}px`);
  });
}

test('the phone’s list of folders answers the keyboard and gives the focus back', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  const list = page.getByRole('combobox', { name: 'Folder' });
  await list.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('option', { name: /^Inbox/ })).toBeFocused();
  await page.keyboard.press('ArrowDown');
  await expect(page.getByRole('option', { name: 'Starred' })).toBeFocused();
  await page.keyboard.press('Enter');

  await expect(page).toHaveURL(/folder=system%3Astarred/);
  await expect(list).toBeFocused();
  await expect(list).toHaveText(/Starred/);
});

test('on a computer the views of a message stand together in the middle', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await prepareTheme(page, 'dark');
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi, {
    html: '<p>Readable original</p><img alt="far" src="https://images.example.org/p.png">',
  });

  await page.goto('/en/dashboard/tools/mail?id=m1');
  const reader = page.getByRole('article', { name: 'Committee agenda for Thursday' });
  await expect(page.frameLocator('iframe[sandbox]').getByText('Readable original')).toBeVisible();
  const text = reader.getByRole('button', { name: 'Show the text' });
  const images = reader.getByRole('button', { name: 'Show the images' });
  const original = reader.getByRole('button', { name: 'Show original' });

  await expectOnOneLine(text, images, original);
  await expectLinesCentredIn(page.locator('iframe[sandbox]'), text, images, original);
});

test('from `lg` a message keeps its answers in one place', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ timezone: 'Europe/Paris' });
  await playTheApi(mockApi);

  await page.goto('/en/dashboard/tools/mail?id=m1');
  const reader = page.getByRole('article', { name: 'Committee agenda for Thursday' });
  await expect(reader.getByRole('navigation', { name: 'Answer the message' })).toBeVisible();
  await expect(reader.getByRole('group', { name: 'Answer the message' })).toBeHidden();
});

for (const { complete, signatureReady } of [
  { complete: false, signatureReady: true },
  { complete: false, signatureReady: false },
  { complete: true, signatureReady: true },
]) {
  test(`Theatre opens the native composer with reviewed words (full report: ${complete}, signature ready: ${signatureReady})`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await authenticate({ language: 'fr' });
    const played = await playTheApi(mockApi, { undoSeconds: complete ? 1 : 0 });
    const current = reviewAttempt({ notes: 'Valider la suite avant jeudi.' });
    if (complete) {
      current.modality = 'live';
      current.preparation = {
        ...current.preparation,
        scenario: 'custom',
        situation: 'Un changement de priorité en fin de semaine.',
        documents: [{ name: 'contexte.txt', text: 'Texte privé du document de contexte.' }],
      };
      current.research = [
        {
          execution_id: 'source-run',
          purpose: 'research_before',
          created_at: current.created_at,
          input_digest: 'test-context',
          draft: null,
          evidence_count: 0,
          status: 'used',
          query: 'organisation des priorités',
          provider: 'searxng',
          sources: [
            {
              title: 'Ressource de préparation',
              url: 'https://example.test/priorites',
              excerpt: 'Préciser la contrainte et proposer une date de rechange.',
            },
          ],
        },
      ];
      current.evidence[1] = {
        ...current.evidence[1],
        text: `${current.evidence[1].text} <exemple> & suite\n${'Détail de la simulation à reprendre. '.repeat(85).trim()}`,
        provenance: 'transcribed',
        live: {
          session_id: 'simulation',
          generation: 1,
          segment_id: 'actor-1',
          sequence: 2,
          status: 'interrupted',
          finality: 'connection_end',
          playback: 'not_played',
        },
      };
      current.evidence.push(
        ...Array.from({ length: 4 }, (_, index) => ({
          ...current.evidence[0],
          id: `long-turn-${index}`,
          sequence: 4 + index,
          text: `Réplique ${index + 4}\n${'Autre détail de l’exercice. '.repeat(115).trim()}`,
        }))
      );
    }
    const identity = '415c4216-f3c7-4fa9-b09c-c2b25bc1a398';
    let body = '';
    let html: string | undefined;
    const sentDrafts: MailDraftSendBody[] = [];
    let releaseSignature = () => {};
    const signatureRead = new Promise<void>(resolve => {
      releaseSignature = resolve;
    });
    const routes: MockRoute[] = [
      { url: /\/api\/v1\/training\/theatre(?:\?.*)?$/, json: theatreWorkspace(current) },
      { url: `**/api/v1/training/attempts/${current.id}`, json: current },
      { url: `**/api/v1/training/attempts/${current.id}/saved-outcome`, json: null },
      {
        url: '**/api/v1/training/mail-handoffs',
        method: 'POST',
        handler: async route => {
          const request: { command_id: string; body: string; html?: string } = route
            .request()
            .postDataJSON();
          body = request.body;
          html = request.html;
          await route.fulfill({
            json: {
              command_id: request.command_id,
              revision: 1,
              resource_id: identity,
              replayed: false,
              execution_id: null,
              checkpoint_id: null,
            },
          });
        },
      },
      {
        url: `**/api/v1/training/mail-handoffs/${identity}`,
        method: 'GET',
        handler: route =>
          route.fulfill({
            json: {
              id: identity,
              state: 'ready',
              body,
              html,
              draft_id: null,
              server_now: suiteIso(),
              expires_at: suiteIso(600_000),
              poll_seconds: 30,
            },
          }),
      },
    ];
    if (!signatureReady)
      routes.push({
        url: '**/api/v1/workbench/mail/signature',
        handler: async route => {
          await signatureRead;
          await route.fulfill({
            json: { text: 'Ordinary signature', block: 'Ordinary signature' },
          });
        },
      });
    if (complete)
      routes.push({
        url: '**/api/v1/workbench/mail/drafts/send',
        method: 'POST',
        handler: async route => {
          sentDrafts.push(route.request().postDataJSON());
          await route.fulfill({ json: { id: 'sent-report', thread_id: null } });
        },
      });
    await mockApi(routes);
    await page.goto('/fr/dashboard/theatre');
    await page
      .getByRole('button', {
        name: complete ? fr.theatre.mail.complete : fr.theatre.mail.open,
        exact: true,
      })
      .click();
    const preview = page.getByRole('dialog');
    const text = preview.getByRole('textbox', { name: fr.theatre.mail.preview, exact: true });
    if (complete) {
      await expect(text.locator('h1')).toHaveText(fr.theatre.mail.report_title);
      await expect(
        text.locator('h2').filter({ hasText: fr.theatre.mail.simulated_exchange })
      ).toHaveCount(1);
      expect(await text.locator('strong').allTextContents()).toEqual(
        expect.arrayContaining([fr.theatre.speakers.person, fr.theatre.speakers.actor])
      );
      const loaded = await text.innerText();
      expect(loaded.length).toBeGreaterThan(16_000);
      expect(loaded).toContain(current.preparation.title);
      expect(loaded).toContain(`${fr.theatre.speakers.person}\n${current.evidence[0].text}`);
      expect(loaded).toContain(fr.theatre.live.extent.interrupted);
      expect(loaded).toContain(current.evidence[1].text);
      expect(loaded).toContain(current.evidence.at(-1)?.text);
      expect(loaded).toContain(REVIEW_OVERALL);
      expect(loaded).toContain(EARLIER_GOAL);
      expect(loaded).toContain(current.notes);
      expect(loaded).toContain(current.preparation.situation);
      expect(loaded).toContain(current.research[0].sources[0].url);
      expect(loaded).not.toContain(current.preparation.documents[0].text);
      await expect(text.locator('exemple')).toHaveCount(0);
      await page.screenshot({ path: testInfo.outputPath('report-desktop.png') });
      await page.setViewportSize({ width: 390, height: 844 });
      await expect(preview).toBeVisible();
      const box = await preview.boundingBox();
      expect(box?.width).toBeLessThanOrEqual(390);
      await page.screenshot({ path: testInfo.outputPath('report-mobile.png') });
    }
    const added = 'Texte relu pour mon échange.';
    if (complete) {
      await text.press('Control+End');
      await text.press('Enter');
      await page.keyboard.insertText(added);
      await text.press('Enter');
      await page.keyboard.insertText('Un second paragraphe.');
    } else await text.fill(`${added}\n\nUn second paragraphe.`);
    const edited = complete ? (await text.innerText()).trim() : await text.inputValue();
    await preview.getByRole('button', { name: 'Ouvrir la composition', exact: true }).click();
    await expect(page).toHaveURL(new RegExp(`/tools/mail\\?training_handoff=${identity}$`));
    try {
      const message = page.getByRole('textbox', {
        name: fr.workbench.mail.compose.body,
        exact: true,
      });
      if (complete) {
        await expect(message.locator('h1')).toHaveText(fr.theatre.mail.report_title);
        await expect(message).toContainText(added);
        await expect(message).toContainText('Un second paragraphe.');
      } else await expect(message).toHaveValue(edited, { timeout: 5000 });
    } finally {
      releaseSignature();
    }
    expect(played.sends).toBe(0);
    expect(played.drafts).toHaveLength(0);
    expect(body).toBe(edited);
    if (complete) {
      expect(html).toContain(`<h2>${fr.theatre.mail.simulated_exchange}</h2>`);
      expect(html).toContain('&lt;exemple&gt; &amp; suite');
      expect(html).toContain(`<p>${added}</p>`);
      const send = page.getByRole('button', { name: fr.workbench.mail.compose.send, exact: true });
      await expect(send).toBeEnabled();
      await send.click();
      await expect(page.getByText(fr.workbench.mail.compose.no_recipient)).toBeVisible();
      expect(played.drafts).toHaveLength(0);
      await page
        .getByRole('combobox', { name: fr.workbench.mail.compose.to, exact: true })
        .fill('reader@example.org');
      await send.click();
      await expect.poll(() => sentDrafts.length).toBe(1);
      await expect(page.getByText(fr.workbench.mail.sent, { exact: true })).toBeVisible();
      await expect(
        page.getByRole('textbox', { name: fr.workbench.mail.compose.body, exact: true })
      ).toHaveCount(0);
      expect(played.drafts).toHaveLength(1);
      expect(played.drafts[0]).toMatchObject({
        training_handoff_id: identity,
        idempotency_key: identity,
        to: ['reader@example.org'],
        body: edited,
        html,
      });
      expect(sentDrafts).toHaveLength(1);
      expect(sentDrafts[0]).toMatchObject({ draft_id: 'd1', expected_revision: 'r1' });
      expect(sentDrafts[0].idempotency_key).not.toBe(identity);
      expect(played.sends).toBe(0);
    }
  });
}

test('a formatted Theatre draft reopens with headings and sends the edited rich body', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'en' });
  const played = await playTheApi(mockApi);
  const subject = 'Rehearsal report';
  const revision = 'stored-revision';
  const draft = {
    id: 'd1',
    revision,
    sender: null,
    to: [{ address: 'reader@example.org', name: '' }],
    cc: [],
    bcc: [],
    subject,
    body: 'Report\nSimulated conversation\nYou\nLet’s begin.',
    html: '<h1>Report</h1><h2>Simulated conversation</h2><p><strong>You</strong><br>Let’s begin.</p>',
    snippet: '',
    attachments: [],
    updated_at: null,
  };
  const sentDrafts: MailDraftSendBody[] = [];
  await mockApi([
    {
      url: /\/api\/v1\/workbench\/mail\/drafts(?:\?.*)?$/,
      method: 'GET',
      json: { items: [draft], next_page_token: null },
    },
    { url: '**/api/v1/workbench/mail/draft?id=d1', method: 'GET', json: draft },
    {
      url: '**/api/v1/workbench/mail/drafts/send',
      method: 'POST',
      handler: async route => {
        sentDrafts.push(route.request().postDataJSON());
        await route.fulfill({ json: { id: 'sent-report', thread_id: null } });
      },
    },
  ]);
  await page.goto('/en/dashboard/tools/mail');
  await waitForHydration(page, 'a[data-mail-row]');
  await page
    .getByRole('navigation', { name: 'Folders' })
    .getByText('Drafts', { exact: true })
    .click();
  await page.getByRole('button', { name: new RegExp(subject) }).click();
  const body = page.getByRole('textbox', { name: 'Message', exact: true });
  await expect(body.locator('h2')).toHaveText('Simulated conversation');
  await body.press('Control+End');
  await page.keyboard.insertText(' A final note.');
  await page.getByRole('button', { name: 'Send', exact: true }).click();
  await expect.poll(() => sentDrafts.length).toBe(1);
  expect(played.drafts).toHaveLength(1);
  expect(played.drafts[0]).toMatchObject({
    draft_id: 'd1',
    expected_revision: revision,
    html: draft.html.replace('Let’s begin.', 'Let’s begin. A final note.'),
  });
  expect(sentDrafts[0]).toMatchObject({ draft_id: 'd1', expected_revision: 'r1' });
});
