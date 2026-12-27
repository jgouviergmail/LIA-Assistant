/**
 * useTimeline — a demonstration is a list of moments reached one after the
 * other. Every scene of the tour is played by this one clock, so what it owes
 * is owed once: it starts again when asked, it leaves no timer behind, and a
 * reader who asked for less motion finds every scene at its end.
 */
import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { useTimeline } from '../useTimeline';

const motion = vi.hoisted(() => ({ reduced: false }));
vi.mock('@/lib/utils/motion', () => ({ prefersReducedMotion: () => motion.reduced }));

beforeEach(() => {
  motion.reduced = false;
  vi.useFakeTimers();
});

afterEach(() => vi.useRealTimers());

describe('useTimeline', () => {
  it('reaches each moment after its delay, and the end after the last', () => {
    const { result } = renderHook(() => useTimeline([100, 200]));

    expect(result.current).toBe(0);
    act(() => void vi.advanceTimersByTime(99));
    expect(result.current).toBe(0);
    act(() => void vi.advanceTimersByTime(1));
    expect(result.current).toBe(1);
    act(() => void vi.advanceTimersByTime(200));
    expect(result.current).toBe(2);
    // Nothing lies after the end.
    act(() => void vi.advanceTimersByTime(10_000));
    expect(result.current).toBe(2);
  });

  it('starts again when its run changes', () => {
    const { result, rerender } = renderHook(({ run }) => useTimeline([100, 200], run), {
      initialProps: { run: 'first' },
    });
    act(() => void vi.advanceTimersByTime(300));
    expect(result.current).toBe(2);

    rerender({ run: 'second' });

    expect(result.current).toBe(0);
    act(() => void vi.advanceTimersByTime(100));
    expect(result.current).toBe(1);
  });

  it('stands at the end at once when motion is reduced, and stays there on a new run', () => {
    motion.reduced = true;
    const { result, rerender } = renderHook(({ run }) => useTimeline([100, 200], run), {
      initialProps: { run: 'first' },
    });

    expect(result.current).toBe(2);
    expect(vi.getTimerCount()).toBe(0);

    rerender({ run: 'second' });
    expect(result.current).toBe(2);
  });

  it('leaves no timer behind when it unmounts, nor once it has ended', () => {
    const playing = renderHook(() => useTimeline([100, 200]));
    expect(vi.getTimerCount()).toBeGreaterThan(0);
    playing.unmount();
    expect(vi.getTimerCount()).toBe(0);

    const ended = renderHook(() => useTimeline([100, 200]));
    act(() => void vi.advanceTimersByTime(300));
    expect(ended.result.current).toBe(2);
    expect(vi.getTimerCount()).toBe(0);
  });

  it('is not started again by a list handed anew at every render', () => {
    const { result, rerender } = renderHook(() => useTimeline([100, 200]));
    act(() => void vi.advanceTimersByTime(150));
    expect(result.current).toBe(1);

    rerender();
    act(() => void vi.advanceTimersByTime(150));

    expect(result.current).toBe(2);
  });

  it('is at its end from the start when it has no moment', () => {
    const { result } = renderHook(() => useTimeline([]));

    expect(result.current).toBe(0);
    expect(vi.getTimerCount()).toBe(0);
  });
});
