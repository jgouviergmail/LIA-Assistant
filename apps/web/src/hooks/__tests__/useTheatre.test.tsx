/** Real HTTP hooks preserve rehearsal identity, refusal semantics and retry contracts. */
import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { theatreAttempt, theatreWorkspace } from '../../../e2e/fixtures/training';
import { useTheatre, useTrainingWorkspace } from '../useTheatre';
import type {
  PracticeLanguage,
  TheatrePreparationSeed,
  TrainingAttempt,
  TrainingControl,
  TrainingCreate,
  TrainingReceipt,
  TrainingWorkspace,
} from '@/types/training';

vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));

interface Request {
  path: string;
  method: string;
  init: RequestInit | undefined;
}

function serve(
  attempt: TrainingAttempt,
  state: TrainingWorkspace,
  action?: (request: Request) => Response | undefined
) {
  const reads: URL[] = [];
  const fetch = vi.fn<typeof globalThis.fetch>().mockImplementation(async (input, init) => {
    const url = new URL(String(input), 'http://test.local');
    const request = { path: url.pathname, method: init?.method ?? 'GET', init };
    expect(init?.cache).toBe('no-store');
    const handled = action?.(request);
    if (handled) return handled;
    if (request.method === 'GET') {
      reads.push(url);
      if (/\/training\/(theatre|language)$/.test(url.pathname)) return Response.json(state);
      if (url.pathname.endsWith('/training/attempts/' + attempt.id)) return Response.json(attempt);
    }
    throw new Error(`Unexpected test request: ${request.method} ${url.pathname}`);
  });
  vi.stubGlobal('fetch', fetch);
  return { fetch, reads };
}

function receipt(resourceId: string, commandId: string, revision: number): TrainingReceipt {
  return {
    resource_id: resourceId,
    command_id: commandId,
    revision,
    replayed: false,
    execution_id: null,
    checkpoint_id: null,
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it.each([401, 403, 404, 410, 503])(
  'handles a %s reread without conflating unavailable data with confirmed erasure',
  async status => {
    const attempt = theatreAttempt();
    let fail = false;
    serve(attempt, theatreWorkspace(attempt), request =>
      fail && request.path.endsWith('/attempts/' + attempt.id)
        ? Response.json({ detail: 'controlled refusal' }, { status })
        : undefined
    );
    const hook = renderHook(() => useTheatre('owner'));
    await waitFor(() => expect(hook.result.current.workspaceTrusted).toBe(true));
    act(() => hook.result.current.select(attempt.id));
    await waitFor(() => expect(hook.result.current.canWrite).toBe(true));
    fail = true;
    await act(() => hook.result.current.refresh());
    expect(hook.result.current.canWrite).toBe(false);
    expect(hook.result.current.attemptTrusted).toBe(status === 503);
    expect(hook.result.current.selected).toBe([404, 410].includes(status) ? null : attempt.id);
    expect(hook.result.current.attempt.data?.preparation.goal).toBe(attempt.preparation.goal);
    fail = false;
    if ([404, 410].includes(status)) act(() => hook.result.current.select(attempt.id));
    await act(() => hook.result.current.refresh());
    await waitFor(() => expect(hook.result.current.canWrite).toBe(true));
  }
);

it('withdraws an expired selection using the server clock without deleting its record', async () => {
  const expiresAt = '2027-01-20T12:00:00Z';
  const attempt = theatreAttempt({ expires_at: expiresAt });
  const state = theatreWorkspace(attempt);
  const api = serve(attempt, state);
  const hook = renderHook(() => useTheatre('owner'));
  await waitFor(() => expect(hook.result.current.workspaceTrusted).toBe(true));
  act(() => hook.result.current.select(attempt.id));
  await waitFor(() => expect(hook.result.current.canWrite).toBe(true));
  state.server_now = new Date(Date.parse(expiresAt) + 1000).toISOString();
  await act(() => hook.result.current.refresh());
  expect(hook.result.current.selected).toBeNull();
  expect(api.fetch.mock.calls.every(([, init]) => (init?.method ?? 'GET') === 'GET')).toBe(true);
});

it('retries an uncertain preparation with the same grant, command and resource identity', async () => {
  const attempt = theatreAttempt({ phase: 'preparing' });
  const creations: TrainingCreate[] = [];
  let grants = 0;
  serve(attempt, theatreWorkspace(), request => {
    if (request.path.endsWith('/grants')) {
      grants++;
      return Response.json({
        resource_id: attempt.id,
        grant: 'review-grant',
        expires_at: attempt.expires_at,
      });
    }
    if (request.method === 'POST' && request.path.endsWith('/theatre/attempts')) {
      const create: TrainingCreate = JSON.parse(String(request.init?.body));
      creations.push(create);
      return creations.length === 1
        ? Response.json({ detail: 'controlled lost acknowledgement' }, { status: 503 })
        : Response.json(receipt(attempt.id, create.command_id, 1));
    }
    return undefined;
  });
  const hook = renderHook(() => useTheatre('owner'));
  await waitFor(() => expect(hook.result.current.workspaceTrusted).toBe(true));
  const seed: TheatrePreparationSeed = {
    preparation: attempt.preparation,
    source: null,
    checkpoint_id: null,
  };
  await act(async () => expect(await hook.result.current.prepare(seed)).toBe(false));
  expect(hook.result.current.commands.status).toBe('uncertain');
  expect(hook.result.current.selected).toBeNull();
  await act(async () => expect(await hook.result.current.commands.retry()).toBe(true));
  expect(grants).toBe(1);
  expect(creations).toHaveLength(2);
  expect(creations[1]).toEqual(creations[0]);
  expect(creations[0]).toMatchObject({
    resource_id: attempt.id,
    grant: 'review-grant',
    source: null,
    preparation: attempt.preparation,
  });
  await waitFor(() => expect(hook.result.current.selected).toBe(attempt.id));
});

it.each(['pause', 'stop'] as const)(
  '%s reads the latest revision once, then preserves its command on an explicit retry',
  async action => {
    const displayed = theatreAttempt({ revision: 2 });
    const latest = { ...displayed, revision: 7 };
    const controls: TrainingControl[] = [];
    serve(latest, theatreWorkspace(latest), request => {
      if (request.method !== 'POST' || !request.path.endsWith('/controls')) return undefined;
      const control: TrainingControl = JSON.parse(String(request.init?.body));
      controls.push(control);
      return controls.length === 1
        ? Response.json({ detail: 'controlled unavailable acknowledgement' }, { status: 503 })
        : Response.json(receipt(latest.id, control.command_id, 8));
    });
    const hook = renderHook(() => useTheatre('owner'));
    await waitFor(() => expect(hook.result.current.workspaceTrusted).toBe(true));
    const acknowledged = vi.fn<(result: TrainingReceipt) => void>();
    await act(async () =>
      expect(await hook.result.current.control(displayed, action, acknowledged)).toBe(false)
    );
    expect(acknowledged).not.toHaveBeenCalled();
    latest.revision = 20;
    await act(async () => expect(await hook.result.current.commands.retry()).toBe(true));
    expect(controls).toHaveLength(2);
    expect(controls[0]).toMatchObject({ action, revision: 7 });
    expect(controls[1]).toEqual(controls[0]);
    expect(acknowledged).toHaveBeenCalledExactlyOnceWith(
      receipt(latest.id, controls[0].command_id, 8)
    );
  }
);

it('restarts language history at its first page when changing the practised language', async () => {
  const api = serve(theatreAttempt({ feature: 'language' }), theatreWorkspace());
  const hook = renderHook(
    ({ language }: { language: PracticeLanguage }) =>
      useTrainingWorkspace('owner', 'language', language),
    { initialProps: { language: 'en' as PracticeLanguage } }
  );
  await waitFor(() => expect(hook.result.current.workspaceTrusted).toBe(true));
  act(() => hook.result.current.setOffset(20));
  await waitFor(() => expect(api.reads.at(-1)?.searchParams.get('offset')).toBe('20'));
  hook.rerender({ language: 'it' });
  await waitFor(() => expect(api.reads.at(-1)?.searchParams.get('language')).toBe('it'));
  expect(api.reads.at(-1)?.searchParams.get('offset')).toBe('0');
  expect(hook.result.current.offset).toBe(0);
  expect(api.fetch.mock.calls.every(([, init]) => (init?.method ?? 'GET') === 'GET')).toBe(true);
});

const MODALITY_EDITS: [string, Partial<TheatrePreparationSeed>][] = [
  ['live', { modality: 'live' }],
  ['kept', {}],
];

it.each(MODALITY_EDITS)(
  'an edit before the start sends the modality it changes, and none it keeps (%s)',
  async (_, change: Partial<TheatrePreparationSeed>) => {
    const attempt = theatreAttempt({ phase: 'preparing' });
    const edits: Record<string, unknown>[] = [];
    serve(attempt, theatreWorkspace(attempt), request => {
      if (request.method !== 'PATCH') return undefined;
      const body = JSON.parse(String(request.init?.body)) as Record<string, unknown>;
      edits.push(body);
      return Response.json(receipt(attempt.id, String(body.command_id), attempt.revision + 1));
    });
    const hook = renderHook(() => useTheatre('owner'));
    await waitFor(() => expect(hook.result.current.workspaceTrusted).toBe(true));
    const seed: TheatrePreparationSeed = {
      preparation: attempt.preparation,
      source: null,
      checkpoint_id: null,
      ...change,
    };
    let saved = false;
    await act(async () => {
      saved = await hook.result.current.edit(attempt, seed);
    });
    expect(saved).toBe(true);
    expect(edits).toHaveLength(1);
    expect(edits[0].modality).toBe(change.modality);
    expect('modality' in edits[0]).toBe(change.modality !== undefined);
  }
);
