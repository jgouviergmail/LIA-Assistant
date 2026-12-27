/**
 * AdminResidentsSection — the accounts a model lives in, as an administrator follows them
 * (spec 2026-12-22).
 *
 * What the screen owes them: where each account stands and why, when its next session starts
 * — or that none does —, how the last one ended, what its cycle cost and its own model's
 * share; a pause, the end of a pause and a wake, each shown from the server's own answer; a
 * journal of facts, its exact total said. The hook, the schemas, the requests and the English
 * sentences are the real ones: only the API client is replaced, by a server that keeps its
 * accounts and their sessions.
 */

import { createInstance } from 'i18next';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import en from '../../../../locales/en/translation.json';
import { residentConfig, residentRow, residentSession } from '@/__tests__/residents';
import {
  act as commit,
  renderWithProviders,
  screen,
  waitFor,
  within,
} from '@/__tests__/test-utils';
import { AppConfigSeedContext, type AppConfig } from '@/hooks/useAppConfig';
import {
  RESIDENT_PAUSE_NOTE_MAX_CHARS,
  type ResidentAdminRow,
  type ResidentSessionRow,
} from '@/types/residents';

const language = createInstance();
await language.init({ lng: 'en', resources: { en: { translation: en } } });
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: language.t, i18n: language }) }));
vi.mock('@/i18n/client', () => ({
  useTranslation: () => ({ t: language.t, i18n: language }),
}));
// The administrator reads in their own zone: nine hours ahead of UTC.
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { timezone: 'Asia/Tokyo' } }) }));

const { get, put, post } = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), post: vi.fn() }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/api-client')>()),
  default: { get, put, post },
}));
const { toast } = vi.hoisted(() => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock('sonner', () => ({ toast }));
vi.mock('@/lib/logger', () => ({
  logger: { error: vi.fn(), warn: vi.fn(), info: vi.fn(), debug: vi.fn() },
}));

import AdminResidentsSection from '../AdminResidentsSection';

const LIST = '/residents/admin';
const SAID = en.settings.admin.residents;
/** A sentence of the section with what it is given. */
const said = (key: string, values: Record<string, unknown>) =>
  language.t(`settings.admin.residents.${key}`, values);

/** What the server holds. */
interface Server {
  residents: ResidentAdminRow[];
  sessions: ResidentSessionRow[];
  /** The endpoints whose reading fails. */
  unread: Set<string>;
  /** The next act fails. */
  refuse: boolean;
}

let server: Server;
/** Holds the act on its way, when a test needs it there. */
let hold: Promise<void> | null;

const journalOf = (id: string) => `${LIST}/${id}/sessions`;
const readsOf = (endpoint: string) => get.mock.calls.filter(([asked]) => asked === endpoint).length;

function render(seed: AppConfig = residentConfig(true)) {
  return renderWithProviders(
    <AppConfigSeedContext.Provider value={seed}>
      <AdminResidentsSection lng="en" />
    </AppConfigSeedContext.Provider>
  );
}

/** The card of one account. */
async function card(id: string): Promise<HTMLElement> {
  const list = await screen.findByRole('list', { name: SAID.list_label });
  const address = within(list).getByText(`${id}@example.com`);
  const item = address.closest('li');
  if (item === null) throw new Error(`no card holds ${id}`);
  return item;
}

/** What a card says of one of its facts. */
function fact(item: HTMLElement, label: string): HTMLElement {
  const term = within(item).getByText(label);
  const value = term.nextElementSibling;
  if (!(value instanceof HTMLElement)) throw new Error(`« ${label} » says nothing`);
  return value;
}

/** An act of a card, by its accessible name: the icon the wide layout draws. */
const act = (item: HTMLElement, key: string, id: string) =>
  within(item).queryByRole('button', { name: said(`actions.${key}`, { name: id }) });

beforeEach(() => {
  vi.clearAllMocks();
  // The clock alone is set: the timers stay the real ones.
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(new Date('2026-12-25T08:00:00Z'));
  hold = null;
  server = {
    residents: [residentRow('ada')],
    sessions: [],
    unread: new Set(),
    refuse: false,
  };
  get.mockImplementation(
    async (endpoint: string, config: { params?: { page: number; page_size: number } }) => {
      if (server.unread.has(endpoint)) throw new Error('503');
      if (endpoint === LIST) return { items: server.residents, total: server.residents.length };
      if (/^\/residents\/admin\/\w+\/sessions$/.test(endpoint) && config.params) {
        const { page, page_size } = config.params;
        const items = server.sessions.slice((page - 1) * page_size, page * page_size);
        return { items, total: server.sessions.length, page, page_size };
      }
      throw new Error(`nobody serves ${endpoint}`);
    }
  );
  post.mockImplementation(async (endpoint: string, body?: { note: string | null }) => {
    await hold;
    if (server.refuse) throw new Error('503');
    const [id, asked] = endpoint.slice(LIST.length + 1).split('/');
    const changes: Record<string, Partial<ResidentAdminRow>> = {
      pause: { state: 'paused', paused_at: '2026-12-25T08:00:00Z', pause_note: body?.note ?? null },
      resume: { state: 'asleep', paused_at: null, pause_note: null },
      // The server's present: always ahead of the last time the page read its own clock.
      wake: { next_wake_at: '2026-12-25T08:00:12Z', wake_trigger: 'manual' },
    };
    const held = server.residents.find(row => row.user_id === id);
    if (held === undefined || !(asked in changes)) throw new Error(`nobody serves ${endpoint}`);
    const answered = { ...held, ...changes[asked] };
    server.residents = server.residents.map(row => (row.user_id === id ? answered : row));
    return answered;
  });
});

afterEach(() => {
  vi.useRealTimers();
});

describe('AdminResidentsSection — where an account stands', () => {
  it('says its state, its next session, its last one and what its cycle cost', async () => {
    server.residents = [residentRow('ada', { sessions_today: 3 })];
    render();
    const item = await card('ada');

    expect(within(item).getByText(SAID.state.asleep)).toBeInTheDocument();
    const next = fact(item, SAID.facts.next);
    // 08:05 UTC is 17:05 where the administrator reads.
    expect(next.querySelector('time')).toHaveAttribute('datetime', '2026-12-25T08:05:00Z');
    expect(next).toHaveTextContent(/5:05\s?PM/);
    expect(next).toHaveTextContent('in 5 minutes');
    expect(fact(item, SAID.facts.today)).toHaveTextContent(/^3$/);
    const last = fact(item, SAID.facts.last);
    expect(last).toHaveTextContent(SAID.ending.rested);
    expect(last.querySelector('time')).toHaveAttribute('datetime', '2026-12-25T06:00:00Z');
    const cost = fact(item, SAID.facts.cost);
    expect(cost).toHaveTextContent('€1.20');
    expect(cost).toHaveTextContent(said('own_model', { cost: '€0.80' }));
  });

  it('says what brought a session forward, and one already due as starting shortly', async () => {
    server.residents = [
      residentRow('ada', { wake_trigger: 'mail' }),
      residentRow('bob', { next_wake_at: '2026-12-25T07:59:30Z', wake_trigger: 'arrival' }),
    ];
    render();
    expect(fact(await card('ada'), SAID.facts.next)).toHaveTextContent(SAID.trigger.mail);
    const due = fact(await card('bob'), SAID.facts.next);
    expect(due).toHaveTextContent(SAID.next.due);
    expect(due).toHaveTextContent(SAID.trigger.arrival);
    expect(due.querySelector('time')).toBeNull();
  });

  it('gives no instant its own clock may already have passed', async () => {
    server.residents = [
      residentRow('ada', { next_wake_at: '2026-12-25T08:00:30Z' }),
      residentRow('bob', { next_wake_at: '2026-12-25T08:00:29Z' }),
    ];
    render();
    const ahead = fact(await card('ada'), SAID.facts.next);
    expect(ahead.querySelector('time')).toHaveAttribute('datetime', '2026-12-25T08:00:30Z');
    const due = fact(await card('bob'), SAID.facts.next);
    expect(due).toHaveTextContent(SAID.next.due);
    expect(due.querySelector('time')).toBeNull();
  });

  it('never gives an instant to a session that will not start at it', async () => {
    server.residents = [
      residentRow('running', { state: 'in_session', wake_trigger: 'arrival' }),
      residentRow('unset', { state: 'in_session', next_wake_at: null }),
      residentRow('stopping', { state: 'in_session', paused_at: '2026-12-25T07:59:00Z' }),
      residentRow('paused', {
        state: 'paused',
        paused_at: '2026-12-25T07:00:00Z',
        wake_trigger: 'mail',
      }),
      residentRow('back', { state: 'off', enabled: false }),
      residentRow('unfit', { state: 'off' }),
      residentRow('spent', { state: 'blocked', next_wake_at: '2026-12-25T07:00:00Z' }),
    ];
    render();
    const expected = {
      running: SAID.next.after,
      unset: SAID.next.after,
      stopping: SAID.next.none,
      paused: SAID.next.none,
      back: SAID.next.none,
      unfit: SAID.next.none,
      spent: SAID.next.allowed,
    };
    for (const [id, sentence] of Object.entries(expected)) {
      const next = fact(await card(id), SAID.facts.next);
      // This sentence and no other: what brought a session forward is said of one to come.
      expect(next.textContent, id).toBe(sentence);
      expect(next.querySelector('time'), id).toBeNull();
    }
  });

  it('says why nothing starts, a pause in the words of whoever set it', async () => {
    server.residents = [
      residentRow('paused', {
        state: 'paused',
        paused_at: '2026-12-25T07:00:00Z',
        pause_note: 'Away until Monday',
      }),
      residentRow('back', { state: 'off', enabled: false }),
      residentRow('unfit', { state: 'off' }),
      residentRow('spent', { state: 'blocked' }),
      residentRow('stopping', { state: 'in_session', enabled: false }),
      residentRow('ada'),
    ];
    render();
    const paused = await card('paused');
    expect(within(paused).getByText(SAID.state.paused)).toBeInTheDocument();
    expect(within(paused).getByText(/4:00\s?PM/)).toBeInTheDocument();
    expect(within(paused).getByText('Away until Monday')).toBeInTheDocument();

    const back = await card('back');
    expect(within(back).getByText(SAID.why.taken_back)).toBeInTheDocument();
    expect(within(back).queryByText(SAID.why.unfit)).not.toBeInTheDocument();
    const unfit = await card('unfit');
    expect(within(unfit).getByText(SAID.why.unfit)).toBeInTheDocument();
    expect(within(unfit).queryByText(SAID.why.taken_back)).not.toBeInTheDocument();
    expect(within(await card('spent')).getByText(SAID.why.blocked)).toBeInTheDocument();
    expect(within(await card('stopping')).getByText(SAID.why.stopping)).toBeInTheDocument();

    const resting = await card('ada');
    for (const reason of Object.values(SAID.why)) {
      expect(within(resting).queryByText(reason)).not.toBeInTheDocument();
    }
  });

  it('says of an account that never ran that it had no session yet', async () => {
    server.residents = [
      residentRow('ada', { last_ending: null, last_ended_at: null, sessions_today: 0 }),
    ];
    render();
    const item = await card('ada');
    expect(fact(item, SAID.facts.last)).toHaveTextContent(SAID.never);
    expect(fact(item, SAID.facts.today)).toHaveTextContent(/^0$/);
  });

  it('names an account by its address when it has no name', async () => {
    server.residents = [residentRow('ada', { full_name: null })];
    render();
    const item = await card('ada');
    expect(within(item).getAllByText('ada@example.com')).toHaveLength(1);
    expect(act(item, 'pause_of', 'ada@example.com')).toBeInTheDocument();
  });
});

describe('AdminResidentsSection — the reading', () => {
  it('counts the declared accounts exactly, and reads them again on demand', async () => {
    server.residents = [residentRow('ada'), residentRow('bob')];
    const { user } = render();
    expect(await screen.findByText(said('count', { count: 2 }))).toBeInTheDocument();

    server.residents = [residentRow('ada', { state: 'in_session' })];
    await user.click(screen.getByRole('button', { name: en.common.refresh }));
    expect(await screen.findByText(said('count', { count: 1 }))).toBeInTheDocument();
    expect(within(await card('ada')).getByText(SAID.state.in_session)).toBeInTheDocument();
  });

  it('says that none is declared, and leads to where one is', async () => {
    server.residents = [];
    render();
    expect(await screen.findByText(SAID.empty)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: SAID.empty_action })).toHaveAttribute(
      'href',
      expect.stringContaining('section=admin-users')
    );
    expect(screen.queryByRole('list')).not.toBeInTheDocument();
  });

  it('announces the first read, claiming nothing meanwhile', async () => {
    let answer: () => void = () => {};
    get.mockImplementationOnce(
      () => new Promise(resolve => (answer = () => resolve({ items: [], total: 0 })))
    );
    render();
    expect(screen.getByRole('status')).toBeInTheDocument();
    expect(screen.queryByText(SAID.empty)).not.toBeInTheDocument();
    await waitFor(() => expect(readsOf(LIST)).toBe(1));
    answer();
    expect(await screen.findByText(SAID.empty)).toBeInTheDocument();
  });

  it('says a first read that failed, and reads again', async () => {
    server.unread.add(LIST);
    const { user } = render();
    expect(await screen.findByText(SAID.load_error)).toBeInTheDocument();
    expect(screen.queryByText(SAID.empty)).not.toBeInTheDocument();

    server.unread.clear();
    await user.click(screen.getByRole('button', { name: en.common.retry }));
    expect(await card('ada')).toBeInTheDocument();
    expect(screen.queryByText(SAID.load_error)).not.toBeInTheDocument();
  });

  it('keeps what was read when a refresh fails, and says it failed', async () => {
    const { user } = render();
    await card('ada');
    server.unread.add(LIST);
    await user.click(screen.getByRole('button', { name: en.common.refresh }));
    expect(await screen.findByText(SAID.load_error)).toBeInTheDocument();
    expect(await card('ada')).toBeInTheDocument();
  });

  it('says that the operator holds them closed: no session starts, none can be asked', async () => {
    server.residents = [residentRow('ada'), residentRow('bob', { state: 'in_session' })];
    render(residentConfig(true, false));
    const item = await card('ada');
    expect(screen.getByText(SAID.closed)).toBeInTheDocument();
    expect(fact(item, SAID.facts.next)).toHaveTextContent(SAID.next.none);
    expect(act(item, 'wake_of', 'ada')).not.toBeInTheDocument();
    // What is a record, or stops an account, stays.
    expect(act(item, 'pause_of', 'ada')).toBeInTheDocument();
    // A session already open stops at its next step, and its card says so.
    expect(within(await card('bob')).getByText(SAID.why.stopping)).toBeInTheDocument();
  });

  it('renders nothing where the instance has no such accounts, and asks nothing', async () => {
    const { container } = render(residentConfig(false));
    // The wait leaves a read, which goes out after the render, the time to do so.
    await waitFor(() => expect(container).toBeEmptyDOMElement());
    expect(get).not.toHaveBeenCalled();
  });
});

describe('AdminResidentsSection — the acts', () => {
  it('pauses an account with the reason given, from the server’s own answer', async () => {
    const { user } = render();
    const item = await card('ada');
    const pause = act(item, 'pause_of', 'ada');
    expect(pause).not.toBeNull();
    await user.click(pause!);

    const question = await screen.findByRole('dialog');
    expect(within(question).getByText(said('pause.title', { name: 'ada' }))).toBeInTheDocument();
    expect(within(question).getByText(SAID.pause.meaning)).toBeInTheDocument();
    const note = within(question).getByRole('textbox', { name: SAID.pause.note });
    expect(note).toHaveAttribute('maxlength', String(RESIDENT_PAUSE_NOTE_MAX_CHARS));
    await user.type(note, '  Away until Monday ');
    await user.click(within(question).getByRole('button', { name: SAID.pause.confirm }));

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(post.mock.calls[0].slice(0, 2)).toEqual([
      `${LIST}/ada/pause`,
      { note: 'Away until Monday' },
    ]);
    expect(within(item).getByText(SAID.state.paused)).toBeInTheDocument();
    expect(within(item).getByText('Away until Monday')).toBeInTheDocument();
    expect(toast.success).toHaveBeenCalledWith(said('actions.paused', { name: 'ada' }));
    // The control that was pressed is the one that now ends the pause: it keeps the keyboard.
    expect(act(item, 'resume_of', 'ada')).toHaveFocus();
  });

  it('pauses without a reason, and sends nothing for a dialogue left', async () => {
    const { user } = render();
    const item = await card('ada');
    await user.click(act(item, 'pause_of', 'ada')!);
    await user.click(
      within(await screen.findByRole('dialog')).getByRole('button', { name: en.common.cancel })
    );
    expect(post).not.toHaveBeenCalled();

    await user.click(act(item, 'pause_of', 'ada')!);
    await user.click(
      within(await screen.findByRole('dialog')).getByRole('button', { name: SAID.pause.confirm })
    );
    await waitFor(() => expect(post).toHaveBeenCalledTimes(1));
    expect(post.mock.calls[0][1]).toEqual({ note: null });
  });

  it('keeps the reason typed when the server did not confirm the pause', async () => {
    const { user } = render();
    await user.click(act(await card('ada'), 'pause_of', 'ada')!);
    const question = await screen.findByRole('dialog');
    const note = within(question).getByRole('textbox', { name: SAID.pause.note });
    await user.type(note, 'Away');
    server.refuse = true;
    const before = readsOf(LIST);
    await user.click(within(question).getByRole('button', { name: SAID.pause.confirm }));

    expect(await within(question).findByRole('alert')).toHaveTextContent(SAID.failed);
    expect(note).toHaveValue('Away');
    await waitFor(() => expect(readsOf(LIST)).toBe(before + 1));
    expect(toast.success).not.toHaveBeenCalled();
    // Said in the question, and nowhere else.
    expect(toast.error).not.toHaveBeenCalled();
  });

  it('tries the pause again from the question, which nothing closes on the way', async () => {
    const { user } = render();
    await user.click(act(await card('ada'), 'pause_of', 'ada')!);
    const question = await screen.findByRole('dialog');
    const confirm = within(question).getByRole('button', { name: SAID.pause.confirm });
    server.refuse = true;
    await user.click(confirm);
    await within(question).findByRole('alert');

    let release: () => void = () => {};
    hold = new Promise(resolve => {
      release = resolve;
    });
    server.refuse = false;
    await user.click(confirm);
    await waitFor(() => expect(post).toHaveBeenCalledTimes(2));
    // The failure of the first try says nothing of the second.
    expect(within(question).queryByRole('alert')).not.toBeInTheDocument();
    await user.click(within(question).getByRole('button', { name: en.common.cancel }));
    await user.keyboard('{Escape}');
    expect(question).toBeInTheDocument();

    release();
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(toast.success).toHaveBeenCalledWith(said('actions.paused', { name: 'ada' }));
  });

  it('ends a pause', async () => {
    server.residents = [residentRow('ada', { state: 'paused', paused_at: '2026-12-25T07:00:00Z' })];
    const { user } = render();
    const item = await card('ada');
    expect(act(item, 'wake_of', 'ada')).not.toBeInTheDocument();
    await user.click(act(item, 'resume_of', 'ada')!);

    expect(await within(item).findByText(SAID.state.asleep)).toBeInTheDocument();
    expect(post.mock.calls[0][0]).toBe(`${LIST}/ada/resume`);
    expect(toast.success).toHaveBeenCalledWith(said('actions.resumed', { name: 'ada' }));
    expect(act(item, 'pause_of', 'ada')).toHaveFocus();
  });

  it('wakes a resting account now', async () => {
    const { user } = render();
    const item = await card('ada');
    await user.click(act(item, 'wake_of', 'ada')!);

    await waitFor(() => expect(fact(item, SAID.facts.next)).toHaveTextContent(SAID.next.due));
    expect(fact(item, SAID.facts.next)).toHaveTextContent(SAID.trigger.manual);
    expect(post.mock.calls[0][0]).toBe(`${LIST}/ada/wake`);
    expect(toast.success).toHaveBeenCalledWith(said('actions.woken', { name: 'ada' }));
  });

  it('says an act nobody confirmed, and shows what the server holds', async () => {
    const { user } = render();
    const item = await card('ada');
    server.refuse = true;
    server.residents = [residentRow('ada', { state: 'paused', paused_at: '2026-12-25T07:59:00Z' })];
    await user.click(act(item, 'wake_of', 'ada')!);
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(SAID.failed));
    expect(await within(item).findByText(SAID.state.paused)).toBeInTheDocument();
  });

  it('offers only what the account can do', async () => {
    server.residents = [
      residentRow('running', { state: 'in_session' }),
      residentRow('spent', { state: 'blocked' }),
      residentRow('back', { state: 'off', enabled: false }),
      residentRow('held', { state: 'off', enabled: false, paused_at: '2026-12-25T07:00:00Z' }),
    ];
    render();
    const offered = async (id: string) => {
      const item = await card(id);
      return ['pause_of', 'resume_of', 'wake_of'].filter(key => act(item, key, id) !== null);
    };
    expect(await offered('running')).toEqual(['pause_of']);
    expect(await offered('spent')).toEqual(['pause_of']);
    expect(await offered('back')).toEqual([]);
    // Taken back while paused: the pause would hold it once more if it were declared again.
    expect(await offered('held')).toEqual(['resume_of']);
  });

  it('runs one act at a time: the pressed one says it, the others refuse', async () => {
    let release: () => void = () => {};
    hold = new Promise(resolve => {
      release = resolve;
    });
    server.residents = [residentRow('ada'), residentRow('bob')];
    const { user } = render();
    const pressed = act(await card('ada'), 'wake_of', 'ada')!;
    const beside = act(await card('ada'), 'pause_of', 'ada')!;
    const other = act(await card('bob'), 'wake_of', 'bob')!;
    await user.click(pressed);

    await waitFor(() => expect(pressed).toHaveAttribute('aria-busy', 'true'));
    expect(pressed).toHaveFocus();
    for (const waiting of [beside, other]) {
      expect(waiting).toHaveAttribute('aria-disabled', 'true');
      expect(waiting).not.toHaveAttribute('aria-busy');
      await user.click(waiting);
    }
    expect(post).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    release();
    await waitFor(() => expect(pressed).not.toHaveAttribute('aria-busy'));
    expect(other).not.toHaveAttribute('aria-disabled');
  });

  it('sends one act for two presses the screen had no time to tell apart', async () => {
    render();
    const wake = act(await card('ada'), 'wake_of', 'ada')!;
    commit(() => {
      wake.click();
      wake.click();
    });
    await waitFor(() => expect(toast.success).toHaveBeenCalled());
    expect(post).toHaveBeenCalledTimes(1);
  });
});

describe('AdminResidentsSection — the journal of an account', () => {
  const openJournal = async (user: ReturnType<typeof renderWithProviders>['user'], id = 'ada') => {
    const item = await card(id);
    await user.click(within(item).getByText(SAID.journal.title));
    return item;
  };

  it('is read once opened, and says each session in facts', async () => {
    server.sessions = [
      residentSession('s2', {
        trigger: 'manual',
        started_at: '2026-12-25T07:58:00Z',
        ended_at: null,
        ending: null,
        steps: 0,
        turns: 0,
        cards: 0,
      }),
      residentSession('s1'),
    ];
    const { user } = render();
    await card('ada');
    expect(readsOf(journalOf('ada'))).toBe(0);
    const item = await openJournal(user);

    expect(await within(item).findByText(said('journal.total', { count: 2 }))).toBeInTheDocument();
    const [running, ended] = within(
      within(item).getByRole('list', { name: SAID.journal.title })
    ).getAllByRole('listitem');
    expect(running).toHaveTextContent(SAID.journal.running);
    expect(running).toHaveTextContent(SAID.trigger.manual);
    // Nothing is counted yet: a figure would be a claim.
    expect(running).not.toHaveTextContent(said('journal.steps', { count: 0 }));

    expect(ended).toHaveTextContent(SAID.ending.rested);
    expect(ended).toHaveTextContent(SAID.trigger.clock);
    expect(ended).toHaveTextContent('5 min 12 s');
    expect(ended).toHaveTextContent(said('journal.steps', { count: 12 }));
    expect(ended).toHaveTextContent(said('journal.turns', { count: 3 }));
    expect(ended).toHaveTextContent(said('journal.cards', { count: 1 }));
    expect(ended.querySelector('time')).toHaveTextContent(/2:54\s?PM/);
  });

  it('serves its pages one at a time, the exact total beside them', async () => {
    server.sessions = Array.from({ length: 11 }, (_, index) =>
      residentSession(`s${index}`, { steps: 100 + index })
    );
    const { user } = render();
    const item = await openJournal(user);
    expect(await within(item).findByText(said('journal.total', { count: 11 }))).toBeInTheDocument();
    expect(within(item).queryByText(said('journal.steps', { count: 110 }))).toBeNull();

    await user.click(within(item).getByRole('button', { name: new RegExp(en.common.next) }));
    expect(await within(item).findByText(said('journal.steps', { count: 110 }))).toBeVisible();
    expect(within(item).queryByText(said('journal.steps', { count: 100 }))).toBeNull();
    expect(within(item).getByText(said('journal.total', { count: 11 }))).toBeInTheDocument();
  });

  it('says a page that could not be read, and reads it again', async () => {
    server.sessions = Array.from({ length: 11 }, (_, index) =>
      residentSession(`s${index}`, { steps: 100 + index })
    );
    const { user } = render();
    const item = await openJournal(user);
    await within(item).findByText(said('journal.total', { count: 11 }));
    server.unread.add(journalOf('ada'));
    await user.click(within(item).getByRole('button', { name: new RegExp(en.common.next) }));
    const failure = await within(item).findByText(SAID.journal.load_error);
    const kept = within(item).getByRole('list', { name: SAID.journal.title });
    expect(kept).toHaveTextContent(said('journal.steps', { count: 100 }));
    // Said beside the control just pressed: the top of the list may be off a phone's screen.
    expect(kept.compareDocumentPosition(failure)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);

    server.unread.clear();
    await user.click(within(item).getByRole('button', { name: en.common.retry }));
    expect(await within(item).findByText(said('journal.steps', { count: 110 }))).toBeVisible();
    expect(within(item).queryByText(SAID.journal.load_error)).not.toBeInTheDocument();
  });

  it('reads a page that failed again when it is asked for again', async () => {
    server.sessions = Array.from({ length: 11 }, (_, index) =>
      residentSession(`s${index}`, { steps: 100 + index })
    );
    const { user } = render();
    const item = await openJournal(user);
    await within(item).findByText(said('journal.total', { count: 11 }));
    const next = within(item).getByRole('button', { name: new RegExp(en.common.next) });
    server.unread.add(journalOf('ada'));
    await user.click(next);
    await within(item).findByText(SAID.journal.load_error);

    server.unread.clear();
    await user.click(next);
    expect(await within(item).findByText(said('journal.steps', { count: 110 }))).toBeVisible();
    expect(within(item).queryByText(SAID.journal.load_error)).not.toBeInTheDocument();
  });

  it('says that no session ran yet', async () => {
    const { user } = render();
    const item = await openJournal(user);
    expect(await within(item).findByText(SAID.journal.empty)).toBeInTheDocument();
  });

  it('is read again, in place, once the account says that a session ended', async () => {
    server.sessions = [residentSession('s1')];
    const { user } = render();
    const item = await openJournal(user);
    await within(item).findByText(said('journal.total', { count: 1 }));

    await user.click(screen.getByRole('button', { name: en.common.refresh }));
    await waitFor(() => expect(readsOf(LIST)).toBe(2));
    expect(readsOf(journalOf('ada'))).toBe(1);

    server.sessions = [residentSession('s2'), residentSession('s1')];
    server.residents = [residentRow('ada', { last_ended_at: '2026-12-25T07:59:00Z' })];
    await user.click(screen.getByRole('button', { name: en.common.refresh }));
    expect(await within(item).findByText(said('journal.total', { count: 2 }))).toBeInTheDocument();
    expect(readsOf(journalOf('ada'))).toBe(2);
  });
});
