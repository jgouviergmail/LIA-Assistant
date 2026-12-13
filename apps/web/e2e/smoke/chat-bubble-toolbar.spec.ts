/**
 * LIA's answers show their icon actions on hover or selection (owner request 2026-12-12), in a
 * real browser: folded, a toolbar has no height and no opacity; a pointer resting on the bubble
 * shows it, leaving folds it; a click or a tap selects ONE bubble, a second one or Escape lets it
 * go; the keyboard shows it by reaching it; a trace opened keeps it shown; what the turn did stays
 * in sight. Nothing overflows, axe finds nothing blocking.
 */
import { readFileSync } from 'node:fs';
import path from 'node:path';

import type { Page } from '@playwright/test';

import { test, expect, waitForHydration, type MockRoute, type TestUser } from '../fixtures';
import {
  answerBubble,
  expectToolbarFolded,
  loadedChatRoutes,
  revealAnswerActions,
  toolbarShown,
} from '../fixtures/chat';
import { scanPage } from '../a11y/scan';
import { prepareTheme, awaitStyledPage, expectNoOverflow } from './overflow-report';

type Messages = Record<string, Record<string, Record<string, string>>>;

function locale(language: string): Messages {
  return JSON.parse(
    readFileSync(path.join(__dirname, `../../locales/${language}/translation.json`), 'utf8')
  ) as Messages;
}

const FIRST = 'Il pleuvra à 18 h, prends un parapluie.';
const SECOND = 'Ton rendez-vous de demain est confirmé.';

/** Two archived answers: the first with its trace, the second with what it did. */
const HISTORY = {
  messages: [
    {
      id: '00000000-0000-4000-8000-0000000000b1',
      role: 'assistant',
      content: FIRST,
      created_at: '2026-12-12T08:00:00Z',
      message_metadata: {
        message_db_id: '00000000-0000-4000-8000-0000000000b1',
        execution_trace: {
          steps: [{ emoji: '🌦️', i18n_key: 'get_weather_forecast', category: 'tool' }],
          duration_ms: 900,
        },
      },
    },
    {
      id: '00000000-0000-4000-8000-0000000000b2',
      role: 'assistant',
      content: SECOND,
      created_at: '2026-12-12T08:05:00Z',
      message_metadata: {
        message_db_id: '00000000-0000-4000-8000-0000000000b2',
        performed_effects: [
          {
            label_key: 'effects.labels.apply_labels_tool',
            values: { count: 1 },
            status: 'succeeded',
            tool_name: 'apply_labels_tool',
          },
        ],
      },
    },
  ],
  conversation_id: '00000000-0000-4000-8000-0000000000b0',
  total_count: 2,
  has_more: false,
  next_cursor: null,
};

const samples = [
  { language: 'fr', width: 1280, theme: 'light' },
  { language: 'en', width: 1280, theme: 'dark' },
] as const;

/** The two fixtures a chat page is opened with. */
interface ChatFixtures {
  authenticate: (overrides?: Partial<TestUser>) => Promise<TestUser>;
  mockApi: (routes: MockRoute[]) => Promise<void>;
}

async function openChat(
  page: Page,
  { authenticate, mockApi }: ChatFixtures,
  { language, theme }: { language: string; theme: NonNullable<TestUser['theme']> }
): Promise<void> {
  await prepareTheme(page, theme);
  await authenticate({ language, theme });
  await mockApi([
    ...loadedChatRoutes(),
    { url: '**/api/v1/conversations/me/messages*', json: HISTORY },
  ]);
  await page.goto(`/${language}/dashboard/chat`, { waitUntil: 'domcontentloaded' });
  await waitForHydration(page);
  await awaitStyledPage(page, `bubble toolbar ${theme}`);
}

for (const sample of samples) {
  test(`icon actions on hover, selection and focus ${sample.language} ${sample.theme}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const words = locale(sample.language).chat;
    await page.setViewportSize({ width: sample.width, height: 900 });
    await openChat(page, { authenticate, mockApi }, sample);
    const first = answerBubble(page, FIRST);
    const second = answerBubble(page, SECOND);

    // Folded: no height, no opacity — and what the turn did stays in sight.
    await expectToolbarFolded(first);
    await expectToolbarFolded(second);
    await expect(second.getByRole('region', { name: words.effects.title })).toBeVisible();
    await page.screenshot({
      path: test.info().outputPath(`bubble-toolbar-${sample.language}-${sample.theme}-folded.png`),
      fullPage: false,
    });

    // A pointer resting on the bubble shows its actions; leaving folds them.
    await first.getByText(FIRST).hover();
    await expect.poll(() => toolbarShown(first)).toBe(true);
    await expect(first.getByRole('button', { name: words.message.copy })).toBeVisible();
    await page.mouse.move(2, 2);
    await expectToolbarFolded(first);

    // A click selects ONE bubble; another moves the selection; Escape lets it go.
    await revealAnswerActions(page, SECOND);
    await page.mouse.move(2, 2);
    await expect.poll(() => toolbarShown(second)).toBe(true);
    await expectToolbarFolded(first);
    await revealAnswerActions(page, FIRST);
    await page.mouse.move(2, 2);
    await expectToolbarFolded(second);
    await page.keyboard.press('Escape');
    await expectToolbarFolded(first);

    // A trace opened keeps the actions shown, the pointer gone.
    await revealAnswerActions(page, FIRST);
    const trace = first.getByRole('button', { name: words.trace.aria_toggle });
    await trace.click();
    await expect(trace).toHaveAttribute('aria-expanded', 'true');
    await page.keyboard.press('Escape');
    await page.mouse.move(2, 2);
    await expect.poll(() => toolbarShown(first)).toBe(true);
    await trace.click();
    await expect(trace).toHaveAttribute('aria-expanded', 'false');
    // A key was pressed while the toggle held the focus: its ring shows, and a ring on a
    // control of the toolbar keeps it shown. The person goes back to the field: it folds.
    await page.getByRole('textbox').first().focus();
    await page.mouse.move(2, 2);
    await expectToolbarFolded(first);

    // The keyboard reaches the folded actions, backwards from the field, and reaching them
    // shows them.
    const copy = first.getByRole('button', { name: words.message.copy });
    await page.getByRole('textbox').first().focus();
    for (let press = 0; press < 60; press += 1) {
      if (await copy.evaluate(node => node === document.activeElement)) break;
      await page.keyboard.press('Shift+Tab');
    }
    await expect(copy).toBeFocused();
    await expect.poll(() => toolbarShown(first)).toBe(true);

    await expectNoOverflow(page, `bubble toolbar ${sample.theme}`);
    const scan = await scanPage(page, test.info(), `bubble toolbar ${sample.theme}`);
    expect(scan.blocking, scan.summary).toEqual([]);
    await page.screenshot({
      path: test.info().outputPath(`bubble-toolbar-${sample.language}-${sample.theme}.png`),
      fullPage: false,
    });
  });
}

test.describe('on a touch screen', () => {
  // `isMobile` is Chromium's alone: the touch journey runs where it can be emulated.
  test.skip(({ browserName }) => browserName !== 'chromium', 'touch emulation is Chromium-only');
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });

  test('a tap selects a bubble, a second tap or a tap elsewhere lets it go', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const words = locale('fr').chat;
    await openChat(page, { authenticate, mockApi }, { language: 'fr', theme: 'oled' });
    const first = answerBubble(page, FIRST);
    const second = answerBubble(page, SECOND);
    await expectToolbarFolded(first);
    const shadow = (bubble: typeof first) =>
      bubble.evaluate(element => getComputedStyle(element).boxShadow);
    const resting = await shadow(second);

    await first.getByText(FIRST).tap();
    await expect.poll(() => toolbarShown(first)).toBe(true);
    await page.screenshot({
      path: test.info().outputPath('bubble-toolbar-fr-oled-touch-selected.png'),
      fullPage: false,
    });
    // A chip of the bubble acts, and keeps the bubble selected.
    await first.getByRole('button', { name: words.message.copy }).tap();
    await expect(first).toHaveAttribute('data-selected', '');
    await second.getByText(SECOND).tap();
    await expect.poll(() => toolbarShown(second)).toBe(true);
    await expectToolbarFolded(first);
    // Elsewhere on the same bubble: two quick taps on one spot are a double tap, which
    // picks a word and leaves the selection as it is.
    await second.getByRole('region', { name: words.effects.title }).tap();
    await expectToolbarFolded(second);
    // A finger leaves no « hover » behind: the bubble let go loses its glow too.
    await expect.poll(() => shadow(second)).toBe(resting);

    await expectNoOverflow(page, 'bubble toolbar touch');
    await page.screenshot({
      path: test.info().outputPath('bubble-toolbar-fr-oled-touch.png'),
      fullPage: false,
    });
  });
});
