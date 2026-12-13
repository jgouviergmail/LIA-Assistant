/**
 * What the mailbox leaves unread (ADR-369, lot 4).
 *
 * The figures are polled while the page is seen, read at once when it comes back, and
 * a read state moves them on the spot. What the provider refuses leaves the last ones.
 */
import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const { api } = vi.hoisted(() => ({ api: { get: vi.fn() } }));

vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: api,
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'owner' } }) }));
vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));

import { MAIL_COUNTS_EVERY_MS, useMailCounts } from '../useMailCounts';

const COUNTS = { counts: { 'system:inbox': 3, Projets: 1 }, truncated: false };

function setVisibility(state: DocumentVisibilityState): void {
  Object.defineProperty(document, 'visibilityState', { configurable: true, value: state });
  document.dispatchEvent(new Event('visibilitychange'));
}

async function rendered(enabled = true) {
  const view = renderHook(() => useMailCounts(enabled));
  if (enabled) await waitFor(() => expect(view.result.current.counts).toBeDefined());
  return view;
}

describe('useMailCounts', () => {
  beforeEach(() => {
    api.get.mockReset();
    api.get.mockResolvedValue(COUNTS);
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it('reads nothing while no mail provider is ready', async () => {
    const { result } = await rendered(false);

    expect(api.get).not.toHaveBeenCalled();
    expect(result.current.counts).toBeUndefined();
  });

  it('reads the figures, and again after its time', async () => {
    const timers = vi.spyOn(window, 'setInterval');
    await rendered();
    const [tick] = timers.mock.calls.find(([, every]) => every === MAIL_COUNTS_EVERY_MS)!;
    const before = api.get.mock.calls.length;

    await act(async () => {
      (tick as () => void)();
    });

    expect(api.get.mock.calls.length).toBe(before + 1);
    timers.mockRestore();
  });

  it('keeps one timer across renders: one rearmed by each would never ring', async () => {
    const timers = vi.spyOn(window, 'setInterval');
    const { rerender } = await rendered();

    rerender();
    rerender();

    const mine = timers.mock.calls.filter(([, every]) => every === MAIL_COUNTS_EVERY_MS);
    expect(mine).toHaveLength(1);
    timers.mockRestore();
  });

  it('asks nothing of a hidden page, and reads at once when it comes back', async () => {
    await rendered();
    const before = api.get.mock.calls.length;

    act(() => setVisibility('hidden'));
    expect(api.get.mock.calls.length).toBe(before);

    await act(async () => setVisibility('visible'));
    expect(api.get.mock.calls.length).toBe(before + 1);
  });

  it('moves one figure on the spot, never below zero', async () => {
    const { result } = await rendered();

    act(() => result.current.adjust('system:inbox', -1));
    expect(result.current.counts?.['system:inbox']).toBe(2);

    act(() => result.current.adjust('Projets', -5));
    expect(result.current.counts?.Projets).toBe(0);
  });

  it('leaves alone a figure it never read', async () => {
    const { result } = await rendered();

    act(() => result.current.adjust('system:starred', 1));

    expect(result.current.counts?.['system:starred']).toBeUndefined();
  });

  it('keeps the last figures when a reading fails', async () => {
    const { result } = await rendered();
    api.get.mockRejectedValueOnce(new Error('gone'));

    await act(async () => result.current.reread());

    expect(result.current.counts?.['system:inbox']).toBe(3);
  });

  it('after an act, reads again only the figures it names and keeps the others', async () => {
    const { result } = await rendered();
    api.get.mockResolvedValueOnce({ counts: { 'system:inbox': 2 }, truncated: false });

    await act(async () => result.current.rereadFigures(['system:inbox']));

    expect(api.get).toHaveBeenLastCalledWith(
      '/workbench/mail/counts',
      expect.objectContaining({ params: { folder: ['system:inbox'] } })
    );
    expect(result.current.counts).toEqual({ 'system:inbox': 2, Projets: 1 });
  });

  it('asks nothing when the act could have moved no figure', async () => {
    const { result } = await rendered();
    const before = api.get.mock.calls.length;

    await act(async () => result.current.rereadFigures([]));

    expect(api.get.mock.calls.length).toBe(before);
  });

  it('reads every figure while none was read yet: there is nothing to merge into', async () => {
    api.get.mockReturnValueOnce(new Promise(() => undefined));
    const { result } = renderHook(() => useMailCounts(true));
    await waitFor(() => expect(api.get).toHaveBeenCalledTimes(1));

    await act(async () => result.current.rereadFigures(['system:inbox']));

    await waitFor(() => expect(api.get).toHaveBeenCalledTimes(2));
    expect(api.get.mock.calls[1][1]?.params).toBeUndefined();
  });

  it('a whole read begun before the act lands first: the act’s own read has the last word', async () => {
    const { result } = await rendered();
    let landStale: (value: unknown) => void = () => undefined;
    api.get.mockReturnValueOnce(new Promise(resolve => (landStale = resolve)));
    act(() => result.current.reread());
    api.get.mockResolvedValueOnce({ counts: { 'system:inbox': 2 }, truncated: false });

    await act(async () => result.current.rereadFigures(['system:inbox']));
    await act(async () => landStale(COUNTS));

    await waitFor(() => expect(result.current.counts?.['system:inbox']).toBe(2));
    expect(result.current.counts?.Projets).toBe(1);
  });

  it('asks one read at a time: a second act waits, then names every figure asked meanwhile', async () => {
    // Two quick deletions: their reads could land out of order, the older over the newer.
    const { result } = await rendered();
    const before = api.get.mock.calls.length;
    let landFirst: (value: unknown) => void = () => undefined;
    api.get.mockReturnValueOnce(new Promise(resolve => (landFirst = resolve)));
    api.get.mockResolvedValueOnce({ counts: { 'system:inbox': 1, Projets: 0 }, truncated: false });

    act(() => result.current.rereadFigures(['system:inbox']));
    act(() => result.current.rereadFigures(['system:inbox', 'Projets']));
    expect(api.get.mock.calls.length).toBe(before + 1);

    await act(async () => landFirst({ counts: { 'system:inbox': 2 }, truncated: false }));

    await waitFor(() => expect(api.get.mock.calls.length).toBe(before + 2));
    expect(api.get.mock.calls.at(-1)?.[1]).toEqual(
      expect.objectContaining({ params: { folder: ['system:inbox', 'Projets'] } })
    );
    await waitFor(() => expect(result.current.counts).toEqual({ 'system:inbox': 1, Projets: 0 }));
  });

  it('a read of every figure asked meanwhile takes the place of the reads of a few', async () => {
    const { result } = await rendered();
    const before = api.get.mock.calls.length;
    let landFirst: (value: unknown) => void = () => undefined;
    api.get.mockReturnValueOnce(new Promise(resolve => (landFirst = resolve)));

    act(() => result.current.rereadFigures(['system:inbox']));
    act(() => result.current.rereadFigures(['Projets']));
    act(() => result.current.reread());
    await act(async () => landFirst({ counts: { 'system:inbox': 2 }, truncated: false }));

    await waitFor(() => expect(api.get.mock.calls.length).toBe(before + 2));
    expect(api.get.mock.calls.at(-1)?.[1]?.params).toBeUndefined();
  });

  it('asks nothing more once the screen is gone', async () => {
    const { result, unmount } = await rendered();
    const before = api.get.mock.calls.length;
    let landFirst: (value: unknown) => void = () => undefined;
    api.get.mockReturnValueOnce(new Promise(resolve => (landFirst = resolve)));

    act(() => result.current.rereadFigures(['system:inbox']));
    act(() => result.current.rereadFigures(['Projets']));
    unmount();
    await act(async () => landFirst({ counts: { 'system:inbox': 2 }, truncated: false }));

    expect(api.get.mock.calls.length).toBe(before + 1);
  });

  it('keeps the figures when a read of a few fails', async () => {
    const { result } = await rendered();
    api.get.mockRejectedValueOnce(new Error('gone'));

    await act(async () => result.current.rereadFigures(['system:inbox']));

    expect(result.current.counts).toEqual(COUNTS.counts);
  });

  it('stops asking when it leaves the screen', async () => {
    const stopped = vi.spyOn(window, 'clearInterval');
    const { unmount } = await rendered();

    unmount();

    expect(stopped).toHaveBeenCalled();
    stopped.mockRestore();
  });
});
