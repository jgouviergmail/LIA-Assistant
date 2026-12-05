import { expect, it } from 'vitest';
import { EMPTY_NATIVE_STATE, pageOrientation, stateUnchanged } from '../native-editor';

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

it('tells a reading that changes nothing of the editor state, whatever objects carry it', () => {
  const state = {
    ...EMPTY_NATIVE_STATE,
    hasCursor: true,
    formatting: { bold: true, font_size: 11 },
    paragraph: { alignment: 'left' as const },
  };

  // The same fields read again, in new objects and in another order: nothing to render.
  expect(stateUnchanged(state, { formatting: { font_size: 11, bold: true } })).toBe(true);
  expect(stateUnchanged(state, { hasCursor: true, canUndo: false, link: null })).toBe(true);
  expect(stateUnchanged(state, {})).toBe(true);
  // A field that moved, appeared or went away is a change.
  expect(stateUnchanged(state, { formatting: { bold: false, font_size: 11 } })).toBe(false);
  expect(stateUnchanged(state, { formatting: { bold: true, font_size: 11, italic: true } })).toBe(
    false
  );
  expect(stateUnchanged(state, { paragraph: {} })).toBe(false);
  expect(stateUnchanged(state, { canUndo: true })).toBe(false);
});
