import { act, renderHook } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { useTrainingCommand } from '../useTrainingCommand';
import type { TrainingReceipt } from '@/types/training';

describe('free training commands', () => {
  it('keeps an unacknowledged command uncertain and retries that same operation explicitly', async () => {
    const receipt: TrainingReceipt = {
      resource_id: 'source',
      revision: 1,
      command_id: 'command',
      replayed: false,
      execution_id: null,
      checkpoint_id: null,
    };
    const command = vi
      .fn<Parameters<ReturnType<typeof useTrainingCommand>['run']>[0]>()
      .mockResolvedValueOnce(undefined)
      .mockResolvedValueOnce(receipt);
    const acknowledge = vi.fn();
    const refresh = vi.fn().mockResolvedValue(undefined);
    const hook = renderHook(() => useTrainingCommand('owner', refresh));
    await act(() => hook.result.current.run(command, acknowledge));
    expect(hook.result.current.status).toBe('uncertain');
    const other = vi.fn();
    await act(() => hook.result.current.run(other));
    expect(other).not.toHaveBeenCalled();
    await act(() => hook.result.current.retry());
    expect(command).toHaveBeenCalledTimes(2);
    expect(acknowledge).toHaveBeenCalledExactlyOnceWith(receipt);
    expect(hook.result.current.status).toBe('idle');
  });
});
