import { EVERY_DESTINATION } from '../fixtures/dashboard-features';
/**
 * The header row under a mouse (owner request, 2026-11-26): the pointed icon is
 * shown large with its title under it, its neighbours a little less, and the
 * wave follows the pointer along the row, as a desktop dock does.
 *
 * Measured on the PAINT, because none of this is a layout fact: the icons' own
 * boxes never move (they are the hit targets), only what they draw does.
 *
 * What must hold:
 *  1. the pointed icon is about twice its size, its neighbours less, and its
 *     title stands under it;
 *  2. along a whole glide the icons keep their order and never touch, and the
 *     large icon is the one a click would reach;
 *  3. the wave reaches neither the logo nor the controls, at any width from `lg`;
 *  4. leaving gives the row back exactly as it was;
 *  5. the keyboard draws the same wave, with the ring on the tile;
 *  6. a reader who asked for less motion gets the title alone;
 *  7. an open menu of the row stands the wave down;
 *  8. a glide lays the page out no more often than the title is renamed.
 *
 * Two oracles come from defects seen on the screenshots, which no test saw: the
 * large tile touched the header's bottom edge and overlapped a tinted neighbour,
 * and the global link outline drew a second, still ring around the focused link.
 */
import type { Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

import { test, expect, loadedChatRoutes, type MockRoute } from '../fixtures';
import { appConfig } from '../fixtures/dashboard-shell';
import { awaitStyledPage, prepareTheme } from './overflow-report';

// The suite runs with reduced motion; the wave is what this spec measures.
test.use({ contextOptions: { reducedMotion: 'no-preference' }, deviceScaleFactor: 2 });

/** The complete row an instance draws: every switched destination offered. */
const FULL_ROW: MockRoute = {
  url: '**/api/v1/config',
  json: {
    ...appConfig,
    features: {
      ...appConfig.features,
      ...EVERY_DESTINATION,
      workboard_enabled: true,
      meetings_enabled: true,
      radio_enabled: true,
      workbench_enabled: true,
      world_enabled: true,
      sms_enabled: true,
      writing_enabled: true,
    },
    capabilities: {
      radio: { enabled: true, family: 'media' },
      workbench: { enabled: true, family: 'work' },
      world: { enabled: true, family: 'social' },
      sms: { enabled: true, family: 'communication' },
      writing: { enabled: true, family: 'work' },
    },
  },
};

interface Box {
  left: number;
  right: number;
  top: number;
  bottom: number;
  width: number;
  height: number;
}

interface RowReading {
  icons: Array<{ name: string; box: Box; glyph: Box; tile: Box; touched: boolean }>;
  title: { text: string; opacity: number; box: Box | null };
  /** The right edge of the logo and the left edge of the first control. */
  bounds: { logoRight: number; controlsLeft: number; headerBottom: number };
}

const middle = (box: Box): number => (box.left + box.right) / 2;

/** The keyboard's ring around a tile (`ring-2`), scaled with it. */
const RING = 2;

/**
 * What the row draws right now.
 *
 * A reading first lets two frames pass, so that two readings never share one:
 * the container draws a frame only every 50 to 110 ms, and two readings taken
 * within the same frame would call a moving row « at rest ».
 */
async function readRow(page: Page, afterFrames = true): Promise<RowReading> {
  return page.evaluate(async waitFrames => {
    if (waitFrames) {
      await new Promise<void>(resolve =>
        requestAnimationFrame(() => requestAnimationFrame(() => resolve()))
      );
    }
    const header = document.querySelector('header.lia-dashboard-header');
    const nav = header?.querySelector('nav');
    if (!header || !nav) throw new Error('the header row is not drawn');
    const rect = (element: Element | null) => {
      if (!element) throw new Error('an icon of the row misses a part');
      const box = element.getBoundingClientRect();
      return {
        left: box.left,
        right: box.right,
        top: box.top,
        bottom: box.bottom,
        width: box.width,
        height: box.height,
      };
    };
    const label = nav.querySelector<HTMLElement>('[data-dock-label]');
    if (!label) throw new Error('the row has no title');
    const logo = header.querySelector('a[href$="/dashboard"] > div');
    const controls = Array.from(header.querySelectorAll('button')).filter(
      button => !button.closest('nav') && button.getBoundingClientRect().width > 0
    );
    if (!logo || controls.length === 0) throw new Error('the row has no neighbour to measure');
    return {
      icons: Array.from(nav.querySelectorAll<HTMLElement>('[data-dock-item]')).map(item => {
        const glyph = item.querySelector<HTMLElement>('[data-dock-glyph]');
        const tile = item.querySelector<HTMLElement>('[data-dock-tile]');
        return {
          name: item.getAttribute('aria-label') ?? '',
          box: rect(item),
          glyph: rect(glyph),
          tile: rect(tile),
          touched: Boolean(glyph?.style.transform || tile?.style.transform),
        };
      }),
      title: {
        text: (label.textContent ?? '').trim(),
        opacity: Number(getComputedStyle(label).opacity),
        box: label.textContent ? rect(label) : null,
      },
      bounds: {
        logoRight: rect(logo).right,
        controlsLeft: Math.min(...controls.map(control => control.getBoundingClientRect().left)),
        headerBottom: header.getBoundingClientRect().bottom,
      },
    };
  }, afterFrames);
}

/** The scale a tile is drawn at, read from its box (36 px at rest). */
const tileScale = (tile: Box): number => tile.width / 36;

/** The space between each pair of neighbouring tiles of a reading. */
function tileGaps(row: RowReading): number[] {
  return row.icons.slice(1).map((icon, index) => icon.tile.left - row.icons[index].tile.right);
}

/** Reads the row once it has stopped moving. */
async function settledRow(page: Page): Promise<RowReading> {
  let previous = '';
  let reading = await readRow(page);
  await expect
    .poll(
      async () => {
        reading = await readRow(page);
        const now = JSON.stringify(reading);
        const still = now === previous;
        previous = now;
        return still;
      },
      { intervals: [20], timeout: 8_000, message: 'the row never came to rest' }
    )
    .toBe(true);
  return reading;
}

async function openRow(page: Page, width = 1280): Promise<RowReading> {
  await page.setViewportSize({ width, height: 800 });
  await page.goto('/fr/dashboard/chat');
  await awaitStyledPage(page, 'header row');
  await page.locator('header nav [data-dock-item]').first().waitFor({ state: 'visible' });
  // Park the pointer away from the row: a previous position would hover it.
  await page.mouse.move(width / 2, 500);
  return settledRow(page);
}

/** The icon the page would click at a point of the screen. */
async function clickedAt(page: Page, x: number, y: number): Promise<string | null> {
  return page.evaluate(
    ([px, py]) =>
      document.elementFromPoint(px, py)?.closest('[data-dock-item]')?.getAttribute('aria-label') ??
      null,
    [x, y] as const
  );
}

test.describe('dashboard header: the row under a mouse', () => {
  test.beforeEach(async ({ authenticate, mockApi }) => {
    await authenticate({ language: 'fr' });
    await mockApi([...loadedChatRoutes(), FULL_ROW]);
  });

  for (const theme of ['light', 'dark'] as const) {
    test(`shows the pointed icon large, its neighbours less, its title under it (${theme})`, async ({
      page,
    }, testInfo) => {
      await prepareTheme(page, theme);
      const rest = await openRow(page);
      // Nine destinations and three rubrics (owner, 2026-12-02; the feed, ADR-422).
      expect(rest.icons.length).toBe(12);
      expect(rest.icons.every(icon => !icon.touched)).toBe(true);
      expect(rest.title.opacity).toBe(0);
      await page.screenshot({
        path: testInfo.outputPath(`row-rest-${theme}.png`),
        clip: { x: 0, y: 0, width: 1280, height: 120 },
      });

      const at = 5;
      const y = rest.icons[at].box.top + 18;
      await page.mouse.move(middle(rest.icons[at].box), y, { steps: 12 });
      const row = await settledRow(page);

      // A large version of the icon: close to three times the 16 px it is drawn at.
      expect(row.icons[at].glyph.width).toBeGreaterThan(41);
      expect(row.icons[at].glyph.width).toBeLessThan(48);
      // Its neighbours clearly smaller (owner, 2026-11-26: nearly its size read
      // as a second selection), still part of the wave; the next ones unchanged.
      for (const side of [at - 1, at + 1]) {
        expect(row.icons[side].glyph.width).toBeGreaterThan(21);
        expect(row.icons[side].glyph.width).toBeLessThanOrEqual(0.6 * row.icons[at].glyph.width);
      }
      for (const side of [at - 2, at + 2]) {
        expect(row.icons[side].glyph.width).toBeCloseTo(16, 0);
      }
      expect(row.icons[0].glyph.width).toBeCloseTo(16, 1);
      expect(row.icons.at(-1)?.glyph.width).toBeCloseTo(16, 1);

      // Its title, under it, in full, on the screen.
      expect(row.title.text).toBe(row.icons[at].name);
      expect(row.title.text).not.toBe('');
      expect(row.title.opacity).toBe(1);
      const title = row.title.box;
      if (!title) throw new Error('the title is not drawn');
      expect(title.top).toBeGreaterThanOrEqual(row.icons[at].glyph.bottom);
      expect(title.top).toBeGreaterThanOrEqual(row.icons[at].tile.bottom);
      expect(Math.abs(middle(title) - middle(row.icons[at].glyph))).toBeLessThan(1.5);
      expect(title.left).toBeGreaterThanOrEqual(0);

      // The large tile stays inside the header, and apart from its neighbours,
      // one of which may be tinted as the page on screen.
      expect(row.icons[at].tile.bottom).toBeLessThanOrEqual(row.bounds.headerBottom - 3);
      expect(Math.min(...tileGaps(row))).toBeGreaterThanOrEqual(2);

      // The hit targets never moved.
      expect(row.icons.map(icon => icon.box)).toEqual(rest.icons.map(icon => icon.box));

      // The title shown, the header holds no accessibility violation.
      const scan = await new AxeBuilder({ page }).include('header').analyze();
      expect(scan.violations).toEqual([]);

      await page.screenshot({
        path: testInfo.outputPath(`row-pointed-${theme}.png`),
        clip: { x: 0, y: 0, width: 1280, height: 120 },
      });
    });
  }

  test('along a glide the icons keep their order, never touch, and the large one is the one a click reaches', async ({
    page,
  }, testInfo) => {
    const rest = await openRow(page);
    const y = rest.icons[0].box.top + 18;
    const from = middle(rest.icons[0].box);
    const to = middle(rest.icons[rest.icons.length - 1].box);

    await page.mouse.move(from, y, { steps: 6 });
    await settledRow(page);
    const named: string[] = [];
    let shot = 0;
    for (let x = from; x <= to; x += 5) {
      await page.mouse.move(x, y);
      const moving = await readRow(page, false);
      // In flight: whatever the wave's delay, the icons stay ordered and apart.
      for (let index = 1; index < moving.icons.length; index += 1) {
        const gap = moving.icons[index].glyph.left - moving.icons[index - 1].glyph.right;
        expect(
          gap,
          `x=${x}: ${moving.icons[index - 1].name} | ${moving.icons[index].name}`
        ).toBeGreaterThan(6);
      }
      expect(Math.min(...tileGaps(moving)), `x=${x}: two tiles meet`).toBeGreaterThanOrEqual(2);
      if (Math.round(x - from) % 40 === 0) {
        const row = await settledRow(page);
        const largest = row.icons.reduce((best, icon) =>
          icon.glyph.width > best.glyph.width ? icon : best
        );
        expect(await clickedAt(page, x, y)).toBe(largest.name);
        expect(row.title.text).toBe(largest.name);
        named.push(row.title.text);
        if (shot < 4 && named.length % 3 === 0) {
          shot += 1;
          await page.screenshot({
            path: testInfo.outputPath(`glide-${shot}.png`),
            clip: { x: 0, y: 0, width: 1280, height: 120 },
          });
        }
      }
    }
    // Every icon of the row was named in turn, in the row's order.
    expect(named).toEqual(rest.icons.map(icon => icon.name));
  });

  // 1184 px: the narrowest width the row is drawn at (complete-row proof, 2026-12-01).
  for (const width of [1184, 1280, 1536]) {
    test(`the wave reaches neither the logo nor the controls at ${width} px`, async ({ page }) => {
      // Forty-eight pointer positions, each read once the row rests: 56 to 66 s on an idle
      // runner, 84 s under load and past the default 90 s at 1536 px (CI, 2026-11-29, frames
      // drawn every 166 ms). Twice the longest green run, as the glide below.
      test.setTimeout(180_000);
      const rest = await openRow(page, width);
      const y = rest.icons[0].box.top + 18;
      await page.mouse.move(middle(rest.icons[0].box), y, { steps: 4 });
      for (const icon of rest.icons) {
        // The edge of a slot is where the pointed icon steps furthest aside.
        for (const x of [icon.box.left + 1, middle(icon.box), icon.box.right - 1]) {
          await page.mouse.move(x, y);
          const row = await settledRow(page);
          const drawn = row.icons.flatMap(each => [each.glyph, each.tile]);
          const left = Math.min(...drawn.map(box => box.left));
          const right = Math.max(...drawn.map(box => box.right));
          expect(left, `${width}px, pointing ${icon.name}`).toBeGreaterThanOrEqual(
            row.bounds.logoRight
          );
          expect(right, `${width}px, pointing ${icon.name}`).toBeLessThanOrEqual(
            row.bounds.controlsLeft
          );
          expect(row.title.box?.left ?? 0).toBeGreaterThanOrEqual(0);
          expect(row.title.box?.right ?? 0).toBeLessThanOrEqual(width);
        }
      }
    });
  }

  test('answers over the whole height of the header, and a click opens the page pointed at', async ({
    page,
  }) => {
    const rest = await openRow(page);
    const faq = rest.icons.find(icon => icon.name === 'Aide');
    if (!faq) throw new Error('the row has no help icon');

    // Near the top edge of the header: above the 36 px slot, still the icon.
    await page.mouse.move(middle(faq.box), 4, { steps: 8 });
    const top = await settledRow(page);
    expect(top.title.text).toBe('Aide');
    expect(await clickedAt(page, middle(faq.box), 4)).toBe('Aide');
    // Near the bottom edge, where the large icon is drawn.
    await page.mouse.move(middle(faq.box), rest.bounds.headerBottom - 4);
    expect((await settledRow(page)).title.text).toBe('Aide');
    expect(await clickedAt(page, middle(faq.box), rest.bounds.headerBottom - 4)).toBe('Aide');
    // Under the header the page takes over: the row lets go.
    expect(await clickedAt(page, middle(faq.box), rest.bounds.headerBottom + 3)).toBeNull();

    await page.mouse.move(middle(faq.box), faq.box.top + 18);
    await page.mouse.click(middle(faq.box), faq.box.top + 18);
    await expect(page).toHaveURL(/\/dashboard\/faq$/);
  });

  test('gives the row back as it was when the pointer leaves', async ({ page }) => {
    const rest = await openRow(page);
    await page.mouse.move(middle(rest.icons[6].box), rest.icons[6].box.top + 18, { steps: 8 });
    expect((await settledRow(page)).icons[6].touched).toBe(true);

    await page.mouse.move(640, 500, { steps: 8 });
    const after = await settledRow(page);

    expect(after.icons).toEqual(rest.icons);
    expect(after.title.opacity).toBe(0);
    expect(after.title.text).toBe('');
  });

  test('draws the same wave under the keyboard, the ring on the tile', async ({
    page,
  }, testInfo) => {
    const rest = await openRow(page);
    await page.locator('header a[href$="/dashboard"]').first().focus();
    await page.keyboard.press('Tab');
    const first = await settledRow(page);

    expect(first.icons[0].glyph.width).toBeGreaterThan(30);
    expect(first.title.text).toBe(rest.icons[0].name);
    expect(first.title.opacity).toBe(1);
    const link = page.locator('header nav [data-dock-item]').first();
    const tile = link.locator('[data-dock-tile]');
    await expect(tile).not.toHaveCSS('box-shadow', 'none');
    // One ring, on the tile: the still link draws none of its own.
    await expect(link).toBeFocused();
    await expect(link).toHaveCSS('outline-style', 'none');
    const ring = RING * tileScale(first.icons[0].tile);
    expect(first.icons[0].tile.bottom + ring).toBeLessThanOrEqual(first.bounds.headerBottom - 2);
    expect(first.icons[1].tile.left - (first.icons[0].tile.right + ring)).toBeGreaterThanOrEqual(
      0.5
    );
    await page.screenshot({
      path: testInfo.outputPath('row-keyboard.png'),
      clip: { x: 0, y: 0, width: 1280, height: 120 },
    });

    await page.keyboard.press('Tab');
    const second = await settledRow(page);
    expect(second.title.text).toBe(rest.icons[1].name);
    expect(second.icons[1].glyph.width).toBeGreaterThan(30);
    expect(second.icons[1].glyph.width).toBeGreaterThan(second.icons[0].glyph.width);

    // Past the last icon of the row the keyboard is elsewhere: the row rests.
    for (let index = 1; index < rest.icons.length; index += 1) await page.keyboard.press('Tab');
    const gone = await settledRow(page);
    expect(gone.icons.every(icon => !icon.touched)).toBe(true);
    expect(gone.title.opacity).toBe(0);
  });

  test('shows the title alone to a reader who asked for less motion', async ({
    page,
  }, testInfo) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    const rest = await openRow(page);
    await page.mouse.move(middle(rest.icons[5].box), rest.icons[5].box.top + 18, { steps: 8 });
    const row = await settledRow(page);

    expect(row.icons.every(icon => !icon.touched)).toBe(true);
    expect(row.icons[5].glyph.width).toBeCloseTo(16, 1);
    expect(row.title.text).toBe(rest.icons[5].name);
    expect(row.title.opacity).toBe(1);
    await page.screenshot({
      path: testInfo.outputPath('row-less-motion.png'),
      clip: { x: 0, y: 0, width: 1280, height: 120 },
    });

    // The preference is followed while the page is open, both ways.
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await page.mouse.move(middle(rest.icons[6].box), rest.icons[6].box.top + 18, { steps: 4 });
    expect((await settledRow(page)).icons[6].glyph.width).toBeGreaterThan(30);
  });

  test('stands the wave down while the menu of the group is open', async ({ page }, testInfo) => {
    const rest = await openRow(page);
    const group = rest.icons.find(icon => icon.name === 'S’entraîner');
    if (!group) throw new Error('the row has no group');
    await page.mouse.move(middle(group.box), group.box.top + 18, { steps: 8 });
    expect((await settledRow(page)).title.text).toBe('S’entraîner');

    await page.mouse.click(middle(group.box), group.box.top + 18);
    await expect(page.getByRole('menu')).toBeVisible();
    const open = await settledRow(page);
    expect(open.icons.every(icon => !icon.touched)).toBe(true);
    expect(open.title.opacity).toBe(0);
    await page.screenshot({
      path: testInfo.outputPath('row-group-menu.png'),
      clip: { x: 0, y: 0, width: 1280, height: 260 },
    });

    await page.keyboard.press('Escape');
    await expect(page.getByRole('menu')).not.toBeVisible();
    await page.mouse.move(middle(rest.icons[2].box), rest.icons[2].box.top + 18, { steps: 6 });
    expect((await settledRow(page)).icons[2].glyph.width).toBeGreaterThan(30);
  });

  test('a glide lays the page out no more often than the title is renamed', async ({
    page,
    browserName,
  }, testInfo) => {
    test.skip(browserName !== 'chromium', 'the layout counter is read through CDP');
    // Two glides of 280 pointer moves each, paced by a container that draws a
    // frame every 50 ms or more: the default 90 s does not hold under load.
    test.setTimeout(180_000);
    const rest = await openRow(page);
    const y = rest.icons[0].box.top + 18;
    const from = middle(rest.icons[0].box);
    const to = middle(rest.icons[rest.icons.length - 1].box);
    const client = await page.context().newCDPSession(page);
    await client.send('Performance.enable');
    const counters = async () => {
      const { metrics } = await client.send('Performance.getMetrics');
      const value = (name: string): number =>
        metrics.find(metric => metric.name === name)?.value ?? 0;
      return {
        layouts: value('LayoutCount'),
        styles: value('RecalcStyleCount'),
        layoutSeconds: value('LayoutDuration'),
        styleSeconds: value('RecalcStyleDuration'),
        scriptSeconds: value('ScriptDuration'),
      };
    };
    /** A glide of the same length and pace, on the row or under it. */
    const glide = async (at: number) => {
      await page.mouse.move(from, at, { steps: 4 });
      await settledRow(page);
      await page.evaluate(() => {
        const frames: number[] = [];
        Object.assign(window, { liaDockFrames: frames });
        const tick = (time: number): void => {
          frames.push(time);
          if (frames.length < 2000) requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
      });
      const before = await counters();
      for (let x = from; x <= to; x += 4) await page.mouse.move(x, at);
      for (let x = to; x >= from; x -= 4) await page.mouse.move(x, at);
      const after = await counters();
      const frames = await page.evaluate(() => {
        const sampled: unknown = Reflect.get(window, 'liaDockFrames');
        if (!Array.isArray(sampled)) throw new Error('the frame sampler is gone');
        const taken = sampled.map(Number);
        const gaps = taken.slice(1).map((time, index) => time - taken[index]);
        gaps.sort((a, b) => a - b);
        return {
          count: gaps.length,
          median: gaps[Math.floor(gaps.length / 2)] ?? 0,
          p95: gaps[Math.floor(gaps.length * 0.95)] ?? 0,
          longest: gaps.at(-1) ?? 0,
        };
      });
      return {
        frames,
        layouts: after.layouts - before.layouts,
        styles: after.styles - before.styles,
        layoutMs: (after.layoutSeconds - before.layoutSeconds) * 1000,
        styleMs: (after.styleSeconds - before.styleSeconds) * 1000,
        scriptMs: (after.scriptSeconds - before.scriptSeconds) * 1000,
      };
    };

    const page_ = await glide(500);
    const row = await glide(y);
    testInfo.annotations.push({
      type: 'dock-glide',
      description: JSON.stringify({ underTheRow: page_, onTheRow: row }),
    });
    console.log('dock glide', JSON.stringify({ underTheRow: page_, onTheRow: row }));

    // Two crossings of the row rename the title at each icon: a rename lays the
    // title out, and nothing else of the wave may. A wave that animated a real
    // width would lay out on every frame, in the hundreds.
    const renames = 2 * rest.icons.length;
    expect(row.layouts - page_.layouts).toBeLessThanOrEqual(renames + 8);
  });
});
