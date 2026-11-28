import { renderHook } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { useWritingViewport } from '../useWritingViewport';

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.body.replaceChildren();
});

/** The page as an engine reports it: where the header and a fixed origin are, and what is visible. */
function page(frames: { headerBottom: number; fixedOriginTop: number }, visible?: object) {
  const header = document.createElement('header');
  header.className = 'lia-dashboard-header';
  const root = document.createElement('div');
  document.body.append(header, root);
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
    const bottom = this === header ? frames.headerBottom : 0;
    const top = this.hasAttribute('data-viewport-probe') ? frames.fixedOriginTop : bottom - 64;
    const rect: DOMRect = {
      x: 0,
      y: top,
      top,
      bottom: this === header ? bottom : top,
      left: 0,
      right: 0,
      width: 0,
      height: this === header ? 64 : 0,
      toJSON: () => ({}),
    };
    return rect;
  });
  const listeners = new Map<string, () => void>();
  vi.stubGlobal(
    'visualViewport',
    visible && {
      ...visible,
      addEventListener: (type: string, listener: () => void) => listeners.set(type, listener),
      removeEventListener: (type: string) => listeners.delete(type),
    }
  );
  vi.stubGlobal('innerHeight', 800);
  const view = renderHook(() => useWritingViewport({ current: root }));
  const read = (name: string) => root.style.getPropertyValue(name);
  return { ...view, read, listeners };
}

it('places the chrome under the header and above the keyboard of an ordinary page', () => {
  const { read } = page({ headerBottom: 64, fixedOriginTop: 0 }, { offsetTop: 0, height: 500 });
  expect(read('--writing-header-bottom')).toBe('64px');
  expect(read('--writing-visible-bottom')).toBe('500px');
  expect(read('--writing-keyboard-inset')).toBe('300px');
});

it('stays inside what is visible while a keyboard pans the page under WebKit', () => {
  // The page is panned by 260 px: client rectangles are reported from the visible top, so the
  // header ends at 64 − 260 and a fixed origin reads −260, while fixed positions did not move.
  const { read, listeners, unmount } = page(
    { headerBottom: 64 - 260, fixedOriginTop: -260 },
    { offsetTop: 260, height: 420 }
  );
  // The header left the screen: a fixed panel starts at the visible top, never above it.
  expect(read('--writing-header-bottom')).toBe('260px');
  expect(read('--writing-visible-bottom')).toBe('680px');
  expect(read('--writing-keyboard-inset')).toBe('120px');
  expect([...listeners.keys()].sort()).toEqual(['resize', 'scroll']);
  unmount();
  expect(listeners.size).toBe(0);
  expect(document.querySelector('[data-viewport-probe]')).toBeNull();
});

it('reads the same header place whichever frame the engine reports rectangles in', () => {
  // Panned by 30 px only: the header is still on screen, cut by the pan.
  const webkit = page(
    { headerBottom: 64 - 30, fixedOriginTop: -30 },
    { offsetTop: 30, height: 600 }
  );
  expect(webkit.read('--writing-header-bottom')).toBe('64px');
  webkit.unmount();
  document.body.replaceChildren();
  vi.restoreAllMocks();
  const others = page({ headerBottom: 64, fixedOriginTop: 0 }, { offsetTop: 30, height: 600 });
  expect(others.read('--writing-header-bottom')).toBe('64px');
});

it('falls back to the window when the browser has no visual viewport', () => {
  const { read } = page({ headerBottom: 48, fixedOriginTop: 0 });
  expect(read('--writing-header-bottom')).toBe('48px');
  expect(read('--writing-visible-bottom')).toBe('800px');
  expect(read('--writing-keyboard-inset')).toBe('0px');
});
