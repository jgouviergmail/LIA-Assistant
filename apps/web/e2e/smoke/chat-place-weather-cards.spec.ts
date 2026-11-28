/**
 * Place and weather cards use the width they are given (owner request 2026-11-18).
 *
 * On the renderer's own HTML (`place_weather_corpus.json`, pinned by the API):
 * - a wide place card puts its photo BESIDE its sheet in a frame never shorter
 *   than 4:3 nor than its sheet with the folds closed, and opening a fold never
 *   lengthens it (owner requests 2026-11-26);
 *   a narrow one keeps it above, in 16:9 — never the strip a height ceiling
 *   under a full width made of it (a third of a 4:3 photo);
 * - a wide card's title and every line below it start on ONE edge, its
 *   illustration in a gutter of its own; a phone has no room for a gutter: the
 *   illustration stands on the card's edge with the title on its right, the
 *   lines below back on that edge (owner requests 2026-11-24 and 2026-11-25);
 * - a weather card's reading and its place stand side by side as ONE centred
 *   pair, no decorative sky beside them (owner request 2026-11-20); a phone
 *   reads it from top to bottom: when, where (the card's title), the sky now,
 *   its readings in tight lines, then the air (owner request 2026-11-24).
 * Hermetic: mocked history, the photo is an SVG served by the route.
 */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import type { Page } from '@playwright/test';
import { test, expect, waitForHydration } from '../fixtures';
import { loadedChatRoutes } from '../fixtures/chat';
import { prepareTheme, awaitStyledPage, expectNoOverflow } from './overflow-report';

interface Case {
  id: string;
  html: string;
}
const corpus: Case[] = JSON.parse(
  readFileSync(
    path.join(
      __dirname,
      '../../../api/tests/unit/domains/agents/display/place_weather_corpus.json'
    ),
    'utf8'
  )
);

/** A photo whose top and bottom tenths are marked: 4:3 landscape, 3:4 portrait. */
function photo(width: number, height: number): string {
  return (
    `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}">` +
    `<rect width="${width}" height="${height}" fill="#9cc6ec"/>` +
    `<rect width="${width}" height="${height / 10}" fill="#d22"/>` +
    `<rect y="${(height * 9) / 10}" width="${width}" height="${height / 10}" fill="#22d"/></svg>`
  );
}

async function openCards(page: Page, width: number, theme: string): Promise<void> {
  await page.setViewportSize({ width, height: 1400 });
  await prepareTheme(page, theme);
  await page.route('**/api/v1/connectors/google-places/photo/**', route =>
    route.fulfill({
      status: 200,
      contentType: 'image/svg+xml',
      body: route.request().url().includes('portrait') ? photo(900, 1200) : photo(1600, 1200),
    })
  );
}

for (const sample of [
  { width: 1280, theme: 'light' },
  { width: 1280, theme: 'dark' },
  { width: 390, theme: 'light' },
]) {
  test(`place and weather cards at ${sample.width}px in ${sample.theme}`, async ({
    page,
    authenticate,
    mockApi,
  }, testInfo) => {
    await openCards(page, sample.width, sample.theme);
    await authenticate({
      language: 'fr',
      theme: sample.theme as 'light' | 'dark',
      response_display_mode: 'html_cards',
    });
    await mockApi([
      ...loadedChatRoutes(),
      {
        url: '**/api/v1/conversations/me/messages*',
        json: {
          messages: [
            {
              id: '00000000-0000-4000-8000-00000000ca12',
              role: 'assistant',
              content: corpus.map(value => value.html).join('\n'),
              created_at: '2026-11-18T10:00:00Z',
              metadata: null,
            },
          ],
          conversation_id: '00000000-0000-4000-8000-000000000011',
          total_count: 1,
          has_more: false,
          next_cursor: null,
        },
      },
    ]);
    await page.goto('/fr/dashboard/chat', { waitUntil: 'domcontentloaded' });
    await waitForHydration(page);
    await awaitStyledPage(page, 'place and weather cards');
    const place = page.locator('.lia-card.lia-place').first();
    await expect(place).toBeVisible();
    // The photo loads lazily: bring the card to the reader first.
    await place.scrollIntoViewIfNeeded();
    const image = place.locator('.lia-place-carousel__image');
    await expect(image).toHaveJSProperty('complete', true);
    await expect
      .poll(() => image.evaluate(img => (img as HTMLImageElement).naturalWidth))
      .toBe(1600);
    const wide = sample.width > 700;

    // The photo's frame: beside the sheet when wide, never shorter than 4:3 nor
    // than the sheet with its folds closed, no paper under the image (owner
    // request 2026-11-26); above the sheet in 16:9 when narrow.
    const frame = await place.evaluate(card => {
      const box = (selector: string) => card.querySelector(selector)!.getBoundingClientRect();
      const img = box('.lia-place-carousel__image');
      const carousel = card.querySelector('.lia-place-carousel')!;
      return {
        ratio: img.width / img.height,
        image: img,
        dotsStrip: parseFloat(getComputedStyle(carousel).paddingBottom),
        photo: box('.lia-place__photo'),
        sheet: box('.lia-place__sheet'),
      };
    });
    if (wide) {
      expect(frame.ratio).toBeLessThanOrEqual(4 / 3 + 0.02);
      expect(frame.photo.right).toBeLessThanOrEqual(frame.sheet.left + 1);
      expect(Math.abs(frame.photo.top - frame.sheet.top)).toBeLessThanOrEqual(1);
      // This sheet is shorter than the 4:3 frame: the photo keeps its 4:3.
      expect(frame.sheet.height).toBeLessThan(frame.photo.height);
      expect(Math.abs(frame.image.top - frame.photo.top)).toBeLessThanOrEqual(1);
      expect(
        Math.abs(frame.image.bottom + frame.dotsStrip - frame.photo.bottom)
      ).toBeLessThanOrEqual(1);

      // A sheet taller than the 4:3 frame with its folds closed lengthens the
      // frame, the image covering it; opening a fold never lengthens it.
      const folds = await place.evaluate(async card => {
        const nextFrame = () =>
          new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        const sheet = card.querySelector('.lia-place__sheet')!;
        const summary = document.createElement('p');
        summary.style.height = '200px';
        const wrapper = document.createElement('div');
        wrapper.className = 'lia-collapsible-wrapper';
        wrapper.innerHTML =
          '<details class="lia-collapsible"><summary class="lia-collapsible__trigger">' +
          '<span>Horaires</span></summary><div class="lia-collapsible__content">' +
          '<div style="height: 400px"></div></div></details>';
        sheet.append(summary, wrapper);
        await nextFrame();
        const box = (selector: string) => card.querySelector(selector)!.getBoundingClientRect();
        const measure = () => ({
          image: box('.lia-place-carousel__image'),
          photo: box('.lia-place__photo'),
          sheet: box('.lia-place__sheet'),
        });
        const closed = measure();
        wrapper.querySelector('details')!.open = true;
        await nextFrame();
        const open = measure();
        summary.remove();
        wrapper.remove();
        await nextFrame();
        return { closed, open, after: measure() };
      });
      expect(folds.closed.sheet.height).toBeGreaterThan(frame.photo.height + 100);
      expect(Math.abs(folds.closed.photo.bottom - folds.closed.sheet.bottom)).toBeLessThanOrEqual(
        1
      );
      expect(
        Math.abs(folds.closed.image.bottom + frame.dotsStrip - folds.closed.photo.bottom)
      ).toBeLessThanOrEqual(1);
      expect(folds.open.sheet.height).toBeGreaterThan(folds.closed.sheet.height + 300);
      expect(Math.abs(folds.open.photo.height - folds.closed.photo.height)).toBeLessThanOrEqual(1);
      expect(Math.abs(folds.open.image.height - folds.closed.image.height)).toBeLessThanOrEqual(1);
      // Back to its own sheet, the photo is back to its 4:3.
      expect(Math.abs(folds.after.photo.height - frame.photo.height)).toBeLessThanOrEqual(1);
    } else {
      expect(frame.ratio).toBeCloseTo(16 / 9, 1);
      expect(frame.sheet.top).toBeGreaterThanOrEqual(frame.photo.bottom - 1);
    }

    // One edge for the first paint of every line: the title's when wide, where
    // the illustration hangs left of it; the illustration's on a phone, where
    // the title stands on its right, on its line.
    const edges = await place.locator('.lia-place__sheet').evaluate(sheet => {
      const paintLeft = (root: Element): number => {
        const lefts: number[] = [];
        const walker = document.createTreeWalker(
          root,
          NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT
        );
        for (let node = walker.nextNode(); node; node = walker.nextNode()) {
          if (node.nodeType === Node.TEXT_NODE) {
            if (!node.textContent?.trim()) continue;
            const range = document.createRange();
            range.selectNodeContents(node);
            const rect = range.getBoundingClientRect();
            if (rect.width > 0) lefts.push(rect.left);
            continue;
          }
          const element = node as Element;
          // An icon is painted as an SVG; a chip as a box with its own edge.
          const style = getComputedStyle(element);
          const drawn =
            element.tagName.toLowerCase() === 'svg' ||
            parseFloat(style.borderLeftWidth) > 0 ||
            style.backgroundColor !== 'rgba(0, 0, 0, 0)';
          const rect = element.getBoundingClientRect();
          if (drawn && rect.width > 0) lefts.push(rect.left);
        }
        return Math.min(...lefts);
      };
      const top = sheet.querySelector(':scope > .lia-card-top')!;
      const titleRange = document.createRange();
      titleRange.selectNodeContents(top.querySelector('.lia-card-top__title')!);
      const title = titleRange.getBoundingClientRect();
      const illustration = top.querySelector('.lia-illus')!.getBoundingClientRect();
      return {
        title: title.left,
        illustration: { left: illustration.left, right: illustration.right },
        level: Math.abs(
          illustration.top + illustration.height / 2 - (title.top + title.height / 2)
        ),
        lines: Array.from(sheet.children)
          .filter(child => child !== top && child.getClientRects().length > 0)
          .map(child => ({ line: child.className, left: paintLeft(child) })),
      };
    });
    expect(edges.lines.length).toBeGreaterThan(2);
    const edge = wide ? edges.title : edges.illustration.left;
    for (const line of edges.lines)
      expect(Math.abs(line.left - edge), line.line).toBeLessThanOrEqual(1);
    expect(edges.illustration.right).toBeLessThan(edges.title);
    if (!wide) expect(edges.level).toBeLessThanOrEqual(1.5);

    // The reading and its place: one centred pair when wide, no sky beside them.
    await expect(page.locator('.lia-weather__scene')).toHaveCount(0);
    const layouts = page.locator('.lia-weather__layout');
    await expect(layouts).toHaveCount(2);
    if (wide) {
      for (const layout of await layouts.all()) {
        const placed = await layout.evaluate(node => {
          const panel = node.getBoundingClientRect();
          const style = getComputedStyle(node);
          const inner = {
            left: panel.left + Number.parseFloat(style.paddingLeft),
            right: panel.right - Number.parseFloat(style.paddingRight),
          };
          const left = node.querySelector('.lia-weather__left')!.getBoundingClientRect();
          const right = node.querySelector('.lia-weather__right')!.getBoundingClientRect();
          return {
            sideBySide: right.left >= left.right,
            before: left.left - inner.left,
            after: inner.right - right.right,
          };
        });
        expect(placed.sideBySide).toBe(true);
        // Centred: the same room on each side of the pair.
        expect(Math.abs(placed.before - placed.after)).toBeLessThanOrEqual(2);
        expect(placed.before).toBeGreaterThan(24);
      }
    }
    if (!wide) {
      for (const layout of await layouts.all()) {
        const reading = await layout.evaluate(node => {
          const card = node.closest('.lia-card')!;
          const style = getComputedStyle(card);
          const bounds = card.getBoundingClientRect();
          const middle =
            (bounds.left +
              parseFloat(style.paddingLeft) +
              bounds.right -
              parseFloat(style.paddingRight)) /
            2;
          const box = (selector: string) => card.querySelector(selector)?.getBoundingClientRect();
          const date = card.querySelector('.lia-weather__date')!;
          const city = card.querySelector('.lia-weather__city')!;
          const centre = (rect: DOMRect) => rect.left + rect.width / 2 - middle;
          const stats = [...card.querySelectorAll(':scope > .lia-weather__stats > *')].map(stat =>
            stat.getBoundingClientRect()
          );
          return {
            centres: [centre(date.getBoundingClientRect()), centre(city.getBoundingClientRect())],
            dateSize: parseFloat(getComputedStyle(date).fontSize),
            citySize: parseFloat(getComputedStyle(city).fontSize),
            cityWeight: getComputedStyle(city).fontWeight,
            tops: [
              box('.lia-weather__date')!.top,
              box('.lia-weather__city')!.top,
              box('.lia-weather__temp')!.top,
              stats[0].top,
              box('.lia-weather__environment')?.top ?? Infinity,
            ],
            readings: stats.map(stat => stat.height),
          };
        });
        for (const centre of reading.centres) expect(Math.abs(centre)).toBeLessThanOrEqual(1);
        // The place is the card's title: larger than its date, and bolder.
        expect(reading.citySize).toBeGreaterThan(reading.dateSize);
        expect(Number(reading.cityWeight)).toBeGreaterThanOrEqual(600);
        // When, where, the sky now, its readings, then the air.
        for (let index = 1; index < reading.tops.length; index++)
          expect(reading.tops[index]).toBeGreaterThan(reading.tops[index - 1]);
        // Tight lines: measured before the rule, a reading took 48px.
        expect(reading.readings.length).toBe(3);
        for (const height of reading.readings) expect(height).toBeLessThanOrEqual(36);
      }
    }
    await expectNoOverflow(page, `place and weather cards ${sample.width} ${sample.theme}`);
    await page.screenshot({ path: testInfo.outputPath('cards.png'), fullPage: true });
  });
}
