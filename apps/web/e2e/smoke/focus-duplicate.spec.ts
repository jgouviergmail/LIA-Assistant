/**
 * A finished Focus session run again: from the history or from a kept recap, a
 * NEW and independent session opens prepared with the same title and planned
 * time, editable before anything starts. No clock starts, no lineage is named.
 */
import AxeBuilder from '@axe-core/playwright';
import { test, expect, idleNotificationStream } from '../fixtures';
import type {
  FocusCreate,
  FocusInterval,
  FocusOutcome,
  FocusWorkspace,
} from '../../src/types/focus';
import { suiteNow } from '../fixtures/clock';

const FINISHED = '00000000-0000-4000-8000-0000000000f1';
const RECAP = '00000000-0000-4000-8000-0000000000f5';
const CREATED = '00000000-0000-4000-8000-0000000000f9';
const session = { id: FINISHED, title: 'Write the project introduction' };
const words = {
  intention: 'Write the project introduction',
  recap: 'The outline is done.',
  next_step: 'Draft the first section.',
  self_report: 'progress',
} as const;

function finishedInterval(now: number): FocusInterval {
  return {
    duration: { elapsed_seconds: 2400, planned_seconds: 2700 },
    created_at: new Date(now - 3600000).toISOString(),
    saved: true,
    session,
    id: FINISHED,
    revision: 4,
    phase: 'ended',
    reason: 'deadline',
    duration_seconds: 2700,
    started_at: new Date(now - 3600000).toISOString(),
    deadline_at: new Date(now - 900000).toISOString(),
    paused_at: null,
    ended_at: new Date(now - 900000).toISOString(),
    expires_at: new Date(now + 86400000).toISOString(),
    ticket_id: null,
    content: { ...words },
  };
}

function keptRecap(now: number): FocusOutcome {
  return {
    duration: { elapsed_seconds: 2400, planned_seconds: 2700 },
    session,
    interval_id: FINISHED,
    id: RECAP,
    revision: 2,
    created_at: new Date(now - 600000).toISOString(),
    content: { ...words },
    ticket_id: null,
    coach: null,
  };
}

function workspace(now: number): FocusWorkspace {
  return {
    server_now: new Date(now).toISOString(),
    can_create: true,
    can_coach: false,
    current: null,
    history_total: 1,
    history_offset: 0,
    history_limit: 20,
    intervals: [finishedInterval(now)],
    outcomes: [keptRecap(now)],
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

test('a finished session is duplicated from the history and from its kept recap as a new, independent one', async ({
  page,
  authenticate,
  mockApi,
}) => {
  await authenticate();
  const now = suiteNow();
  const state = workspace(now);
  const creations: FocusCreate[] = [];
  const commands: string[] = [];
  page.on('request', request => {
    if (request.method() === 'POST' && request.url().includes('/commands'))
      commands.push(request.url());
  });
  await mockApi([
    idleNotificationStream,
    { url: /\/api\/v1\/focus(?:\?.*)?$/, handler: route => route.fulfill({ json: state }) },
    { url: '**/api/v1/focus/shared', json: { server_now: state.server_now, rhythms: [] } },
    {
      url: '**/api/v1/focus/grants',
      method: 'POST',
      json: {
        resource_id: CREATED,
        grant: 'inert-fixture',
        expires_at: new Date(now + 600000).toISOString(),
      },
    },
    {
      url: '**/api/v1/focus/intervals',
      method: 'POST',
      handler: route => {
        const body: FocusCreate = route.request().postDataJSON();
        creations.push(body);
        state.current = {
          ...finishedInterval(now),
          id: CREATED,
          session: { id: CREATED, title: body.content.intention },
          saved: false,
          revision: 1,
          phase: 'prepared',
          reason: null,
          duration: null,
          duration_seconds: body.duration_seconds,
          started_at: null,
          deadline_at: null,
          ended_at: null,
          content: body.content,
        };
        state.intervals = [state.current, ...state.intervals];
        return route.fulfill({
          json: {
            command_id: body.command_id,
            resource_id: CREATED,
            result_id: CREATED,
            revision: 1,
            replayed: false,
          },
        });
      },
    },
  ]);
  await page.goto('/en/dashboard/focus');
  await page.getByRole('tab', { name: 'History', exact: true }).click();

  // From the kept recap: the same session again, never its next step.
  await page.getByRole('button', { name: 'View recap', exact: true }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('button', { name: 'Duplicate this session', exact: true }).click();
  const title = page.getByLabel('Session title', { exact: true });
  await expect(title).toHaveValue('Write the project introduction');
  await expect(page.getByLabel('Focus time (minutes)', { exact: true })).toHaveValue('45');
  // An independent session: nothing says it continues another one.
  await expect(page.getByText(/part of/i)).toHaveCount(0);
  await page.getByRole('button', { name: 'Cancel preparation', exact: true }).click();

  // From the history row: the same settings, editable before anything starts.
  await page.getByRole('tab', { name: 'History', exact: true }).click();
  await page
    .getByRole('button', { name: 'Duplicate Write the project introduction', exact: true })
    .click();
  await expect(title).toHaveValue('Write the project introduction');
  const duration = page.getByLabel('Focus time (minutes)', { exact: true });
  await expect(duration).toHaveValue('45');
  await expect(page.getByRole('heading', { level: 1, name: 'Focus', exact: true })).toBeFocused();
  const results = await new AxeBuilder({ page }).include('main').analyze();
  expect(results.violations).toEqual([]);

  await title.fill('Write the project introduction, again');
  await duration.fill('30');
  expect(creations).toEqual([]);
  await page.getByRole('button', { name: 'Prepare my session', exact: true }).click();
  await expect.poll(() => creations.length).toBe(1);
  // A brand-new session on the wire: no source named, the edited settings, nothing started.
  expect(creations[0]).not.toHaveProperty('resume_from');
  expect(creations[0].duration_seconds).toBe(1800);
  expect(creations[0].ticket_id).toBeNull();
  expect(creations[0].content).toMatchObject({
    intention: 'Write the project introduction, again',
    recap: '',
    next_step: '',
  });
  expect(commands).toEqual([]);
});
