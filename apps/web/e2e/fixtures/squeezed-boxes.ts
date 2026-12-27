import type { Locator } from '@playwright/test';

/**
 * The boxes of a surface that hold more than they show: a word past its badge's edge, a button
 * wider than its card, a label cut by its frame. Nothing scrolls sideways for any of them, so an
 * overflow report sees none — and it is a longer language, German first, that produces them.
 *
 * A box that scrolls on purpose, a drawing and a text meant for a screen reader alone are left
 * out. Of nested boxes only the innermost is named, with its first words.
 *
 * @param surface - The element whose boxes are read; everything in it must be laid out already.
 * @returns One line per box that holds too much; empty when every one fits.
 */
export function squeezedBoxes(surface: Locator): Promise<string[]> {
  return surface.evaluate(root => {
    const holdsTooMuch = (node: Element) => {
      if (node.closest('svg, .sr-only')) return false;
      const style = getComputedStyle(node);
      if (style.display === 'inline' || style.display === 'contents') return false;
      if (style.visibility === 'hidden' || node.clientWidth === 0) return false;
      if (style.overflowX === 'auto' || style.overflowX === 'scroll') return false;
      return node.scrollWidth - node.clientWidth > 1;
    };
    const found = [root, ...root.querySelectorAll('*')].filter(holdsTooMuch);
    return found
      .filter(node => !found.some(other => other !== node && node.contains(other)))
      .map(node => `${node.tagName} « ${(node.textContent ?? '').trim().slice(0, 60)} »`);
  });
}
