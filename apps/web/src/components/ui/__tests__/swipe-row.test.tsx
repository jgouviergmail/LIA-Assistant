/**
 * SwipeRow: a finger slides a row aside to run its delete, either way (owner request 2026-12-05).
 *
 * What must hold: past a third of the row the act runs, short of it the row comes back and runs
 * nothing; only a finger slides (a mouse keeps its clicks), a travel down first is the page's
 * scroll; the click a slide ends on opens nothing; the row stays out while its act is on its way
 * and comes back when the act settled with the row still there; no act, no slide. The row clips
 * only while something slides: at rest a focus ring drawn past its edge is the keyboard's.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';

import { ROW_WIDTH, SLIDE_START, fingerAt, slideFinger, tapFinger } from '@/__tests__/finger-slide';

import { EyeOff } from '@/lib/icons';

import { SwipeRow, armDistance } from '../swipe-row';

function mount(onSwipe: (() => unknown) | null, onPress = vi.fn()) {
  render(
    <ul>
      <SwipeRow onSwipe={onSwipe} surfaceClassName="bg-card" data-testid="row">
        <button type="button" onClick={onPress}>
          Open
        </button>
      </SwipeRow>
    </ul>
  );
  const surface = screen.getByTestId('row').querySelector<HTMLElement>('[data-swipe-surface]');
  if (!surface) throw new Error('the row has no sliding surface');
  return { surface, onPress };
}

/** An act that settles when the test says so. */
function pending() {
  let settle: () => void = () => undefined;
  const onSwipe = vi.fn(() => new Promise<void>(resolve => (settle = resolve)));
  return { onSwipe, settle: () => settle() };
}

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(
    DOMRect.fromRect({ width: ROW_WIDTH, height: 72 })
  );
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('what the slide reveals', () => {
  it('is a delete by default: the destructive ground', async () => {
    const { onSwipe } = pending();
    const { surface } = mount(onSwipe);

    slideFinger(surface, SLIDE_START.x - 120);

    await act(async () => undefined);
    const mark = document.querySelector('[data-swipe-act]');
    expect(mark).toHaveAttribute('data-swipe-act', 'delete');
    expect(mark?.className).toMatch(/bg-destructive/);
  });

  it('is any other act on a neutral ground, with the mark it is given (the feed, 2026-12-14)', async () => {
    const { onSwipe } = pending();
    render(
      <ul>
        <SwipeRow
          onSwipe={onSwipe}
          surfaceClassName="bg-card"
          look="neutral"
          markIcon={EyeOff}
          data-testid="row"
        >
          <span>Card</span>
        </SwipeRow>
      </ul>
    );
    const surface = screen.getByTestId('row').querySelector<HTMLElement>('[data-swipe-surface]');
    if (!surface) throw new Error('the row has no sliding surface');

    slideFinger(surface, SLIDE_START.x + 120);

    await act(async () => undefined);
    expect(onSwipe).toHaveBeenCalledTimes(1);
    const mark = document.querySelector('[data-swipe-act]');
    expect(mark).toHaveAttribute('data-swipe-act', 'neutral');
    expect(mark?.className).not.toMatch(/destructive/);
    expect(mark?.querySelector('svg')?.getAttribute('class')).toMatch(/eye-off/);
  });
});

describe('a slide of a row', () => {
  it('arms its act at a third of the row, never past a bound', () => {
    expect(armDistance(ROW_WIDTH)).toBe(100);
    expect(armDistance(900)).toBe(128);
    // A width that cannot be read arms where a wide row would.
    expect(armDistance(0)).toBe(128);
  });

  it.each([
    ['left', SLIDE_START.x - 120],
    ['right', SLIDE_START.x + 120],
  ])('runs its act when the finger goes %s past a third of the row', async (_way, x) => {
    const { onSwipe, settle } = pending();
    const { surface } = mount(onSwipe);

    slideFinger(surface, x);

    await act(async () => undefined);
    expect(onSwipe).toHaveBeenCalledTimes(1);
    // Out the way it went, its act's colour showing, while the act is on its way.
    expect(surface.style.transform).toMatch(x < SLIDE_START.x ? /translateX\(-/ : /translateX\(\d/);
    expect(document.querySelector('[data-swipe-act]')).not.toBeNull();
    // Still on the page once the act settled (refused, or declined): the row comes back, the
    // act's colour under it on its way home, on the side it was shown.
    await act(async () => settle());
    expect(surface.style.transform).toBe('');
    const mark = document.querySelector('[data-swipe-act]');
    expect(mark).not.toBeNull();
    expect(mark?.className).toMatch(x < SLIDE_START.x ? /justify-end/ : /justify-start/);
    await waitFor(() => expect(document.querySelector('[data-swipe-act]')).toBeNull());
  });

  it('clips what slides only while something slides, never a focus ring at rest', async () => {
    const { onSwipe, settle } = pending();
    const { surface } = mount(onSwipe);
    const row = screen.getByTestId('row');
    expect(row.className).not.toMatch(/overflow-hidden/);

    slideFinger(surface, SLIDE_START.x - 120);

    await act(async () => undefined);
    expect(row.className).toMatch(/overflow-hidden/);
    await act(async () => settle());
    // Home: nothing slides, nothing is cut.
    await waitFor(() => expect(row.className).not.toMatch(/overflow-hidden/));
  });

  it('comes back and runs nothing short of a third of the row', async () => {
    const onSwipe = vi.fn();
    const { surface } = mount(onSwipe);

    slideFinger(surface, SLIDE_START.x - 60);

    await act(async () => undefined);
    expect(onSwipe).not.toHaveBeenCalled();
    expect(surface.style.transform).toBe('');
  });

  it('is a finger s alone: a mouse keeps its clicks and its selection', async () => {
    const onSwipe = vi.fn();
    const { surface } = mount(onSwipe);

    slideFinger(surface, SLIDE_START.x - 140, { pointerType: 'mouse' });

    await act(async () => undefined);
    expect(onSwipe).not.toHaveBeenCalled();
    expect(surface.style.transform).toBe('');
  });

  it('leaves a travel down first to the page s scroll', async () => {
    const onSwipe = vi.fn();
    const { surface } = mount(onSwipe);

    fireEvent.pointerDown(surface, fingerAt(SLIDE_START.x, SLIDE_START.y));
    fireEvent.pointerMove(surface, fingerAt(SLIDE_START.x + 4, SLIDE_START.y + 30));
    fireEvent.pointerMove(surface, fingerAt(SLIDE_START.x - 150, SLIDE_START.y + 40));
    fireEvent.pointerUp(surface, fingerAt(SLIDE_START.x - 150, SLIDE_START.y + 40));

    await act(async () => undefined);
    expect(onSwipe).not.toHaveBeenCalled();
    expect(surface.style.transform).toBe('');
  });

  it('opens nothing with the click a slide ends on, and the next press opens', () => {
    const { surface, onPress } = mount(vi.fn());
    const press = screen.getByRole('button', { name: 'Open' });

    slideFinger(surface, SLIDE_START.x - 40);
    // The click a pointer's gesture ends on counts its presses (`detail`).
    fireEvent.click(press, { detail: 1 });
    expect(onPress).not.toHaveBeenCalled();

    tapFinger(press);
    fireEvent.click(press, { detail: 1 });
    expect(onPress).toHaveBeenCalledTimes(1);
  });

  it('never swallows the keyboard: a slide no click followed leaves Enter its press', () => {
    const { surface, onPress } = mount(vi.fn());
    const press = screen.getByRole('button', { name: 'Open' });

    // A slide a browser ends on no click (the finger panned), then the keyboard: its click
    // counts no press (`detail` 0), and it is the person's, never the slide's.
    slideFinger(surface, SLIDE_START.x - 40);
    fireEvent.click(press, { detail: 0 });

    expect(onPress).toHaveBeenCalledTimes(1);
  });

  it('does not slide where there is no act', async () => {
    const { surface } = mount(null);

    slideFinger(surface, SLIDE_START.x - 140);

    await act(async () => undefined);
    expect(surface.style.transform).toBe('');
    expect(surface.className).not.toMatch(/touch-pan-y/);
  });

  it('is the list s own item, the act s colour said to no one', async () => {
    const { onSwipe, settle } = pending();
    const { surface } = mount(onSwipe);
    expect(screen.getByTestId('row').tagName).toBe('LI');

    slideFinger(surface, SLIDE_START.x - 120);

    await act(async () => undefined);
    expect(document.querySelector('[data-swipe-act]')).toHaveAttribute('aria-hidden', 'true');
    await act(async () => settle());
  });
});
