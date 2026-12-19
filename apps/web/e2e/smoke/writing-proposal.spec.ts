import { execFileSync } from 'node:child_process';
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { test, expect, type MockRoute } from '../fixtures';
import type { ApiNetworkGuard } from '../fixtures/api-network-guard';
import { writingConfig } from '../fixtures/app-config';
import { installDevHmr } from '../fixtures/dev-hmr';
import { changeWalk, writingEmptyAssists } from '../fixtures/writing';
import { writingNativeFixture } from '../fixtures/writing-native';
import { writingProposalFixture } from '../fixtures/writing-proposal';
import type {
  WritingProposal,
  WritingProposalReview,
  WritingSnapshot,
} from '../../src/types/writing';

// The Word engine dates the person's revisions in its document worker, which the suite's
// shift cannot reach before it starts (e2e/fixtures/clock.ts): page and worker read one clock.
test.use({
  realClock: "The Word engine dates revisions in its document worker; the page compares them with its own clock.",
});

const PROPOSAL = '4b6f2c1e-9d7a-4e3b-8c5f-1a2b3c4d5e6f';
const INSERTED = 'A new paragraph proposed by LIA.';
const REMOVED = 'Paragraph 3. A document should keep';

const hmrOwners = new WeakMap<Page, () => void>();

test.beforeEach(async ({ page }) => {
  page.on('pageerror', error => console.error('Proposal reader browser exception:', error.message));
});

test.afterEach(async ({ page }) => {
  hmrOwners.get(page)?.();
  hmrOwners.delete(page);
});

/** Revision counts and removed text of a package, read by the Office probe. */
function trackedCounts(raw: Uint8Array) {
  const [inserted, deleted] = execFileSync(
    'python3',
    ['fixtures/writing-native-probe.py', '--tracked-counts'],
    { input: raw, encoding: 'utf8' }
  )
    .replace(/\n$/, '')
    .split('\t');
  return { inserted: Number(inserted), deleted: Number(deleted) };
}

function paragraphs(raw: Uint8Array): string[] {
  const lines = execFileSync('python3', ['fixtures/writing-native-probe.py'], {
    input: raw,
    encoding: 'utf8',
  })
    .replace(/\n$/, '')
    .split('\n')
    .slice(1);
  return lines.map(line => Buffer.from(line.split('\t')[1] ?? '', 'base64').toString('utf8'));
}

/** A document, one Word proposal on it, its review and its two decision doors. */
function proposalRoutes(
  guard: ApiNetworkGuard,
  baseURL: string | undefined,
  initial: WritingProposal['state'] = 'pending'
) {
  if (!baseURL) throw new Error('The proposal reader requires the app origin');
  const id = writingNativeFixture.document.id;
  const url = `**/api/v1/writing/${id}`;
  const first: WritingSnapshot = { ...writingNativeFixture, has_native_revisions: false };
  const accepted: WritingSnapshot = {
    ...first,
    document: { ...first.document, revision: 2 },
    text: writingProposalFixture.finalText,
    word_blocks: writingProposalFixture.finalBlocks.map(block => ({ ...block })),
    // The server's own editor copy and its anchors: a caret is placed through them.
    native_editor: {
      revision: 2,
      file_base64: writingProposalFixture.finalBase64,
      anchors: writingProposalFixture.finalAnchors.map(anchor => ({ ...anchor })),
    },
  };
  const versions = new Map([
    [1, first],
    [2, accepted],
  ]);
  // An accepted proposal wrote the second version: the document stands on it.
  let head = initial === 'accepted' ? accepted : first;
  let state = initial;
  const decisions: unknown[] = [];
  const receive = guard.captureMultipartUpload({
    upstream: new URL(baseURL).origin,
    pathname: `/api/v1/writing/${id}/proposals/${PROPOSAL}/acceptance`,
    method: 'POST',
    respond: async upload => {
      const file = upload.parts.find(part => part.kind === 'file' && part.name === 'file');
      if (!file || file.kind !== 'file') throw new Error('Expected the accepted package');
      const modified: WritingSnapshot = {
        ...accepted,
        native_editor: { revision: 2, file_base64: file.bytes.toString('base64'), anchors: [] },
      };
      versions.set(2, modified);
      head = modified;
      state = 'accepted';
      return { ...modified, native_editor: undefined };
    },
  });
  const proposal = (): WritingProposal => ({
    id: PROPOSAL,
    revision: 1,
    state,
    stale: false,
    created_at: '2026-11-26T09:30:00Z',
    applied_revision: state === 'accepted' ? 2 : null,
    summary: {
      note: 'Two paragraphs merged and one added.',
      partial: false,
      source_status: { web: 'not_requested', knowledge: 'not_requested' },
      sources: [],
      has_changes: true,
    },
  });
  const review: WritingProposalReview = {
    proposal_id: PROPOSAL,
    upload_max_bytes: 21_000_000,
    format: 'docx',
    initial: null,
    final: null,
    native: { revision: 1, file_base64: writingProposalFixture.revisionBase64 },
    revision_ids: [...writingProposalFixture.revisionIds],
    revision_author: 'LIA',
    revision_date: writingProposalFixture.revisionDate,
    pending_word_revisions: false,
  };
  const routes: MockRoute[] = [
    writingConfig(true, true),
    ...writingEmptyAssists(url),
    {
      url: new RegExp(`/api/v1/writing/${id}(?:\\?[^#]*)?$`),
      method: 'GET',
      handler: route => {
        const revision = new URL(route.request().url()).searchParams.get('revision');
        return route.fulfill({ json: revision ? versions.get(Number(revision)) : head });
      },
    },
    {
      url: `${url}/history?offset=0`,
      method: 'GET',
      handler: route => {
        const numbers = [...versions.keys()].filter(number => number <= head.document.revision);
        return route.fulfill({
          json: {
            revisions: numbers.toReversed().map(number => ({
              number,
              kind: number === 1 ? 'create' : 'review',
              created_at: '2026-11-26T09:30:00Z',
              restored_from: null,
            })),
            total: numbers.length,
            page_size: 25,
          },
        });
      },
    },
    {
      url: `${url}/proposals`,
      method: 'GET',
      handler: route => route.fulfill({ json: [proposal()] }),
    },
    {
      url: `${url}/proposals/${PROPOSAL}/review`,
      method: 'GET',
      handler: route => route.fulfill({ json: review }),
    },
    {
      url: `${url}/proposals/${PROPOSAL}/decision`,
      method: 'POST',
      handler: route => {
        const body: unknown = route.request().postDataJSON();
        decisions.push(body);
        const accept =
          typeof body === 'object' && body !== null && Reflect.get(body, 'decision') === 'accept';
        state = accept ? 'accepted' : 'rejected';
        if (accept) head = accepted;
        return route.fulfill({ json: { ...head, native_editor: undefined } });
      },
    },
    {
      url: `${url}/proposals/${PROPOSAL}/acceptance`,
      method: 'POST',
      // The multipart bytes reach the guard exactly as the browser exported them.
      handler: route => route.continue(),
    },
  ];
  return { routes, decisions, receive, id, origin: receive.origin };
}

async function openProposal(
  page: Page,
  options: {
    guard: ApiNetworkGuard;
    baseURL: string | undefined;
    width: number;
    height?: number;
    state?: WritingProposal['state'];
  }
) {
  const setup = proposalRoutes(options.guard, options.baseURL, options.state);
  hmrOwners.set(page, await installDevHmr(page, options.baseURL, setup.origin));
  await page.setViewportSize({ width: options.width, height: options.height ?? 1000 });
  return setup;
}

/** Scroll the document the way a reader does: the wheel, over the page. */
async function wheelDown(page: Page) {
  const paper = await page.locator('.writing-native-host:visible').first().boundingBox();
  if (!paper) throw new Error('Expected the page of the document');
  await page.mouse.move(paper.x + paper.width / 2, 600);
  const scrolled = () => page.evaluate(() => window.scrollY);
  // A reader turns the wheel until the page is where they want it: a page still being laid
  // out takes the first turns for less than their worth.
  for (let step = 0; step < 60 && (await scrolled()) < 1680; step++) {
    await page.mouse.wheel(0, 120);
    await page.waitForTimeout(40);
  }
  await expect.poll(scrolled).toBeGreaterThan(1000);
  // The place is read once the last turn has landed.
  let place = -1;
  await expect
    .poll(async () => {
      const now = await scrolled();
      const still = now === place;
      place = now;
      return still;
    })
    .toBe(true);
  return place;
}

interface PageSample {
  /** Where the window stands. */
  y: number;
  /** How long the page is. */
  height: number;
  /** The proposal reader is what the person sees. */
  reading: boolean;
  /** The document's own page is what the person sees. */
  editing: boolean;
}

/** Sample the page on every frame while one surface takes the place of another. */
async function watchPage(page: Page) {
  await page.evaluate(() => {
    const samples: unknown[] = [];
    const seen = (element: Element | null | undefined) =>
      element instanceof HTMLElement &&
      element.offsetParent !== null &&
      getComputedStyle(element).visibility === 'visible';
    const tick = () => {
      const region = document.querySelector(
        'section[aria-label="Proposition de LIA dans le document"]'
      );
      const readerHost = region?.querySelector('.writing-native-host');
      const editorHost = Array.from(document.querySelectorAll('.writing-native-host')).find(
        host => host !== readerHost
      );
      samples.push({
        y: Math.round(window.scrollY),
        height: document.documentElement.scrollHeight,
        reading: seen(region),
        editing: seen(editorHost),
      });
      if (!Reflect.get(window, '__pageWatchStopped')) requestAnimationFrame(tick);
    };
    Reflect.set(window, '__pageSamples', samples);
    requestAnimationFrame(tick);
  });
}

async function pageSamples(page: Page): Promise<PageSample[]> {
  return page.evaluate(() => {
    Reflect.set(window, '__pageWatchStopped', true);
    return Reflect.get(window, '__pageSamples') as PageSample[];
  });
}

test('shows a Word proposal as tracked changes in the reader and accepts it as proposed', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  test.setTimeout(180_000);
  await authenticate({ language: 'fr' });
  const { routes, decisions, id, origin } = await openProposal(page, {
    guard: apiNetworkGuard,
    baseURL,
    width: 1440,
  });
  await mockApi(routes);
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  const document = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await expect(document).toBeVisible({ timeout: 60000 });

  await page.getByText('Historique des propositions', { exact: true }).click();
  const reader = page.getByRole('region', { name: 'Proposition de LIA dans le document' });
  await expect(reader.getByText(INSERTED).first()).toBeVisible({
    timeout: 60000,
  });
  await expect(document).toBeHidden();
  const views = page.getByRole('group', { name: 'Affichage de la proposition' });
  await expect(views.getByRole('button', { name: 'Révision' })).toHaveAttribute(
    'aria-pressed',
    'true'
  );
  await expect(reader.getByText(INSERTED).first()).toBeVisible();
  await expect(reader.getByText(REMOVED).first()).toBeVisible();

  await views.getByRole('button', { name: 'Final' }).click();
  await expect(reader.getByText(REMOVED)).toHaveCount(0);
  await expect(reader.getByText(INSERTED).first()).toBeVisible();
  await views.getByRole('button', { name: 'Initial' }).click();
  await expect(reader.getByText(INSERTED)).toHaveCount(0);
  await expect(reader.getByText(REMOVED).first()).toBeVisible();
  await views.getByRole('button', { name: 'Révision' }).click();
  await page.getByRole('button', { name: 'Modification suivante' }).click();
  await page.screenshot({ path: test.info().outputPath('proposal-desktop.png') });

  const axe = await new AxeBuilder({ page }).include('main').analyze();
  expect(
    axe.violations.filter(item => ['critical', 'serious'].includes(item.impact ?? ''))
  ).toEqual([]);

  await page.getByRole('button', { name: 'Accepter' }).click();
  await expect.poll(() => decisions.length).toBe(1);
  expect(decisions[0]).toMatchObject({ decision: 'accept', expected_revision: 1 });
  await expect(reader).toBeHidden();
  await expect(document).toBeVisible({ timeout: 60000 });
  await expect(page.getByText(INSERTED).first()).toBeVisible();
});

test('opens a proposal where the person stands, then on its first change', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  test.setTimeout(180_000);
  await authenticate({ language: 'fr' });
  const { routes, id, origin } = await openProposal(page, {
    guard: apiNetworkGuard,
    baseURL,
    width: 1440,
  });
  await mockApi(routes);
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  const document = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await expect(document).toBeVisible({ timeout: 60000 });
  const start = await wheelDown(page);

  await watchPage(page);
  await page.getByText('Historique des propositions', { exact: true }).click();
  const reader = page.getByRole('region', { name: 'Proposition de LIA dans le document' });
  await expect(reader.getByText(INSERTED).first()).toBeVisible({ timeout: 60000 });
  // The reader opens on the proposal's first change, wherever the person had scrolled.
  await expect(reader.getByText('Paragraph 1. A document keeps its words.').first()).toBeInViewport(
    { timeout: 20000 }
  );
  const samples = await pageSamples(page);
  const waiting = samples.filter(sample => !sample.reading);
  expect(waiting.length).toBeGreaterThan(0);
  // While the reader was on its way, the document stayed on screen, where the person stood:
  // the page never got shorter than the place scrolled to, which sent the window to its top.
  expect(waiting.every(sample => sample.editing)).toBe(true);
  expect(Math.min(...waiting.map(sample => sample.y))).toBeGreaterThan(start - 5);
  expect(Math.min(...samples.map(sample => sample.height))).toBeGreaterThan(
    samples[0].height * 0.9
  );
});

test('keeps the header and the assistant’s panel in place while the proposal list is open', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  test.setTimeout(180_000);
  await authenticate({ language: 'fr' });
  // A decided proposal: nothing but the list moves on the page.
  const { routes, id, origin } = await openProposal(page, {
    guard: apiNetworkGuard,
    baseURL,
    width: 1440,
    state: 'rejected',
  });
  await mockApi(routes);
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  await expect(page.getByRole('textbox', { name: 'Contenu', exact: true })).toBeVisible({
    timeout: 60000,
  });
  const start = await wheelDown(page);
  await page.getByText('Historique des propositions', { exact: true }).click();
  const header = page.getByRole('banner');
  const panel = page.getByRole('complementary', { name: 'LIA' });
  const trigger = page.getByRole('combobox', { name: 'Proposition à consulter' });
  await expect(trigger).toBeVisible();
  // An open list hides the rest of the page from assistive technology: the two bars are held
  // as elements, since no role finds them while it is open.
  const [bar, aside] = [await header.elementHandle(), await panel.elementHandle()];
  if (!bar || !aside) throw new Error('Expected the header and the assistant’s panel');
  const before = {
    header: await bar.boundingBox(),
    panel: await aside.boundingBox(),
    field: await trigger.boundingBox(),
  };
  expect(before.header?.y).toBe(0);

  await trigger.click();
  const list = page.getByRole('listbox');
  await expect(list).toBeVisible();
  // The library locks the page by making `body` a scrollport, which sent every sticky block
  // back to its place at the top of the page: the panel holding this very list left the screen.
  expect(await bar.boundingBox()).toEqual(before.header);
  expect(await aside.boundingBox()).toEqual(before.panel);
  expect(await page.evaluate(() => window.scrollY)).toBe(start);
  // The panel did not move, so neither did the field the list hangs from.
  const [field, options] = [before.field, await list.boundingBox()];
  if (!field || !options) throw new Error('Expected the list under its field');
  expect(Math.abs(options.y - (field.y + field.height))).toBeLessThan(12);
  await page.screenshot({ path: test.info().outputPath('proposal-list-scrolled.png') });

  await page.keyboard.press('Escape');
  await expect(list).toBeHidden();
  expect(await bar.boundingBox()).toEqual(before.header);
  expect(await aside.boundingBox()).toEqual(before.panel);
  expect(await page.evaluate(() => window.scrollY)).toBe(start);
});

test('opens the document on the first change of an accepted proposal, the caret there', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  test.setTimeout(180_000);
  await authenticate({ language: 'fr' });
  const { routes, decisions, id, origin } = await openProposal(page, {
    guard: apiNetworkGuard,
    baseURL,
    width: 1440,
  });
  await mockApi(routes);
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  const document = page.getByRole('textbox', { name: 'Contenu', exact: true });
  await expect(document).toBeVisible({ timeout: 60000 });
  await page.getByText('Historique des propositions', { exact: true }).click();
  const reader = page.getByRole('region', { name: 'Proposition de LIA dans le document' });
  await expect(reader.getByText(INSERTED).first()).toBeVisible({ timeout: 60000 });
  await expect(page.getByRole('button', { name: 'Modification suivante' })).toBeVisible({
    timeout: 20000,
  });
  // The person reads on, far from the first change, then accepts.
  const start = await wheelDown(page);

  await watchPage(page);
  await page.getByRole('button', { name: 'Accepter' }).click();
  await expect.poll(() => decisions.length).toBe(1);
  await expect(reader).toBeHidden({ timeout: 30000 });
  await expect(document).toBeVisible({ timeout: 60000 });
  const changed = document.getByText('Paragraph 1. A document keeps its words.').first();
  await expect(changed).toBeInViewport({ timeout: 20000 });
  const samples = await pageSamples(page);
  const between = samples.filter(sample => !sample.reading && !sample.editing);
  // While the accepted version was opening, the page kept its length: the window never fell
  // back to the top before the document took it to what changed.
  expect(between.length).toBeGreaterThan(0);
  expect(Math.min(...between.map(sample => sample.y))).toBeGreaterThan(start - 5);

  // The caret stands at the start of the change: what is typed goes there.
  await expect
    .poll(() =>
      page.evaluate(() => !!globalThis.document.activeElement?.closest('.writing-native-host'))
    )
    .toBe(true);
  await page.keyboard.type('ZZ');
  await expect(
    document.getByText('Paragraph 1. A document ZZkeeps its words.').first()
  ).toBeVisible({ timeout: 20000 });
  await page.screenshot({ path: test.info().outputPath('proposal-accepted-landing.png') });
});

test('modifies a Word proposal as the person’s own revisions and accepts what remains', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  test.setTimeout(180_000);
  await authenticate({ language: 'fr' });
  const { routes, receive, id, origin } = await openProposal(page, {
    guard: apiNetworkGuard,
    baseURL,
    width: 1440,
  });
  await mockApi(routes);
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  await expect(page.getByRole('textbox', { name: 'Contenu', exact: true })).toBeVisible({
    timeout: 60000,
  });
  await page.getByText('Historique des propositions', { exact: true }).click();
  const reader = page.getByRole('region', { name: 'Proposition de LIA dans le document' });
  await expect(reader.getByText(INSERTED).first()).toBeVisible({
    timeout: 60000,
  });

  await page.getByRole('button', { name: 'Modifier' }).click();
  const views = page.getByRole('group', { name: 'Affichage de la proposition' });
  await expect(views.getByRole('button', { name: 'Final' })).toHaveAttribute(
    'aria-disabled',
    'true'
  );
  // Withdraw LIA's added paragraph: the caret on it, then the review's own command.
  await reader.getByText(INSERTED).first().click();
  const withdraw = page.getByRole('button', { name: 'Retirer cette modification' });
  await expect(withdraw).not.toHaveAttribute('aria-disabled', 'true');
  await withdraw.click();
  await expect(reader.getByText(INSERTED)).toHaveCount(0);
  // The person's own words, written as their revision.
  await reader.getByText('Paragraph 4. A document should keep').first().click();
  await page.keyboard.press('Home');
  await page.keyboard.type('Note ');
  await page.screenshot({ path: test.info().outputPath('proposal-modify.png') });

  // Closing the proposals asks before the modification is lost.
  await page.getByText('Historique des propositions', { exact: true }).click();
  await page.getByRole('button', { name: 'Continuer à modifier' }).click();
  await expect(reader).toBeVisible();

  await page.getByRole('button', { name: 'Accepter' }).click();
  await expect.poll(() => receive.uploads.length, { timeout: 30000 }).toBe(1);
  const parts = receive.uploads[0].parts;
  const final = parts.find(part => part.kind === 'file' && part.name === 'file');
  const tracked = parts.find(part => part.kind === 'file' && part.name === 'tracked');
  const command = parts.find(part => part.kind === 'field' && part.name === 'command');
  if (final?.kind !== 'file' || tracked?.kind !== 'file' || command?.kind !== 'field')
    throw new Error('Expected the command, the accepted package and its tracked rendition');
  expect(JSON.parse(command.value)).toMatchObject({ expected_revision: 1 });
  expect(trackedCounts(final.bytes)).toEqual({ inserted: 0, deleted: 0 });
  expect(trackedCounts(tracked.bytes).inserted).toBeGreaterThanOrEqual(1);
  const words = paragraphs(final.bytes);
  expect(words).toContain('Paragraph 1. A document keeps its words.');
  expect(words.some(text => text.startsWith('Note Paragraph 4.'))).toBe(true);
  expect(words).not.toContain(INSERTED);
  expect(words.some(text => text.startsWith('Paragraph 3.'))).toBe(false);
  await expect(reader).toBeHidden({ timeout: 30000 });
});

test('puts the proposal’s controls above the reader on a phone', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  test.setTimeout(180_000);
  await authenticate({ language: 'fr' });
  const { routes, id, origin } = await openProposal(page, {
    guard: apiNetworkGuard,
    baseURL,
    width: 390,
  });
  await mockApi(routes);
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  await expect(page.getByRole('textbox', { name: 'Contenu', exact: true })).toBeVisible({
    timeout: 60000,
  });
  await page.getByRole('button', { name: 'LIA', exact: true }).click();
  await page.getByText('Historique des propositions', { exact: true }).click();
  await expect(page.getByText('La proposition s’affiche dans le document')).toBeVisible();
  await page.getByRole('button', { name: 'LIA', exact: true }).click();

  const reader = page.getByRole('region', { name: 'Proposition de LIA dans le document' });
  await expect(reader.getByText(INSERTED).first()).toBeVisible({
    timeout: 60000,
  });
  await expect(reader.getByRole('button', { name: 'Accepter' })).toBeVisible();
  await reader.getByRole('button', { name: 'Final' }).click();
  await expect(reader.getByText(REMOVED)).toHaveCount(0);
  await page.screenshot({ path: test.info().outputPath('proposal-phone.png'), fullPage: false });
});

test.describe('on a touch phone', () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 390, height: 844 } });

  test('shows what an accepted proposal changed without opening the keyboard', async ({
    page,
    authenticate,
    mockApi,
    apiNetworkGuard,
    baseURL,
  }) => {
    test.setTimeout(180_000);
    await authenticate({ language: 'fr' });
    const { routes, decisions, id, origin } = await openProposal(page, {
      guard: apiNetworkGuard,
      baseURL,
      width: 390,
      height: 844,
    });
    await mockApi(routes);
    await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
    const document = page.getByRole('textbox', { name: 'Contenu', exact: true });
    await expect(document).toBeVisible({ timeout: 60000 });
    expect(await page.evaluate(() => matchMedia('(pointer: coarse)').matches)).toBe(true);
    await page.getByRole('button', { name: 'LIA', exact: true }).click();
    await page.getByText('Historique des propositions', { exact: true }).click();
    await page.getByRole('button', { name: 'LIA', exact: true }).click();
    const reader = page.getByRole('region', { name: 'Proposition de LIA dans le document' });
    await expect(reader.getByText(INSERTED).first()).toBeVisible({ timeout: 60000 });

    await reader.getByRole('button', { name: 'Accepter' }).click();
    await expect.poll(() => decisions.length).toBe(1);
    await expect(document).toBeVisible({ timeout: 60000 });
    await expect(
      document.getByText('Paragraph 1. A document keeps its words.').first()
    ).toBeInViewport({ timeout: 20000 });
    // The change is shown, and the focus waits on a tab: no editable field holds it, so no
    // keyboard opens over what the person came to read.
    await expect(page.getByRole('tab', { name: 'Éditer', exact: true })).toBeFocused();
    expect(
      await page.evaluate(
        () => !!globalThis.document.activeElement?.closest('.writing-native-host')
      )
    ).toBe(false);
    await page.screenshot({ path: test.info().outputPath('proposal-accepted-phone.png') });
  });
});

test('shows a saved Word version on its own page in the history, its changes marked and walked', async ({
  page,
  authenticate,
  mockApi,
  apiNetworkGuard,
  baseURL,
}) => {
  test.setTimeout(180_000);
  await authenticate({ language: 'fr' });
  const { routes, id, origin } = await openProposal(page, {
    guard: apiNetworkGuard,
    baseURL,
    width: 1440,
    state: 'accepted',
  });
  await mockApi(routes);
  await page.goto(`${origin}/fr/dashboard/writing/${id}`, { waitUntil: 'domcontentloaded' });
  await expect(page.getByRole('textbox', { name: 'Contenu', exact: true })).toBeVisible({
    timeout: 60000,
  });
  await page.getByRole('tab', { name: 'Historique', exact: true }).click();
  await page.getByRole('button', { name: /^Version 2\b/ }).click();

  // The version stands on a page of its own, formatted as the editor shows the document:
  // what it changed since the first version is marked where it changed.
  const changes = page.getByRole('region', { name: 'Modifications de cette version', exact: true });
  await expect(changes.getByText(INSERTED).first()).toBeVisible({ timeout: 60000 });
  // The engine tells the differences its own way: the first paragraph's former words, which
  // the saved version no longer holds, are on the page as a removal.
  await expect(
    changes.getByText('Paragraph 1. A document should keep its words').first()
  ).toBeVisible();
  const walk = changeWalk(changes);
  await expect(walk).toHaveText(/^Modification 1 sur [2-9]$/, { timeout: 20000 });
  // It opens on its first change, which is the document's second paragraph.
  await expect(
    changes.getByText('Paragraph 1. A document keeps its words.').first()
  ).toBeInViewport({ timeout: 20000 });
  await page.screenshot({ path: test.info().outputPath('history-word-desktop.png') });

  await changes.getByRole('button', { name: 'Modification suivante', exact: true }).click();
  await expect(walk).toHaveText(/^Modification 2 sur [2-9]$/);
  await changes.getByRole('button', { name: 'Modification précédente', exact: true }).click();
  await changes.getByRole('button', { name: 'Modification précédente', exact: true }).click();
  // Before the first change, the last.
  const total = (await walk.textContent())?.match(/sur (\d+)$/)?.[1];
  await expect(walk).toHaveText(`Modification ${total} sur ${total}`);
  // The walk stays within reach while the window turns the pages.
  await expect(changes.getByRole('button', { name: 'Modification suivante' })).toBeInViewport();
  const axe = await new AxeBuilder({ page }).include('main').analyze();
  expect(
    axe.violations.filter(item => ['critical', 'serious'].includes(item.impact ?? ''))
  ).toEqual([]);

  // On a phone the version comes back fitted to the window, at the change the walk stood on
  // (it stayed laid out while closed): nothing of the page is cut.
  await page.getByRole('button', { name: /^Version 2\b/ }).click();
  await expect(changes).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('button', { name: /^Version 2\b/ }).click();
  await expect(walk).toHaveText(`Modification ${total} sur ${total}`, { timeout: 2000 });
  await changes.getByRole('button', { name: 'Modification suivante', exact: true }).click();
  await expect(walk).toHaveText(/^Modification 1 sur [2-9]$/);
  const inserted = await changes.getByText(INSERTED).first().boundingBox();
  if (!inserted) throw new Error('Expected the added paragraph on the page');
  expect(inserted.x).toBeGreaterThanOrEqual(0);
  expect(inserted.x + inserted.width).toBeLessThanOrEqual(390);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true
  );
  await expect(changes.getByRole('button', { name: 'Modification suivante' })).toBeInViewport();
  await page.screenshot({ path: test.info().outputPath('history-word-phone.png') });
  await page.setViewportSize({ width: 1440, height: 1000 });

  // The first version has nothing before it: its page is shown as it is, with no walk.
  await page.getByRole('button', { name: /^Version 1\b/ }).click();
  const first = page.getByRole('region', { name: 'Modifications de cette version', exact: true });
  await expect(
    first.getByText('Paragraph 1. A document should keep its words').first()
  ).toBeVisible({ timeout: 60000 });
  await expect(changeWalk(first)).toHaveCount(0);
  await expect(first.getByText(INSERTED)).toHaveCount(0);
});
