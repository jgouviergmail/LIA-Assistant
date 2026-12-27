/**
 * A 3D companion on the chat, as a journey needs it: a device that chose it, a sky or none, and
 * the clock in the journey's hands, so that what it does happens when the journey says.
 */
import { expect, type Locator, type Page } from '@playwright/test';
import type { MockRoute } from './api-mock';
import { chatRoutes } from './chat';
import { E2E_NOW } from './clock';
import { shootPainted } from './organ-paint';
import type { EyeStyleId } from '../../src/components/eyes/eye-styles';
import type { Liveliness } from '../../src/components/eyes/liveliness';

export const PREFS_KEY = 'lia_eyes_widget_prefs';

/** What the settings page asks of the server, apart from the session. */
export const SETTINGS_ROUTES: MockRoute[] = [
  { url: /\/api\/v1\/connectors(?:\?fresh=true)?$/, json: { connectors: [] } },
  { url: '**/api/v1/scheduled-actions**', json: { actions: [], total: 0 } },
  { url: '**/api/v1/usage/**', json: {} },
];

export interface Weather {
  temperature_c: number;
  condition_code: string;
  wind_speed_kmh: number;
}

export interface Opening {
  readonly style?: EyeStyleId;
  readonly gender?: 'female' | 'male';
  /** It plays nothing by itself unless the journey is about that. */
  readonly liveliness?: Liveliness;
  readonly weather?: Weather | null;
  readonly history?: MockRoute[];
  /** What every draw of the page answers: near 1, nothing wanders. */
  readonly draws?: number;
}

/** Every file of an avatar the page asks for, in the order it asks. */
export function fetchedAvatars(page: Page): string[] {
  const fetched: string[] = [];
  page.on('request', request => {
    const { pathname } = new URL(request.url());
    if (pathname.startsWith('/avatars/')) fetched.push(pathname);
  });
  return fetched;
}

/** The chat with a 3D companion on it, its clock paused until the journey steps it. */
export async function openChat(
  page: Page,
  mockApi: (routes: MockRoute[]) => Promise<void>,
  {
    style = 'bip3d',
    gender = 'male',
    liveliness = 'discreet',
    weather = null,
    history = [],
    draws = 0.995,
  }: Opening = {}
): Promise<Locator> {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.addInitScript(
    ({ key, state, gender, draws }) => {
      document.cookie = `lia_gender=${gender}; path=/; SameSite=Lax`;
      // Once: a reload keeps what the page saved. The phones' own default (`companion.ts`) folds
      // the companion and names no style.
      if (!JSON.parse(localStorage.getItem(key) ?? 'null')?.state?.style)
        localStorage.setItem(key, JSON.stringify({ state, version: 0 }));
      Math.random = () => draws;
    },
    { key: PREFS_KEY, state: { visible: true, style, size: 'xl', liveliness }, gender, draws }
  );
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

/** Steps the journey's clock until `read` answers what is expected. */
export const untilIt = (page: Page, read: () => Promise<unknown>, stepMs = 200) =>
  expect.poll(
    async () => {
      await page.clock.runFor(stepMs);
      return read();
    },
    { timeout: 30_000 }
  );

/** Until the living model has drawn. */
export const alive = (page: Page, companion: Locator) =>
  untilIt(page, () => companion.getAttribute('data-model')).toBe('live');

/** The living picture alone, white where it is painted: what it covers, in em of the frame. */
export async function covered(page: Page, companion: Locator) {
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
