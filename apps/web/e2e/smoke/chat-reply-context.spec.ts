/**
 * « Répondre » under every archived answer (ADR-381 amendment 2026-12-11), in a real
 * browser: Reply opens the action row, always first, before Copy (owner request
 * 2026-12-12); a press shows the band above the composer and gives the field the caret;
 * the send names the message, never its words; the sent bubble shows what it answered
 * once archived; the band's cross takes a reply away before it leaves. The main path is
 * keyboard only, nothing overflows, axe finds nothing blocking.
 *
 * When the turn left an execution trace, its summary ends the row; a phone reads it as
 * the count alone, so a 390 px row holds on one line (owner request 2026-12-12).
 */
import type { Page } from '@playwright/test';
import { test, expect, waitForHydration } from '../fixtures';
import { loadedChatRoutes, revealAnswerActions } from '../fixtures/chat';
import { appConfig } from '../fixtures/dashboard-shell';
import { scanPage } from '../a11y/scan';
import { prepareTheme, awaitStyledPage, expectNoOverflow } from './overflow-report';

const ANSWER_ID = '00000000-0000-4000-8000-0000000000e1';
const PERSON_ID = '00000000-0000-4000-8000-0000000000e2';
const ANSWER = 'Il pleuvra à 18 h. Tu prends un parapluie ?';
const WORDS = 'Oui, je le prends.';

const samples = [
  {
    language: 'fr',
    width: 1280,
    theme: 'light',
    copy: 'Copier le message',
    reply: 'Répondre',
    band: 'En réponse à LIA',
    remove: 'Ne plus répondre à ce message',
    quote: 'En réponse à',
  },
  {
    language: 'en',
    width: 390,
    theme: 'dark',
    copy: 'Copy message',
    reply: 'Reply',
    band: 'Replying to LIA',
    remove: 'Stop replying to this message',
    quote: 'In reply to',
  },
  {
    language: 'de',
    width: 320,
    theme: 'oled',
    copy: 'Nachricht kopieren',
    reply: 'Antworten',
    band: 'Antwort an LIA',
    remove: 'Nicht mehr auf diese Nachricht antworten',
    quote: 'Antwort auf',
  },
] as const;

/** The thread as the server holds it: the answer, then the person's reply once sent. */
function history(sent: boolean) {
  const messages: Record<string, unknown>[] = [
    {
      id: ANSWER_ID,
      role: 'assistant',
      content: ANSWER,
      created_at: '2026-12-11T08:02:00Z',
      message_metadata: { run_id: 'run-e1' },
    },
  ];
  if (sent)
    messages.push({
      id: PERSON_ID,
      role: 'user',
      content: WORDS,
      created_at: '2026-12-11T17:20:00Z',
      message_metadata: {
        run_id: 'run-e2',
        reply_to: {
          version: 1,
          message_id: ANSWER_ID,
          written_at: '2026-12-11T08:02:00+00:00',
          excerpt: ANSWER,
        },
      },
    });
  return {
    messages,
    conversation_id: '00000000-0000-4000-8000-0000000000e0',
    total_count: messages.length,
    has_more: false,
    next_cursor: null,
  };
}

async function box(page: Page, name: string) {
  const found = await page.getByRole('button', { name, exact: true }).first().boundingBox();
  if (!found) throw new Error(`No box for ${name}`);
  return found;
}

for (const sample of samples) {
  test(`reply to an answer ${sample.language} ${sample.width} ${sample.theme}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const bodies: Record<string, unknown>[] = [];
    await page.setViewportSize({ width: sample.width, height: 900 });
    await prepareTheme(page, sample.theme);
    await authenticate({ language: sample.language, theme: sample.theme });
    await mockApi([
      ...loadedChatRoutes(),
      {
        url: '**/api/v1/conversations/me/messages*',
        handler: async route =>
          route.fulfill({
            status: 200,
            contentType: 'application/json',
            body: JSON.stringify(history(bodies.length > 0)),
          }),
      },
      {
        url: '**/api/v1/agents/chat/stream',
        method: 'POST',
        handler: async route => {
          bodies.push(route.request().postDataJSON());
          await route.fulfill({
            status: 200,
            contentType: 'text/event-stream',
            body:
              'data: {"type":"token","content":"Bonne idée."}\n\n' +
              'data: {"type":"done","content":"","metadata":{}}\n\n',
          });
        },
      },
    ]);
    await page.goto(`/${sample.language}/dashboard/chat`, { waitUntil: 'domcontentloaded' });
    await waitForHydration(page);
    await awaitStyledPage(page, `reply ${sample.theme}`);
    // The answer's icon actions show once it is selected (owner request 2026-12-12).
    await revealAnswerActions(page, ANSWER);

    // Reply opens the action row, Copy right after it on its line.
    const reply = page.getByRole('button', { name: sample.reply, exact: true });
    await expect(reply).toBeVisible();
    const row = reply.locator('xpath=..');
    const [replyBox, rowBox, copyBox] = [
      await reply.boundingBox(),
      await row.boundingBox(),
      await box(page, sample.copy),
    ];
    expect(Math.abs(replyBox!.x - rowBox!.x)).toBeLessThan(2);
    expect(Math.abs(replyBox!.y - copyBox.y)).toBeLessThan(2);
    const gap = copyBox.x - (replyBox!.x + replyBox!.width);
    expect(gap).toBeGreaterThanOrEqual(0);
    expect(gap).toBeLessThan(12);

    // Keyboard only: Reply sets the band and hands the field the caret.
    await reply.focus();
    await page.keyboard.press('Enter');
    const band = page.getByRole('group', { name: sample.band });
    await expect(band).toBeVisible();
    await expect(band).toContainText(ANSWER);
    const field = page.getByRole('textbox').first();
    await expect(field).toBeFocused();
    await expect(field).toHaveValue('');
    await page.keyboard.type(WORDS);
    await page.keyboard.press('Enter');

    // The send names the message, never its words; the band leaves with it.
    await expect.poll(() => bodies.length).toBe(1);
    expect(bodies[0].message).toBe(WORDS);
    expect(bodies[0].context).toMatchObject({
      reply_to: { version: 1, message_id: ANSWER_ID },
    });
    expect(JSON.stringify(bodies[0])).not.toContain('parapluie');
    await expect(band).toHaveCount(0);

    // The sent bubble says what it answered.
    const sentQuote = page.getByText(sample.quote, { exact: true });
    await expect(sentQuote.first()).toBeVisible();
    await expect(page.getByText(WORDS, { exact: true })).toBeVisible();

    // The band's cross takes a reply away before it leaves.
    await revealAnswerActions(page, ANSWER);
    await reply.first().click();
    await expect(band).toBeVisible();
    await page.getByRole('button', { name: sample.remove }).click();
    await expect(band).toHaveCount(0);

    await expectNoOverflow(page, `reply ${sample.theme}`);
    const scan = await scanPage(page, test.info(), `reply ${sample.theme}`);
    expect(scan.blocking, scan.summary).toEqual([]);
    await page.screenshot({
      path: test.info().outputPath(`reply-${sample.language}-${sample.theme}.png`),
      fullPage: false,
    });
  });
}

/** An answer whose turn ran two steps in 41.9 s: its row ends with the trace's summary. */
const TRACED_ID = '00000000-0000-4000-8000-0000000000e3';
const TRACED = 'Ton rendez-vous de mardi est confirmé.';

/**
 * `oneLine`: the row's seven chips (Reply first) and the phone's summary need about
 * 300 px, which a 390 px phone's bubble gives; a 320 px one cannot, and the summary then
 * wraps alone under the chips, still at the right end.
 */
const tracedSamples = [
  {
    language: 'fr',
    width: 390,
    theme: 'light',
    copy: 'Copier le message',
    reply: 'Répondre',
    toggle: "Afficher les détails d'exécution",
    summary: '2 · 41,9 s',
    oneLine: true,
  },
  {
    language: 'de',
    width: 320,
    theme: 'oled',
    copy: 'Nachricht kopieren',
    reply: 'Antworten',
    toggle: 'Ausführungsdetails anzeigen',
    summary: '2 · 41,9 s',
    oneLine: false,
  },
  {
    language: 'en',
    width: 1280,
    theme: 'dark',
    copy: 'Copy message',
    reply: 'Reply',
    toggle: 'Show execution details',
    summary: '2 steps · 41.9s',
    oneLine: true,
  },
] as const;

/** The vertical middle of a box: a chip and the summary's smaller text share it. */
function middle(found: { y: number; height: number }): number {
  return found.y + found.height / 2;
}

for (const sample of tracedSamples) {
  test(`reply first, trace summary last ${sample.language} ${sample.width} ${sample.theme}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: sample.width, height: 900 });
    await prepareTheme(page, sample.theme);
    // A phone has a share sheet: the row then carries every chip a phone shows.
    await page.addInitScript(() => {
      Object.defineProperty(navigator, 'share', {
        configurable: true,
        value: async () => undefined,
      });
    });
    await authenticate({ language: sample.language, theme: sample.theme });
    await mockApi([
      ...loadedChatRoutes(),
      // An instance that keeps answers: the row carries the bookmark too.
      {
        url: '**/api/v1/config',
        json: { ...appConfig, features: { ...appConfig.features, bookmarks_enabled: true } },
      },
      { url: '**/api/v1/bookmarks/state', json: { message_ids: {} } },
      {
        url: '**/api/v1/conversations/me/messages*',
        json: {
          messages: [
            {
              id: TRACED_ID,
              role: 'assistant',
              content: TRACED,
              created_at: '2026-12-12T08:02:00Z',
              message_metadata: {
                run_id: 'run-e3',
                execution_trace: {
                  steps: [
                    { emoji: '🧭', i18n_key: 'router_decision', category: 'system' },
                    { emoji: '💬', i18n_key: 'response_generation', category: 'agent' },
                  ],
                  duration_ms: 41_900,
                },
              },
            },
          ],
          conversation_id: '00000000-0000-4000-8000-0000000000e0',
          total_count: 1,
          has_more: false,
          next_cursor: null,
        },
      },
    ]);
    await page.goto(`/${sample.language}/dashboard/chat`, { waitUntil: 'domcontentloaded' });
    await waitForHydration(page);
    await awaitStyledPage(page, `traced reply ${sample.theme}`);
    await revealAnswerActions(page, TRACED);

    const reply = page.getByRole('button', { name: sample.reply, exact: true });
    const toggle = page.getByRole('button', { name: sample.toggle, exact: true });
    await expect(reply).toBeVisible();
    await expect(toggle).toBeVisible();
    const row = toggle.locator('xpath=ancestor::div[contains(@class, "chat-bubble-toolbar-row")]');
    const [replyBox, toggleBox, rowBox, copyBox] = [
      await reply.boundingBox(),
      await toggle.boundingBox(),
      await row.boundingBox(),
      await box(page, sample.copy),
    ];
    test.info().annotations.push({
      type: 'row',
      description:
        `row ${rowBox!.width.toFixed(0)} px; copy ${middle(copyBox).toFixed(0)}, ` +
        `reply ${replyBox!.x.toFixed(0)}+${replyBox!.width.toFixed(0)} @${middle(replyBox!).toFixed(0)}, ` +
        `summary ${toggleBox!.x.toFixed(0)}+${toggleBox!.width.toFixed(0)} @${middle(toggleBox!).toFixed(0)}`,
    });

    // A phone reads the count alone, a wider screen the count's word too; a number
    // is written in the app's language.
    expect.soft((await toggle.innerText()).replace(/\s+/g, ' ').trim()).toBe(sample.summary);
    // Reply opens the row, Copy right after it on its line...
    expect.soft(Math.abs(replyBox!.x - rowBox!.x)).toBeLessThan(2);
    expect.soft(Math.abs(middle(replyBox!) - middle(copyBox))).toBeLessThan(2);
    const gap = copyBox.x - (replyBox!.x + replyBox!.width);
    expect.soft(gap).toBeGreaterThanOrEqual(0);
    expect.soft(gap).toBeLessThan(12);
    // ...and the summary ends it, on their line where the row has room, a 390 px
    // phone's included; alone under the chips otherwise.
    expect
      .soft(Math.abs(toggleBox!.x + toggleBox!.width - (rowBox!.x + rowBox!.width)))
      .toBeLessThan(2);
    if (sample.oneLine)
      expect.soft(Math.abs(middle(toggleBox!) - middle(copyBox))).toBeLessThan(2);
    else expect.soft(middle(toggleBox!)).toBeGreaterThan(copyBox.y + copyBox.height);

    await expectNoOverflow(page, `traced reply ${sample.theme}`);
    const scan = await scanPage(page, test.info(), `traced reply ${sample.theme}`);
    expect(scan.blocking, scan.summary).toEqual([]);
    await page.screenshot({
      path: test.info().outputPath(`traced-reply-${sample.language}-${sample.width}.png`),
      fullPage: false,
    });
  });
}
