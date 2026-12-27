/**
 * useElementWidth — the rendered width of an element, known before the first paint.
 *
 * An observer answers a frame after the element is drawn. A caller that draws
 * differently under a width (the guided tour's narrow frame) showed one frame of
 * its default there: the width is read as the element arrives, and the observer
 * keeps it current afterwards.
 */
import { act, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { useElementWidth } from '../useElementWidth';

/** The widths the hook gave, render after render. */
const said: (number | null)[] = [];

function Measured({ padded = false }: { padded?: boolean }) {
  const [attach, width] = useElementWidth<HTMLDivElement>();
  said.push(width);
  return (
    <div ref={attach} data-testid="box" style={padded ? { padding: '0 12px' } : undefined}>
      {width === null ? 'unknown' : `${width} px`}
    </div>
  );
}

/** A browser that has laid the element out: jsdom lays nothing out, every width is 0 there. */
function laidOut(width: number) {
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(width);
}

type Answer = (entries: { contentRect: { width: number } }[]) => void;

/** An observer the test answers itself, as a browser does when the element resizes. */
function observed(): { answer: (width: number) => void; observers: number } {
  const state = { answer: (_width: number) => {}, observers: 0 };
  class Observer {
    constructor(callback: Answer) {
      state.observers += 1;
      state.answer = width => callback([{ contentRect: { width } }]);
    }
    observe() {}
    unobserve() {}
    disconnect() {
      state.observers -= 1;
    }
  }
  vi.stubGlobal('ResizeObserver', Observer);
  return state;
}

afterEach(() => {
  said.length = 0;
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('useElementWidth', () => {
  it('says the width as the element arrives, before any observer answers', () => {
    laidOut(390);

    render(<Measured />);

    expect(screen.getByTestId('box')).toHaveTextContent('390 px');
  });

  it('says the content’s width, as an observer does: the padding is not the drawing’s', () => {
    laidOut(390);

    render(<Measured padded />);

    expect(screen.getByTestId('box')).toHaveTextContent('366 px');
  });

  it('says nothing where nothing is laid out: the caller keeps its own default', () => {
    render(<Measured />);

    expect(screen.getByTestId('box')).toHaveTextContent('unknown');
    expect(said.every(width => width === null)).toBe(true);
  });

  it('follows the element as it resizes, and stops when it leaves', () => {
    laidOut(1152);
    const browser = observed();
    const { unmount } = render(<Measured />);
    expect(screen.getByTestId('box')).toHaveTextContent('1152 px');

    act(() => browser.answer(389.6));

    expect(screen.getByTestId('box')).toHaveTextContent('390 px');
    unmount();
    expect(browser.observers).toBe(0);
  });
});
