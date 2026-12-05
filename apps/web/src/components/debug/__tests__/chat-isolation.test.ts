import { afterEach, describe, expect, it, vi } from 'vitest';
import { createInitialState } from '@/reducers/chat-reducer';
import { createSSEProcessor } from '@/lib/sse-handlers';
import { buildHandlerContext } from '@/lib/sse-handlers/__tests__/context-fixture';

afterEach(() => vi.restoreAllMocks());

describe('chat carries no diagnostic work', () => {
  it('initialization never hydrates diagnostic storage', () => {
    const read = vi.spyOn(Storage.prototype, 'getItem');
    const write = vi.spyOn(Storage.prototype, 'setItem');
    createInitialState();
    expect(read).not.toHaveBeenCalled();
    expect(write).not.toHaveBeenCalled();
  });
  it.each(['debug_metrics', 'debug_metrics_update'] as const)(
    'discards legacy %s without examining it',
    type => {
      const read = vi.fn(() => {
        throw new Error('Legacy payload must be inert');
      });
      const { context, dispatch } = buildHandlerContext();
      const chunk = {
        type,
        content: '',
        get metadata() {
          return read();
        },
      };
      createSSEProcessor().processSSEChunk(chunk, context);
      expect(read).not.toHaveBeenCalled();
      expect(dispatch).not.toHaveBeenCalled();
    }
  );
});
