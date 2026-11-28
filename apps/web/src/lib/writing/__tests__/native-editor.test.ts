import { expect, it } from 'vitest';
import { pageOrientation } from '../native-editor';

function page(widthPx: number, heightPx: number) {
  return { base: { widthPx, heightPx } };
}

it('reads the orientation the laid-out pages share from their own sizes', () => {
  expect(pageOrientation([page(794, 1123), page(794, 1123)])).toBe('portrait');
  expect(pageOrientation([page(1123, 794)])).toBe('landscape');
});

it('claims no orientation before a page is laid out, nor when pages stand both ways', () => {
  expect(pageOrientation([])).toBeNull();
  // A section turned on its own: neither icon may say « this is how the document stands ».
  expect(pageOrientation([page(794, 1123), page(1123, 794)])).toBeNull();
});
