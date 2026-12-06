import type { Locator, Page } from '@playwright/test';

/**
 * A finger sliding across an element, as a phone's screen reports it: real touch points through
 * Chromium's input domain, so the page receives the pointer events of a touch (an active pointer
 * the row may capture, `touch-action` honoured), not synthetic copies of them.
 *
 * The context needs a touch screen (`test.use({ hasTouch: true })`).
 *
 * @param page - The page the element is on.
 * @param target - Where the finger lands: its middle.
 * @param dx - How far it travels sideways (negative: to the left).
 */
export async function slideFinger(page: Page, target: Locator, dx: number): Promise<void> {
  const box = await target.boundingBox();
  if (box === null) throw new Error('the element to slide is not drawn');
  const y = box.y + box.height / 2;
  const x = box.x + box.width / 2;
  const cdp = await page.context().newCDPSession(page);
  try {
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] });
    for (const step of [0.1, 0.25, 0.5, 0.75, 1]) {
      await cdp.send('Input.dispatchTouchEvent', {
        type: 'touchMove',
        touchPoints: [{ x: x + dx * step, y }],
      });
    }
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  } finally {
    await cdp.detach();
  }
}
