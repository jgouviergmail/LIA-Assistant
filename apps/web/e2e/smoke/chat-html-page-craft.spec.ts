/**
 * Chat — the page a model writes: contained, crafted, laid out on its own width.
 *
 * Hermetic: empty mocked history + a mocked SSE stream, as the rich-HTML spec
 * beside it. Three things only a real engine can show (jsdom lays nothing out):
 *
 * 1. Containment. Production, 2026-11-23: a key-value list opened on a `div`
 *    and ended as a `dl` never closed, and the whole briefing after it was laid
 *    out as the cells of its grid — a 461 px empty column on a desktop, 76
 *    elements cut past a phone's bubble. The server now repairs such an answer
 *    before anyone reads it; the stream mocked here hands the browser the
 *    answer AS IT WAS ARCHIVED then, and the sheet alone must keep it readable.
 * 2. The enriched vocabulary (lead, timeline, rows, toned tiles, section
 *    icons) draws as designed at both widths, on the bubble's width.
 * 3. A composed page spans its column; an answer of plain paragraphs keeps a
 *    bubble as wide as its words.
 */
import type { Page, TestInfo } from '@playwright/test';

import { test, expect, waitForHydration, type MockRoute } from '../fixtures';
import { awaitStyledPage, expectNoOverflow } from './overflow-report';

const NL = String.fromCharCode(10);

const CONVERSATION = {
  id: '00000000-0000-4000-8000-00000000c178',
  user_id: '00000000-0000-4000-8000-000000000001',
  title: 'E2E html page craft',
  message_count: 0,
  total_tokens: 0,
  created_at: '2026-11-23T09:00:00Z',
  updated_at: '2026-11-23T09:00:00Z',
};

const APP_CONFIG = {
  sse: { heartbeat_interval_seconds: 15 },
  rate_limits: { enabled: false, per_minute: 60, burst: 10 },
  i18n: { supported_languages: ['fr', 'en'], default_language: 'fr' },
  features: {
    tool_approval_enabled: true,
    attachments_enabled: true,
    rag_spaces_enabled: false,
    rag_spaces_embedding_model: '',
  },
  api_version: 'v1',
};

const EMPTY_HISTORY = {
  messages: [],
  conversation_id: CONVERSATION.id,
  total_count: 0,
  has_more: false,
  next_cursor: null,
};

/**
 * The shape archived on 2026-11-23, its words replaced: two key-value lists
 * opened on a `div` and ended as `dl`, the rest of the briefing after them.
 */
const ARCHIVED_MALFORMED = [
  '<div class="lia-response">',
  '<p>Une phrase d’ouverture qui résume la journée en une ligne assez longue.</p>',
  '<h2>Agenda du jour</h2>',
  '<div class="lia-kv">',
  '<dt>Horaire</dt><dd><strong>Réunion d’équipe</strong></dd>',
  '<dt>Lieu</dt><dd>Salle du conseil</dd>',
  '</dl>',
  '<p>Un paragraphe après la liste, assez long pour occuper plus d’une ligne sur un téléphone.</p>',
  '<h2>Tâches prioritaires</h2>',
  '<div class="lia-kv">',
  '<dt>Échéance</dt><dd>Hier</dd>',
  '</dl>',
  '<h2>Météo</h2>',
  '<div class="lia-stats">',
  '<div class="lia-stat"><span class="lia-stat__value">4 °C</span><span class="lia-stat__label">Actuellement</span></div>',
  '<div class="lia-stat"><span class="lia-stat__value">0,5 °C</span><span class="lia-stat__label">Ressenti</span></div>',
  '</div>',
  '<table><thead><tr><th>Jour</th><th>Conditions</th><th>Min / Max</th><th>Pluie</th></tr></thead>',
  '<tbody><tr><td>Demain</td><td>Nuageux</td><td>1,5 / 6,4 °C</td><td>10 %</td></tr></tbody></table>',
  '<h2>À noter</h2>',
  '<ul><li>Un point d’attention.</li><li>Un second point d’attention.</li></ul>',
  '</div>',
].join(NL);

/** A page written in the enriched vocabulary, as the directive teaches it. */
const COMPOSED_PAGE = [
  '<div class="lia-response">',
  '<div class="lia-lead">',
  '<p class="lia-lead__kicker">Point du lundi</p>',
  '<p class="lia-lead__title">Journée calme, avec <strong>une échéance en retard</strong> à traiter ce matin.</p>',
  '<p>Rien d’urgent dans la boîte de réception.</p>',
  '</div>',
  '<h2><span class="material-symbols-outlined">calendar_month</span>Agenda du jour</h2>',
  '<ol class="lia-timeline">',
  '<li><time>09:00</time><p><strong>Point d’équipe</strong></p><p>Salle du conseil, trois participants.</p></li>',
  '<li><time>18:30 → 20:00</time><p><strong>Cours de tennis</strong></p></li>',
  '</ol>',
  '<h2><span class="material-symbols-outlined">mail</span>Messages du jour</h2>',
  '<ul class="lia-rows">',
  '<li><time>06:43</time> <strong>Veille quotidienne</strong> <span class="lia-rows__meta">Dix sujets retenus ce matin</span> <span class="lia-chip">Digest</span></li>',
  '<li><time>02:07</time> <strong>Reçu de paiement</strong> <span class="lia-rows__meta">Deux fichiers joints</span> <span class="lia-chip lia-chip--amber">Facture</span></li>',
  '<li><strong>Un message sans heure ni étiquette</strong> <span class="lia-rows__meta">Son détail tient sur une ligne</span></li>',
  '</ul>',
  '<h2><span class="material-symbols-outlined">partly_cloudy_day</span>Météo</h2>',
  '<div class="lia-stats">',
  '<div class="lia-stat"><span class="lia-stat__value">4 °C</span><span class="lia-stat__label">Actuellement</span></div>',
  '<div class="lia-stat lia-stat--bad"><span class="lia-stat__value">0,5 °C</span><span class="lia-stat__label">Ressenti</span></div>',
  '<div class="lia-stat lia-stat--good"><span class="lia-stat__value">15 %</span><span class="lia-stat__label">Risque de pluie</span></div>',
  '</div>',
  '<div class="lia-callout lia-callout-warning">',
  '<p class="lia-callout__title">L’écart qui trompe</p>',
  '<p>Quatre degrés mesurés, bien moins ressentis.</p>',
  '</div>',
  '</div>',
].join(NL);

/**
 * Rows and a timeline as the server now writes them when the model put their words
 * outside their parts (2026-12-13, a 06:30 routine: a title track 0 px wide, a row
 * 1 103 px wide): each run inside the part its component declares, a second title
 * and a second detail line, an entry with no time.
 */
const RUNS_IN_THEIR_PARTS = [
  '<div class="lia-response">',
  '<ul class="lia-rows">',
  '<li><strong>Titre de la veille</strong><span class="lia-rows__meta">Un détail écrit d’un seul tenant avec <a href="https://example.test/1">un lien</a> au milieu, assez long pour revenir à la ligne sur un téléphone.</span></li>',
  '<li><span class="lia-rows__text">Une rangée sans titre, ses mots seuls</span></li>',
  '<li><time>09:00</time><span class="lia-rows__text">Une heure et des mots</span><span class="lia-chip">Tag</span></li>',
  '<li><strong>Premier titre</strong><strong>Second titre</strong><span class="lia-rows__meta">Premier détail</span><span class="lia-rows__meta">Second détail</span></li>',
  '</ul>',
  '<ol class="lia-timeline">',
  '<li><p>Une entrée sans heure, avec <em>une emphase</em> au milieu de sa phrase.</p></li>',
  '<li><time>09:00</time><p>Petit-déjeuner avec <strong>Ada</strong>, la dernière entrée.</p></li>',
  '</ol>',
  '</div>',
].join(NL);

const PLAIN_PARAGRAPH = '<div class="lia-response"><p>Bonjour, bien reçu.</p></div>';

function sseAnswer(answer: string): string {
  const chunks: string[] = [];
  for (let i = 0; i < answer.length; i += 24) {
    chunks.push(
      'data: ' + JSON.stringify({ type: 'token', content: answer.slice(i, i + 24) }) + NL + NL
    );
  }
  return chunks.join('') + 'data: {"type":"done","content":"","metadata":null}' + NL + NL;
}

function routes(answer: string): MockRoute[] {
  return [
    { url: '**/api/v1/config', json: APP_CONFIG },
    { url: '**/api/v1/conversations/me', json: CONVERSATION },
    { url: '**/api/v1/conversations/me/messages*', json: EMPTY_HISTORY },
    { url: '**/api/v1/conversations/me/totals', json: {} },
    { url: '**/api/v1/agents/health', json: { status: 'healthy', graph_compiled: true } },
    { url: '**/api/v1/agents/runs/active', json: { active: false } },
    { url: '**/api/v1/agents/hitl/pending', json: null },
    { url: '**/api/v1/usage/**', json: {} },
    {
      url: '**/api/v1/agents/chat/stream',
      method: 'POST',
      handler: async route => {
        await route.fulfill({
          status: 200,
          contentType: 'text/event-stream',
          body: sseAnswer(answer),
        });
      },
    },
  ];
}

/** Send a message and wait for the last words of the mocked answer. */
async function openAnswer(page: Page, awaited: string, label: string) {
  await page.goto('/fr/dashboard/chat');
  await waitForHydration(page);
  await awaitStyledPage(page, label);
  await page.locator('textarea').fill('Mon point du jour');
  await page.keyboard.press('Enter');
  await expect(page.getByText(awaited).first()).toBeVisible({ timeout: 15_000 });
  await expect(page.locator('.lia-response')).toHaveCount(1);
}

/** Where every block of the answer stands, against the answer's own box. */
async function measure(page: Page) {
  return page.locator('.lia-response').evaluate(root => {
    const box = root.getBoundingClientRect();
    const rect = (element: Element) => {
      const r = element.getBoundingClientRect();
      return { left: r.left - box.left, right: r.right - box.left, width: r.width };
    };
    const bubble = root.closest('.message-bubble') as HTMLElement;
    const column = bubble.parentElement as HTMLElement;
    const past = [...root.querySelectorAll('*')].filter(element => {
      if (element.closest('.table-wrapper')) return false;
      const r = element.getBoundingClientRect();
      return r.width > 0 && r.right > box.right + 1;
    });
    return {
      width: box.width,
      bubble: bubble.getBoundingClientRect().width,
      column: column.getBoundingClientRect().width,
      headings: [...root.querySelectorAll('h2')].map(rect),
      paragraphs: [...root.querySelectorAll(':scope p')].map(rect),
      pastTheAnswer: past.map(element => element.tagName.toLowerCase()),
    };
  });
}

async function keep(page: Page, testInfo: TestInfo, name: string) {
  await testInfo.attach(name, {
    body: await page.locator('.message-bubble-assistant').last().screenshot(),
    contentType: 'image/png',
  });
}

for (const width of [1280, 390]) {
  test(`an answer archived malformed degrades, never explodes, at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate();
    await mockApi(routes(ARCHIVED_MALFORMED));
    await openAnswer(page, 'Un second point d’attention.', `malformed ${width}`);

    const layout = await measure(page);
    // Every section heading keeps the answer's whole width: none is a grid cell
    // beside an unrelated block (measured before: 244 px headings at 1280 px).
    expect(layout.headings).toHaveLength(4);
    for (const heading of layout.headings) {
      expect(heading.width).toBeGreaterThanOrEqual(layout.width - 2);
    }
    // Nothing is laid out past the answer's edge (measured before: 76 elements at 390 px).
    expect(layout.pastTheAnswer).toEqual([]);
    await expectNoOverflow(page, `archived malformed answer ${width}`);
    await keep(page, testInfo, `malformed-${width}.png`);
  });

  test(`the enriched vocabulary draws on the bubble's width at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate();
    await mockApi(routes(COMPOSED_PAGE));
    await openAnswer(page, 'Quatre degrés mesurés, bien moins ressentis.', `composed ${width}`);

    const layout = await measure(page);
    expect(layout.pastTheAnswer).toEqual([]);
    // A composed page spans its column (95 % beside the avatar from 880 px).
    expect(layout.bubble).toBeGreaterThanOrEqual(layout.column * 0.9);

    // The page chooses no typeface: its lead, headings and figures read in the
    // font of the person's settings, as the paragraph beside them does.
    const fonts = await page.locator('.lia-response').evaluate(root => {
      const family = (selector: string) => {
        const element = root.querySelector(selector);
        if (!element) throw new Error(`the composed page lost ${selector}`);
        return getComputedStyle(element).fontFamily;
      };
      return {
        answer: getComputedStyle(root).fontFamily,
        bubble: getComputedStyle(root.closest('.message-bubble') ?? root).fontFamily,
        parts: [
          '.lia-lead__title',
          'h2',
          '.lia-stat__value',
          '.lia-timeline > li > time',
          '.lia-callout__title',
        ].map(family),
      };
    });
    expect(fonts.answer).toBe(fonts.bubble);
    expect(new Set(fonts.parts)).toEqual(new Set([fonts.answer]));

    // The times of a timeline share one column, whatever their length.
    const times = await page
      .locator('ol.lia-timeline > li > time')
      .evaluateAll(nodes => nodes.map(node => Math.round(node.getBoundingClientRect().left)));
    expect(new Set(times).size).toBe(1);

    // A row: the chip at the end of its line on a desktop, under it on a phone.
    const row = page.locator('ul.lia-rows > li').first();
    const [title, chip] = await Promise.all([
      row.locator('strong').boundingBox(),
      row.locator('.lia-chip').boundingBox(),
    ]);
    if (!title || !chip) throw new Error('a row lost its title or its chip');
    if (width >= 880) expect(chip.x).toBeGreaterThan(title.x + title.width);
    else expect(chip.y).toBeGreaterThan(title.y + title.height - 1);
    // The rows share their tracks: every title starts on one edge, the row
    // with neither a time nor a chip included.
    const titles = await page
      .locator('ul.lia-rows > li > strong')
      .evaluateAll(nodes => nodes.map(node => Math.round(node.getBoundingClientRect().left)));
    expect(titles).toHaveLength(3);
    expect(new Set(titles).size).toBe(1);

    // A toned tile is tinted; a plain one is the paper.
    const tiles = page.locator('.lia-stat');
    const plain = await tiles.nth(0).evaluate(node => getComputedStyle(node).backgroundColor);
    const toned = await tiles.nth(1).evaluate(node => getComputedStyle(node).backgroundColor);
    expect(toned).not.toBe(plain);

    await expectNoOverflow(page, `composed page ${width}`);
    await keep(page, testInfo, `composed-${width}.png`);
  });
}

test('a composed page is drawn in the dark theme too', async ({
  page,
  authenticate,
  mockApi,
}, testInfo) => {
  await page.addInitScript(() => window.localStorage.setItem('theme', 'dark'));
  await authenticate();
  await mockApi(routes(COMPOSED_PAGE));
  await openAnswer(page, 'Quatre degrés mesurés, bien moins ressentis.', 'composed dark');
  await expect(page.locator('html')).toHaveClass(/dark/);
  await expectNoOverflow(page, 'composed page dark');
  await keep(page, testInfo, 'composed-dark-1280.png');
});

test('an answer of plain paragraphs keeps a bubble as wide as its words', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  await mockApi(routes(PLAIN_PARAGRAPH));
  await openAnswer(page, 'Bonjour, bien reçu.', 'plain paragraph');
  const layout = await measure(page);
  // Not a size container: it lends its bubble the width of its sentence.
  expect(layout.bubble).toBeGreaterThan(80);
  expect(layout.bubble).toBeLessThan(layout.column * 0.6);
});

for (const width of [1280, 390, 320]) {
  test(`an item's words drawn in its parts never overlap nor overflow at ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await page.setViewportSize({ width, height: 900 });
    await authenticate();
    await mockApi(routes(RUNS_IN_THEIR_PARTS));
    await openAnswer(page, 'la dernière entrée.', `runs ${width}`);

    const layout = await measure(page);
    expect(layout.pastTheAnswer).toEqual([]);
    const items = await page.locator('.lia-response').evaluate(root => {
      const parts = (li: Element) =>
        [...li.children].filter(child =>
          child.matches('strong, .lia-rows__text, .lia-rows__meta, .lia-chip, time, p')
        );
      const issues: string[] = [];
      for (const li of root.querySelectorAll('.lia-rows > li, .lia-timeline > li')) {
        const row = li.getBoundingClientRect();
        const drawn = parts(li).map(part => ({
          name: part.className || part.tagName,
          box: part.getBoundingClientRect(),
        }));
        for (const { name, box } of drawn) {
          // Each part has room: the title track of the routine measured 0 px.
          if (box.width < 1) issues.push(`${name} drawn 0 px wide`);
          if (box.right > row.right + 1) issues.push(`${name} past its row`);
        }
        for (let i = 0; i < drawn.length; i += 1) {
          for (let j = i + 1; j < drawn.length; j += 1) {
            const a = drawn[i].box;
            const b = drawn[j].box;
            const wide = Math.min(a.right, b.right) - Math.max(a.left, b.left);
            const tall = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
            if (wide > 1 && tall > 1) issues.push(`${drawn[i].name} drawn on ${drawn[j].name}`);
          }
        }
      }
      // An entry with no time starts on the edge of the entries that have one.
      const entries = [...root.querySelectorAll('.lia-timeline > li > p')];
      const edges = entries.map(entry => Math.round(entry.getBoundingClientRect().left));
      return { issues, edges };
    });
    expect(items.issues).toEqual([]);
    expect(new Set(items.edges).size).toBe(1);
    await expectNoOverflow(page, `runs in their parts ${width}`);
    await keep(page, testInfo, `runs-${width}.png`);
  });
}
