/** The private workspace against real HTTP hooks, native controls and account lifetimes. */
import { afterEach, expect, it, vi } from 'vitest';
import { act, renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { authenticatedSession } from '@/__tests__/auth-fixture';
import { AuthContext } from '@/lib/auth';
import { appConfig } from '../../../../e2e/fixtures/app-config';
import { theatreAttempt, theatreWorkspace } from '../../../../e2e/fixtures/training';
import type {
  TrainingAttempt,
  TrainingCreate,
  TrainingEvidence,
  TrainingReceipt,
} from '@/types/training';
import { TheatreWorkspace } from '../TheatreWorkspace';

vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));
vi.mock('@/i18n/client', async () => {
  const { createInstance } = await import('i18next');
  const i18n = createInstance();
  await i18n.init({ lng: 'en', fallbackLng: false, resources: {} });
  const translation = { t: i18n.t.bind(i18n), i18n, ready: true };
  return { useTranslation: () => translation };
});

function page(owner = 'one') {
  return (
    <AuthContext.Provider value={authenticatedSession(owner)}>
      <TheatreWorkspace lng="en" />
    </AuthContext.Provider>
  );
}

function serve(initial?: TrainingAttempt) {
  const state = theatreWorkspace(initial);
  const current = initial ?? theatreAttempt({ phase: 'preparing', started_at: null });
  const writes: { path: string; body: unknown }[] = [];
  let readStatus = 200;
  let reads = 0;
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof globalThis.fetch>().mockImplementation(async (input, init) => {
      const path = new URL(String(input), 'http://test.local').pathname;
      const method = init?.method ?? 'GET';
      if (method === 'GET') {
        reads++;
        if (path.endsWith('/config')) return Response.json(appConfig);
        if (path.endsWith('/training/theatre')) return Response.json(state);
        if (path.endsWith('/attempts/' + current.id))
          return Response.json(readStatus === 200 ? current : { detail: 'controlled refusal' }, {
            status: readStatus,
          });
      }
      if (method === 'POST' && path.endsWith('/theatre/grants')) {
        writes.push({ path, body: null });
        return Response.json({
          resource_id: current.id,
          grant: 'grant',
          expires_at: current.expires_at,
        });
      }
      if (method === 'POST' && path.endsWith('/theatre/attempts')) {
        const body: TrainingCreate = JSON.parse(String(init?.body));
        writes.push({ path, body });
        current.preparation = body.preparation;
        state.active_attempt_id = current.id;
        return Response.json({
          command_id: body.command_id,
          resource_id: current.id,
          revision: current.revision,
          replayed: false,
          execution_id: null,
          checkpoint_id: null,
        } satisfies TrainingReceipt);
      }
      throw new Error(`Unexpected workspace request: ${method} ${path}`);
    })
  );
  return {
    state,
    current,
    writes,
    reads: () => reads,
    refuse: (status: number) => {
      readStatus = status;
    },
  };
}

async function refresh() {
  await act(async () => {
    window.dispatchEvent(new Event('online'));
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it('preserves a focused preparation across reads and tabs, then creates exactly that free exercise', async () => {
  const api = serve();
  const { user } = renderWithProviders(page());
  const title = await screen.findByRole('textbox', { name: 'theatre.exercise_title' });
  await user.type(title, 'Protect Friday');
  await user.type(screen.getByRole('textbox', { name: 'theatre.goal' }), 'Decline one assignment');
  await user.selectOptions(screen.getByRole('combobox', { name: 'theatre.scenario' }), 'custom');
  await user.type(
    screen.getByRole('textbox', { name: 'theatre.situation' }),
    'A colleague asks again'
  );
  await user.selectOptions(screen.getByRole('combobox', { name: 'theatre.resistance' }), 'firm');
  await user.click(title);
  const reads = api.reads();
  await refresh();
  await waitFor(() => expect(api.reads()).toBeGreaterThan(reads));
  expect(title).toHaveFocus();
  expect(title).toHaveValue('Protect Friday');
  await user.click(screen.getByRole('tab', { name: 'theatre.history' }));
  await user.click(screen.getByRole('tab', { name: 'theatre.practice' }));
  expect(screen.getByRole('textbox', { name: 'theatre.goal' })).toHaveValue(
    'Decline one assignment'
  );
  expect(api.writes).toEqual([]);
  await user.click(screen.getByRole('button', { name: 'theatre.prepare' }));
  await screen.findByRole('heading', { name: 'Protect Friday' });
  expect(api.writes.map(write => write.path)).toEqual([
    '/api/v1/training/theatre/grants',
    '/api/v1/training/theatre/attempts',
  ]);
  expect(api.current.preparation).toMatchObject({
    goal: 'Decline one assignment',
    scenario: 'custom',
    situation: 'A colleague asks again',
    resistance: 'firm',
    documents: [],
    research_before: false,
    research_during: false,
  });
});

it('keeps unsent speech through a transient read failure, then withdraws a confirmed deleted session', async () => {
  const api = serve(theatreAttempt());
  const { user } = renderWithProviders(page());
  const reply = await screen.findByRole('textbox', { name: 'theatre.your_reply' });
  await user.type(reply, 'Words still being prepared');
  api.refuse(503);
  await refresh();
  await screen.findByText('theatre.read_error');
  expect(reply).toHaveValue('Words still being prepared');
  expect(screen.getByRole('button', { name: 'theatre.reply' })).toBeDisabled();
  api.refuse(200);
  await user.click(screen.getByRole('button', { name: 'theatre.refresh' }));
  await waitFor(() => expect(screen.getByRole('button', { name: 'theatre.reply' })).toBeEnabled());
  expect(screen.getByRole('heading', { name: 'theatre.title' })).toHaveFocus();
  expect(reply).toHaveValue('Words still being prepared');
  api.refuse(404);
  api.state.active_attempt_id = null;
  await refresh();
  expect(await screen.findByRole('textbox', { name: 'theatre.exercise_title' })).toHaveValue('');
  expect(screen.queryByRole('textbox', { name: 'theatre.your_reply' })).not.toBeInTheDocument();
  expect(api.writes).toEqual([]);
});

it('drops the first account draft immediately when another account opens the workspace', async () => {
  const api = serve();
  const view = renderWithProviders(page());
  await view.user.type(
    await screen.findByRole('textbox', { name: 'theatre.exercise_title' }),
    'Private first draft'
  );
  view.rerender(page('two'));
  expect(await screen.findByRole('textbox', { name: 'theatre.exercise_title' })).toHaveValue('');
  expect(screen.queryByDisplayValue('Private first draft')).not.toBeInTheDocument();
  expect(api.writes).toEqual([]);
});

it('says once, on the first reply its model wrote without the beginning, that turns were left out', async () => {
  const turn = (sequence: number, omitted?: number): TrainingEvidence => ({
    id: `piece-${sequence}`,
    sequence,
    speaker: sequence % 2 ? 'person' : 'actor',
    provenance: sequence % 2 ? 'typed' : 'generated',
    text: `Turn number ${sequence}`,
    created_at: '2026-11-25T10:00:00Z',
    ...(omitted ? { omitted_turns: omitted } : {}),
  });
  serve(theatreAttempt({ evidence: [turn(1), turn(2), turn(3), turn(4, 1), turn(5), turn(6, 3)] }));
  renderWithProviders(page());
  const first = (await screen.findByText('Turn number 4')).closest('li');
  if (!first) throw new Error('the windowed reply is a list item');
  expect(within(first).getByText('theatre.window.reply')).toBeInTheDocument();
  expect(screen.getAllByText('theatre.window.reply')).toHaveLength(1);
});
