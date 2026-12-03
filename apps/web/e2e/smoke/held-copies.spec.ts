/**
 * What the person already holds, copied where they need it (owner requests 2026-12-03).
 *
 * Hermetic, in a real engine:
 *  - the chat's « + » attaches a file of the drive (Tools › Files): the entry follows the
 *    knowledge spaces', the drive opens at its top, a folder opens IN the list and the way back
 *    takes the focus, a file the chat does not read is listed with its reason and never ticked,
 *    the pick is copied (`/workbench/files/to-chat`) and leaves with the message — at 1280, 390
 *    and 320 px, in light, dark and OLED;
 *  - Rédaction's « Importer un fichier » offers this device, a knowledge space and the drive; a
 *    document Rédaction does not open is listed with its reason; a pick opens the draft its copy
 *    became;
 *  - a space's Markdown document and an open Markdown file of the Tools carry « Ouvrir dans
 *    Rédaction », before their download; a press opens the draft.
 */
import type { Page } from '@playwright/test';

import {
  test,
  expect,
  idleNotificationStream,
  waitForHydration,
  type MockRoute,
} from '../fixtures';
import { appConfig } from '../fixtures/dashboard-shell';
import { keepShot } from '../fixtures/evidence';
import { writingEmptyAssists } from '../fixtures/writing';
import { expectNoOverflow, prepareTheme } from './overflow-report';

const NL = String.fromCharCode(10);
const DRAFT_ID = 'f78e36b2-f4a7-4d46-aa35-17e4be1af446';
const COPY_ID = '00000000-0000-4000-8000-0000000000e1';
const SPACE_ID = '00000000-0000-4000-8000-0000000000a1';
const NOTES_DOC = '00000000-0000-4000-8000-0000000000d1';
const LEASE_DOC = '00000000-0000-4000-8000-0000000000d2';
const CONVERSATION_ID = '00000000-0000-4000-8000-00000000c0a1';

const CONFIG = {
  ...appConfig,
  features: {
    ...appConfig.features,
    workbench_enabled: true,
    writing_enabled: true,
    writing_docx_enabled: true,
  },
  capabilities: {
    workbench: { enabled: true, family: 'work' },
    writing: { enabled: true, family: 'work' },
  },
  attachments: {
    image_types: ['image/png', 'image/jpeg'],
    document_extensions: ['.pdf', '.md', '.txt', '.docx'],
  },
};

const RAIL = {
  tools: ['mail', 'calendar', 'tasks', 'contacts', 'files', 'lights'].map(tool =>
    tool === 'files'
      ? { tool, state: 'ready', provider: 'google_drive', features: ['export'], bounds: {} }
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

function driveItem(id: string, name: string, extra: Record<string, unknown> = {}) {
  return {
    id,
    name,
    kind: 'file',
    mime_type: 'application/pdf',
    modified_at: '2026-12-01T09:15:00Z',
    size: 20480,
    web_url: `https://drive.google.com/file/d/${id}/view`,
    target_id: null,
    target_kind: null,
    formats: [],
    downloadable: true,
    starred: false,
    previewable: true,
    editable: false,
    ...extra,
  };
}

const FOLDER = driveItem('d1', 'Projets', {
  kind: 'folder',
  mime_type: 'application/vnd.google-apps.folder',
  size: null,
  downloadable: false,
});
const TOP = [
  FOLDER,
  driveItem('f1', 'notes.md', { mime_type: 'text/markdown', size: 812 }),
  driveItem('a1', 'chanson.mp3', { mime_type: 'audio/mpeg', size: 4_200_000 }),
];
const IN_FOLDER = [driveItem('f2', 'budget.pdf')];

/** The Tools' listing of the drive, folder and search included. */
function driveListing(reads: string[]): MockRoute {
  return {
    url: '**/api/v1/workbench/files*',
    method: 'GET',
    handler: async route => {
      const params = new URL(route.request().url()).searchParams;
      reads.push(params.toString());
      const items = params.get('folder_id') === 'd1' ? IN_FOLDER : TOP;
      await route.fulfill({ json: { items, next_page_token: null } });
    },
  };
}

const SPACE = {
  id: SPACE_ID,
  name: 'Contrats',
  description: null,
  is_active: true,
  is_favorite: false,
  kind: null,
  document_count: 2,
  ready_document_count: 2,
  total_size: 30720,
  created_at: '2026-11-01T09:00:00Z',
  updated_at: '2026-12-01T09:00:00Z',
};

const ATTACHABLE = [
  {
    id: NOTES_DOC,
    space_id: SPACE_ID,
    space_name: 'Contrats',
    space_is_active: true,
    original_filename: 'notes de réunion.md',
    content_type: 'text/markdown',
    file_size: 1024,
    created_at: '2026-11-20T09:00:00Z',
    original_available: true,
  },
  {
    id: LEASE_DOC,
    space_id: SPACE_ID,
    space_name: 'Contrats',
    space_is_active: true,
    original_filename: 'bail 2026.pdf',
    content_type: 'application/pdf',
    file_size: 20480,
    created_at: '2026-11-10T09:00:00Z',
    original_available: true,
  },
];

/** What Rédaction answers a copy, and serves of the draft it became. */
const DRAFT = {
  document: {
    id: DRAFT_ID,
    title: 'notes de réunion',
    format: 'md',
    revision: 1,
    created_at: '2026-12-03T09:00:00Z',
    updated_at: '2026-12-03T09:00:00Z',
    archived: false,
    has_original: true,
  },
  text: '# Notes de réunion',
};

/** The draft's page, once a copy opened it. */
function draftRoutes(): MockRoute[] {
  const url = `**/api/v1/writing/${DRAFT_ID}`;
  return [
    ...writingEmptyAssists(url),
    { url: `${url}/exports`, method: 'GET', json: [] },
    { url: new RegExp(`/api/v1/writing/${DRAFT_ID}(?:\\?[^#]*)?$`), method: 'GET', json: DRAFT },
  ];
}

/** A copy Rédaction is asked for, at one of its doors. */
function writingDoor(path: string, asked: unknown[]): MockRoute {
  return {
    url: `**/api/v1/writing/${path}`,
    method: 'POST',
    handler: async route => {
      asked.push(route.request().postDataJSON());
      await route.fulfill({ json: DRAFT });
    },
  };
}

function chatRoutes(copies: unknown[], bodies: Record<string, unknown>[], reads: string[]) {
  return [
    { url: '**/api/v1/config', json: CONFIG },
    { url: '**/api/v1/workbench', json: RAIL },
    driveListing(reads),
    {
      url: '**/api/v1/conversations/me',
      json: {
        id: CONVERSATION_ID,
        user_id: '00000000-0000-4000-8000-000000000001',
        title: 'E2E drive attachment',
        message_count: 0,
        total_tokens: 0,
        created_at: '2026-12-03T09:00:00Z',
        updated_at: '2026-12-03T09:00:00Z',
      },
    },
    {
      url: '**/api/v1/conversations/me/messages*',
      json: {
        messages: [],
        conversation_id: CONVERSATION_ID,
        total_count: 0,
        has_more: false,
        next_cursor: null,
      },
    },
    { url: '**/api/v1/conversations/me/totals', json: {} },
    { url: '**/api/v1/agents/health', json: { status: 'healthy', graph_compiled: true } },
    { url: '**/api/v1/agents/runs/active', json: { active: false } },
    { url: '**/api/v1/agents/hitl/pending', json: null },
    { url: '**/api/v1/usage/**', json: {} },
    { url: '**/api/v1/rag-spaces', json: { spaces: [SPACE], total: 1 } },
    {
      url: '**/api/v1/workbench/files/to-chat',
      method: 'POST',
      handler: async route => {
        copies.push(route.request().postDataJSON());
        await route.fulfill({
          status: 201,
          json: {
            id: COPY_ID,
            original_filename: 'budget.pdf',
            mime_type: 'application/pdf',
            file_size: 20480,
            content_type: 'document',
            created_at: '2026-12-03T09:00:00Z',
          },
        });
      },
    },
    {
      url: '**/api/v1/agents/chat/stream',
      method: 'POST',
      handler: async route => {
        bodies.push((route.request().postDataJSON() ?? {}) as Record<string, unknown>);
        await route.fulfill({
          status: 200,
          contentType: 'text/event-stream',
          body:
            'data: {"type":"token","content":"Le budget tient en trois lignes."}' +
            NL +
            NL +
            'data: {"type":"done","content":"","metadata":null}' +
            NL +
            NL,
        });
      },
    },
  ] satisfies MockRoute[];
}

/** A row's action, inline from `sm` up, in its « ⋮ » menu below (ADR-208). */
async function rowAction(page: Page, row: string, name: string, width: number) {
  const item = page.getByRole('listitem', { name: row });
  if (width >= 640) return item.getByRole('button', { name });
  await item.getByRole('button', { name: new RegExp(`Actions.*${row}`) }).click();
  return page.getByRole('menuitem', { name });
}

for (const sample of [
  { width: 1280, theme: 'light' },
  { width: 390, theme: 'dark' },
  { width: 320, theme: 'oled' },
] as const) {
  test(`chat « + »: a file of the drive leaves with the message (${sample.width}px, ${sample.theme})`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: sample.width, height: 900 });
    await prepareTheme(page, sample.theme);
    await authenticate({ language: 'fr' });
    const copies: unknown[] = [];
    const bodies: Record<string, unknown>[] = [];
    const reads: string[] = [];
    await mockApi(chatRoutes(copies, bodies, reads));
    await page.goto('/fr/dashboard/chat');
    await waitForHydration(page);

    const plus = page.getByRole('button', { name: 'Joindre un fichier' });
    await expect(plus).toBeEnabled();
    await plus.focus();
    await page.keyboard.press('Enter');
    const menu = page.getByRole('menu');
    await expect(menu).toBeVisible();
    // Right after the knowledge spaces' entry.
    const entries = await menu.getByRole('menuitem').allTextContents();
    const spaces = entries.findIndex(entry => entry.includes('espace de connaissances'));
    expect(entries[spaces + 1]).toContain('Fichier de ton stockage (Fichiers)');
    await keepShot(page, `chat-plus-menu-${sample.width}-${sample.theme}.png`);
    await menu.getByRole('menuitem', { name: /Fichier de ton stockage/ }).click();

    const dialog = page.getByRole('dialog', { name: 'Joindre un fichier de ton stockage' });
    await expect(dialog).toBeVisible();
    await expect(dialog.getByText('notes.md', { exact: true })).toBeVisible();
    // What the chat does not read is said, never ticked.
    const song = dialog.locator('li', { hasText: 'chanson.mp3' });
    await expect(song.getByRole('checkbox')).toBeDisabled();
    await expect(song).toContainText('Le chat ne lit pas ce type de fichier.');
    await keepShot(page, `chat-drive-picker-${sample.width}-${sample.theme}.png`);
    await expectNoOverflow(page, `the drive picker at ${sample.width}px`);

    // A folder opens in the list; the way back names the top and takes the focus.
    await dialog.getByRole('button', { name: /Projets/ }).click();
    const back = dialog.getByRole('button', { name: 'Revenir à Mon Drive' });
    await expect(back).toBeFocused();
    expect(reads).toContain('folder_id=d1');
    const budget = dialog.locator('li', { hasText: 'budget.pdf' });
    await budget.getByRole('checkbox').check();
    await keepShot(page, `chat-drive-folder-${sample.width}-${sample.theme}.png`);
    await dialog.getByRole('button', { name: /^Joindre 1 fichier$/ }).click();
    await expect(dialog).toBeHidden();

    expect(copies).toEqual([{ file_id: 'f2' }]);
    await expect(page.getByText('budget.pdf')).toBeVisible();
    await page.locator('textarea').fill('Résume ce budget.');
    await page.keyboard.press('Enter');
    await expect.poll(() => bodies.length).toBe(1);
    expect(bodies[0].attachment_ids).toEqual([COPY_ID]);
  });
}

for (const sample of [
  { width: 1280, theme: 'light' },
  { width: 390, theme: 'dark' },
] as const) {
  test(`Rédaction imports a copy of a space's document (${sample.width}px, ${sample.theme})`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: sample.width, height: 900 });
    await prepareTheme(page, sample.theme);
    await authenticate({ language: 'fr' });
    const asked: unknown[] = [];
    await mockApi([
      { url: '**/api/v1/config', json: CONFIG },
      { url: '**/api/v1/workbench', json: RAIL },
      { url: /\/api\/v1\/writing\?/, json: { documents: [], total: 0, page_size: 25 } },
      { url: '**/api/v1/rag-spaces', json: { spaces: [SPACE], total: 1 } },
      {
        url: '**/api/v1/rag-spaces/documents*',
        json: { items: ATTACHABLE, total: 2, limit: 50, offset: 0, max_limit: 100 },
      },
      writingDoor('from-knowledge-document', asked),
      ...draftRoutes(),
    ]);
    await page.goto('/fr/dashboard/writing');
    await waitForHydration(page, 'main');

    await page.getByRole('button', { name: 'Importer un fichier' }).click();
    const menu = page.getByRole('menu');
    await expect(menu.getByRole('menuitem')).toHaveText([
      'Depuis cet appareil',
      'Depuis un espace de connaissances',
      'Depuis ton stockage (Fichiers)',
    ]);
    await keepShot(page, `writing-import-menu-${sample.width}-${sample.theme}.png`);
    await menu.getByRole('menuitem', { name: 'Depuis un espace de connaissances' }).click();

    const dialog = page.getByRole('dialog', { name: 'Ouvrir un document de tes espaces' });
    await expect(dialog).toBeVisible();
    await dialog.getByRole('button', { name: /Contrats/ }).click();
    const lease = dialog.locator('li', { hasText: 'bail 2026.pdf' });
    await expect(lease.getByRole('checkbox')).toBeDisabled();
    await expect(lease).toContainText('Rédaction n’ouvre pas ce format.');
    await dialog.locator('li', { hasText: 'notes de réunion.md' }).getByRole('checkbox').check();
    await keepShot(page, `writing-import-space-${sample.width}-${sample.theme}.png`);
    await expectNoOverflow(page, `Rédaction's space picker at ${sample.width}px`);
    await dialog.getByRole('button', { name: 'Ouvrir', exact: true }).click();

    await expect(page).toHaveURL(new RegExp(`/fr/dashboard/writing/${DRAFT_ID}$`));
    expect(asked).toEqual([
      {
        space_id: SPACE_ID,
        document_id: NOTES_DOC,
        command_id: expect.stringMatching(/^[a-f0-9-]{36}$/),
      },
    ]);
  });
}

test('Rédaction imports a copy of a file of the drive', async ({ page, authenticate, mockApi }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await authenticate({ language: 'fr' });
  const asked: unknown[] = [];
  await mockApi([
    { url: '**/api/v1/config', json: CONFIG },
    { url: '**/api/v1/workbench', json: RAIL },
    driveListing([]),
    { url: /\/api\/v1\/writing\?/, json: { documents: [], total: 0, page_size: 25 } },
    writingDoor('from-drive', asked),
    ...draftRoutes(),
  ]);
  await page.goto('/fr/dashboard/writing');
  await waitForHydration(page, 'main');

  await page.getByRole('button', { name: 'Importer un fichier' }).click();
  await page.getByRole('menuitem', { name: 'Depuis ton stockage (Fichiers)' }).click();
  const dialog = page.getByRole('dialog', { name: 'Ouvrir un fichier de ton stockage' });
  await expect(dialog).toBeVisible();
  // A sound file is no document: listed, never ticked.
  await expect(
    dialog.locator('li', { hasText: 'chanson.mp3' }).getByRole('checkbox')
  ).toBeDisabled();
  await dialog.locator('li', { hasText: 'notes.md' }).getByRole('checkbox').check();
  await keepShot(page, 'writing-import-drive-1280.png');
  await dialog.getByRole('button', { name: 'Ouvrir', exact: true }).click();

  await expect(page).toHaveURL(new RegExp(`/fr/dashboard/writing/${DRAFT_ID}$`));
  expect(asked).toEqual([{ file_id: 'f1', command_id: expect.stringMatching(/^[a-f0-9-]{36}$/) }]);
});

for (const sample of [
  { width: 1280, theme: 'light' },
  { width: 390, theme: 'oled' },
  { width: 320, theme: 'dark' },
] as const) {
  test(`a space's document opens in Rédaction from its row (${sample.width}px, ${sample.theme})`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: sample.width, height: 900 });
    await prepareTheme(page, sample.theme);
    await authenticate({ language: 'fr' });
    const asked: unknown[] = [];
    const document = (id: string, name: string, type: string) => ({
      id,
      original_filename: name,
      file_size: 1024,
      content_type: type,
      status: 'ready',
      error_message: null,
      error_code: null,
      chunk_count: 3,
      embedding_model: 'text-embedding-3-small',
      embedding_tokens: 120,
      embedding_cost_eur: 0.0001,
      source_type: 'upload',
      drive_file_id: null,
      created_at: '2026-11-20T09:00:00Z',
      original_available: true,
    });
    const detail = {
      ...SPACE,
      documents: [
        document(NOTES_DOC, 'notes de réunion.md', 'text/markdown'),
        document(LEASE_DOC, 'bail 2026.pdf', 'application/pdf'),
      ],
      drive_sources: [],
      mail_sources: [],
      active_drive: null,
    };
    await mockApi([
      idleNotificationStream,
      { url: '**/api/v1/notifications/broadcasts/unread', json: { broadcasts: [] } },
      { url: '**/api/v1/config', json: CONFIG },
      { url: '**/api/v1/rag-spaces', json: { spaces: [detail], total: 1 } },
      { url: '**/api/v1/rag-spaces?*', json: { spaces: [detail], total: 1 } },
      { url: `**/api/v1/rag-spaces/${SPACE_ID}`, json: detail },
      writingDoor('from-knowledge-document', asked),
      ...draftRoutes(),
    ]);
    await page.goto(`/fr/dashboard/spaces/${SPACE_ID}`);
    await waitForHydration(page, 'main');

    const notes = page.getByRole('listitem', { name: 'notes de réunion.md' });
    await expect(notes).toBeVisible();
    if (sample.width >= 640) {
      // Left of the download.
      const open = notes.getByRole('button', { name: 'Ouvrir dans Rédaction' });
      const download = notes.getByRole('link', { name: 'Télécharger' });
      const [openBox, downloadBox] = await Promise.all([
        open.boundingBox(),
        download.boundingBox(),
      ]);
      expect(openBox!.x).toBeLessThan(downloadBox!.x);
      await expect(
        page
          .getByRole('listitem', { name: 'bail 2026.pdf' })
          .getByRole('button', { name: 'Ouvrir dans Rédaction' })
      ).toHaveCount(0);
    }
    await keepShot(page, `space-row-writing-${sample.width}-${sample.theme}.png`);
    await expectNoOverflow(page, `the space's rows at ${sample.width}px`);
    const action = await rowAction(
      page,
      'notes de réunion.md',
      'Ouvrir dans Rédaction',
      sample.width
    );
    if (sample.width < 640)
      await keepShot(page, `space-row-menu-${sample.width}-${sample.theme}.png`);
    await action.click();

    await expect(page).toHaveURL(new RegExp(`/fr/dashboard/writing/${DRAFT_ID}$`));
    expect(asked).toEqual([
      {
        space_id: SPACE_ID,
        document_id: NOTES_DOC,
        command_id: expect.stringMatching(/^[a-f0-9-]{36}$/),
      },
    ]);
  });
}

for (const sample of [
  { width: 1280, theme: 'dark' },
  { width: 390, theme: 'light' },
] as const) {
  test(`an open file of the Tools opens in Rédaction (${sample.width}px, ${sample.theme})`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: sample.width, height: 900 });
    await prepareTheme(page, sample.theme);
    await authenticate({ language: 'fr', timezone: 'Europe/Paris' });
    const asked: unknown[] = [];
    const notes = driveItem('f1', 'notes.md', { mime_type: 'text/markdown', size: 812 });
    await mockApi([
      { url: '**/api/v1/config', json: CONFIG },
      { url: '**/api/v1/workbench', json: RAIL },
      { url: '**/api/v1/workbench/files/quota', json: { used: 3000, total: 10000 } },
      {
        url: '**/api/v1/workbench/files/sharing?*',
        method: 'GET',
        json: { people: [], link: null },
      },
      {
        url: '**/api/v1/workbench/files/file*',
        json: {
          ...notes,
          owners: ['Ana Lima'],
          description: null,
          created_at: '2026-11-01T10:00:00Z',
          ancestors: [],
          in_my_drive: true,
          ancestors_truncated: false,
        },
      },
      {
        url: '**/api/v1/workbench/files/preview?*',
        method: 'GET',
        handler: route =>
          route.fulfill({
            contentType: 'text/markdown',
            headers: { 'X-Preview-Truncated': 'false' },
            body: '# Notes de réunion',
          }),
      },
      driveListing([]),
      writingDoor('from-drive', asked),
      ...draftRoutes(),
    ]);
    await page.goto('/fr/dashboard/tools/files?file=f1');

    const article = page.getByRole('article', { name: 'notes.md' });
    const open = article.getByRole('button', { name: 'Ouvrir dans Rédaction' });
    await expect(open).toBeVisible();
    const download = article.getByRole('link', { name: /Télécharger/ }).first();
    const [openBox, downloadBox] = await Promise.all([open.boundingBox(), download.boundingBox()]);
    // First of the downloads: before it in the reading order, on its row or above it.
    expect(
      openBox!.y <= downloadBox!.y + 1 &&
        (openBox!.x < downloadBox!.x || openBox!.y < downloadBox!.y)
    ).toBe(true);
    await keepShot(page, `files-writing-${sample.width}-${sample.theme}.png`);
    await expectNoOverflow(page, `an open file at ${sample.width}px`);
    await open.click();

    await expect(page).toHaveURL(new RegExp(`/fr/dashboard/writing/${DRAFT_ID}$`));
    expect(asked).toEqual([
      { file_id: 'f1', command_id: expect.stringMatching(/^[a-f0-9-]{36}$/) },
    ]);
  });
}
