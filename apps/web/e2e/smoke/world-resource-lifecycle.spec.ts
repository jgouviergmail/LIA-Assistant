import type { Page } from '@playwright/test';
import { test, expect } from '../fixtures';
import { enterWorld, revealWorldActions, revealWorldControls } from '../fixtures/world-admission';
import { retainedWorldTextureMiB, WORLD_ART_TEXTURE_BUDGET_MIB } from '../fixtures/world-art';
import { installInertWorldAdmission } from '../fixtures/world-session';
import fr from '../../locales/fr/translation.json';
import { suiteNow } from '../fixtures/clock';

const periodicReads = new Set([
  'GET /api/v1/agents/runs/active',
  'POST /api/v1/world/messages/read',
]);

function recordNavigationRequests(page: Page): string[] {
  const unexpected: string[] = [];
  page.on('request', request => {
    const { pathname } = new URL(request.url());
    if (!pathname.startsWith('/api/v1/')) return;
    const call = `${request.method()} ${pathname}`;
    if (!periodicReads.has(call)) unexpected.push(call);
  });
  return unexpected;
}

async function chooseLanguageQuarter(page: Page): Promise<void> {
  await revealWorldControls(page);
  await page.locator('[data-world-place-menu]').click();
  await page
    .locator('.world-map-directory')
    .getByRole('menuitem', { name: fr.world.zones['language-quarter'], exact: true })
    .click();
}

function avatarPosition(page: Page) {
  return page
    .locator('.world-minimap circle')
    .last()
    .evaluate(node => [node.getAttribute('cx'), node.getAttribute('cy')]);
}

async function canvasCenter(page: Page) {
  const box = await page.locator('canvas.world-canvas').boundingBox();
  if (!box) throw new Error('World canvas is not visible');
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
}

test('world resources: pan and zoom keep the avatar still and walking restores follow', async ({
  page,
  authenticate,
  apiNetworkGuard,
}) => {
  const user = await authenticate();
  await installInertWorldAdmission(page, user.id);
  await page.goto('/fr/dashboard/world');
  await enterWorld(page);
  const canvas = page.locator('canvas.world-canvas');
  await expect(canvas).toBeVisible();
  await chooseLanguageQuarter(page);
  const follow = page.locator(`button[aria-label="${fr.world.recenter}"]`);
  await expect(follow).toHaveAttribute('aria-pressed', 'false');
  const guarded = apiNetworkGuard.blockedRequests.length;
  const unexpected = recordNavigationRequests(page);
  const start = await avatarPosition(page);
  const { x, y } = await canvasCenter(page);
  for (const distance of [145, -145, 145, -145]) {
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x + distance, y + 40, { steps: 8 });
    await page.mouse.up();
    expect(await avatarPosition(page)).toEqual(start);
  }
  const zoom = page.locator('[data-world-zoom]');
  const beforeZoom = await zoom.innerText();
  await page.mouse.move(x, y);
  await page.mouse.wheel(0, -220);
  await expect(zoom).not.toHaveText(beforeZoom);
  expect(await avatarPosition(page)).toEqual(start);
  await expect(follow).toHaveAttribute('aria-pressed', 'false');
  await canvas.focus();
  await page.keyboard.down('ArrowRight');
  try {
    await expect.poll(() => avatarPosition(page)).not.toEqual(start);
    await expect(follow).toHaveAttribute('aria-pressed', 'true');
  } finally {
    await page.keyboard.up('ArrowRight');
  }
  expect(unexpected).toEqual([]);
  expect(apiNetworkGuard.blockedRequests.slice(guarded)).toEqual([]);
});

test('world resources: the texture budget holds through two lighting cycles in one visit', async ({
  page,
  authenticate,
  mockApi,
}, info) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.clock.install({ time: suiteNow() });
  const user = await authenticate();
  await installInertWorldAdmission(page, user.id);
  let hour = '15';
  await mockApi([
    {
      url: '**/api/v1/world/environment',
      handler: route =>
        route.fulfill({
          json: {
            server_time: Date.parse(`2026-10-25T${hour}:00:00Z`) / 1000,
            timezone: 'UTC',
            weather: null,
          },
        }),
    },
  ]);
  await page.goto('/fr/dashboard/world');
  await enterWorld(page);
  const world = page.locator('[data-world-phase]');
  await expect(world).toHaveAttribute('data-world-phase', 'afternoon');
  await revealWorldControls(page);
  const zoomOut = page.getByRole('button', { name: fr.world.zoom_out, exact: true });
  for (let step = 0; step < 3; step++) await zoomOut.click();
  await page.getByRole('button', { name: fr.world.metrics, exact: true }).click();
  const recenter = page.locator(`button[aria-label="${fr.world.recenter}"]`);
  const samples: { phase: string; textureMiB: number }[] = [];
  for (const [time, phase] of [
    ['15', 'afternoon'],
    ['01', 'night'],
    ['06', 'dawn'],
    ['09', 'morning'],
    ['19', 'evening'],
    ['01', 'night'],
    ['15', 'afternoon'],
  ]) {
    if (time !== hour) {
      hour = time;
      const refreshed = page.waitForResponse(
        response =>
          new URL(response.url()).pathname === '/api/v1/world/environment' && response.ok()
      );
      // Move the application's own refresh clock, keeping its API and runtime entry points.
      await page.clock.fastForward(16 * 60_000);
      await refreshed;
      await expect(world).toHaveAttribute('data-world-phase', phase);
    }
    await revealWorldActions(page);
    await recenter.click();
    await expect(recenter).toHaveAttribute('aria-pressed', 'true');
    await chooseLanguageQuarter(page);
    await expect(recenter).toHaveAttribute('aria-pressed', 'false');
    // One clock jump crosses the HUD's 200 ms sample interval. Replaying every
    // animation frame would turn this budget assertion into an unrelated render load test.
    await page.clock.fastForward(300);
    const textureMiB = await retainedWorldTextureMiB(page);
    expect(textureMiB, phase).toBeGreaterThan(0);
    expect(textureMiB, phase).toBeLessThanOrEqual(WORLD_ART_TEXTURE_BUDGET_MIB);
    samples.push({ phase, textureMiB });
  }
  await info.attach('lighting-textures', {
    body: JSON.stringify(samples),
    contentType: 'application/json',
  });
});

declare global {
  interface Window {
    worldResourceProbe: { paints: number };
  }
}

test.describe('compact World ownership', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, deviceScaleFactor: 3 });

  test('world resources: rotate, suspend, resume and dispose across three admissions', async ({
    page,
    context,
    browserName,
    authenticate,
  }) => {
    const faults: string[] = [];
    page.on('pageerror', error => faults.push(error.message));
    await page.addInitScript(() => {
      const probe = (window.worldResourceProbe = { paints: 0 });
      const draw = CanvasRenderingContext2D.prototype.drawImage;
      CanvasRenderingContext2D.prototype.drawImage = function (
        this: CanvasRenderingContext2D,
        ...args: [CanvasImageSource, ...number[]]
      ) {
        if (this.canvas.classList.contains('world-canvas')) probe.paints++;
        Reflect.apply(draw, this, args);
      };
    });
    const user = await authenticate();
    await installInertWorldAdmission(page, user.id);
    await page.goto('/fr/dashboard/world');
    const canvas = page.locator('canvas.world-canvas');
    const paints = () => page.evaluate(() => window.worldResourceProbe.paints);
    for (let visit = 0; visit < 3; visit++) {
      const beforeEntry = await paints();
      await enterWorld(page);
      await expect(canvas).toBeVisible();
      await expect.poll(paints).toBeGreaterThan(beforeEntry);
      if (visit === 0) {
        await chooseLanguageQuarter(page);
        const toggle = page.locator('.world-hud-toggle');
        if ((await toggle.getAttribute('aria-expanded')) === 'true') await toggle.click();
        const before = await avatarPosition(page);
        if (browserName === 'chromium') {
          const zoom = page.locator('[data-world-zoom]');
          const initial = await zoom.textContent();
          const { x, y } = await canvasCenter(page);
          const input = await context.newCDPSession(page);
          const touch = (spread: number) => [
            { x: x - spread, y, id: 0 },
            { x: x + spread, y, id: 1 },
          ];
          try {
            await input.send('Input.dispatchTouchEvent', {
              type: 'touchStart',
              touchPoints: touch(28),
            });
            await input.send('Input.dispatchTouchEvent', {
              type: 'touchMove',
              touchPoints: touch(80),
            });
            await input.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
            await expect(zoom).not.toHaveText(initial ?? '');
          } finally {
            await input.detach();
          }
          expect(await avatarPosition(page)).toEqual(before);
        }
        await page.setViewportSize({ width: 844, height: 390 });
        await expect(canvas).toBeVisible();
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
          844
        );
        await page.evaluate(() => {
          Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
          document.dispatchEvent(new Event('visibilitychange'));
        });
        try {
          const suspended = await paints();
          await nextPresentations(page);
          expect(await paints()).toBe(suspended);
        } finally {
          await page.evaluate(() => {
            Reflect.deleteProperty(document, 'hidden');
            document.dispatchEvent(new Event('visibilitychange'));
          });
        }
        const resumed = await paints();
        await expect.poll(paints).toBeGreaterThan(resumed);
      }
      const surface = await canvas.elementHandle();
      if (!surface) throw new Error('Could not track the entered World canvas');
      try {
        await revealWorldControls(page);
        await page.getByRole('button', { name: fr.world.session.leave, exact: true }).click();
        await expect(canvas).toHaveCount(0);
        // React may detach before its cleanup runs. Check the exact owned surface.
        await expect
          .poll(() =>
            surface.evaluate(node => {
              if (!(node instanceof HTMLCanvasElement)) throw new Error('Expected a canvas');
              return [node.width, node.height];
            })
          )
          .toEqual([1, 1]);
        const exited = await paints();
        await nextPresentations(page);
        expect(await paints()).toBe(exited);
      } finally {
        await surface.dispose();
      }
    }
    expect(faults).toEqual([]);
  });
});

async function nextPresentations(page: Page): Promise<void> {
  // Span several low-quality render periods on fast displays as well.
  await page.evaluate(
    () =>
      new Promise<void>(resolve => {
        const deadline = performance.now() + 120;
        function presented(now: number) {
          if (now >= deadline) resolve();
          else requestAnimationFrame(presented);
        }
        requestAnimationFrame(presented);
      })
  );
}
