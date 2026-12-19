/**
 * Hermetic social gestures: the World socket's receipt, never the press,
 * decides what the scene announces. A gesture the authority refuses announces
 * nothing, and the person is told why. Two independent browsers exchanging a
 * gesture through the real authority are proven in `native/world-emotes.spec.ts`.
 */
import { test, expect } from '../fixtures';
import type { Locator, Page } from '@playwright/test';
import {
  installInertWorldAdmission,
  type WorldCommandAuthority,
  type WorldReceipt,
} from '../fixtures/world-session';
import { enterWorld } from '../fixtures/world-admission';
import { scanPage } from '../a11y/scan';
import { EMOTES, EMOTE_SECONDS, type EmoteKind } from '../../src/features/world/emote-catalogue';
import en from '../../locales/en/translation.json';
import { suiteNow } from '../fixtures/clock';

type Verdict = Extract<WorldReceipt, { kind: 'emote' }>['result'];

/** The server's gesture rule for this journey: it answers what the spec decides. */
function gestureDesk() {
  const sent: EmoteKind[] = [];
  let next: Verdict = 'accepted';
  let serial = 0;
  const authority: WorldCommandAuthority = {
    answer({ type, seq, frame }) {
      const kind = EMOTES.find(item => item === frame.emote);
      if (type !== 'emote' || seq === null || !kind) return undefined;
      sent.push(kind);
      const result = next;
      if (result !== 'accepted') return { receipt: { seq, kind: 'emote', result } };
      return {
        receipt: { seq, kind: 'emote', result },
        you: {
          emote: { emote: kind, serial: ++serial, expires_at: suiteNow() / 1000 + EMOTE_SECONDS },
        },
      };
    },
  };
  return {
    authority,
    sent: () => [...sent],
    answerNext(result: Verdict) {
      next = result;
    },
  };
}

async function gestureSurface(page: Page): Promise<Locator> {
  const trigger = page.getByRole('button', { name: en.world.emotes.title, exact: true });
  if ((await trigger.getAttribute('aria-expanded')) === 'false') await trigger.click();
  const menu = page.getByRole('menu', { name: en.world.emotes.title, exact: true });
  await expect(menu).toBeVisible();
  return menu;
}
async function gesture(page: Page, kind: EmoteKind): Promise<void> {
  const surface = await gestureSurface(page);
  await surface.getByRole('menuitem', { name: new RegExp('^' + en.world.emotes[kind]) }).click();
  // A gesture hands the keyboard back to the scene it was made in.
  await page.clock.fastForward(32);
  await expect(page.locator('canvas.world-canvas')).toBeFocused();
  await expect(surface).toBeVisible();
}

for (const [device, viewport] of [
  ['desktop', { width: 1280, height: 900 }],
  ['phone', { width: 390, height: 844 }],
] as const)
  test(`a gesture is announced from its server receipt, a refusal is told, never announced (${device})`, async ({
    page,
    authenticate,
  }, info) => {
    await page.setViewportSize(viewport);
    const errors: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.clock.install({ time: suiteNow() });
    const user = await authenticate();
    const desk = gestureDesk();
    const world = await installInertWorldAdmission(page, user.id, { commands: desk.authority });
    await page.goto('/en/dashboard/world');
    await enterWorld(page);
    await expect(page.locator('.world-prototype')).toHaveAttribute('data-world-status', 'shared');
    const announced = (kind: EmoteKind) =>
      page.locator(`[data-world-emote="${kind}"][data-world-emote-actor="${user.id}"]`);

    const surface = await gestureSurface(page);
    const scan = await scanPage(page, info, 'world-gestures-' + device, '[role="menu"]');
    expect(scan.blocking, scan.summary).toEqual([]);
    await page.keyboard.press('Escape');
    await expect(surface).toBeHidden();

    const feedback = page.locator('[data-world-emote-feedback]');
    await gesture(page, 'wave');
    await expect.poll(desk.sent).toEqual(['wave']);
    // One translated sentence names who made which gesture.
    await expect(announced('wave')).toHaveText(
      en.world.emotes.announcements.wave.replace('{{alias}}', 'Explorer')
    );
    await expect(feedback.filter({ hasText: /\S/ })).toHaveCount(0);
    await page.screenshot({ path: info.outputPath(`world-gesture-${device}.png`) });
    // The server's deadline ends the gesture; nothing replays it.
    await expect(announced('wave')).toHaveCount(0);

    // Past the interval the page sends again; the authority's refusal wins,
    // announces nothing and is said to the person.
    // Hold the browser clock through the next two presses so rendering and
    // automation delays cannot turn an inside-window press into an allowed one.
    await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 1000);
    desk.answerNext('rate_limited');
    await gesture(page, 'thanks');
    await expect.poll(desk.sent).toEqual(['wave', 'thanks']);
    const sentence = page.locator('[data-world-emote-feedback="rate_limited"] p');
    await expect(sentence).toHaveText(en.world.emotes.rate_limited);
    await expect(sentence).toBeVisible();
    // Said through a live status region, not only drawn.
    await expect(
      page.getByRole('status').filter({ hasText: en.world.emotes.rate_limited })
    ).toHaveCount(1);
    const serverRefusal = await sentence.elementHandle();

    // Inside the interval the page refuses on its own: nothing is sent, and the
    // refusal is said again, as a new announcement.
    await page.clock.fastForward((EMOTE_SECONDS * 1000) / 2);
    await gesture(page, 'laugh');
    await expect.poll(() => serverRefusal?.evaluate(node => node.isConnected)).toBe(false);
    await expect(sentence).toHaveText(en.world.emotes.rate_limited);
    await world.afterSnapshots(5);
    expect(desk.sent()).toEqual(['wave', 'thanks']);
    for (const kind of ['thanks', 'laugh'] as const) await expect(announced(kind)).toHaveCount(0);
    expect(errors).toEqual([]);
  });
