import { describe, expect, it, vi } from 'vitest';
import { NewsReadQueue } from '../reader-state';
import type { NewsStateView } from '@/types/news';

describe('News reading intent', () => {
  it('lets a deliberate unread win an in-flight automatic acknowledgement with the new CAS version', async () => {
    let finish: (value: NewsStateView) => void = () => {};
    const send = vi
      .fn<(read: boolean, version: number) => Promise<NewsStateView | undefined>>()
      .mockImplementationOnce(
        () =>
          new Promise(resolve => {
            finish = resolve;
          })
      )
      .mockResolvedValueOnce({ version: 3, read_revision_id: null, hidden: false });
    const state = new NewsReadQueue(false, 1, send, vi.fn());
    const running = state.presented();
    await state.choose(false);
    expect(send.mock.calls).toEqual([[true, 1]]);
    expect(state.snapshot.read).toBe(false);
    finish({ version: 2, read_revision_id: 'revision', hidden: false });
    await running;
    expect(send.mock.calls).toEqual([
      [true, 1],
      [false, 2],
    ]);
    await state.presented();
    expect(send).toHaveBeenCalledTimes(2);
    expect(state.snapshot).toEqual({ read: false, busy: false, failed: false });
    state.observe(false, 3);
    await state.presented();
    expect(send).toHaveBeenCalledTimes(2);
  });
  it('accepts a passive conflict recovery without losing manual intent', async () => {
    const send = vi
      .fn<(read: boolean, version: number) => Promise<NewsStateView | undefined>>()
      .mockResolvedValueOnce(undefined)
      .mockResolvedValueOnce({ version: 6, read_revision_id: null, hidden: false });
    const state = new NewsReadQueue(true, 1, send, vi.fn());
    await state.choose(false);
    state.observe(true, 5);
    await state.presented();
    expect(send).toHaveBeenCalledTimes(1);
    await state.choose(false);
    expect(send.mock.calls[1]).toEqual([false, 5]);
  });
  it('does not declare a failed state write saved and never loops after a refusal', async () => {
    const send = vi.fn().mockResolvedValue(undefined);
    const state = new NewsReadQueue(false, 7, send, vi.fn());
    await state.presented();
    await state.presented();
    expect(send).toHaveBeenCalledTimes(1);
    expect(state.snapshot).toEqual({ read: false, busy: false, failed: true });
  });
  it('drops pending work after the owned reader leaves', async () => {
    let finish: (value: NewsStateView) => void = () => {};
    const send = vi.fn(
      () =>
        new Promise<NewsStateView>(resolve => {
          finish = resolve;
        })
    );
    const state = new NewsReadQueue(false, 0, send, vi.fn());
    const running = state.presented();
    await state.choose(false);
    state.close();
    finish({ version: 1, read_revision_id: 'revision', hidden: false });
    await running;
    expect(send).toHaveBeenCalledTimes(1);
  });
});
