/**
 * Evidence captures of a journey, kept only when a run asks for them.
 *
 * A journey's verdict never rests on a picture: with `E2E_SHOT_DIR` unset — every ordinary
 * run, CI included — nothing is captured and no file is written outside the run's own
 * results. A proof run names a folder there and reads the screens afterwards.
 */
import type { Locator, Page } from '@playwright/test';

/**
 * Keeps a capture of a page, or of one element, in the folder `E2E_SHOT_DIR` names.
 *
 * @param target - The page, or the element to frame.
 * @param name - The file's name, extension included.
 * @param options - `fullPage` captures a page beyond its window; it has no meaning for an
 *   element, which is always framed whole.
 */
export async function keepShot(
  target: Page | Locator,
  name: string,
  options: { fullPage?: boolean } = {}
): Promise<void> {
  const dir = process.env.E2E_SHOT_DIR;
  if (!dir) return;
  const path = `${dir}/${name}`;
  if ('goto' in target) await target.screenshot({ path, fullPage: options.fullPage ?? false });
  else await target.screenshot({ path });
}
