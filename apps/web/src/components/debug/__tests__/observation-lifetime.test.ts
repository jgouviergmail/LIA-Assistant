import { act, renderHook } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { useDebugObservation } from '../hooks/useDebugObservation';
import type { ObservationNotice } from '../transport';
import { ObservationEventSchema } from '../contract';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { DEBUG_METRICS_HISTORY_KEY } from '@/lib/constants';
import { conversationScopeKey } from '@/lib/conversation-selection';

const source = vi.hoisted(() => ({ start: vi.fn(), stop: vi.fn() }));
vi.mock('../transport', () => ({ startObservation: source.start }));
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  sessionStorage.clear();
  source.start.mockReset();
  source.stop.mockReset();
});

it('can reopen the last observed event after an immediate close and never writes while hidden', async () => {
  vi.useFakeTimers();
  const first = ObservationEventSchema.parse(
    JSON.parse(readFileSync(resolve('../api/tests/fixtures/debug_observation.json'), 'utf8'))[0]
  );
  let notice: (value: ObservationNotice) => void = () => {};
  source.start.mockImplementation((_scope, emit: typeof notice) => {
    notice = emit;
    return { stop: source.stop, done: Promise.resolve() };
  });
  const write = vi.spyOn(Storage.prototype, 'setItem');
  const read = vi.spyOn(Storage.prototype, 'getItem');
  const hook = renderHook(() => useDebugObservation('owner', first));
  expect(read).not.toHaveBeenCalled(); // Eligibility is not a server authorization to read history.
  act(() => notice({ type: 'status', status: 'observing' }));
  expect(read.mock.calls.map(call => call[0])).toEqual([
    `${DEBUG_METRICS_HISTORY_KEY}.v1.${conversationScopeKey('owner', first)}`,
    `${DEBUG_METRICS_HISTORY_KEY}.${conversationScopeKey('owner', first)}`,
  ]);
  act(() => notice({ type: 'event', event: first }));
  const writesWhileVisible = write.mock.calls.length;
  hook.unmount();
  await vi.advanceTimersByTimeAsync(10000);
  expect(write).toHaveBeenCalledTimes(writesWhileVisible);
  expect(source.stop).toHaveBeenCalledOnce();
  expect(vi.getTimerCount()).toBe(0);
  const reopened = renderHook(() => useDebugObservation('owner', first));
  act(() => notice({ type: 'status', status: 'observing' }));
  expect(reopened.result.current.state.events.map(event => event.event_id)).toEqual([
    first.event_id,
  ]);
  reopened.unmount();
});
