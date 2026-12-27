/**
 * The user guide as a newcomer meets it: from the help page to a chapter, and
 * from an example of the chapter to the chat, where the sentence waits unsent.
 *
 * What a browser alone can judge is judged here: the width of a phone, the
 * contrasts, and an illustration that ends with everything in place. The words
 * are read on the page, never written here: rewriting a chapter changes nothing
 * to this file, and a new chapter is walked through without touching it.
 */
import type { Locator, Page } from '@playwright/test';

import guide from '../../src/data/user-guide/text/fr.json';
import { chatRoutes, expect, test, waitForHydration, type ChatBody } from '../fixtures';
import { appConfig } from '../fixtures/app-config';
import { EVERY_DESTINATION } from '../fixtures/dashboard-features';
import { expectOpenedUnderNotice, unreadNotice } from '../fixtures/unread-notice';
import { scanPage } from '../a11y/scan';
import { awaitStyledPage, expectNoOverflow, prepareTheme } from './overflow-report';

const HELP = '/fr/dashboard/faq';
const GUIDE = `${HELP}/guide`;

/** An instance that offers every page: no chapter of the guide steps aside. */
const EVERYTHING_OFFERED = {
  url: '**/api/v1/config',
  json: { ...appConfig, features: { ...appConfig.features, ...EVERY_DESTINATION } },
};

/**
 * A scene ends before five seconds: WCAG 2.2.2 asks for a pause control past them,
 * and a scene offers none.
 */
const SCENE_MAX_MS = 5_000;

/** What a reader types, and the guide answers further down a chapter (`beginner-queries.ts`). */
const QUESTION = 'mot de passe';

/** The guide's list of chapters, each a link to its page; the first steps lead to some too. */
function chapterLinks(page: Page): Locator {
  return page.locator(`#themes a[href^="${GUIDE}/"]`);
}

/** What a search answers: while it stands, the page leads to no other chapter. */
function answers(page: Page): Locator {
  return page.locator(`main a[href^="${GUIDE}/"]`);
}

/** Every chapter of the guide's home, in its order, without repeats. */
async function chapterPaths(page: Page): Promise<string[]> {
  await expect(chapterLinks(page).first()).toBeVisible();
  const paths = await chapterLinks(page).evaluateAll(links =>
    links.map(link => link.getAttribute('href') ?? '')
  );
  return [...new Set(paths)];
}

test.describe('the user guide', () => {
  test('leads from the help page to a sentence ready in the chat, unsent', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    const sent: ChatBody[] = [];
    await authenticate({ language: 'fr' });
    await mockApi(chatRoutes(sent));
    await page.goto(HELP);

    await page.locator(`a[href="${GUIDE}"]`).click();
    await page.waitForURL(`**${GUIDE}`);
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();

    // Its own title finds a chapter before all others: here the first, which teaches the chat.
    const wanted = chapterLinks(page).first();
    // A card says its title, then its promise.
    const title = (await wanted.innerText()).split('\n')[0].trim();
    const path = await wanted.getAttribute('href');
    await page.getByRole('searchbox').fill(title);
    await expect(chapterLinks(page)).toHaveCount(0);
    await expect(answers(page).first()).toHaveAttribute('href', new RegExp(`^${path}(#|$)`));
    await answers(page).first().click();

    await page.waitForURL(`**${path}*`);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(title);

    // The sentence of the first example that has one, as the page shows it.
    const example = page
      .locator('#cases li')
      .filter({ has: page.getByRole('button') })
      .first();
    // On the page a sign holds to its word by an unbreakable space; the draft has a plain one.
    const shown = (await example.locator('p').first().innerText()).trim();
    const sentence = shown.replaceAll('\u00a0', ' ');
    await example.getByRole('button').click();

    await page.waitForURL(/\/dashboard\/chat/);
    await expect(page.getByRole('textbox').first()).toHaveValue(sentence);
    // Give a spurious send the time to happen before concluding that it does not.
    await page.waitForTimeout(1_000);
    expect(sent, 'an example is a draft, never a message').toEqual([]);
  });

  test('answers a question where the answer stands, and keeps it for the way back', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await authenticate({ language: 'fr' });
    await mockApi(unreadNotice);
    await page.goto(GUIDE);
    const notice = page.getByRole('region', { name: /notification non lue/i });
    await expect(notice).toBeVisible();
    await awaitStyledPage(page, GUIDE);
    await waitForHydration(page, 'main input');
    const field = page.getByRole('searchbox');
    await field.fill(QUESTION);

    const answer = answers(page).first();
    await expect(answer).toHaveAttribute('href', /#/);
    await expectNoOverflow(page, 'the answers');
    const target = (await answer.getAttribute('href')) ?? '';
    await answer.click();
    await page.waitForURL(`**${target}`);

    // The page opens on the rubric that answers, clear of the header and of the notice under it.
    const rubric = page.locator(`${target.slice(target.indexOf('#'))}-title`);
    await expectOpenedUnderNotice(rubric, notice);

    await page.goBack();
    await expect(field).toHaveValue(QUESTION);
    await expect(answers(page).first()).toHaveAttribute('href', target);

    // Nothing found is said, with a way out that brings the guide back.
    await field.fill('zzzz');
    await expect(answers(page)).toHaveCount(0);
    await expectNoOverflow(page, 'nothing found');
    await page.getByTestId('empty-state').getByRole('button').click();
    await expect(chapterLinks(page).first()).toBeVisible();
  });

  test('brings the address of a chapter that is gone back to the guide', async ({
    page,
    authenticate,
  }) => {
    await authenticate({ language: 'fr' });
    await page.goto(`${GUIDE}/a-chapter-renamed-since`);
    await page.waitForURL(`**${GUIDE}`);
    await expect(chapterLinks(page).first()).toBeVisible();
  });

  test('walks from the first chapter to the last on a phone, every illustration whole', async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await authenticate({ language: 'fr' });
    await mockApi([EVERYTHING_OFFERED]);
    await page.goto(GUIDE);
    await awaitStyledPage(page, GUIDE);
    await expectNoOverflow(page, GUIDE);

    const written = Object.keys(guide.chapters).length;
    await expect.poll(async () => (await chapterPaths(page)).length).toBe(written);
    const paths = await chapterPaths(page);
    await page.goto(paths[0]);
    for (const [rank, path] of paths.entries()) {
      await page.waitForURL(`**${path}`);
      const stage = page.locator('.guide-scene');
      await stage.scrollIntoViewIfNeeded();
      await expect(stage).toHaveAttribute('data-playing', 'true');

      const ends = await stage.evaluate(scene => {
        const moves = scene.getAnimations({ subtree: true });
        const end = Math.max(
          ...moves.map(move => Number(move.effect?.getComputedTiming().endTime))
        );
        moves.forEach(move => move.finish());
        const hidden = Array.from(scene.querySelectorAll('.guide-moment, .guide-line')).filter(
          part => getComputedStyle(part).opacity !== '1'
        );
        return { moves: moves.length, end, hidden: hidden.map(part => part.textContent) };
      });
      expect(ends.moves, `${path} plays its scene`).toBeGreaterThan(0);
      expect(ends.end, `${path} ends its scene`).toBeLessThanOrEqual(SCENE_MAX_MS);
      expect(ends.hidden, `${path} rests with everything in place`).toEqual([]);
      await expectNoOverflow(page, path);

      // The next chapter is the next one of the list, down to the last.
      const next = page.locator('main a[rel="next"]');
      if (rank === paths.length - 1) await expect(next).toHaveCount(0);
      else await next.click();
    }
  });

  test('shows the reader their place on a computer, the companion beside the page', async ({
    page,
    authenticate,
  }) => {
    await authenticate({ language: 'fr' });
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(GUIDE);
    const paths = await chapterPaths(page);
    const last = paths[paths.length - 1];
    await page.goto(last);
    // The rail is longer than the screen: it opens on the chapter being read.
    await expect(page.locator('main aside [aria-current="page"]')).toBeInViewport({ ratio: 1 });

    const companion = page.locator('.lia-eyes-widget');
    /** How far the companion stands past the right edge of what the page says. */
    const room = async () => {
      const [body, text] = await Promise.all([
        companion.boundingBox(),
        page.locator('#questions').boundingBox(),
      ]);
      return body && text ? body.x - (text.x + text.width) : Number.NEGATIVE_INFINITY;
    };
    // From the narrowest screen that has the column, and down to the short ones of a small
    // laptop, each opened as it is: the companion keeps its place while a window is resized.
    for (const [width, height] of [
      [1280, 600],
      [1366, 633],
      [1440, 900],
    ]) {
      await page.setViewportSize({ width, height });
      for (const path of [GUIDE, last]) {
        await page.goto(path);
        await awaitStyledPage(page, path);
        await expect(companion).toBeVisible();
        // Its place is solved again as the page scrolls: the end of the page, where the
        // longest buttons are, counts as much.
        for (const end of [0, 100_000]) {
          await page.evaluate(top => window.scrollTo(0, top), end);
          await page.waitForTimeout(400);
          await expect
            .poll(room, { message: `${path}, ${width} x ${height}, scrolled to ${end}` })
            .toBeGreaterThanOrEqual(0);
        }
      }
    }
  });

  test('shows a still picture to who asked for less motion', async ({ page, authenticate }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await authenticate({ language: 'fr' });
    await page.goto(GUIDE);
    await awaitStyledPage(page, GUIDE);

    const stage = page.locator('.guide-scene');
    await waitForHydration(page, '.guide-scene');
    expect(await stage.evaluate(scene => scene.getAnimations({ subtree: true }).length)).toBe(0);
    for (const moment of await stage.locator('.guide-moment').all()) {
      await expect(moment).toHaveCSS('opacity', '1');
    }
    // Nothing moves: a button that plays it again would do nothing.
    await expect(stage.locator('xpath=following-sibling::button')).toBeHidden();
  });

  for (const theme of ['light', 'dark']) {
    test(`reads with an assistive technology and in ${theme}`, async ({
      page,
      authenticate,
    }, testInfo) => {
      await prepareTheme(page, theme);
      await authenticate({ language: 'fr' });
      await page.goto(GUIDE);
      await awaitStyledPage(page, GUIDE);
      const [chapter] = await chapterPaths(page);
      for (const path of [HELP, GUIDE, chapter]) {
        await page.goto(path);
        await awaitStyledPage(page, path);
        await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible();
        const { blocking, summary } = await scanPage(page, testInfo, `${path}-${theme}`);
        expect(blocking, `axe violations on ${path} (${theme}):\n${summary}`).toHaveLength(0);
      }

      await page.goto(GUIDE);
      await awaitStyledPage(page, GUIDE);
      await waitForHydration(page, 'main input');
      for (const query of [QUESTION, 'zzzz']) {
        await page.getByRole('searchbox').fill(query);
        await expect(chapterLinks(page)).toHaveCount(0);
        const { blocking, summary } = await scanPage(page, testInfo, `search-${query}-${theme}`);
        expect(blocking, `axe violations on « ${query} » (${theme}):\n${summary}`).toHaveLength(0);
      }
    });
  }
});
