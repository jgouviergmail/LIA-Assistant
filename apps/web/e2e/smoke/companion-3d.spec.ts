/**
 * The 3D companion in a real browser, on its real graphics: chosen once for both genders,
 * alive on the chat, dressed by the weather inside a canvas that holds it, one portrait a
 * message for one graphics context, and a still picture wherever the card does not answer.
 */
import type { Locator, Page } from '@playwright/test';
import { test, expect, chatRoutes, waitForHydration, type MockRoute } from '../fixtures';
import { E2E_NOW, e2eIso } from '../fixtures/clock';
import { keepShot } from '../fixtures/evidence';
import { shootPainted } from '../fixtures/organ-paint';
import en from '../../locales/en/translation.json';
import { BODY_FRAMING } from '../../src/components/eyes/model/framing';
import type { ConversationMessage } from '../../src/types/conversation-message';

const PREFS_KEY = 'lia_eyes_widget_prefs';
const SETTINGS_ROUTES: MockRoute[] = [
  { url: /\/api\/v1\/connectors(?:\?fresh=true)?$/, json: { connectors: [] } },
  { url: '**/api/v1/scheduled-actions**', json: { actions: [], total: 0 } },
  { url: '**/api/v1/usage/**', json: {} },
];

interface Weather {
  temperature_c: number;
  condition_code: string;
  wind_speed_kmh: number;
}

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

/** The chat with the 3D companion on it, its clock in the journey's hands. */
async function openChat(
  page: Page,
  mockApi: (routes: MockRoute[]) => Promise<void>,
  weather: Weather | null,
  history: MockRoute[] = []
): Promise<Locator> {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.addInitScript(key => {
    localStorage.setItem(
      key,
      JSON.stringify({ state: { visible: true, style: 'bip3d', size: 'xl' }, version: 0 })
    );
    // Its own wandering looks stay out of a journey about its weather.
    Math.random = () => 0.995;
  }, PREFS_KEY);
  await page.clock.install({ time: E2E_NOW });
  await page.clock.pauseAt(new Date(E2E_NOW + 1000));
  await mockApi([
    ...chatRoutes([]),
    ...history,
    {
      url: '**/api/v1/briefing/companion-context',
      json: {
        timezone: 'UTC',
        weather: weather && {
          ...weather,
          observed_at: new Date(E2E_NOW - 1000).toISOString(),
          expires_at: new Date(E2E_NOW + 600_000).toISOString(),
        },
      },
    },
  ]);
  await page.goto('/en/dashboard/chat');
  const companion = page.locator('.lia-eyes-widget .lia-model');
  await expect(companion).toBeVisible();
  return companion;
}

/** Step the journey's clock until the living model has drawn. */
const alive = (page: Page, companion: Locator) =>
  expect
    .poll(
      async () => {
        await page.clock.runFor(200);
        return companion.getAttribute('data-model');
      },
      { timeout: 30_000 }
    )
    .toBe('live');

/**
 * The accessories are a file of their own, fetched when a sky first asks for them: the canvas
 * grows on the frame that draws them. Their springs then play to the end (a rain is greeted
 * before its umbrella opens).
 */
async function dressed(page: Page, companion: Locator) {
  const { left, right, top, bottom } = BODY_FRAMING;
  const canvas = companion.locator('[data-model-canvas="live"]');
  await expect
    .poll(
      async () => {
        await page.clock.runFor(1000);
        return canvas.evaluate(node => {
          const em = parseFloat(getComputedStyle(node).fontSize);
          const { width, height } = node.getBoundingClientRect();
          return (width / em) * (height / em);
        });
      },
      { timeout: 30_000 }
    )
    .toBeGreaterThan((right - left) * (bottom - top) * 1.05);
  await page.clock.runFor(9000);
}

/** The living picture alone, white where it is painted: what it covers, in em of the frame. */
async function covered(page: Page, companion: Locator) {
  const canvas = companion.locator('[data-model-canvas="live"]');
  const clip = await canvas.evaluate(node => {
    const { x, y, width, height } = node.getBoundingClientRect();
    return { x, y, width, height };
  });
  const frame = await companion.evaluate(node => {
    const { x, y, width } = node.getBoundingClientRect();
    return { x, y, width };
  });
  const shot = await shootPainted(
    page,
    'html,body{background:#000!important}*,*::before,*::after{visibility:hidden!important}' +
      '.lia-eyes-widget .lia-model-live{visibility:visible!important;filter:brightness(0) invert(1)!important}',
    clip
  );
  const box = await page.evaluate(async encoded => {
    const bytes = Uint8Array.from(atob(encoded), character => character.charCodeAt(0));
    const bitmap = await createImageBitmap(new Blob([bytes], { type: 'image/png' }));
    const copy = document.createElement('canvas');
    copy.width = bitmap.width;
    copy.height = bitmap.height;
    const context = copy.getContext('2d');
    if (!context) throw new Error('No 2D context to read the picture with');
    context.drawImage(bitmap, 0, 0);
    const { data, width, height } = context.getImageData(0, 0, bitmap.width, bitmap.height);
    let [left, right, top, bottom, count] = [width, -1, height, -1, 0];
    for (let y = 0; y < height; y++)
      for (let x = 0; x < width; x++) {
        if (data[(y * width + x) * 4] < 128) continue;
        left = Math.min(left, x);
        right = Math.max(right, x);
        top = Math.min(top, y);
        bottom = Math.max(bottom, y);
        count += 1;
      }
    return { left, right, top, bottom, width, height, share: count / (width * height) };
  }, shot);
  const em = frame.width / 2.6;
  return {
    ...box,
    /** How far the painted picture rises above the centre of the frame, in em. */
    above: (frame.y + frame.width / 2 - (clip.y + (box.top * clip.height) / box.height)) / em,
  };
}

test('one model for both genders: a single preview, chosen from the keyboard, kept on the device', async ({
  page,
  authenticate,
  mockApi,
}, testInfo) => {
  await page.setViewportSize({ width: 375, height: 900 });
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await authenticate({ language: 'en' });
  await mockApi(SETTINGS_ROUTES);
  await page.goto('/en/dashboard/settings?section=eyes-style');
  const section = page.locator('#settings-section-eyes-style');
  await waitForHydration(page, '#settings-section-eyes-style');
  const card = section.getByRole('button', { name: en.eyes.styles.bip3d.name, exact: true });
  await expect(card).toHaveAccessibleDescription(en.eyes.styles.bip3d.description);
  await expect(card.locator('.lia-model')).toHaveCount(1);
  await expect(card).not.toContainText(en.eyes.variants.female);
  await expect(card).not.toContainText(en.eyes.variants.male);
  // Asleep, it is a portrait painted once; the focus wakes the living model over it.
  const preview = card.locator('.lia-model');
  await card.scrollIntoViewIfNeeded();
  await expect(preview).toHaveAttribute('data-model', 'portrait');
  await card.focus();
  await expect(preview).toHaveAttribute('data-model', 'live');
  await card.screenshot({ path: testInfo.outputPath('card-bip3d.png') });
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
    const fetched: string[] = [];
    page.on('request', request => {
      const { pathname } = new URL(request.url());
      if (pathname.startsWith('/avatars/')) fetched.push(pathname);
    });
    const companion = await openChat(
      page,
      mockApi,
      weather && {
        temperature_c: weather[0],
        condition_code: weather[1],
        wind_speed_kmh: weather[2],
      }
    );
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
    // None of the drawn companions' pictures were fetched for it, nor its own accessories
    // while no sky asks for them.
    expect(fetched.filter(path => !path.startsWith('/avatars/bip3d/'))).toEqual([]);
    expect(fetched.some(path => path.endsWith('/props.bin'))).toBe(weather !== null);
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
  const companion = await openChat(page, mockApi, null, conversation(12));
  await alive(page, companion);
  const portraits = page.locator('.lia-message-portrait .lia-model');
  await expect(portraits).toHaveCount(6);
  await expect
    .poll(async () => {
      await page.clock.runFor(200);
      return portraits.evaluateAll(
        nodes => nodes.filter(n => n.dataset.model === 'picture').length
      );
    })
    .toBe(0);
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
  const companion = await openChat(page, mockApi, null);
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
    temperature_c: 18,
    condition_code: 'Rain',
    wind_speed_kmh: 5,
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
