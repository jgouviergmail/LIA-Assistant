/**
 * The Media cards in a chat answer (lot F, 2026-11-27): a broadcast of the TV guide and a
 * film of the cinema, as the backend renders them (`card_reference_corpus.json`, built by
 * the real producers), read through the chat's sanitizer and Markdown.
 *
 * What is held: the guide's still and TMDB's poster load through the API with the
 * session (an `/api/v1/` image is asked with its credentials under COEP); a wide card lays
 * the still and the poster beside the facts, a phone's card lays the still above and the
 * film's reading under its poster, on the card's whole width; nothing overflows at a
 * doubled text size; each card names its publisher; a film detail says where it airs on TV,
 * on the guide's clock, while a saved Cinema film carries no TV commentary; the cards pass
 * a scoped axe audit. Every layout is
 * photographed for the owner's review.
 */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import AxeBuilder from '@axe-core/playwright';
import type { Locator, Page } from '@playwright/test';
import { test, expect, waitForHydration } from '../fixtures';
import { loadedChatRoutes } from '../fixtures/chat';
import { awaitStyledPage, expectNoOverflow, prepareTheme } from './overflow-report';

const references: { id: string; language: string; html: string }[] = JSON.parse(
  readFileSync(
    path.join(
      __dirname,
      '../../../api/tests/unit/domains/agents/display/card_reference_corpus.json'
    ),
    'utf8'
  )
);

/** A flat picture: the cards' frames are measured, not the photographs. */
const PICTURE =
  '<svg xmlns="http://www.w3.org/2000/svg" width="342" height="513"><rect width="342" height="513" fill="#5b6b8c"/></svg>';

function answerOf(language: string): string {
  const html = ['broadcasts', 'films'].map(id => {
    const reference = references.find(item => item.id === id && item.language === language);
    if (!reference) throw new Error(`Missing the backend's ${id} reference in ${language}`);
    return reference.html;
  });
  return html.join('\n');
}

interface Box {
  left: number;
  right: number;
  top: number;
  bottom: number;
}

for (const sample of [
  { language: 'fr', width: 1280, theme: 'light', scale: 1 },
  { language: 'en', width: 1280, theme: 'dark', scale: 1 },
  { language: 'fr', width: 390, theme: 'light', scale: 1 },
  { language: 'zh-CN', width: 390, theme: 'oled', scale: 1 },
  { language: 'de', width: 320, theme: 'dark', scale: 2 },
] as const) {
  const lng = sample.language === 'zh-CN' ? 'zh' : sample.language;
  test(`media cards ${sample.language} ${sample.width} ${sample.theme} scale ${sample.scale}`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: sample.width, height: 1400 });
    await prepareTheme(page, sample.theme);
    await authenticate({ language: lng, theme: sample.theme, response_display_mode: 'html_cards' });
    await mockApi([
      ...loadedChatRoutes(),
      {
        url: '**/api/v1/conversations/me/messages*',
        json: {
          messages: [
            {
              id: '00000000-0000-4000-8000-0000000ed1a1',
              role: 'assistant',
              content: answerOf(sample.language),
              created_at: '2026-11-08T12:00:00Z',
              metadata: null,
            },
          ],
          conversation_id: '00000000-0000-4000-8000-0000000ed1a2',
          total_count: 1,
          has_more: false,
          next_cursor: null,
        },
      },
    ]);
    const pictures: { url: string; mode: string }[] = [];
    await page.route('**/api/v1/media/images/**', async route => {
      const request = route.request();
      pictures.push({ url: request.url(), mode: (await request.allHeaders())['sec-fetch-mode'] });
      await route.fulfill({
        contentType: 'image/svg+xml',
        body: PICTURE,
        headers: {
          'Access-Control-Allow-Origin': new URL(page.url()).origin,
          'Access-Control-Allow-Credentials': 'true',
        },
      });
    });
    await page.goto(`/${lng}/dashboard/chat`, { waitUntil: 'domcontentloaded' });
    await waitForHydration(page);
    await awaitStyledPage(page, 'media cards');
    await page.evaluate(
      scale => document.documentElement.style.setProperty('--lia-text-scale', String(scale)),
      sample.scale
    );

    const broadcasts = page.locator('.lia-card.lia-broadcast');
    const films = page.locator('.lia-card.lia-film');
    await expect(broadcasts).toHaveCount(2);
    await expect(films).toHaveCount(4);

    // The still and the posters are the API's image proxy's, painted. The chat resolves
    // them through `apiImageProps`: against the API origin, with the session, wherever
    // the API is another origin; this harness serves both from one, so no CORS mode.
    for (const image of await page.locator('.lia-broadcast__image, .lia-film__image').all()) {
      await expect(image).toHaveAttribute('src', /\/api\/v1\/media\/images\//);
      // A picture loads when it nears the screen (`loading="lazy"`), and the chat holds its
      // thread at its end: on a long answer at a phone's width and a doubled text, the first
      // card's still stays beyond Chrome's look-ahead. What is held here is the picture's
      // way through the API, so it is asked at once.
      await image.evaluate(element => {
        (element as HTMLImageElement).loading = 'eager';
      });
      const src = await image.getAttribute('src');
      await expect
        .poll(() => image.evaluate(element => (element as HTMLImageElement).naturalWidth), {
          message: `the picture ${src} is painted`,
        })
        .toBeGreaterThan(0);
    }
    expect(pictures.length).toBeGreaterThanOrEqual(3);

    // The guide's clock, the TMDB page, the trailer, the publishers.
    const rich = broadcasts.first();
    // The guide's 21:10, written as the reader's language writes an hour.
    await expect(rich.locator('time').first()).toHaveText(
      sample.language === 'en' ? '9:10 PM' : '21:10'
    );
    await expect(rich.locator('.lia-card__source a')).toHaveText('Guide public');
    await expect(films.nth(1).locator('a.lia-card-top__title')).toHaveAttribute(
      'href',
      'https://www.themoviedb.org/movie/603'
    );
    await expect(films.nth(1).locator('a.lia-film__trailer')).toHaveAttribute('target', '_blank');
    for (const film of await films.all())
      await expect(film.locator('.lia-card__source')).toHaveText('TMDB');
    // Where it airs, on the guide's clock: 19:55 UTC is 20:55 in Paris, « 8:55 PM ».
    const onTv = films.nth(1).locator('.lia-film__airings li');
    await expect(onTv).toHaveCount(2);
    await expect(onTv.first().locator('time')).toHaveText(
      sample.language === 'en' ? '8:55 PM' : '20:55'
    );
    await expect(films.nth(1).locator('.lia-film__airings-more')).toBeVisible();
    // Its lines start on their label's edge, whatever the answer's prose does to a list.
    const indent = await films.nth(1).evaluate(card => {
      const edge = (selector: string) => card.querySelector(selector)!.getBoundingClientRect().left;
      return edge('.lia-film__airings li') - edge('.lia-film__on-tv-label');
    });
    expect(Math.abs(indent)).toBeLessThanOrEqual(1);
    // The fourth reference is a Cinema watchlist snapshot: its producer deliberately
    // omits TV schedules, including when a legacy row still carries airing fields.
    await expect(films.nth(3).locator('.lia-film__on-tv')).toHaveCount(0);

    // A French synopsis for a reader of another language is said so, BEFORE its words, which
    // carry their own language; the French reader is told nothing.
    const reading = films.nth(1).locator('.lia-film__reading');
    const note = reading.locator('.lia-film__overview-note');
    const synopsis = reading.locator('.lia-film__synopsis');
    await expect(synopsis).toHaveAttribute('lang', 'fr');
    if (sample.language === 'fr') {
      await expect(note).toHaveCount(0);
    } else {
      await expect(note).toBeVisible();
      const placed = await reading.evaluate(region => {
        const top = (selector: string) => region.querySelector(selector)!.getBoundingClientRect();
        const said = top('.lia-film__overview-note');
        const words = top('.lia-film__synopsis');
        return { above: said.bottom <= words.top + 1, gap: words.top - said.bottom };
      });
      // Drawn against the words it is about: above them, closer than the reading's rhythm.
      expect(placed.above).toBe(true);
      expect(placed.gap).toBeLessThan(8);
    }

    // A wide card lays its picture beside the facts; a phone's card above, and a
    // film's reading under its poster on the card's whole width.
    const layout = await page.evaluate(() => {
      const box = (selector: string, root: Element): Box | null => {
        const element = root.querySelector(selector);
        if (!element) return null;
        const rect = element.getBoundingClientRect();
        return { left: rect.left, right: rect.right, top: rect.top, bottom: rect.bottom };
      };
      const broadcast = document.querySelector('.lia-card.lia-broadcast')!;
      const film = document.querySelectorAll('.lia-card.lia-film')[1];
      return {
        still: box('.lia-broadcast__picture', broadcast)!,
        facts: box('.lia-broadcast__facts', broadcast)!,
        poster: box('.lia-film__poster', film)!,
        lead: box('.lia-film__lead', film)!,
        reading: box('.lia-film__reading', film)!,
        body: box('.lia-film__body', film)!,
      };
    });
    const wide = sample.width >= 1280;
    // A small phone with a doubled text has no room for the words beside the poster: it
    // stands above them, and no word is broken in a column a few letters wide.
    const stacked = sample.width === 320;
    if (wide) {
      expect(layout.still.right).toBeLessThanOrEqual(layout.facts.left);
      expect(layout.reading.left).toBeGreaterThanOrEqual(layout.poster.right);
    } else {
      expect(layout.still.bottom).toBeLessThanOrEqual(layout.facts.top + 1);
      expect(layout.reading.top).toBeGreaterThanOrEqual(layout.poster.bottom - 1);
      expect(Math.abs(layout.reading.left - layout.body.left)).toBeLessThanOrEqual(1);
    }
    if (stacked) {
      expect(layout.lead.top).toBeGreaterThanOrEqual(layout.poster.bottom - 1);
      expect(Math.abs(layout.lead.left - layout.body.left)).toBeLessThanOrEqual(1);
    } else {
      expect(layout.lead.left).toBeGreaterThanOrEqual(layout.poster.right);
    }

    await expectNoOverflow(page, `media cards ${sample.width} ${sample.theme} ${sample.scale}`);
    // The measure is proven on a word planted wider than a card, then on the cards.
    await page.evaluate(() => {
      const probe = document.createElement('span');
      probe.className = 'zz-spill-probe';
      probe.style.whiteSpace = 'nowrap';
      probe.textContent = 'W'.repeat(240);
      document.querySelector('.lia-card.lia-film')?.append(probe);
    });
    expect(await spillsOf(page)).toContainEqual(expect.stringContaining('WWWW'));
    await page.evaluate(() => document.querySelector('.zz-spill-probe')?.remove());
    expect(await spillsOf(page), 'everything inside its card').toEqual([]);
    const scan = await new AxeBuilder({ page })
      .include('.lia-broadcast')
      .include('.lia-film')
      .withTags(['wcag2a', 'wcag2aa', 'wcag21aa'])
      .analyze();
    expect(scan.violations).toEqual([]);

    const photographs = [
      ['broadcast', rich],
      ['broadcast-bare', broadcasts.nth(1)],
      ['film-listed', films.first()],
      ['film', films.nth(1)],
      ['film-unrated', films.nth(2)],
      ['film-kept', films.nth(3)],
    ] as const;
    await photograph(
      page,
      photographs.map(([name, card]) => [
        `media-${name}-${sample.language}-${sample.width}-${sample.theme}.png`,
        card,
      ])
    );
  });
}

/**
 * What spills out of a Media card's content box. The shell clips a card
 * (`overflow: clip`), which hides an overflow from the page-wide report, so every WORD
 * and every picture, link and chip is held inside its card's content box here. Words,
 * not lines: a space a `pre-wrap` text keeps at a line's end hangs past the edge it
 * wraps at, and is no overflow; a word too wide for its line is one.
 */
async function spillsOf(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const issues: string[] = [];
    for (const card of document.querySelectorAll<HTMLElement>(
      '.lia-card.lia-broadcast, .lia-card.lia-film'
    )) {
      const style = getComputedStyle(card);
      const box = card.getBoundingClientRect();
      const left = box.left + parseFloat(style.borderLeftWidth) + parseFloat(style.paddingLeft);
      const right = box.right - parseFloat(style.borderRightWidth) - parseFloat(style.paddingRight);
      const outside = (from: number, to: number) => from < left - 0.5 || to > right + 0.5;
      const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        const text = node.textContent ?? '';
        for (const word of text.matchAll(/\S+/g)) {
          const range = document.createRange();
          range.setStart(node, word.index);
          range.setEnd(node, word.index + word[0].length);
          for (const part of range.getClientRects()) {
            if (part.width > 0 && outside(part.left, part.right))
              issues.push(`${card.className}: « ${word[0].slice(0, 30)} »`);
          }
        }
      }
      for (const element of card.querySelectorAll<HTMLElement>('img, a, .lia-chip, time')) {
        const rect = element.getBoundingClientRect();
        if (rect.width > 0 && outside(rect.left, rect.right))
          issues.push(`${card.className}: <${element.tagName.toLowerCase()}>`);
      }
    }
    return [...new Set(issues)];
  });
}

/**
 * Photograph every card whole with one viewport growth, then restore it once. Repeating
 * the resize per card consumed WebKit's remaining budget in capture-only layout work.
 * A reader's gesture releases the chat's bottom pin before each shot, so its next frame
 * cannot move the card between the clip and the shot. All behavioral checks precede this.
 */
async function photograph(
  page: Page,
  cards: readonly (readonly [file: string, card: Locator])[]
): Promise<void> {
  const viewport = page.viewportSize();
  if (!viewport) throw new Error('Missing the review viewport');
  const heights = await Promise.all(
    cards.map(([, card]) =>
      card.evaluate(element => Math.ceil(element.getBoundingClientRect().height))
    )
  );
  const height = Math.max(viewport.height, ...heights.map(value => value + 600));
  const resize = height !== viewport.height;
  try {
    if (resize) await page.setViewportSize({ width: viewport.width, height });
    for (const [file, card] of cards) {
      await card.hover();
      await page.mouse.wheel(0, -1);
      await card.scrollIntoViewIfNeeded();
      await card.screenshot({
        path: test.info().outputPath(file),
        style:
          'body * { visibility: hidden !important; } .lia-card, .lia-card * { visibility: visible !important; }',
      });
    }
  } finally {
    if (resize) await page.setViewportSize(viewport);
  }
}
