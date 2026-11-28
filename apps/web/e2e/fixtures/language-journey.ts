/**
 * What every Language Quarter journey shares (ADR-396): the check that no call of the quarter's
 * own doors fell to the catch-all, a choice card picked by its visible title, the training
 * workspace of the language, a command receipt, and a look at the screen as a person would see
 * it, in three themes and two sizes, axe-clean in each.
 */
import AxeBuilder from '@axe-core/playwright';
import { expect, type Locator, type Page, type Response } from '@playwright/test';
import type { MockRoute } from './api-mock';
import { theatreWorkspace } from './training';
import type { TrainingAttempt, TrainingReceipt } from '../../src/types/training';

/**
 * Every call of the quarter's own doors the catch-all answered: a journey that leaks one proves
 * nothing. The dashboard shell's background reads are not the quarter's business.
 */
export function unmockedCalls(page: Page): string[] {
  const leaks: string[] = [];
  page.on('response', (response: Response) => {
    const path = new URL(response.url()).pathname;
    if (response.status() === 501 && /^\/api\/v1\/(language|training)\//.test(path))
      leaks.push(response.request().method() + ' ' + path);
  });
  return leaks;
}

/** A person picks a choice card by its visible title: the radio itself is visually hidden. */
export async function pick(radio: Locator): Promise<void> {
  const title = await radio.getAttribute('aria-labelledby');
  if (!title) throw new Error('A choice card names its radio by its title');
  await radio.page().locator(`[id="${title}"]`).click();
  await expect(radio).toBeChecked();
}

/**
 * A training workspace that knows the open session of the language, once there is one: open as
 * the server counts it, while it is practised or paused (a session under review is not).
 */
export function workspaceRoute(current: () => TrainingAttempt | null): MockRoute {
  return {
    url: /\/api\/v1\/training\/language(?:\?.*)?$/,
    handler: route => {
      const attempt = current();
      const state = theatreWorkspace(attempt ?? undefined);
      const open = attempt?.phase === 'practising' || attempt?.phase === 'paused';
      return route.fulfill({
        json: { ...state, active_attempts: attempt && open ? { it: attempt.id } : {} },
      });
    },
  };
}

export function receipt(attempt: TrainingAttempt, command: string): TrainingReceipt {
  return {
    command_id: command,
    resource_id: attempt.id,
    revision: attempt.revision,
    replayed: false,
    execution_id: null,
    checkpoint_id: null,
  };
}

/**
 * Look at the current screen as a person would on each device: light, dark and OLED, at the
 * desktop width it was opened at and on a phone, axe-clean in every theme, with no sideways
 * scroll on the phone. Leaves the page as it found it: light, desktop.
 */
export async function look(
  page: Page,
  info: { outputPath: (name: string) => string },
  name: string
): Promise<void> {
  const desktop = page.viewportSize() ?? { width: 1280, height: 900 };
  for (const [device, size] of [
    ['desktop', desktop],
    ['phone', { width: 390, height: 844 }],
  ] as const) {
    await page.setViewportSize(size);
    if (device === 'phone')
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(
        true
      );
    for (const theme of ['light', 'dark', 'oled'] as const) {
      await setTheme(page, theme);
      const scan = await new AxeBuilder({ page })
        .include('section[aria-label="Language Quarter"]')
        .analyze();
      expect(scan.violations, name + ' ' + device + ' ' + theme).toEqual([]);
      await page.screenshot({
        path: info.outputPath(`${name}-${device}-${theme}.png`),
        fullPage: true,
      });
    }
  }
  await setTheme(page, 'light');
  await page.setViewportSize(desktop);
}

async function setTheme(page: Page, theme: 'light' | 'dark' | 'oled'): Promise<void> {
  await page.evaluate(value => {
    const root = document.documentElement;
    root.classList.toggle('dark', value !== 'light');
    if (value === 'oled') root.setAttribute('data-oled', '');
    else root.removeAttribute('data-oled');
  }, theme);
}
