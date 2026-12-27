/** What a page reveals as it is read: once, and never left hidden in front of the reader. */
import { act, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { FadeInOnScroll } from '../FadeInOnScroll';

let tell: IntersectionObserverCallback | null = null;
const released: Element[] = [];

function crossings(...seen: boolean[]) {
  act(() =>
    tell?.(
      seen.map(isIntersecting => ({ isIntersecting }) as IntersectionObserverEntry),
      new IntersectionObserver(() => {})
    )
  );
}
const block = () => {
  const { parentElement } = screen.getByText('a block');
  if (!parentElement) throw new Error('the block has no frame');
  return parentElement;
};

beforeEach(() => {
  released.length = 0;
  tell = null;
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      constructor(callback: IntersectionObserverCallback) {
        tell ??= callback;
      }
      observe() {}
      unobserve(element: Element) {
        released.push(element);
      }
      disconnect() {}
    }
  );
});
afterEach(() => vi.unstubAllGlobals());

describe('FadeInOnScroll', () => {
  it('waits for the reader, then shows its block for good', () => {
    render(
      <FadeInOnScroll>
        <p>a block</p>
      </FadeInOnScroll>
    );
    crossings(false);
    expect(block()).toHaveClass('opacity-0');
    crossings(true);
    expect(block()).not.toHaveClass('opacity-0');
    expect(released).toEqual([block()]);
  });

  it('shows it to who landed there while the page was busy: two crossings told at once', () => {
    render(
      <FadeInOnScroll>
        <p>a block</p>
      </FadeInOnScroll>
    );
    crossings(false, true);
    expect(block()).not.toHaveClass('opacity-0');
  });
});
