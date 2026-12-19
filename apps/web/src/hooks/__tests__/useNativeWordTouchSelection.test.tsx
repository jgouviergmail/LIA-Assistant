import { act, fireEvent, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { SelectionTarget } from 'superdoc/ui';
import { useNativeWordTouchSelection } from '../useNativeWordTouchSelection';

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

const prior: SelectionTarget = {
  kind: 'selection',
  start: { kind: 'text', blockId: 'A0000001', offset: 2 },
  end: { kind: 'text', blockId: 'A0000001', offset: 9 },
};

function setup() {
  const host = document.createElement('div');
  document.body.append(host);
  const release = vi.fn();
  Object.assign(host, { hasPointerCapture: () => true, releasePointerCapture: release });
  const session = {
    touchDown: vi.fn((): SelectionTarget | null => prior),
    touchUp: vi.fn(),
    restore: vi.fn(),
    pressAt: vi.fn(async (_x: number, _y: number) => undefined),
    drawTo: vi.fn(),
  };
  const view = renderHook(() => useNativeWordTouchSelection({ current: host }, session));
  const pointer = (type: string, init: { pointerType?: string } = {}) => {
    const event = new Event(type, { bubbles: true, cancelable: true });
    Object.assign(event, { pointerType: 'touch', isPrimary: true, pointerId: 7, ...init });
    host.dispatchEvent(event);
    return event;
  };
  return { ...view, host, session, release, pointer };
}

const finger = (x: number, y: number) => ({ identifier: 1, clientX: x, clientY: y });

it('takes the word under a long press, draws to the finger with the page kept still, and asks for whole words when it lifts', () => {
  const { host, session, release, pointer } = setup();
  pointer('pointerdown');
  // The touch's own capture would end the editor's drag at its first repaint.
  expect(release).toHaveBeenCalledExactlyOnceWith(7);
  fireEvent.touchStart(host, { touches: [finger(50, 200)] });
  act(() => vi.advanceTimersByTime(449));
  expect(session.pressAt).not.toHaveBeenCalled();
  // A tremor below the pan threshold does not cancel the press, nor move where it was.
  expect(fireEvent.touchMove(host, { touches: [finger(53, 202)] })).toBe(true);
  act(() => vi.advanceTimersByTime(1));
  expect(session.pressAt).toHaveBeenCalledExactlyOnceWith(50, 200);
  expect(session.drawTo).not.toHaveBeenCalled();

  const drawn = fireEvent.touchMove(host, { touches: [finger(120, 260)] });
  expect(drawn, 'the page must not pan under a finger that selects').toBe(false);
  expect(session.drawTo).toHaveBeenCalledExactlyOnceWith(120, 260);
  const lifted = fireEvent.touchEnd(host, { touches: [] });
  expect(lifted, 'no click follows a selection').toBe(false);
  expect(session.touchUp).toHaveBeenCalledOnce();
  expect(session.restore).not.toHaveBeenCalled();
});

it('gives back the selection a touch found when the browser takes that touch for a pan', () => {
  const { host, session, pointer } = setup();
  pointer('pointerdown');
  fireEvent.touchStart(host, { touches: [finger(50, 200)] });
  expect(fireEvent.touchMove(host, { touches: [finger(50, 230)] })).toBe(true);
  act(() => vi.advanceTimersByTime(2000));
  expect(session.pressAt).not.toHaveBeenCalled();
  expect(session.drawTo).not.toHaveBeenCalled();
  pointer('pointercancel');
  expect(session.restore).toHaveBeenCalledExactlyOnceWith(prior);
  expect(fireEvent.touchEnd(host, { touches: [] })).toBe(true);
  expect(session.touchUp).not.toHaveBeenCalled();
});

it('leaves two fingers to the zoom, and a mouse or a key only ends what a touch had asked', () => {
  const { host, session, release, pointer } = setup();
  fireEvent.touchStart(host, {
    touches: [finger(50, 200), { ...finger(150, 200), identifier: 2 }],
  });
  act(() => vi.advanceTimersByTime(2000));
  expect(session.pressAt).not.toHaveBeenCalled();

  pointer('pointerdown', { pointerType: 'mouse' });
  fireEvent.keyDown(host, { key: 'ArrowRight' });
  expect(session.touchDown).toHaveBeenCalledTimes(2);
  expect(release).not.toHaveBeenCalled();
  pointer('pointercancel', { pointerType: 'mouse' });
  expect(session.restore).not.toHaveBeenCalled();
});

it('keeps the browser menu out of a long press only, and stops listening once unmounted', () => {
  const { host, session, unmount } = setup();
  expect(fireEvent.contextMenu(host), 'a right click keeps its menu').toBe(true);
  fireEvent.touchStart(host, { touches: [finger(50, 200)] });
  expect(fireEvent.contextMenu(host)).toBe(false);
  unmount();
  act(() => vi.advanceTimersByTime(2000));
  expect(session.pressAt).not.toHaveBeenCalled();
  fireEvent.touchStart(host, { touches: [finger(50, 200)] });
  act(() => vi.advanceTimersByTime(2000));
  expect(session.pressAt).not.toHaveBeenCalled();
});

it('keeps what a long press selected when the system then takes the touch', () => {
  const { host, session, pointer } = setup();
  pointer('pointerdown');
  fireEvent.touchStart(host, { touches: [finger(50, 200)] });
  act(() => vi.advanceTimersByTime(450));
  expect(session.pressAt).toHaveBeenCalledOnce();
  // Whichever of the two notices comes first, nothing is given back to the earlier selection.
  pointer('pointercancel');
  fireEvent.touchCancel(host, { touches: [] });
  expect(session.restore).not.toHaveBeenCalled();
  expect(session.touchUp).toHaveBeenCalled();

  // The next touch starts from nothing: a pan it becomes is undone again.
  pointer('pointerdown');
  fireEvent.touchStart(host, { touches: [finger(50, 200)] });
  fireEvent.touchMove(host, { touches: [finger(50, 260)] });
  pointer('pointercancel');
  expect(session.restore).toHaveBeenCalledExactlyOnceWith(prior);
});

it('ends what a touch asked as soon as the keyboard writes, even without a key event', () => {
  const { host, session } = setup();
  for (const type of ['beforeinput', 'compositionstart'])
    host.dispatchEvent(new Event(type, { bubbles: true }));
  expect(session.touchDown).toHaveBeenCalledTimes(2);
});
