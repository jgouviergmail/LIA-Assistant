/**
 * useExchangeHistory — the exchange history behind the memory screen (ADR-416).
 * Component tests mock it out, so its contract lives here: the route each act
 * targets, every answer read through its schema where it arrives, and a screen that
 * shows the API's own answer after a switch, a new count or an erasure.
 */

import { useEffect } from 'react';
import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { AnswerRefused } from '@/lib/server-answer';
import type { ExchangeHistory } from '@/lib/memories/exchange-history';
import type { z } from '@/lib/zod';

const HISTORY = '/exchange-history';
const SETTINGS = '/exchange-history/settings';

const port = vi.hoisted(() => ({
  answers: {} as Record<string, unknown>,
  acceptData: vi.fn(),
  refetchOutcome: vi.fn(),
  patch: vi.fn(),
  remove: vi.fn(),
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
      }
    ) {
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
        refetchOutcome: port.refetchOutcome,
        acceptData: port.acceptData,
        acceptUpdate: vi.fn(),
        setData: vi.fn(),
      };
    },
  };
});
vi.mock('@/hooks/useApiMutation', () => ({
  useApiMutation: ({ method }: { method: string }) => ({
    mutate: method === 'PATCH' ? port.patch : port.remove,
    loading: false,
  }),
}));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 'owned-account' } }) }));

import { useExchangeHistory } from '../useExchangeHistory';

/** What `GET /exchange-history/settings` answers, as the API sends it. */
function history(over: Partial<ExchangeHistory> = {}): ExchangeHistory {
  return {
    enabled: true,
    retention_days: 90,
    retention_days_min: 1,
    retention_days_max: 36500,
    search_min_chars: 2,
    search_max_chars: 200,
    total: 134,
    ...over,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  port.answers = { [SETTINGS]: history() };
  port.acceptData.mockReturnValue(true);
  port.refetchOutcome.mockResolvedValue('read');
});

describe('useExchangeHistory — reading', () => {
  it('reads the settings through their schema', async () => {
    const { result } = renderHook(() => useExchangeHistory());

    await waitFor(() => expect(result.current.history).toEqual(history()));
    expect(result.current.failed).toBe(false);
  });

  it('holds an answer its schema refuses as a failed read with nothing to show', async () => {
    port.answers[SETTINGS] = { ...history(), total: '134' };
    const { result } = renderHook(() => useExchangeHistory());

    await waitFor(() => expect(result.current.failed).toBe(true));
    expect(result.current.history).toBeUndefined();
  });

  it('reads again on a retry, and a retry that fails throws nothing at its caller', async () => {
    port.refetchOutcome.mockResolvedValue('failed');
    const { result } = renderHook(() => useExchangeHistory());

    act(() => result.current.retry());

    await waitFor(() => expect(port.refetchOutcome).toHaveBeenCalledTimes(1));
  });
});

describe('useExchangeHistory — what the person decides', () => {
  it('switches the history and shows the settings the API answered', async () => {
    const answered = history({ enabled: false });
    port.patch.mockResolvedValue(answered);
    const { result } = renderHook(() => useExchangeHistory());

    await act(async () => {
      await result.current.setEnabled(false);
    });

    expect(port.patch).toHaveBeenCalledWith(SETTINGS, { enabled: false });
    expect(port.acceptData).toHaveBeenCalledWith(answered);
  });

  it('writes the count of days alone and shows the settings the API answered', async () => {
    const answered = history({ retention_days: 30 });
    port.patch.mockResolvedValue(answered);
    const { result } = renderHook(() => useExchangeHistory());

    await act(async () => {
      await result.current.setRetentionDays(30);
    });

    expect(port.patch).toHaveBeenCalledWith(SETTINGS, { retention_days: 30 });
    expect(port.acceptData).toHaveBeenCalledWith(answered);
  });

  it('erases through the history own route and shows the total the API answered', async () => {
    const answered = history({ total: 0 });
    port.remove.mockResolvedValue(answered);
    const { result } = renderHook(() => useExchangeHistory());

    await act(async () => {
      await result.current.erase();
    });

    expect(port.remove).toHaveBeenCalledWith(HISTORY);
    expect(port.acceptData).toHaveBeenCalledWith(answered);
  });

  it('refuses an answer it cannot read, and shows nothing of it', async () => {
    port.remove.mockResolvedValue({ erased: 134 });
    const { result } = renderHook(() => useExchangeHistory());

    await expect(
      act(async () => {
        await result.current.erase();
      })
    ).rejects.toBeInstanceOf(AnswerRefused);
    expect(port.acceptData).not.toHaveBeenCalled();
  });

  it('lets a refused write reach its caller', async () => {
    port.patch.mockRejectedValue(new Error('422'));
    const { result } = renderHook(() => useExchangeHistory());

    await expect(
      act(async () => {
        await result.current.setRetentionDays(0);
      })
    ).rejects.toThrow('422');
    expect(port.acceptData).not.toHaveBeenCalled();
  });
});
