/** Focus private acts, uncertain acknowledgments and retained records on real browser engines. */
import AxeBuilder from '@axe-core/playwright';
import { test, expect, waitForHydration, idleNotificationStream } from '../fixtures';
import type {
  CoachRequest,
  FocusCommand,
  FocusCreate,
  FocusInterval,
  FocusWorkspace,
} from '../../src/types/focus';
import type { BoardPage, TicketRow } from '../../src/types/workboard';

const intervalId = '00000000-0000-4000-8000-0000000000f1';

test('preparation keeps its draft across history with accessible controls at narrow and wide sizes', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await page.setViewportSize({ width: 320, height: 900 });
  await authenticate({ language: 'fr' });
  const state = workspace();
  await mockApi([
    { url: /\/api\/v1\/focus(?:\?.*)?$/, json: state },
    { url: '**/api/v1/focus/shared', json: { server_now: state.server_now, rhythms: [] } },
  ]);
  const writes: string[] = [];
  page.on('request', request => {
    if (request.method() === 'POST' && request.url().includes('/focus')) writes.push(request.url());
  });
  await page.goto('/fr/dashboard/focus');
  // With no session under way the page opens on a new preparation.
  const title = page.getByLabel('Titre de la séance', { exact: true });
  const duration = page.getByLabel('Durée de concentration (minutes)', { exact: true });
  await title.fill('Préparer la présentation de demain');
  await duration.fill('35');
  await page.getByRole('tab', { name: 'Historique', exact: true }).click();
  await page.getByRole('tab', { name: 'Ma séance', exact: true }).click();
  await expect(title).toHaveValue('Préparer la présentation de demain');
  await expect(duration).toHaveValue('35');
  await expect(duration).toHaveAccessibleDescription(
    'Choisis le temps à consacrer à ta tâche. Tu pourras interrompre ou terminer la séance à tout moment.'
  );
  await page.evaluate(() => document.documentElement.classList.add('dark'));
  const ticketButton = page.getByRole('button', {
    name: 'Lier un ticket de mon tableau (facultatif)',
    exact: true,
  });
  await ticketButton.scrollIntoViewIfNeeded();
  await expect(ticketButton).toBeInViewport({ ratio: 1 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: test.info().outputPath('focus-preparation-mobile-dark.png'),
    fullPage: true,
  });
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.evaluate(() => document.documentElement.classList.remove('dark'));
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: test.info().outputPath('focus-preparation-desktop.png'),
    fullPage: true,
  });
  expect(writes).toEqual([]);
});

test('pause keeps the same remaining time after reload and resumes directly from history without a recap', async ({
  page,
  authenticate,
  mockApi,
  browserName,
}) => {
  await authenticate();
  let now = Date.now();
  const state = workspace();
  const current = interval({
    duration: { elapsed_seconds: 300, planned_seconds: 1500 },
    phase: 'active',
    started_at: new Date(now - 300000).toISOString(),
    deadline_at: new Date(now + 1200000).toISOString(),
  });
  state.intervals = [current];
  state.current = current;
  state.history_total = 1;
  const actions: FocusCommand[] = [];
  const models: string[] = [];
  page.on('request', request => {
    if (/\/(attempts|chat\/stream|live\/sessions)/.test(request.url())) models.push(request.url());
  });
  await mockApi([
    {
      url: /\/api\/v1\/focus(?:\?.*)?$/,
      handler: route =>
        route.fulfill({ json: { ...state, server_now: new Date(now).toISOString() } }),
    },
    { url: '**/api/v1/focus/shared', json: { server_now: state.server_now, rhythms: [] } },
    {
      url: `**/api/v1/focus/intervals/${intervalId}/commands`,
      method: 'POST',
      handler: route => {
        const command: FocusCommand = route.request().postDataJSON();
        actions.push(command);
        expect(command.revision).toBe(current.revision);
        if (command.action === 'pause') {
          current.phase = 'paused';
          current.paused_at = new Date(now).toISOString();
        } else if (command.action === 'resume') {
          const remaining = Date.parse(current.deadline_at!) - Date.parse(current.paused_at!);
          current.deadline_at = new Date(now + remaining).toISOString();
          current.paused_at = null;
          current.phase = 'active';
        } else if (command.action === 'finish') {
          current.phase = 'stopped';
          current.paused_at = null;
          current.ended_at = new Date(now).toISOString();
          state.current = null;
        } else throw new Error(`Unexpected command: ${command.action}`);
        current.revision += 1;
        return route.fulfill({
          json: {
            command_id: command.command_id,
            resource_id: intervalId,
            result_id: intervalId,
            revision: current.revision,
            replayed: false,
          },
        });
      },
    },
  ]);
  await page.goto('/en/dashboard/focus');
  await page.getByRole('button', { name: 'Pause session', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Session paused', exact: true })).toBeVisible();
  await expect(page.getByRole('timer')).toHaveText('20:00');
  await expect(page.getByLabel('My recap', { exact: true })).toHaveCount(0);
  now += 3600000;
  await page.reload();
  await expect(page.getByRole('timer')).toHaveText('20:00');
  await page.getByRole('tab', { name: 'History', exact: true }).click();
  await expect(page.getByText('Paused · 20:00 left', { exact: true })).toBeVisible();
  await expect(page.getByRole('term').filter({ hasText: 'Time spent' })).toBeVisible();
  await expect(
    page.getByRole('definition', { name: '', exact: true }).filter({ hasText: /^5 min$/ })
  ).toBeVisible();
  await expect(page.getByRole('definition').filter({ hasText: /^25 min$/ })).toBeVisible();
  await expect(
    page.getByRole('button', { name: /View recap|Complete recap|Prepare the next step/ })
  ).toHaveCount(0);
  await page.getByRole('button', { name: 'Resume session', exact: true }).click();
  await expect(
    page.getByRole('heading', { name: 'Time to make progress', exact: true })
  ).toBeVisible();
  expect(Date.parse(current.deadline_at!) - now).toBe(1200000);
  expect(actions.map(action => action.action)).toEqual(['pause', 'resume']);
  await page.getByRole('button', { name: 'Pause session', exact: true }).click();
  if (browserName === 'chromium')
    await page.screenshot({
      path: test.info().outputPath('focus-paused.png'),
      fullPage: true,
    });
  await page.getByRole('button', { name: 'I’m done for now', exact: true }).click();
  await expect(page.getByLabel('My recap', { exact: true })).toBeVisible();
  await expect(page.getByRole('definition').filter({ hasText: /^5 min$/ })).toBeVisible();
  await expect(page.getByRole('definition').filter({ hasText: /^25 min$/ })).toBeVisible();
  expect(actions.map(action => action.action)).toEqual(['pause', 'resume', 'pause', 'finish']);
  expect(state.outcomes).toEqual([]);
  expect(models).toEqual([]);
});

test('a paused session shows first, never blocks a new one, and waits while the new one holds the clock', async ({
  page,
  authenticate,
  mockApi,
}) => {
  // Owner rule 2026-11-19: only a prepared or running session holds the one clock.
  await authenticate();
  const now = Date.now();
  const newId = '00000000-0000-4000-8000-0000000000f2';
  const state = workspace();
  const paused = interval({
    duration: { elapsed_seconds: 300, planned_seconds: 1500 },
    revision: 3,
    phase: 'paused',
    started_at: new Date(now - 600000).toISOString(),
    deadline_at: new Date(now + 900000).toISOString(),
    paused_at: new Date(now - 300000).toISOString(),
  });
  state.intervals = [paused];
  state.current = paused;
  state.history_total = 1;
  const creations: FocusCreate[] = [];
  const commands: FocusCommand[] = [];
  await mockApi([
    {
      url: /\/api\/v1\/focus(?:\?.*)?$/,
      handler: route => route.fulfill({ json: { ...state, server_now: new Date().toISOString() } }),
    },
    { url: '**/api/v1/focus/shared', json: { server_now: state.server_now, rhythms: [] } },
    {
      url: '**/api/v1/focus/grants',
      method: 'POST',
      json: {
        resource_id: newId,
        grant: 'inert-fixture',
        expires_at: new Date(now + 600000).toISOString(),
      },
    },
    {
      url: '**/api/v1/focus/intervals',
      method: 'POST',
      handler: route => {
        const payload: FocusCreate = route.request().postDataJSON();
        creations.push(payload);
        // The server keeps the paused session paused and shows the new one first.
        const created = interval({
          id: newId,
          session: { id: newId, title: payload.content.intention },
          content: payload.content,
        });
        state.current = created;
        state.intervals = [created, paused];
        state.history_total = 2;
        return route.fulfill({
          json: {
            command_id: payload.command_id,
            resource_id: newId,
            result_id: newId,
            revision: 1,
            replayed: false,
          },
        });
      },
    },
    {
      url: '**/api/v1/focus/intervals/*/commands',
      method: 'POST',
      handler: route => {
        commands.push(route.request().postDataJSON());
        return route.fulfill({ status: 409, json: { detail: { error_code: 'unexpected' } } });
      },
    },
  ]);
  await page.goto('/en/dashboard/focus');
  // The paused session shows first, and the creation action stays available.
  await expect(page.getByRole('heading', { name: 'Session paused', exact: true })).toBeVisible();
  const header = page.getByRole('button', { name: 'Prepare a new session', exact: true });
  await expect(header).toBeEnabled();
  // Opened over the paused session, the preparation can be cancelled back to it.
  await header.click();
  await expect(page.getByLabel('Session title', { exact: true })).toBeVisible();
  await expect(header).toBeDisabled();
  await page.getByRole('button', { name: 'Cancel preparation', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Session paused', exact: true })).toBeVisible();
  await expect(header).toBeEnabled();

  await header.click();
  await page.getByLabel('Session title', { exact: true }).fill('Write the conclusion');
  await page.getByRole('button', { name: 'Prepare my session', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Your session is ready' })).toBeVisible();
  expect(creations).toHaveLength(1);
  // The new session holds the clock: no other may be prepared, and the paused one waits.
  await expect(header).toBeDisabled();
  await page.getByRole('tab', { name: 'History', exact: true }).click();
  await expect(
    page.getByText('Pause, finish or cancel your current session before resuming another.', {
      exact: true,
    })
  ).toBeVisible();
  await expect(page.getByRole('button', { name: 'Resume session', exact: true })).toBeDisabled();
  expect(commands).toEqual([]);
});

test('the server deadline opens the recap without a finish click or an AI request', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const state = workspace();
  let now = Date.now();
  const deadline = now + 10000;
  const current = interval({
    phase: 'active',
    started_at: new Date(now).toISOString(),
    deadline_at: new Date(deadline).toISOString(),
  });
  const writes: string[] = [];
  page.on('request', request => {
    if (request.method() === 'POST' && /\/focus\//.test(request.url())) writes.push(request.url());
  });
  await mockApi([
    {
      url: /\/api\/v1\/focus(?:\?.*)?$/,
      handler: route => {
        if (now >= deadline) {
          current.phase = 'ended';
          current.reason = 'deadline';
          current.ended_at = current.deadline_at;
        }
        return route.fulfill({
          json: {
            ...state,
            server_now: new Date(now).toISOString(),
            intervals: [current],
            current: current.phase === 'active' ? current : null,
            history_total: 1,
          },
        });
      },
    },
    { url: '**/api/v1/focus/shared', json: { server_now: state.server_now, rhythms: [] } },
  ]);
  await page.goto('/en/dashboard/focus');
  await expect(page.getByRole('heading', { name: 'Time to make progress' })).toBeVisible();
  await expect(page.getByLabel('My recap', { exact: true })).toHaveCount(0);
  now = deadline;
  await page.evaluate(() => window.dispatchEvent(new Event('online')));
  await expect(page.getByLabel('My recap', { exact: true })).toBeVisible();
  expect(writes).toEqual([]);
});

test('erasing the final entry of a page leaves the previous history page reachable', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const state = workspace();
  let erased = false;
  await mockApi([
    {
      url: /\/api\/v1\/focus(?:\?.*)?$/,
      handler: route => {
        const offset = Number(new URL(route.request().url()).searchParams.get('offset') || 0);
        return route.fulfill({
          json: {
            ...state,
            history_limit: 1,
            history_offset: offset,
            history_total: erased ? 1 : 2,
            outcomes:
              erased && offset
                ? []
                : [
                    {
                      id: offset ? 'last' : 'first',
                      interval_id: null,
                      revision: 1,
                      session: {
                        id: offset ? 'last' : 'first',
                        title: offset ? 'Older session' : 'Recent session',
                      },
                      created_at: state.server_now,
                      content: { ...words, intention: offset ? 'Older session' : 'Recent session' },
                      ticket_id: null,
                      coach: null,
                      duration: { elapsed_seconds: 720, planned_seconds: 1500 },
                    },
                  ],
          },
        });
      },
    },
    { url: '**/api/v1/focus/shared', json: { server_now: state.server_now, rhythms: [] } },
    {
      url: '**/api/v1/focus/outcomes/last?delete_interval=true',
      method: 'DELETE',
      handler: route => {
        erased = true;
        return route.fulfill({ status: 204 });
      },
    },
  ]);
  await page.goto('/en/dashboard/focus');
  await page.getByRole('tab', { name: 'History', exact: true }).click();
  await page
    .getByRole('navigation', { name: 'History', exact: true })
    .getByRole('button', { name: 'Next', exact: true })
    .click();
  await page.getByRole('button', { name: 'Delete Older session', exact: true }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Erase', exact: true }).click();
  const previous = page
    .getByRole('navigation', { name: 'History', exact: true })
    .getByRole('button', { name: 'Previous', exact: true });
  await expect(previous).toBeEnabled();
  await previous.click();
  await expect(page.getByRole('heading', { name: 'Recent session', exact: true })).toBeVisible();
});

test('history groups explicit steps by session or account day and retains siblings after erasure', async ({
  page,
  authenticate,
  mockApi,
  browserName,
}) => {
  await authenticate({ timezone: 'Asia/Tokyo' });
  await page.setViewportSize({ width: 390, height: 844 });
  const state = workspace();
  const session = { id: intervalId, title: 'Prepare my report' };
  state.outcomes = [
    {
      id: 'root-recap',
      interval_id: null,
      session,
      revision: 1,
      created_at: '2026-11-16T23:30:00Z',
      ticket_id: null,
      coach: null,
      duration: { elapsed_seconds: 720, planned_seconds: 1500 },
      content: {
        ...words,
        intention: session.title,
        recap: 'The outline is ready.',
        next_step: 'Choose examples',
        self_report: 'progress',
      },
    },
    {
      id: 'child-recap',
      interval_id: null,
      session,
      revision: 2,
      created_at: '2026-11-17T00:30:00Z',
      ticket_id: null,
      coach: null,
      duration: { elapsed_seconds: 720, planned_seconds: 1500 },
      content: {
        ...words,
        intention: 'Choose examples',
        recap: 'Two examples found.',
        next_step: 'Write the conclusion',
        self_report: 'finished',
      },
    },
    {
      id: 'independent',
      interval_id: null,
      session: { id: 'another-session', title: session.title },
      revision: 1,
      created_at: '2026-11-15T23:30:00Z',
      ticket_id: null,
      coach: null,
      duration: { elapsed_seconds: 720, planned_seconds: 1500 },
      content: { ...words, intention: session.title, recap: 'Independent work.' },
    },
  ];
  state.history_total = 3;
  const creations: FocusCreate[] = [];
  const newId = '00000000-0000-4000-8000-0000000000f3';
  await mockApi([
    { url: /\/api\/v1\/focus(?:\?.*)?$/, handler: route => route.fulfill({ json: state }) },
    { url: '**/api/v1/focus/shared', json: { server_now: state.server_now, rhythms: [] } },
    {
      url: '**/api/v1/focus/grants',
      method: 'POST',
      json: { resource_id: newId, grant: 'inert', expires_at: interval().expires_at },
    },
    {
      url: '**/api/v1/focus/intervals',
      method: 'POST',
      handler: route => {
        const body: FocusCreate = route.request().postDataJSON();
        creations.push(body);
        state.current = interval({ id: newId, session, content: body.content });
        state.intervals = [state.current];
        state.history_total += 1;
        return route.fulfill({
          json: {
            command_id: body.command_id,
            resource_id: newId,
            result_id: newId,
            revision: 1,
            replayed: false,
          },
        });
      },
    },
    {
      url: '**/api/v1/focus/outcomes/root-recap?delete_interval=true',
      method: 'DELETE',
      handler: route => {
        state.outcomes = state.outcomes.filter(row => row.id !== 'root-recap');
        state.history_total -= 1;
        return route.fulfill({ status: 204 });
      },
    },
  ]);
  await page.goto('/en/dashboard/focus');
  await expect(page.getByRole('tab', { name: 'My recaps', exact: true })).toHaveCount(0);
  await page.getByRole('tab', { name: 'History', exact: true }).click();
  await expect(
    page.getByRole('heading', { name: 'Tuesday, November 17, 2026', exact: true })
  ).toBeVisible();
  await expect(page.getByText('I made progress', { exact: true })).toBeVisible();
  const bySession = page.getByRole('button', { name: 'By session', exact: true });
  await bySession.focus();
  await page.keyboard.press('Enter');
  await expect(bySession).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('heading', { level: 3, name: /Prepare my report/ })).toHaveCount(2);
  const child = page
    .getByRole('listitem')
    .filter({ has: page.getByRole('heading', { level: 4, name: 'Choose examples', exact: true }) });
  await expect(child.getByRole('definition').filter({ hasText: /^12 min$/ })).toBeVisible();
  await expect(child.getByRole('definition').filter({ hasText: /^25 min$/ })).toBeVisible();
  const childActions = child.getByRole('button', {
    name: 'Actions — Choose examples',
    exact: true,
  });
  await childActions.click();
  await page.getByRole('menuitem', { name: 'View recap', exact: true }).click();
  await expect(
    page.getByRole('dialog').getByText('Two examples found.', { exact: true })
  ).toBeVisible();
  await expect(
    page
      .getByRole('dialog')
      .getByRole('definition')
      .filter({ hasText: /^12 min$/ })
  ).toBeVisible();
  await expect(
    page
      .getByRole('dialog')
      .getByRole('definition')
      .filter({ hasText: /^25 min$/ })
  ).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(childActions).toBeFocused();
  const root = page.getByRole('listitem').filter({ hasText: 'I made progress' });
  await root.getByRole('button', { name: `Actions — ${session.title}`, exact: true }).click();
  await page.getByRole('menuitem', { name: 'Delete', exact: true }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Erase', exact: true }).click();
  await expect(page.getByText('I made progress', { exact: true })).toHaveCount(0);
  await expect(child).toBeVisible();
  await expect(page.getByRole('heading', { name: 'History', exact: true })).toBeFocused();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  if (browserName === 'chromium')
    await page.screenshot({
      path: test.info().outputPath('history-by-session-mobile.png'),
      fullPage: true,
    });
  await childActions.click();
  await page.getByRole('menuitem', { name: 'Prepare the next step', exact: true }).click();
  await expect(page.getByLabel('Step title', { exact: true })).toHaveValue('Write the conclusion');
  await expect(page.getByText(`Session: ${session.title}`, { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Prepare my session', exact: true }).click();
  await expect(page.getByRole('timer')).toBeVisible();
  expect(creations).toHaveLength(1);
  expect(creations[0].resume_from).toEqual({ kind: 'outcome', id: 'child-recap', revision: 2 });
  expect(creations[0].content.intention).toBe('Write the conclusion');
});
test.beforeEach(async ({ mockApi }) => {
  await mockApi([
    idleNotificationStream,
    { url: '**/api/v1/notifications/broadcasts/unread', json: { broadcasts: [] } },
  ]);
});
const words = {
  intention: 'Fictional private note',
  recap: '',
  next_step: '',
  self_report: 'unset' as const,
};
function workspace(): FocusWorkspace {
  return {
    server_now: new Date().toISOString(),
    can_create: true,
    can_coach: true,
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
  };
}
function interval(overrides: Partial<FocusInterval> = {}): FocusInterval {
  return {
    duration: { elapsed_seconds: 0, planned_seconds: 1500 },
    created_at: new Date().toISOString(),
    saved: false,
    session: { id: intervalId, title: words.intention },
    id: intervalId,
    revision: 1,
    phase: 'prepared',
    reason: null,
    duration_seconds: 1500,
    started_at: null,
    deadline_at: null,
    paused_at: null,
    ended_at: null,
    expires_at: new Date(Date.now() + 86400000).toISOString(),
    ticket_id: null,
    content: { ...words },
    ...overrides,
  };
}

function boardTicket(): TicketRow {
  return {
    id: '00000000-0000-4000-8000-0000000000b1',
    owner_user_id: 'fictional-owner',
    parent_id: null,
    category_id: null,
    title: 'Write the project introduction',
    description: null,
    done_when: null,
    close_when_met: false,
    contract_verdict: null,
    status: 'todo',
    priority: 'medium',
    start_at: null,
    due_at: null,
    assignee_kind: 'human',
    assignee_user_id: null,
    effective_assignee_id: 'fictional-owner',
    position: 0,
    follow_owner: true,
    follow_assignee: false,
    created_by: 'user',
    execution_mode: 'react',
    status_changed_at: '2026-11-16T12:00:00Z',
    run_count: 0,
    run_claimed_at: null,
    last_run_at: null,
    last_run_outcome: null,
    last_run_error: null,
    last_run_tokens_in: null,
    last_run_tokens_out: null,
    last_run_tokens_cache: null,
    last_run_google_requests: null,
    last_run_cost_eur: null,
    total_tokens_in: 0,
    total_tokens_out: 0,
    total_tokens_cache: 0,
    total_google_requests: 0,
    total_cost_eur: 0,
    created_at: '2026-11-16T12:00:00Z',
    updated_at: '2026-11-16T12:00:00Z',
  };
}

test('history resumes the next step; a preparation can select a native ticket, change duration and cancel', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const state = workspace();
  state.intervals = [
    interval({
      phase: 'ended',
      duration_seconds: 1200,
      content: { ...words, next_step: 'Write the conclusion.' },
      ended_at: state.server_now,
    }),
  ];
  state.history_total = 1;
  const createdId = '00000000-0000-4000-8000-0000000000f2';
  const creations: FocusCreate[] = [];
  const commands: FocusCommand[] = [];
  const ticket = boardTicket();
  const board: BoardPage = {
    tickets: [ticket],
    total: 1,
    counts_by_status: { todo: 1 },
    lanes: [],
  };
  let boardReads = 0;
  await mockApi([
    { url: /\/api\/v1\/focus(?:\?.*)?$/, handler: route => route.fulfill({ json: state }) },
    { url: '**/api/v1/focus/shared', json: { server_now: state.server_now, rhythms: [] } },
    {
      url: /\/api\/v1\/workboard\/tickets(?:\?.*)?$/,
      handler: route => {
        boardReads += 1;
        return route.fulfill({ json: board });
      },
    },
    {
      url: '**/api/v1/focus/grants',
      method: 'POST',
      json: {
        resource_id: createdId,
        grant: 'inert-fixture',
        expires_at: interval().expires_at,
      },
    },
    {
      url: '**/api/v1/focus/intervals',
      method: 'POST',
      handler: route => {
        const body: FocusCreate = route.request().postDataJSON();
        creations.push(body);
        state.current = interval({
          id: createdId,
          content: body.content,
          duration_seconds: body.duration_seconds,
          ticket_id: body.ticket_id,
        });
        state.intervals.unshift(state.current);
        state.history_total += 1;
        return route.fulfill({
          json: {
            command_id: body.command_id,
            resource_id: createdId,
            result_id: createdId,
            revision: 1,
            replayed: false,
          },
        });
      },
    },
    {
      url: `**/api/v1/focus/intervals/${createdId}/commands`,
      method: 'POST',
      handler: route => {
        const body: FocusCommand = route.request().postDataJSON();
        commands.push(body);
        const current = state.current!;
        current.revision += 1;
        if (body.action === 'edit') {
          current.duration_seconds = body.duration_seconds!;
          current.content = body.content!;
        } else {
          expect(body.action).toBe('discard');
          current.phase = 'discarded';
          current.content = null;
          state.current = null;
        }
        return route.fulfill({
          json: {
            command_id: body.command_id,
            resource_id: createdId,
            result_id: createdId,
            revision: current.revision,
            replayed: false,
          },
        });
      },
    },
  ]);
  await page.goto('/en/dashboard/focus');
  await expect(
    page.getByRole('button', { name: 'Prepare a new session', exact: true })
  ).toBeVisible();
  await expect(page.getByLabel('My recap', { exact: true })).toHaveCount(0);
  await page.getByRole('tab', { name: 'History', exact: true }).click();
  await page.getByRole('button', { name: 'Complete recap', exact: true }).click();
  await expect(page.getByLabel('My next step', { exact: true })).toHaveValue(
    'Write the conclusion.'
  );
  await page.getByRole('tab', { name: 'History', exact: true }).click();
  await page.getByRole('button', { name: 'Prepare the next step', exact: true }).click();
  await expect(page.getByLabel('Step title', { exact: true })).toHaveValue('Write the conclusion.');
  await expect(page.getByLabel('Focus time (minutes)', { exact: true })).toHaveValue('20');
  await page.getByRole('button', { name: 'Cancel preparation', exact: true }).click();
  expect(creations).toHaveLength(0);
  // Cancelled, the seeded words leave: the page is back on a blank preparation.
  await expect(page.getByLabel('Session title', { exact: true })).toHaveValue('');
  await expect(
    page.getByRole('button', { name: 'Prepare a new session', exact: true })
  ).toBeDisabled();
  await page.getByLabel('Session title', { exact: true }).fill('Write a short introduction.');
  await page
    .getByRole('button', { name: 'Link a workboard ticket (optional)', exact: true })
    .click();
  await page.getByRole('button', { name: ticket.title, exact: true }).click();
  await expect(page.getByRole('button', { name: ticket.title, exact: true })).toHaveAttribute(
    'aria-pressed',
    'true'
  );
  await page.getByRole('button', { name: 'Prepare my session', exact: true }).click();
  await expect(page.getByRole('timer')).toHaveText('25:00');
  await page.getByText('Edit task and duration', { exact: true }).click();
  await page.getByLabel('Focus time (minutes)', { exact: true }).fill('35');
  await page.getByRole('button', { name: 'Save changes', exact: true }).click();
  await expect(page.getByRole('timer')).toHaveText('35:00');
  await page.getByRole('button', { name: 'Cancel preparation', exact: true }).click();
  await expect(
    page.getByRole('button', { name: 'Prepare a new session', exact: true })
  ).toBeVisible();
  expect(boardReads).toBeGreaterThan(0);
  expect(creations).toHaveLength(1);
  expect(creations[0].ticket_id).toBe(ticket.id);
  expect(commands.map(row => row.action)).toEqual(['edit', 'discard']);
  expect(commands[0].duration_seconds).toBe(2100);
});

test('deletion belongs to history and removes the session and its recap only after confirmation', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const state = workspace();
  state.intervals = [interval({ phase: 'ended', saved: true, ended_at: state.server_now })];
  state.history_total = 1;
  state.outcomes = [
    {
      id: 'saved',
      interval_id: intervalId,
      session: { id: intervalId, title: words.intention },
      created_at: state.server_now,
      revision: 1,
      ticket_id: null,
      coach: null,
      duration: { elapsed_seconds: 720, planned_seconds: 1500 },
      content: { ...words, recap: 'An introduction completed.', next_step: 'Add examples.' },
    },
  ];
  const commands: FocusCommand[] = [];
  await mockApi([
    { url: /\/api\/v1\/focus(?:\?.*)?$/, handler: route => route.fulfill({ json: state }) },
    { url: '**/api/v1/focus/shared', json: { server_now: state.server_now, rhythms: [] } },
    {
      url: `**/api/v1/focus/intervals/${intervalId}/commands`,
      method: 'POST',
      handler: route => {
        const body: FocusCommand = route.request().postDataJSON();
        commands.push(body);
        state.intervals = [];
        state.outcomes = [];
        state.history_total = 0;
        return route.fulfill({
          json: {
            command_id: body.command_id,
            resource_id: intervalId,
            result_id: intervalId,
            revision: 2,
            replayed: false,
          },
        });
      },
    },
  ]);
  await page.goto('/en/dashboard/focus');
  await page.getByRole('tab', { name: 'History', exact: true }).click();
  await expect(page.locator('time')).toHaveAttribute('datetime', state.server_now);
  await expect(page.getByRole('term')).toHaveText(['Time spent', 'Planned time', 'My next step']);
  await expect(page.getByRole('definition')).toHaveText(['12 min', '25 min', 'Add examples.']);
  await expect(page.getByRole('button', { name: 'Erase', exact: true })).toHaveCount(0);
  await page.getByRole('tab', { name: 'History', exact: true }).click();
  await expect(page.getByRole('heading', { name: words.intention, exact: true })).toHaveCount(1);
  await page.getByRole('button', { name: `Delete ${words.intention}`, exact: true }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Cancel', exact: true }).click();
  expect(commands).toHaveLength(0);
  await page.getByRole('button', { name: `Delete ${words.intention}`, exact: true }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: 'Erase', exact: true }).click();
  await expect(page.getByRole('heading', { name: words.intention, exact: true })).toHaveCount(0);
  expect(commands).toHaveLength(1);
  expect(commands[0]).toMatchObject({ action: 'delete', delete_saved: true });
  await page.getByRole('tab', { name: 'History', exact: true }).click();
  await expect(page.getByText('An introduction completed.', { exact: true })).toHaveCount(0);
});

test('preparation never starts a clock or calls a model; lost ACK retries the same act', async ({
  page,
  authenticate,
  mockApi,
  browserName,
}) => {
  await authenticate();
  const state = workspace();
  const creations: FocusCreate[] = [];
  const commands: FocusCommand[] = [];
  const modelRequests: string[] = [];
  page.on('request', request => {
    if (/\/(attempts|chat\/stream|live\/sessions)/.test(request.url()))
      modelRequests.push(request.url());
  });
  await mockApi([
    {
      url: /\/api\/v1\/focus(?:\?.*)?$/,
      handler: route => route.fulfill({ json: { ...state, server_now: new Date().toISOString() } }),
    },
    { url: '**/api/v1/focus/shared', json: { server_now: state.server_now, rhythms: [] } },
    {
      url: '**/api/v1/focus/grants',
      method: 'POST',
      json: {
        resource_id: intervalId,
        grant: 'inert-fixture',
        expires_at: new Date(Date.now() + 600000).toISOString(),
      },
    },
    {
      url: '**/api/v1/focus/intervals',
      method: 'POST',
      handler: async route => {
        const payload: FocusCreate = route.request().postDataJSON();
        creations.push(payload);
        state.intervals = [interval({ content: payload.content })];
        if (creations.length === 1) await route.abort('failed');
        else
          await route.fulfill({
            json: {
              command_id: payload.command_id,
              resource_id: intervalId,
              result_id: intervalId,
              revision: 1,
              replayed: true,
            },
          });
      },
    },
    {
      url: `**/api/v1/focus/intervals/${intervalId}/commands`,
      method: 'POST',
      handler: route => {
        const payload: FocusCommand = route.request().postDataJSON();
        commands.push(payload);
        state.intervals = [
          interval({
            revision: 2,
            phase: 'active',
            started_at: new Date().toISOString(),
            deadline_at: new Date(Date.now() + 1500000).toISOString(),
          }),
        ];
        return route.fulfill({
          json: {
            command_id: payload.command_id,
            resource_id: intervalId,
            result_id: intervalId,
            revision: 2,
            replayed: false,
          },
        });
      },
    },
  ]);
  await page.goto('/en/dashboard/focus');
  await waitForHydration(page, 'button');
  // With no session under way the page opens on a new preparation.
  await expect(page.getByLabel('Session title', { exact: true })).toBeVisible();
  await expect(
    page.getByRole('button', { name: 'Prepare a new session', exact: true })
  ).toBeDisabled();
  await expect(page.getByText('LIA can help you get started', { exact: true })).toBeVisible();
  await expect(page.getByLabel('My recap', { exact: true })).toHaveCount(0);
  if (browserName === 'chromium')
    await page.screenshot({
      path: test.info().outputPath('focus-preparation.png'),
      fullPage: true,
    });
  await page.getByLabel('Session title', { exact: true }).fill(words.intention);
  await page.getByRole('button', { name: 'Prepare my session', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Your session is ready' })).toBeVisible();
  await page.getByRole('button', { name: 'Check my request' }).click();
  await expect(page.getByRole('button', { name: 'Start focusing' })).toBeEnabled();
  expect(creations).toHaveLength(2);
  expect(creations[0]).toEqual(creations[1]);
  expect(commands).toHaveLength(0);
  expect(modelRequests).toEqual([]);
  await page.getByRole('button', { name: 'Start focusing' }).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Time to make progress' })).toBeVisible();
  await expect(page.getByLabel('My recap', { exact: true })).toHaveCount(0);
  if (browserName === 'chromium')
    await page.screenshot({
      path: test.info().outputPath('focus-active.png'),
      fullPage: true,
    });
  expect(commands.map(command => command.action)).toEqual(['start']);
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Time to make progress' })).toBeVisible();
  expect(commands).toHaveLength(1);
  expect(modelRequests).toEqual([]);
  const stored = await page.evaluate(() => JSON.stringify({ ...localStorage, ...sessionStorage }));
  expect(stored).not.toContain(words.intention);
});

test('the closing form saves the written recap in one explicit act and explains AI help', async ({
  page,
  authenticate,
  mockApi,
  browserName,
}) => {
  await authenticate();
  await page.setViewportSize({ width: 390, height: 844 });
  const state = workspace();
  state.current = interval({
    phase: 'active',
    started_at: state.server_now,
    deadline_at: new Date(Date.now() + 900000).toISOString(),
  });
  state.intervals = [state.current];
  state.history_total = 1;
  const commands: FocusCommand[] = [];
  const help: CoachRequest[] = [];
  await mockApi([
    { url: /\/api\/v1\/focus(?:\?.*)?$/, handler: route => route.fulfill({ json: state }) },
    { url: '**/api/v1/focus/shared', json: { server_now: state.server_now, rhythms: [] } },
    {
      url: `**/api/v1/focus/intervals/${intervalId}/attempts`,
      method: 'POST',
      handler: route => {
        help.push(route.request().postDataJSON());
        state.attempts = [
          {
            id: 'recap-help',
            interval_id: intervalId,
            purpose: 'recap',
            run_id: 'recap-run',
            phase: 'closed',
            outcome: 'answered',
            revoked: false,
            usage_state: 'available',
            cost_eur: 0.001,
            decision_available: true,
            expires_at: interval().expires_at,
            answer: {
              suggestion: 'Your introduction is ready.',
              next_step: 'Choose two examples.',
            },
          },
        ];
        return route.fulfill({ json: state.attempts[0] });
      },
    },
    {
      url: `**/api/v1/focus/intervals/${intervalId}/commands`,
      method: 'POST',
      handler: route => {
        const body: FocusCommand = route.request().postDataJSON();
        commands.push(body);
        if (body.action === 'finish') {
          state.intervals = [
            interval({ phase: 'stopped', revision: 2, ended_at: state.server_now }),
          ];
          state.current = null;
          return route.fulfill({
            json: {
              command_id: body.command_id,
              resource_id: intervalId,
              result_id: intervalId,
              revision: 2,
              replayed: false,
            },
          });
        }
        expect(body.action).toBe('save');
        expect(body.content?.recap).toBe('Finished the introduction.');
        state.intervals[0].saved = true;
        state.intervals[0].revision += 1;
        state.outcomes = [
          {
            id: 'kept-recap',
            interval_id: intervalId,
            session: { id: intervalId, title: words.intention },
            revision: 1,
            created_at: state.server_now,
            content: body.content!,
            ticket_id: null,
            coach: null,
            duration: { elapsed_seconds: 720, planned_seconds: 1500 },
          },
        ];
        return route.fulfill({
          json: {
            command_id: body.command_id,
            resource_id: intervalId,
            result_id: 'kept-recap',
            revision: 2,
            replayed: false,
          },
        });
      },
    },
  ]);
  await page.goto('/en/dashboard/focus');
  await page.getByRole('button', { name: 'I’m done for now', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Take stock at your own pace' })).toBeVisible();
  await page.getByLabel('My recap', { exact: true }).fill('Finished the introduction.');
  await page.getByRole('button', { name: 'Help me take stock', exact: true }).click();
  await expect(page.getByLabel('What you would like to tell LIA', { exact: true })).toHaveValue(
    `${words.intention}\n\nFinished the introduction.`
  );
  await page.getByRole('button', { name: 'Ask LIA', exact: true }).click();
  await page.getByRole('button', { name: 'Use this next step', exact: true }).click();
  await expect(page.getByLabel('My recap', { exact: true })).toHaveValue(
    'Finished the introduction.'
  );
  await expect(page.getByLabel('My next step', { exact: true })).toHaveValue(
    'Choose two examples.'
  );
  expect(help).toHaveLength(1);
  expect(help[0].selected_text).toContain('Finished the introduction.');
  await expect(
    page.getByText(
      'Describe what you did. LIA can help summarize your progress and choose what comes next.'
    )
  ).toBeVisible();
  const a11y = await new AxeBuilder({ page }).include('main').analyze();
  expect(a11y.violations).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  if (browserName === 'chromium')
    await page.screenshot({
      path: test.info().outputPath('focus-recap-mobile.png'),
      fullPage: true,
    });
  await page.getByRole('button', { name: 'Keep my recap', exact: true }).click();
  await expect(page.getByText('Recap saved. Find it in History.')).toBeVisible();
  await page.getByRole('tab', { name: 'History' }).click();
  await page.getByRole('button', { name: /^Actions —/ }).click();
  await page.getByRole('menuitem', { name: 'View recap', exact: true }).click();
  await expect(
    page.getByRole('dialog').getByText('Finished the introduction.', { exact: true })
  ).toBeVisible();
  expect(commands.map(command => command.action)).toEqual(['finish', 'save']);
  await expect(page.getByRole('dialog').locator('time')).toBeVisible();
  await expect(
    page.getByRole('dialog').getByText('Choose two examples.', { exact: true })
  ).toBeVisible();
  await expect(page.getByRole('button', { name: 'Erase', exact: true })).toHaveCount(0);
  await page
    .getByRole('dialog')
    .getByRole('button', { name: 'Prepare the next step', exact: true })
    .click();
  await expect(page.getByLabel('Step title', { exact: true })).toHaveValue('Choose two examples.');
  expect(commands.map(command => command.action)).toEqual(['finish', 'save']);
});

test('retained copies and unclosed erased executions stay usable with capabilities off at 320px', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  await page.setViewportSize({ width: 320, height: 900 });
  const state = workspace();
  state.can_create = state.can_coach = false;
  state.outcomes = [
    {
      id: 'copy',
      interval_id: null,
      session: { id: intervalId, title: words.intention },
      revision: 1,
      created_at: state.server_now,
      content: { ...words },
      ticket_id: null,
      coach: null,
      duration: { elapsed_seconds: 720, planned_seconds: 1500 },
    },
  ];
  state.attempts = [
    {
      id: 'attempt',
      interval_id: 'erased',
      run_id: 'run',
      phase: 'running',
      outcome: 'pending',
      purpose: null,
      revoked: false,
      usage_state: 'unavailable',
      cost_eur: null,
      decision_available: false,
      answer: null,
      expires_at: null,
    },
  ];
  let cancellations = 0;
  await mockApi([
    { url: /\/api\/v1\/focus(?:\?.*)?$/, handler: route => route.fulfill({ json: state }) },
    { url: '**/api/v1/focus/shared', json: { server_now: state.server_now, rhythms: [] } },
    {
      url: '**/api/v1/focus/attempts/attempt',
      method: 'DELETE',
      handler: route => {
        cancellations += 1;
        state.attempts[0].revoked = true;
        return route.fulfill({ status: 204 });
      },
    },
  ]);
  await page.goto('/en/dashboard/focus');
  await page.getByRole('tab', { name: 'History' }).click();
  await expect(page.getByRole('heading', { name: words.intention })).toBeVisible();
  await page.getByRole('tab', { name: 'My session', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Prepare my session' })).toHaveCount(0);
  await page.getByRole('tab', { name: 'History', exact: true }).click();
  await page.getByRole('button', { name: 'Cancel this request', exact: true }).click();
  expect(cancellations).toBe(1);
  await expect(page.getByRole('button', { name: 'Cancel this request', exact: true })).toHaveCount(
    0
  );
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const result = await new AxeBuilder({ page }).include('main').analyze();
  expect(result.violations).toEqual([]);
});

test('an invitation is visible and can be declined without creating a personal interval', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const state = workspace();
  let declined = false;
  await mockApi([
    { url: /\/api\/v1\/focus(?:\?.*)?$/, json: state },
    {
      url: '**/api/v1/focus/shared',
      handler: route =>
        route.fulfill({
          json: {
            server_now: state.server_now,
            rhythms: declined
              ? []
              : [
                  {
                    id: 'rhythm',
                    revision: 1,
                    state: 'lobby',
                    membership: 'invited',
                    duration_seconds: 1500,
                    deadline_at: null,
                    valid_until: new Date(Date.now() + 45000).toISOString(),
                    admission_closed: false,
                    participants: [{ id: 'peer', name: 'Fictional Peer', organizer: true }],
                  },
                ],
          },
        }),
    },
    {
      url: '**/api/v1/focus/shared/rhythm/commands',
      method: 'POST',
      handler: route => {
        const payload = route.request().postDataJSON();
        expect(payload.action).toBe('leave');
        declined = true;
        return route.fulfill({
          json: {
            command_id: payload.command_id,
            resource_id: 'rhythm',
            result_id: 'rhythm',
            revision: 2,
            replayed: false,
          },
        });
      },
    },
  ]);
  await page.goto('/en/dashboard/focus');
  await expect(page.getByText('Fictional Peer', { exact: false })).toBeVisible();
  await page.getByRole('button', { name: 'Decline', exact: true }).click();
  await expect(page.getByText('Fictional Peer', { exact: false })).toHaveCount(0);
  expect(declined).toBe(true);
});

test('French preparation asks LIA only on an explicit click without an extra consent checkbox', async ({
  page,
  authenticate,
  mockApi,
  browserName,
}) => {
  await authenticate({ language: 'fr' });
  const state = workspace();
  state.current = interval();
  state.intervals = [state.current];
  state.history_total = 1;
  const sent: unknown[] = [];
  await mockApi([
    { url: /\/api\/v1\/focus(?:\?.*)?$/, handler: route => route.fulfill({ json: state }) },
    { url: '**/api/v1/focus/shared', json: { server_now: state.server_now, rhythms: [] } },
    {
      url: `**/api/v1/focus/intervals/${intervalId}/attempts`,
      method: 'POST',
      handler: route => {
        sent.push(route.request().postDataJSON());
        state.attempts = [
          {
            id: 'help',
            interval_id: intervalId,
            purpose: 'prepare',
            run_id: 'focus_help',
            phase: 'closed',
            outcome: 'answered',
            revoked: false,
            usage_state: 'available',
            cost_eur: 0.001,
            decision_available: true,
            answer: {
              suggestion: 'Commencez par écrire trois idées pour votre introduction.',
              next_step: 'Choisissez l’idée principale.',
            },
            expires_at: interval().expires_at,
          },
        ];
        return route.fulfill({ json: state.attempts[0] });
      },
    },
  ]);
  await page.goto('/fr/dashboard/focus');
  await expect(page.getByRole('heading', { name: 'Ta séance est prête' })).toBeVisible();
  await expect(
    page.getByText(
      'LIA peut découper ta tâche et proposer une première action réalisable pendant cette séance.'
    )
  ).toBeVisible();
  await page.getByRole('button', { name: 'M’aider à trouver un premier pas' }).click();
  await page
    .getByLabel('Ce que tu souhaites expliquer à LIA', { exact: true })
    .fill('Je dois rédiger une introduction, mais je ne sais pas par où commencer.');
  const ask = page.getByRole('button', { name: 'Demander à LIA', exact: true });
  await expect(page.getByRole('checkbox', { name: /aide IA payante/ })).toHaveCount(0);
  expect(sent).toHaveLength(0);
  await expect(ask).toBeEnabled();
  if (browserName === 'chromium')
    await page.screenshot({
      path: test.info().outputPath('focus-aide-fr.png'),
      fullPage: true,
    });
  await ask.click();
  await expect(
    page.getByText('Commencez par écrire trois idées pour votre introduction.')
  ).toBeVisible();
  await expect(page.getByRole('button', { name: 'Commencer à me concentrer' })).toBeEnabled();
  expect(sent).toHaveLength(1);
  expect(sent[0]).toMatchObject({ purpose: 'prepare', consent: true, wait_seconds: 80 });
  const a11y = await new AxeBuilder({ page }).include('main').analyze();
  expect(a11y.violations).toEqual([]);
});
