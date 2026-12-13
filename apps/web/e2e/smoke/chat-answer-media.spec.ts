/**
 * The media an answer places are shown IN it, where the response model put them and as its
 * words lay them out (owner rules 2026-12-11 and 2026-12-12: « integrated directly in the
 * answer, never in a "see more" fold nor apart from its content », « the response model
 * drives their layout and their sizing, responsive », « no solution too deterministic: the
 * response agent lays the page out with as much autonomy as it can »).
 *
 * The answers are the server's own, placed and laid out by markers. The page decides
 * nothing: it honours each word on the width the block stands in. A size is a share of that
 * width (between a floor and a cap); a side stands the block beside the words that follow it
 * (a float in a flowing entry, a track of its own in a rows list), still beside them as a
 * thumbnail on a narrow answer; one picture is whole at its own proportions (never more than
 * twice its pixels), a group cropped to one frame, a video framed as a player; `bare` drops
 * captions.
 * Nothing spills past the screen, a picture opens in the lightbox, a video on its site, a
 * picture that does not load leaves its tile, and with the cards the media stay in the words.
 */
import type { Locator, Page } from '@playwright/test';
import { test, expect, waitForHydration, loadedChatRoutes, type MockRoute } from '../fixtures';
import { keepShot } from '../fixtures/evidence';
import { lookAt } from '../fixtures/reader-scroll';
import {
  CHART_SIZE,
  DUSK_JPEG,
  LANDSCAPE_SIZE,
  MEDIA_CARDS_ANSWER,
  MEDIA_HTML_ANSWER,
  MEDIA_MARKDOWN_ANSWER,
  MOUNTAIN_JPEG,
  PICTURE_HOSTS,
  PORTRAIT_JPEG,
  PORTRAIT_SIZE,
} from '../fixtures/answer-media';
import { expectNoOverflow, prepareTheme } from './overflow-report';

const VIDEO = 'https://www.youtube.com/watch?v=dQw4w9WgXcQ';
const ARDENNES = 'Sentier des Ardennes';
const ARBORETUM = 'Arboretum - Butte aux Canons';
const VIEWPORT_HEIGHT = 1100;
/** Where a block set beside words goes above them instead (`lia-components.css`). */
const NARROW_ANSWER_REM = 30;

/**
 * What each size allows (`lia-components.css`, « Answer media »), pinned here as the
 * published contract: the block's share of the width it stands in, between a floor and a cap
 * (rem), and how tall a picture shown whole may stand (rem, or that share of the screen).
 */
const SIZES = {
  small: { share: 0.22, narrowShare: 0.45, floor: 5, cap: 16, tall: 14, tallVh: 0.4 },
  medium: { share: 0.36, narrowShare: 0.75, floor: 8, cap: 30, tall: 24, tallVh: 0.6 },
  large: { share: 0.6, narrowShare: 1, floor: 12, cap: 48, tall: 34, tallVh: 0.7 },
  full: { share: 1, narrowShare: 1, floor: 0, cap: Infinity, tall: 40, tallVh: 0.8 },
} as const;
/** On a narrow answer a block beside words stays beside them as a thumbnail, whatever its size. */
const NARROW_BESIDE = { share: 0.3, floor: 5, cap: 9 } as const;
type Size = keyof typeof SIZES;
/** Where a block stands: on a narrow answer or not, beside words or on its own row. */
type Place = { narrow: boolean; beside?: boolean };
type Natural = { width: number; height: number };
type Box = { x: number; y: number; width: number; height: number };

const ROW_RATIO = 4 / 3;
const PLAYER_RATIO = 16 / 9;

function routes(content: string): MockRoute[] {
  return [
    ...loadedChatRoutes(),
    {
      url: '**/api/v1/conversations/me/messages*',
      json: {
        messages: [
          {
            id: '00000000-0000-4000-8000-000000000311',
            role: 'assistant',
            content,
            created_at: '2026-12-11T08:00:00Z',
            metadata: null,
          },
        ],
        conversation_id: '00000000-0000-4000-8000-000000000031',
        total_count: 1,
        has_more: false,
        next_cursor: null,
      },
    },
  ];
}

/** Answer the picture hosts the answers name; `broken` answers a 404 for its address. */
async function servePictures(page: Page, broken?: string): Promise<void> {
  for (const host of PICTURE_HOSTS) {
    await page.route(host, async route => {
      const url = route.request().url();
      if (broken && url.startsWith(broken)) {
        await route.fulfill({ status: 404, body: '' });
        return;
      }
      const body = url.includes('ytimg')
        ? DUSK_JPEG
        : url.includes('arboretum') || url.includes('portrait')
          ? PORTRAIT_JPEG
          : MOUNTAIN_JPEG;
      await route.fulfill({ contentType: 'image/jpeg', body });
    });
  }
}

/** Open the chat at a width and bring the first media block on screen. */
async function open(page: Page, width: number): Promise<void> {
  await page.setViewportSize({ width, height: VIEWPORT_HEIGHT });
  await page.goto('/fr/dashboard/chat');
  await waitForHydration(page);
  await page.locator('.lia-media').first().scrollIntoViewIfNeeded();
}

/** Every picture of a scope really painted (they load lazily: brought on screen first). */
async function expectPainted(page: Page, scope: Locator): Promise<void> {
  await lookAt(page, scope);
  await expect
    .poll(() =>
      scope
        .locator('img')
        .evaluateAll(images => images.every(image => (image as HTMLImageElement).naturalWidth > 0))
    )
    .toBe(true);
}

/** Bring a part of the answer to the middle of the thread, as a reader would (evidence shot). */
async function centre(page: Page, scope: Locator): Promise<void> {
  await lookAt(page, scope);
  await scope.evaluate(element => element.scrollIntoView({ block: 'center' }));
}

async function boxOf(scope: Locator): Promise<Box> {
  return scope.evaluate(element => {
    const rect = element.getBoundingClientRect();
    return { x: rect.x, y: rect.y, width: rect.width, height: rect.height };
  });
}

async function framesOf(block: Locator): Promise<Box[]> {
  return block.locator('.lia-media__frame').evaluateAll(frames =>
    frames.map(frame => {
      const rect = frame.getBoundingClientRect();
      return { x: rect.x, y: rect.y, width: rect.width, height: rect.height };
    })
  );
}

/** The width an element lays its content out on (its box less its padding and borders). */
async function contentWidth(scope: Locator): Promise<number> {
  return scope.evaluate(element => {
    const style = getComputedStyle(element);
    const sides = ['paddingLeft', 'paddingRight', 'borderLeftWidth', 'borderRightWidth'] as const;
    return (
      element.getBoundingClientRect().width -
      sides.reduce((sum, side) => sum + parseFloat(style[side]), 0)
    );
  });
}

async function remOf(page: Page): Promise<number> {
  return page.evaluate(() => parseFloat(getComputedStyle(document.documentElement).fontSize));
}

function expectRatio(box: Box, ratio: number, what: string): void {
  expect(Math.abs(box.width / box.height - ratio) / ratio, what).toBeLessThan(0.02);
}

/** A size's width on a width it stands in, bounded by a picture shown whole when there is one. */
function sized(rem: number, size: Size, width: number, place: Place, natural?: Natural): number {
  const bounds = SIZES[size];
  const { share, floor, cap } =
    place.narrow && place.beside
      ? NARROW_BESIDE
      : {
          share: place.narrow ? bounds.narrowShare : bounds.share,
          floor: bounds.floor,
          cap: bounds.cap,
        };
  let expected = Math.min(width, cap * rem, Math.max(floor * rem, share * width));
  if (natural) {
    const tall = Math.min(bounds.tall * rem, bounds.tallVh * VIEWPORT_HEIGHT);
    // A picture shown whole grows to twice its pixels at most (`--lia-media-upscale`).
    expected = Math.min(expected, 2 * natural.width, (tall * natural.width) / natural.height);
  }
  return expected;
}

function expectWidth(actual: number, expected: number, what: string): void {
  expect(Math.abs(actual - expected), `${what}: ${actual}px, expected ${expected}px`).toBeLessThan(
    1.5
  );
}

/** A picture whole on its own row: at its proportions, its size's share of the block. */
async function expectFigure(
  page: Page,
  block: Locator,
  size: Size,
  natural: Natural,
  narrow: boolean
): Promise<void> {
  await expect(block).toHaveClass(new RegExp(`lia-media--${size}\\b`));
  await expectPainted(page, block);
  await expect(block).toHaveAttribute('data-natural', '');
  const [frame] = await framesOf(block);
  expectRatio(frame, natural.width / natural.height, `a ${size} figure shows whole`);
  expectWidth(
    frame.width,
    sized(await remOf(page), size, await contentWidth(block), { narrow }, natural),
    `a ${size} figure's width`
  );
}

/** A group on its own row: one frame for all, at least two abreast even on a phone. */
async function expectGallery(
  page: Page,
  block: Locator,
  count: number,
  viewport: number
): Promise<void> {
  await expectPainted(page, block);
  const frames = await framesOf(block);
  expect(frames).toHaveLength(count);
  for (const frame of frames) {
    expectRatio(frame, ROW_RATIO, 'a group shares one frame');
    expect(Math.abs(frame.width - frames[0].width)).toBeLessThan(1);
  }
  const firstRow = frames.filter(frame => Math.abs(frame.y - frames[0].y) < 1);
  expect(firstRow.length, 'a group shares a row even on a phone').toBeGreaterThanOrEqual(2);
  if (viewport >= 1280) expect(firstRow).toHaveLength(count);
}

/** A block beside the words that follow it: on its side of the entry, the words beside it. */
async function expectBeside(
  block: Locator,
  words: Locator,
  entry: Locator,
  side: 'start' | 'end'
): Promise<void> {
  const [media, text, holder] = await Promise.all([boxOf(block), boxOf(words), boxOf(entry)]);
  if (side === 'end') {
    expect(media.x, 'the block stands after the words').toBeGreaterThanOrEqual(text.x + 1);
    expect(holder.x + holder.width - (media.x + media.width)).toBeLessThan(24);
  } else {
    expect(text.x, 'the words stand after the block').toBeGreaterThanOrEqual(
      media.x + media.width - 1
    );
    expect(media.x - holder.x).toBeLessThan(24);
  }
  expect(Math.abs(media.y - text.y), 'the block starts with the words').toBeLessThan(24);
}

for (const sample of [
  { theme: 'light', width: 1280 },
  { theme: 'light', width: 390 },
  { theme: 'light', width: 320 },
  { theme: 'dark', width: 390 },
  { theme: 'oled', width: 390 },
] as const) {
  test(`each medium sits where and as the model laid it out — ${sample.theme} ${sample.width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await prepareTheme(page, sample.theme);
    await authenticate({ language: 'fr', response_display_mode: 'html' });
    await mockApi(routes(MEDIA_HTML_ANSWER));
    await servePictures(page);
    await open(page, sample.width);
    const rem = await remOf(page);
    const answer = await contentWidth(page.locator('.lia-response'));
    const narrow = answer < NARROW_ANSWER_REM * rem;

    // The chart on its own row after the lead, large, whole: a wide profile is never cropped.
    const lead = page.locator('.lia-response > .lia-lead + .lia-media');
    await expect(
      lead.getByRole('button', { name: "Agrandir l'image : Profil altimétrique" })
    ).toBeVisible();
    await expectFigure(page, lead, 'large', CHART_SIZE, narrow);

    const rows = page.locator('.lia-response .lia-rows > li');
    await expect(rows).toHaveCount(3);
    // The first trail's three photos, a gallery under its words.
    await expect(
      rows.nth(0).getByRole('button', { name: `Agrandir l'image : ${ARDENNES}` })
    ).toHaveCount(3);
    await expectGallery(page, rows.nth(0).locator('.lia-media'), 3, sample.width);

    // A thumbnail beside each of the two other rows, in a track of its own at the end: the
    // rows' media stand on one edge, a small share of the answer, captionless.
    const thumbs: Box[] = [];
    for (const [index, ratio] of [
      [1, ROW_RATIO],
      [2, PLAYER_RATIO],
    ] as const) {
      const block = rows.nth(index).locator('.lia-media');
      await expectPainted(page, block);
      await expectBeside(block, rows.nth(index).locator('strong'), rows.nth(index), 'end');
      const [frame] = await framesOf(block);
      expectRatio(frame, ratio, 'a cropped thumbnail, a video framed as a player');
      expectWidth(
        frame.width,
        sized(rem, 'small', answer, { narrow, beside: true }),
        'a small thumbnail beside a row'
      );
      await expect(block.locator('.lia-media__caption')).toBeHidden();
      thumbs.push(frame);
    }
    expect(Math.abs(thumbs[0].x - thumbs[1].x), 'one edge for the rows').toBeLessThan(1);
    await expect(
      rows.nth(1).getByRole('button', { name: `Agrandir l'image : ${ARBORETUM}` })
    ).toBeVisible();
    const video = rows.nth(2).getByRole('link', { name: /sur youtube\.com/ });
    await expect(video).toHaveAttribute('href', VIDEO);
    await expect(video).toHaveAttribute('target', '_blank');
    // A plain list's entry: its two photos beside its words, at its start — the model wrote
    // them after the words, and a block set to a side stands first in its entry —, cropped
    // to one frame.
    const entry = page.locator('.lia-response > ul:not(.lia-rows) > li').first();
    const pair = entry.locator(':scope > .lia-media');
    await expectPainted(page, pair);
    await expectBeside(pair, entry.locator('strong').first(), entry, 'start');
    expectWidth(
      (await boxOf(pair)).width,
      sized(rem, 'medium', await contentWidth(entry), { narrow, beside: true }),
      'a medium pair beside words'
    );
    for (const frame of await framesOf(pair)) {
      expectRatio(frame, ROW_RATIO, 'a pair cropped to one frame');
    }
    // Nothing is folded: no « see more » holds any of them.
    await expect(page.locator('details .lia-media')).toHaveCount(0);

    await expectNoOverflow(page, `media ${sample.theme} ${sample.width}`);
    await centre(page, lead);
    await keepShot(page, `answer-media-${sample.theme}-${sample.width}-top.png`);
    await centre(page, rows.nth(1));
    await keepShot(page, `answer-media-${sample.theme}-${sample.width}.png`);
  });
}

for (const width of [1280, 390, 320] as const) {
  test(`a Markdown answer keeps its list whole, each medium as laid out — ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr', response_display_mode: 'markdown' });
    await mockApi(routes(MEDIA_MARKDOWN_ANSWER));
    await servePictures(page);
    await open(page, width);
    const rem = await remOf(page);

    // The bubble takes the column: a media block sizes itself on its own width, so it gives
    // a bubble as wide as its words nothing to grow on (a « full » chart was held to the
    // longest line, measured 2026-12-11).
    const share = await page
      .locator('.message-bubble-assistant')
      .first()
      .evaluate(bubble => {
        const column = bubble.parentElement?.getBoundingClientRect().width ?? Infinity;
        return bubble.getBoundingClientRect().width / column;
      });
    expect(share, 'the bubble spans its column (95 % beside the avatar)').toBeGreaterThan(0.94);
    const narrow =
      (await contentWidth(page.locator('.markdown-content').first())) < NARROW_ANSWER_REM * rem;
    // The chart at the answer's whole width, as wide as its pixels allow.
    await expectFigure(page, page.locator('.lia-media--full'), 'full', CHART_SIZE, narrow);

    // One list of three entries, numbered as written: the media did not break it.
    const list = page.locator('ol').filter({ hasText: ARDENNES });
    await expect(list).toHaveCount(1);
    const entries = list.locator(':scope > li');
    await expect(entries).toHaveCount(3);

    // First entry: a photo at its start, beside its words (medium, cropped; a thumbnail on a
    // narrow answer), its other photos a gallery under the words. A float shortens the lines
    // beside it, not the paragraph's box: the words are its first words.
    const first = entries.nth(0).locator(':scope > .lia-media').first();
    const firstWords = entries.nth(0).locator(':scope > p').first().locator('strong').first();
    await expectPainted(page, first);
    await expectBeside(first, firstWords, entries.nth(0), 'start');
    const [opening] = await framesOf(first);
    expectRatio(opening, ROW_RATIO, 'a cropped photo');
    expectWidth(
      opening.width,
      sized(rem, 'medium', await contentWidth(entries.nth(0)), { narrow, beside: true }),
      'a medium photo beside words'
    );
    await expectGallery(page, entries.nth(0).locator(':scope > .lia-media').nth(1), 2, width);

    // Second entry: a large portrait at its end, whole, beside its words, never wider than
    // its pixels (a thumbnail on a narrow answer).
    const portrait = entries.nth(1).locator(':scope > .lia-media');
    const portraitWords = entries.nth(1).locator(':scope > p').first().locator('strong').first();
    await expectPainted(page, portrait);
    await expect(portrait).toHaveAttribute('data-natural', '');
    await expectBeside(portrait, portraitWords, entries.nth(1), 'end');
    const [whole] = await framesOf(portrait);
    expectRatio(whole, PORTRAIT_SIZE.width / PORTRAIT_SIZE.height, 'a portrait shows whole');
    expectWidth(
      whole.width,
      sized(
        rem,
        'large',
        await contentWidth(entries.nth(1)),
        { narrow, beside: true },
        PORTRAIT_SIZE
      ),
      'a large portrait beside words'
    );

    // Third entry: the video on its own row at the default size, a player's frame.
    const player = entries.nth(2).locator(':scope > .lia-media');
    await expect(entries.nth(2).getByRole('link', { name: /sur youtube\.com/ })).toBeVisible();
    const [frame] = await framesOf(player);
    expectRatio(frame, PLAYER_RATIO, 'a video framed as a player');
    expectWidth(
      frame.width,
      sized(rem, 'medium', await contentWidth(player), { narrow }),
      'a medium video'
    );

    // A group shown whole: each picture at its own proportions, a landscape and a portrait.
    const wholeGroup = page.locator('.lia-media--whole');
    await expectPainted(page, wholeGroup);
    const [landscape, standing] = await framesOf(wholeGroup);
    expectRatio(landscape, LANDSCAPE_SIZE.width / LANDSCAPE_SIZE.height, 'a landscape, whole');
    expectRatio(standing, PORTRAIT_SIZE.width / PORTRAIT_SIZE.height, 'a portrait, whole');

    // A block beside a paragraph that a list follows: no line runs under it.
    const lake = page.locator('.lia-media--bare');
    await expectPainted(page, lake);
    const float = await boxOf(lake);
    const lines = await page
      .locator('ul')
      .filter({ hasText: 'Location de barques' })
      .locator(':scope > li')
      .evaluateAll(items =>
        items.map(item => {
          const range = document.createRange();
          range.selectNodeContents(item);
          const rect = range.getBoundingClientRect();
          return { x: rect.x, y: rect.y, width: rect.width, height: rect.height };
        })
      );
    expect(lines).toHaveLength(2);
    for (const line of lines) {
      if (line.y < float.y + float.height) {
        expect(line.x + line.width, 'a line beside the block stops before it').toBeLessThanOrEqual(
          float.x + 1
        );
      }
    }

    await expectNoOverflow(page, `markdown ${width}`);
    await centre(page, page.locator('.lia-media--full'));
    await keepShot(page, `answer-media-markdown-${width}-top.png`);
    await centre(page, entries.nth(1));
    await keepShot(page, `answer-media-markdown-${width}.png`);
    await centre(page, wholeGroup);
    await keepShot(page, `answer-media-markdown-${width}-more.png`);
  });
}

for (const width of [1280, 390] as const) {
  test(`with cards the media stay in the words while the cards fold — ${width}px`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate({ language: 'fr', response_display_mode: 'html_cards' });
    await mockApi(routes(MEDIA_CARDS_ANSWER));
    await servePictures(page);
    await open(page, width);

    const fold = page.locator('details.lia-card-group, .lia-card-group');
    await expect(fold.first()).toBeVisible();
    await expect(fold.locator('.lia-media')).toHaveCount(0);
    await expect(
      page
        .locator('.lia-response .lia-rows > li')
        .nth(1)
        .getByRole('button', { name: `Agrandir l'image : ${ARBORETUM}` })
    ).toBeVisible();
    await expectNoOverflow(page, `cards ${width}`);
    await keepShot(page, `answer-media-cards-${width}.png`);
  });
}

test('a picture opens in the lightbox, which walks its block and gives the focus back', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr', response_display_mode: 'html' });
  await mockApi(routes(MEDIA_HTML_ANSWER));
  await servePictures(page);
  await open(page, 1280);

  const tile = page.getByRole('button', { name: `Agrandir l'image : ${ARDENNES}` }).first();
  await tile.focus();
  await page.keyboard.press('Enter');
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();
  // Over the whole page, never held to the message's box.
  const cover = await dialog.boundingBox();
  expect(cover && cover.width >= 1280 - 1 && cover.height >= VIEWPORT_HEIGHT - 1).toBe(true);
  await expect(dialog.locator('img').first()).toHaveAttribute(
    'src',
    'https://images.example.test/ardennes.jpg'
  );
  await keepShot(page, 'answer-media-lightbox-1280.png');

  // It walks this block's three photos, and only them.
  await dialog.getByRole('button', { name: 'Suivant' }).click();
  await expect(dialog.locator('img').first()).toHaveAttribute(
    'src',
    'https://images.example.test/ardennes-2.jpg'
  );
  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();
  await expect(tile).toBeFocused();
});

test('a picture that does not load leaves its tile; the others stay', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'fr', response_display_mode: 'html' });
  await mockApi(routes(MEDIA_HTML_ANSWER));
  await servePictures(page, 'https://images.example.test/arboretum.jpg');
  await open(page, 390);

  const rows = page.locator('.lia-response .lia-rows > li');
  await expect(rows.nth(1).getByRole('status')).toHaveText(
    "Ces images n'ont pas pu être chargées."
  );
  await expect(rows.nth(1).locator('.lia-media__frame')).toHaveCount(0);
  await expect(
    rows.nth(0).getByRole('button', { name: `Agrandir l'image : ${ARDENNES}` })
  ).toHaveCount(3);
  await expect(rows.nth(2).getByRole('link', { name: /sur youtube\.com/ })).toBeVisible();
});
