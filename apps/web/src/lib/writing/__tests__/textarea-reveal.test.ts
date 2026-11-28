import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { revealTextareaOffset } from '../textarea-reveal';

/** The line the measuring twin reports for its mark: jsdom lays nothing out. */
const LINE = { top: 900, height: 20 };
let scrolled: ScrollToOptions[];
let field: HTMLTextAreaElement;

beforeEach(() => {
  scrolled = [];
  vi.spyOn(HTMLElement.prototype, 'offsetTop', 'get').mockImplementation(function (
    this: HTMLElement
  ) {
    return this.tagName === 'SPAN' ? LINE.top : 0;
  });
  vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockImplementation(function (
    this: HTMLElement
  ) {
    return this.tagName === 'SPAN' ? LINE.height : 0;
  });
  vi.spyOn(window, 'scrollBy').mockImplementation((options?: ScrollToOptions | number) => {
    if (typeof options === 'object') scrolled.push(options);
  });
  field = document.createElement('textarea');
  field.value = 'First line\n'.repeat(60);
  Object.defineProperty(field, 'clientHeight', { value: 400, configurable: true });
  document.body.append(field);
});

afterEach(() => {
  vi.restoreAllMocks();
  document.body.replaceChildren();
});

it('puts the cursor before the character and turns the field to the middle of its line', () => {
  revealTextareaOffset(field, 120, false);

  expect([field.selectionStart, field.selectionEnd]).toEqual([120, 120]);
  // The line stands in the middle of the field: 900 - (400 - 20) / 2.
  expect(field.scrollTop).toBe(710);
  // The measuring twin never stays in the page.
  expect(document.body.children).toHaveLength(1);
});

it('takes the focus only when asked', () => {
  revealTextareaOffset(field, 12, false);
  expect(field).not.toHaveFocus();

  revealTextareaOffset(field, 12, true);
  expect(field).toHaveFocus();
});

it('brings the line to the middle of the window when it would stay outside the screen', () => {
  // The field stands 2000 px down the page: its line is far below the window.
  vi.spyOn(field, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 2000, 600, 400));

  revealTextareaOffset(field, 120, false);

  const lineTop = 2000 + 900 - 710;
  expect(scrolled).toEqual([{ top: lineTop - window.innerHeight / 2, behavior: 'instant' }]);
});

it('leaves the window where it is when the line already stands clear in it', () => {
  // 300 + 900 - 710 = 490: between the bars and the bottom of a 768 px window.
  vi.spyOn(field, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 300, 600, 400));

  revealTextareaOffset(field, 120, false);

  expect(scrolled).toEqual([]);
});

it('never places the cursor outside the text', () => {
  revealTextareaOffset(field, 10_000, false);

  expect(field.selectionStart).toBe(field.value.length);
});
