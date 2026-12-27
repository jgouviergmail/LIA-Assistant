/**
 * A screen of a chosen width, as `useMediaQuery` reads it: every `(min-width: Nrem)` or
 * `(max-width: Nrem)` query the width meets matches, any other query does not, and a resize is
 * announced to the listeners the page subscribed, as a browser does.
 *
 * Installed over the setup's `matchMedia` mock and restored by `restore()`.
 */
import { vi } from 'vitest';

const REM = 16;

function meets(query: string, width: number): boolean {
  const bound = /\((min|max)-width:\s*([\d.]+)rem\)/.exec(query);
  if (bound === null) return false;
  const limit = Number(bound[2]) * REM;
  return bound[1] === 'min' ? width >= limit : width <= limit;
}

function isListener(value: unknown): value is EventListener {
  return typeof value === 'function';
}

export interface ScreenWidth {
  /** Changes the width and tells every subscribed query. */
  resize: (width: number) => void;
  /** Puts the setup's mock back. */
  restore: () => void;
}

/**
 * @param initial - The width, in CSS pixels.
 * @returns The way to resize the screen, and to restore the setup's mock.
 */
export function screenWidth(initial: number): ScreenWidth {
  let width = initial;
  const listeners = new Set<EventListener>();
  const matchMedia = vi.mocked(window.matchMedia);
  const usual = matchMedia.getMockImplementation();
  matchMedia.mockImplementation(query => ({
    get matches() {
      return meets(query, width);
    },
    media: query,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn((...args: unknown[]) => {
      if (isListener(args[1])) listeners.add(args[1]);
    }),
    removeEventListener: vi.fn((...args: unknown[]) => {
      if (isListener(args[1])) listeners.delete(args[1]);
    }),
    dispatchEvent: vi.fn(),
  }));
  return {
    resize(next) {
      width = next;
      for (const listener of [...listeners]) listener(new Event('change'));
    },
    restore() {
      if (usual) matchMedia.mockImplementation(usual);
    },
  };
}
