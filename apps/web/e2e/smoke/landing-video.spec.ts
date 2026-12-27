/**
 * The landing video (ADR-330, amended), against a mocked media origin.
 *
 * The section exists only when the server names a video; the ONE element the
 * layout owns autoplays once in view, obeys its two controls, keeps its music
 * while the reader scrolls on (docked) and while they move to another public
 * page (the titles there beating too), stops on the sign-in page, reports no
 * blocking a11y violation, and stays still for a reader who asked for less
 * motion; and two videos play one after the other, each with its credit and
 * its beat map, a skip button moving to the next one on request. The clip is a two-second generated fixture served from
 * `fixtures/media/` — the second video is the same file under another name.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import type { Page, Route } from '@playwright/test';

import { scanPage } from '../a11y/scan';
import { test, expect, waitForHydration } from '../fixtures';
import fr from '../../locales/fr/translation.json';

import { awaitStyledPage } from './overflow-report';

const FIXTURES = join(__dirname, '..', 'fixtures', 'media');
const MEDIA_PREFIX = '/e2e-media/';

const DESCRIPTOR = {
  poster: `${MEDIA_PREFIX}clip-poster.webp`,
  renditions: [{ src: `${MEDIA_PREFIX}clip.mp4`, type: 'video/mp4; codecs="avc1.42E01E"' }],
  aspectRatio: [16, 9],
  durationSeconds: 2,
  hasBeats: true,
  credit: { label: '@fixture', url: 'https://example.org/fixture' },
  aiGenerated: true,
};

/** The video that follows DESCRIPTOR: the same clip, served under its own names. */
const SECOND = {
  ...DESCRIPTOR,
  poster: `${MEDIA_PREFIX}clip-second-poster.webp`,
  renditions: [{ src: `${MEDIA_PREFIX}clip-second.mp4`, type: 'video/mp4; codecs="avc1.42E01E"' }],
  credit: { label: '@second', url: 'https://example.org/second' },
};

/** A beat map, whichever video it is asked for (`?video=N`). */
const BEATS_URL = /\/api\/landing-media\/beats(\?|$)/;

/** Own rejection immediately, but report it only when the journey reaches its wait. */
function observePendingRequest(request: Promise<unknown>): { wait: () => Promise<void> } {
  const outcome = Promise.allSettled([request]);
  return {
    wait: async () => {
      const [result] = await outcome;
      if (result.status === 'rejected') throw result.reason;
    },
  };
}

/**
 * Serve a fixture the way a media host does: Chromium's media pipeline asks
 * for byte ranges and stalls on a mock that answers every request with the
 * whole file and no `Accept-Ranges` (measured: `paused` never turned false).
 */
function fulfillMedia(route: Route, name: string): Promise<void> {
  // The second video's files are the first one's.
  const body = readFileSync(join(FIXTURES, name.replace('-second', '')));
  const contentType = name.endsWith('.mp4') ? 'video/mp4' : 'image/webp';
  const range = /^bytes=(\d*)-(\d*)$/.exec(route.request().headers()['range'] ?? '');
  if (!range) {
    return route.fulfill({
      status: 200,
      body,
      headers: { 'Content-Type': contentType, 'Accept-Ranges': 'bytes' },
    });
  }
  const start = range[1] ? Number(range[1]) : 0;
  const end = range[2] ? Math.min(Number(range[2]), body.length - 1) : body.length - 1;
  return route.fulfill({
    status: 206,
    body: body.subarray(start, end + 1),
    headers: {
      'Content-Type': contentType,
      'Accept-Ranges': 'bytes',
      'Content-Range': `bytes ${start}-${end}/${body.length}`,
    },
  });
}

async function mockMedia(
  page: Page,
  video: typeof DESCRIPTOR | null,
  next: (typeof DESCRIPTOR)[] = []
): Promise<void> {
  await page.route('**/api/landing-media', route => route.fulfill({ json: { video, next } }));
  await page.route(BEATS_URL, route =>
    route.fulfill({ path: join(FIXTURES, 'clip-beats.json'), contentType: 'application/json' })
  );
  await page.route(`**${MEDIA_PREFIX}*`, route =>
    fulfillMedia(route, route.request().url().split('/').pop() ?? '')
  );
}

const section = (page: Page) => page.getByTestId('landing-video');
const player = (page: Page) => page.getByTestId('landing-video-player');
/** The operator's video, the one with sound: the companion chapter shows a muted film of its own. */
const video = (page: Page) => player(page).locator('video');
const isPaused = (page: Page) => video(page).evaluate(v => (v as HTMLVideoElement).paused);
const isMuted = (page: Page) => video(page).evaluate(v => (v as HTMLVideoElement).muted);
/** The file the element is playing, by its name. */
const playingFile = (page: Page) =>
  video(page).evaluate(v => (v as HTMLVideoElement).currentSrc.split('/').pop() ?? '');
/** Marks the element and counts its reloads (`emptied`): the element is what
 *  must survive a navigation, never its clock — see the test leaving the landing. */
const markVideo = (page: Page) =>
  video(page).evaluate(v => {
    const marked = v as HTMLVideoElement & { e2eReloads?: number };
    marked.e2eReloads = 0;
    marked.addEventListener('emptied', () => (marked.e2eReloads = (marked.e2eReloads ?? 0) + 1));
  });
/** The marked element's reload count — `null` when the element was replaced. */
const reloadsOfMarked = (page: Page) =>
  video(page).evaluate(v => (v as HTMLVideoElement & { e2eReloads?: number }).e2eReloads ?? null);
const beating = (page: Page) => page.locator('html').getAttribute('data-beat');

/**
 * Wait for every finite animation to end before an axe scan: the sections
 * passed on the way down play their entrance (`FadeInOnScroll`, opacity from
 * 0 over 0.6 s), and scanned mid-fade axe composites a translucent text over
 * the background and reports contrast violations no reader ever sees
 * (measured: 61). The infinite ones never end.
 */
async function awaitAnimations(page: Page): Promise<void> {
  await page.waitForFunction(() =>
    document
      .getAnimations()
      .every(a => a.playState === 'finished' || a.effect?.getTiming().iterations === Infinity)
  );
}

/**
 * A plain scroll to the home's last section, the ways in, far below the video: a beating title
 * is never « stable » for Playwright's click.
 */
const scrollToTheWaysIn = (page: Page) =>
  page.evaluate(() => document.getElementById('start-title')?.scrollIntoView());

/** The companions drawn on the page that are told the beat themselves. */
const beatingCompanions = (page: Page) =>
  page
    .locator('.cosmos .lia-eyes')
    .evaluateAll(
      companions =>
        companions.filter(el => (el as HTMLElement).style.getPropertyValue('--beat') !== '').length
    );

test.describe('landing video — no video configured', () => {
  test('the section does not exist, nor any player', async ({ page }) => {
    await mockMedia(page, null);
    const answered = page.waitForResponse('**/api/landing-media');
    await page.goto('/fr');
    await answered;
    await awaitStyledPage(page, 'landing without video');
    await expect(section(page)).toHaveCount(0);
    await expect(player(page)).toHaveCount(0);
  });
});

test('the complete presentation recovers on explicit refresh and restores its opener focus', async ({
  page,
}) => {
  await mockMedia(page, null);
  const refreshQueries: string[] = [];
  await page.route(/\/api\/landing-media\?refresh=1$/, route => {
    refreshQueries.push(new URL(route.request().url()).search);
    return route.fulfill({
      headers: { 'Cache-Control': 'no-store' },
      json: { video: null, presentation: DESCRIPTOR },
    });
  });
  await page.goto('/fr');
  await awaitStyledPage(page, 'landing presentation before recovery');
  await waitForHydration(page, '[data-testid="hero-cta-presentation"]');
  // The hero's way to the film, a quiet link under its two calls since 2026-12-19; the « ways
  // in » at the foot of the page open the same dialog.
  const opener = page.getByTestId('hero-cta-presentation').first();
  await expect(opener).toHaveAccessibleName(fr.landing.home.hero.film);
  await opener.click();
  const dialog = page.getByRole('dialog', { name: 'La présentation de LIA' });
  await expect(dialog.getByText('La présentation est momentanément indisponible.')).toBeVisible();
  await expect(dialog.locator('video')).toHaveCount(0);
  expect(refreshQueries).toEqual([]);

  await dialog.getByRole('button', { name: 'Réessayer', exact: true }).click();
  const film = dialog.locator('video');
  await expect(film).toHaveAttribute('controls', '');
  await expect(film.locator('source')).toHaveAttribute('src', '/e2e-media/clip.mp4');
  await expect
    .poll(() => film.evaluate(element => (element as HTMLVideoElement).readyState))
    .toBeGreaterThanOrEqual(2);
  await expect
    .poll(() => film.evaluate(element => (element as HTMLVideoElement).videoWidth))
    .toBeGreaterThan(0);
  expect(refreshQueries).toEqual(['?refresh=1']);
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(opener).toBeFocused();
});

/**
 * A browser's autoplay policy, emulated: sound without a user gesture is
 * refused with `NotAllowedError`, a muted start is not, and a gesture lifts
 * the refusal. Emulated rather than switched on, because the headless shell
 * does not refuse anything (measured: `--autoplay-policy=user-gesture-required`
 * still played with sound), and the component's fallback is what the test
 * must exercise.
 *
 * The gesture is a REAL input event, never `navigator.userActivation`: under
 * Playwright every `evaluate` — and every `expect`, which evaluates — is a user
 * gesture to Chromium (measured: `isActive` false from load until the first
 * `page.evaluate`, then true for about five seconds after each one), so the
 * activation flag was on before the video's first `play()`. A pointer or a
 * key is produced by `locator.click()` and `keyboard.press()` alone — a
 * `mouse.wheel` grants nothing, as in a real browser.
 */
async function refuseSoundWithoutGesture(page: Page): Promise<void> {
  await page.addInitScript(() => {
    let gestured = false;
    for (const type of ['pointerdown', 'keydown']) {
      window.addEventListener(
        type,
        () => {
          gestured = true;
        },
        { capture: true, passive: true }
      );
    }
    const original = HTMLMediaElement.prototype.play;
    HTMLMediaElement.prototype.play = function play(this: HTMLMediaElement) {
      if (!this.muted && !gestured) {
        return Promise.reject(
          new DOMException(
            'play() failed because the user did not interact with the document first.',
            'NotAllowedError'
          )
        );
      }
      return original.call(this);
    };
  });
}

test.describe('landing video — configured, motion allowed, the browser wants a gesture for sound', () => {
  // contextOptions, not the top-level option: the config sets the default through
  // contextOptions, which wins (measured: the top-level override left `reduce`).
  test.use({ contextOptions: { reducedMotion: 'no-preference' }, locale: 'fr-FR' });
  // Its pause comes after the 2 s fixture has looped, and Playwright's WebKit
  // (the Linux port's GStreamer media stack, not Safari's) cannot loop: it seeks
  // to 0 for ever, and a `pause()` there is undone by the engine's own `play`
  // event, no script asking (measured: 3 journeys of 8). Chromium and Firefox
  // run it; the other journeys pause before the loop or read no clock, and
  // run in WebKit too.
  test.skip(
    ({ browserName }) => browserName === 'webkit',
    'WebKit here cannot pause a looping video'
  );

  test('starts muted when sound is refused, obeys its controls, keeps its music docked off-screen', async ({
    page,
  }, testInfo) => {
    await refuseSoundWithoutGesture(page);
    await mockMedia(page, DESCRIPTOR);
    await page.goto('/fr');
    await awaitStyledPage(page, 'landing with video');

    await expect(section(page)).toBeVisible();
    await expect(section(page).getByRole('link', { name: /@fixture/ })).toHaveAttribute(
      'href',
      'https://example.org/fixture'
    );
    await expect(section(page).getByText('Vidéo générée par IA')).toBeVisible();

    await section(page).scrollIntoViewIfNeeded();
    await expect(player(page)).toHaveAttribute('data-mode', 'framed');
    await expect(video(page)).toHaveAttribute('loop', '');
    await expect(video(page)).toHaveAttribute('playsinline', '');
    // Sound was wanted, refused without a gesture, and the start fell back to muted.
    await expect.poll(() => isPaused(page), { timeout: 10_000 }).toBe(false);
    expect(await isMuted(page)).toBe(true);

    const playPause = page.getByTestId('landing-video-play');
    await expect(playPause).toHaveAccessibleName('Mettre la vidéo en pause');
    await playPause.click();
    await expect.poll(() => isPaused(page)).toBe(true);
    await expect(playPause).toHaveAccessibleName('Lire la vidéo');
    await playPause.click();
    await expect.poll(() => isPaused(page)).toBe(false);

    const sound = page.getByTestId('landing-video-sound');
    await expect(sound).toHaveAttribute('aria-pressed', 'false');
    const beats = observePendingRequest(page.waitForRequest(BEATS_URL));
    await sound.click();
    await beats.wait();
    expect(await isMuted(page)).toBe(false);
    await expect(sound).toHaveAttribute('aria-pressed', 'true');
    await expect.poll(() => beating(page)).not.toBeNull();

    // Scrolling far away with the sound on: the music goes on, docked.
    await scrollToTheWaysIn(page);
    await expect(player(page)).toHaveAttribute('data-mode', 'docked');
    const dock = page.getByRole('group', { name: 'Vidéo en lecture' });
    await expect(dock).toBeVisible();
    expect(await isPaused(page)).toBe(false);
    await expect(dock.getByRole('link', { name: 'Revenir à la vidéo' })).toHaveAttribute(
      'href',
      /#video$/
    );

    await awaitAnimations(page);
    const { blocking } = await scanPage(page, testInfo, '/landing-video');
    expect(blocking).toEqual([]);

    await dock.getByRole('button', { name: 'Mettre la vidéo en pause' }).click();
    await expect.poll(() => isPaused(page)).toBe(true);
    await expect(dock).toHaveCount(0);
    await expect(player(page)).toHaveAttribute('data-mode', 'framed');
  });
});

test.describe('landing video — configured, motion allowed, the browser allows sound', () => {
  // The headless shell allows sound without a gesture (measured, and Playwright
  // refuses launchOptions inside a describe anyway): nothing to pin here.
  test.use({ contextOptions: { reducedMotion: 'no-preference' }, locale: 'fr-FR' });

  test('starts with the sound, the titles beat, and a click from the dock mutes it', async ({
    page,
  }) => {
    await mockMedia(page, DESCRIPTOR);
    const beats = observePendingRequest(page.waitForRequest(BEATS_URL));
    await page.goto('/fr');
    await awaitStyledPage(page, 'landing with video, sound allowed');
    await section(page).scrollIntoViewIfNeeded();

    await expect.poll(() => isPaused(page), { timeout: 10_000 }).toBe(false);
    expect(await isMuted(page)).toBe(false);
    const sound = page.getByTestId('landing-video-sound');
    await expect(sound).toHaveAttribute('aria-pressed', 'true');
    await beats.wait();
    await expect.poll(() => beating(page)).not.toBeNull();

    // The hero title beats too — its three drawn lines IN TURN (beat n → line n mod 3), since
    // the entrance animation owns the h1's own transform: each line's transform derives from
    // its own envelope. The sentence a screen reader hears is not drawn, and is not counted.
    const heroLines = page.locator('main h1 > span[aria-hidden="true"]');
    await expect(heroLines).toHaveCount(3);
    const leaders = await heroLines.evaluateAll(async lines => {
      const scaleOf = (line: Element) => {
        const { transform } = getComputedStyle(line);
        return transform === 'none' ? 1 : new DOMMatrixReadOnly(transform).a;
      };
      const led = new Set<number>();
      // Three seconds: every turn of the two-second fixture's beat map comes at least once.
      const end = performance.now() + 3_000;
      while (performance.now() < end) {
        const scales = lines.map(scaleOf);
        const top = Math.max(...scales);
        if (top > 1.002) led.add(scales.indexOf(top));
        await new Promise(resolve => requestAnimationFrame(resolve));
      }
      return [...led].sort();
    });
    expect(leaders, 'each line of the title leads on a beat of its own').toEqual([0, 1, 2]);
    // So does BIP, told itself: a value on the document is inherited, and restyled the whole
    // page at every frame (ten pictures a second, 2026-12-19).
    await expect.poll(() => beatingCompanions(page)).toBeGreaterThan(0);
    expect(
      await page.evaluate(() =>
        [...document.documentElement.style].filter(name => name.startsWith('--beat'))
      )
    ).toEqual([]);

    await scrollToTheWaysIn(page);
    const dock = page.getByRole('group', { name: 'Vidéo en lecture' });
    await expect(dock).toBeVisible();
    expect(await isPaused(page)).toBe(false);
    // Past the hero the floating BIP takes over, and keeps the beat.
    const floating = page.locator('.lia-eyes-widget .lia-eyes');
    await expect
      .poll(() => floating.evaluate(el => (el as HTMLElement).style.getPropertyValue('--beat')))
      .not.toBe('');

    // Muting from the dock: a muted video off-screen pauses, the dock goes.
    await dock.getByRole('button', { name: 'Couper le son' }).click();
    await expect.poll(() => isMuted(page)).toBe(true);
    await expect.poll(() => isPaused(page)).toBe(true);
    await expect(dock).toHaveCount(0);
  });

  test('keeps playing across the public pages, the titles there beating, and stops at sign-in', async ({
    page,
  }) => {
    await mockMedia(page, DESCRIPTOR);
    await page.goto('/fr');
    await awaitStyledPage(page, 'landing with video, before leaving');
    await section(page).scrollIntoViewIfNeeded();
    await expect.poll(() => isPaused(page), { timeout: 10_000 }).toBe(false);
    await expect.poll(() => beating(page)).not.toBeNull();
    // The SAME element, never reloaded — not a clock that kept advancing:
    // Playwright's WebKit (GStreamer) cannot loop a video, and at the end of
    // the 2 s fixture it seeks to 0 for ever (measured: ~1,500 `seeking` in
    // 6 s on the fixture and on plain ffmpeg clips alike, Chromium looping
    // them), so `currentTime` read 0 on a player that never left. A reload is
    // what `emptied` announces; a replaced element carries no mark.
    await markVideo(page);

    // The header's own link: a client-side navigation, the layout stays.
    await page.locator('header').getByRole('link', { name: 'Blog' }).first().click();
    await page.waitForURL(/\/blog/);
    await awaitStyledPage(page, 'blog with the music on');
    await expect(player(page)).toHaveAttribute('data-mode', 'docked');
    await expect(page.getByRole('group', { name: 'Vidéo en lecture' })).toBeVisible();
    expect(await isPaused(page)).toBe(false);
    expect(await isMuted(page)).toBe(false);
    expect(await reloadsOfMarked(page), 'the same <video>, never reloaded').toBe(0);
    await expect.poll(() => beating(page)).not.toBeNull();
    const blogTitle = page.locator('main h2').first();
    await expect
      .poll(() => blogTitle.evaluate(el => getComputedStyle(el).transform), { timeout: 5_000 })
      .not.toBe('none');

    // Sign-in: the player stops and leaves.
    await page.locator('header').getByRole('link', { name: 'Se connecter' }).first().click();
    await page.waitForURL(/\/login/);
    await expect(video(page)).toHaveCount(0);
    await expect(player(page)).toHaveCount(0);
    await expect.poll(() => beating(page)).toBeNull();
  });
});

test.describe('landing video — configured, reduced motion', () => {
  test.use({ contextOptions: { reducedMotion: 'reduce' }, locale: 'fr-FR' });

  test('stays on its poster until the reader presses play', async ({ page }) => {
    await mockMedia(page, DESCRIPTOR);
    await page.goto('/fr');
    await awaitStyledPage(page, 'landing with video, reduced motion');
    await section(page).scrollIntoViewIfNeeded();
    await expect(video(page).locator('source')).toHaveCount(1);
    await page.waitForTimeout(1_000);
    expect(await isPaused(page)).toBe(true);

    await page.getByTestId('landing-video-play').click();
    await expect.poll(() => isPaused(page), { timeout: 10_000 }).toBe(false);
  });
});

test.describe('landing video — a playlist of two', () => {
  test.use({ contextOptions: { reducedMotion: 'no-preference' }, locale: 'fr-FR' });

  test('plays the second video when the first ends, with its credit and its beats, then the first again', async ({
    page,
  }) => {
    await mockMedia(page, DESCRIPTOR, [SECOND]);
    const secondBeats = observePendingRequest(
      page.waitForRequest(request => request.url().endsWith('/beats?video=1'))
    );
    await page.goto('/fr');
    await awaitStyledPage(page, 'landing with a playlist');
    await section(page).scrollIntoViewIfNeeded();

    await expect.poll(() => isPaused(page), { timeout: 10_000 }).toBe(false);
    // One of several videos ends: no loop on the element.
    await expect(video(page)).not.toHaveAttribute('loop');
    expect(await playingFile(page)).toBe('clip.mp4');
    await expect(section(page).getByRole('link', { name: /@fixture/ })).toBeVisible();

    // The 2 s clip ends: the same element takes the second video and plays on, sound kept.
    await expect.poll(() => playingFile(page), { timeout: 10_000 }).toBe('clip-second.mp4');
    await expect.poll(() => isPaused(page), { timeout: 10_000 }).toBe(false);
    expect(await isMuted(page)).toBe(false);
    await expect(section(page).getByRole('link', { name: /@second/ })).toHaveAttribute(
      'href',
      'https://example.org/second'
    );
    await expect(section(page).getByRole('link', { name: /@fixture/ })).toHaveCount(0);
    await secondBeats.wait();
    await expect.poll(() => beating(page)).not.toBeNull();

    // After the last one, the first comes back.
    await expect.poll(() => playingFile(page), { timeout: 10_000 }).toBe('clip.mp4');
    await expect.poll(() => isPaused(page), { timeout: 10_000 }).toBe(false);
    await expect(section(page).getByRole('link', { name: /@fixture/ })).toBeVisible();
  });

  test('the next-video button skips at once, from a pause and from the keyboard, then back to the first', async ({
    page,
  }) => {
    await mockMedia(page, DESCRIPTOR, [SECOND]);
    await page.goto('/fr');
    await awaitStyledPage(page, 'landing with a playlist, skipping');
    await expect(video(page)).toHaveCount(1);
    // The 2 s clips are slowed down BEFORE their sources load (`load()` restores the
    // default rate), so no video ends by itself during the journey: every switch
    // seen here is the button's.
    await video(page).evaluate(v => {
      const element = v as HTMLVideoElement;
      element.defaultPlaybackRate = 0.1;
      element.playbackRate = 0.1;
    });
    await section(page).scrollIntoViewIfNeeded();
    await expect.poll(() => isPaused(page), { timeout: 10_000 }).toBe(false);
    expect(await playingFile(page)).toBe('clip.mp4');

    // From a pause the visitor asked for: a skip is a request to watch, it plays.
    await page.getByTestId('landing-video-play').click();
    await expect.poll(() => isPaused(page)).toBe(true);
    const next = page.getByRole('button', { name: 'Lire la vidéo suivante' });
    await next.click();
    await expect.poll(() => playingFile(page), { timeout: 10_000 }).toBe('clip-second.mp4');
    await expect.poll(() => isPaused(page), { timeout: 10_000 }).toBe(false);
    await expect(section(page).getByRole('link', { name: /@second/ })).toBeVisible();
    await expect(page.getByTestId('landing-video-play')).toHaveAccessibleName(
      'Mettre la vidéo en pause'
    );

    // From the keyboard, while playing: after the last video, the first comes back.
    await next.focus();
    await page.keyboard.press('Enter');
    await expect.poll(() => playingFile(page), { timeout: 10_000 }).toBe('clip.mp4');
    await expect.poll(() => isPaused(page), { timeout: 10_000 }).toBe(false);
    await expect(next).toBeFocused();
    await expect(section(page).getByRole('link', { name: /@fixture/ })).toBeVisible();
  });
});
