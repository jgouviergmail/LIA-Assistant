import { cleanup, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { PeerRecipientsState } from '@/hooks/usePeerRecipients';
import type { FocusInterval, FocusRhythm } from '@/types/focus';
import { FocusSharedPanel, type FocusSharing } from '../FocusSharedPanel';

/** A key, followed by the values a sentence was given, so a name or an hour can be read. */
vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({
    t: (key: string, values?: Record<string, string>) =>
      values ? `${key}[${Object.values(values).join('|')}]` : key,
  }),
}));
vi.mock('@/hooks/useAppConfig', () => ({ useAppConfig: () => ({ config: null }) }));
vi.mock('@/lib/peers/image-share', () => ({ peersAvailable: () => true }));
const peers = vi.hoisted(() => ({
  state: { recipients: [], loading: false, error: null } as PeerRecipientsState,
}));
vi.mock('@/hooks/usePeerRecipients', () => ({ usePeerRecipientsState: () => peers.state }));

afterEach(() => {
  cleanup();
  peers.state = { recipients: [], loading: false, error: null };
});

const NOW = Date.parse('2026-11-17T16:00:00Z');
const OWNER = 'owner';
const HOST = { id: 'host', name: 'Fictional Host', organizer: true };
const ME = { id: OWNER, name: 'Fictional Owner', organizer: false };

function connection(id: string, name: string): PeerRecipientsState['recipients'][number] {
  return {
    id: `connection-${id}`,
    peer_id: id,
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
    id: 'rhythm',
    revision: 3,
    state: 'lobby',
    membership: 'joined',
    duration_seconds: 1500,
    deadline_at: null,
    valid_until: '2026-11-17T17:00:00Z',
    admission_closed: false,
    participants: [HOST, ME],
    ...overrides,
  };
}

function prepared(): FocusInterval {
  return {
    duration: { elapsed_seconds: 0, planned_seconds: 1500 },
    session: { id: 'interval', title: 'Write the introduction' },
    created_at: '2026-11-17T15:55:00Z',
    saved: false,
    id: 'interval',
    revision: 7,
    phase: 'prepared',
    reason: null,
    duration_seconds: 1500,
    started_at: null,
    deadline_at: null,
    paused_at: null,
    ended_at: null,
    expires_at: '2026-11-18T15:55:00Z',
    ticket_id: null,
    content: {
      intention: 'Write the introduction',
      recap: '',
      next_step: '',
      self_report: 'unset',
    },
  };
}

/** The panel's whole contract; each write answers what the test decides. */
function controller(rhythms: FocusRhythm[], overrides: Partial<FocusSharing> = {}): FocusSharing {
  return {
    data: undefined,
    status: 'idle',
    now: NOW,
    shared: { server_now: new Date(NOW).toISOString(), rhythms },
    createRhythm: vi.fn<FocusSharing['createRhythm']>().mockResolvedValue(true),
    rhythmCommand: vi.fn<FocusSharing['rhythmCommand']>().mockResolvedValue(true),
    lastRefusal: () => null,
    ...overrides,
  };
}

/** What the workspace publishes when a new session may be created. */
function creating(): FocusSharing['data'] {
  return {
    server_now: new Date(NOW).toISOString(),
    can_create: true,
    can_coach: false,
    intervals: [],
    current: null,
    history_total: 0,
    history_offset: 0,
    history_limit: 20,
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

function panel(focus: FocusSharing, interval?: FocusInterval, timezone = 'Europe/Paris') {
  return render(
    <FocusSharedPanel
      focus={focus}
      interval={interval}
      ownerId={OWNER}
      timezone={timezone}
      lng="en"
    />
  );
}

/** The guide as a reader meets it: each step's title and whether it asks for them now. */
function steps(): string[] {
  const guide = screen.getAllByRole('list', { name: 'focus.together.steps_label' })[0];
  return within(guide)
    .getAllByRole('listitem')
    .filter(step => step.parentElement === guide)
    .map(step => {
      const title = step.querySelector('p')?.textContent ?? '';
      return step.getAttribute('aria-current') === 'step' ? `> ${title}` : title;
    });
}

describe('opening a shared session', () => {
  it('stays folded until asked, saying what it is and what the others will see', async () => {
    const user = userEvent.setup();
    panel(controller([], { data: creating() }), prepared());
    expect(screen.getByText('focus.shared_notice')).toBeVisible();
    expect(screen.queryByRole('list')).not.toBeInTheDocument();
    await user.click(screen.getByText('focus.shared'));
    expect(steps()).toEqual([
      '> focus.together.step_open',
      'focus.together.step_invite',
      'focus.together.step_start',
    ]);
  });

  it('asks for the consent right above its act and says so when it is missing', async () => {
    const user = userEvent.setup();
    const focus = controller([], { data: creating() });
    const interval = prepared();
    panel(focus, interval);
    await user.click(screen.getByText('focus.shared'));
    const open = screen.getByRole('button', { name: 'focus.create_rhythm' });
    await user.click(open);
    expect(focus.createRhythm).not.toHaveBeenCalled();
    expect(screen.getByRole('status')).toHaveTextContent('focus.together.consent_nudge');
    // The act is available, not greyed: it explains, and hands the focus to the box.
    expect(open).not.toHaveAttribute('aria-disabled', 'true');
    expect(open).toHaveAccessibleDescription('focus.together.consent_nudge');
    expect(screen.getByRole('checkbox', { name: 'focus.shared_consent' })).toHaveFocus();
    await user.click(screen.getByRole('checkbox', { name: 'focus.shared_consent' }));
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
    await user.click(open);
    expect(focus.createRhythm).toHaveBeenCalledExactlyOnceWith(interval, true);
  });

  it('offers nothing when no session is prepared and nobody invited the reader', () => {
    const { container } = panel(controller([], { data: creating() }));
    expect(container).toBeEmptyDOMElement();
  });
});

describe('the host in the lobby', () => {
  const lobby = () => rhythm({ participants: [{ ...ME, organizer: true }] });

  it('reads its guide in order: opened, then people to invite, then the start', () => {
    peers.state = { recipients: [connection('p1', 'Camille')], loading: false, error: null };
    panel(controller([lobby()]), prepared());
    expect(steps()).toEqual([
      'focus.together.step_open (focus.together.step_done)',
      '> focus.together.step_invite',
      '> focus.together.step_start',
    ]);
    // The reader is shown as themselves, and their role in words.
    expect(screen.getByText('focus.together.you · focus.host')).toBeVisible();
  });

  it('states on each row what became of its invitation', async () => {
    const user = userEvent.setup();
    peers.state = {
      recipients: [connection('p1', 'Camille'), connection('p2', 'Tom')],
      loading: false,
      error: null,
    };
    const session = lobby();
    const focus = controller([session]);
    panel(focus, prepared());
    const people = screen.getByRole('list', { name: 'focus.together.people' });
    const [camille, tom] = within(people).getAllByRole('listitem');
    await user.click(within(camille).getByRole('button', { name: 'focus.invite_name[Camille]' }));
    // The row owns its refusal: the command is asked to keep the page's notice silent.
    expect(focus.rhythmCommand).toHaveBeenCalledExactlyOnceWith(
      session,
      { action: 'invite', peer_id: 'p1' },
      true
    );
    expect(await within(camille).findByRole('status')).toHaveTextContent(
      'focus.together.invite_sent'
    );
    expect(within(camille).queryByRole('button')).not.toBeInTheDocument();
    // Nobody else's row changed.
    expect(within(tom).getByRole('button', { name: 'focus.invite_name[Tom]' })).toBeVisible();
  });

  it.each([
    ['focus_invitation_already_used', 'focus.together.invite_used', false],
    ['focus_shared_unavailable', 'focus.together.invite_unavailable', false],
    ['focus_invitation_limit', 'focus.together.invite_limit', true],
    [null, 'focus.together.invite_failed', true],
  ])('says why a refusal coded %s happened', async (code, sentence, retryable) => {
    const user = userEvent.setup();
    peers.state = { recipients: [connection('p1', 'Camille')], loading: false, error: null };
    panel(
      controller([lobby()], {
        rhythmCommand: vi.fn<FocusSharing['rhythmCommand']>().mockResolvedValue(false),
        lastRefusal: () => code,
      }),
      prepared()
    );
    const row = within(screen.getByRole('list', { name: 'focus.together.people' })).getByRole(
      'listitem'
    );
    await user.click(within(row).getByRole('button'));
    expect(await within(row).findByRole('status')).toHaveTextContent(sentence);
    // An act that cannot succeed leaves; one that may is still offered.
    expect(within(row).queryAllByRole('button')).toHaveLength(retryable ? 1 : 0);
  });

  it('tells loading, failure and no connection apart in the words every such list uses', () => {
    peers.state = { recipients: [], loading: true, error: null };
    const { rerender } = panel(controller([lobby()]), prepared());
    const again = () =>
      rerender(
        <FocusSharedPanel
          focus={controller([lobby()])}
          interval={prepared()}
          ownerId={OWNER}
          timezone="Europe/Paris"
          lng="en"
        />
      );
    expect(
      screen.getByRole('status', { name: 'settings.peers.recipients.loading' })
    ).toBeInTheDocument();
    peers.state = { recipients: [], loading: false, error: new Error('down') };
    again();
    expect(screen.getByRole('alert')).toHaveTextContent('settings.peers.recipients.load_error');
    peers.state = { recipients: [], loading: false, error: null };
    again();
    expect(screen.getByText(/^settings\.peers\.recipients\.no_connection\[/)).toBeVisible();
    // Everyone already in: nothing is left to ask.
    peers.state = { recipients: [connection(OWNER, 'Me')], loading: false, error: null };
    again();
    expect(screen.getByText('focus.together.everyone_in')).toBeVisible();
  });

  it('starts the session with the prepared interval it was read with', async () => {
    const user = userEvent.setup();
    const session = lobby();
    const focus = controller([session]);
    panel(focus, prepared());
    await user.click(screen.getByRole('button', { name: 'focus.start_rhythm' }));
    expect(focus.rhythmCommand).toHaveBeenCalledExactlyOnceWith(session, {
      action: 'participate',
      interval_id: 'interval',
      interval_revision: 7,
    });
  });
});

describe('an invitation', () => {
  const invitation = (participants = [HOST]) => rhythm({ membership: 'invited', participants });

  it('says who asks and who is already there, each name once', () => {
    panel(
      controller([invitation([HOST, { id: 'p2', name: 'Léa', organizer: false }])]),
      prepared()
    );
    expect(screen.getByText('focus.together.invited_by[Fictional Host]')).toBeVisible();
    expect(screen.getByText('focus.together.with_others[Léa]')).toBeVisible();
    expect(screen.getAllByText(/Fictional Host/)).toHaveLength(1);
    expect(steps()).toEqual([
      'focus.together.step_prepare (focus.together.step_done)',
      '> focus.together.step_join',
      'focus.together.step_timer',
    ]);
  });

  it('is accepted with the reader consent and their own prepared session', async () => {
    const user = userEvent.setup();
    const asked = invitation();
    const focus = controller([asked]);
    panel(focus, prepared());
    await user.click(screen.getByRole('button', { name: 'focus.accept' }));
    expect(focus.rhythmCommand).not.toHaveBeenCalled();
    await user.click(screen.getByRole('checkbox', { name: 'focus.shared_consent' }));
    await user.click(screen.getByRole('button', { name: 'focus.accept' }));
    expect(focus.rhythmCommand).toHaveBeenCalledExactlyOnceWith(asked, {
      action: 'admit',
      interval_id: 'interval',
      interval_revision: 7,
      future_admissions: true,
    });
  });

  it('can be declined with no session prepared, and says what accepting takes', async () => {
    const user = userEvent.setup();
    const asked = invitation();
    const focus = controller([asked]);
    panel(focus);
    expect(steps()).toEqual([
      '> focus.together.step_prepare',
      'focus.together.step_join',
      'focus.together.step_timer',
    ]);
    expect(screen.getByText('focus.together.prepare_hint')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'focus.accept' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'focus.decline' }));
    expect(focus.rhythmCommand).toHaveBeenCalledExactlyOnceWith(asked, { action: 'leave' });
  });

  it('keeps opening one own session behind a fold while it waits for an answer', () => {
    panel(controller([invitation()], { data: creating() }), prepared());
    expect(screen.getByText('focus.together.open_own')).toBeVisible();
    // One consent on screen, the invitation's: the other act is folded with its own.
    expect(screen.getAllByRole('checkbox')).toHaveLength(1);
    expect(screen.queryByRole('button', { name: 'focus.create_rhythm' })).not.toBeInTheDocument();
  });
});

describe('a guest who joined', () => {
  it('waits for the host by name, with no start it could not make', () => {
    panel(controller([rhythm()]), prepared());
    expect(steps()).toEqual([
      'focus.together.step_prepare (focus.together.step_done)',
      'focus.together.step_join (focus.together.step_done)',
      '> focus.together.step_timer',
    ]);
    expect(screen.getByText('focus.together.waiting_host[Fictional Host]')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'focus.participate' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'focus.leave' })).toBeVisible();
  });

  it('is told the session will never start once its host has left, with the way out', () => {
    // Only the host starts a lobby: « not yet » would keep the guest waiting for nothing.
    panel(controller([rhythm({ participants: [ME], admission_closed: true })]), prepared());
    expect(screen.getByText('focus.together.host_left')).toBeVisible();
    expect(screen.queryByText(/^focus\.together\.waiting_host/)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'focus.leave' })).toBeVisible();
  });

  it('starts its own timer once the session runs, toward the common end', async () => {
    const user = userEvent.setup();
    const running = rhythm({
      state: 'running',
      deadline_at: '2026-11-17T16:30:00Z',
      admission_closed: true,
    });
    const focus = controller([running]);
    panel(focus, prepared(), 'Asia/Kolkata');
    // 16:30 UTC is 22:00 in Kolkata (UTC+5:30): the account zone, not the browser one.
    expect(screen.getByText(/^focus\.common_end\[10:00\sPM\]$/)).toBeVisible();
    await user.click(screen.getByRole('button', { name: 'focus.participate' }));
    expect(focus.rhythmCommand).toHaveBeenCalledExactlyOnceWith(running, {
      action: 'participate',
      interval_id: 'interval',
      interval_revision: 7,
    });
  });

  it('shows the running session and its people once its own clock runs', () => {
    panel(
      controller([rhythm({ state: 'running', deadline_at: '2026-11-17T16:30:00Z' })]),
      undefined,
      'Asia/Kolkata'
    );
    expect(screen.getByText('focus.together.running')).toBeVisible();
    expect(screen.getByText(/^focus\.common_end\[10:00\sPM\]$/)).toBeVisible();
    expect(screen.queryByRole('list', { name: 'focus.together.steps_label' })).toBeNull();
    const people = screen.getByText('focus.together.participants').parentElement;
    expect(people).not.toBeNull();
    expect(
      within(people as HTMLElement)
        .getAllByRole('listitem')
        .map(person => person.lastElementChild?.textContent)
    ).toEqual(['Fictional Host · focus.host', 'focus.together.you']);
    // A guest never invites: only the host is offered the list.
    expect(screen.queryByText('focus.together.invite_more')).not.toBeInTheDocument();
  });

  it('lets the host invite late arrivals while the session runs', () => {
    peers.state = { recipients: [connection('p1', 'Camille')], loading: false, error: null };
    panel(
      controller([
        rhythm({
          state: 'running',
          deadline_at: '2026-11-17T16:30:00Z',
          participants: [{ ...ME, organizer: true }],
        }),
      ])
    );
    expect(screen.getByText('focus.together.invite_more')).toBeVisible();
    expect(screen.getByRole('button', { name: 'focus.invite_name[Camille]' })).toBeVisible();
  });
});
