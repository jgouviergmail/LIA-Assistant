import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useTrainingMailImport } from '../useTrainingMailImport';
import type { TrainingMailComposition, TrainingMailHandoff } from '@/types/training';

vi.mock('../useAuth', () => ({ useAuth: () => ({ user: { id: 'owner', is_active: true } }) }));
vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));
const source: TrainingMailComposition = {
  id: 'handoff',
  owner_id: 'owner',
  expires_at: '2026-11-17T12:01:00Z',
  server_now: '2026-11-17T12:00:00Z',
  poll_seconds: 3,
};
const ready: TrainingMailHandoff = { ...source, state: 'ready', body: 'Selected', draft_id: null };

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('temporary mail import authority', () => {
  it('uses server time, withdraws on expiry and never writes during polling', async () => {
    vi.useFakeTimers();
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(Response.json(ready));
    vi.stubGlobal('fetch', fetcher);
    const hook = renderHook(() => useTrainingMailImport({ ...source, poll_seconds: 120 }));
    expect(hook.result.current.canSave).toBe(false);
    await act(() => vi.advanceTimersByTimeAsync(1));
    expect(hook.result.current.canSave).toBe(true);
    await act(() => vi.advanceTimersByTimeAsync(61_000));
    expect(hook.result.current).toMatchObject({
      canSave: false,
      withdrawn: true,
      status: 'withdrawn',
    });
    expect(fetcher).toHaveBeenCalledOnce();
    expect(fetcher.mock.calls[0][1]?.method ?? 'GET').toBe('GET');
    hook.unmount();
  });

  it('withdraws a revoked source and keeps an unknown adoption unavailable', async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(Response.json(ready));
    vi.stubGlobal('fetch', fetcher);
    const hook = renderHook(() => useTrainingMailImport(source));
    await waitFor(() => expect(hook.result.current.canSave).toBe(true));
    fetcher.mockResolvedValue(Response.json({ ...ready, state: 'unknown', body: null }));
    await act(() => hook.result.current.refresh());
    expect(hook.result.current).toMatchObject({
      canSave: false,
      withdrawn: true,
      status: 'unknown',
    });
    hook.unmount();
    fetcher.mockResolvedValue(Response.json({ detail: 'Expired' }, { status: 410 }));
    const expired = renderHook(() => useTrainingMailImport(source));
    await waitFor(() => expect(expired.result.current.status).toBe('withdrawn'));
    expired.unmount();
  });
});
