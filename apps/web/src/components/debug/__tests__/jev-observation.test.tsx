import { act, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { apiClient, ApiError } from '@/lib/api-client';
import type { JevCallTrace } from '@/types/jev';
import { JevObservation } from '../JevObservation';
import { useJevObservation } from '../hooks/useJevObservation';
import { acceptLiveJev, emptyLiveJev, visibleJevCalls } from '../jev-live';
import { OBSERVATION_MAX_BYTES, OBSERVATION_MAX_EVENTS } from '../state';

function nativeCall(index: number, input = `input-${index + 1}`): JevCallTrace {
  return {
    id: `00000000-0000-4000-8000-${String(index + 1).padStart(12, '0')}`,
    run_id: 'one-run',
    caller: 'event_category',
    usage: 'event_classification',
    started_at: '2026-12-04T12:00:00Z',
    requested_model: 'jev',
    reported_model: null,
    duration_ms: 5,
    context: { text: input, original_characters: input.length, omitted_characters: 0 },
    response: null,
    outcome: 'pending',
    status_code: null,
    action: 'pending',
    action_target: null,
    input_tokens: null,
    output_tokens: null,
    cost_eur: null,
  };
}

const bytesOf = (call: JevCallTrace) => new TextEncoder().encode(JSON.stringify(call)).length;

it('retains a settled call when delayed history or an earlier live stage arrives', () => {
  const start = nativeCall(1);
  const answered = { ...start, outcome: 'success' };
  const settled = { ...answered, action: 'selected' as const, action_target: 'chosen' };
  const sibling = { ...nativeCall(2), started_at: '2026-12-04T13:00:00Z' };
  const live = acceptLiveJev(emptyLiveJev, answered, bytesOf(answered));
  expect(visibleJevCalls([settled, sibling], live)).toEqual([sibling, settled]);
  const final = acceptLiveJev(live, settled, bytesOf(settled));
  expect(acceptLiveJev(final, answered, bytesOf(answered))).toBe(final);
  expect(final.bytes).toBe(bytesOf(settled));
  expect(visibleJevCalls([start], final)).toEqual([settled]);
});

it.each([false, true])(
  'reports exactly what is evicted at the byte or count bound (large inputs: %s)',
  large => {
    const input = large ? 'é'.repeat(4096) : '';
    const first = nativeCall(0, input);
    const bytes = bytesOf(first);
    const limit = Math.min(OBSERVATION_MAX_EVENTS, Math.floor(OBSERVATION_MAX_BYTES / bytes));
    let live = emptyLiveJev;
    for (let i = 0; i < limit + 2; i++) {
      const call = nativeCall(i, input);
      live = acceptLiveJev(live, call, bytesOf(call));
    }
    expect(live.entries.size).toBe(limit);
    expect(live.bytes).toBe(bytes * limit);
    expect(live.evicted).toBe(2);
    expect(live.dropped).toBe(0);
    expect(live.entries.has(first.id)).toBe(false);
    expect(live.entries.has(nativeCall(limit + 1).id)).toBe(true);
  }
);

/** The discussion the panel shows: its JEV view is the only one read. */
const SCOPE = {
  conversation_id: '00000000-0000-4000-8000-000000000002',
  conversation_revision: 1,
};

function VisibleNative({ selected = true }: { selected?: boolean }) {
  const observation = useJevObservation(SCOPE);
  return selected ? (
    <>
      <JevObservation observation={observation} />
      <output aria-label="Missing native observations">{observation.live.dropped}</output>
    </>
  ) : null;
}

afterEach(() => vi.restoreAllMocks());
it('activates native capture separately and starts its history reads only after attachment', async () => {
  const post = vi.spyOn(apiClient, 'post').mockResolvedValue({
    id: '00000000-0000-4000-8000-000000000001',
    token: 'nonce',
    ...SCOPE,
    lease_ms: 15000,
    renew_ms: 5000,
    event_bytes: 32768,
  });
  const get = vi
    .spyOn(apiClient, 'get')
    .mockResolvedValue({ calls: [], limit: 30, retention_seconds: 3600 });
  const close = vi.spyOn(apiClient, 'delete').mockResolvedValue({});
  let push: (chunk: Uint8Array) => void = () => {};
  const cancelled = vi.fn();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      push = chunk => controller.enqueue(chunk);
    },
    cancel: cancelled,
  });
  const attach = vi.spyOn(apiClient, 'getResponse').mockResolvedValue(new Response(body));
  const view = render(<VisibleNative selected={false} />);
  await waitFor(() => expect(attach).toHaveBeenCalledOnce());
  // The JEV view is reserved for the discussion shown, never for the whole account.
  expect(post.mock.calls[0][1]).toEqual(expect.objectContaining({ kind: 'jev', ...SCOPE }));
  expect(get).not.toHaveBeenCalled();
  await act(async () => push(new TextEncoder().encode('event: attached\ndata: {}\n\n')));
  await waitFor(() => expect(get).toHaveBeenCalledOnce());
  expect(get.mock.calls[0][1]).toEqual(expect.objectContaining({ params: SCOPE }));
  const calls = Array.from({ length: 35 }, (_, index) => nativeCall(index));
  const live = [
    ...calls,
    { ...calls[0], action: 'selected', outcome: 'success', action_target: 'chosen-first' },
    calls[0],
  ];
  await act(async () =>
    push(
      new TextEncoder().encode(
        live.map(call => `event: jev_call\ndata: ${JSON.stringify(call)}\n\n`).join('')
      )
    )
  );
  view.rerender(<VisibleNative />);
  expect(screen.getAllByRole('article')).toHaveLength(35);
  expect(screen.getByText('chosen-first')).toBeInTheDocument();
  await act(async () =>
    push(
      new TextEncoder().encode('event: gap\ndata: {"dropped":7}\n\nevent: jev_call\ndata: {}\n\n')
    )
  );
  expect(screen.getAllByRole('article')).toHaveLength(35);
  expect(screen.getByRole('status', { name: 'Missing native observations' })).toHaveTextContent(
    /^8$/
  );
  expect(post).toHaveBeenCalledOnce();
  expect(get).toHaveBeenCalledOnce();
  const refresh = screen.getByRole('button', { name: /refresh/i });
  get.mockRejectedValueOnce(new ApiError('history unavailable', 503));
  await act(async () => refresh.click());
  expect(screen.getByRole('alert')).toBeVisible();
  expect(screen.getAllByRole('article')).toHaveLength(35);
  await act(async () =>
    push(new TextEncoder().encode(`event: jev_call\ndata: ${JSON.stringify(nativeCall(35))}\n\n`))
  );
  expect(screen.getAllByRole('article')).toHaveLength(36);
  await act(async () => refresh.click());
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  expect(screen.getAllByRole('article')).toHaveLength(36);

  get.mockRejectedValueOnce(new ApiError('permission revoked', 403));
  await act(async () => refresh.click());
  await waitFor(() => expect(cancelled).toHaveBeenCalledOnce());
  expect(screen.queryAllByRole('article')).toHaveLength(0);
  expect(screen.getByRole('status', { name: 'Missing native observations' })).toHaveTextContent(
    /^0$/
  );
  attach.mockResolvedValueOnce(
    new Response(
      new ReadableStream<Uint8Array>({
        start(controller) {
          controller.enqueue(new TextEncoder().encode('event: attached\ndata: {}\n\n'));
        },
      })
    )
  );
  await act(async () => screen.getByRole('button', { name: /retry/i }).click());
  await screen.findByText('chat.debug_panel.jev.empty');
  expect(screen.queryAllByRole('article')).toHaveLength(0);
  const signal = get.mock.calls.at(-1)?.[1]?.signal;
  view.unmount();
  await waitFor(() => expect(close).toHaveBeenCalledTimes(2));
  expect(signal?.aborted).toBe(true);
  expect(cancelled).toHaveBeenCalledOnce();
});
