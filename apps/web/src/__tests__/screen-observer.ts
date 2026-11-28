/**
 * A controllable IntersectionObserver for tests of what acts once it is ON
 * SCREEN. jsdom ships none, and the global stub of `setup.ts` stores a callback
 * it never calls: a component that waits to be seen would wait for ever.
 */
import { act } from '@testing-library/react';
import { vi } from 'vitest';

const observers = new Set<ScreenObserver>();

class ScreenObserver implements IntersectionObserver {
  readonly root: Element | Document | null = null;
  readonly rootMargin: string;
  readonly scrollMargin = '';
  readonly thresholds: ReadonlyArray<number>;
  readonly targets = new Set<Element>();

  constructor(
    readonly callback: IntersectionObserverCallback,
    options?: IntersectionObserverInit
  ) {
    this.rootMargin = options?.rootMargin ?? '';
    this.thresholds = options?.threshold === undefined ? [0] : [options.threshold].flat();
    observers.add(this);
  }

  observe(target: Element): void {
    this.targets.add(target);
    observers.add(this);
  }
  unobserve(target: Element): void {
    this.targets.delete(target);
  }
  disconnect(): void {
    this.targets.clear();
    observers.delete(this);
  }
  takeRecords(): IntersectionObserverEntry[] {
    return [];
  }
}

function entry(target: Element, isIntersecting: boolean): IntersectionObserverEntry {
  const box = target.getBoundingClientRect();
  return {
    target,
    isIntersecting,
    intersectionRatio: isIntersecting ? 1 : 0,
    boundingClientRect: box,
    intersectionRect: box,
    rootBounds: null,
    time: 0,
  };
}

export interface ScreenObserverHandle {
  /**
   * Everything watched comes on screen and STAYS there for `heldMs`: the timers
   * a component arms on being seen run that long, and no longer.
   */
  reveal(heldMs?: number): Promise<void>;
  /** Everything watched leaves the screen. */
  conceal(): Promise<void>;
  /** How many elements are being watched right now. */
  watched(): number;
  /** The share of an element every live observer waits for. */
  thresholds(): number[];
}

/**
 * Install the double for the current test; `vi.unstubAllGlobals()` removes it.
 *
 * `reveal(heldMs)` runs the wait on fake `setTimeout` alone, borrowed for the
 * call when the test keeps real timers: a test that must tell « left before the
 * wait ended » from « never armed » owns its fake timers itself, since a timer
 * dropped when the clock is handed back proves nothing.
 */
export function installScreenObserver(): ScreenObserverHandle {
  observers.clear();
  vi.stubGlobal('IntersectionObserver', ScreenObserver);
  const tell = async (isIntersecting: boolean, heldMs: number): Promise<void> => {
    const borrowed = heldMs > 0 && !vi.isFakeTimers();
    if (borrowed) vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    try {
      await act(async () => {
        for (const observer of [...observers]) {
          if (observer.targets.size === 0) continue;
          observer.callback(
            [...observer.targets].map(target => entry(target, isIntersecting)),
            observer
          );
        }
        if (heldMs > 0) vi.advanceTimersByTime(heldMs);
        await Promise.resolve();
      });
    } finally {
      if (borrowed) vi.useRealTimers();
    }
  };
  return {
    reveal: (heldMs = 0) => tell(true, heldMs),
    conceal: () => tell(false, 0),
    watched: () => [...observers].reduce((count, observer) => count + observer.targets.size, 0),
    thresholds: () => [...observers].flatMap(observer => [...observer.thresholds]),
  };
}
