/**
 * Focusing with others, from each seat: the host opens a session, invites and
 * starts; a guest reads who asks, consents and joins. Every act says what it did
 * where it was asked. Hermetic HTTP: no peer, no model, no notification.
 */
import AxeBuilder from '@axe-core/playwright';
import { test, expect, idleNotificationStream } from '../fixtures';
import { appConfig } from '../fixtures/dashboard-shell';
import type { ConnectionView } from '../../src/hooks/usePeerConnections';
import type {
  FocusInterval,
  FocusRhythm,
  FocusShared,
  FocusWorkspace,
  RhythmCommand,
  RhythmCreate,
} from '../../src/types/focus';

const intervalId = '00000000-0000-4000-8000-0000000000f1';
const rhythmId = '00000000-0000-4000-8000-0000000000d1';
const CONSENT =
  'I agree to share this session with its current participants and those who join it later, all connected to one another.';
const REFUSED = 'This change could not be saved. The view has refreshed; you can try again.';
/** What the server answers for each invited connection: the rule, by its code. */
const REFUSALS: Readonly<Record<string, { status: number; code: string }>> = {
  p2: { status: 409, code: 'focus_invitation_already_used' },
  p3: { status: 404, code: 'focus_shared_unavailable' },
};

function prepared(): FocusInterval {
  return {
    duration: { elapsed_seconds: 0, planned_seconds: 1500 },
    created_at: new Date().toISOString(),
    saved: false,
    session: { id: intervalId, title: 'Write the project introduction' },
    id: intervalId,
    revision: 4,
    phase: 'prepared',
    reason: null,
    duration_seconds: 1500,
    started_at: null,
    deadline_at: null,
    paused_at: null,
    ended_at: null,
    expires_at: new Date(Date.now() + 86400000).toISOString(),
    ticket_id: null,
    content: {
      intention: 'Write the project introduction',
      recap: '',
      next_step: '',
      self_report: 'unset',
    },
  };
}

function workspace(): FocusWorkspace {
  const current = prepared();
  return {
    server_now: new Date().toISOString(),
    can_create: true,
    can_coach: false,
    current,
    history_total: 1,
    history_offset: 0,
    history_limit: 20,
    intervals: [current],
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

function connection(peerId: string, name: string): ConnectionView {
  return {
    id: `connection-${peerId}`,
    peer_id: peerId,
    peer_display_name: name,
    peer_email_hint: 'f***@example.org',
    peer_email: null,
    status: 'accepted',
    direction: 'outgoing',
    requested_at: '2026-10-01T10:00:00Z',
    responded_at: '2026-10-01T11:00:00Z',
    context_message: null,
    my_shares: [],
    their_shares: [],
  };
}

function rhythm(overrides: Partial<FocusRhythm> = {}): FocusRhythm {
  return {
    id: rhythmId,
    revision: 1,
    state: 'lobby',
    membership: 'joined',
    duration_seconds: 1500,
    deadline_at: null,
    valid_until: new Date(Date.now() + 600000).toISOString(),
    admission_closed: false,
    participants: [],
    ...overrides,
  };
}

const peersOn = {
  url: '**/api/v1/config',
  json: { ...appConfig, features: { ...appConfig.features, peers_enabled: true } },
};
const receipt = (command: string, revision: number) => ({
  command_id: command,
  resource_id: rhythmId,
  result_id: rhythmId,
  revision,
  replayed: false,
});

test('a host opens a session, invites and starts, and each invitation says what became of it', async ({
  page,
  authenticate,
  mockApi,
}, testInfo) => {
  const user = await authenticate();
  const state = workspace();
  const shared: FocusShared = { server_now: state.server_now, rhythms: [] };
  const created: RhythmCreate[] = [];
  const commands: RhythmCommand[] = [];
  await mockApi([
    idleNotificationStream,
    peersOn,
    { url: /\/api\/v1\/focus(?:\?.*)?$/, handler: route => route.fulfill({ json: state }) },
    {
      url: '**/api/v1/focus/shared',
      handler: route => {
        if (route.request().method() === 'GET') return route.fulfill({ json: shared });
        const body: RhythmCreate = route.request().postDataJSON();
        created.push(body);
        shared.rhythms = [
          rhythm({ participants: [{ id: user.id, name: 'Fictional Owner', organizer: true }] }),
        ];
        return route.fulfill({ json: receipt(body.command_id, 1) });
      },
    },
    {
      url: '**/api/v1/focus/shared/grants',
      method: 'POST',
      json: {
        resource_id: rhythmId,
        grant: 'inert-fixture',
        expires_at: new Date(Date.now() + 600000).toISOString(),
      },
    },
    {
      url: '**/api/v1/peers/connections',
      json: [
        connection('p1', 'Camille Martin'),
        connection('p2', 'Léa Dubois'),
        connection('p3', 'Tom Bernard'),
      ],
    },
    {
      url: `**/api/v1/focus/shared/${rhythmId}/commands`,
      method: 'POST',
      handler: route => {
        const body: RhythmCommand = route.request().postDataJSON();
        commands.push(body);
        const refusal = body.action === 'invite' ? REFUSALS[body.peer_id ?? ''] : undefined;
        if (refusal)
          return route.fulfill({
            status: refusal.status,
            json: { detail: { error_code: refusal.code } },
          });
        return route.fulfill({ json: receipt(body.command_id, 2) });
      },
    },
  ]);
  await page.goto('/en/dashboard/focus');
  // Folded, the block already says what it is and what the others will see.
  const fold = page.locator('summary').filter({ hasText: 'Focus together' });
  await expect(fold).toContainText('They see who is participating, never your task or notes.');
  await fold.click();
  const guide = page.getByRole('list', { name: 'Steps to focus together', exact: true });
  await expect(guide.locator('> li > div > p:first-child')).toHaveText([
    'Open the session',
    'Invite your connections',
    'Start for everyone',
  ]);
  await expect(guide.locator('> li[aria-current="step"]')).toHaveCount(1);

  // The consent belongs to this act: asked for too early, the act says what is missing.
  const open = page.getByRole('button', { name: 'Open the shared session', exact: true });
  await open.click();
  await expect(page.getByText('Tick the box to continue.', { exact: true })).toBeVisible();
  expect(created).toHaveLength(0);
  await page.getByRole('checkbox', { name: CONSENT, exact: true }).check();
  await open.click();
  await expect(page.getByRole('list', { name: 'Your connections', exact: true })).toBeVisible();
  expect(created).toHaveLength(1);
  expect(created[0]).toMatchObject({
    interval_id: intervalId,
    interval_revision: 4,
    future_admissions: true,
    grant: 'inert-fixture',
  });
  await expect(page.getByText('You · Organizer', { exact: true })).toBeVisible();

  const people = page.getByRole('list', { name: 'Your connections', exact: true });
  const row = (name: string) => people.getByRole('listitem').filter({ hasText: name });
  // Sent: the row says so and offers nothing more.
  await people.getByRole('button', { name: 'Invite Camille Martin', exact: true }).click();
  await expect(row('Camille Martin').getByRole('status')).toHaveText('Invitation sent');
  await expect(row('Camille Martin').getByRole('button')).toHaveCount(0);
  // Refused by a rule: the row says which, from the keyboard as well, and the
  // page's generic notice stays silent about a refusal already explained.
  await people.getByRole('button', { name: 'Invite Léa Dubois', exact: true }).focus();
  await page.keyboard.press('Enter');
  await expect(row('Léa Dubois').getByRole('status')).toHaveText(
    'An invitation to this session was already sent to this person.'
  );
  await expect(row('Léa Dubois').getByRole('button')).toHaveCount(0);
  await people.getByRole('button', { name: 'Invite Tom Bernard', exact: true }).click();
  await expect(row('Tom Bernard').getByRole('status')).toHaveText(
    'This person must first be connected to every participant.'
  );
  await expect(page.getByText(REFUSED, { exact: true })).toHaveCount(0);
  expect(commands.map(command => [command.action, command.peer_id])).toEqual([
    ['invite', 'p1'],
    ['invite', 'p2'],
    ['invite', 'p3'],
  ]);

  for (const dark of [false, true]) {
    await page.evaluate(value => document.documentElement.classList.toggle('dark', value), dark);
    expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({
      path: testInfo.outputPath(`together-host-${dark ? 'dark' : 'light'}.png`),
      fullPage: true,
    });
  }
  await page.setViewportSize({ width: 320, height: 800 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.setViewportSize({ width: 1280, height: 900 });

  await page.getByRole('button', { name: 'Start the session and my timer', exact: true }).click();
  await expect.poll(() => commands.at(-1)?.action).toBe('participate');
  expect(commands.at(-1)).toMatchObject({ interval_id: intervalId, interval_revision: 4 });
});

test('a guest reads who invites them, consents to join and starts with the remaining time', async ({
  page,
  authenticate,
  mockApi,
}, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const user = await authenticate();
  const state = workspace();
  const host = { id: 'host', name: 'Fictional Host', organizer: true };
  const me = { id: user.id, name: 'Fictional Owner', organizer: false };
  const shared: FocusShared = {
    server_now: state.server_now,
    rhythms: [
      rhythm({
        membership: 'invited',
        participants: [host, { id: 'p2', name: 'Léa Dubois', organizer: false }],
      }),
    ],
  };
  const commands: RhythmCommand[] = [];
  await mockApi([
    idleNotificationStream,
    peersOn,
    { url: /\/api\/v1\/focus(?:\?.*)?$/, handler: route => route.fulfill({ json: state }) },
    { url: '**/api/v1/focus/shared', handler: route => route.fulfill({ json: shared }) },
    {
      url: `**/api/v1/focus/shared/${rhythmId}/commands`,
      method: 'POST',
      handler: route => {
        const body: RhythmCommand = route.request().postDataJSON();
        commands.push(body);
        if (body.action === 'admit')
          shared.rhythms = [rhythm({ revision: 2, participants: [host, me] })];
        return route.fulfill({ json: receipt(body.command_id, 2) });
      },
    },
  ]);
  await page.goto('/en/dashboard/focus');
  // An invitation opens the block by itself and names who asks, once.
  await expect(
    page.getByText('Fictional Host invites you to focus together', { exact: true })
  ).toBeVisible();
  await expect(page.getByText('Fictional Host', { exact: false })).toHaveCount(1);
  await expect(page.getByText('Already in the session: Léa Dubois', { exact: true })).toBeVisible();
  const guide = page.getByRole('list', { name: 'Steps to focus together', exact: true }).first();
  await expect(guide.locator('> li[aria-current="step"] > div > p:first-child')).toHaveText(
    'Join the session'
  );
  // Opening one's own session waits behind a fold: one consent on screen, the invitation's.
  await expect(
    page.locator('summary').filter({ hasText: 'Or open my own shared session' })
  ).toBeVisible();
  await expect(page.getByRole('checkbox', { name: CONSENT, exact: true })).toHaveCount(1);
  expect((await new AxeBuilder({ page }).include('main').analyze()).violations).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: testInfo.outputPath('together-guest-phone.png'), fullPage: true });

  const accept = page.getByRole('button', { name: 'Accept the invitation', exact: true });
  await accept.click();
  await expect(page.getByText('Tick the box to continue.', { exact: true })).toBeVisible();
  expect(commands).toHaveLength(0);
  await page.getByRole('checkbox', { name: CONSENT, exact: true }).check();
  await accept.click();
  // Joined, the lobby still closed: the guide says who is awaited, and offers no start.
  await expect(
    page.getByText(
      'Fictional Host has not started the session yet. As soon as they do, you can start your timer here.',
      { exact: true }
    )
  ).toBeVisible();
  expect(commands).toHaveLength(1);
  expect(commands[0]).toMatchObject({
    action: 'admit',
    interval_id: intervalId,
    interval_revision: 4,
    future_admissions: true,
  });
  await expect(page.getByText('You', { exact: true })).toBeVisible();
  await expect(
    page.getByRole('button', { name: 'Start my timer with the remaining time', exact: true })
  ).toHaveCount(0);

  // The host starts: the common end is set, and the guest's own start is offered.
  shared.rhythms = [
    rhythm({
      revision: 3,
      state: 'running',
      deadline_at: new Date(Date.now() + 1200000).toISOString(),
      participants: [host, me],
    }),
  ];
  await page.evaluate(() => window.dispatchEvent(new Event('online')));
  await page
    .getByRole('button', { name: 'Start my timer with the remaining time', exact: true })
    .click();
  await expect.poll(() => commands.at(-1)?.action).toBe('participate');
});
