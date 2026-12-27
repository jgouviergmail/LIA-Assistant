/**
 * What an account is told of the model that lives in it: whether one does — asked only where
 * the deployment has such accounts, and never claimed before the server says it — and the
 * notebook that model keeps.
 */

import { renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { get } = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: { get },
}));
vi.mock('@/lib/logger', () => ({
  logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));

import { ApiError } from '@/lib/api-client';
import { useLivedIn, useResidentNotebook } from '@/hooks/useResidentNotebook';

beforeEach(() => {
  vi.clearAllMocks();
});

describe('useLivedIn', () => {
  it('is what the server says of the account', async () => {
    get.mockResolvedValue({ lived_in: true });
    const { result } = renderHook(() => useLivedIn(true));
    expect(result.current).toBe(false);
    await waitFor(() => expect(result.current).toBe(true));
    expect(get.mock.calls.map(([asked]) => asked)).toEqual(['/residents/me']);
  });

  it('asks nothing where the deployment has no such accounts', async () => {
    get.mockResolvedValue({ lived_in: true });
    const { result } = renderHook(() => useLivedIn(false));
    await waitFor(() => expect(result.current).toBe(false));
    expect(get).not.toHaveBeenCalled();
  });

  it('says no more of a deployment that has them no longer', async () => {
    get.mockResolvedValue({ lived_in: true });
    const { result, rerender } = renderHook(mounted => useLivedIn(mounted), {
      initialProps: true,
    });
    await waitFor(() => expect(result.current).toBe(true));
    rerender(false);
    expect(result.current).toBe(false);
  });

  it('claims nothing when the server could not say', async () => {
    get.mockRejectedValue(new ApiError('boom', 500));
    const { result } = renderHook(() => useLivedIn(true));
    await waitFor(() => expect(get).toHaveBeenCalled());
    expect(result.current).toBe(false);
  });
});

describe('useResidentNotebook', () => {
  it('tells an account no model lives in any more from a notebook that could not be read', async () => {
    get.mockRejectedValue(new ApiError('Not Found', 404));
    const left = renderHook(() => useResidentNotebook());
    await waitFor(() => expect(left.result.current.absent).toBe(true));
    expect(left.result.current.failed).toBe(false);

    get.mockRejectedValue(new ApiError('boom', 500));
    const unread = renderHook(() => useResidentNotebook());
    await waitFor(() => expect(unread.result.current.failed).toBe(true));
    expect(unread.result.current.absent).toBe(false);
  });
});
