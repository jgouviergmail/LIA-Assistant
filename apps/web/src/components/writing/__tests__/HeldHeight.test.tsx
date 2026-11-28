import { act } from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { render, screen } from '@/__tests__/test-utils';
import { HeldHeight } from '../HeldHeight';

/** The observers the page created, each resized by hand: jsdom lays nothing out. */
let observers: { target: Element | null; resize: () => void; connected: boolean }[];

beforeEach(() => {
  observers = [];
  vi.stubGlobal(
    'ResizeObserver',
    class {
      private readonly entry = {
        target: null as Element | null,
        resize: () => {},
        connected: true,
      };
      constructor(callback: () => void) {
        this.entry.resize = callback;
        observers.push(this.entry);
      }
      observe(target: Element) {
        this.entry.target = target;
      }
      disconnect() {
        this.entry.connected = false;
      }
    }
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function stand(block: HTMLElement, height: number) {
  Object.defineProperty(block, 'offsetHeight', { value: height, configurable: true });
  act(() =>
    observers.filter(observer => observer.connected).forEach(observer => observer.resize())
  );
}

it('keeps the height it last stood at while its content is replaced, then lets it go', () => {
  const view = render(
    <HeldHeight holding={false}>
      <p>Page</p>
    </HeldHeight>
  );
  const block = screen.getByText('Page').parentElement;
  if (!block) throw new Error('The block must wrap its content');
  expect(block).not.toHaveAttribute('style');

  stand(block, 5700);
  view.rerender(
    <HeldHeight holding>
      <p>Page</p>
    </HeldHeight>
  );
  // The same commit that replaces the content holds the page's length.
  expect(block).toHaveStyle({ minHeight: '5700px' });

  view.rerender(
    <HeldHeight holding={false}>
      <p>Page</p>
    </HeldHeight>
  );
  expect(block.style.minHeight).toBe('');
});

it('never measures its own reserve, nor a block that shows nothing', () => {
  const view = render(
    <HeldHeight holding={false}>
      <p>Page</p>
    </HeldHeight>
  );
  const block = screen.getByText('Page').parentElement;
  if (!block) throw new Error('The block must wrap its content');
  stand(block, 3000);
  // Hidden under the reader: it measures nothing, and what it showed still stands.
  stand(block, 0);

  view.rerender(
    <HeldHeight holding>
      <p>Page</p>
    </HeldHeight>
  );
  // While it holds, no observer is left to read the reserve back as a height.
  expect(observers.filter(observer => observer.connected)).toHaveLength(0);
  expect(block).toHaveStyle({ minHeight: '3000px' });
});

it('holds nothing before it ever stood: a first load has no page to keep', () => {
  render(
    <HeldHeight holding>
      <p>Page</p>
    </HeldHeight>
  );

  expect(screen.getByText('Page').parentElement).not.toHaveAttribute('style');
});

it('hides itself when asked, as the document under a proposal', () => {
  render(
    <HeldHeight holding={false} hidden>
      <p>Page</p>
    </HeldHeight>
  );

  expect(screen.getByText('Page').parentElement).toHaveAttribute('hidden');
});
