/** Private request lifetimes and explicit recovery through the real API hooks. */
import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useFocus } from '../useFocus';
import { EMPTY_FOCUS_CONTENT, type FocusWorkspace } from '@/types/focus';
import { focusInstant, remainingSeconds } from '@/lib/focus/clock';

vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));

const workspace = (): FocusWorkspace => ({
  server_now: '2026-11-16T12:00:00Z',
  can_create: true,
  can_coach: false,
  current: null,
  history_total: 0,
  history_offset: 0,
  history_limit: 20,
  intervals: [],
  outcomes: [],
  attempts: [],
  bounds: {
    duration_min: 300,
    duration_max: 5400,
    duration_default: 1500,
    coach_input_chars: 4000,
    coach_wait_seconds: 80,
    resume_seconds: 86400,
    intention_chars: 500,
    note_chars: 1000,
    saved_max: 200,
    poll_seconds: 15,
  },
});

function reads(input: RequestInfo | URL): Response {
  return Response.json(
    String(input).endsWith('/shared')
      ? { server_now: workspace().server_now, rhythms: [] }
      : workspace()
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe('Focus private lifetime', () => {
  it('a delayed grant from the previous account cannot create under a new cookie', async () => {
    const grant = Promise.withResolvers<Response>();
    const posts: string[] = [];
    const fetch = vi.fn<typeof globalThis.fetch>().mockImplementation(async (input, init) => {
      if (init?.method === 'POST') {
        posts.push(String(input));
        return grant.promise;
      }
      return reads(input);
    });
    vi.stubGlobal('fetch', fetch);
    const old = renderHook(() => useFocus('owner-a'));
    await waitFor(() => expect(old.result.current.data).toBeDefined());
    let pending!: Promise<boolean>;
    act(() => {
      pending = old.result.current.prepare(
        1500,
        { ...EMPTY_FOCUS_CONTENT, intention: 'owner-a private words' },
        null
      );
    });
    await waitFor(() => expect(posts).toHaveLength(1));
    old.unmount();
    const fresh = renderHook(() => useFocus('owner-b'));
    await waitFor(() => expect(fresh.result.current.data).toBeDefined());
    await act(async () => {
      grant.resolve(
        Response.json({
          resource_id: 'a-grant',
          grant: 'private',
          expires_at: '2026-11-16T13:00:00Z',
        })
      );
      expect(await pending).toBe(false);
    });
    expect(posts).toHaveLength(1);
    expect(fresh.result.current.status).toBe('idle');
    expect(await fresh.result.current.retry()).toBe(false);
  });

  it('unknown writes wait for explicit recovery with exactly the original command', async () => {
    const bodies: string[] = [];
    let granted = 0;
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof globalThis.fetch>().mockImplementation(async (input, init) => {
        if (String(input).endsWith('/grants')) {
          granted += 1;
          return Response.json({
            resource_id: 'private-grant',
            grant: 'inert',
            expires_at: '2026-11-16T13:00:00Z',
          });
        }
        if (init?.method === 'POST') {
          bodies.push(String(init.body));
          if (bodies.length === 1) throw new TypeError('lost acknowledgment');
          return Response.json({ replayed: true });
        }
        return reads(input);
      })
    );
    const { result } = renderHook(() => useFocus('owner'));
    await waitFor(() => expect(result.current.data).toBeDefined());
    await act(async () => {
      expect(await result.current.prepare(1500, EMPTY_FOCUS_CONTENT, null)).toBe(false);
    });
    expect(result.current.status).toBe('uncertain');
    expect(bodies).toHaveLength(1);
    await act(async () => {
      expect(await result.current.retry()).toBe(true);
    });
    expect(granted).toBe(1);
    expect(bodies).toHaveLength(2);
    expect(bodies[1]).toBe(bodies[0]);
  });

  it('a known refusal leaves no automatic or explicit stale retry', async () => {
    let calls = 0;
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof globalThis.fetch>().mockImplementation(async (input, init) => {
        if (init?.method === 'POST') {
          calls += 1;
          return Response.json({ detail: 'focus_disabled' }, { status: 403 });
        }
        return reads(input);
      })
    );
    const { result } = renderHook(() => useFocus('owner'));
    await waitFor(() => expect(result.current.data).toBeDefined());
    await act(async () => {
      await result.current.prepare(1500, EMPTY_FOCUS_CONTENT, null);
    });
    expect(result.current.status).toBe('refused');
    expect(await result.current.retry()).toBe(false);
    expect(calls).toBe(1);
    expect(result.current.data).toBeDefined();
  });

  it('elapsed time uses the server instant and monotonic clock, never the device wall time', () => {
    const server = Date.parse('2026-11-16T12:00:00Z');
    vi.spyOn(Date, 'now').mockReturnValue(server + 10 * 86400000);
    const current = focusInstant({ server, monotonic: 100 }, 30100);
    expect(current).toBe(server + 30000);
    expect(remainingSeconds('2026-11-16T12:01:00Z', current)).toBe(30);
    expect(remainingSeconds('2026-11-16T12:00:00Z', current)).toBe(0);
  });
});
