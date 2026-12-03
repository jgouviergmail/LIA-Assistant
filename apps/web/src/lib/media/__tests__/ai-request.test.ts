import { beforeEach, describe, expect, it, vi } from 'vitest';
import { webcrypto } from 'node:crypto';
import { MediaAiRequest } from '../ai-request';
import type { MediaAIReceipt, MediaAIMetadata } from '@/types/media-ai';

const metadata: MediaAIMetadata = {
  timeout_seconds: { tonight: 180, search: 180, why: 240, translate: 600 },
  poll_budget_seconds: 60,
};
function receipt(
  id: string,
  state: MediaAIReceipt<'why'>['state'] = 'succeeded'
): MediaAIReceipt<'why'> {
  return {
    request_id: id,
    operation: 'why',
    state,
    deadline: '2026-12-01T10:00:00Z',
    result_available: state === 'succeeded',
    result:
      state === 'succeeded'
        ? { answer: { brief: 'A grounded answer.' }, held: true, usage: null }
        : null,
    original_usage: null,
    cost_known: state === 'succeeded',
    response_origin: 'held',
    replayed: true,
    error_code: null,
  };
}
function fixture(account = 'a') {
  const read = vi.fn(async (id: string) => receipt(id));
  const meta = vi.fn(async () => metadata);
  const request = new MediaAiRequest(
    account,
    'why',
    { work: { kind: 'tv', tmdb_id: 42 } },
    { metadata: meta, read }
  );
  return { request, read, meta };
}
beforeEach(() => {
  sessionStorage.clear();
  vi.stubGlobal('crypto', webcrypto);
});

describe('one durable browser gesture', () => {
  it('works on a plain HTTP installation without subtle or randomUUID', async () => {
    vi.stubGlobal('crypto', { getRandomValues: webcrypto.getRandomValues.bind(webcrypto) });
    const { request } = fixture();
    const send = vi.fn(async (id: string) => receipt(id));
    await request.run(send);
    expect(send).toHaveBeenCalledTimes(1);
  });
  it('a click racing restoration cannot pay again when the original has finished', async () => {
    const original = fixture();
    await original.request.run(async id => receipt(id));
    const reopened = fixture();
    const send = vi.fn();
    await reopened.request.run(send);
    expect(send).not.toHaveBeenCalled();
    expect(reopened.request.result()?.answer.brief).toBe('A grounded answer.');
  });
  it('reserves synchronously and double activation sends once with the slot wait', async () => {
    const { request } = fixture();
    const send = vi.fn(async (id: string, timeout: number) => {
      expect(timeout).toBe(240000);
      return receipt(id);
    });
    const [a, b] = await Promise.all([request.run(send), request.run(send)]);
    expect(send).toHaveBeenCalledTimes(1);
    expect(a).toEqual(b);
    expect(sessionStorage.getItem(sessionStorage.key(0)!)).not.toContain('tmdb_id');
  });

  it('reopening and a page reload read the retained identity without a POST', async () => {
    const first = fixture();
    const send = vi.fn(async (id: string) => receipt(id, 'admitted'));
    await first.request.run(send);
    const reopened = fixture();
    await reopened.request.restore();
    expect(reopened.read).toHaveBeenCalledWith(send.mock.calls[0][0]);
    expect(reopened.request.snapshot().receipt?.state).toBe('succeeded');
    expect(send).toHaveBeenCalledTimes(1);
  });

  it('restores a search by tab after reload without storing its private words', async () => {
    const read = vi.fn(
      async (id: string): Promise<MediaAIReceipt<'search'>> => ({
        ...receipt(id),
        operation: 'search',
        result: {
          answer: { tab: 'stream', unmatched: 0, stream: null, tv: null, cinema: null },
          usage: null,
          held: true,
        },
      })
    );
    const reader = { metadata: async () => metadata, read };
    const original = new MediaAiRequest(
      'a',
      'search',
      { text: 'a very private query', tab: 'stream', country: 'FR' },
      reader
    );
    await original.run(read);
    read.mockClear();
    const reopened = new MediaAiRequest('a', 'search', { tab: 'stream', country: 'FR' }, reader);
    await reopened.restore();
    expect(read).toHaveBeenCalledTimes(1);
    expect(reopened.result()?.answer.tab).toBe('stream');
    expect(JSON.stringify(sessionStorage)).not.toContain('private');
    const otherTab = new MediaAiRequest('a', 'search', { tab: 'cinema', country: 'FR' }, reader);
    await otherTab.restore();
    expect(read).toHaveBeenCalledTimes(1);
  });

  it('a lost POST answer recovers only through GET, never a transport retry', async () => {
    const { request, read } = fixture();
    const send = vi.fn(async () => {
      throw new Error('lost connection');
    });
    await request.run(send);
    expect(send).toHaveBeenCalledTimes(1);
    expect(read).toHaveBeenCalledTimes(1);
    expect(request.snapshot().receipt?.state).toBe('succeeded');
  });

  it('a still admitted operation cannot be paid again by another click', async () => {
    const { request, read } = fixture();
    read.mockImplementation(async id => receipt(id, 'admitted'));
    const send = vi.fn(async (id: string) => receipt(id, 'admitted'));
    await request.run(send);
    await request.run(send);
    expect(send).toHaveBeenCalledTimes(1);
    expect(read).toHaveBeenCalledTimes(1);
    expect(request.disposable).toBe(false);
  });

  it('an explicit gesture after a terminal outcome gets a new identity and current wait', async () => {
    const { request, meta } = fixture();
    const send = vi.fn(async (id: string, timeout: number) => {
      expect(timeout).toBeGreaterThan(30000);
      return receipt(id);
    });
    await request.run(send);
    meta.mockResolvedValue({
      ...metadata,
      timeout_seconds: { ...metadata.timeout_seconds, why: 500 },
    });
    await request.run(send);
    expect(send.mock.calls[0][0]).not.toBe(send.mock.calls[1][0]);
    expect(send.mock.calls[1][1]).toBe(500000);
  });

  it('isolates accounts and does not invent a zero cost when both answers are lost', async () => {
    const first = fixture();
    first.read.mockRejectedValue(new Error('offline'));
    await first.request.run(async () => {
      throw new Error('offline');
    });
    expect(first.request.snapshot().error).toMatchObject({ reason: 'unknown' });
    expect(first.request.disposable).toBe(false);
    expect(first.request.snapshot().receipt).toBeNull();
    const second = fixture('b');
    await second.request.restore();
    expect(second.read).not.toHaveBeenCalled();
    expect(second.request.snapshot().receipt).toBeNull();
  });

  it('refuses before paying when metadata cannot be read', async () => {
    const { request, meta } = fixture();
    meta.mockRejectedValue(new Error('unavailable'));
    const send = vi.fn();
    await request.run(send);
    expect(send).not.toHaveBeenCalled();
    expect(request.snapshot().error).toBeTruthy();
  });

  it('refuses without an uncertain-cost claim when session storage cannot retain the gesture', async () => {
    const { request } = fixture();
    await request.restore();
    const write = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('Full', 'QuotaExceededError');
    });
    const send = vi.fn();
    try {
      await request.run(send);
      expect(send).not.toHaveBeenCalled();
      expect(request.snapshot().error).toMatchObject({ reason: 'storage' });
      expect(request.disposable).toBe(true);
    } finally {
      write.mockRestore();
    }
  });
});
