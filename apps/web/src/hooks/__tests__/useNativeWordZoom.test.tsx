import { act, fireEvent, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { useNativeWordZoom } from '../useNativeWordZoom';

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

function setup() {
  const host = document.createElement('div');
  const session = { getZoom: () => 100, zoomAt: vi.fn() };
  const view = renderHook(() => useNativeWordZoom({ current: host }, session));
  return { ...view, host, session };
}

it('keeps ordinary mouse scrolling and coalesces Ctrl-wheel paper zoom at the pointer', () => {
  const { host, session } = setup();
  const ordinary = new WheelEvent('wheel', { deltaY: 100, cancelable: true });
  host.dispatchEvent(ordinary);
  expect(ordinary.defaultPrevented).toBe(false);
  const modified = new WheelEvent('wheel', {
    deltaY: -100,
    ctrlKey: true,
    clientX: 120,
    clientY: 360,
    cancelable: true,
  });
  host.dispatchEvent(modified);
  host.dispatchEvent(
    new WheelEvent('wheel', {
      deltaY: -100,
      ctrlKey: true,
      clientX: 140,
      clientY: 380,
      cancelable: true,
    })
  );
  expect(modified.defaultPrevented).toBe(true);
  act(() => vi.advanceTimersByTime(20));
  expect(session.zoomAt).toHaveBeenCalledExactlyOnceWith(
    expect.closeTo(100 * Math.exp(0.4)),
    140,
    380,
    host
  );
});

it('pinches around the touch midpoint while leaving a single finger available for scrolling', () => {
  const { host, session } = setup();
  const touch = (x: number, y: number) => ({ clientX: x, clientY: y });
  expect(fireEvent.touchStart(host, { touches: [touch(10, 100)] })).toBe(true);
  fireEvent.touchStart(host, { touches: [touch(10, 100), touch(110, 100)] });
  fireEvent.touchMove(host, { touches: [touch(10, 100), touch(210, 100)] });
  act(() => vi.advanceTimersByTime(20));
  expect(session.zoomAt).toHaveBeenCalledExactlyOnceWith(200, 110, 100, host);
  fireEvent.touchEnd(host);
  fireEvent.touchMove(host, { touches: [touch(10, 100), touch(310, 100)] });
  act(() => vi.advanceTimersByTime(20));
  expect(session.zoomAt).toHaveBeenCalledTimes(1);
});

it('cancels queued animation work and releases gesture listeners on editor replacement', () => {
  const { host, session, unmount } = setup();
  host.dispatchEvent(new WheelEvent('wheel', { ctrlKey: true, deltaY: -100 }));
  unmount();
  act(() => vi.advanceTimersByTime(20));
  expect(session.zoomAt).not.toHaveBeenCalled();
  const released = new WheelEvent('wheel', { ctrlKey: true, deltaY: -100, cancelable: true });
  host.dispatchEvent(released);
  expect(released.defaultPrevented).toBe(false);
});
