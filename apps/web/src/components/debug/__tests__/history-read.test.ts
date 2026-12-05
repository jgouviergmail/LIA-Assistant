import { afterEach, expect, it, vi } from 'vitest';
import { apiClient } from '@/lib/api-client';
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
  for (let i = 0; i < 20; i++) await Promise.resolve();
};
const section = { total: 0, rows: [], truncated: false };
const facts = {
  schema_version: 1,
  run_id: 'run',
  read_at: '2026-12-03T10:00:00Z',
  billing: null,
  invocations: section,
  calls: section,
  decisions: section,
  actions: section,
  consultations: section,
};
afterEach(() => vi.restoreAllMocks());

function viewer() {
  vi.spyOn(apiClient, 'post').mockResolvedValue(reservation);
  vi.spyOn(apiClient, 'delete').mockResolvedValue({});
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(new TextEncoder().encode('event: attached\ndata: {}\n\n'));
    },
  });
  const read = vi.spyOn(apiClient, 'getResponse').mockResolvedValueOnce(new Response(stream));
  return { session: startObservation(scope, vi.fn()), read };
}

it('reads only on demand with its private lease, and refuses after closure', async () => {
  const { session, read } = viewer();
  await tick();
  expect(read).toHaveBeenCalledTimes(1);
  read.mockResolvedValueOnce(Response.json(facts));
  expect(await session.readRun('run', new AbortController().signal)).toEqual(facts);
  expect(read.mock.calls[1][1]?.headers).toEqual({ 'X-LIA-Debug-Observation': reservation.token });
  session.stop();
  await session.done;
  await expect(session.readRun('run', new AbortController().signal)).rejects.toThrow();
  expect(read).toHaveBeenCalledTimes(2);
});

it('cancels a late response without decoding or publishing its facts', async () => {
  const { session, read } = viewer();
  await tick();
  let answer: (response: Response) => void = () => {};
  read.mockReturnValueOnce(
    new Promise(resolve => {
      answer = resolve;
    })
  );
  const pending = session.readRun('run', new AbortController().signal);
  const rejected = expect(pending).rejects.toThrow();
  session.stop();
  const cancelled = vi.fn();
  const response = new Response(new ReadableStream({ cancel: cancelled }));
  const parse = vi.spyOn(response, 'json');
  answer(response);
  await rejected;
  await session.done;
  expect(cancelled).toHaveBeenCalledOnce();
  expect(parse).not.toHaveBeenCalled();
});

it('rejects another run and bounds the history response before JSON parsing', async () => {
  const { session, read } = viewer();
  await tick();
  read.mockResolvedValueOnce(Response.json({ ...facts, run_id: 'another' }));
  await expect(session.readRun('run', new AbortController().signal)).rejects.toThrow();
  read.mockResolvedValueOnce(new Response(' '.repeat(1024 * 1024 + 1)));
  await expect(session.readRun('run', new AbortController().signal)).rejects.toThrow();
  session.stop();
  await session.done;
});
