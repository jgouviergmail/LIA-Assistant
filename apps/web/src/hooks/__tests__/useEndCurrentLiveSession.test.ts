/**
 * « End this session » (one voice session at a time, owner rule 2026-12-16): the
 * refused page ends the session the account holds elsewhere, then says so.
 */
import { act, renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { mutateSpy } from '@/__tests__/api-mocks';
import { ApiError } from '@/lib/api-client';

const { useApiMutation, toast } = vi.hoisted(() => ({
  useApiMutation: vi.fn(),
  toast: { success: vi.fn(), error: vi.fn() },
}));
vi.mock('@/hooks/useApiMutation', () => ({ useApiMutation }));
vi.mock('sonner', () => ({ toast }));
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
const deployment = vi.hoisted(() => ({ liveEnabled: true }));
vi.mock('@/hooks/useAppConfig', () => ({
  useAppConfig: () => ({ config: { features: { live_enabled: deployment.liveEnabled } } }),
}));

import { useEndCurrentLiveSession } from '@/hooks/useEndCurrentLiveSession';

function withMutation(mutate: ReturnType<typeof mutateSpy>) {
  useApiMutation.mockReturnValue({
    mutate,
    loading: false,
    error: null,
    reset: vi.fn(),
    data: null,
  });
}

beforeEach(() => {
  deployment.liveEnabled = true;
  useApiMutation.mockReset();
  toast.success.mockReset();
  toast.error.mockReset();
});

describe('useEndCurrentLiveSession', () => {
  it('ends the session the account holds and says a new one can start', async () => {
    const mutate = mutateSpy();
    withMutation(mutate);
    const { result } = renderHook(() => useEndCurrentLiveSession());

    await act(() => result.current());

    expect(useApiMutation).toHaveBeenCalledWith(expect.objectContaining({ method: 'POST' }));
    expect(mutate).toHaveBeenCalledWith('/live/sessions/current/end');
    expect(toast.success).toHaveBeenCalledWith('live.end_current.done');
    expect(toast.error).not.toHaveBeenCalled();
  });

  it('reads a session already gone as ended', async () => {
    const mutate = mutateSpy();
    mutate.mockRejectedValue(
      new ApiError('gone', 404, { detail: { code: 'session_not_found', message: 'gone' } })
    );
    withMutation(mutate);
    const { result } = renderHook(() => useEndCurrentLiveSession());

    await act(() => result.current());

    expect(toast.success).toHaveBeenCalledWith('live.end_current.done');
  });

  it('asks nothing of a live mode the operator switched off, and says so', async () => {
    deployment.liveEnabled = false;
    const mutate = mutateSpy();
    withMutation(mutate);
    const { result } = renderHook(() => useEndCurrentLiveSession());

    await act(() => result.current());

    expect(mutate).not.toHaveBeenCalled();
    expect(toast.error).toHaveBeenCalledWith('live.end_current.failed');
  });

  it('says when the session could not be ended', async () => {
    const mutate = mutateSpy();
    mutate.mockRejectedValue(new ApiError('down', 503, { detail: 'down' }));
    withMutation(mutate);
    const { result } = renderHook(() => useEndCurrentLiveSession());

    await act(() => result.current());

    expect(toast.error).toHaveBeenCalledWith('live.end_current.failed');
    expect(toast.success).not.toHaveBeenCalled();
  });
});
