/**
 * One door from a capture view to the files a page draws: the original for the full-screen
 * view, the pre-written WebP variants for everything smaller, each address carrying its
 * campaign's revision, and the original's own proportions.
 */

import { describe, expect, it } from 'vitest';

import { APPLICATION_VIEWS, CAPTURE_VARIANTS_DIRECTORY } from '../captures';
import { captureImage } from '../capture-images';

describe('captureImage', () => {
  it('names the original, the variants and the proportions of a view', () => {
    const memory = APPLICATION_VIEWS.find(view => view.key === 'memory');
    if (!memory) throw new Error('the memory view is declared');

    const image = captureImage(memory);

    expect(image.src).toMatch(/^\/screenshots\/proof\/memory\.png\?v=.+/);
    expect(image.stageSrc).toMatch(
      new RegExp(`^${CAPTURE_VARIANTS_DIRECTORY}/memory-1024\\.webp\\?v=`)
    );
    expect(image.thumbSrc).toMatch(
      new RegExp(`^${CAPTURE_VARIANTS_DIRECTORY}/memory-256\\.webp\\?v=`)
    );
    expect(image.srcSet.split(', ').length).toBeGreaterThan(0);
    expect(image.width).toBeGreaterThan(0);
    expect(image.height).toBeGreaterThan(0);
  });
});
