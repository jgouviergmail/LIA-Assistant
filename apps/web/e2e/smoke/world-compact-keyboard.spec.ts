/**
 * The quick conversation bar across an iOS keyboard pan (owner report 2026-11-20: once a
 * message was sent, the bar collapsed and its field shrank to a sliver while « Dictate »
 * showed). Only the coordinate boundary is replayed, as in
 * `selection-keyboard-position.spec.ts`: WebKit's client rectangles follow the visual
 * viewport while fixed positions keep the layout viewport. The app, focus, layout and
 * painting stay real, and `locator.boundingBox()` reads the engine's painted quads,
 * independently of the replayed getter.
 */
import type { Locator, Page } from '@playwright/test';
import { test, expect } from '../fixtures';
import { installInertWorldAdmission } from '../fixtures/world-session';
import { enterWorld } from '../fixtures/world-admission';
import { appConfig } from '../fixtures/dashboard-shell';
import { WORLD } from '../../src/features/world/definition';
import type { PublicActor } from '../../src/features/world/protocol';
import type { WorldMailbox } from '../../src/features/world/message-protocol';
import { PUBLIC_THREAD } from '../../src/features/world/public-message-protocol';
import en from '../../locales/en/translation.json';
import { suiteNow } from '../fixtures/clock';

const PEER = '5010c2c2-4bd0-4d21-9c08-b4502db25001';
/** What a phone keyboard leaves visible of an 844 px window. */
const VISIBLE = 464;

test.use({ hasTouch: true, viewport: { width: 390, height: 844 } });

function mailbox(ownerId: string): WorldMailbox {
  const now = suiteNow() / 1000;
  return {
    server_time: now,
    ttl_seconds: 1800,
    truncated: false,
    public_truncated: false,
    public_available: true,
    messages: [
      {
        id: '5010c2c2-4bd0-4d21-9c08-b4502db25002',
        sender_id: PEER,
        sender_alias: 'Camille',
        recipient_id: ownerId,
        recipient_alias: 'Explorer',
        outgoing: false,
        language: 'en',
        status: 'original',
        original: 'A private hello',
        text: 'A private hello',
        created_at: now,
        expires_at: now + 1800,
        receipt: null,
      },
    ],
    public_messages: [],
  };
}

declare global {
  interface Window {
    __liaKeyboardPan?: (pan: number, height: number) => void;
  }
}

/**
 * Installed before the page's own code, so every subscriber listens to this viewport.
 * At no pan the replay is the identity: the page behaves natively until the keyboard.
 */
async function installKeyboardReplay(page: Page) {
  await page.addInitScript(() => {
    const nativeRect = Element.prototype.getBoundingClientRect;
    const viewport = Object.assign(new EventTarget(), {
      offsetLeft: 0,
      offsetTop: 0,
      width: window.innerWidth,
      height: window.innerHeight,
      scale: 1,
      pageLeft: 0,
      pageTop: 0,
      onresize: null,
      onscroll: null,
      onscrollend: null,
    });
    Object.defineProperty(window, 'visualViewport', { configurable: true, value: viewport });
    Element.prototype.getBoundingClientRect = function (this: Element) {
      const rect = nativeRect.call(this);
      return new DOMRect(
        rect.left - viewport.offsetLeft,
        rect.top - viewport.offsetTop,
        rect.width,
        rect.height
      );
    };
    window.__liaKeyboardPan = (pan, height) => {
      Object.assign(viewport, { offsetTop: pan, height, pageTop: window.scrollY + pan });
      viewport.dispatchEvent(new Event('resize'));
      viewport.dispatchEvent(new Event('scroll'));
    };
  });
}

/** Pan the visible band to `[pan, pan + VISIBLE]` of the layout viewport, WebKit's way. */
async function panKeyboard(page: Page, pan: number) {
  await page.evaluate(
    ({ offset, height }) => {
      if (!window.__liaKeyboardPan) throw new Error('Missing keyboard replay');
      window.__liaKeyboardPan(offset, height);
    },
    { offset: pan, height: VISIBLE }
  );
}

async function expectWholeInBand(bar: Locator, field: Locator, band: [number, number]) {
  await expect
    .poll(async () => {
      const panel = await bar.boundingBox();
      const input = await field.boundingBox();
      const clipped = await bar.evaluate(element => element.scrollHeight - element.clientHeight);
      if (!panel || !input) return 'missing';
      return {
        barInBand: panel.y >= band[0] - 1 && panel.y + panel.height <= band[1] + 1,
        fieldInBand: input.y >= band[0] && input.y + input.height <= band[1] - 7,
        fieldHeight: Math.round(input.height),
        clipped: clipped <= 1,
      };
    })
    .toEqual({ barInBand: true, fieldInBand: true, fieldHeight: 44, clipped: true });
}

test('the quick bar stays whole above the keyboard however far iOS pans to reveal the caret', async ({
  page,
  authenticate,
  mockApi,
}, info) => {
  await installKeyboardReplay(page);
  const user = await authenticate();
  const peer: PublicActor = {
    id: PEER,
    alias: 'Camille',
    position: { x: WORLD.spawn.x + 1, y: WORLD.spawn.y },
    facing: 1,
    walking: false,
  };
  await installInertWorldAdmission(page, user.id, { actors: [peer] });
  await mockApi([
    { url: '**/api/v1/world/messages/read', json: mailbox(user.id) },
    {
      // The world, and the caret's Dictate control the owner saw beside the field.
      url: '**/api/v1/config',
      json: {
        ...appConfig,
        features: { ...appConfig.features, world_enabled: true },
        capabilities: { stt: { enabled: true, family: 'voice' } },
      },
    },
  ]);
  await page.goto('/en/dashboard/world');
  await enterWorld(page);
  await expect(page.locator('.world-prototype')).toHaveAttribute('data-world-status', 'shared');
  await page.getByRole('button', { name: en.world.messages.action, exact: true }).click();
  const quick = page.getByRole('region', { name: en.world.compact.title, exact: true });
  await expect(quick).toBeVisible();
  const recipient = quick.getByRole('combobox', { name: en.world.compact.destination });
  await expect(quick.getByRole('log')).toContainText('A private hello');
  await recipient.selectOption(PUBLIC_THREAD);
  await expect(quick.getByRole('log')).toHaveCount(0);
  await expect(quick.getByRole('button', { name: en.world.compact.hide })).toHaveCount(0);
  await expect(quick.getByRole('button', { name: en.world.compact.show })).toHaveCount(0);
  await expect(quick.getByText('world.public.empty')).toHaveCount(0);
  await recipient.selectOption(PEER);
  await expect(quick.getByRole('log')).toContainText('A private hello');
  await expect(quick.getByRole('button', { name: en.world.compact.hide })).toBeVisible();
  const field = quick.getByRole('textbox', { name: en.world.messages.message, exact: true });
  await field.focus();
  const dictate = page.getByRole('toolbar', {
    name: en.selectionAssist.voice.dictate,
    exact: true,
  });
  await expect(dictate).toBeVisible();
  const sceneBottom = await page
    .locator('[data-world-compact-chat-host]')
    .evaluate(host => host.parentElement!.getBoundingClientRect().bottom);
  // From no pan to the scene's own bottom just above the keyboard: iOS pans by an
  // amount that differs between the first focus and a later reveal of the caret.
  const pans = [0, 120, 240, 320, Math.max(0, Math.round(sceneBottom - VISIBLE))];
  for (const pan of pans) {
    await panKeyboard(page, pan);
    const band: [number, number] = [pan, pan + VISIBLE];
    await expectWholeInBand(quick, field, band);
    await expect
      .poll(async () => {
        const control = await dictate.boundingBox();
        const input = await field.boundingBox();
        if (!control || !input) return false;
        // Beside the field, never over it, and in view.
        return (
          control.y + control.height <= input.y - 7 &&
          control.y >= band[0] &&
          control.y + control.height <= band[1]
        );
      })
      .toBe(true);
    // What the person sees above the keyboard: the band, nothing else.
    await page.screenshot({
      path: info.outputPath(`quick-bar-pan-${pan}.png`),
      clip: { x: 0, y: pan, width: 390, height: VISIBLE },
    });
  }
  await expect(field).toBeFocused();
});
