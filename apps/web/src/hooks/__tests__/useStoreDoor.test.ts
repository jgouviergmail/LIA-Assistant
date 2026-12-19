import { act, renderHook } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { remove } = vi.hoisted(() => ({ remove: vi.fn() }));
vi.mock('@/lib/api-client', async importOriginal => {
  const original = await importOriginal<typeof import('@/lib/api-client')>();
  return { ...original, default: { delete: remove } };
});
import { ApiError } from '@/lib/api-client';
import { useStoreDoor } from '../useStoreDoor';

beforeEach(() => vi.resetAllMocks());

describe('a door of the learning store', () => {
  it('answers a bodiless success as done, never as a failure', async () => {
    remove.mockResolvedValueOnce(undefined);
    const reread = vi.fn().mockResolvedValue(undefined);
    const { result } = renderHook(() =>
      useStoreDoor<{ revision: number }, void>('DELETE', 'Probe', reread)
    );

    let answer: Awaited<ReturnType<typeof result.current.send>> = { ok: false };
    await act(async () => {
      answer = await result.current.send('/language/notebook/e1', { revision: 2 });
    });

    expect(answer.ok).toBe(true);
    expect(result.current.refusal).toBeNull();
    expect(reread).toHaveBeenCalledOnce();
  });

  it('keeps a refusal to say, never throws it, and reads again all the same', async () => {
    const refused = new ApiError('gone', 404, {
      detail: { error_code: 'language_entry_unavailable' },
    });
    remove.mockRejectedValueOnce(refused);
    const reread = vi.fn().mockResolvedValue(undefined);
    const { result } = renderHook(() =>
      useStoreDoor<{ revision: number }, void>('DELETE', 'Probe', reread)
    );

    let answer: Awaited<ReturnType<typeof result.current.send>> = { ok: true, value: undefined };
    await act(async () => {
      answer = await result.current.send('/language/notebook/e1', { revision: 2 });
    });

    expect(answer.ok).toBe(false);
    expect(result.current.refusal).toBe(refused);
    expect(reread).toHaveBeenCalledOnce();
  });
});
