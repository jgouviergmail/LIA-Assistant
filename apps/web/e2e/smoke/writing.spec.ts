import AxeBuilder from '@axe-core/playwright';
import { readFileSync } from 'node:fs';

import { test, expect, waitForMockGate } from '../fixtures';
import { writingConfig } from '../fixtures/app-config';
import { writingEmptyAssists } from '../fixtures/writing';
import type { WritingSave, WordBlock, WritingSnapshot } from '../../src/types/writing';

test.use({ timezoneId: 'Europe/Paris' });

test('keeps writing tools reachable while scrolling and retains the mobile assistant draft on desktop', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  const blocks: WordBlock[] = Array.from({ length: 70 }, (_, id) => ({
    id,
    text:
      `Passage ${id}. ` + 'Un document assez long pour travailler sans revenir en haut. '.repeat(4),
    editable: true,
    heading: null,
  }));
  await mockApi([
    writingConfig(true, true),
    ...emptyAssistRoutes,
    {
      url: readUrl,
      method: 'GET',
      json: {
        document: { ...document, format: 'docx' },
        text: blocks.map(b => b.text).join('\n'),
        word_blocks: blocks,
        has_native_revisions: false,
      },
    },
  ]);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`${root}/${id}`);
  await expect(page.getByRole('textbox', { name: 'Contenu', exact: true })).toBeVisible();
  await page.evaluate(() => scrollTo(0, 1400));
  const dock = page.getByRole('navigation', { name: 'Outils du document' });
  await expect(dock).toBeVisible();
  const before = await page.evaluate(() => scrollY);
  await dock.getByRole('button', { name: 'Format', exact: true }).click();
  const format = page.getByRole('dialog', { name: 'Format', exact: true });
  await expect(format).toBeVisible();
  expect(await page.evaluate(() => scrollY)).toBe(before);
  const headerMobile = await page.locator('.lia-dashboard-header').boundingBox();
  const panelMobile = await format.boundingBox();
  expect(panelMobile!.y).toBeCloseTo(headerMobile!.height, 0);
  await page.mouse.click(195, 650);
  await expect(format).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(format).toBeHidden();
  await expect(dock.getByRole('button', { name: 'Format', exact: true })).toBeFocused();
  await dock.getByRole('button', { name: 'LIA', exact: true }).click();
  const assistant = page.getByRole('dialog', { name: 'LIA', exact: true });
  await assistant.getByRole('textbox').fill('Conserver cette demande pendant la lecture.');
  await assistant.getByRole('button', { name: 'Fermer', exact: true }).click();
  await dock.getByRole('button', { name: 'LIA', exact: true }).click();
  await expect(assistant.getByRole('textbox')).toHaveValue(
    'Conserver cette demande pendant la lecture.'
  );
  expect(await page.evaluate(() => window.document.documentElement.scrollWidth <= innerWidth)).toBe(
    true
  );
  const scan = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze();
  expect(scan.violations).toEqual([]);
  await page.screenshot({ path: test.info().outputPath('writing-mobile-tools.png') });
  await page.setViewportSize({ width: 1440, height: 1000 });
  const sidebar = page.getByRole('complementary', { name: 'LIA' });
  await expect(sidebar.getByRole('textbox')).toHaveValue(
    'Conserver cette demande pendant la lecture.'
  );
  await page.evaluate(() => scrollTo(0, 2200));
  const header = await page.locator('.lia-dashboard-header').boundingBox();
  const toolbar = await page
    .locator('summary')
    .filter({ hasText: /^Mise en forme$/ })
    .boundingBox();
  const side = await sidebar.boundingBox();
  expect(header).not.toBeNull();
  expect(toolbar).not.toBeNull();
  expect(side).not.toBeNull();
  expect(toolbar!.y).toBeGreaterThanOrEqual(header!.y + header!.height);
  expect(toolbar!.y).toBeLessThan(header!.height + 16);
  expect(side!.y).toBeGreaterThanOrEqual(header!.y + header!.height);
  expect(side!.y).toBeCloseTo(header!.height, 0);
});

test('inserts a native table, types in its first cell and pastes a picture after saving that text', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  let revision = 1;
  let sourceRevision: number | undefined;
  let blocks: WordBlock[] = [{ id: 0, text: 'Before after', editable: true, heading: null }];
  let structure: WritingSnapshot['word_structure'];
  const layout: NonNullable<WritingSnapshot['word_layout']> = [];
  const snapshot = (): WritingSnapshot => ({
    document: { ...document, format: 'docx', revision, has_original: true },
    text: blocks.map(block => block.text).join('\n'),
    word_blocks: blocks,
    word_layout: blocks.map(block => layout[block.id] ?? {}),
    word_structure: structure,
    word_source_revision: sourceRevision,
    has_native_revisions: false,
    word_table_cell_limit: 400,
  });
  let saved = false;
  await mockApi([
    writingConfig(true, true),
    ...emptyAssistRoutes,
    { url: readUrl, method: 'GET', handler: route => route.fulfill({ json: snapshot() }) },
    {
      url,
      method: 'PUT',
      handler: async route => {
        const command: WritingSave = route.request().postDataJSON();
        for (const edit of command.word_edits ?? [])
          blocks = blocks.map(block => (block.id === edit.id ? { ...block, ...edit } : block));
        saved = true;
        revision++;
        await route.fulfill({ json: snapshot() });
      },
    },
    {
      url: `${url}/table`,
      method: 'POST',
      handler: async route => {
        expect(route.request().postDataJSON()).toMatchObject({
          expected_revision: 1,
          block_id: 0,
          offset: 6,
          rows: 2,
          columns: 2,
        });
        blocks = ['Before', '', '', '', '', ' after'].map((text, id) => ({
          id,
          text,
          editable: true,
          heading: null,
        }));
        structure = [
          { kind: 'paragraph', id: 0 },
          {
            kind: 'table',
            columns_pt: [216, 216],
            rows: [
              {
                cells: [
                  { column: 0, column_span: 1, children: [{ kind: 'paragraph', id: 1 }] },
                  { column: 1, column_span: 1, children: [{ kind: 'paragraph', id: 2 }] },
                ],
              },
              {
                cells: [
                  { column: 0, column_span: 1, children: [{ kind: 'paragraph', id: 3 }] },
                  { column: 1, column_span: 1, children: [{ kind: 'paragraph', id: 4 }] },
                ],
              },
            ],
          },
          { kind: 'paragraph', id: 5 },
        ];
        revision++;
        sourceRevision = revision;
        await route.fulfill({ json: snapshot() });
      },
    },
    {
      url: `${url}/image`,
      method: 'POST',
      handler: async route => {
        expect(saved).toBe(true);
        const body = route.request().postDataBuffer()?.toString('utf8') ?? '';
        expect(body).toContain('clipboard.png');
        expect(body).toContain(`name="expected_revision"\r\n\r\n${revision}`);
        const imageId = blocks.length;
        blocks.push({ id: imageId, text: '', editable: false, heading: null });
        layout[imageId] = {
          pictures: [
            {
              offset: 0,
              data_url:
                'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg==',
              alt: 'Inserted picture',
              width_pt: 40,
              height_pt: 40,
            },
          ],
        };
        structure?.push({ kind: 'paragraph', id: imageId });
        revision++;
        sourceRevision = revision;
        await route.fulfill({ json: snapshot() });
      },
    },
  ]);
  await page.goto(`${root}/${id}`);
  const editor = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await editor.focus();
  await editor.press('Home');
  for (let index = 0; index < 6; index++) await editor.press('ArrowRight');
  // The document's own commands continue the formatting tools, each as an icon.
  await page
    .locator('summary')
    .filter({ hasText: /^Mise en forme$/ })
    .click();
  const table = page.getByRole('button', { name: 'Insérer un tableau', exact: true });
  await expect(table).toHaveAttribute('aria-expanded', 'false');
  await table.click();
  await expect(table).toHaveAttribute('aria-expanded', 'true');
  await page.getByRole('button', { name: 'Insérer', exact: true }).click();
  await expect(table).toHaveAttribute('aria-expanded', 'false');
  await expect(editor.locator('table')).toBeVisible();
  await expect(editor).toBeFocused();
  await page.keyboard.type('Cell');
  await expect(editor.locator('td').first()).toHaveText('Cell');
  await editor.evaluate(el => {
    const transfer = new DataTransfer();
    transfer.items.add(new File(['picture'], 'clipboard.png', { type: 'image/png' }));
    el.dispatchEvent(
      new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData: transfer })
    );
  });
  await expect(editor.getByRole('img', { name: 'Inserted picture' })).toBeVisible();
  await expect(editor.locator('td').first()).toHaveText('Cell');
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: 'Insérer une image', exact: true }).click();
  await (
    await chooser
  ).setFiles({ name: 'clipboard.png', mimeType: 'image/png', buffer: Buffer.from('image') });
  await expect(editor.getByRole('img', { name: 'Inserted picture' })).toHaveCount(2);
  expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
});

test('preserves native table geometry, TOC leaders and embedded pictures on desktop and mobile', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  const fallback: WritingSnapshot = {
    document: {
      id: 'f78e36b2-f4a7-4d46-aa35-17e4be1af446',
      title: 'Native layout',
      format: 'docx',
      revision: 1,
      created_at: '2026-11-23T10:00:00Z',
      updated_at: '2026-11-23T10:00:00Z',
      archived: false,
      has_original: true,
    },
    text: '',
    has_native_revisions: false,
    word_blocks: ['1.\tOverview\t2', 'Client', 'Headquarters', 'Customer', 'Yes', ''].map(
      (text, id) => ({ id, text, editable: id > 0 && id < 5, heading: null })
    ),
    word_layout: [
      {
        tabs: [
          { position_pt: 22, alignment: 'left', leader: 'none' },
          { position_pt: 453.1, alignment: 'right', leader: 'dot' },
        ],
      },
      ...Array.from({ length: 4 }, () => ({})),
      {
        pictures: [
          {
            offset: 0,
            data_url:
              'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg==',
            alt: 'Diagram',
            width_pt: 72,
            height_pt: 72,
          },
        ],
      },
    ],
    word_structure: [
      { kind: 'paragraph', id: 0 },
      {
        kind: 'table',
        columns_pt: [180, 120],
        width_pt: 300,
        rows: [
          {
            header: true,
            cells: [
              {
                column: 0,
                column_span: 1,
                style: { background: '1F4E79', color: 'FFFFFF' },
                children: [{ kind: 'paragraph', id: 1 }],
              },
              { column: 1, column_span: 1, children: [{ kind: 'paragraph', id: 2 }] },
            ],
          },
          {
            cells: [
              { column: 0, column_span: 1, children: [{ kind: 'paragraph', id: 3 }] },
              { column: 1, column_span: 1, children: [{ kind: 'paragraph', id: 4 }] },
            ],
          },
        ],
      },
      { kind: 'paragraph', id: 5 },
    ],
  };
  const proof: {
    snapshot: WritingSnapshot;
    paragraphs: number;
    tables: number;
    columns: number[];
    pictures: number;
  } = process.env.WRITING_DOCX_PROOF
    ? JSON.parse(readFileSync(process.env.WRITING_DOCX_PROOF, 'utf8'))
    : { snapshot: fallback, paragraphs: 6, tables: 1, columns: [2], pictures: 1 };
  await mockApi([
    writingConfig(true, true),
    ...emptyAssistRoutes,
    { url: readUrl, method: 'GET', json: proof.snapshot },
  ]);
  await page.goto(`${root}/${id}`);
  const editor = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await expect(editor.locator('[data-word-index]')).toHaveCount(proof.paragraphs);
  await expect(editor.locator('table')).toHaveCount(proof.tables);
  await expect(editor.locator('[data-word-leader="dot"]').first()).toBeVisible();
  await expect(editor.getByRole('img')).toHaveCount(proof.pictures);
  await expect
    .poll(() =>
      editor
        .locator('img')
        .evaluateAll(images =>
          images.every(
            image => image instanceof HTMLImageElement && image.complete && image.naturalWidth > 0
          )
        )
    )
    .toBe(true);
  await editor
    .locator('[data-word-leader="dot"]')
    .first()
    .locator('..')
    .screenshot({ path: test.info().outputPath('native-toc.png') });
  for (let index = 0; index < proof.tables; index++) {
    const table = editor.locator('table').nth(index);
    await expect(table.locator('tr').first().locator('th,td')).toHaveCount(proof.columns[index]);
    await table.scrollIntoViewIfNeeded();
    await table.screenshot({ path: test.info().outputPath(`native-table-${index}.png`) });
  }
  await page.setViewportSize({ width: 390, height: 844 });
  expect(
    await page.evaluate(() => globalThis.document.documentElement.scrollWidth <= innerWidth)
  ).toBe(true);
  const wrap = editor.locator('[data-word-table]').first();
  expect(await wrap.evaluate(el => el.scrollWidth >= el.clientWidth)).toBe(true);
  await wrap.scrollIntoViewIfNeeded();
  await page.screenshot({ path: test.info().outputPath('native-mobile.png') });
  // The editor is the page: no second rendering of it is offered beside the history.
  await expect(page.getByRole('tab')).toHaveText(['Éditer', 'Historique']);
});

test('keeps selected Word styles through typing, undo and an acknowledged navigation on mobile', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  await page.setViewportSize({ width: 390, height: 844 });
  const block: WordBlock = { id: 0, text: 'Un texte clair', editable: true, heading: null };
  const word = { ...document, format: 'docx' };
  const saveSeen = Promise.withResolvers<void>();
  const allowSave = Promise.withResolvers<void>();
  let finalBlock: WordBlock | undefined;
  const finalText = block.text + '!';
  await mockApi([
    writingConfig(true, true),
    ...emptyAssistRoutes,
    {
      url: readUrl,
      method: 'GET',
      json: { document: word, text: block.text, word_blocks: [block], has_native_revisions: false },
    },
    {
      url: /\/api\/v1\/writing\?/,
      method: 'GET',
      json: { documents: [word], total: 1, page_size: 25 },
    },
    {
      url,
      method: 'PUT',
      handler: async (route, signal) => {
        const body: WritingSave = route.request().postDataJSON();
        const savedBlock = { ...block, ...body.word_edits?.[0] };
        if (savedBlock.text === finalText) {
          finalBlock = savedBlock;
          saveSeen.resolve();
          if (!(await waitForMockGate(allowSave.promise, signal))) return;
        }
        await route.fulfill({
          json: {
            document: { ...word, revision: body.expected_revision + 1 },
            text: savedBlock.text,
            word_blocks: [savedBlock],
            has_native_revisions: false,
          },
        });
      },
    },
  ]);
  await page.goto(`${root}/${id}`);
  const field = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await field.focus();
  await field.press('Home');
  for (let i = 0; i < 3; i++) await field.press('ArrowRight');
  for (let i = 0; i < 5; i++) await field.press('Shift+ArrowRight');
  await expect(page.getByRole('button', { name: 'Gras', exact: true })).toBeHidden();
  await page
    .getByRole('navigation', { name: 'Outils du document' })
    .getByRole('button', { name: 'Format', exact: true })
    .click();
  await page.getByRole('button', { name: 'Gras', exact: true }).click();
  await field.press('ControlOrMeta+i');
  await page.getByRole('combobox', { name: 'Taille de police', exact: true }).selectOption('18');
  const palette = page.getByRole('button', { name: 'Couleur du texte', exact: true });
  await palette.click();
  await page.getByRole('menuitemradio', { name: 'Bleu', exact: true }).click();
  const styled = field.locator('span').filter({ hasText: /^texte$/ });
  await expect(styled).toHaveCSS('color', 'rgb(0, 0, 255)');
  await expect(field).toBeFocused();
  await palette.click();
  await expect(page.getByRole('menuitemradio', { name: 'Bleu', exact: true })).toBeChecked();
  await page.keyboard.press('Escape');
  await field.focus();
  await expect(styled).toHaveCSS('font-weight', '700');
  await expect(styled).toHaveCSS('font-style', 'italic');
  await expect(styled).toHaveCSS('font-size', '24px');
  await field.press('End');
  await field.pressSequentially(' en cours');
  await expect(field).toHaveText('Un texte clair en cours');
  await field.press('ControlOrMeta+z');
  await expect(field).toHaveText(block.text);
  await expect(styled).toHaveCSS('font-size', '24px');
  await field.press('ControlOrMeta+Shift+z');
  await expect(field).toHaveText('Un texte clair en cours');
  await field.press('ControlOrMeta+z');
  expect(
    await page.evaluate(() => globalThis.document.documentElement.scrollWidth <= innerWidth)
  ).toBe(true);
  expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  await page.screenshot({
    path: test.info().outputPath('writing-word-mobile.png'),
    fullPage: true,
  });
  await page
    .getByRole('dialog', { name: 'Format', exact: true })
    .getByRole('button', { name: 'Fermer', exact: true })
    .click();
  await field.press('End');
  await field.pressSequentially('!');
  await expect(field).toHaveText(finalText);
  await page.getByRole('link', { name: 'Documents', exact: true }).click();
  await expect.poll(() => finalBlock?.text).toBe(finalText);
  await saveSeen.promise;
  expect(finalBlock?.styles).toMatchObject([
    {
      start: 3,
      end: 8,
      formatting: { bold: true, italic: true, font_size: 18, color: '0000FF' },
    },
  ]);
  await expect(page).toHaveURL(new RegExp(`${id}$`));
  allowSave.resolve();
  await expect(page).toHaveURL(/\/dashboard\/writing$/);
});

const id = 'f78e36b2-f4a7-4d46-aa35-17e4be1af446';
const root = '/fr/dashboard/writing';
const url = `**/api/v1/writing/${id}`;
const readUrl = new RegExp(`/api/v1/writing/${id}(?:\\?[^#]*)?$`);

test('edits a continuous imported Word document across its twentieth paragraph', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  let blocks: WordBlock[] = Array.from({ length: 26 }, (_, id) => ({
    id,
    text: id === 0 ? 'Section\n' : `Ligne ${id}`,
    editable: true,
    heading: null,
  }));
  let revision = 1;
  const snapshot = () => ({
    document: { ...document, format: 'docx', has_original: true, revision },
    text: blocks.map(block => block.text).join('\n'),
    word_blocks: blocks,
    word_layout: blocks.map(block => {
      if (block.id === 0 || block.id === 2)
        return { heading: 1, font_size: 16, color: '2F5496', before_pt: 12, line_height: 1.08 };
      if (block.id === 1)
        return { marker: '○', indent_pt: 72, hanging_pt: 18, font_size: 11, line_height: 1 };
      return {};
    }),
  });
  await mockApi([
    writingConfig(true, true),
    ...emptyAssistRoutes,
    { url: readUrl, method: 'GET', handler: route => route.fulfill({ json: snapshot() }) },
    {
      url,
      method: 'PUT',
      handler: async route => {
        const body: WritingSave = route.request().postDataJSON();
        blocks = blocks.map(block => ({
          ...block,
          ...body.word_edits?.find(edit => edit.id === block.id),
        }));
        revision++;
        await route.fulfill({ json: snapshot() });
      },
    },
    {
      url: `${url}/assists`,
      method: 'POST',
      json: { id: 'test', state: 'running', proposal_id: null, error_code: null },
    },
  ]);
  await page.goto(`${root}/${id}`);
  const field = page.getByRole('textbox', { name: 'Contenu', exact: true });
  const first = field.getByText('Ligne 19', { exact: true });
  await expect(field.locator('[data-word-id="0"]')).toHaveCSS('color', 'rgb(47, 84, 150)');
  await expect(field.locator('[data-word-id="1"]')).toHaveCSS('padding-inline-start', '96px');
  await expect(field.locator('[data-marker]')).toHaveAttribute('data-marker', '○ ');
  await expect(field.locator('[data-word-id="1"]')).toHaveText('Ligne 1');
  const geometry = await field.evaluate(el =>
    Array.from(el.children)
      .slice(0, 3)
      .map(p => p.getBoundingClientRect().height)
  );
  expect(geometry[0]).toBeGreaterThan(geometry[2] * 1.8);
  expect(geometry[1]).toBeLessThan(geometry[2]);
  await expect(field.getByText('Ligne 25', { exact: true })).toBeVisible();
  await first.click();
  const select = () =>
    field.evaluate(element => {
      const start = element.ownerDocument
        .createTreeWalker(element.querySelector('[data-word-id="19"]')!, NodeFilter.SHOW_TEXT)
        .nextNode()!;
      const end = element.ownerDocument
        .createTreeWalker(element.querySelector('[data-word-id="20"]')!, NodeFilter.SHOW_TEXT)
        .nextNode()!;
      const range = element.ownerDocument.createRange();
      range.setStart(start, 3);
      range.setEnd(end, 2);
      const selection = element.ownerDocument.getSelection()!;
      selection.removeAllRanges();
      selection.addRange(range);
      element.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
    });
  await select();
  await expect(page.getByRole('combobox', { name: 'Passage' })).toHaveValue('selection');
  await page.getByRole('combobox', { name: 'Tâche' }).selectOption('rewrite');
  const request = page.waitForRequest(r => r.method() === 'POST' && r.url().endsWith('/assists'));
  await page.getByRole('button', { name: 'Demander à LIA', exact: true }).click();
  expect((await request).postDataJSON().scope).toEqual({
    block_id: 19,
    end_block_id: 20,
    start: 3,
    end: 2,
  });
  await first.click();
  await select();
  await field.press('ControlOrMeta+b');
  await expect(field.locator('[data-word-id="19"] span').last()).toHaveCSS('font-weight', '700');
  await expect(field.locator('[data-word-id="20"] span').first()).toHaveCSS('font-weight', '700');
  await page.getByRole('button', { name: 'Enregistrer maintenant' }).click();
  await expect.poll(() => revision).toBe(2);
  await page.reload();
  await expect(field.locator('[data-word-id="19"] span').last()).toHaveText('ne 19');
  await expect(field.locator('[data-word-id="20"] span').first()).toHaveText('Li');
});
const document = {
  id,
  title: 'Journal de bord',
  format: 'md',
  revision: 1,
  created_at: '2026-11-22T10:00:00Z',
  updated_at: '2026-11-22T10:00:00Z',
  archived: false,
  has_original: false,
};

const emptyAssistRoutes = writingEmptyAssists(url);

test('saves a centered Word heading only on the selected words and reopens that layout', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  let block: WordBlock = { id: 0, text: 'Un titre ici', editable: true, heading: null };
  let revision = 1;
  const snapshot = () => ({
    document: { ...document, format: 'docx', revision },
    word_blocks: [block],
    text: block.text,
    has_native_revisions: false,
  });
  await mockApi([
    writingConfig(true, true),
    ...emptyAssistRoutes,
    { url: readUrl, method: 'GET', handler: route => route.fulfill({ json: snapshot() }) },
    {
      url,
      method: 'PUT',
      handler: async route => {
        const command: WritingSave = route.request().postDataJSON();
        block = { ...block, ...command.word_edits?.[0] };
        revision++;
        await route.fulfill({ json: snapshot() });
      },
    },
  ]);
  await page.goto(`${root}/${id}`);
  const field = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await field.focus();
  await field.press('Home');
  for (let i = 0; i < 3; i++) await field.press('ArrowRight');
  for (let i = 0; i < 5; i++) await field.press('Shift+ArrowRight');
  await page
    .locator('summary')
    .filter({ hasText: /^Mise en forme$/ })
    .click();
  await page.getByRole('combobox', { name: 'Titre de section' }).selectOption('2');
  await page.getByRole('button', { name: 'Centrer', exact: true }).click();
  const save = page.getByRole('button', { name: 'Enregistrer maintenant' });
  await expect(save).toHaveText('');
  const heading = page
    .locator('span')
    .filter({ hasText: /^Contenu$/ })
    .first();
  const [label, button] = await Promise.all([heading.boundingBox(), save.boundingBox()]);
  expect(button!.x).toBeGreaterThan(label!.x + label!.width);
  expect(Math.abs(button!.y + button!.height / 2 - label!.y - label!.height / 2)).toBeLessThan(2);
  await save.click();
  await expect(page.getByRole('status').filter({ hasText: 'Enregistré' })).toBeVisible();
  expect(block.paragraph_styles).toMatchObject([
    { start: 3, end: 8, formatting: { heading: 2, alignment: 'center' } },
  ]);
  const sections = field.locator('[data-word-id="0"] > div');
  await expect(sections).toHaveText(['Un ', 'titre', ' ici']);
  await expect(sections.nth(1)).toHaveCSS('text-align', 'center');
  await expect(sections.first()).toHaveCSS('text-align', 'start');
  await page.reload();
  await expect(sections.nth(1)).toHaveCSS('font-size', '22px');
  await expect(sections.last()).toHaveCSS('text-align', 'start');
});

test('puts every Word formatting command on a first row and every selector on a second, and reflows on a phone', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  await mockApi([
    writingConfig(true, true),
    ...emptyAssistRoutes,
    {
      url: readUrl,
      method: 'GET',
      json: {
        document: { ...document, format: 'docx' },
        text: 'Un texte',
        word_blocks: [{ id: 0, text: 'Un texte', editable: true, heading: null }],
        has_native_revisions: false,
      },
    },
  ]);
  await page.goto(`${root}/${id}`);
  const summary = page.locator('summary').filter({ hasText: /^Mise en forme$/ });
  const panel = page.locator('details').filter({ has: summary });
  await expect(panel.getByRole('combobox')).toHaveCount(0);
  await summary.focus();
  await page.keyboard.press('Enter');
  // A selector is a list or a menu (the text colour opens one); every other button is a command.
  const commands = panel.locator('button:not([aria-haspopup])');
  const selectors = panel.locator('select, button[aria-haspopup]');
  // Every command, then every selector: thirteen formatting commands and the two the
  // document takes (a picture, a table), over the five selectors.
  await expect(commands).toHaveCount(15);
  await expect(commands.last()).toHaveAccessibleName('Insérer un tableau');
  await expect(selectors).toHaveCount(5);
  for (const width of [1440, 1280, 1024]) {
    await page.setViewportSize({ width, height: 900 });
    const geometry = await panel.evaluate(root => {
      const boxes = (query: string) =>
        Array.from(root.querySelectorAll(query), node => node.getBoundingClientRect());
      const [buttons, lists] = [
        boxes('button:not([aria-haspopup])'),
        boxes('select, button[aria-haspopup]'),
      ];
      const rows = (items: DOMRect[]) => new Set(items.map(box => Math.round(box.top))).size;
      return {
        commandRows: rows(buttons),
        selectorRows: rows(lists),
        stacked:
          Math.max(...buttons.map(box => box.bottom)) <= Math.min(...lists.map(box => box.top)),
        fits: [...buttons, ...lists].every(
          box => box.width > 0 && box.left >= 0 && box.right <= innerWidth
        ),
      };
    });
    expect(geometry.fits, `controls at ${width}px`).toBe(true);
    expect(geometry.stacked, `selectors under the commands at ${width}px`).toBe(true);
    expect(geometry.commandRows, `command rows at ${width}px`).toBe(1);
    expect(geometry.selectorRows, `selector rows at ${width}px`).toBe(1);
    if (width === 1280)
      await panel.screenshot({ path: test.info().outputPath('writing-format-desktop.png') });
  }
  // On a phone the Format panel is its own (ADR-398 amendments 2026-12-05): its commands in
  // named groups, each a grid of cells of one size, the commands before the lists; two lines
  // of it in sight, the rest a scroll away, so the text stays visible above the keyboard.
  const mobilePanel = page.getByRole('dialog', { name: 'Format', exact: true });
  for (const width of [606, 390, 320]) {
    await page.setViewportSize({ width, height: 900 });
    if (width === 606) {
      await page
        .getByRole('navigation', { name: 'Outils du document' })
        .getByRole('button', { name: 'Format', exact: true })
        .click();
    }
    // The same fifteen commands and five lists, in the panel's scrolling region (its close
    // button stands above it).
    const lines = mobilePanel.locator('[data-format-lines]');
    await expect(lines.locator('button:not([aria-haspopup])')).toHaveCount(15);
    await expect(lines.locator('select, button[aria-haspopup]')).toHaveCount(5);
    const geometry = await mobilePanel.evaluate(root => {
      const region = root.querySelector<HTMLElement>('[data-format-lines]');
      const groups = Array.from(region?.querySelectorAll('[role="group"]') ?? []);
      const boxes = (scope: Element, query: string) =>
        Array.from(scope.querySelectorAll(query), node => node.getBoundingClientRect());
      return {
        region: region
          ? { height: region.clientHeight, scrolls: region.scrollHeight > region.clientHeight }
          : null,
        stacked: groups.length > 0 && groups.every(group => {
          const [buttons, lists] = [
            boxes(group, 'button:not([aria-haspopup])'),
            boxes(group, 'select, button[aria-haspopup]'),
          ];
          return (
            lists.length === 0 ||
            Math.max(...buttons.map(box => box.bottom)) <= Math.min(...lists.map(box => box.top))
          );
        }),
        fits: boxes(root, 'button, select').every(
          box => box.width > 0 && box.left >= 0 && box.right <= innerWidth
        ),
      };
    });
    await mobilePanel.screenshot({
      path: test.info().outputPath(`writing-format-mobile-${width}.png`),
    });
    expect(geometry.fits, `controls at ${width}px`).toBe(true);
    expect(geometry.stacked, `in each group, the lists under the commands at ${width}px`).toBe(
      true
    );
    expect(geometry.region, `two lines in sight at ${width}px`).not.toBeNull();
    expect(geometry.region!.height, `two lines in sight at ${width}px`).toBeLessThanOrEqual(100);
    expect(geometry.region!.scrolls, `the rest a scroll away at ${width}px`).toBe(true);
  }
  await page
    .getByRole('dialog', { name: 'Format', exact: true })
    .getByRole('button', { name: 'Fermer', exact: true })
    .click();
  await expect(panel.getByRole('combobox')).toHaveCount(0);
});

test('opens the writing library from the named mobile destination after Knowledge', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  await mockApi([
    writingConfig(true),
    {
      url: /\/api\/v1\/writing\?/,
      handler: async route => {
        const archived = new URL(route.request().url()).searchParams.get('archived') === 'true';
        await route.fulfill({
          json: {
            documents: [archived ? { ...document, archived, title: 'Ancien projet' } : document],
            total: 1,
            page_size: 25,
          },
        });
      },
    },
  ]);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/fr/dashboard/chat');
  await page.getByRole('button', { name: 'Menu', exact: true }).click();
  // The writing workspace stands under « Documenter », right after the knowledge spaces
  // (owner, 2026-12-02): the rubric is one folded entry, which unfolds in place.
  await page.getByRole('menuitem', { name: 'Documenter', exact: true }).click();
  const members = page.getByRole('group', { name: 'Documenter', exact: true });
  const labels = (await members.getByRole('menuitem').allTextContents()).map(label => label.trim());
  const knowledgeIndex = labels.indexOf('Connaissances');
  expect(knowledgeIndex).toBeGreaterThanOrEqual(0);
  expect(labels[knowledgeIndex + 1]).toBe('Rédaction');
  await page.getByRole('menuitem', { name: 'Rédaction', exact: true }).click();
  await expect(page).toHaveURL(/\/dashboard\/writing$/);
  await expect(page.getByRole('link', { name: /Journal de bord/ })).toBeVisible();
  const active = page.getByRole('button', { name: 'Actifs', exact: true });
  const archived = page.getByRole('button', { name: 'Archivés', exact: true });
  await expect(active).toHaveAttribute('aria-pressed', 'true');
  await archived.press('Enter');
  await expect(archived).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('link', { name: 'Ancien projet' })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Journal de bord' })).toHaveCount(0);
  await active.click();
  await expect(page.getByRole('link', { name: 'Journal de bord' })).toBeVisible();
});

test('a conflicting remote revision leaves the draft and focus in the editor', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  await mockApi([
    writingConfig(true),
    ...emptyAssistRoutes,
    { url: readUrl, method: 'GET', json: { document, text: 'Ouverture' } },
    {
      url,
      method: 'PUT',
      status: 409,
      json: { detail: { error_code: 'writing_revision_conflict' } },
    },
  ]);
  await page.goto(`${root}/${id}`);
  const editor = page.getByRole('textbox', { name: 'Contenu' });
  await editor.fill('Mon texte 🌿');
  await expect(page.getByRole('status').filter({ hasText: 'version plus récente' })).toBeVisible();
  await expect(editor).toHaveValue('Mon texte 🌿');
  await expect(editor).toBeFocused();
});

test('does not offer authoring in the header after the operator closes it', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  await mockApi([writingConfig(false)]);
  await page.goto('/fr/dashboard/chat');
  // « Documenter » opens what the instance still offers of it: the knowledge spaces are
  // there, the writing workspace is not.
  const navigation = page.getByRole('navigation');
  await navigation.getByRole('button', { name: 'Documenter', exact: true }).click();
  await expect(page.getByRole('menuitem', { name: 'Connaissances', exact: true })).toBeVisible();
  await expect(page.getByRole('menuitem', { name: 'Rédaction', exact: true })).toHaveCount(0);
});

test('a rejected autosave can be corrected and retried from the current document', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  const original = '# Résumé\nUne faute dans le texte';
  let attempts = 0;
  await mockApi([
    writingConfig(true),
    ...emptyAssistRoutes,
    { url: readUrl, method: 'GET', json: { document, text: original } },
    {
      url,
      method: 'PUT',
      handler: async route => {
        const payload: unknown = route.request().postDataJSON();
        attempts += 1;
        if (attempts === 1) {
          expect(payload).toMatchObject({ expected_revision: 1, text: 'Texte refusé' });
          await route.fulfill({ status: 422, json: { detail: [] } });
          return;
        }
        const text = '# Résumé\nUne correction dans le texte';
        expect(payload).toMatchObject({ expected_revision: 1, text });
        await route.fulfill({ json: { document: { ...document, revision: 2 }, text } });
      },
    },
  ]);
  await page.goto(`${root}/${id}`);
  const editor = page.getByRole('textbox', { name: 'Contenu' });
  await editor.fill('Texte refusé');
  await expect(page.getByRole('status').filter({ hasText: 'dépasse une limite' })).toBeVisible();
  await editor.fill(original);
  await page.getByText('Rechercher et remplacer', { exact: true }).click();
  await page.getByRole('textbox', { name: 'Texte à rechercher' }).fill('faute');
  await page.getByRole('textbox', { name: 'Texte de remplacement' }).fill('correction');
  expect(
    (await new AxeBuilder({ page }).include('[role="tabpanel"][data-state="active"]').analyze())
      .violations
  ).toEqual([]);
  await page.getByRole('button', { name: 'Occurrence suivante' }).click();
  const replace = page.getByRole('button', { name: 'Remplacer l’occurrence sélectionnée' });
  await expect(replace).toBeEnabled();
  await replace.click();
  await expect(editor).toHaveValue('# Résumé\nUne correction dans le texte');
  await page.getByRole('button', { name: 'Réessayer', exact: true }).click();
  await expect(page.getByRole('status').filter({ hasText: 'Enregistré' })).toBeVisible();
  expect(attempts).toBe(2);
});

test('publishes the chosen saved revision from Manage and waits for knowledge indexing', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  const space = 'aa3506b8-362c-49fc-9329-a34f9e06105f';
  const receipt = '2d919e3f-681f-4f9c-b911-8fa683c389f3';
  const result = { id: receipt, revision: 2, state: 'saved', destination: 'knowledge' };
  await mockApi([
    writingConfig(true),
    ...emptyAssistRoutes,
    {
      url: readUrl,
      method: 'GET',
      json: { document: { ...document, revision: 2 }, text: 'Version validée' },
    },
    {
      url: '**/api/v1/rag-spaces',
      json: { spaces: [{ id: space, name: 'Projet', is_active: true }], total: 1 },
    },
    { url: `${url}/exports`, method: 'GET', json: [] },
    {
      url: `${url}/exports`,
      method: 'POST',
      handler: async route => {
        expect(route.request().postDataJSON()).toMatchObject({
          revision: 2,
          destination: 'knowledge',
          space_id: space,
        });
        await route.fulfill({ json: { ...result, indexing: 'processing' } });
      },
    },
    { url: `${url}/exports/${receipt}`, json: { ...result, indexing: 'ready' } },
  ]);
  await page.goto(`${root}/${id}`);
  await page.getByRole('button', { name: 'Gérer', exact: true }).click();
  await page.getByRole('menuitem', { name: 'Copier vers Connaissances' }).click();
  await expect(page.getByRole('dialog', { name: 'Copier vers Connaissances' })).toBeVisible();
  await page
    .getByRole('combobox', { name: 'Choisir un espace de connaissances' })
    .selectOption(space);
  await page.getByRole('button', { name: 'Copier la version 2' }).click();
  await expect(
    page.getByRole('status').filter({ hasText: 'Document copié et indexé' })
  ).toBeVisible();
});

test('bulk archives the selected page and retains the refused document for retry', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  const other = {
    ...document,
    id: '69d96991-9806-41ec-a601-1cf73953cbf7',
    title: 'Projet',
    revision: 5,
  };
  let documents = [document, other];
  let refused = false;
  const revisions: number[] = [];
  await mockApi([
    writingConfig(true),
    {
      url: /\/api\/v1\/writing\?/,
      handler: async route => {
        await route.fulfill({ json: { documents, total: documents.length, page_size: 25 } });
      },
    },
    {
      url: /\/api\/v1\/writing\/[^/]+\/archive$/,
      method: 'POST',
      handler: async route => {
        const chosen = documents.find(item => route.request().url().endsWith(`${item.id}/archive`));
        if (!chosen) throw new Error('A document outside the selection was archived');
        expect(route.request().postDataJSON()).toMatchObject({
          expected_revision: chosen.revision,
          archived: true,
        });
        revisions.push(chosen.revision);
        if (chosen.id === other.id && !refused) {
          refused = true;
          await route.fulfill({ status: 409, json: { detail: 'Conflict' } });
          return;
        }
        documents = documents.filter(item => item.id !== chosen.id);
        await route.fulfill({
          json: {
            document: { ...chosen, archived: true, revision: chosen.revision + 1 },
            text: '',
          },
        });
      },
    },
  ]);
  await page.goto(root);
  const original = page
    .getByRole('listitem')
    .filter({ has: page.getByRole('link', { name: 'Journal de bord', exact: true }) });
  await expect(original.locator('time')).toHaveCount(2);
  await expect(original.getByRole('link').locator('+ span')).toHaveText('MD');
  const manage = original.getByRole('button', { name: 'Gérer — Journal de bord' });
  await manage.click();
  await expect(page.getByRole('menuitem', { name: 'Télécharger', exact: true })).toHaveAttribute(
    'href',
    new RegExp(`/writing/${id}/file\\?revision=1`)
  );
  await page.keyboard.press('Escape');
  await expect(manage).toBeFocused();
  await page.getByRole('checkbox', { name: 'Tout sélectionner sur cette page' }).check();
  await page.getByRole('button', { name: 'Archiver la sélection' }).click();
  await expect(original).toHaveCount(0);
  await expect(page.getByRole('checkbox', { name: 'Sélectionner Projet' })).toBeChecked();
  await expect(page.getByRole('alert').filter({ hasText: '1 document à vérifier' })).toBeVisible();
  await page.getByRole('button', { name: 'Supprimer la sélection' }).click();
  const confirmation = page.getByRole('alertdialog');
  await expect(confirmation).toContainText(
    'Le document sélectionné et ses versions seront définitivement supprimés.'
  );
  await confirmation.getByRole('button', { name: 'Annuler' }).click();
  await expect(page.getByRole('checkbox', { name: 'Sélectionner Projet' })).toBeChecked();
  await page.getByRole('button', { name: 'Archiver la sélection' }).click();
  await expect(page.getByRole('link', { name: 'Projet', exact: true })).toHaveCount(0);
  expect(revisions).toEqual([1, 5, 5]);
});

test('edits an admitted Word paragraph while native review marks block publication', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  const word = { ...document, format: 'docx', has_original: true };
  const heading = { id: 0, text: 'Titre annoté', editable: false, heading: 1 };
  const body = { id: 1, text: 'Le brouillon', editable: true, heading: null };
  let revision = word.revision;
  await mockApi([
    writingConfig(true, true),
    ...emptyAssistRoutes,
    {
      url: readUrl,
      method: 'GET',
      json: {
        document: word,
        text: `${heading.text}\n${body.text}`,
        word_blocks: [heading, body],
        has_native_revisions: true,
      },
    },
    {
      url,
      method: 'PUT',
      handler: async route => {
        const styles = revision === 2 ? [{ start: 3, end: 8, formatting: { bold: true } }] : [];
        expect(route.request().postDataJSON()).toMatchObject({
          expected_revision: revision,
          word_edits: [{ id: 1, text: 'Le texte relu', styles }],
        });
        revision += 1;
        await route.fulfill({
          json: {
            document: { ...word, revision },
            text: `${heading.text}\nLe texte relu`,
            word_blocks: [heading, { ...body, text: 'Le texte relu', styles }],
            has_native_revisions: true,
          },
        });
      },
    },
  ]);
  await page.goto(`${root}/${id}`);
  const field = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await expect(field.locator('[data-word-id="0"]')).toHaveAttribute('contenteditable', 'false');
  const firstSave = page.waitForResponse(
    response =>
      response.request().method() === 'PUT' &&
      response.url().endsWith(`/writing/${id}`) &&
      response.ok()
  );
  await field.getByText(body.text, { exact: true }).click();
  await page.keyboard.press('Home');
  await page.keyboard.press('Shift+End');
  await page.keyboard.insertText('Le texte relu');
  await firstSave;
  await expect(page.getByRole('status').filter({ hasText: 'Enregistré' })).toBeVisible();
  const nextSave = page.waitForResponse(
    response =>
      response.request().method() === 'PUT' &&
      response.url().endsWith(`/writing/${id}`) &&
      response.ok()
  );
  await field.press('Home');
  for (let index = 0; index < 3; index++) await field.press('ArrowRight');
  for (let index = 0; index < 5; index++) await field.press('Shift+ArrowRight');
  await page
    .locator('summary')
    .filter({ hasText: /^Mise en forme$/ })
    .click();
  await page.getByRole('button', { name: 'Gras', exact: true }).click();
  await expect(field.locator('[data-word-id="1"]')).toHaveText('Le texte relu');
  await expect(field.locator('span').filter({ hasText: /^texte$/ })).toHaveCSS(
    'font-weight',
    '700'
  );
  await nextSave;
  await expect(page.getByRole('status').filter({ hasText: 'Enregistré' })).toBeVisible();
  const manage = page.getByRole('button', { name: 'Gérer', exact: true });
  await expect(manage).toHaveText('Gérer');
  for (const label of ['Dupliquer', 'Archiver', 'Supprimer']) {
    await expect(page.getByRole('button', { name: label, exact: true })).toHaveText(label);
  }
  await manage.click();
  const downloads = page.getByRole('menu').getByRole('menuitem');
  await expect(downloads).toHaveText(['Télécharger original', 'Télécharger']);
  await expect(downloads.nth(1)).toHaveAttribute('href', /revision=3/);
  await expect(page.getByRole('menuitem', { name: 'Copier vers Drive' })).toHaveCount(0);
});

test('shows a text proposal in the reader, lets the person modify it and accepts their words', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  const proposalId = '29ec0312-0b77-48f0-b237-e34332469147';
  const before = '🌿 Une faute ici';
  const proposed = '🌿 Une erreur ici';
  const kept = '🌿 Une faute ici vraiment';
  let offered = false;
  let accepted = false;
  await mockApi([
    writingConfig(true),
    ...emptyAssistRoutes,
    { url: readUrl, method: 'GET', json: { document, text: before } },
    {
      url: `${url}/assists`,
      method: 'POST',
      handler: async route => {
        expect(route.request().postDataJSON()).toMatchObject({
          expected_revision: 1,
          operation: 'proofread',
          scope: { start: 7, end: 12 },
          use_web: false,
        });
        expect(route.request().postDataJSON()).not.toHaveProperty('reference_spaces');
        offered = true;
        await route.fulfill({
          status: 202,
          json: { id: proposalId, state: 'ready', proposal_id: proposalId },
        });
      },
    },
    {
      url: `${url}/proposals`,
      method: 'GET',
      handler: async route => {
        await route.fulfill({
          json: offered
            ? [
                {
                  id: proposalId,
                  revision: 1,
                  state: accepted ? 'accepted' : 'pending',
                  stale: false,
                  created_at: '2026-11-22T10:10:00Z',
                  applied_revision: accepted ? 2 : null,
                  summary: {
                    note: 'Une faute corrigée.',
                    partial: false,
                    source_status: { web: 'not_requested', knowledge: 'not_requested' },
                    sources: [],
                    has_changes: true,
                  },
                },
              ]
            : [],
        });
      },
    },
    {
      url: `${url}/proposals/${proposalId}/review`,
      method: 'GET',
      json: {
        proposal_id: proposalId,
        upload_max_bytes: 21_000_000,
        format: 'md',
        initial: before,
        final: proposed,
        native: null,
        revision_ids: [],
        revision_author: null,
        revision_date: null,
        pending_word_revisions: false,
      },
    },
    {
      url: `${url}/proposals/${proposalId}/decision`,
      method: 'POST',
      handler: async route => {
        expect(route.request().postDataJSON()).toMatchObject({
          expected_revision: 1,
          decision: 'accept',
          text: kept,
        });
        accepted = true;
        await route.fulfill({ json: { document: { ...document, revision: 2 }, text: kept } });
      },
    },
  ]);
  await page.goto(`${root}/${id}`);
  const editor = page.getByRole('textbox', { name: 'Contenu' });
  await editor.focus();
  await editor.evaluate((field: HTMLTextAreaElement) => field.setSelectionRange(7, 11));
  await editor.press('Shift+ArrowRight');
  await expect(page.getByRole('combobox', { name: 'Passage' })).toHaveValue('selection');
  await page.getByRole('combobox', { name: 'Tâche' }).selectOption('proofread');
  await expect(page.getByText('Espaces de référence', { exact: true })).toHaveCount(0);
  await page.getByRole('checkbox', { name: 'Rechercher sur Internet pour cette demande' }).focus();
  await page.keyboard.press('Tab');
  await expect(page.getByRole('button', { name: 'Demander à LIA', exact: true })).toBeFocused();
  await page.getByRole('button', { name: 'Demander à LIA', exact: true }).click();

  // The proposal opens by itself, in the reader, in place of the document kept underneath.
  const history = page
    .locator('details')
    .filter({ has: page.getByText('Historique des propositions', { exact: true }) })
    .last();
  await expect(history).toHaveAttribute('open', '');
  await expect(history.getByText('Une faute corrigée.')).toBeVisible();
  const reader = page.getByRole('region', { name: 'Proposition de LIA dans le document' });
  const proposal = reader.getByRole('textbox', { name: 'Proposition de LIA' });
  await expect(proposal).toBeVisible();
  await expect(proposal).toHaveAttribute('aria-readonly', 'true');
  await expect(editor).toBeHidden();
  // Kept mounted under the reader, with its Undo and autosave, and unchanged (hidden, it is
  // out of the accessibility tree: found as the document's own field).
  await expect(
    page.getByRole('region', { name: 'Document', exact: true }).locator('textarea').first()
  ).toHaveValue(before);
  // « Révision »: the removed word struck where it was, the added one marked after it.
  await expect(reader.locator('del')).toHaveText('faute');
  await expect(reader.locator('.cm-changedText')).toHaveText('erreur');
  const views = page.getByRole('group', { name: 'Affichage de la proposition' });
  await expect(views.getByRole('button', { name: 'Révision' })).toHaveAttribute(
    'aria-pressed',
    'true'
  );
  await views.getByRole('button', { name: 'Initial' }).click();
  await expect(proposal).toHaveText(before);
  await views.getByRole('button', { name: 'Final' }).click();
  await expect(proposal).toHaveText(proposed);
  await views.getByRole('button', { name: 'Révision' }).click();
  await expect(reader.locator('del')).toHaveText('faute');
  await page.screenshot({ path: test.info().outputPath('text-proposal-revision.png') });
  const axe = await new AxeBuilder({ page }).include('main').analyze();
  expect(
    axe.violations.filter(item => ['critical', 'serious'].includes(item.impact ?? ''))
  ).toEqual([]);

  // « Modifier »: the person's own words join LIA's, and one of LIA's changes is withdrawn.
  await page.getByRole('button', { name: 'Modifier', exact: true }).click();
  await expect(proposal).not.toHaveAttribute('aria-readonly', 'true');
  await expect(views.getByRole('button', { name: 'Final' })).toHaveAttribute(
    'aria-disabled',
    'true'
  );
  await proposal.click();
  await page.keyboard.press('Control+End');
  await page.keyboard.type(' vraiment');
  await reader.locator('.cm-changedText', { hasText: 'erreur' }).click();
  const withdraw = page.getByRole('button', { name: 'Retirer cette modification' });
  await expect(withdraw).not.toHaveAttribute('aria-disabled', 'true');
  await withdraw.click();
  await expect(reader.locator('del')).toHaveCount(0);
  await expect(reader.locator('.cm-changedText')).toHaveText(' vraiment');
  await page.screenshot({ path: test.info().outputPath('text-proposal-modified.png') });

  await page.getByRole('button', { name: 'Accepter', exact: true }).click();
  await expect(reader).toBeHidden();
  await expect(editor).toHaveValue(kept);
  const selector = history.getByRole('combobox', { name: 'Proposition à consulter' });
  await expect(selector.getByText('✅', { exact: true })).toBeVisible();
  // The accepted version opens on the start of what it changed, the caret there: what the
  // person types next goes where the document just moved.
  await expect(editor).toBeFocused();
  await expect
    .poll(() => editor.evaluate((field: HTMLTextAreaElement) => field.selectionStart))
    .toBe(before.length);
  await expect(history.locator('summary')).not.toContainText('proposition à examiner');
  await expect(page.getByText('Proposition prête', { exact: true })).toHaveCount(0);
});

test('selects an older proposal from a long history and decides it above the reader on a phone', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  await page.setViewportSize({ width: 360, height: 800 });
  const count = 64;
  const proposals = Array.from({ length: count }, (_, index) => {
    const number = count - index;
    return {
      id: `c732fed4-0af4-4341-abb3-${String(number).padStart(12, '0')}`,
      revision: 1,
      state: number === 1 ? 'pending' : number === count ? 'accepted' : 'rejected',
      stale: false,
      created_at: new Date(Date.UTC(2026, 10, 22, 12, number)).toISOString(),
      applied_revision: null,
      summary: {
        note: `Réécriture numéro ${number}.`,
        partial: false,
        source_status: { web: 'not_requested', knowledge: 'not_requested' },
        sources: [],
        has_changes: true,
      },
    };
  });
  const oldest = proposals[count - 1];
  let dismissed = false;
  const reviewed: string[] = [];
  await mockApi([
    writingConfig(true),
    ...emptyAssistRoutes,
    { url: readUrl, method: 'GET', json: { document, text: 'Original' } },
    {
      url: `${url}/proposals`,
      method: 'GET',
      handler: async route => {
        await route.fulfill({
          json: dismissed
            ? [...proposals.slice(0, -1), { ...oldest, state: 'rejected' }]
            : proposals,
        });
      },
    },
    {
      url: new RegExp(`/api/v1/writing/${id}/proposals/[^/]+/review$`),
      method: 'GET',
      handler: async route => {
        const shown = new URL(route.request().url()).pathname.split('/').at(-2) ?? '';
        reviewed.push(shown);
        await route.fulfill({
          json: {
            proposal_id: shown,
            upload_max_bytes: 21_000_000,
            format: 'md',
            initial: 'Original',
            final: 'Réécriture 1',
            native: null,
            revision_ids: [],
            revision_author: null,
            revision_date: null,
            pending_word_revisions: false,
          },
        });
      },
    },
    {
      url: `${url}/proposals/${oldest.id}/decision`,
      method: 'POST',
      handler: async route => {
        expect(route.request().postDataJSON()).toMatchObject({
          decision: 'reject',
          expected_revision: document.revision,
        });
        dismissed = true;
        await route.fulfill({ json: { document, text: 'Original' } });
      },
    },
  ]);
  await page.goto(`${root}/${id}`);
  const tool = page
    .getByRole('navigation', { name: 'Outils du document' })
    .getByRole('button', { name: 'LIA', exact: true });
  await tool.click();
  const lia = page.getByRole('dialog', { name: 'LIA', exact: true });
  await lia.getByText('Historique des propositions', { exact: true }).click();
  const selector = lia.getByRole('combobox', { name: 'Proposition à consulter' });
  await expect(selector).toContainText('Proposition 64');
  await expect(lia.getByRole('button', { name: 'Écarter', exact: true })).toHaveCount(0);
  await selector.press('ArrowDown');
  const list = page.getByRole('listbox');
  await expect(list.getByRole('option')).toHaveCount(count);
  const latest = list.getByRole('option', { name: /Proposition 64.*Acceptée/ });
  await expect(latest).not.toContainText(/version/i);
  await expect(latest.getByText('✅', { exact: true })).toBeVisible();
  await expect(latest.locator('time')).toHaveText('22/11/2026 14:04');
  await expect(list.getByRole('option', { name: /Proposition 63.*Écartée/ })).toContainText('❌');
  expect((await new AxeBuilder({ page }).include('[role="listbox"]').analyze()).violations).toEqual(
    []
  );
  await page.keyboard.press('End');
  await expect(list.getByRole('option', { name: /Proposition 1\b.*En attente/ })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(selector).toBeFocused();
  await expect(selector.locator('time')).toHaveText('22/11/2026 13:01');
  await expect(selector.getByText('⏳', { exact: true })).toBeVisible();
  await expect(lia.getByText('Réécriture numéro 1.')).toBeVisible();
  // On a phone, the panel says where the proposal is: its controls stand above the reader.
  await expect(lia.getByText('La proposition s’affiche dans le document')).toBeVisible();
  await expect(lia.getByRole('button', { name: 'Accepter', exact: true })).toHaveCount(0);
  // Only the pending proposal was read for review: the decided ones build nothing.
  expect(reviewed).toEqual([oldest.id]);
  await tool.click();

  const reader = page.getByRole('region', { name: 'Proposition de LIA dans le document' });
  await expect(reader.getByText('Réécriture 1')).toBeVisible();
  await expect(reader.getByRole('button', { name: 'Modifier', exact: true })).toBeVisible();
  await page.screenshot({ path: test.info().outputPath('text-proposal-phone.png') });
  await reader.getByRole('button', { name: 'Écarter', exact: true }).press('Enter');
  await expect(reader).toBeHidden();
  // The focus does not fall with the controls: it lands at the head of the document.
  await expect(page.getByRole('tab', { name: 'Éditer' })).toBeFocused();
  await tool.click();
  await expect(selector.getByText('❌', { exact: true })).toBeVisible();
  await expect(lia.getByRole('button', { name: 'Écarter', exact: true })).toHaveCount(0);
});

test('keeps « Tout le document » chosen through later clicks and asks LIA for the whole Word document', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  const original = {
    document: { ...document, format: 'docx' },
    text: 'Intro courte\nCorps court\nFormule intacte',
    word_blocks: [
      { id: 0, text: 'Intro courte', editable: true, heading: 1 },
      { id: 1, text: 'Corps court', editable: true, heading: null },
      { id: 2, text: 'Formule intacte', editable: false, heading: null },
    ],
  };
  let asked = false;
  await mockApi([
    writingConfig(true, true),
    ...emptyAssistRoutes,
    { url: readUrl, method: 'GET', json: original },
    {
      url: `${url}/assists`,
      method: 'POST',
      handler: async route => {
        expect(route.request().postDataJSON()).toMatchObject({ scope: {}, operation: 'rewrite' });
        asked = true;
        await route.fulfill({
          status: 202,
          json: { id: '581ec0e7-d73e-415c-9550-75e256ba8ee9', state: 'running' },
        });
      },
    },
  ]);
  await page.goto(`${root}/${id}`);
  const field = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await field.locator('[data-word-id="0"]').click();
  const scope = page.getByRole('combobox', { name: 'Passage' });
  await scope.selectOption({ label: 'Tout le document' });
  await field.locator('[data-word-id="1"]').click();
  await expect(scope).toHaveValue('document');
  await page.getByRole('combobox', { name: 'Tâche' }).selectOption('rewrite');
  await page.getByRole('button', { name: 'Demander à LIA', exact: true }).click();
  await expect.poll(() => asked).toBe(true);
});

test('fills the desktop frame and retains the same LIA form in the top mobile panel', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  await mockApi([
    writingConfig(true),
    ...emptyAssistRoutes,
    {
      url: readUrl,
      method: 'GET',
      json: { document, text: 'Texte à relire', protected_phrase_max_chars: 5 },
    },
  ]);
  await page.setViewportSize({ width: 1680, height: 1000 });
  await page.goto(`${root}/${id}`);
  const documentPane = page.getByRole('region', { name: 'Document', exact: true });
  const review = page.getByRole('complementary', { name: 'LIA' });
  const instruction = page.getByRole('textbox', { name: 'Consignes, ton ou langue' });
  await expect(page.getByRole('tab', { name: 'Révision' })).toHaveCount(0);
  await expect(instruction).toBeVisible();
  await expect(review.getByRole('heading', { name: 'LIA', exact: true })).toHaveCount(0);
  const editor = documentPane.getByRole('textbox', { name: 'Contenu', exact: true });
  const protect = documentPane.getByRole('button', { name: 'Protéger la sélection' });
  await expect(protect).toBeDisabled();
  const positions = () =>
    documentPane.evaluate(el => {
      const top = (node: Element) => Math.round(node.getBoundingClientRect().top + window.scrollY);
      return [
        Math.round(el.getBoundingClientRect().height),
        ...Array.from(el.querySelectorAll('input, textarea, summary')).map(top),
      ];
    });
  await editor.focus();
  const before = await positions();
  await editor.press('Home');
  await editor.press('Shift+ArrowRight');
  await expect(protect).toBeEnabled();
  expect(await positions()).toEqual(before);
  await editor.press('Control+a');
  await expect(protect).toBeDisabled();
  expect(await positions()).toEqual(before);
  const [left, right] = await Promise.all([documentPane.boundingBox(), review.boundingBox()]);
  expect(left?.width ?? 0).toBeGreaterThan(790);
  expect((left?.width ?? 0) / (right?.width ?? 1)).toBeCloseTo(2, 0);
  expect(right?.x ?? 0).toBeGreaterThan((left?.x ?? 0) + (left?.width ?? 0));
  await instruction.fill('Préserver le ton');

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(instruction).toBeHidden();
  await page
    .getByRole('navigation', { name: 'Outils du document' })
    .getByRole('button', { name: 'LIA', exact: true })
    .press('Enter');
  await expect(instruction).toHaveValue('Préserver le ton');
  const mobile = page.getByRole('dialog', { name: 'LIA', exact: true });
  const [headerBox, panelBox] = await Promise.all([
    page.locator('.lia-dashboard-header').boundingBox(),
    mobile.boundingBox(),
  ]);
  expect(panelBox!.y).toBeCloseTo(headerBox!.y + headerBox!.height, 0);
  await editor.focus();
  await editor.press('Home');
  await editor.press('Shift+ArrowRight');
  await expect(mobile).toBeVisible();
  await mobile.getByRole('button', { name: 'Fermer', exact: true }).click();
  await expect(instruction).toBeHidden();
  await expect(page.getByRole('textbox', { name: 'Contenu' })).toBeVisible();
});

test('shows additions and removals when comparing saved versions in history', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  const original = {
    document,
    text: 'Objet : planning\nNote obsolète.\nLivraison lundi.\nSignature.',
  };
  const saved = {
    document: { ...document, revision: 2 },
    text: 'Objet : planning\nLivraison mardi.\nValidation requise.\nSignature.',
  };
  let restored = false;
  await mockApi([
    writingConfig(true),
    ...emptyAssistRoutes,
    { url: readUrl, method: 'GET', json: saved },
    {
      url: `${url}/history?offset=0`,
      method: 'GET',
      handler: async route =>
        route.fulfill({
          json: {
            revisions: [
              ...(restored
                ? [
                    {
                      number: 3,
                      kind: 'restore',
                      created_at: document.updated_at,
                      restored_from: 1,
                    },
                  ]
                : []),
              { number: 2, kind: 'edit', created_at: document.updated_at, restored_from: null },
              { number: 1, kind: 'create', created_at: document.created_at, restored_from: null },
            ],
            total: restored ? 3 : 2,
            page_size: 25,
          },
        }),
    },
    // The history asks for the words alone: a comparison shows no page.
    { url: `${url}?revision=1&representation=text`, method: 'GET', json: original },
    { url: `${url}?revision=2&representation=text`, method: 'GET', json: saved },
    {
      url: `${url}?revision=3&representation=text`,
      method: 'GET',
      json: { ...original, document: { ...document, revision: 3 } },
    },
    {
      url: `${url}/restore`,
      method: 'POST',
      handler: async route => {
        expect(route.request().postDataJSON()).toMatchObject({
          expected_revision: 2,
          source_revision: 1,
        });
        restored = true;
        await route.fulfill({ json: { ...original, document: { ...document, revision: 3 } } });
      },
    },
  ]);
  await page.goto(`${root}/${id}`);
  await page.getByRole('tab', { name: 'Historique', exact: true }).click();
  await page.getByRole('button', { name: /^Version 2\b/ }).click();
  const after = page.getByRole('region', { name: 'Modifications de cette version', exact: true });
  await expect(after.locator('mark')).toHaveText('mardi. Validation requise');
  await expect(after.locator('del')).toHaveText(['Note obsolète.', 'lundi']);
  await expect(after).toContainText('Livraison');
  // One text: the version before is read in it, struck where it stood, never beside it.
  await expect(page.getByText('Avant', { exact: true })).toHaveCount(0);
  await expect(page.getByText('Après', { exact: true })).toHaveCount(0);
  await expect(after.getByRole('status')).toHaveText('Modification 1 sur 2');
  await expect(page.getByRole('button', { name: 'Restaurer cette version' })).toBeDisabled();
  const row = page
    .getByRole('listitem')
    .filter({ has: page.getByRole('button', { name: /^Version 2\b/ }) });
  await expect(row.getByRole('region', { name: 'Modifications de cette version' })).toHaveCount(1);
  await expect(row.locator('time')).toContainText('22/11/2026');
  await page.getByRole('button', { name: /^Version 1\b/ }).click();
  // Nothing stood before the first version: it is shown as it is, with nothing to walk.
  await expect(after.locator('del')).toHaveCount(0);
  await expect(after.locator('mark')).toHaveCount(0);
  await expect(after.getByRole('button', { name: 'Modification suivante' })).toHaveCount(0);
  await expect(after).toContainText('Note obsolète.');
  await expect(
    page.getByRole('region', { name: 'Modifications de cette version', exact: true })
  ).toHaveCount(1);
  await page.getByRole('button', { name: 'Restaurer cette version' }).click();
  await expect(page.getByRole('button', { name: /^Version 3\b/ })).toBeVisible();
  await page.getByRole('button', { name: /^Version 2\b/ }).click();
  await expect(after.locator('mark')).toHaveText('mardi. Validation requise');
  await expect(after.locator('del')).toHaveText(['Note obsolète.', 'lundi']);
  await page.setViewportSize({ width: 390, height: 844 });
  const buttonBox = await row.getByRole('button', { name: /^Version 2\b/ }).boundingBox();
  const timeBox = await row.locator('time').boundingBox();
  expect(buttonBox && timeBox).toBeTruthy();
  if (!buttonBox || !timeBox) throw new Error('Missing history geometry');
  expect(buttonBox.x + buttonBox.width - timeBox.x - timeBox.width).toBeLessThan(20);
  expect(
    await page.evaluate(() => globalThis.document.documentElement.scrollWidth <= innerWidth)
  ).toBe(true);
});

test('opens a saved version on its first change and walks its changes inside the text', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  const lines = Array.from({ length: 240 }, (_, index) => `Ligne ${index + 1} du document.`);
  const rewritten = [...lines];
  rewritten[149] = 'Ligne 150 réécrite.';
  rewritten[219] = 'Ligne 220 réécrite.';
  const original = { document, text: lines.join('\n') };
  const saved = { document: { ...document, revision: 2 }, text: rewritten.join('\n') };
  await mockApi([
    writingConfig(true),
    ...emptyAssistRoutes,
    { url: readUrl, method: 'GET', json: saved },
    {
      url: `${url}/history?offset=0`,
      method: 'GET',
      json: {
        revisions: [
          { number: 2, kind: 'edit', created_at: document.updated_at, restored_from: null },
          { number: 1, kind: 'create', created_at: document.created_at, restored_from: null },
        ],
        total: 2,
        page_size: 25,
      },
    },
    { url: `${url}?revision=1&representation=text`, method: 'GET', json: original },
    { url: `${url}?revision=2&representation=text`, method: 'GET', json: saved },
  ]);
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto(`${root}/${id}`);
  await page.getByRole('tab', { name: 'Historique', exact: true }).click();
  await page.getByRole('button', { name: /^Version 2\b/ }).click();
  const changes = page.getByRole('region', { name: 'Modifications de cette version', exact: true });
  const added = changes.locator('mark');
  await expect(added).toHaveText(['réécrite', 'réécrite']);
  await expect(changes.locator('del')).toHaveText(['du document', 'du document']);

  // A hundred and fifty lines down, the first change is what the text opens on.
  await expect(added.first()).toBeInViewport();
  await expect(added.last()).not.toBeInViewport();
  await expect(changes.getByRole('status')).toHaveText('Modification 1 sur 2');
  await expect(changes.locator('[aria-current]')).toHaveText('du documentréécrite');

  // Walking turns the text alone: the page, and the buttons under the pointer, stay put.
  const next = changes.getByRole('button', { name: 'Modification suivante', exact: true });
  const scrolled = () => page.evaluate(() => window.scrollY);
  const [at, place] = [await scrolled(), await next.boundingBox()];
  await next.click();
  await expect(changes.getByRole('status')).toHaveText('Modification 2 sur 2');
  await expect(added.last()).toBeInViewport();
  await expect(added.first()).not.toBeInViewport();
  expect(await scrolled()).toBe(at);
  expect(await next.boundingBox()).toEqual(place);
  // Past the last change, the first again; before the first, the last.
  await next.click();
  await expect(changes.getByRole('status')).toHaveText('Modification 1 sur 2');
  await expect(added.first()).toBeInViewport();
  await changes.getByRole('button', { name: 'Modification précédente', exact: true }).click();
  await expect(changes.getByRole('status')).toHaveText('Modification 2 sur 2');
  await expect(added.last()).toBeInViewport();
  expect(
    (await new AxeBuilder({ page }).include('main').analyze()).violations.filter(item =>
      ['critical', 'serious'].includes(item.impact ?? '')
    )
  ).toEqual([]);

  // On a phone the same text keeps its place in the page and its width.
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(changes.getByRole('status')).toBeVisible();
  expect(
    await page.evaluate(() => globalThis.document.documentElement.scrollWidth <= innerWidth)
  ).toBe(true);
  await page.screenshot({ path: test.info().outputPath('history-walk-phone.png') });
});

test('formats a Markdown selection without losing its words or saving rich text', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  let saved = '';
  await mockApi([
    writingConfig(true),
    ...emptyAssistRoutes,
    { url: readUrl, method: 'GET', json: { document, text: 'Un plan clair' } },
    {
      url,
      method: 'PUT',
      handler: async route => {
        const body: unknown = route.request().postDataJSON();
        expect(body).toMatchObject({ expected_revision: 1, text: 'Un **plan** clair' });
        saved = 'Un **plan** clair';
        await route.fulfill({ json: { document: { ...document, revision: 2 }, text: saved } });
      },
    },
  ]);
  await page.goto(`${root}/${id}`);
  const editor = page.getByRole('textbox', { name: 'Contenu' });
  await editor.focus();
  await editor.evaluate((field: HTMLTextAreaElement) => field.setSelectionRange(3, 7));
  await page
    .locator('summary')
    .filter({ hasText: /^Mise en forme$/ })
    .click();
  await page.getByRole('button', { name: 'Gras', exact: true }).click();
  await expect(editor).toBeFocused();
  await expect(editor).toHaveValue('Un **plan** clair');
  expect(
    await editor.evaluate((field: HTMLTextAreaElement) =>
      field.value.slice(field.selectionStart, field.selectionEnd)
    )
  ).toBe('plan');
  await expect.poll(() => saved).toBe('Un **plan** clair');
});

test('shows recorded per-request costs and the total of the whole document', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  await mockApi([
    writingConfig(true),
    ...emptyAssistRoutes,
    { url: readUrl, method: 'GET', json: { document, text: 'Des notes' } },
    {
      url: /\/api\/v1\/writing\/[^/]+\/assists\/usage(?:\?|$)/,
      method: 'GET',
      json: {
        total: 28,
        page_size: 25,
        measured: 27,
        pending: 0,
        totals: { tokens: 730, cost_eur: '0.024000' },
        items: [
          {
            id,
            state: 'cancelled',
            created_at: '2026-11-22T11:00:00Z',
            accounting_pending: false,
            usage: { tokens: 130, cost_eur: '0.004000' },
          },
          {
            id: '5a0af76a-bf82-4f7d-a3b4-ebded78ece48',
            state: 'unknown',
            created_at: '2026-11-22T10:00:00Z',
            accounting_pending: false,
            usage: null,
          },
        ],
      },
    },
  ]);
  await page.goto(`${root}/${id}`);
  const panel = page.getByRole('complementary', { name: 'LIA' });
  await expect(panel.getByText('730 tokens · 0,024000 €')).toBeVisible();
  await expect(panel.getByText('1 demande sans mesure')).toBeVisible();
  await panel.getByText('Consommation IA du document', { exact: true }).click();
  await expect(panel.getByText('130 tokens · 0,004000 €')).toBeVisible();
  await expect(panel.getByText('Consommation non mesurée')).toBeVisible();
});

test('says why LIA waits or refuses, keeps the focus on its button and never shows an old refusal as news', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  const refusals = [
    { status: 429, code: 'writing_review_quota' },
    { status: 409, code: 'writing_word_locked' },
  ];
  let asked = 0;
  await mockApi([
    writingConfig(true),
    ...emptyAssistRoutes.filter(route => route.url !== `${url}/assists`),
    // Yesterday's request ended on a refusal: history, not today's news.
    {
      url: `${url}/assists`,
      method: 'GET',
      json: [
        {
          id: 'c0a8a1d2-52a5-4a36-a9cb-0f6c0b1d7e11',
          state: 'failed',
          proposal_id: null,
          error_code: 'writing_assist_account_quota',
        },
      ],
    },
    { url: readUrl, method: 'GET', json: { document, text: 'Un texte à relire' } },
    {
      url,
      method: 'PUT',
      json: { document: { ...document, revision: 2 }, text: 'Un texte à relire encore' },
    },
    {
      url: `${url}/assists`,
      method: 'POST',
      handler: route => {
        const refusal = refusals[asked];
        asked += 1;
        return route.fulfill({
          status: refusal.status,
          json: { detail: { error_code: refusal.code } },
        });
      },
    },
  ]);
  await page.goto(`${root}/${id}`);
  const editor = page.getByRole('textbox', { name: 'Contenu' });
  await expect(editor).toHaveValue('Un texte à relire');
  const ask = page.getByRole('button', { name: 'Demander à LIA', exact: true });
  await page.getByRole('combobox', { name: 'Tâche' }).selectOption('proofread');
  await expect(ask).toBeEnabled();
  await expect(
    page.getByText('Le plafond de consommation de ton compte est atteint.', { exact: true })
  ).toHaveCount(0);
  await expect(
    page.getByText('LIA n’a pas pu publier la proposition.', { exact: true })
  ).toHaveCount(0);

  // While the latest words are not saved, the form says what it waits for.
  const waiting = page.getByText('LIA travaille sur la version enregistrée', { exact: false });
  await editor.fill('Un texte à relire encore');
  await expect(waiting).toBeVisible();
  await expect(ask).toBeDisabled();
  await expect(waiting).toHaveCount(0, { timeout: 20000 });
  await expect(ask).toBeEnabled();

  // A refusal names its reason, and the button that asked keeps the focus.
  await ask.focus();
  await page.keyboard.press('Enter');
  await expect(
    page
      .getByRole('alert')
      .filter({ hasText: 'Trop de propositions attendent une décision sur ce document.' })
  ).toBeVisible();
  await expect(ask).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(
    page.getByRole('alert').filter({ hasText: 'LIA ne peut pas réécrire ce paragraphe' })
  ).toBeVisible();
  await expect(ask).toBeFocused();
  expect(asked).toBe(2);
});

test('asks before leaving a draft whose save failed, and stays or leaves as answered', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr' });
  await mockApi([
    writingConfig(true),
    ...emptyAssistRoutes,
    { url: readUrl, method: 'GET', json: { document, text: 'Ouverture' } },
    { url, method: 'PUT', status: 500, json: { detail: 'unavailable' } },
    {
      url: /\/api\/v1\/writing\?[^#]*$/,
      method: 'GET',
      json: { documents: [], total: 0, page_size: 20 },
    },
  ]);
  await page.goto(`${root}/${id}`);
  const editor = page.getByRole('textbox', { name: 'Contenu' });
  await editor.fill('Un brouillon qui ne part pas');
  await expect(page.getByRole('button', { name: 'Réessayer', exact: true })).toBeVisible({
    timeout: 20000,
  });
  const back = page.getByRole('link', { name: 'Documents', exact: true });
  await back.click();
  const question = page.getByRole('alertdialog');
  await expect(question).toContainText(
    'Ton brouillon contient des modifications non enregistrées.'
  );
  await question.getByRole('button', { name: 'Continuer à éditer', exact: true }).click();
  await expect(question).toHaveCount(0);
  await expect(page).toHaveURL(new RegExp(`${root}/${id}$`));
  await expect(editor).toHaveValue('Un brouillon qui ne part pas');

  await back.click();
  await page
    .getByRole('alertdialog')
    .getByRole('button', { name: 'Quitter l’éditeur', exact: true })
    .click();
  await expect(page).toHaveURL(new RegExp(`${root}$`));
});
