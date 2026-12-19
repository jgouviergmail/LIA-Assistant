/**
 * The feed's hooks (ADR-422): when the open page reads again, what a refresh asked too soon
 * says, what the person saw being told once and never too early, and a removal that comes back
 * when the server refuses it.
 */
import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '@/lib/api-client';
import { keepCardRemoved, keepFeed, readKeptFeed } from '@/lib/feed/kept';
import type { FeedCard, FeedResponse } from '@/lib/feed/schemas';
import { feedCardKey } from '@/lib/feed/view';

const port = vi.hoisted(() => ({
  data: undefined as unknown,
  answers: {} as Record<string, unknown>,
  /** The signed-in account, as the read door names it. */
  ownerId: undefined as string | undefined,
  /** The read's state: its first load on its way, its last failure. */
  loading: false,
  readError: null as Error | null,
  /** A mutation on its way: the person's refresh. */
  mutating: false,
  refetch: vi.fn(),
  acceptData: vi.fn(),
  acceptUpdate: vi.fn(),
  mutate: vi.fn(),
  success: vi.fn(),
  error: vi.fn(),
}));

vi.mock('@/hooks/useApplicationAccountQuery', () => ({
  useApplicationAccountQuery: (endpoint: string) => ({
    ownerId: port.ownerId,
    data: port.answers[endpoint] ?? port.data,
    loading: port.loading,
    refreshing: false,
    error: port.readError,
    refetch: port.refetch,
    acceptData: port.acceptData,
    acceptUpdate: port.acceptUpdate,
    isCurrent: () => true,
  }),
}));
vi.mock('@/hooks/useApiMutation', () => ({
  useApiMutation: () => ({ mutate: port.mutate, loading: port.mutating }),
}));
vi.mock('sonner', () => ({ toast: { success: port.success, error: port.error } }));

import { useFeed } from '../useFeed';
import { useFeedDismissal } from '../useFeedDismissal';
import { useFeedPreferences } from '../useFeedPreferences';
import { useFeedSeen } from '../useFeedSeen';

const NOW = Date.parse('2026-12-14T09:00:00Z');

function answer(over: Partial<FeedResponse> = {}): FeedResponse {
  return {
    cards: [],
    totals: [],
    built_at: '2026-12-14T09:00:00Z',
    next_refresh_at: '2026-12-14T10:00:00Z',
    seen_at: null,
    refresh_minutes: 60,
    depth_days: 14,
    cut: false,
    grounds: {},
    ...over,
  };
}

function card(key: string): FeedCard {
  return {
    kind: 'news',
    item_key: key,
    variant: null,
    occurred_at: null,
    title: 'Titre',
    excerpt: null,
    facts: [],
    illustration: null,
    links: [],
    cost: null,
    target: null,
    added_at: '2026-12-14T09:00:00Z',
  };
}

let visibility: DocumentVisibilityState = 'visible';

function showPage(state: DocumentVisibilityState): void {
  visibility = state;
  document.dispatchEvent(new Event('visibilitychange'));
}

beforeEach(() => {
  vi.clearAllMocks();
  port.answers = {};
  port.data = undefined;
  port.ownerId = undefined;
  port.loading = false;
  port.readError = null;
  port.mutating = false;
  localStorage.clear();
  vi.useFakeTimers({ now: NOW });
  visibility = 'visible';
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => visibility });
  port.refetch.mockResolvedValue(undefined);
  port.mutate.mockResolvedValue(undefined);
});

afterEach(() => {
  vi.useRealTimers();
});

describe('useFeed — when the open page reads again', () => {
  it('reads at the update the server announced, not before', () => {
    port.data = answer();
    renderHook(() => useFeed());

    act(() => vi.advanceTimersByTime(59 * 60_000));
    expect(port.refetch).not.toHaveBeenCalled();
    act(() => vi.advanceTimersByTime(60_000));
    expect(port.refetch).toHaveBeenCalledTimes(1);
  });

  it('reads nothing while hidden, and at once when it comes back past the instant', () => {
    port.data = answer();
    renderHook(() => useFeed());

    act(() => showPage('hidden'));
    act(() => vi.advanceTimersByTime(2 * 60 * 60_000));
    expect(port.refetch).not.toHaveBeenCalled();

    act(() => showPage('visible'));
    act(() => vi.advanceTimersByTime(0));
    expect(port.refetch).toHaveBeenCalledTimes(1);
  });

  it('waits for the person when the server announces nothing', () => {
    port.data = answer({ next_refresh_at: null });
    renderHook(() => useFeed());

    act(() => vi.advanceTimersByTime(24 * 60 * 60_000));
    expect(port.refetch).not.toHaveBeenCalled();
  });
});

describe('useFeed — the person’s refresh', () => {
  it('runs the update and shows its answer', async () => {
    port.data = answer();
    const refreshed = answer({ built_at: '2026-12-14T09:05:00Z' });
    port.mutate.mockResolvedValue(refreshed);
    const { result } = renderHook(() => useFeed());

    await act(async () => {
      await result.current.refresh();
    });

    expect(port.mutate).toHaveBeenCalledWith('/feed/refresh');
    expect(port.acceptData).toHaveBeenCalledWith(refreshed);
    expect(result.current.refreshFailure).toBeNull();
  });

  it('says a refresh asked too soon, apart from one that failed', async () => {
    port.data = answer();
    port.mutate.mockRejectedValueOnce(new ApiError('too soon', 429));
    const { result } = renderHook(() => useFeed());

    await act(async () => {
      await result.current.refresh();
    });
    expect(result.current.refreshFailure).toBe('too_soon');

    port.mutate.mockRejectedValueOnce(new ApiError('down', 503));
    await act(async () => {
      await result.current.refresh();
    });
    expect(result.current.refreshFailure).toBe('failed');
  });

  it('says the person’s refresh on its way apart from the reads the page makes by itself', () => {
    port.data = answer();
    port.mutating = true;

    const { result } = renderHook(() => useFeed());

    expect(result.current.forcing).toBe(true);
    expect(result.current.refreshing).toBe(true);
  });

  it('withdraws what it said of a refresh once a newer update is on screen', async () => {
    port.data = answer();
    port.mutate.mockRejectedValueOnce(new ApiError('too soon', 429));
    const { result, rerender } = renderHook(() => useFeed());
    await act(async () => {
      await result.current.refresh();
    });
    expect(result.current.refreshFailure).toBe('too_soon');

    port.data = answer({ built_at: '2026-12-14T10:00:00Z' });
    rerender();

    expect(result.current.refreshFailure).toBeNull();
  });
});

describe('useFeed — the feed kept from the last visit (ADR-422 amendment 2026-12-19)', () => {
  const OWNER = 'u-kept';
  const keys = (feed: FeedResponse | undefined) => feed?.cards.map(item => item.item_key);

  it('shows the kept feed at once, its read a re-read, and the answer replacing it', () => {
    keepFeed(OWNER, answer({ cards: [card('kept')] }), NOW);
    port.ownerId = OWNER;
    port.loading = true;
    const { result, rerender } = renderHook(() => useFeed());

    expect(keys(result.current.feed)).toEqual(['kept']);
    expect(result.current.loading).toBe(false);
    expect(result.current.refreshing).toBe(true);
    // A read the page makes by itself is not the person's refresh: its control stays still.
    expect(result.current.forcing).toBe(false);

    port.data = answer({ cards: [card('fresh')] });
    port.loading = false;
    rerender();

    expect(keys(result.current.feed)).toEqual(['fresh']);
    expect(result.current.refreshing).toBe(false);
  });

  it('keeps each answer for the next visit', () => {
    port.ownerId = OWNER;
    port.data = answer({ cards: [card('fresh')] });

    renderHook(() => useFeed());

    expect(keys(readKeptFeed(OWNER, NOW) ?? undefined)).toEqual(['fresh']);
  });

  it('loads as before when nothing is kept', () => {
    port.ownerId = OWNER;
    port.loading = true;

    const { result } = renderHook(() => useFeed());

    expect(result.current.feed).toBeUndefined();
    expect(result.current.loading).toBe(true);
    expect(result.current.refreshing).toBe(false);
  });

  it('reads again only when an answer says so, never from what was kept', () => {
    // Kept an hour ago: its announced update is past. The read on its way is the one to wait for.
    keepFeed(OWNER, answer({ next_refresh_at: '2026-12-14T08:00:00Z' }), NOW);
    port.ownerId = OWNER;
    port.loading = true;
    renderHook(() => useFeed());

    act(() => vi.advanceTimersByTime(60 * 60_000));

    expect(port.refetch).not.toHaveBeenCalled();
  });

  it('keeps the kept feed on screen when the read fails, the failure said', () => {
    keepFeed(OWNER, answer({ cards: [card('kept')] }), NOW);
    port.ownerId = OWNER;
    port.readError = new ApiError('down', 503);

    const { result } = renderHook(() => useFeed());

    expect(keys(result.current.feed)).toEqual(['kept']);
    expect(result.current.error).toBe(port.readError);
    expect(result.current.refreshing).toBe(false);
  });
});

describe('useFeedSeen — what the person saw', () => {
  it('tells nothing before a card was shown', () => {
    renderHook(() => useFeedSeen(null, null));

    act(() => showPage('hidden'));

    expect(port.mutate).not.toHaveBeenCalled();
  });

  it('tells the newest card shown once, when the page is left, surviving a closing tab', () => {
    const { rerender } = renderHook(({ newest }) => useFeedSeen(newest, '2026-12-14T08:00:00Z'), {
      initialProps: { newest: '2026-12-14T09:00:00Z' },
    });

    act(() => showPage('hidden'));
    act(() => showPage('visible'));
    act(() => showPage('hidden'));
    expect(port.mutate).toHaveBeenCalledTimes(1);
    expect(port.mutate).toHaveBeenCalledWith(
      '/feed/seen',
      { up_to: '2026-12-14T09:00:00Z' },
      { keepalive: true }
    );

    rerender({ newest: '2026-12-14T09:30:00Z' });
    act(() => showPage('hidden'));
    expect(port.mutate).toHaveBeenCalledTimes(2);
  });

  it('never tells a card older than what the server knows', () => {
    const { unmount } = renderHook(() =>
      useFeedSeen('2026-12-14T07:00:00Z', '2026-12-14T08:00:00Z')
    );

    unmount();

    expect(port.mutate).not.toHaveBeenCalled();
  });

  it('moves the kept feed’s last visit with what it tells, so the next visit keeps its milestone', () => {
    keepFeed('u-kept', answer({ seen_at: '2026-12-14T08:00:00Z' }), NOW);
    renderHook(() => useFeedSeen('2026-12-14T09:00:00Z', '2026-12-14T08:00:00Z', 'u-kept'));

    act(() => showPage('hidden'));

    expect(readKeptFeed('u-kept', NOW)?.seen_at).toBe('2026-12-14T09:00:00Z');
  });
});

describe('useFeedDismissal — removing a card', () => {
  it('removes it at once, then offers to put it back', async () => {
    const { result } = renderHook(() => useFeedDismissal());

    await act(async () => {
      await result.current.dismiss(card('k-1'));
    });

    expect(result.current.removed.has(feedCardKey(card('k-1')))).toBe(true);
    expect(port.mutate).toHaveBeenCalledWith('/feed/entries/dismiss', {
      kind: 'news',
      item_key: 'k-1',
    });
    const options = port.success.mock.calls[0][1] as { action: { onClick: () => void } };
    await act(async () => {
      options.action.onClick();
    });
    expect(port.mutate).toHaveBeenLastCalledWith('/feed/entries/restore', {
      kind: 'news',
      item_key: 'k-1',
    });
    expect(result.current.removed.has(feedCardKey(card('k-1')))).toBe(false);
  });

  it('brings the card back and says so when the server refuses the removal', async () => {
    port.mutate.mockRejectedValueOnce(new ApiError('refused', 500));
    const { result } = renderHook(() => useFeedDismissal());

    await act(async () => {
      await result.current.dismiss(card('k-2'));
    });

    expect(result.current.removed.size).toBe(0);
    expect(port.error).toHaveBeenCalledWith('feed.dismiss_error');
    expect(port.success).not.toHaveBeenCalled();
  });

  it('takes a removal the server confirmed out of the kept feed, and « Undo » puts it back', async () => {
    keepFeed('u-kept', answer({ cards: [card('k-1'), card('k-2')] }), NOW);
    const kept = () => readKeptFeed('u-kept', NOW)?.cards.map(item => item.item_key);
    const { result } = renderHook(() => useFeedDismissal('u-kept'));

    await act(async () => {
      await result.current.dismiss(card('k-1'));
    });
    expect(kept()).toEqual(['k-2']);

    const options = port.success.mock.calls[0][1] as { action: { onClick: () => void } };
    await act(async () => {
      options.action.onClick();
    });
    expect(kept()).toEqual(['k-1', 'k-2']);
  });

  it('leaves the kept feed whole when the server refuses the removal', async () => {
    keepFeed('u-kept', answer({ cards: [card('k-1')] }), NOW);
    port.mutate.mockRejectedValueOnce(new ApiError('refused', 500));
    const { result } = renderHook(() => useFeedDismissal('u-kept'));

    await act(async () => {
      await result.current.dismiss(card('k-1'));
    });

    expect(readKeptFeed('u-kept', NOW)?.cards.map(item => item.item_key)).toEqual(['k-1']);
  });
});

describe('useFeedPreferences — the person’s choices', () => {
  const chosen = {
    refresh_minutes: 60,
    depth_days: 14,
    hidden_kinds: [],
    seen_at: null,
    grounds: {},
  };

  it('saves one choice and shows what the server answered', async () => {
    port.answers['/feed/preferences'] = chosen;
    const answered = { ...chosen, depth_days: 7 };
    port.mutate.mockResolvedValue(answered);
    const { result } = renderHook(() => useFeedPreferences());

    await act(async () => {
      await result.current.save({ depth_days: 7 }, 'depth');
    });

    expect(port.mutate).toHaveBeenCalledWith('/feed/preferences', { depth_days: 7 });
    expect(port.acceptData).toHaveBeenCalledWith(answered);
    expect(result.current.failed).toBe(false);
  });

  it('sends one change when the control is pressed twice before it answers', async () => {
    port.answers['/feed/preferences'] = chosen;
    port.mutate.mockResolvedValue({ ...chosen, depth_days: 7 });
    const { result } = renderHook(() => useFeedPreferences());

    await act(async () => {
      await Promise.all([
        result.current.save({ depth_days: 7 }, 'depth'),
        result.current.save({ depth_days: 7 }, 'depth'),
      ]);
    });

    expect(port.mutate).toHaveBeenCalledTimes(1);
  });

  it('says a choice that could not be saved, keeping the server’s last answer', async () => {
    port.answers['/feed/preferences'] = chosen;
    port.mutate.mockRejectedValueOnce(new ApiError('down', 503));
    const { result } = renderHook(() => useFeedPreferences());

    await act(async () => {
      await result.current.save({ refresh_minutes: 15 }, 'refresh');
    });

    expect(result.current.failed).toBe(true);
    expect(port.acceptData).not.toHaveBeenCalled();
  });

  it('puts a removed card back and takes it off the removed list', async () => {
    port.answers['/feed/dismissed'] = { cards: [card('k-1'), card('k-2')] };
    const { result } = renderHook(() => useFeedPreferences());

    await act(async () => {
      await result.current.restore(card('k-1'));
    });

    expect(port.mutate).toHaveBeenCalledWith('/feed/entries/restore', {
      kind: 'news',
      item_key: 'k-1',
    });
    const update = port.acceptUpdate.mock.calls[0][0] as (
      current: { cards: FeedCard[] } | undefined
    ) => { cards: FeedCard[] } | undefined;
    expect(update({ cards: [card('k-1'), card('k-2')] })?.cards.map(item => item.item_key)).toEqual(
      ['k-2']
    );
  });

  it('forgets the kept feed once a choice is saved: the next visit shows the feed it shapes', async () => {
    port.ownerId = 'u-kept';
    port.answers['/feed/preferences'] = chosen;
    port.mutate.mockResolvedValue({ ...chosen, hidden_kinds: ['news'] });
    keepFeed('u-kept', answer({ cards: [card('k-1')] }), NOW);
    const { result } = renderHook(() => useFeedPreferences());

    await act(async () => {
      await result.current.save({ hidden_kinds: ['news'] }, 'news');
    });

    expect(readKeptFeed('u-kept', NOW)).toBeNull();
  });

  it('keeps the kept feed when a choice could not be saved', async () => {
    port.ownerId = 'u-kept';
    port.answers['/feed/preferences'] = chosen;
    port.mutate.mockRejectedValueOnce(new ApiError('down', 503));
    keepFeed('u-kept', answer({ cards: [card('k-1')] }), NOW);
    const { result } = renderHook(() => useFeedPreferences());

    await act(async () => {
      await result.current.save({ refresh_minutes: 15 }, 'refresh');
    });

    expect(readKeptFeed('u-kept', NOW)).not.toBeNull();
  });

  it('puts a card back in the kept feed once the server put it back', async () => {
    port.ownerId = 'u-kept';
    keepFeed('u-kept', answer({ cards: [card('k-1'), card('k-2')] }), NOW);
    keepCardRemoved('u-kept', { kind: 'news', item_key: 'k-1' }, true);
    port.answers['/feed/dismissed'] = { cards: [card('k-1')] };
    const { result } = renderHook(() => useFeedPreferences());

    await act(async () => {
      await result.current.restore(card('k-1'));
    });

    expect(readKeptFeed('u-kept', NOW)?.cards.map(item => item.item_key)).toEqual(['k-1', 'k-2']);
  });
});
