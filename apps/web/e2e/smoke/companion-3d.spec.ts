/**
 * The 3D companion in a real browser, on its real graphics: chosen from the keyboard, alive on
 * the chat, dressed by the weather inside a canvas that holds it, one portrait a
 * message for one graphics context, and a still picture wherever the card does not answer.
 */
import { test, expect, waitForHydration, type MockRoute } from '../fixtures';
import { e2eIso } from '../fixtures/clock';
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
import type { Locator, Page } from '@playwright/test';
import en from '../../locales/en/translation.json';
import { modelAssets } from '../../src/components/eyes/model/catalogue';
import { BODY_FRAMING } from '../../src/components/eyes/model/framing';
import type { ConversationMessage } from '../../src/types/conversation-message';

/** A saved conversation of `count` messages, a question then an answer. */
function conversation(count: number): MockRoute[] {
  const id = '00000000-0000-4000-8000-0000000000ff';
  const messages = Array.from({ length: count }, (_, i): ConversationMessage => {
    const asked = i % 2 === 0;
    return {
      id: `model-portrait-${i}`,
      role: asked ? 'user' : 'assistant',
      content: asked ? `Question ${i}` : `<p>Answer ${i}</p>`,
      created_at: e2eIso((i - count) * 60_000),
      message_metadata: null,
      tokens_in: null,
      tokens_out: null,
      tokens_cache: null,
      cost_eur: null,
      google_api_requests: null,
      stt_provider: null,
      stt_audio_duration_seconds: null,
      stt_cost_eur: null,
      tts_provider: null,
      tts_model: null,
      tts_characters: null,
      tts_cost_eur: null,
    };
  });
  return [
    {
      url: '**/api/v1/conversations/me',
      json: {
        id,
        user_id: '00000000-0000-4000-8000-000000000001',
        title: 'A conversation with portraits',
        message_count: count,
        total_tokens: 0,
        created_at: e2eIso(-count * 60_000),
        updated_at: e2eIso(),
      },
    },
    {
      url: '**/api/v1/conversations/me/messages*',
      json: {
        messages: messages.slice().reverse(),
        conversation_id: id,
        total_count: count,
        has_more: false,
        next_cursor: null,
      },
    },
  ];
}

/**
 * What surrounds it is in files of its own, fetched when a sky first asks for them: the canvas
 * grows on the frame that draws them. Their springs then play to the end (a rain is greeted
 * before its umbrella opens).
 */
async function dressed(page: Page, companion: Locator) {
  const { left, right, top, bottom } = BODY_FRAMING;
  const canvas = companion.locator('[data-model-canvas="live"]');
  await untilIt(
    page,
    () =>
      canvas.evaluate(node => {
        const em = parseFloat(getComputedStyle(node).fontSize);
        const { width, height } = node.getBoundingClientRect();
        return (width / em) * (height / em);
      }),
    1000
  ).toBeGreaterThan((right - left) * (bottom - top) * 1.05);
  await page.clock.runFor(9000);
}

test('both versions on one card, chosen from the keyboard and kept on the device', async ({
  page,
  authenticate,
  mockApi,
}, testInfo) => {
  await page.setViewportSize({ width: 375, height: 900 });
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await authenticate({ language: 'en' });
  // Bip 3D is the default (ADR-425 amendment 2026-12-19): this device saved the drawn Bip,
  // so choosing the 3D one is a change it must keep. A choice already made is never undone.
  await page.addInitScript(key => {
    const saved = JSON.parse(localStorage.getItem(key) ?? 'null') ?? {
      state: { visible: false },
      version: 0,
    };
    if (saved.state?.style) return;
    saved.state = { ...saved.state, style: 'bip' };
    localStorage.setItem(key, JSON.stringify(saved));
  }, PREFS_KEY);
  await mockApi(SETTINGS_ROUTES);
  await page.goto('/en/dashboard/settings?section=eyes-style');
  const section = page.locator('#settings-section-eyes-style');
  await waitForHydration(page, '#settings-section-eyes-style');
  const card = section.getByRole('button', { name: en.eyes.styles.bip3d.name, exact: true });
  await expect(card).toHaveAccessibleDescription(en.eyes.styles.bip3d.description);
  await expect(card).toContainText(en.eyes.variants.female);
  await expect(card).toContainText(en.eyes.variants.male);
  // Asleep, each is its own still picture and nothing else; the focus wakes both models.
  await card.scrollIntoViewIfNeeded();
  for (const variant of ['female', 'male'] as const) {
    const preview = card.locator(`.lia-model[data-avatar-variant="${variant}"]`);
    await expect(preview).toHaveAttribute('data-model', 'picture');
    await expect(preview.locator('.lia-model-picture')).toHaveCSS(
      'background-image',
      new RegExp(modelAssets('bip3d', variant).still)
    );
  }
  await expect(card.locator('canvas')).toHaveCount(0);
  // A screen has no gender: it is shown once, and says nothing of one.
  const screen = section.getByRole('button', { name: en.eyes.styles.cozmo3d.name, exact: true });
  await expect(screen.locator('.lia-model')).toHaveCount(1);
  await expect(screen).not.toContainText(en.eyes.variants.female);
  await card.focus();
  await expect(card.locator('.lia-model[data-model="live"]')).toHaveCount(2);
  await card.screenshot({ path: testInfo.outputPath('card-bip3d.png') });
  await expect(card).not.toHaveAttribute('aria-current', 'true');
  await page.keyboard.press('Space');
  await expect(card).toHaveAttribute('aria-current', 'true');
  expect(
    await page.evaluate(key => JSON.parse(localStorage.getItem(key)!).state.style, PREFS_KEY)
  ).toBe('bip3d');
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth
  );
  expect(overflow).toBeLessThanOrEqual(1);
});

for (const gender of ['female', 'male'] as const) {
  test(`the chat wears the ${gender} body of the companion, and reads no other`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate();
    const fetched = fetchedAvatars(page);
    const companion = await openChat(page, mockApi, { gender });
    await expect(companion).toHaveAttribute('data-avatar-variant', gender);
    await alive(page, companion);
    await page.clock.runFor(1000);
    await keepShot(companion, `companion-3d-${gender}.png`);
    const { body, still } = modelAssets('bip3d', gender);
    expect(fetched.slice().sort()).toEqual([body, still].sort());
  });
}

const SKIES = [
  { name: 'nothing', weather: null, says: '', above: [0.9, 1.1] },
  // A rainy day opens the umbrella under its cloud; on a clear one the sun is the highest.
  { name: 'rain', weather: [18, 'Rain', 5], says: 'rain', above: [2.2, 2.75] },
  { name: 'storm', weather: [18, 'Thunderstorm', 5], says: 'storm', above: [2.0, 2.55] },
  { name: 'snow', weather: [-1, 'Snow', 5], says: 'cold freezing snow', above: [2.0, 2.55] },
  { name: 'frost', weather: [-4, 'Clear', 5], says: 'cold freezing sun', above: [1.4, 2] },
  { name: 'heat', weather: [34, 'Clear', 5], says: 'hot heat sun', above: [1.4, 2] },
  // A gust passes beside it: the room is taken on the sides.
  { name: 'wind', weather: [15, 'Clear', 60], says: 'wind sun', above: [1.4, 2] },
] as const;

for (const { name, weather, says, above } of SKIES) {
  test(`${name}: the living model is dressed for it, and its canvas holds it whole`, async ({
    page,
    authenticate,
    mockApi,
  }) => {
    await authenticate();
    const fetched = fetchedAvatars(page);
    const companion = await openChat(page, mockApi, {
      weather: weather && {
        temperature_c: weather[0],
        condition_code: weather[1],
        wind_speed_kmh: weather[2],
      },
    });
    await alive(page, companion);
    if (weather) await dressed(page, companion);
    else await page.clock.runFor(9000);
    const announced = await companion.getAttribute('data-weather-props');
    expect((announced ?? '').split(' ').sort().join(' ')).toBe(says.split(' ').sort().join(' '));
    const picture = await covered(page, companion);
    await keepShot(page, `companion-3d-${name}.png`);
    expect(picture.share).toBeGreaterThan(0.1);
    expect(picture.above).toBeGreaterThan(above[0]);
    expect(picture.above).toBeLessThan(above[1]);
    // Nothing is cut: the picture never reaches the edge of its canvas.
    expect(Math.min(picture.left, picture.top)).toBeGreaterThan(0);
    expect(picture.right).toBeLessThan(picture.width - 1);
    expect(picture.bottom).toBeLessThan(picture.height - 1);
    // Nothing of a drawn companion was fetched for it, and of its own files those this sky
    // asks for, once each: what is cut to its body is for the cold, the rest for any weather.
    const files = modelAssets('bip3d', 'male');
    const wanted = [files.still, files.body];
    if (weather) wanted.push(files.weather);
    if (says.includes('cold')) wanted.push(files.garments);
    expect(fetched.slice().sort()).toEqual(wanted.sort());
  });
}

test('a conversation shows a portrait a message for one more graphics context', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  await page.addInitScript(() => {
    const real = HTMLCanvasElement.prototype.getContext;
    const opened = { count: 0 };
    Object.assign(window, { opened });
    HTMLCanvasElement.prototype.getContext = new Proxy(real, {
      apply(target, canvas: HTMLCanvasElement, args: [string]) {
        if (args[0].startsWith('webgl') && !canvas.dataset.counted) {
          canvas.dataset.counted = 'yes';
          opened.count += 1;
        }
        return Reflect.apply(target, canvas, args);
      },
    });
  });
  const companion = await openChat(page, mockApi, { history: conversation(12) });
  await alive(page, companion);
  const portraits = page.locator('.lia-message-portrait .lia-model');
  await expect(portraits).toHaveCount(6);
  await untilIt(page, () =>
    portraits.evaluateAll(nodes => nodes.filter(n => n.dataset.model === 'picture').length)
  ).toBe(0);
  // The floating companion, the last answer's living portrait, and one studio for the rest.
  expect(await page.evaluate(() => Reflect.get(window, 'opened').count)).toBeLessThanOrEqual(3);
});

test('without a graphics card the still picture of the model stays, whole', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  await page.addInitScript(() => {
    const real = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = new Proxy(real, {
      apply: (target, canvas, args: [string]) =>
        args[0].startsWith('webgl') ? null : Reflect.apply(target, canvas, args),
    });
  });
  const companion = await openChat(page, mockApi);
  await page.clock.runFor(2000);
  await expect(companion).toHaveAttribute('data-model', 'picture');
  const picture = companion.locator('.lia-model-picture');
  await expect(picture).toBeVisible();
  const natural = await picture.evaluate(async node => {
    const image = new Image();
    image.src = getComputedStyle(node).backgroundImage.match(/url\(["']?(.*?)["']?\)/)![1];
    await image.decode();
    return [image.naturalWidth, image.naturalHeight];
  });
  expect(natural[0]).toBe(natural[1]);
  expect(natural[0]).toBeGreaterThan(400);
});

test('less motion asked for: the umbrella stands open, and nothing is drawn again', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  await page.addInitScript(() => {
    const drawn = { pictures: 0 };
    Object.assign(window, { drawn });
    const real = WebGLRenderingContext.prototype.clear;
    WebGLRenderingContext.prototype.clear = function (mask) {
      drawn.pictures += 1;
      real.call(this, mask);
    };
  });
  const companion = await openChat(page, mockApi, {
    liveliness: 'theatrical',
    weather: { temperature_c: 18, condition_code: 'Rain', wind_speed_kmh: 5 },
  });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.reload();
  await alive(page, companion);
  await dressed(page, companion);
  const pictures = () => page.evaluate(() => Reflect.get(window, 'drawn').pictures as number);
  const before = await pictures();
  await page.clock.runFor(4000);
  expect((await pictures()) - before).toBeLessThanOrEqual(1);
  expect((await covered(page, companion)).above).toBeGreaterThan(2.2);
});
