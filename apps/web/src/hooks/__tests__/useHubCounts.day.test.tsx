/**
 * A page left open past the person's midnight reads its figures again: « today »
 * never shows yesterday (owner request 2026-12-18). A clock that disagrees with the
 * server's never makes it read in a loop.
 */
import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

const { useAuth, get } = vi.hoisted(() => ({ useAuth: vi.fn(), get: vi.fn() }));
vi.mock('@/hooks/useAuth', () => ({ useAuth }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: { get },
}));

import { useHubCounts } from '../useHubCounts';

const totals = {
  peer_messages: 0,
  proactive: 4,
  interests: 0,
  reminders: 0,
  scheduled: 0,
  offers: 0,
  workboard: 0,
};

/** A minute and its safety margin past the end of the day, and a little more. */
const PAST_MIDNIGHT_MS = 60_000 + 30_000 + 1_000;

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  get.mockReset();
  useAuth.mockReturnValue({ user: { id: 'owner' } });
});

afterEach(() => {
  vi.useRealTimers();
});

it('reads the figures again once the person’s day is over', async () => {
  const endsAt = new Date(Date.now() + 60_000).toISOString();
  get
    .mockResolvedValueOnce({ ...totals, today: { ends_at: endsAt, proactive: 2 } })
    .mockResolvedValueOnce({ ...totals, today: { proactive: 0 } });
  const { result } = renderHook(() => useHubCounts());
  await waitFor(() => expect(result.current.counts?.today?.proactive).toBe(2));

  await act(async () => {
    vi.advanceTimersByTime(PAST_MIDNIGHT_MS);
  });

  await waitFor(() => expect(result.current.counts?.today?.proactive).toBe(0));
  expect(get).toHaveBeenCalledTimes(2);
});

it('never reads in a loop when this clock already thinks the day is over', async () => {
  const endsAt = new Date(Date.now() - 60_000).toISOString();
  get.mockResolvedValue({ ...totals, today: { ends_at: endsAt, proactive: 2 } });
  const { result } = renderHook(() => useHubCounts());
  await waitFor(() => expect(result.current.counts?.today?.proactive).toBe(2));

  await act(async () => {
    vi.advanceTimersByTime(PAST_MIDNIGHT_MS);
  });

  expect(get).toHaveBeenCalledTimes(1);
});
