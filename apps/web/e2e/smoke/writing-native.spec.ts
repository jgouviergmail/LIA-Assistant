import { execFileSync } from 'node:child_process';
import { writeFileSync } from 'node:fs';
import AxeBuilder from '@axe-core/playwright';
import { test, expect, type MockRoute } from '../fixtures';
import { writingConfig } from '../fixtures/app-config';
import { changeWalk, writingEmptyAssists } from '../fixtures/writing';
import { writingNativeFixture } from '../fixtures/writing-native';
import type { ApiNetworkGuard } from '../fixtures/api-network-guard';
import { installDevHmr } from '../fixtures/dev-hmr';
import { keepShot } from '../fixtures/evidence';
import type { Page } from '@playwright/test';
import type {
  WritingFigureCommand,
  WritingFigureReceipt,
  WritingHistoryPage,
  WritingSnapshot,
} from '../../src/types/writing';

interface ProbeParagraph {
  nodeId: string;
  text: string;
  bold: string;
  heading: string;
  alignment: string;
  /** The Word list instance the paragraph belongs to: empty or « 0 » when in none. */
  list: string;
}

const hmrOwners = new WeakMap<Page, () => void>();
async function ownNativeHmr(page: Page, baseURL: string | undefined, origin: string) {
  hmrOwners.set(page, await installDevHmr(page, baseURL, origin));
}

test.beforeEach(async ({ page }) => {
  page.on('pageerror', error => console.error('Native editor browser exception:', error.message));
  page.on('response', response => {
    if (response.status() >= 400 && new URL(response.url()).pathname.startsWith('/word/'))
      console.error('Native editor asset refused:', response.status(), response.url());
  });
});

test.afterEach(async ({ page }, info) => {
  hmrOwners.get(page)?.();
  hmrOwners.delete(page);
  if (info.status === info.expectedStatus || page.isClosed()) return;
  console.error(
    'Native editor failure state:',
    await page.evaluate(() => {
      const host = window.document.querySelector('.writing-native-host');
      return {
        isolated: crossOriginIsolated,
        host: host && {
          width: host.clientWidth,
          height: host.clientHeight,
          children: host.childElementCount,
        },
        alerts: [...window.document.querySelectorAll('[role="alert"]')].map(x => x.textContent),
      };
    })
  );
});
function probe(raw: Uint8Array) {
  const lines = execFileSync('python3', ['fixtures/writing-native-probe.py'], {
    input: raw,
    encoding: 'utf8',
  })
    .replace(/\n$/, '')
    .split('\n');
  const counts = lines.shift()!.split('\t').map(Number);
  if (counts.length !== 7 || !counts.every(Number.isSafeInteger))
    throw new Error('Invalid Office inventory');
  const paragraphs: ProbeParagraph[] = lines.map(line => {
    const [nodeId, text, bold = '', heading = '', alignment = '', list = ''] = line.split('\t');
    if (!/^[\da-f]{8}$/i.test(nodeId)) throw new Error('Missing native paragraph identity');
    return {
      nodeId,
      text: Buffer.from(text, 'base64').toString('utf8'),
      bold: Buffer.from(bold, 'base64').toString('utf8'),
      heading,
      alignment,
      list,
    };
  });
  return {
    tables: counts[0],
    images: counts[1],
    bookmarks: counts[2],
    behind: counts[3],
    drawings: counts[4],
    width: counts[5],
    height: counts[6],
    paragraphs,
  };
}

function nativeRoutes(
  guard: ApiNetworkGuard,
  baseURL: string | undefined,
  file = writingNativeFixture.native_editor.file_base64,
  nativeRevisions = false
) {
  if (!baseURL) throw new Error('Native Word qualification requires the app origin');
  const id = writingNativeFixture.document.id;
  const url = `**/api/v1/writing/${id}`;
  let snapshot: WritingSnapshot = {
    ...writingNativeFixture,
    has_native_revisions: nativeRevisions,
    native_editor: { ...writingNativeFixture.native_editor, file_base64: file },
  };
  const writes: ReturnType<typeof probe>[] = [];
  /** Each package written, as the browser sent it. */
  const packages: Uint8Array[] = [];
  const versions = new Map([[1, snapshot]]);
  const receive = guard.captureMultipartUpload({
    upstream: new URL(baseURL).origin,
    pathname: `/api/v1/writing/${id}/native`,
    method: 'PUT',
    respond: async upload => {
      const file = upload.parts.find(part => part.kind === 'file' && part.name === 'file');
      if (!file || file.kind !== 'file') throw new Error('Expected a native package');
      const raw = file.bytes;
      expect(Array.from(raw.slice(0, 4)), 'Uploaded DOCX starts with a ZIP header').toEqual([
        80, 75, 3, 4,
      ]);
      const result = probe(raw);
      writes.push(result);
      packages.push(raw);
      const revision = snapshot.document.revision + 1;
      const blocks = result.paragraphs.map((p, id) => ({
        id,
        text: p.text,
        editable: true,
        heading: null,
      }));
      snapshot = {
        ...snapshot,
        document: { ...snapshot.document, revision },
        text: blocks.map(b => b.text).join('\n'),
        word_blocks: blocks,
        native_editor: {
          revision,
          file_base64: raw.toString('base64'),
          anchors: result.paragraphs.map((p, id) => ({
            node_id: p.nodeId.toUpperCase(),
            block_id: id,
            start: 0,
            end: p.text.length,
          })),
        },
      };
      versions.set(revision, snapshot);
      return { ...snapshot, native_editor: { ...snapshot.native_editor, file_base64: undefined } };
    },
  });
  const routes: MockRoute[] = [
    writingConfig(true, true),
    ...writingEmptyAssists(url),
    {
      url: new RegExp(`/api/v1/writing/${id}(?:\\?[^#]*)?$`),
      method: 'GET',
      handler: route => {
        const revision = new URL(route.request().url()).searchParams.get('revision');
        return route.fulfill({ json: revision ? versions.get(Number(revision)) : snapshot });
      },
    },
    {
      url: `${url}/native`,
      method: 'PUT',
      // Preserve native multipart bytes; WebKit's interception projection omits file data.
      handler: route => route.continue(),
    },
    {
      url: `${url}/history*`,
      method: 'GET',
      handler: route => {
        const history: WritingHistoryPage = {
          revisions: Array.from(versions.keys())
            .reverse()
            .map(number => ({
              number,
              kind: number === 1 ? 'import' : 'edit',
              created_at: '2026-11-23T10:00:00Z',
              restored_from: null,
            })),
          total: versions.size,
          page_size: 20,
        };
        return route.fulfill({ json: history });
      },
    },
    {
      url: `${url}/restore`,
      method: 'POST',
      handler: route => {
        const command: unknown = route.request().postDataJSON();
        if (
          !command ||
          typeof command !== 'object' ||
          !('source_revision' in command) ||
          typeof command.source_revision !== 'number'
        )
          throw new Error('Invalid restore');
        const source = versions.get(command.source_revision);
        if (!source?.native_editor) throw new Error('Missing immutable native revision');
        const revision = snapshot.document.revision + 1;
        snapshot = {
          ...source,
          document: { ...source.document, revision },
          native_editor: { ...source.native_editor, revision },
        };
        versions.set(revision, snapshot);
        return route.fulfill({ json: { ...snapshot, native_editor: undefined } });
      },
    },
  ];
  return { routes, writes, packages, id, origin: receive.origin, receive };
}

/** The links a written package states, by the independent OOXML oracle. */
function hyperlinks(raw: Uint8Array): { target: string; text: string }[] {
  return execFileSync('python3', ['fixtures/writing-native-probe.py', '--hyperlinks'], {
    input: raw,
    encoding: 'utf8',
  })
    .split('\n')
    .filter(Boolean)
    .map(line => {
      const [target, text = ''] = line.split('\t');
      return {
        target: Buffer.from(target, 'base64').toString('utf8'),
        text: Buffer.from(text, 'base64').toString('utf8'),
      };
    });
}

test('edits bookmarked Word text with a real caret, retains native Undo after saving and keeps zoom out of history', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  test.setTimeout(120_000);
  await authenticate({ language: 'fr' });
  const { routes, writes, id, origin } = nativeRoutes(apiNetworkGuard, baseURL);
  await ownNativeHmr(page, baseURL, origin);
  await mockApi(routes);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  const body = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await expect(body).toBeVisible({ timeout: 60000 });
  await page.waitForTimeout(6000);
  expect(writes).toHaveLength(0);
  const originalField = await body.elementHandle();
  const paper = page.locator('[data-page-index="0"]').first();
  const box = await paper.boundingBox();
  expect(box).not.toBeNull();
  const firstText = paper.getByText('Editable bookmarked paragraph', { exact: true }).first();
  const textBox = await firstText.boundingBox();
  expect(textBox).not.toBeNull();
  await page.mouse.click(textBox!.x + 1, textBox!.y + textBox!.height / 2);
  if (process.env.WRITING_VISUAL_PROBE === '1') {
    await page.waitForTimeout(300);
    console.log(
      'Native visual measures:',
      await page.evaluate(() => {
        const host = window.document.querySelector('.writing-native-host')!.getBoundingClientRect();
        const paper = window.document
          .querySelector('[data-page-index="0"]')!
          .getBoundingClientRect();
        const caret = window.document
          .querySelector('.sd-v2-local-selection-caret')
          ?.getBoundingClientRect();
        return {
          centerDelta: paper.x + paper.width / 2 - host.x - host.width / 2,
          caretWidth: caret?.width,
          safeCenter: CSS.supports('justify-content', 'safe center'),
        };
      })
    );
    await page.screenshot({ path: test.info().outputPath('native-desktop-paper.png') });
  }
  // One real keystroke has one undo boundary on every engine. A slow multi-key
  // sequence can legitimately create several native history groups.
  await page.keyboard.type('X');
  await expect.poll(() => writes.length, { timeout: 20000 }).toBe(1);
  expect(writes[0].paragraphs[0].text).toBe('XEditable bookmarked paragraph');
  expect(writes[0].bookmarks).toBe(1);
  expect(writes[0].behind).toBe(1);
  expect(writes[0].tables).toBe(1);
  expect(writes[0].images).toBe(1);
  expect(await originalField!.evaluate(node => node.isConnected)).toBe(true);
  await page.keyboard.press('Control+z');
  await expect.poll(() => writes.length, { timeout: 20000 }).toBe(2);
  expect(writes[1].paragraphs[0].text).toBe('Editable bookmarked paragraph');
  await page.mouse.move(box!.x + 150, box!.y + 150);
  const zoom = page.getByRole('combobox', { name: 'Zoom du document' });
  const before = Number(await zoom.inputValue());
  await page.keyboard.down('Control');
  await page.mouse.wheel(0, -100);
  await page.keyboard.up('Control');
  await expect.poll(async () => Number(await zoom.inputValue())).toBeGreaterThan(before);
  await page.waitForTimeout(6000);
  expect(writes).toHaveLength(2);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.evaluate(() => scrollTo(0, 1000));
  const dock = page.getByRole('navigation', { name: 'Outils du document' });
  await dock.getByRole('button', { name: 'Format', exact: true }).click();
  const panel = page.getByRole('dialog', { name: 'Format', exact: true });
  await expect(panel).toBeVisible();
  const header = await page.locator('.lia-dashboard-header').boundingBox();
  expect((await panel.boundingBox())!.y).toBeCloseTo(header!.height, 0);
  // Two lines of commands, the rest a scroll away (owner, 2026-12-05): the history and the zoom,
  // then the first commands; the panel no longer takes the text's room above the keyboard.
  const lines = panel.locator('[data-format-lines]');
  const shown = await lines.evaluate(node => ({
    height: node.clientHeight,
    scrolls: node.scrollHeight > node.clientHeight,
    overflow: getComputedStyle(node).overflowY,
  }));
  expect(shown).toEqual({ height: 100, scrolls: true, overflow: 'auto' });
  expect((await panel.boundingBox())!.height).toBeLessThan(200);
  await page.mouse.click(190, 680);
  await expect(panel).toBeVisible();
  await panel.getByRole('button', { name: 'Fermer', exact: true }).click();
  await expect(panel).toBeHidden();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: test.info().outputPath('native-mobile-paper.png') });
  const scan = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa']).analyze();
  expect(scan.violations).toEqual([]);
});

test('formats only the selected text and paragraph in a native document', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  test.setTimeout(120_000);
  await authenticate({ language: 'fr' });
  const { routes, writes, id, origin } = nativeRoutes(apiNetworkGuard, baseURL);
  await ownNativeHmr(page, baseURL, origin);
  await mockApi(routes);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  const body = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await expect(body).toBeVisible({ timeout: 60000 });
  await body.click({ position: { x: 110, y: 110 } });
  await page.keyboard.press('Control+Home');
  await page.keyboard.press('Control+Shift+ArrowRight');
  await expect(page.locator('[data-selection-assist-ui][role="toolbar"]')).toHaveCount(0);
  await page
    .locator('summary')
    .filter({ hasText: /^Mise en forme$/ })
    .click();
  await page.getByRole('button', { name: 'Gras', exact: true }).click();
  await page.getByRole('button', { name: 'Enregistrer maintenant', exact: true }).click();
  await expect.poll(() => writes.length, { timeout: 20000 }).toBe(1);
  expect(writes[0].paragraphs[0].bold.trim()).toBe('Editable');
  await page.getByRole('combobox', { name: 'Titre de section', exact: true }).selectOption('2');
  await page.getByRole('button', { name: 'Centrer', exact: true }).click();
  await page.getByRole('button', { name: 'Enregistrer maintenant', exact: true }).click();
  await expect
    .poll(() => writes.at(-1)?.paragraphs[0].heading, { timeout: 20000 })
    .toBe('Heading2');
  expect(writes.at(-1)?.paragraphs[0].alignment).toBe('center');
  expect(writes.at(-1)?.paragraphs[1].heading).not.toBe('Heading2');

  // A bulleted list on the paragraph, then out of it: a real Word list, saved, then gone.
  const inList = (paragraph?: ProbeParagraph) => !['', '0'].includes(paragraph?.list ?? '');
  const bullets = page.getByRole('button', { name: 'Liste à puces', exact: true });
  await bullets.click();
  await expect(bullets).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('alert').filter({ hasText: /./ })).toHaveCount(0);
  await page.getByRole('button', { name: 'Enregistrer maintenant', exact: true }).click();
  await expect.poll(() => inList(writes.at(-1)?.paragraphs[0]), { timeout: 20000 }).toBe(true);
  expect(inList(writes.at(-1)?.paragraphs[1])).toBe(false);
  await bullets.click();
  await expect(bullets).toHaveAttribute('aria-pressed', 'false');
  await page.getByRole('button', { name: 'Enregistrer maintenant', exact: true }).click();
  await expect.poll(() => inList(writes.at(-1)?.paragraphs[0]), { timeout: 20000 }).toBe(false);
});

test('shows a version whose link the engine cannot mark on its formatted page, outlined', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  // Owner request 2026-12-04: the history shows the formatted page with its changes, even when
  // only the formatting changed, and never the words beside it. A link is a change the engine
  // cannot write as a revision (measured on 2.40, like a table or a picture; a heading and an
  // alignment are revisions there): its paragraph is outlined on the saved page.
  test.setTimeout(180_000);
  await authenticate({ language: 'fr' });
  const { routes, writes, packages, id, origin } = nativeRoutes(apiNetworkGuard, baseURL);
  await ownNativeHmr(page, baseURL, origin);
  await mockApi(routes);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  const body = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await expect(body).toBeVisible({ timeout: 60000 });
  await body.click({ position: { x: 110, y: 110 } });
  await page.keyboard.press('Control+Home');
  await page.keyboard.press('Control+Shift+ArrowRight');
  await page
    .locator('summary')
    .filter({ hasText: /^Mise en forme$/ })
    .click();
  await page.getByRole('button', { name: 'Lien', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Ajouter un lien' });
  await dialog.getByRole('textbox', { name: 'Adresse' }).fill('example.org/plan');
  await dialog.getByRole('button', { name: 'Ajouter le lien', exact: true }).click();
  await page.getByRole('button', { name: 'Enregistrer maintenant', exact: true }).click();
  await expect.poll(() => writes.length, { timeout: 20000 }).toBe(1);
  expect(hyperlinks(packages[0]).map(entry => entry.target)).toEqual(['https://example.org/plan']);

  await page.getByRole('tab', { name: 'Historique', exact: true }).click();
  const second = page.getByRole('button', { name: /^Version 2 ·/ });
  await second.click();
  const changes = page.getByRole('region', { name: 'Modifications de cette version', exact: true });
  const walk = changeWalk(changes);
  await expect(walk).toHaveText('Modification 1 sur 1', { timeout: 60000 });
  await expect(
    changes.getByText(
      'Les paragraphes modifiés sont signalés en orange dans la marge, les paragraphes ajoutés en vert.'
    )
  ).toBeVisible();
  const outlined = changes.locator('.writing-version-changed');
  await expect(outlined.first()).toBeVisible();
  await expect(outlined.first()).toContainText('Editable bookmarked paragraph');
  // The page alone: never the words of the version told beside it.
  await expect(changes.getByRole('group', { name: 'Contenu', exact: true })).toHaveCount(0);
  await expect(changes.getByRole('document', { name: 'Version 2', exact: true })).toBeVisible();
  await keepShot(page, 'history-word-heading-outlined.png');
  const scan = await new AxeBuilder({ page }).include('main').analyze();
  expect(
    scan.violations.filter(item => ['critical', 'serious'].includes(item.impact ?? ''))
  ).toEqual([]);

  // Version 1 is read, then version 2 again: shown at once, still outlined.
  await page.getByRole('button', { name: /^Version 1 ·/ }).click();
  await expect(
    page.getByRole('region', { name: 'Modifications de cette version', exact: true })
  ).toHaveCount(1);
  await second.click();
  await expect(walk).toHaveText('Modification 1 sur 1', { timeout: 2000 });
  await expect(outlined.first()).toBeVisible();
});

test('links the selected words of a native document, then takes the link off, its words kept', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  // Owner request 2026-12-03: « Lien » in the Word formatting bar.
  test.setTimeout(120_000);
  await authenticate({ language: 'fr' });
  const { routes, writes, packages, id, origin } = nativeRoutes(apiNetworkGuard, baseURL);
  await ownNativeHmr(page, baseURL, origin);
  await mockApi(routes);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  const body = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await expect(body).toBeVisible({ timeout: 60000 });
  await body.click({ position: { x: 110, y: 110 } });
  await page.keyboard.press('Control+Home');
  await page.keyboard.press('Control+Shift+ArrowRight');
  await page
    .locator('summary')
    .filter({ hasText: /^Mise en forme$/ })
    .click();
  const link = page.getByRole('button', { name: 'Lien', exact: true });
  await expect(link).toHaveAttribute('aria-pressed', 'false');
  await link.click();

  const dialog = page.getByRole('dialog', { name: 'Ajouter un lien' });
  await expect(dialog).toBeVisible();
  // The selection is the words: none are asked.
  await expect(dialog.getByRole('textbox', { name: 'Mots du lien' })).toHaveCount(0);
  await dialog.getByRole('textbox', { name: 'Adresse' }).fill('example.org/plan');
  await keepShot(page, 'word-link-dialog-1440.png');
  await dialog.getByRole('button', { name: 'Ajouter le lien', exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(link).toHaveAttribute('aria-pressed', 'true');
  await keepShot(page, 'word-link-pressed-1440.png');
  await page.getByRole('button', { name: 'Enregistrer maintenant', exact: true }).click();
  await expect.poll(() => writes.length, { timeout: 20000 }).toBe(1);
  const linked = hyperlinks(packages[0]);
  expect(linked.map(entry => entry.target)).toEqual(['https://example.org/plan']);
  expect(linked[0].text.trim()).toBe('Editable');

  // On the link, the same button changes it or takes it off; its words stay.
  await link.click();
  const edit = page.getByRole('dialog', { name: 'Modifier le lien' });
  await expect(edit.getByRole('textbox', { name: 'Adresse' })).toHaveValue(
    'https://example.org/plan'
  );
  await edit.getByRole('button', { name: 'Retirer le lien', exact: true }).click();
  await expect(edit).toBeHidden();
  await expect(link).toHaveAttribute('aria-pressed', 'false');
  await page.getByRole('button', { name: 'Enregistrer maintenant', exact: true }).click();
  await expect.poll(() => writes.length, { timeout: 20000 }).toBe(2);
  expect(hyperlinks(packages[1])).toEqual([]);
  expect(writes[1].paragraphs[0].text).toBe(writes[0].paragraphs[0].text);
});

test('inserts tables and pasted pictures and saves landscape paper without flattening the native document', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  test.setTimeout(120_000);
  await authenticate({ language: 'fr' });
  const { routes, writes, id, origin } = nativeRoutes(apiNetworkGuard, baseURL);
  await ownNativeHmr(page, baseURL, origin);
  await mockApi(routes);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  const body = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await expect(body).toBeVisible({ timeout: 60000 });
  await body.click({ position: { x: 110, y: 110 } });
  await page.keyboard.press('Control+Home');
  // The document's own commands continue the formatting tools, each as an icon.
  await page
    .locator('summary')
    .filter({ hasText: /^Mise en forme$/ })
    .click();
  await page.getByRole('button', { name: 'Insérer un tableau', exact: true }).click();
  const insert = page.getByRole('button', { name: 'Insérer', exact: true });
  await expect(insert).not.toHaveAttribute('aria-disabled', 'true');
  await insert.click();
  await expect.poll(() => writes.at(-1)?.tables, { timeout: 20000 }).toBe(2);

  const picture = execFileSync(
    'python3',
    [
      '-c',
      'import sys,io,zipfile; z=zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read())); sys.stdout.buffer.write(z.read(next(n for n in z.namelist() if n.startswith("word/media/"))))',
    ],
    { input: Buffer.from(writingNativeFixture.native_editor.file_base64, 'base64') }
  );
  await page.locator('input[type="file"][accept^="image/png"]').setInputFiles({
    name: 'pasted.png',
    mimeType: 'image/png',
    buffer: picture,
  });
  await expect.poll(() => writes.at(-1)?.drawings, { timeout: 20000 }).toBe(2);
  const pasted = await body.evaluate((element, encoded) => {
    const data = new DataTransfer();
    data.items.add(
      new File([Uint8Array.from(atob(encoded), char => char.charCodeAt(0))], 'clipboard.png', {
        type: 'image/png',
      })
    );
    const event = new ClipboardEvent('paste', {
      clipboardData: data,
      bubbles: true,
      cancelable: true,
    });
    // Gecko clears files on synthetic ClipboardEvent construction. Supply the same
    // event payload the browser provides on a real paste, without replacing the handler.
    if (!event.clipboardData?.files.length)
      Object.defineProperty(event, 'clipboardData', { value: data });
    return !element.dispatchEvent(event);
  }, picture.toString('base64'));
  expect(pasted).toBe(true);
  await expect.poll(() => writes.at(-1)?.drawings, { timeout: 20000 }).toBe(3);
  const layout = page.getByRole('group', { name: 'Mise en page' });
  const portrait = layout.getByRole('button', { name: 'Portrait', exact: true });
  const landscape = layout.getByRole('button', { name: 'Paysage', exact: true });
  // The icons say how the pages stand, read from the pages themselves.
  await expect(portrait).toHaveAttribute('aria-pressed', 'true');
  await expect(landscape).toHaveAttribute('aria-pressed', 'false');
  await landscape.click();
  await expect(landscape).toHaveAttribute('aria-pressed', 'true', { timeout: 20000 });
  await expect(portrait).toHaveAttribute('aria-pressed', 'false');
  await expect
    .poll(() => (writes.at(-1)?.width ?? 0) > (writes.at(-1)?.height ?? 0), { timeout: 20000 })
    .toBe(true);
  // An Undo turns the pages back, and the icons follow the pages, not the command.
  await page.getByRole('button', { name: 'Annuler la dernière modification' }).click();
  await expect(portrait).toHaveAttribute('aria-pressed', 'true', { timeout: 20000 });
  await page.getByRole('button', { name: 'Rétablir la dernière modification' }).click();
  await expect(landscape).toHaveAttribute('aria-pressed', 'true', { timeout: 20000 });
  expect(writes.at(-1)?.tables).toBe(2);
  expect(writes.at(-1)?.bookmarks).toBe(1);
  expect(writes.at(-1)?.behind).toBe(1);
});

test('restores an immutable native revision while history is open and edits the restored paper', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  test.setTimeout(120_000);
  await authenticate({ language: 'fr' });
  const { routes, writes, id, origin } = nativeRoutes(apiNetworkGuard, baseURL);
  await ownNativeHmr(page, baseURL, origin);
  await mockApi(routes);
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  const body = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await expect(body).toBeVisible({ timeout: 60000 });
  // In the middle of the text's column: at 1280×720 the companion, fixed at the window's
  // bottom-left, covers the page's left edge (measured 2026-12-05 once the content's name joined
  // the zoom's row and the page rose by its line). The click only gives the editor the keyboard.
  await body.click({ position: { x: 360, y: 110 } });
  await page.keyboard.press('Control+Home');
  await page.keyboard.type('SAVED ');
  await expect.poll(() => writes.length, { timeout: 20000 }).toBe(1);
  await page.getByRole('tab', { name: 'Historique', exact: true }).click();
  await page.getByRole('button', { name: /^Version 1 ·/ }).click();
  const restore = page.getByRole('button', { name: 'Restaurer cette version', exact: true });
  await expect(restore).toBeVisible();
  await restore.click();
  await expect(page.getByRole('button', { name: /^Version 3 ·/ })).toBeVisible();
  await page.getByRole('tab', { name: 'Éditer', exact: true }).click();
  await expect(body).toBeVisible({ timeout: 60000 });
  await body.click({ position: { x: 360, y: 110 } });
  await page.keyboard.press('Control+Home');
  await page.keyboard.type('RESTORED ');
  await expect.poll(() => writes.length, { timeout: 20000 }).toBe(2);
  expect(writes[1].paragraphs[0].text).toBe('RESTORED Editable bookmarked paragraph');
  expect(writes[1].behind).toBe(1);
  expect(writes[1].tables).toBe(1);
  await page.getByRole('tab', { name: 'Historique', exact: true }).click();
  await page.getByRole('button', { name: /^Version 2 ·/ }).click();
  const after = page.getByRole('region', { name: 'Modifications de cette version', exact: true });
  await expect(after).toContainText('SAVED Editable bookmarked paragraph');
  await expect(after).not.toContainText('RESTORED');
});

test('sends the exact native selection to LIA and can explicitly target the whole document', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  test.setTimeout(120_000);
  await authenticate({ language: 'fr' });
  const { routes, writes, id, origin } = nativeRoutes(apiNetworkGuard, baseURL);
  await ownNativeHmr(page, baseURL, origin);
  const commands: unknown[] = [];
  await mockApi([
    ...routes,
    {
      url: `**/api/v1/writing/${id}/assists`,
      method: 'POST',
      handler: async route => {
        commands.push(route.request().postDataJSON());
        await route.fulfill({
          json: {
            id: `controlled-${commands.length}`,
            state: 'cancelled',
            proposal_id: null,
            error_code: null,
          },
        });
      },
    },
  ]);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  const body = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await expect(body).toBeVisible({ timeout: 60000 });
  await body.click({ position: { x: 110, y: 110 } });
  await page.keyboard.press('Control+Home');
  await page.keyboard.press('Control+ArrowDown');
  await page.keyboard.down('Shift');
  for (let index = 0; index < 'Paragraph'.length; index++) await page.keyboard.press('ArrowRight');
  await page.keyboard.up('Shift');
  const scope = page.getByRole('combobox', { name: 'Passage', exact: true });
  await expect(scope).toHaveValue('selection');
  await page
    .getByRole('textbox', { name: 'Consignes, ton ou langue', exact: true })
    .fill('Reformule ce passage.');
  const ask = page.getByRole('button', { name: 'Demander à LIA', exact: true });
  await ask.click();
  await expect.poll(() => commands.length).toBe(1);
  expect(commands[0]).toMatchObject({
    expected_revision: 1,
    operation: 'custom',
    instructions: 'Reformule ce passage.',
    scope: { block_id: 1, start: 0, end: 9 },
  });
  await scope.selectOption('document');
  await ask.click();
  await expect.poll(() => commands.length).toBe(2);
  expect(commands[1]).toMatchObject({ expected_revision: 1, scope: {} });
  expect(writes).toHaveLength(0);
});

test('binds a newly typed native paragraph to LIA after its own save without replacing the editor', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  test.setTimeout(120_000);
  await authenticate({ language: 'fr' });
  const { routes, writes, receive, id, origin } = nativeRoutes(apiNetworkGuard, baseURL);
  await ownNativeHmr(page, baseURL, origin);
  const commands: unknown[] = [];
  await mockApi([
    ...routes,
    {
      url: `**/api/v1/writing/${id}/assists`,
      method: 'POST',
      handler: route => {
        commands.push(route.request().postDataJSON());
        return route.fulfill({
          json: {
            id: 'controlled-new-paragraph',
            state: 'cancelled',
            proposal_id: null,
            error_code: null,
          },
        });
      },
    },
  ]);
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  const body = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await expect(body).toBeVisible({ timeout: 60000 });
  const field = await body.elementHandle();
  await body.click({ position: { x: 110, y: 110 } });
  await page.keyboard.press('Control+Home');
  await page.keyboard.press('End');
  await page.keyboard.press('Enter');
  await page.keyboard.type('PROOF');
  await expect.poll(() => writes.length, { timeout: 20000 }).toBe(1);
  expect(writes[0].paragraphs[1].text).toBe('PROOF');
  const received = receive.uploads[0].parts.find(part => part.kind === 'file');
  if (!received || received.kind !== 'file') throw new Error('Expected a native package');
  writeFileSync(test.info().outputPath('native-new-paragraph.docx'), received.bytes);
  expect(await field!.evaluate(node => node.isConnected)).toBe(true);
  await page.keyboard.press('Home');
  await page.keyboard.press('Shift+End');
  await expect(page.getByRole('combobox', { name: 'Passage', exact: true })).toHaveValue(
    'selection'
  );
  await page
    .getByRole('textbox', { name: 'Consignes, ton ou langue', exact: true })
    .fill('Corrige.');
  await page.getByRole('button', { name: 'Demander à LIA', exact: true }).click();
  await expect.poll(() => commands.length).toBe(1);
  expect(commands[0]).toMatchObject({
    expected_revision: 2,
    scope: { block_id: 1, start: 0, end: 5 },
  });
});

test('retains existing Word insertions and deletions after a native manual edit', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  test.setTimeout(120_000);
  const tracked = execFileSync(
    'python3',
    ['fixtures/writing-native-probe.py', '--tracked-source'],
    {
      input: Buffer.from(writingNativeFixture.native_editor.file_base64, 'base64'),
    }
  );
  const { routes, writes, receive, id, origin } = nativeRoutes(
    apiNetworkGuard,
    baseURL,
    tracked.toString('base64'),
    true
  );
  await ownNativeHmr(page, baseURL, origin);
  await authenticate({ language: 'fr' });
  await mockApi(routes);
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  const body = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await expect(body).toBeVisible({ timeout: 60000 });
  await body.click({ position: { x: 110, y: 110 } });
  await page.keyboard.press('Control+Home');
  await page.keyboard.type('X');
  await expect.poll(() => writes.length, { timeout: 20000 }).toBe(1);
  const file = receive.uploads[0].parts.find(part => part.kind === 'file');
  if (!file || file.kind !== 'file') throw new Error('Expected a received native package');
  const [inserted, deleted, removed] = execFileSync(
    'python3',
    ['fixtures/writing-native-probe.py', '--tracked-counts'],
    { input: file.bytes, encoding: 'utf8' }
  )
    .replace(/\n$/, '')
    .split('\t');
  expect(Number(inserted)).toBeGreaterThanOrEqual(1);
  expect(Number(deleted)).toBe(1);
  expect(Buffer.from(removed, 'base64').toString('utf8')).toBe('Previously removed');
  expect(writes[0].bookmarks).toBe(1);
  expect(writes[0].behind).toBe(1);
});

test('does not fetch an external picture when opening an imported Word document', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  const source = execFileSync(
    'python3',
    ['fixtures/writing-native-probe.py', '--external-picture'],
    {
      input: Buffer.from(writingNativeFixture.native_editor.file_base64, 'base64'),
    }
  );
  const { routes, id, origin } = nativeRoutes(apiNetworkGuard, baseURL, source.toString('base64'));
  await ownNativeHmr(page, baseURL, origin);
  await authenticate({ language: 'fr' });
  await mockApi(routes);
  const requests: string[] = [];
  await page.route('https://doc-image.example.invalid/**', async route => {
    requests.push(route.request().url());
    await route.abort();
  });
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  await expect(page.getByRole('textbox', { name: 'Contenu', exact: true })).toBeVisible({
    timeout: 60000,
  });
  await page.waitForTimeout(2000);
  expect(requests).toEqual([]);
});

test('scrolls with one finger and pinches the paper without changing browser scale or document history', async ({
  page,
  context,
  browserName,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  test.skip(
    browserName !== 'chromium',
    'Real multi-touch injection uses the Chromium input protocol.'
  );
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 390, height: 844 });
  const input = await context.newCDPSession(page);
  await input.send('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 2 });
  await authenticate({ language: 'fr' });
  const { routes, writes, id, origin } = nativeRoutes(apiNetworkGuard, baseURL);
  await ownNativeHmr(page, baseURL, origin);
  await mockApi(routes);
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  await expect(page.getByRole('textbox', { name: 'Contenu', exact: true })).toBeVisible({
    timeout: 60000,
  });
  const start = await page.evaluate(() => scrollY);
  await input.send('Input.dispatchTouchEvent', {
    type: 'touchStart',
    touchPoints: [{ id: 1, x: 190, y: 650 }],
  });
  for (const y of [620, 580, 530, 470, 410]) {
    await input.send('Input.dispatchTouchEvent', {
      type: 'touchMove',
      touchPoints: [{ id: 1, x: 190, y }],
    });
    await page.waitForTimeout(16);
  }
  await input.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(start);
  const dock = page.getByRole('navigation', { name: 'Outils du document' });
  await dock.getByRole('button', { name: 'Format', exact: true }).click();
  const panel = page.getByRole('dialog', { name: 'Format', exact: true });
  const zoom = panel.getByRole('combobox', { name: 'Zoom du document' });
  const before = Number(await zoom.inputValue());
  await panel.getByRole('button', { name: 'Fermer', exact: true }).click();
  // The pinch is centred on a painted line: that line is what must stay under the fingers.
  const line = await page.evaluate(() => {
    const host = window.document.querySelector('.writing-native-host');
    if (!host) return null;
    const walker = window.document.createTreeWalker(host, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const match = /^Paragraph \d+\./.exec(node.textContent ?? '');
      const box = node.parentElement?.getBoundingClientRect();
      if (match && box && box.top > 320 && box.top < 560) return match[0];
    }
    return null;
  });
  if (!line) throw new Error('No painted line to pinch on');
  // The finger's scroll may still be gliding: the line is measured once it has come to rest.
  const held = await reached(page, line);
  const centre = { x: Math.round(held.x + held.width / 2), y: Math.round(held.y) };
  await input.send('Input.dispatchTouchEvent', {
    type: 'touchStart',
    touchPoints: [
      { id: 1, x: centre.x - 50, y: centre.y },
      { id: 2, x: centre.x + 50, y: centre.y },
    ],
  });
  for (const spread of [10, 20, 30, 40]) {
    await input.send('Input.dispatchTouchEvent', {
      type: 'touchMove',
      touchPoints: [
        { id: 1, x: centre.x - 50 - spread, y: centre.y },
        { id: 2, x: centre.x + 50 + spread, y: centre.y },
      ],
    });
    await page.waitForTimeout(16);
  }
  await input.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  await dock.getByRole('button', { name: 'Format', exact: true }).click();
  await expect.poll(async () => Number(await zoom.inputValue())).toBeGreaterThan(before * 1.2);
  expect(await page.evaluate(() => visualViewport?.scale)).toBe(1);
  await expect
    .poll(
      async () => {
        const now = await painted(page, line);
        return Math.hypot(now.x + now.width / 2 - centre.x, now.y - centre.y);
      },
      { message: 'the pinched line stays under the fingers' }
    )
    .toBeLessThan(48);
  await page.waitForTimeout(6000);
  expect(writes).toHaveLength(0);
  await input.detach();
});

/** Where the pages paint a text of one line, as a mouse or a finger would find it. */
async function painted(page: Page, line: string, part = line) {
  const box = await page.evaluate(
    ([line, part]) => {
      const host = window.document.querySelector('.writing-native-host');
      if (!host) return null;
      const walker = window.document.createTreeWalker(host, NodeFilter.SHOW_TEXT);
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        const text = node.textContent ?? '';
        const at = text.indexOf(line);
        if (at < 0) continue;
        const from = text.indexOf(part, at);
        const range = window.document.createRange();
        range.setStart(node, from);
        range.setEnd(node, from + part.length);
        const rect = range.getBoundingClientRect();
        if (rect.width) return { x: rect.x, y: rect.y + rect.height / 2, width: rect.width };
      }
      return null;
    },
    [line, part] as const
  );
  if (!box) throw new Error(`The pages do not paint « ${line} »`);
  return box;
}

/** The same text once the pages have stopped moving, brought inside the viewport if needed. */
async function reached(page: Page, line: string, part = line) {
  const height = page.viewportSize()?.height ?? 900;
  let previous: { x: number; y: number; width: number } | null = null;
  for (let attempt = 0; attempt < 40; attempt++) {
    const box = await painted(page, line, part);
    const inside = box.y > 160 && box.y < height - 160;
    if (inside && previous && Math.abs(previous.y - box.y) < 0.5) return box;
    if (!inside) await page.mouse.wheel(0, box.y - height / 2);
    previous = box;
    await page.waitForTimeout(150);
  }
  throw new Error(`« ${line} » never settled inside the viewport`);
}

function scopeRecorder(id: string, scopes: unknown[]): MockRoute {
  return {
    url: `**/api/v1/writing/${id}/assists`,
    method: 'POST',
    handler: route => {
      const command: unknown = route.request().postDataJSON();
      if (!command || typeof command !== 'object' || !('scope' in command))
        throw new Error('Expected a scoped request');
      scopes.push(command.scope);
      return route.fulfill({
        json: {
          id: `controlled-${scopes.length}`,
          state: 'cancelled',
          proposal_id: null,
          error_code: null,
        },
      });
    },
  };
}

test('binds a selection across paragraphs, keeps the active block to its first one and says when whole cells cannot be sent', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  test.setTimeout(120_000);
  await authenticate({ language: 'fr' });
  const { routes, writes, id, origin } = nativeRoutes(apiNetworkGuard, baseURL);
  await ownNativeHmr(page, baseURL, origin);
  const scopes: unknown[] = [];
  await mockApi([...routes, scopeRecorder(id, scopes)]);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  const body = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await expect(body).toBeVisible({ timeout: 60000 });
  const scope = page.getByRole('combobox', { name: 'Passage', exact: true });
  const ask = page.getByRole('button', { name: 'Demander à LIA', exact: true });
  const refusal = page.getByText('LIA ne peut pas recevoir cette sélection', { exact: false });
  const sent = async () => {
    const count = scopes.length;
    await ask.click();
    await expect.poll(() => scopes.length).toBe(count + 1);
    return scopes[count];
  };
  await page
    .getByRole('textbox', { name: 'Consignes, ton ou langue', exact: true })
    .fill('Reformule.');

  // A whole paragraph taken through its end, then nine characters of the next one.
  await body.click({ position: { x: 110, y: 110 } });
  await page.keyboard.press('Control+Home');
  await page.keyboard.press('Control+ArrowDown');
  await page.keyboard.press('Control+Shift+ArrowDown');
  for (let index = 0; index < 'Paragraph'.length; index++)
    await page.keyboard.press('Shift+ArrowRight');
  await expect(scope).toHaveValue('selection');
  await expect(refusal).toHaveCount(0);
  expect(await sent()).toEqual({ block_id: 1, end_block_id: 2, start: 0, end: 9 });

  // « Paragraphe actif » is the paragraph the selection starts in, whatever it reaches.
  await scope.selectOption('section');
  expect(await sent()).toEqual({ block_id: 1, start: 0, end: 288 });

  // « Whole document » is kept through a later selection; the range dragged across two
  // paragraphs is then offered, and sent once chosen.
  await scope.selectOption('document');
  expect(await sent()).toEqual({});
  const first = await painted(page, 'Paragraph 1.');
  const second = await painted(page, 'Paragraph 2.');
  await page.mouse.move(first.x + 1, first.y);
  await page.mouse.down();
  await page.mouse.move(first.x + 30, first.y, { steps: 3 });
  await page.mouse.move(second.x + second.width, second.y, { steps: 8 });
  // The engine follows a drag as its moves arrive, never from the release (measured): end on a
  // last short move and let it catch up, or a loaded machine releases before it has.
  await page.mouse.move(second.x + second.width - 2, second.y, { steps: 4 });
  await page.waitForTimeout(400);
  await page.mouse.up();
  await expect(scope.locator('option[value="selection"]')).toBeEnabled();
  await expect(scope).toHaveValue('document');
  await scope.selectOption('selection');
  expect(await sent()).toMatchObject({ block_id: 1, end_block_id: 2, start: 0 });

  // Whole cells are no text range: said, and never sent as the range selected before them.
  await body.click({ position: { x: 110, y: 110 } });
  await page.keyboard.press('Control+End');
  const last = await reached(page, 'Last cell');
  const cell = await painted(page, 'A retained table');
  await page.mouse.move(cell.x + 4, cell.y);
  await page.mouse.down();
  await page.mouse.move(cell.x + 30, cell.y, { steps: 3 });
  await page.mouse.move(last.x + last.width - 2, last.y, { steps: 10 });
  await page.mouse.up();
  await expect(refusal).toBeVisible();
  await expect(scope).toHaveValue('document');
  await expect(scope.locator('option[value="selection"]')).toBeDisabled();

  // The text of one cell is a range again.
  await page.mouse.dblclick(last.x + 10, last.y);
  await expect(scope).toHaveValue('selection');
  await expect(refusal).toHaveCount(0);
  expect(await sent()).toEqual({ block_id: 44, start: 0, end: 4 });
  expect(writes).toHaveLength(0);
});

test('selects by touch: a long press takes the word, the finger draws whole words and a scroll leaves the selection alone', async ({
  page,
  context,
  browserName,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  test.skip(browserName !== 'chromium', 'Real touch injection uses the Chromium input protocol.');
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 390, height: 844 });
  const input = await context.newCDPSession(page);
  await input.send('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 2 });
  await authenticate({ language: 'fr' });
  const { routes, writes, id, origin } = nativeRoutes(apiNetworkGuard, baseURL);
  await ownNativeHmr(page, baseURL, origin);
  const scopes: unknown[] = [];
  await mockApi([...routes, scopeRecorder(id, scopes)]);
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  await expect(page.getByRole('textbox', { name: 'Contenu', exact: true })).toBeVisible({
    timeout: 60000,
  });
  const touch = (
    type: 'touchStart' | 'touchMove' | 'touchEnd',
    points: { x: number; y: number }[]
  ) =>
    input.send('Input.dispatchTouchEvent', {
      type,
      touchPoints: points.map((point, index) => ({
        id: index + 1,
        x: Math.round(point.x),
        y: Math.round(point.y),
      })),
    });
  const dock = page.getByRole('navigation', { name: 'Outils du document' });
  const panel = page.getByRole('dialog', { name: 'LIA', exact: true });
  /** What LIA is given for the selection as the phone panel shows it. */
  const sent = async () => {
    const count = scopes.length;
    await dock.getByRole('button', { name: 'LIA', exact: true }).click();
    await expect(panel.getByRole('combobox', { name: 'Passage', exact: true })).toHaveValue(
      'selection'
    );
    await panel
      .getByRole('textbox', { name: 'Consignes, ton ou langue', exact: true })
      .fill('Corrige.');
    await panel.getByRole('button', { name: 'Demander à LIA', exact: true }).click();
    await expect.poll(() => scopes.length).toBe(count + 1);
    await panel.getByRole('button', { name: 'Fermer', exact: true }).click();
    return scopes[count];
  };

  // A long press that does not move takes the word under the finger, and keeps it once lifted.
  const word = await painted(page, 'Paragraph 1.');
  const press = { x: word.x + 20, y: word.y };
  await touch('touchStart', [press]);
  await page.waitForTimeout(700);
  await touch('touchEnd', []);
  // The editor reads a range back from its own thread before the page knows it.
  await page.waitForTimeout(700);
  expect(await sent()).toEqual({ block_id: 1, start: 0, end: 9 });

  // Drawn from the middle of that word to the middle of a word of the next paragraph.
  const target = await painted(page, 'Paragraph 2. A document', 'document');
  const end = { x: target.x + target.width / 2, y: target.y };
  await touch('touchStart', [press]);
  await page.waitForTimeout(700);
  // A finger travels as a dense stream of positions and rests before it lifts: the editor
  // extends its range position by position, never from the lift itself.
  for (let step = 1; step <= 12; step++) {
    await touch('touchMove', [
      {
        x: press.x + ((end.x - press.x) * step) / 12,
        y: press.y + ((end.y - press.y) * step) / 12,
      },
    ]);
    await page.waitForTimeout(40);
  }
  await page.waitForTimeout(300);
  expect(await page.evaluate(() => scrollY), 'the page stays still under the finger').toBe(0);
  await touch('touchEnd', []);
  await page.waitForTimeout(700);
  const drawn = { block_id: 1, end_block_id: 2, start: 0, end: 23 };
  expect(await sent()).toEqual(drawn);

  // One finger that scrolls over the text moves the page, never the selection.
  await touch('touchStart', [{ x: press.x + 60, y: press.y + 200 }]);
  for (const travel of [20, 60, 120, 180]) {
    await touch('touchMove', [{ x: press.x + 60, y: press.y + 200 - travel }]);
    await page.waitForTimeout(16);
  }
  await touch('touchEnd', []);
  await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(0);
  await page.waitForTimeout(700);
  expect(await sent()).toEqual(drawn);
  expect(writes).toHaveLength(0);
  await input.detach();
});

/** The body's blocks in order, by the independent OOXML oracle. */
function bodyOutline(raw: Uint8Array) {
  const decode = (value: string) => Buffer.from(value, 'base64').toString('utf8');
  return execFileSync('python3', ['fixtures/writing-native-probe.py', '--body'], {
    input: raw,
    encoding: 'utf8',
  })
    .split('\n')
    .filter(Boolean)
    .map(line => {
      const [kind, pictures = '', described = '', text = ''] = line.split('\t');
      return {
        kind,
        pictures: Number(pictures),
        described: decode(described).split('\n').filter(Boolean),
        text: decode(text),
      };
    });
}

/** The picture the fixture document already holds: a real image a figure may deliver. */
function fixturePicture() {
  return execFileSync(
    'python3',
    [
      '-c',
      'import sys,io,zipfile; z=zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read())); sys.stdout.buffer.write(z.read(next(n for n in z.namelist() if n.startswith("word/media/"))))',
    ],
    { input: Buffer.from(writingNativeFixture.native_editor.file_base64, 'base64') }
  );
}

/** The figure routes of one document: every request kept, each receipt held until released. */
function figureRoutes(id: string) {
  const asked: WritingFigureCommand[] = [];
  const released = new Set<number>();
  const file = '5f0d1c7a-93b4-4a1e-8c55-2d6e7f809a1b';
  const receipt = (job: number): WritingFigureReceipt => {
    const command = asked[job - 1];
    const done = released.has(job);
    return {
      id: `job-${job}`,
      kind: command.kind,
      state: done ? 'ready' : 'running',
      figure: done
        ? { attachment_id: file, mime_type: 'image/png', alt: command.description }
        : null,
      error_code: null,
    };
  };
  const routes: MockRoute[] = [
    {
      url: `**/api/v1/writing/${id}/figures`,
      method: 'POST',
      handler: route => {
        asked.push(route.request().postDataJSON() as WritingFigureCommand);
        return route.fulfill({ status: 202, json: receipt(asked.length) });
      },
    },
    {
      url: new RegExp(`/api/v1/writing/${id}/figures/job-\\d+$`),
      method: 'GET',
      handler: route =>
        route.fulfill({ json: receipt(Number(route.request().url().split('-').pop())) }),
    },
    {
      url: `**/api/v1/attachments/${file}`,
      method: 'GET',
      handler: route => route.fulfill({ body: fixturePicture(), contentType: 'image/png' }),
    },
  ];
  return { routes, asked, release: (job: number) => released.add(job) };
}

test('draws an image where the caret stood when it was asked for, and a chart of the selected cells after their table', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  test.setTimeout(180_000);
  await authenticate({ language: 'fr' });
  const { routes, writes, packages, id, origin } = nativeRoutes(apiNetworkGuard, baseURL);
  await ownNativeHmr(page, baseURL, origin);
  const figures = figureRoutes(id);
  await mockApi([...routes, ...figures.routes]);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  const body = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await expect(body).toBeVisible({ timeout: 60000 });
  await page
    .locator('summary')
    .filter({ hasText: /^Mise en forme$/ })
    .click();

  // The caret stands at the start of the second paragraph when the image is asked for.
  const second = await reached(page, 'Paragraph 2.');
  await page.mouse.click(second.x + 1, second.y);
  const tableTool = page.getByRole('button', { name: 'Insérer un tableau', exact: true });
  await expect(tableTool).not.toHaveAttribute('aria-disabled', 'true');
  const imageTool = page.getByRole('button', { name: 'Générer une image', exact: true });
  await imageTool.click();
  await expect(imageTool).toHaveAttribute('aria-expanded', 'true');
  const imageForm = page.getByRole('form', { name: 'Générer une image', exact: true });
  const generate = imageForm.getByRole('button', { name: 'Générer', exact: true });
  // Nothing is asked for an image nobody described.
  await expect(generate).toHaveAttribute('aria-disabled', 'true');
  await imageForm.getByRole('textbox').fill('Un phare au crépuscule');
  await expect(generate).not.toHaveAttribute('aria-disabled', 'true');
  await keepShot(page, 'writing-native-figure-image.png');
  const scan = await new AxeBuilder({ page })
    .include('form')
    .withTags(['wcag2a', 'wcag2aa', 'wcag21aa'])
    .analyze();
  expect(scan.violations).toEqual([]);
  await generate.click();
  await expect.poll(() => figures.asked.length).toBe(1);
  expect(figures.asked[0]).toMatchObject({ kind: 'image', description: 'Un phare au crépuscule' });
  expect(figures.asked[0]).not.toHaveProperty('selection');
  await expect(imageForm.getByRole('status')).toContainText('Génération de l’image');

  // The person goes on elsewhere while the image is drawn: nothing was written yet...
  const first = await reached(page, 'Paragraph 1.');
  await page.mouse.click(first.x + 1, first.y);
  expect(writes).toHaveLength(0);
  // ... and the picture lands where it was asked for, with its words for who cannot see it.
  figures.release(1);
  await expect(imageForm.getByRole('status')).toHaveText('L’image a été insérée.', {
    timeout: 30000,
  });
  await expect.poll(() => writes.at(-1)?.drawings, { timeout: 20000 }).toBe(2);
  const withImage = bodyOutline(packages.at(-1)!);
  expect(withImage.slice(0, 4).map(block => block.pictures)).toEqual([0, 0, 1, 0]);
  expect(withImage[2].text.startsWith('Paragraph 2.')).toBe(true);
  expect(withImage[2].described).toEqual(['Un phare au crépuscule']);

  // Words that state no figure are nothing a chart could draw: it is said, and nothing is asked.
  const word = await reached(page, 'Paragraph 1.');
  await page.mouse.dblclick(word.x + 10, word.y);
  const chartTool = page.getByRole('button', {
    name: 'Graphique depuis la sélection',
    exact: true,
  });
  await chartTool.click();
  const chartForm = page.getByRole('form', { name: 'Graphique depuis la sélection', exact: true });
  const create = chartForm.getByRole('button', { name: 'Créer le graphique', exact: true });
  await expect(create).toHaveAttribute('aria-disabled', 'true');
  await expect(chartForm).toContainText('Sélectionne d’abord un tableau ou une série de chiffres.');

  // A figure typed in a cell a moment ago is read from the editor, whatever was last saved.
  await page.mouse.click(word.x + 1, word.y);
  await page.keyboard.press('Control+End');
  let last = await reached(page, 'Last cell');
  await page.mouse.click(last.x + 1, last.y);
  await page.keyboard.type('42 ');
  last = await reached(page, 'Last cell');
  const cell = await painted(page, 'A retained table');
  await page.mouse.move(cell.x + 4, cell.y);
  await page.mouse.down();
  await page.mouse.move(cell.x + 30, cell.y, { steps: 3 });
  await page.mouse.move(last.x + last.width - 2, last.y, { steps: 10 });
  // The engine follows a drag as its moves arrive, never from the release: end on a last
  // short move and let it catch up before the button is released.
  await page.mouse.move(last.x + last.width - 4, last.y, { steps: 4 });
  await page.waitForTimeout(400);
  await page.mouse.up();
  // Whole cells are selected once the assistant's own pane says it cannot take them.
  await expect(
    page.getByText('LIA ne peut pas recevoir cette sélection', { exact: false })
  ).toBeVisible();
  await expect(create).not.toHaveAttribute('aria-disabled', 'true');
  await chartForm.getByRole('textbox').fill('Ventes en courbe');
  figures.release(2);
  await create.click();
  await expect.poll(() => figures.asked.length).toBe(2);
  // The selected cells travel row by row, every cell apart, as the page shows them now.
  expect(figures.asked[1]).toMatchObject({
    kind: 'chart',
    description: 'Ventes en courbe',
    selection: {
      rows: [
        ['A retained table', ''],
        ['', '42 Last cell'],
      ],
    },
  });
  await expect(chartForm.getByRole('status')).toHaveText('Le graphique a été inséré.', {
    timeout: 30000,
  });
  await expect.poll(() => writes.at(-1)?.drawings, { timeout: 20000 }).toBe(3);
  const withChart = bodyOutline(packages.at(-1)!);
  const table = withChart.findIndex(block => block.kind === 'tbl');
  // The chart stands right after the data it draws; what followed the table follows it.
  expect(withChart[table + 1]).toMatchObject({
    kind: 'p',
    pictures: 1,
    described: ['Ventes en courbe'],
  });
  expect(withChart[table + 2]).toMatchObject({ kind: 'p', pictures: 1, described: [] });
  expect(writes.at(-1)?.tables).toBe(1);
  await keepShot(page, 'writing-native-figures.png', { fullPage: true });
});

test('says why a figure was refused and closes it from the keyboard, nothing inserted', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  test.setTimeout(120_000);
  await authenticate({ language: 'fr' });
  const { routes, writes, id, origin } = nativeRoutes(apiNetworkGuard, baseURL);
  await ownNativeHmr(page, baseURL, origin);
  let asked = 0;
  await mockApi([
    ...routes,
    {
      url: `**/api/v1/writing/${id}/figures`,
      method: 'POST',
      handler: route => {
        asked += 1;
        return route.fulfill({
          status: 409,
          json: { detail: { error_code: 'writing_assist_busy' } },
        });
      },
    },
  ]);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  await expect(page.getByRole('textbox', { name: 'Contenu', exact: true })).toBeVisible({
    timeout: 60000,
  });
  await page
    .locator('summary')
    .filter({ hasText: /^Mise en forme$/ })
    .click();
  const second = await reached(page, 'Paragraph 2.');
  await page.mouse.click(second.x + 1, second.y);
  await expect(
    page.getByRole('button', { name: 'Insérer un tableau', exact: true })
  ).not.toHaveAttribute('aria-disabled', 'true');

  // The whole request from the keyboard: open, describe, send.
  const imageTool = page.getByRole('button', { name: 'Générer une image', exact: true });
  await imageTool.focus();
  await page.keyboard.press('Enter');
  const form = page.getByRole('form', { name: 'Générer une image', exact: true });
  await form.getByRole('textbox').focus();
  await page.keyboard.type('Un phare');
  const generate = form.getByRole('button', { name: 'Générer', exact: true });
  await page.keyboard.press('Tab');
  await expect(generate).toBeFocused();
  await expect(generate).not.toHaveAttribute('aria-disabled', 'true');
  await page.keyboard.press('Enter');

  const refusal = form.getByRole('alert');
  await expect(refusal).toContainText('Une demande est déjà en cours.');
  expect(asked).toBe(1);
  // Closing the refusal keeps the keyboard in the request it answered.
  await page.keyboard.press('Tab');
  await expect(refusal.getByRole('button', { name: 'Fermer', exact: true })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(refusal).toHaveCount(0);
  await expect(generate).toBeFocused();
  // The description is still there for another try, and nothing was written.
  await expect(form.getByRole('textbox')).toHaveValue('Un phare');
  expect(writes).toHaveLength(0);

  // On a phone the same two commands stand in the document's Format panel, and their form
  // fits the screen.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.evaluate(() => scrollTo(0, 1000));
  const dock = page.getByRole('navigation', { name: 'Outils du document' });
  await dock.getByRole('button', { name: 'Format', exact: true }).click();
  const panel = page.getByRole('dialog', { name: 'Format', exact: true });
  await panel.getByRole('button', { name: 'Graphique depuis la sélection', exact: true }).click();
  const phoneForm = panel.getByRole('form', { name: 'Graphique depuis la sélection', exact: true });
  await expect(phoneForm.getByRole('button', { name: 'Créer le graphique' })).toBeVisible();
  const fits = await phoneForm.evaluate(form => {
    const box = form.getBoundingClientRect();
    return (
      box.left >= 0 && box.right <= innerWidth && document.documentElement.scrollWidth <= innerWidth
    );
  });
  expect(fits).toBe(true);
  await keepShot(page, 'writing-native-figure-phone.png');
});
