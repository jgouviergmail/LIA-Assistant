/** Paid work is explicit, independently cancellable and never repeated by recovery. */
import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useFocusCoach } from '../useFocusCoach';
import { EMPTY_FOCUS_CONTENT, type FocusAttempt, type FocusInterval } from '@/types/focus';

vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));
const interval: FocusInterval = {
  duration: null,
  created_at: '2026-11-16T11:59:00Z',
  id: 'interval',
  session: { id: 'interval', title: '' },
  revision: 1,
  saved: false,
  phase: 'active',
  reason: null,
  duration_seconds: 1500,
  started_at: '2026-11-16T12:00:00Z',
  deadline_at: '2026-11-16T12:25:00Z',
  paused_at: null,
  ended_at: null,
  expires_at: '2026-11-17T12:25:00Z',
  ticket_id: null,
  content: EMPTY_FOCUS_CONTENT,
};
const attempt: FocusAttempt = {
  id: 'attempt',
  interval_id: interval.id,
  purpose: 'help',
  run_id: 'focus_test',
  phase: 'closed',
  outcome: 'answered',
  revoked: false,
  usage_state: 'available',
  decision_available: true,
  cost_eur: 0,
  answer: { suggestion: 'Try a smaller step.', next_step: 'Read one paragraph.' },
  expires_at: interval.expires_at,
};
const fields = {
  purpose: 'help' as const,
  selected_text: 'Fictional task',
  consent: true,
  ticket_id: null,
  ticket_digest: null,
};

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe('Focus coaching transport', () => {
  it('recovers an uncertain paid request by reading its receipt, never by another POST', async () => {
    const calls: { method: string; url: string }[] = [];
    let command = '';
    const fetch = vi.fn<typeof globalThis.fetch>().mockImplementation(async (input, init) => {
      calls.push({ method: init?.method ?? 'GET', url: String(input) });
      if (init?.method === 'POST') {
        const body = JSON.parse(String(init.body));
        command = body.command_id;
        expect(body.wait_seconds).toBe(80);
        throw new TypeError('Connection lost after dispatch');
      }
      return Response.json(attempt);
    });
    vi.stubGlobal('fetch', fetch);
    const refresh = vi.fn(async () => {});
    const hook = renderHook(() => useFocusCoach('owner', 80, refresh));
    await act(async () => {
      expect(await hook.result.current.ask(interval, fields)).toBe(false);
    });
    expect(hook.result.current.coachStatus).toBe('uncertain');
    await act(async () => {
      expect(await hook.result.current.recoverCoach()).toBe(true);
    });
    expect(calls.map(call => call.method)).toEqual(['POST', 'GET']);
    expect(calls[1].url).toContain(`/focus/attempt-requests/${command}`);
    expect(hook.result.current.coachStatus).toBe('idle');
    hook.unmount();
  });

  it('aborts on account lifetime end and ignores a late answer from that account', async () => {
    const answer = Promise.withResolvers<Response>();
    let signal: AbortSignal | null | undefined;
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof globalThis.fetch>().mockImplementation((_input, init) => {
        signal = init?.signal;
        return answer.promise;
      })
    );
    const refresh = vi.fn(async () => {});
    const hook = renderHook(() => useFocusCoach('old-owner', 80, refresh));
    let pending: Promise<boolean> | undefined;
    act(() => {
      pending = hook.result.current.ask(interval, fields);
    });
    await waitFor(() => expect(hook.result.current.coachStatus).toBe('busy'));
    hook.unmount();
    expect(signal?.aborted).toBe(true);
    answer.resolve(Response.json(attempt));
    expect(await pending).toBe(false);
    expect(refresh).not.toHaveBeenCalled();
  });
});
