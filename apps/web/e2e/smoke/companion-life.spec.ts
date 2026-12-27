/**
 * The companion's own life in a real browser: it notices who opens the page, plays a little
 * scene in a quiet moment and puts it away when it is needed, answers the hand, comes in when
 * it is chosen, and stays discreet for whoever asks.
 */
import type { Locator, Page } from '@playwright/test';
import { test, expect, waitForHydration } from '../fixtures';
import { advanceSparsely } from '../fixtures/companion';
import { keepShot } from '../fixtures/evidence';
import {
  alive,
  covered,
  fetchedAvatars,
  openChat,
  PREFS_KEY,
  SETTINGS_ROUTES,
  untilIt,
} from '../fixtures/model-companion';
import en from '../../locales/en/translation.json';
import { modelAssets } from '../../src/components/eyes/model/catalogue';
import { SKETCH_FIRST_MAX_DELAY_MS } from '../../src/components/eyes/rig/sketches';

const THINGS = modelAssets('bip3d', 'male').theatre;

/** What it plays now, as the page says it. */
const plays = (companion: Locator) => companion.getAttribute('data-plays');

/** What the device remembers of the person's hand. */
const kindness = (page: Page) =>
  page.evaluate(
    key => JSON.parse(localStorage.getItem(key) ?? '{}').state?.bond?.kindness ?? 0,
    PREFS_KEY
  );

/** Lets a quiet moment come, and answers with what is then played, or `null`. */
async function nextScene(page: Page, companion: Locator): Promise<string | null> {
  for (let waited = 0; waited < SKETCH_FIRST_MAX_DELAY_MS + 5000; waited += 500) {
    await advanceSparsely(page);
    const scene = await plays(companion);
    if (scene) return scene;
  }
  return null;
}

/** The fifth poke is one too many: it sulks. Its flower is fetched while it is being poked. */
async function fivePokes(page: Page, companion: Locator, poke: () => Promise<void>) {
  const flower = page.waitForResponse(answer => answer.url().endsWith(THINGS));
  await poke();
  await flower;
  for (let more = 0; more < 4; more += 1) {
    await page.clock.runFor(400);
    await poke();
  }
  await untilIt(page, () => plays(companion), 50).toBe('sulk');
}

async function middleOf(companion: Locator) {
  const box = (await companion.boundingBox())!;
  return { x: box.x + box.width / 2, y: box.y + box.height / 2, em: box.width / 2.6 };
}

test('it waves once at who opens the page, and a navigation is no second meeting', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'en' });
  const companion = await openChat(page, mockApi, { liveliness: 'lively' });
  await mockApi(SETTINGS_ROUTES);
  await alive(page, companion);
  await untilIt(page, () => plays(companion)).toBe('waves');
  await page.clock.runFor(900);
  await keepShot(page, 'companion-life-waves.png');
  await untilIt(page, () => plays(companion)).toBeNull();

  const navigation = page.locator('header nav');
  for (const name of [en.navigation.settings, en.navigation.chat]) {
    await navigation.getByRole('link', { name, exact: true }).click();
    await untilIt(page, () => companion.getAttribute('data-model')).toBe('live');
    for (let waited = 0; waited < 3000; waited += 500) {
      await page.clock.runFor(500);
      expect(await plays(companion)).toBeNull();
    }
  }
});

test('a quiet moment brings one of its scenes, and it is put away as soon as one types', async ({
  page,
  authenticate,
  mockApi,
}) => {
  test.slow();
  await authenticate({ language: 'en' });
  const fetched = fetchedAvatars(page);
  const companion = await openChat(page, mockApi, { liveliness: 'theatrical' });
  await alive(page, companion);
  // It only waves with its own arms: the things of its scenes come after the page itself.
  expect(fetched).not.toContain(THINGS);
  await untilIt(page, () => plays(companion)).toBe('waves');
  await untilIt(page, () => plays(companion)).toBeNull();
  expect(await nextScene(page, companion)).not.toBeNull();
  expect(fetched.filter(file => file === THINGS)).toHaveLength(1);

  const scene = await plays(companion);
  await page.clock.runFor(2500);
  expect(await plays(companion)).toBe(scene);
  const picture = await covered(page, companion);
  await keepShot(page, `companion-life-${scene}.png`);
  // Whole: what it plays with never reaches the edge of its canvas.
  expect(Math.min(picture.left, picture.top)).toBeGreaterThan(0);
  expect(picture.right).toBeLessThan(picture.width - 1);

  await page.locator('textarea').fill('Are you there?');
  await untilIt(page, () => plays(companion), 50).toBeNull();
  await untilIt(page, () => companion.getAttribute('data-expression')).toBe('attentive');
});

test('a caress is remembered, one poke too many makes it sulk, and picking it up makes peace', async ({
  page,
  authenticate,
  mockApi,
}) => {
  test.slow();
  await authenticate({ language: 'en' });
  const companion = await openChat(page, mockApi);
  await alive(page, companion);
  await page.clock.runFor(1000);
  const { x, y, em } = await middleOf(companion);
  expect(await kindness(page)).toBe(0);
  // The pointer goes to and fro on the top of its head, as a hand does.
  for (let step = 0; step < 60 && (await kindness(page)) === 0; step += 1) {
    await page.mouse.move(x + Math.sin(step * 0.45) * 0.4 * em, y - 0.55 * em);
    await page.clock.runFor(50);
  }
  expect(await kindness(page)).toBe(1);
  await page.clock.runFor(400);
  await keepShot(page, 'companion-life-caress.png');

  await page.mouse.move(x, y);
  await fivePokes(page, companion, async () => {
    await page.mouse.down();
    await page.mouse.up();
  });
  await page.clock.runFor(2500);
  await keepShot(page, 'companion-life-sulk.png');
  await page.mouse.down();
  await page.mouse.up();
  await page.clock.runFor(200);
  expect(await plays(companion), 'a poke does not make up for the others').toBe('sulk');

  // Picked up, it forgets. The page moves it exactly as it always did.
  await page.mouse.down();
  await page.mouse.move(x + 2 * em, y + 1 * em, { steps: 8 });
  await untilIt(page, () => plays(companion), 50).toBeNull();
  await page.mouse.move(x + 4 * em, y + 3 * em, { steps: 8 });
  await page.clock.runFor(200);
  await keepShot(page, 'companion-life-carried.png');
  await page.mouse.up();
  await page.clock.runFor(1500);
  const after = await middleOf(companion);
  expect(after.x).toBeCloseTo(x + 4 * em, -1);
  expect(after.y).toBeCloseTo(y + 3 * em, -1);
});

test('the keyboard can poke it too, and neither scrolls the page nor moves it', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'en' });
  const companion = await openChat(page, mockApi);
  await alive(page, companion);
  await page.clock.runFor(1500);
  const widget = page.getByRole('group', { name: /LIA's expressive eyes/ });
  await widget.focus();
  const before = await middleOf(companion);
  const scrolled = await page.evaluate(() => [window.scrollX, window.scrollY]);
  await fivePokes(page, companion, () => page.keyboard.press('Space'));
  expect(await page.evaluate(() => [window.scrollX, window.scrollY])).toEqual(scrolled);
  expect(await middleOf(companion)).toEqual(before);
  await expect(widget).toBeFocused();
});

test('discreet, it plays nothing by itself and fetches nothing for it', async ({
  page,
  authenticate,
  mockApi,
}) => {
  test.slow();
  await authenticate({ language: 'en' });
  const fetched = fetchedAvatars(page);
  const companion = await openChat(page, mockApi, { liveliness: 'discreet' });
  await alive(page, companion);
  expect(await nextScene(page, companion)).toBeNull();
  expect(fetched).not.toContain(THINGS);
});

test('it comes in by itself when it has just been chosen', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'en' });
  const companion = await openChat(page, mockApi, { style: 'bip3d' });
  await mockApi(SETTINGS_ROUTES);
  await alive(page, companion);
  await page.clock.runFor(1500);
  await page.goto('/en/dashboard/settings?section=eyes-style');
  await waitForHydration(page, '#settings-section-eyes-style');
  await untilIt(page, () => companion.getAttribute('data-model')).toBe('live');
  await page.clock.runFor(3000);
  const choice = page
    .locator('#settings-section-eyes-style')
    .getByRole('button', { name: en.eyes.styles.moss3d.name, exact: true });
  await choice.focus();
  await page.keyboard.press('Enter');
  await expect(companion).toHaveAttribute('data-character', 'moss3d');
  await untilIt(page, () => plays(companion), 50).toBe('arrives');
  await page.clock.runFor(400);
  await keepShot(page, 'companion-life-arrives.png');
  // The entrance lasts some five seconds of the page's clock. Rendered frame by frame, a
  // busy runner paints a quarter of a second in about three: advance sparsely, one rig
  // step a jump, as `nextScene` does, so the wait reads the scene and not the machine.
  await expect
    .poll(
      async () => {
        await advanceSparsely(page);
        return plays(companion);
      },
      { timeout: 30_000 }
    )
    .toBeNull();
  await expect(companion).toHaveAttribute('data-model', 'live');
  await expect(choice).toBeFocused();
});

test('less motion asked for: no scene, no entrance, and a poke is only a poke', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate({ language: 'en' });
  const companion = await openChat(page, mockApi, { liveliness: 'theatrical' });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.reload();
  await alive(page, companion);
  for (let waited = 0; waited < 6000; waited += 500) {
    await page.clock.runFor(500);
    expect(await plays(companion)).toBeNull();
  }
  const { x, y } = await middleOf(companion);
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.up();
  await page.clock.runFor(500);
  expect(await plays(companion)).toBeNull();
  await expect(companion).toHaveAttribute('data-model', 'live');
});
