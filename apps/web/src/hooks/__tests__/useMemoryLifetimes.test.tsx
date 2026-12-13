/**
 * useMemoryLifetimes — the lifetimes behind the memory screen (ADR-415). Component
 * tests mock it out, so its contract lives here: the routes each act targets, every
 * answer read through its schema where it arrives, the count shown from the API's own
 * answer, and a restore that re-reads the trail without turning a done restore into
 * a failed one.
 */

import { useEffect } from 'react';
import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { AnswerRefused } from '@/lib/server-answer';
import type { ForgottenMemories, MemoryLifetimes } from '@/lib/memories/lifetimes';
import type { z } from '@/lib/zod';

const SETTINGS = '/memories/settings';
const FORGOTTEN = '/memories/forgotten';

const port = vi.hoisted(() => ({
  answers: {} as Record<string, unknown>,
  options: {} as Record<string, { refreshOn?: readonly unknown[] }>,
  acceptData: vi.fn(),
  refetchOutcome: {} as Record<string, ReturnType<typeof vi.fn>>,
  patch: vi.fn(),
  post: vi.fn(),
}));

vi.mock('@/hooks/useApiQuery', async () => {
  const { useDecodedQuery } = await import('@/__tests__/decoded-query');
  return {
    useApiQuery: function useApiQueryFake(
      endpoint: string,
      options: {
        decode?: z.ZodType<unknown>;
        onSuccess?: (value: unknown) => void;
        onError?: (error: Error) => void;
        refreshOn?: readonly unknown[];
      }
    ) {
      port.options[endpoint] = options;
      const read = useDecodedQuery(endpoint, port.answers[endpoint], options.decode);
      const { onSuccess, onError } = options;
      // The real hook tells its caller what its read gave, once it landed.
      useEffect(() => {
        if (read.data !== undefined) onSuccess?.(read.data);
        else if (read.error) onError?.(read.error);
      }, [read.data, read.error, onSuccess, onError]);
      return {
        ...read,
        loading: false,
        refreshing: false,
        refetch: vi.fn(),
        refetchVerified: vi.fn(),
        refetchOutcome: port.refetchOutcome[endpoint],
        acceptData: port.acceptData,
        acceptUpdate: vi.fn(),
        setData: vi.fn(),
      };
    },
  };
});
vi.mock('@/hooks/useApiMutation', () => ({
  useApiMutation: ({ method }: { method: string }) => ({
    mutate: method === 'PATCH' ? port.patch : port.post,
    loading: false,
  }),
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'owned-account' } }) }));

import { useMemoryLifetimes } from '../useMemoryLifetimes';

/** What `GET /memories/settings` answers, as the API sends it. */
function lifetimes(over: Partial<MemoryLifetimes> = {}): MemoryLifetimes {
  return {
    passing_retention_days: 180,
    passing_retention_days_min: 1,
    passing_retention_days_max: 36500,
    forgotten_retention_days: 90,
    directives: { count: 2, total_chars: 37, max_chars: 12000, read_whole: true },
    ...over,
  };
}

/** What `GET /memories/forgotten` answers, as the API sends it. */
function trail(): ForgottenMemories {
  return {
    items: [
      {
        id: 'f1',
        content: 'A trip planned for the spring',
        category: 'event',
        forgotten_at: '2026-12-08T03:00:00Z',
        restorable_until: '2027-03-08T03:00:00Z',
      },
    ],
    total: 7,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  port.answers = { [SETTINGS]: lifetimes(), [FORGOTTEN]: trail() };
  port.options = {};
  port.acceptData.mockReturnValue(true);
  port.refetchOutcome = {
    [SETTINGS]: vi.fn().mockResolvedValue('read'),
    [FORGOTTEN]: vi.fn().mockResolvedValue('read'),
  };
});

const setup = (key = 'r1:14') =>
  renderHook(({ k }) => useMemoryLifetimes(k), {
    initialProps: { k: key },
  });

describe('useMemoryLifetimes — reading', () => {
  it('reads the settings and the trail, each through its schema', async () => {
    const { result } = setup();

    await waitFor(() => expect(result.current.lifetimes).toEqual(lifetimes()));
    expect(result.current.forgotten).toEqual(trail().items);
    // The total is the API's, whatever the page holds.
    expect(result.current.forgottenTotal).toBe(7);
    expect(result.current.failed).toBe(false);
  });

  it('reads the settings again when the directives of the list change, and only them', () => {
    const { rerender } = setup('r1:14');
    expect(port.options[SETTINGS].refreshOn).toEqual(['r1:14']);
    expect(port.options[FORGOTTEN].refreshOn).toBeUndefined();

    rerender({ k: 'r1:29' });

    expect(port.options[SETTINGS].refreshOn).toEqual(['r1:29']);
  });

  it('holds an answer its schema refuses as a failed read with nothing to show', async () => {
    port.answers[SETTINGS] = { ...lifetimes(), passing_retention_days: '180' };
    const { result } = setup();

    await waitFor(() => expect(result.current.failed).toBe(true));
    expect(result.current.lifetimes).toBeUndefined();
    // The trail is another read: it still shows.
    expect(result.current.forgottenTotal).toBe(7);
  });
});

describe('useMemoryLifetimes — the count of days', () => {
  it('writes the count and shows the settings the API answered', async () => {
    const answered = lifetimes({ passing_retention_days: 30 });
    port.patch.mockResolvedValue(answered);
    const { result } = setup();

    await act(async () => {
      await result.current.setRetentionDays(30);
    });

    expect(port.patch).toHaveBeenCalledWith(SETTINGS, { passing_retention_days: 30 });
    expect(port.acceptData).toHaveBeenCalledWith(answered);
  });

  it('refuses an answer it cannot read, and shows nothing of it', async () => {
    port.patch.mockResolvedValue({ passing_retention_days: 30 });
    const { result } = setup();

    await expect(
      act(async () => {
        await result.current.setRetentionDays(30);
      })
    ).rejects.toBeInstanceOf(AnswerRefused);
    expect(port.acceptData).not.toHaveBeenCalled();
  });

  it('lets a refused write reach its caller', async () => {
    port.patch.mockRejectedValue(new Error('422'));
    const { result } = setup();

    await expect(
      act(async () => {
        await result.current.setRetentionDays(0);
      })
    ).rejects.toThrow('422');
    expect(port.acceptData).not.toHaveBeenCalled();
  });
});

describe('useMemoryLifetimes — restoring a faded fact', () => {
  it('restores through the fact own route, then reads the trail again', async () => {
    port.post.mockResolvedValue({ id: 'f1' });
    const { result } = setup();

    await act(async () => {
      await result.current.restore('f1');
    });

    expect(port.post).toHaveBeenCalledWith('/memories/f1/restore');
    expect(port.refetchOutcome[FORGOTTEN]).toHaveBeenCalledTimes(1);
    expect(port.refetchOutcome[SETTINGS]).not.toHaveBeenCalled();
  });

  it('never turns a done restore into a failed one when the re-read fails', async () => {
    port.post.mockResolvedValue({ id: 'f1' });
    port.refetchOutcome[FORGOTTEN].mockResolvedValue('failed');
    const { result } = setup();

    await act(async () => {
      await expect(result.current.restore('f1')).resolves.toBeUndefined();
    });
  });

  it('reads nothing again when the restore itself is refused', async () => {
    port.post.mockRejectedValue(new Error('404'));
    const { result } = setup();

    await expect(
      act(async () => {
        await result.current.restore('gone');
      })
    ).rejects.toThrow('404');
    expect(port.refetchOutcome[FORGOTTEN]).not.toHaveBeenCalled();
  });

  it('retries a failed read of the settings on request', async () => {
    const { result } = setup();

    act(() => result.current.retry());

    await waitFor(() => expect(port.refetchOutcome[SETTINGS]).toHaveBeenCalledTimes(1));
  });
});
