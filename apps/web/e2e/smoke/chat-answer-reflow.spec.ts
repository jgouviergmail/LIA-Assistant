/**
 * An answer recomposes with the window, never against it (owner, 2026-11-26:
 * « pourquoi ce n'est pas simplement responsive ? »).
 *
 * Measured before: the lead of a composed answer fitted one line from a 1052 px
 * window, took two below it, then fitted one line AGAIN below 880 px. Three
 * settings followed the window instead of the room the words have: the text
 * was 13 px under 880 px and 14 px above, while the bubble lost 119 px there
 * (the avatar's column, the thread's 8 → 24 px gutter, the 95 % beside the
 * avatar); and the page's gutter stepped 16 → 24 → 32 px at 640 and 1024 px,
 * so widening the window narrowed the answer by 10 and 14 px. The last word of
 * a full line (an emoji flag Windows draws as two letters) stood alone below it.
 *
 * Now: one text size at every width, gutters that grow with the window
 * (`gutter-page`, `gutter-chat`), and no paragraph ending on a lone word. One
 * step remains, declared: at 880 px the avatar takes its column beside the
 * answer (ADR-177, 2026-10-22). Geometry, so a browser is the only oracle.
 */
import type { Page } from '@playwright/test';

import { test, expect, loadedChatRoutes, type MockRoute } from '../fixtures';
import { expectNoOverflow } from './overflow-report';

/** The window where the avatar comes beside the answer: `--breakpoint-mobile`. */
const AVATAR_BESIDE = 880;

/** The answer of the report, verbatim: a lead, a section, a list. */
const LEAD_ANSWER: MockRoute = {
  url: '**/api/v1/conversations/me/messages*',
  json: {
    messages: [
      {
        id: '00000000-0000-4000-8000-00000000r0f1',
        role: 'assistant',
        content:
          '<div class="lia-response"><div class="lia-lead">' +
          '<p class="lia-lead__kicker">Boîte de réception</p>' +
          '<p class="lia-lead__title">Irie, frère ! Voici tes <strong>5 derniers e-mails reçus</strong>, les cartes sont juste en dessous.</p>' +
          "<p>Un reçu, une alerte technique, une confirmation d'envoi, une newsletter et un message à se méfier. Jah veille sur ta boîte. 🇯🇲</p>" +
          '</div><h2><span class="material-symbols-outlined">lightbulb</span>Ce qu’il faut retenir</h2>' +
          '<ul><li>Le reçu <strong>Lunch Flow</strong> est le plus récent et n’a pas encore reçu de réponse.</li></ul></div>',
        created_at: '2026-11-26T14:47:44Z',
      },
    ],
    conversation_id: '00000000-0000-4000-8000-00000000c0f1',
    total_count: 1,
    has_more: false,
    next_cursor: null,
  },
};

/** Every width from a small phone to a wide laptop, every `step` pixels. */
function sweep(from: number, to: number, step: number): number[] {
  const widths: number[] = [];
  for (let width = from; width <= to; width += step) widths.push(width);
  return widths;
}

interface Drawn {
  bubble: number;
  fontSize: string;
  titleLines: number;
  leadLines: number;
  /** Words on the lead paragraph's last line. */
  leadLastLine: number;
}

/** What the answer draws at the current width: words located one by one by a Range. */
function measure(page: Page): Promise<Drawn> {
  return page.evaluate(() => {
    const lines = (element: Element): string[][] => {
      const rows: { top: number; words: string[] }[] = [];
      const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        const text = node.textContent ?? '';
        for (const match of text.matchAll(/\S+/g)) {
          const range = document.createRange();
          range.setStart(node, match.index ?? 0);
          range.setEnd(node, (match.index ?? 0) + match[0].length);
          const top = range.getBoundingClientRect().top;
          const row = rows.find(candidate => Math.abs(candidate.top - top) <= 4);
          if (row) row.words.push(match[0]);
          else rows.push({ top, words: [match[0]] });
        }
      }
      return rows.sort((a, b) => a.top - b.top).map(row => row.words);
    };
    const bubble = document.querySelector('.message-bubble-assistant');
    const text = document.querySelector('.message-bubble-assistant .markdown-content');
    const title = document.querySelector('.lia-lead__title');
    const lead = document.querySelector('.lia-lead > p:last-child');
    if (!bubble || !text || !title || !lead) throw new Error('the answer is not drawn');
    const leadRows = lines(lead);
    return {
      bubble: bubble.getBoundingClientRect().width,
      fontSize: getComputedStyle(text).fontSize,
      titleLines: lines(title).length,
      leadLines: leadRows.length,
      leadLastLine: leadRows[leadRows.length - 1]?.length ?? 0,
    };
  });
}

async function openLeadAnswer(
  page: Page,
  authenticate: () => Promise<unknown>,
  mockApi: (routes: MockRoute[]) => Promise<void>
): Promise<void> {
  await authenticate();
  await mockApi([...loadedChatRoutes(), LEAD_ANSWER]);
  await page.goto('/fr/dashboard/chat');
  await expect(page.locator('.lia-lead__title')).toBeVisible();
}

/** Each width of `widths`, widest first, with what the answer draws there. */
async function walk(page: Page, widths: number[]): Promise<{ width: number; drawn: Drawn }[]> {
  const seen: { width: number; drawn: Drawn }[] = [];
  for (const width of [...widths].sort((a, b) => b - a)) {
    await page.setViewportSize({ width, height: 900 });
    seen.push({ width, drawn: await measure(page) });
  }
  return seen;
}

test('an answer reads at one size on every screen', async ({ page, authenticate, mockApi }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await openLeadAnswer(page, authenticate, mockApi);

  const sizes = new Set<string>();
  for (const { drawn } of await walk(page, [320, 390, 640, 879, 880, 1023, 1024, 1280])) {
    sizes.add(drawn.fontSize);
  }
  expect([...sizes], 'the text size of an answer across widths').toHaveLength(1);
});

test('widening the window never narrows the answer, the avatar’s column apart', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await openLeadAnswer(page, authenticate, mockApi);

  const seen = (await walk(page, sweep(320, 1280, 4))).reverse();
  for (let index = 1; index < seen.length; index += 1) {
    const narrower = seen[index - 1];
    const wider = seen[index];
    if (narrower.width < AVATAR_BESIDE && wider.width >= AVATAR_BESIDE) continue;
    expect(
      wider.drawn.bubble,
      `the answer at ${wider.width}px against ${narrower.width}px`
    ).toBeGreaterThanOrEqual(narrower.drawn.bubble - 0.5);
  }
  await expectNoOverflow(page, 'chat 1280px');
});

test('the lead only gains lines as the window narrows, and never ends on a lone word', async ({
  page,
  authenticate,
  mockApi,
  browserName,
}) => {
  // `text-wrap-style: pretty` is what keeps the last word company; Firefox has none.
  test.skip(browserName === 'firefox', 'Firefox does not implement text-wrap-style: pretty');
  await page.setViewportSize({ width: 1280, height: 900 });
  await openLeadAnswer(page, authenticate, mockApi);

  // Widest first. For THIS lead the avatar's switch changes nothing either: a
  // shorter sentence may still lose a line there, the one step left by design.
  const seen = await walk(page, sweep(320, 1280, 4));
  for (let index = 1; index < seen.length; index += 1) {
    const wider = seen[index - 1];
    const narrower = seen[index];
    const at = `${narrower.width}px against ${wider.width}px`;
    expect(narrower.drawn.titleLines, `title lines at ${at}`).toBeGreaterThanOrEqual(
      wider.drawn.titleLines
    );
    expect(narrower.drawn.leadLines, `lead lines at ${at}`).toBeGreaterThanOrEqual(
      wider.drawn.leadLines
    );
  }
  for (const { width, drawn } of seen) {
    if (drawn.leadLines > 1) {
      expect(drawn.leadLastLine, `words on the lead's last line at ${width}px`).toBeGreaterThan(1);
    }
  }
});
