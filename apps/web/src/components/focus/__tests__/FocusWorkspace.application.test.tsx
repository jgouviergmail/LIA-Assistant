/** Session and history journeys through the real HTTP hooks and native controls. */
import { afterEach, expect, it, vi } from 'vitest';
import { act, renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { authenticatedSession } from '@/__tests__/auth-fixture';
import { AuthContext } from '@/lib/auth';
import { appConfig } from '../../../../e2e/fixtures/app-config';
import { activeFocusInterval, focusWorkspace } from '../../../../e2e/fixtures/focus-session';
import type {
  FocusCommand,
  FocusCreate,
  FocusGrant,
  FocusInterval,
  FocusOutcome,
  FocusReceipt,
} from '@/types/focus';
import { FocusWorkspace } from '../FocusWorkspace';

vi.mock('@/lib/logger', () => ({
  logger: { debug: vi.fn(), info: vi.fn(), warn: vi.fn(), error: vi.fn() },
}));
vi.mock('@/i18n/client', async () => {
  const { createInstance } = await import('i18next');
  const i18n = createInstance();
  await i18n.init({ lng: 'en', fallbackLng: false, resources: {} });
  return { useTranslation: () => ({ t: i18n.t.bind(i18n), i18n, ready: true }) };
});

function page(owner = 'one') {
  return (
    <AuthContext.Provider value={authenticatedSession(owner)}>
      <FocusWorkspace lng="en" />
    </AuthContext.Provider>
  );
}

function serve(initial?: FocusInterval, outcome?: FocusOutcome) {
  const data = focusWorkspace();
  data.can_coach = false;
  data.current = initial ?? null;
  data.intervals = initial ? [initial] : [];
  data.outcomes = outcome ? [outcome] : [];
  data.history_total = data.intervals.length + Number(!!outcome && !initial);
  const commands: FocusCommand[] = [];
  const creations: FocusCreate[] = [];
  const replies: FocusInterval[] = [];
  let readStatus = 200;
  let reads = 0;
  // What every command's answer waits for: nothing, unless a test holds it (`hold`).
  let gate: Promise<void> = Promise.resolve();
  // What every read waits for: nothing, unless a test holds it (`holdReads`).
  let readGate: Promise<void> = Promise.resolve();
  // The next command's answer never arrives (`lose`): the network drops it.
  let losing = false;

  function read(url: URL): Response | undefined {
    const path = url.pathname;
    if (path.endsWith('/config')) return Response.json(appConfig);
    if (path.endsWith('/focus/shared'))
      return Response.json({ server_now: data.server_now, rhythms: [] });
    if (path.endsWith('/focus')) {
      reads++;
      // The history page asked is the page answered.
      const page = { ...data, history_offset: Number(url.searchParams.get('offset') ?? 0) };
      return Response.json(readStatus === 200 ? page : { detail: 'controlled refusal' }, {
        status: readStatus,
      });
    }
  }

  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = new URL(String(input), 'http://test.local');
      const path = url.pathname;
      const method = init?.method ?? 'GET';
      if (method === 'GET') {
        await readGate;
        const response = read(url);
        if (response) return response;
      }
      if (method === 'POST' && path.endsWith('/focus/grants')) {
        return Response.json({
          resource_id: 'next-session',
          grant: 'grant',
          expires_at: new Date(Date.now() + 60_000).toISOString(),
        } satisfies FocusGrant);
      }
      if (method === 'POST' && path.endsWith('/focus/intervals')) {
        const body: FocusCreate = JSON.parse(String(init?.body));
        creations.push(body);
        return Response.json({
          command_id: body.command_id,
          resource_id: body.resource_id,
          result_id: body.resource_id,
          revision: 1,
          replayed: false,
        } satisfies FocusReceipt);
      }
      if (method === 'POST' && path.endsWith('/commands')) {
        return answerCommand(JSON.parse(String(init?.body)));
      }
      throw new Error(`Unexpected focus request: ${method} ${path}`);
    })
  );

  /** A command answered with the next declared result, once the test lets it through. */
  async function answerCommand(body: FocusCommand): Promise<Response> {
    commands.push(body);
    await gate;
    if (losing) {
      losing = false;
      throw new TypeError('Failed to fetch');
    }
    const next = replies.shift();
    if (!next) throw new Error('No declared command result');
    data.current = ['prepared', 'active', 'paused'].includes(next.phase) ? next : null;
    data.intervals = [next];
    return Response.json({
      command_id: body.command_id,
      resource_id: next.id,
      result_id: next.id,
      revision: next.revision,
      replayed: false,
    } satisfies FocusReceipt);
  }
  return {
    data,
    commands,
    creations,
    replies,
    reads: () => reads,
    refuse: (status: number) => {
      readStatus = status;
    },
    /** The next command's answer is lost on the way: its outcome is not known. */
    lose: () => {
      losing = true;
    },
    /** Holds every command's answer until the returned function lets them through. */
    hold: () => {
      const held = Promise.withResolvers<void>();
      gate = held.promise;
      return () => {
        gate = Promise.resolve();
        held.resolve();
      };
    },
    /** Holds every read, the one a command's answer starts included, until let through. */
    holdReads: () => {
      const held = Promise.withResolvers<void>();
      readGate = held.promise;
      return () => {
        readGate = Promise.resolve();
        held.resolve();
      };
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

it('pauses the same clock, opens another preparation, cancels it and resumes the saved clock', async () => {
  const initial = activeFocusInterval(Date.now());
  const api = serve(initial);
  const { user } = renderWithProviders(page());
  await screen.findByRole('timer');
  api.replies.push({ ...initial, phase: 'paused', revision: 3, paused_at: api.data.server_now });
  await user.click(screen.getByRole('button', { name: 'focus.stop' }));
  await screen.findByRole('button', { name: 'focus.resume_timer' });
  expect(api.commands[0]).toMatchObject({ action: 'pause', revision: 2 });
  await user.click(screen.getByRole('button', { name: 'focus.new_session' }));
  await user.type(screen.getByRole('textbox', { name: 'focus.intention' }), 'A different draft');
  await user.click(screen.getByRole('button', { name: 'focus.cancel_preparation' }));
  expect(screen.queryByDisplayValue('A different draft')).not.toBeInTheDocument();
  expect(screen.getByRole('heading', { name: 'focus.title' })).toHaveFocus();
  expect(api.creations).toEqual([]);
  api.replies.push({ ...initial, revision: 4 });
  await user.click(screen.getByRole('button', { name: 'focus.resume_timer' }));
  await screen.findByRole('button', { name: 'focus.stop' });
  expect(api.commands.map(row => row.action)).toEqual(['pause', 'resume']);
  expect(api.commands[1].revision).toBe(3);
});

it('reads a kept recap and prepares its linked next step without changing the saved measurement', async () => {
  const interval = activeFocusInterval(Date.now());
  const outcome: FocusOutcome = {
    id: 'kept-recap',
    revision: 3,
    interval_id: interval.id,
    session: interval.session,
    created_at: interval.created_at,
    duration: { elapsed_seconds: 367, planned_seconds: 1500 },
    content: {
      intention: 'Write an introduction',
      recap: 'Two paragraphs done',
      next_step: 'Review the argument',
      self_report: 'progress',
    },
    ticket_id: null,
    coach: null,
  };
  const api = serve(undefined, outcome);
  const { user } = renderWithProviders(page());
  await user.click(await screen.findByRole('tab', { name: 'focus.history_tab' }));
  await user.click(screen.getByRole('button', { name: 'focus.by_session' }));
  await user.click(screen.getByRole('button', { name: 'focus.view_recap' }));
  const recap = await screen.findByRole('dialog');
  expect(within(recap).getByText('Two paragraphs done')).toBeVisible();
  expect(api.commands).toEqual([]);
  await user.click(within(recap).getByRole('button', { name: 'focus.prepare_next_step' }));
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  expect(screen.getByRole('textbox', { name: 'focus.step_title' })).toHaveValue(
    'Review the argument'
  );
  await user.click(screen.getByRole('button', { name: 'focus.prepare' }));
  await waitFor(() => expect(api.creations).toHaveLength(1));
  expect(api.creations[0]).toMatchObject({
    resume_from: { kind: 'outcome', id: outcome.id, revision: 3 },
    content: { intention: 'Review the argument', recap: '', next_step: '', self_report: 'unset' },
  });
  expect(outcome.duration).toEqual({ elapsed_seconds: 367, planned_seconds: 1500 });
});

it('keeps an unsent preparation through transient reads and resets it when the account changes', async () => {
  const api = serve();
  const { user, rerender } = renderWithProviders(page());
  const intention = await screen.findByRole('textbox', { name: 'focus.intention' });
  await user.type(intention, 'Private words of the first account');
  api.refuse(503);
  await refresh();
  await screen.findByText('focus.read_error');
  expect(intention).toHaveValue('Private words of the first account');
  api.refuse(200);
  const reads = api.reads();
  await user.click(screen.getByRole('button', { name: 'focus.refresh' }));
  await waitFor(() => expect(api.reads()).toBeGreaterThan(reads));
  await waitFor(() => expect(screen.queryByText('focus.read_error')).not.toBeInTheDocument());
  // The Retry left with the failure it answered: the keyboard it held went on, never to the page.
  expect(document.body).not.toHaveFocus();
  expect(intention).toHaveValue('Private words of the first account');
  rerender(page('two'));
  await waitFor(() =>
    expect(screen.getByRole('textbox', { name: 'focus.intention' })).toHaveValue('')
  );
  expect(api.commands).toEqual([]);
  expect(api.creations).toEqual([]);
});

it('keeps a measured recap draft until an explicit reload when another device changes the session', async () => {
  const initial = activeFocusInterval(Date.now());
  const api = serve(initial);
  const ended: FocusInterval = {
    ...initial,
    phase: 'ended',
    revision: 3,
    ended_at: api.data.server_now,
    duration: { elapsed_seconds: 337, planned_seconds: 1500 },
  };
  api.replies.push(ended);
  const { user } = renderWithProviders(page());
  await user.click(await screen.findByRole('button', { name: 'focus.finish' }));
  const recap = await screen.findByRole('textbox', { name: 'focus.recap' });
  await user.type(recap, 'My unfinished reflection');
  expect(screen.queryByRole('button', { name: 'focus.duplicate' })).not.toBeInTheDocument();
  api.data.intervals = [
    {
      ...ended,
      revision: 4,
      content: {
        intention: 'Write the project introduction',
        recap: 'Saved on another device',
        next_step: '',
        self_report: 'progress',
      },
    },
  ];
  await refresh();
  await screen.findByText('focus.stale');
  expect(recap).toHaveValue('My unfinished reflection');
  expect(screen.getByRole('button', { name: 'focus.keep' })).toBeDisabled();
  expect(api.commands.map(command => command.action)).toEqual(['finish']);
  await user.click(screen.getByRole('button', { name: 'focus.reload_words' }));
  expect(recap).toHaveValue('Saved on another device');
  expect(screen.getByRole('button', { name: 'focus.keep' })).toBeEnabled();
  expect(ended.duration).toEqual({ elapsed_seconds: 337, planned_seconds: 1500 });
});

it('keeps the focus on the pressed control while its command travels, and sends it once', async () => {
  const initial = activeFocusInterval(Date.now());
  const api = serve(initial);
  const release = api.hold();
  const { user } = renderWithProviders(page());
  await screen.findByRole('timer');
  api.replies.push({ ...initial, phase: 'paused', revision: 3, paused_at: api.data.server_now });
  const stop = screen.getByRole('button', { name: 'focus.stop' });
  await user.click(stop);
  await waitFor(() => expect(stop).toHaveAttribute('aria-busy', 'true'));
  // Busy, never disabled: a control disabled under the focus drops it to <body>.
  expect(stop).not.toBeDisabled();
  expect(stop).toHaveAttribute('aria-disabled', 'true');
  expect(stop).toHaveFocus();
  await user.keyboard('{Enter}');
  await user.click(screen.getByRole('button', { name: 'focus.finish' }));
  expect(api.commands.map(row => row.action)).toEqual(['pause']);
  release();
  await screen.findByRole('button', { name: 'focus.resume_timer' });
  expect(api.commands.map(row => row.action)).toEqual(['pause']);
});

it('spins only the command pressed while it travels, and none once its answer is lost', async () => {
  const prepared: FocusInterval = { ...activeFocusInterval(Date.now()), phase: 'prepared' };
  const api = serve(prepared);
  const release = api.hold();
  api.lose();
  const { user } = renderWithProviders(page());
  const start = await screen.findByRole('button', { name: 'focus.start' });
  const cancel = screen.getByRole('button', { name: 'focus.cancel_preparation' });

  await user.click(start);
  await waitFor(() => expect(start).toHaveAttribute('aria-busy', 'true'));
  // The other control of the row refuses meanwhile, and says no act of its own.
  expect(cancel).toHaveAttribute('aria-disabled', 'true');
  expect(cancel).not.toHaveAttribute('aria-busy');

  release();
  // Lost on the way: nothing travels any more, both refuse until the outcome is known.
  await waitFor(() => expect(start).not.toHaveAttribute('aria-busy'));
  for (const control of [start, cancel]) {
    expect(control).toHaveAttribute('aria-disabled', 'true');
    expect(control).not.toHaveAttribute('aria-busy');
  }
  expect(api.commands.map(row => row.action)).toEqual(['start']);
});

it('forgets a press the controller refused at once, so a later write spins none of them', async () => {
  const prepared: FocusInterval = { ...activeFocusInterval(Date.now()), phase: 'prepared' };
  const api = serve(prepared);
  const { user } = renderWithProviders(page());
  const start = await screen.findByRole('button', { name: 'focus.start' });
  const discard = screen.getByRole('button', { name: 'focus.cancel_preparation' });
  await user.click(screen.getByText('focus.edit_goal'));
  const words = screen.getByRole('button', { name: 'focus.update_words' });

  // The words are sent; the re-read their answer starts is held.
  const edited = { ...prepared.content!, intention: 'Edited elsewhere' };
  api.replies.push({ ...prepared, revision: 3, content: edited });
  const releaseReads = api.holdReads();
  await user.click(words);
  await waitFor(() => expect(api.commands).toHaveLength(1));
  await waitFor(() => expect(words).not.toHaveAttribute('aria-busy'));

  // Pressed during that re-read: the controller starts nothing and answers `false` at once.
  await user.click(discard);
  await user.click(words);
  expect(api.commands).toHaveLength(1);
  releaseReads();
  await waitFor(() => {
    expect(screen.getByText('Edited elsewhere')).toBeInTheDocument();
    expect(words).not.toHaveAttribute('aria-disabled');
  });

  // Another write of the same controller: only its own button says it is on its way.
  const release = api.hold();
  api.replies.push({ ...prepared, phase: 'active', revision: 4, content: edited });
  await user.click(start);
  await waitFor(() => expect(start).toHaveAttribute('aria-busy', 'true'));
  expect(discard).not.toHaveAttribute('aria-busy');
  expect(words).not.toHaveAttribute('aria-busy');
  release();
  await screen.findByRole('button', { name: 'focus.stop' });
  expect(api.commands.map(row => row.action)).toEqual(['edit', 'start']);
});

it('turns the history page from a button that keeps the focus, up to the last page', async () => {
  const api = serve();
  api.data.history_limit = 1;
  api.data.history_total = 2;
  const { user } = renderWithProviders(page());
  await user.click(await screen.findByRole('tab', { name: 'focus.history_tab' }));
  const previous = screen.getByRole('button', { name: 'focus.previous' });
  const next = screen.getByRole('button', { name: 'focus.next' });
  // The first page: « Previous » says it leads nowhere, and stays in the tab order.
  expect(previous).toHaveAttribute('aria-disabled', 'true');
  expect(previous).not.toBeDisabled();
  const reads = api.reads();
  await user.click(next);
  await waitFor(() => expect(api.reads()).toBe(reads + 1));
  await waitFor(() => expect(next).not.toHaveAttribute('aria-busy'));
  // The last page, reached by that very press: « Next » says so and keeps the keyboard.
  expect(next).toHaveAttribute('aria-disabled', 'true');
  expect(next).not.toBeDisabled();
  expect(next).toHaveFocus();
  expect(previous).not.toHaveAttribute('aria-disabled');
  await user.click(next);
  expect(api.reads()).toBe(reads + 1);
});
