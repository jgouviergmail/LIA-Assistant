import { afterEach, describe, expect, it, vi } from 'vitest';
import { apiClient, ApiError } from '@/lib/api-client';
import { startObservation } from '../transport';

const scope = { conversation_id: '00000000-0000-4000-8000-000000000001', conversation_revision: 1 };
const reservation = {
  ...scope,
  id: '00000000-0000-4000-8000-000000000002',
  token: 'private-nonce',
  lease_ms: 15000,
  renew_ms: 5000,
  event_bytes: 32768,
};
const tick = async () => {
  for (let i = 0; i < 10; i++) await Promise.resolve();
};

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe('owned debug transport', () => {
  it('isolates malformed JSON frames and continues with subsequent valid observations', async () => {
    vi.spyOn(apiClient, 'post').mockResolvedValue(reservation);
    vi.spyOn(apiClient, 'delete').mockResolvedValue({});
    vi.spyOn(apiClient, 'getResponse').mockResolvedValue(
      new Response(
        'event: attached\ndata: {}\n\nevent: observation\ndata: {broken\n\nevent: gap\ndata: {"dropped":3}\n\n'
      )
    );
    const notify = vi.fn();
    await startObservation(scope, notify).done;
    expect(notify).toHaveBeenCalledWith({ type: 'gap', count: 1 });
    expect(notify).toHaveBeenCalledWith({ type: 'gap', count: 3 });
  });
  it('a StrictMode discarded mount performs no request or callback', async () => {
    const post = vi.spyOn(apiClient, 'post');
    const notify = vi.fn();
    const session = startObservation(scope, notify);
    session.stop();
    await session.done;
    expect(post).not.toHaveBeenCalled();
    expect(notify).not.toHaveBeenCalled();
  });

  it('does not parse or attach a reservation received after close', async () => {
    let resolve: (value: unknown) => void = () => {};
    vi.spyOn(apiClient, 'post').mockReturnValue(
      new Promise(done => {
        resolve = done;
      })
    );
    const attach = vi.spyOn(apiClient, 'getResponse');
    const notify = vi.fn();
    const session = startObservation(scope, notify);
    await tick();
    session.stop();
    const read = vi.fn(() => {
      throw new Error('must not inspect late data');
    });
    resolve(Object.defineProperty({}, 'id', { get: read }));
    await session.done;
    expect(read).not.toHaveBeenCalled();
    expect(attach).not.toHaveBeenCalled();
    expect(notify).not.toHaveBeenCalled();
  });

  it('owns renewal, cancels the reader and closes exactly its viewer', async () => {
    vi.useFakeTimers();
    vi.spyOn(apiClient, 'post').mockResolvedValue(reservation);
    const renew = vi.spyOn(apiClient, 'patch').mockResolvedValue({ phase: 'active' });
    const close = vi.spyOn(apiClient, 'delete').mockResolvedValue({ phase: 'closed' });
    const cancelled = vi.fn();
    let stream: ReadableStreamDefaultController<Uint8Array>;
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        stream = controller;
      },
      cancel: cancelled,
    });
    vi.spyOn(apiClient, 'getResponse').mockResolvedValue(new Response(body));
    const notify = vi.fn();
    const session = startObservation(scope, notify);
    await tick();
    stream!.enqueue(new TextEncoder().encode('event: attached\ndata: {"partial":true}\n\n'));
    await tick();
    await vi.advanceTimersByTimeAsync(5000);
    expect(renew).toHaveBeenCalledTimes(1);
    expect(renew.mock.calls[0][1]).toEqual({ sequence: 2 });
    session.stop();
    await session.done;
    const observed = notify.mock.calls.length;
    await vi.advanceTimersByTimeAsync(100000);
    expect(notify).toHaveBeenCalledTimes(observed);
    expect(renew).toHaveBeenCalledTimes(1);
    expect(cancelled).toHaveBeenCalledTimes(1);
    expect(close).toHaveBeenCalledTimes(1);
    expect(close.mock.calls[0][0]).toBe(`/debug/observations/${reservation.id}`);
    expect(vi.getTimerCount()).toBe(0);
  });

  it('closes on an oversized frame instead of allocating an unbounded replay', async () => {
    vi.spyOn(apiClient, 'post').mockResolvedValue(reservation);
    const close = vi.spyOn(apiClient, 'delete').mockResolvedValue({});
    vi.spyOn(apiClient, 'getResponse').mockResolvedValue(
      new Response('data: ' + 'x'.repeat(40000))
    );
    const notify = vi.fn();
    const session = startObservation(scope, notify);
    await session.done;
    expect(notify).toHaveBeenLastCalledWith({ type: 'status', status: 'unavailable' });
    expect(close).toHaveBeenCalledOnce();
  });

  it('cancels a stream whose HTTP response arrives after the viewer has closed', async () => {
    vi.spyOn(apiClient, 'post').mockResolvedValue(reservation);
    const close = vi.spyOn(apiClient, 'delete').mockResolvedValue({});
    let resolve: (value: Response) => void = () => {};
    vi.spyOn(apiClient, 'getResponse').mockReturnValue(
      new Promise(done => {
        resolve = done;
      })
    );
    const cancelled = vi.fn();
    const notify = vi.fn();
    const viewer = startObservation(scope, notify);
    await tick();
    viewer.stop();
    resolve(new Response(new ReadableStream({ cancel: cancelled })));
    await viewer.done;
    expect(cancelled).toHaveBeenCalledOnce();
    expect(close).toHaveBeenCalledOnce();
    expect(notify).not.toHaveBeenCalled();
  });

  it('a renewal denied by the server retires the viewer and withdraws its displayed facts', async () => {
    vi.useFakeTimers();
    vi.spyOn(apiClient, 'post').mockResolvedValue(reservation);
    vi.spyOn(apiClient, 'patch').mockRejectedValue(new ApiError('denied', 403));
    vi.spyOn(apiClient, 'delete').mockResolvedValue({});
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(new TextEncoder().encode('event: attached\ndata: {}\n\n'));
      },
    });
    vi.spyOn(apiClient, 'getResponse').mockResolvedValue(new Response(body));
    const notify = vi.fn();
    const viewer = startObservation(scope, notify);
    await tick();
    await vi.advanceTimersByTimeAsync(5000);
    await viewer.done;
    expect(notify).toHaveBeenLastCalledWith({
      type: 'status',
      status: 'unavailable',
      revoked: true,
    });
    expect(vi.getTimerCount()).toBe(0);
  });
});
