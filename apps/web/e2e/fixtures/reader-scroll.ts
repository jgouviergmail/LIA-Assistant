/** Scrolling the chat the way a reader does. */
import type { Locator, Page } from '@playwright/test';

/**
 * Bring `target` on screen as a reader would.
 *
 * The chat pins its thread to the latest message while it settles, and only a
 * real gesture releases the pin: a programmatic scroll alone is pulled back to
 * the end a frame later (`chat-initial-scroll.spec.ts`). What acts once it is
 * LOOKED AT — a paid map (`usePaidMap`) — needs the target to stay where the
 * reader put it.
 */
export async function lookAt(page: Page, target: Locator): Promise<void> {
  await target.hover();
  await page.mouse.wheel(0, -1);
  await target.scrollIntoViewIfNeeded();
}
