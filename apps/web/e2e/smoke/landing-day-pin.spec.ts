/**
 * The landing's day, on both pages that tell it since the home became a short answer (owner,
 * 2026-12-19).
 *
 * On the full presentation, the pinned "day" scene must actually pin. ADR-171 doctrine:
 * `position: sticky` silently dies when any ancestor becomes a scrollport, and nothing but a
 * real scroll can prove it works. A static screenshot of the day section looks identical
 * whether the stage sticks or scrolls away with the document — so this spec measures the
 * geometry DURING the traversal:
 *
 *  1. mid-pin, the sticky stage hugs the viewport top (not carried away);
 *  2. the `--p` progress written by PinnedScene actually advances between two scroll depths
 *     (the scrub is live, not stuck at 0 or 1);
 *  3. past the pin, the stage leaves with its wrapper (un-pins at the pixel).
 *
 * Desktop-only on purpose: below the 880px breakpoint (and under prefers-reduced-motion)
 * CosmosDay renders the static vertical timeline — covered by unit tests.
 *
 * On the home page, the replayed days: the moments advance on their own, a pause stops them,
 * a click on a moment takes control, the days are tabs the arrow keys move between, and a
 * visitor who asked for less motion gets a day's four moments laid out at once. The player's
 * own timers carry it, in small steps: no duration it owns is copied here.
 */
import type { Locator, Page } from '@playwright/test';

import { test, expect, waitForHydration } from '../fixtures';
import { suiteNow } from '../fixtures/clock';
import { awaitStyledPage } from './overflow-report';
import fr from '../../locales/fr/translation.json';
import { DAY_SPECS } from '../../src/components/landing/home/day-replay-data';

test.describe('presentation — pinned day scene', () => {
  test.use({
    viewport: { width: 1280, height: 900 },
    contextOptions: { reducedMotion: 'no-preference' },
    locale: 'fr-FR',
  });

  test('the day stage pins during scroll and its progress advances', async ({ page }) => {
    await page.goto('/presentation');
    await awaitStyledPage(page, 'presentation');

    const pin = page.locator('.cosmos-pin');
    await expect(pin, 'the pinned scene must exist on desktop').toHaveCount(1);

    // Scroll helper: place the pin wrapper at a given fraction of its own
    // traversal (0 = pin starts, 1 = pin ends), then let two frames settle so
    // the rAF scroll loop writes --p before we measure.
    const measureAt = async (fraction: number) =>
      page.evaluate(async f => {
        const el = document.querySelector<HTMLElement>('.cosmos-pin');
        const stage = document.querySelector<HTMLElement>('.cosmos-pin-stage');
        if (!el || !stage) return null;
        const total = el.offsetHeight - window.innerHeight;
        const start = el.getBoundingClientRect().top + window.scrollY;
        // The value the scrub last wrote, BEFORE this scroll moves anything.
        // Waiting for "non-zero" would be wrong: on the second measurement the
        // previous fraction is already non-zero, so the loop would exit on a
        // stale reading and compare a value to itself.
        const before = el.style.getPropertyValue('--p');
        // 'instant' bypasses the landing's global `scroll-behavior: smooth` —
        // a smooth scroll would still be animating when we measure.
        window.scrollTo({ top: Math.round(start + total * f), behavior: 'instant' });
        // Wait for the rAF scrub to write a NEW value, rather than for a fixed
        // two frames. Two is enough on an idle machine and not always enough on
        // a loaded one — measured ~1 run in 4 red, on `--p` still reading its
        // previous value. Bounded at 60 frames (~1 s) and returning whatever it
        // has: a scrub that genuinely never runs must still fail the assertions
        // below, with its real value rather than a timeout.
        for (let frame = 0; frame < 60; frame += 1) {
          await new Promise(r => requestAnimationFrame(r));
          if (el.style.getPropertyValue('--p') !== before) break;
        }
        return {
          stageTop: Math.round(stage.getBoundingClientRect().top),
          p: parseFloat(el.style.getPropertyValue('--p') || 'NaN'),
          litCount: document.querySelectorAll('.cosmos-pin .lit').length,
        };
      }, fraction);

    const early = await measureAt(0.25);
    const late = await measureAt(0.75);
    expect(early, 'pin geometry must be measurable').not.toBeNull();
    expect(late).not.toBeNull();

    // 1. Stuck to the viewport top while the document scrolls underneath.
    expect(early!.stageTop, `stage drifted mid-pin (top=${early!.stageTop})`).toBeLessThanOrEqual(
      2
    );
    expect(early!.stageTop).toBeGreaterThanOrEqual(-2);
    expect(late!.stageTop, `stage drifted late-pin (top=${late!.stageTop})`).toBeLessThanOrEqual(2);

    // 2. The scrub is alive: progress advances with the scroll and lights
    //    more steps as the day unfolds.
    expect(early!.p).toBeGreaterThan(0.1);
    expect(late!.p, `--p must advance (${early!.p} → ${late!.p})`).toBeGreaterThan(early!.p + 0.3);
    expect(late!.litCount).toBeGreaterThanOrEqual(early!.litCount);

    // 3. Past the pin the stage leaves the viewport top with its wrapper.
    const past = await page.evaluate(async () => {
      const el = document.querySelector<HTMLElement>('.cosmos-pin');
      if (!el) return null;
      const total = el.offsetHeight - window.innerHeight;
      const start = el.getBoundingClientRect().top + window.scrollY;
      window.scrollTo({ top: Math.round(start + total + 600), behavior: 'instant' });
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      const stage = document.querySelector<HTMLElement>('.cosmos-pin-stage');
      return stage ? Math.round(stage.getBoundingClientRect().top) : null;
    });
    expect(past, 'stage must un-pin once its scroll room is spent').not.toBeNull();
    expect(past!).toBeLessThan(-100);
  });
});

const DAY = fr.landing.home.day;

/** A moment's words, in French. */
const wordsOf = (momentId: string) => DAY.moments[momentId as keyof typeof DAY.moments];

/** A moment's caption, as the timeline shows it. */
const captionOf = (momentId: string) => wordsOf(momentId).caption;

/** The moment the replay shows now, read from its timeline. */
async function currentMoment(panel: Locator): Promise<string> {
  return panel.evaluate(
    root => root.querySelector('[aria-current="step"]')?.textContent?.trim() ?? ''
  );
}

/** Let the player's own timer carry the replay, in small steps, until the moment changes. */
async function waitForNextMoment(page: Page, panel: Locator, from: string): Promise<string> {
  for (let tick = 0; tick < 60 && (await currentMoment(panel)) === from; tick++)
    await page.clock.runFor(250);
  const now = await currentMoment(panel);
  expect(now, 'the replay moves on by itself').not.toBe(from);
  return now;
}

test.describe('home — the replayed days', () => {
  test.use({
    viewport: { width: 1280, height: 900 },
    contextOptions: { reducedMotion: 'no-preference' },
    locale: 'fr-FR',
  });

  test('the moments play on their own, a pause and a click take control, the keyboard changes day', async ({
    page,
  }) => {
    await page.clock.install({ time: suiteNow() });
    await page.goto('/');
    await awaitStyledPage(page, 'home days');
    const section = page.locator('#everyday');
    await section.scrollIntoViewIfNeeded();
    await waitForHydration(page, '#everyday [role="tab"]');
    // From here the replay's time is the test's: a second ahead, since the page's time goes on
    // while the order travels and the clock never goes back.
    await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 1_000);

    const [work, family, personal] = DAY_SPECS;
    const tab = (id: string) =>
      section.getByRole('tab', { name: DAY.days[id as keyof typeof DAY.days], exact: true });
    const panel = section.locator(`#day-panel-${work.id}`);
    const scene = panel.getByTestId('replay-scene');
    const first = captionOf(work.moments[0].id);
    // The day is chosen again, which starts it from its first moment, wherever the replay
    // stood when the clock was taken.
    await tab(work.id).click();
    await expect.poll(() => currentMoment(panel)).toContain(first);
    await expect(scene).toHaveCount(1);
    await expect(scene).toContainText(wordsOf(work.moments[0].id).answer);

    // On its own, the next moment comes, its scene with it.
    const second = await waitForNextMoment(page, panel, await currentMoment(panel));
    expect(second).toContain(captionOf(work.moments[1].id));
    await expect(scene).toContainText(wordsOf(work.moments[1].id).answer);

    // A pause holds it, however long the visitor reads.
    const playback = section.getByRole('button', { name: DAY.pause, exact: true });
    await playback.click();
    await expect(section.getByRole('button', { name: DAY.play, exact: true })).toBeVisible();
    await page.clock.runFor(15_000);
    expect(await currentMoment(panel)).toBe(second);

    // A click on a moment takes control: it shows, and the replay stays still.
    const last = work.moments[work.moments.length - 1];
    await panel.getByRole('button', { name: new RegExp(escapeRegExp(captionOf(last.id))) }).click();
    await expect.poll(() => currentMoment(panel)).toContain(captionOf(last.id));
    await expect(scene).toContainText(wordsOf(last.id).answer);
    await page.clock.runFor(15_000);
    expect(await currentMoment(panel)).toContain(captionOf(last.id));

    // Play again: the replay goes on from where it stands, the last moment handing over to
    // the first.
    await section.getByRole('button', { name: DAY.play, exact: true }).click();
    const wrapped = await waitForNextMoment(page, panel, await currentMoment(panel));
    expect(wrapped).toContain(first);

    // The days are tabs: the arrows, Home and End move between them, the focus with them.
    await tab(work.id).focus();
    await page.keyboard.press('ArrowRight');
    await expect(tab(family.id)).toHaveAttribute('aria-selected', 'true');
    await expect(tab(family.id)).toBeFocused();
    await expect(section.locator(`#day-panel-${family.id}`)).toBeVisible();
    await expect(panel).toBeHidden();
    expect(await currentMoment(section.locator(`#day-panel-${family.id}`))).toContain(
      captionOf(family.moments[0].id)
    );
    await page.keyboard.press('End');
    await expect(tab(personal.id)).toHaveAttribute('aria-selected', 'true');
    await expect(tab(personal.id)).toBeFocused();
    await page.keyboard.press('Home');
    await expect(tab(work.id)).toHaveAttribute('aria-selected', 'true');
    await expect(tab(work.id)).toBeFocused();

    // Every day's words are in the page, the hidden ones too: search engines and AI
    // assistants read the whole replay.
    const hidden = section.locator(`#day-panel-${personal.id}`);
    await expect(hidden).toBeHidden();
    for (const moment of personal.moments) await expect(hidden).toContainText(captionOf(moment.id));
  });
});

test.describe('home — the replayed days, for a visitor who asked for less motion', () => {
  test.use({ viewport: { width: 1280, height: 900 }, locale: 'fr-FR' });

  test('lays a day out at once, with no player to stop', async ({ page }) => {
    await page.goto('/');
    await awaitStyledPage(page, 'home days, reduced motion');
    const section = page.locator('#everyday');
    await waitForHydration(page, '#everyday [role="tab"]');
    const [work] = DAY_SPECS;
    const scenes = section.locator(`#day-panel-${work.id}`).getByTestId('replay-scene');
    await expect(scenes).toHaveCount(work.moments.length);
    for (const moment of work.moments)
      await expect(scenes.filter({ hasText: wordsOf(moment.id).answer })).toHaveCount(1);
    await expect(section.getByRole('button', { name: DAY.pause, exact: true })).toHaveCount(0);
    await expect(section.getByRole('button', { name: DAY.play, exact: true })).toHaveCount(0);
  });
});

/** A caption as a pattern, its punctuation taken literally. */
function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}
