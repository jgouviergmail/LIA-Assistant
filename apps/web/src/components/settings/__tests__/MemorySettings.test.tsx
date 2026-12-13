/**
 * MemorySettings — the memories manager: loading, the category sections that
 * stay collapsed until opened, pinning (whose confirmation wording follows the
 * previous state), and above all the **asymmetric deletion rule** — an ordinary
 * memory is deleted on the spot, a *pinned* one must be confirmed first. The
 * bulk deletion likewise distinguishes "wipe everything" from "keep the pinned
 * ones", with its own wording.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';

import {
  act,
  fireEvent,
  renderWithProviders,
  screen,
  waitFor,
  within,
} from '@/__tests__/test-utils';
import { handOff, setHandoffOwner, handoffStore } from '@/lib/workbench/handoff';
import { makeUser } from '@/__tests__/factories';

const { useMemories } = vi.hoisted(() => ({ useMemories: vi.fn() }));
// The module also exports helpers the component renders with (getEmotionalEmoji);
// keep the real exports and swap only the hook.
vi.mock('@/hooks/useMemories', async importOriginal => {
  const actual = await importOriginal<typeof import('@/hooks/useMemories')>();
  return { ...actual, useMemories };
});
const { useMemoryLifetimes } = vi.hoisted(() => ({ useMemoryLifetimes: vi.fn() }));
vi.mock('@/hooks/useMemoryLifetimes', () => ({ useMemoryLifetimes }));
// The exchange history is its own part with its own tests; here it only has to be mounted,
// and its list — read when the part is opened — to stay quiet.
const { useExchangeHistory } = vi.hoisted(() => ({ useExchangeHistory: vi.fn() }));
vi.mock('@/hooks/useExchangeHistory', () => ({ useExchangeHistory }));
vi.mock('@/hooks/useExchangeList', () => ({
  useExchangeList: () => ({
    items: [],
    loading: false,
    refreshing: false,
    failed: false,
    retry: vi.fn(),
    hasMore: false,
    loadingMore: false,
    moreFailed: false,
    loadMore: vi.fn(),
    readWhole: vi.fn(),
  }),
}));
const { useMemorySearch } = vi.hoisted(() => ({ useMemorySearch: vi.fn() }));
vi.mock('@/hooks/useMemorySearch', () => ({ useMemorySearch }));
const { useAuth } = vi.hoisted(() => ({ useAuth: vi.fn() }));
vi.mock('@/hooks/useAuth', () => ({ useAuth }));
const { patch } = vi.hoisted(() => ({ patch: vi.fn() }));
vi.mock('@/lib/api-client', () => ({ default: { patch } }));
const { toast } = vi.hoisted(() => ({
  toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() },
}));
vi.mock('sonner', () => ({ toast }));

import { MemorySettings } from '../MemorySettings';
import type { Memory, MemoryLimits, useMemories as useMemoriesFn } from '@/hooks/useMemories';
import type { useMemorySearch as useMemorySearchFn } from '@/hooks/useMemorySearch';
import type { useExchangeHistory as useExchangeHistoryFn } from '@/hooks/useExchangeHistory';
import type { useMemoryLifetimes as useMemoryLifetimesFn } from '@/hooks/useMemoryLifetimes';
import type { ForgottenMemory, MemoryLifetimes } from '@/lib/memories/lifetimes';

type MemoriesHook = ReturnType<typeof useMemoriesFn>;
type SearchHook = ReturnType<typeof useMemorySearchFn>;

/** The search over every memory, nothing searched: its first answer not asked. */
function searchHook(over: Partial<SearchHook> = {}): SearchHook {
  return {
    found: undefined,
    loading: false,
    refreshing: false,
    failed: false,
    retry: vi.fn(),
    hasMore: () => false,
    loadingMore: () => false,
    moreFailed: () => false,
    loadMore: vi.fn().mockResolvedValue(undefined),
    ...over,
  };
}
type LifetimesHook = ReturnType<typeof useMemoryLifetimesFn>;
type HistoryHook = ReturnType<typeof useExchangeHistoryFn>;

/** The exchange history's hook, its first read still on its way: the block shows nothing. */
function historyHook(over: Partial<HistoryHook> = {}): HistoryHook {
  return {
    history: undefined,
    failed: false,
    retrying: false,
    retry: vi.fn(),
    switching: false,
    saving: false,
    erasing: false,
    setEnabled: vi.fn().mockResolvedValue(undefined),
    setRetentionDays: vi.fn().mockResolvedValue(undefined),
    erase: vi.fn().mockResolvedValue(undefined),
    ...over,
  };
}

/** What `GET /memories/settings` answers: the default count, one directive read whole. */
const LIFETIMES: MemoryLifetimes = {
  passing_retention_days: 180,
  passing_retention_days_min: 1,
  passing_retention_days_max: 36500,
  forgotten_retention_days: 90,
  directives: { count: 1, total_chars: 14, max_chars: 12000, read_whole: true },
};

function lifetimesHook(over: Partial<LifetimesHook> = {}): LifetimesHook {
  return {
    lifetimes: LIFETIMES,
    failed: false,
    retrying: false,
    retry: vi.fn(),
    forgotten: [],
    forgottenTotal: 0,
    saving: false,
    restoring: false,
    setRetentionDays: vi.fn().mockResolvedValue(undefined),
    restore: vi.fn().mockResolvedValue(undefined),
    rereadForgotten: vi.fn().mockResolvedValue(undefined),
    ...over,
  };
}

function faded(over: Partial<ForgottenMemory> = {}): ForgottenMemory {
  return {
    id: 'f1',
    content: 'A trip planned for the spring',
    category: 'event',
    forgotten_at: '2026-12-08T03:00:00Z',
    restorable_until: '2027-03-08T03:00:00Z',
    ...over,
  };
}

/** What the API publishes on the list: the form holds a text to these. */
const LIMITS: MemoryLimits = {
  content_min_chars: 3,
  content_max_chars: 500,
  trigger_topic_max_chars: 100,
  usage_nuance_max_chars: 300,
  import_max_memories: 500,
  import_max_file_kb: 64,
};

function memory(over: Partial<Memory> = {}): Memory {
  return {
    id: 'm1',
    content: 'Prefers concise answers',
    category: 'preference',
    emotional_weight: 0.4,
    trigger_topic: 'style',
    usage_nuance: 'when answering',
    importance: 3,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    pinned: false,
    ...over,
  };
}

function hook(over: Partial<MemoriesHook> = {}) {
  return {
    memories: [memory()],
    total: 1,
    limits: LIMITS,
    loading: false,
    creating: false,
    deleting: false,
    updating: false,
    deletingAll: false,
    createMemory: vi.fn(),
    deleteMemory: vi.fn(),
    updateMemory: vi.fn(),
    deleteAllMemories: vi.fn(),
    togglePin: vi.fn(),
    importing: false,
    importMemories: vi.fn(),
    refetch: vi.fn().mockResolvedValue(undefined),
    ...over,
  };
}

function render() {
  return renderWithProviders(<MemorySettings lng="en" />);
}

type User = ReturnType<typeof render>['user'];

/** The three strong parts of the screen, by the title each folds under. */
const PART = {
  directives: 'memories.categories.procedural',
  lasting: 'memories.parts.lasting_title',
  passing: 'memories.lifetimes.title',
} as const;

/** A part folds closed until it is opened: an index entry, not a page. */
async function openPart(user: User, part: keyof typeof PART) {
  await user.click(await screen.findByText(PART[part]));
}

/**
 * Facts live under their part, in per-category sections that stay collapsed too. The
 * fixture's memory is an unpinned preference: a passing fact.
 */
async function openCategory(user: User, part: 'lasting' | 'passing' = 'passing') {
  await openPart(user, part);
  await user.click(await screen.findByRole('button', { name: /preference/i }));
}

/** The row a memory's words stand in: the element the keyboard is kept by. */
function rowOf(content: string): HTMLElement {
  const row = screen.getByText(content).closest('[data-focus-key]');
  if (!(row instanceof HTMLElement)) throw new Error(`no row holds « ${content} »`);
  return row;
}

const DELETE = 'memories.delete';
const PIN = 'memories.pin';
const UNPIN = 'memories.unpin';

beforeEach(() => {
  setHandoffOwner(null);
  setHandoffOwner('owner');
  vi.clearAllMocks();
  patch.mockResolvedValue({});
  useAuth.mockReturnValue({
    user: makeUser({ id: 'owner', memory_enabled: true }),
    refreshUser: vi.fn(),
  });
  useMemories.mockReturnValue(hook());
  useMemorySearch.mockReturnValue(searchHook());
  useMemoryLifetimes.mockReturnValue(lifetimesHook());
  useExchangeHistory.mockReturnValue(historyHook());
});
afterEach(() => setHandoffOwner(null));

describe('MemorySettings — four parts, from the strongest memory to the weakest', () => {
  const HISTORY = {
    enabled: true,
    retention_days: 90,
    retention_days_min: 1,
    retention_days_max: 36500,
    search_min_chars: 2,
    search_max_chars: 200,
    total: 3,
  };

  it('lists the rules, the facts that last, the facts that pass, then what was said', () => {
    useExchangeHistory.mockReturnValue(historyHook({ history: HISTORY }));
    const { container } = render();

    const titles = Array.from(container.querySelectorAll('details > summary')).map(summary =>
      summary.textContent?.replace(/\d+$/, '')
    );
    expect(titles).toEqual([
      'memories.categories.proceduralmemories.parts.directives_description',
      'memories.parts.lasting_titlememories.parts.lasting_description',
      'memories.lifetimes.titlememories.parts.passing_description',
      'memories.exchanges.titlememories.exchanges.summary',
    ]);
    // Every part is an index entry: nothing of it is mounted until it is opened.
    expect(container.querySelectorAll('details[open]')).toHaveLength(0);
    expect(screen.queryByRole('switch', { name: 'memories.exchanges.keep_label' })).toBeNull();
  });

  it('puts each memory in its part: a rule, a pinned fact, an unpinned one', async () => {
    useMemories.mockReturnValue(
      hook({
        memories: [
          memory({ id: 'r1', category: 'procedural', content: 'Answer briefly', pinned: true }),
          memory({ id: 'l1', content: 'Born in spring', pinned: true }),
          memory({ id: 'p1', content: 'A trip in April' }),
        ],
        total: 3,
      })
    );
    const { user, container } = render();
    const [directives, lasting, passing] = Array.from(container.querySelectorAll('details'));

    await openPart(user, 'directives');
    expect(within(directives).getByText('Answer briefly')).toBeInTheDocument();

    await openPart(user, 'lasting');
    await user.click(within(lasting).getByRole('button', { name: /preference/i }));
    expect(await within(lasting).findByText('Born in spring')).toBeInTheDocument();
    expect(within(lasting).queryByText('A trip in April')).toBeNull();

    await openPart(user, 'passing');
    await user.click(within(passing).getByRole('button', { name: /preference/i }));
    expect(await within(passing).findByText('A trip in April')).toBeInTheDocument();
    expect(within(passing).queryByText('Born in spring')).toBeNull();
  });

  it('states each part’s exact size, the API’s, whatever the page lists', () => {
    useMemories.mockReturnValue(
      hook({ total: 262, parts: { directives: 12, lasting: 40, passing: 210 } })
    );
    const { container } = render();

    const sizes = Array.from(container.querySelectorAll('details > summary')).map(
      summary => summary.textContent?.match(/\d+$/)?.[0]
    );
    expect(sizes).toEqual(['12', '40', '210']);
  });

  it('states no size the API did not give, rather than the rows of the page', () => {
    const { container } = render();

    for (const summary of container.querySelectorAll('details > summary')) {
      expect(summary.textContent).not.toMatch(/\d$/);
    }
    // The page holds the whole set: nothing was cut, and nothing says so.
    expect(screen.queryByText('memories.forgotten.shown_of_total')).not.toBeInTheDocument();
  });

  it('says a part whose page is shorter than its size, and then counts no category', async () => {
    useMemories.mockReturnValue(
      hook({ total: 250, parts: { directives: 0, lasting: 0, passing: 250 } })
    );
    const { user } = render();
    await openPart(user, 'passing');

    // One row listed of 250: said with both figures, never a silent cut.
    expect(screen.getByText('memories.forgotten.shown_of_total')).toBeInTheDocument();
    const category = screen.getByRole('button', { name: /preference/i });
    expect(category).not.toHaveTextContent('(1)');
  });

  it('says a part none of whose rows the page lists, never as an empty part', async () => {
    useMemories.mockReturnValue(
      hook({
        memories: [memory({ id: 'r1', category: 'procedural', content: 'A rule', pinned: true })],
        total: 13,
        parts: { directives: 1, lasting: 0, passing: 12 },
      })
    );
    const { user } = render();
    await openPart(user, 'passing');

    expect(screen.getByText('memories.parts.none_listed')).toBeInTheDocument();
    expect(screen.queryByText('memories.parts.passing_empty')).not.toBeInTheDocument();
  });

  it('says the cut once, for the whole list, when the API stated no part size', async () => {
    useMemories.mockReturnValue(hook({ total: 250 }));
    const { user } = render();

    expect(screen.getByText('memories.forgotten.shown_of_total')).toBeInTheDocument();
    // Which part the page cut is unknown: no category is counted either.
    await openPart(user, 'passing');
    expect(screen.getByRole('button', { name: /preference/i })).not.toHaveTextContent('(1)');
    // Nor is a part the page lists nothing of said to hold nothing: its rows may be
    // the ones the page left out.
    await openPart(user, 'directives');
    expect(screen.queryByText('memories.parts.directives_empty')).not.toBeInTheDocument();
    await openPart(user, 'lasting');
    expect(screen.queryByText('memories.parts.lasting_empty')).not.toBeInTheDocument();
  });

  it('counts a category of a part the page lists whole', async () => {
    useMemories.mockReturnValue(
      hook({ total: 1, parts: { directives: 0, lasting: 0, passing: 1 } })
    );
    const { user } = render();
    await openPart(user, 'passing');

    expect(screen.queryByText('memories.forgotten.shown_of_total')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /preference/i })).toHaveTextContent('(1)');
  });

  it('says what a part holding nothing holds, in its own words', async () => {
    useMemories.mockReturnValue(hook({ memories: [], total: 0 }));
    const { user } = render();

    // A new account: how memories come to be, above the parts they will fill.
    expect(screen.getByText('memories.empty')).toBeInTheDocument();
    await openPart(user, 'directives');
    expect(screen.getByText('memories.parts.directives_empty')).toBeInTheDocument();
    await openPart(user, 'lasting');
    expect(screen.getByText('memories.parts.lasting_empty')).toBeInTheDocument();
    await openPart(user, 'passing');
    expect(screen.getByText('memories.parts.passing_empty')).toBeInTheDocument();
  });

  it('opens the history’s part on its own settings, once they are read', async () => {
    useExchangeHistory.mockReturnValue(historyHook({ history: HISTORY }));
    const { user } = render();

    await user.click(screen.getByText('memories.exchanges.title'));

    expect(
      await screen.findByRole('switch', { name: 'memories.exchanges.keep_label' })
    ).toBeChecked();
  });
});

describe('MemorySettings — AI proposal in the native create form', () => {
  it('claims one save, retains the proposal on refusal, and rejects a result arriving after an account change', async () => {
    let settle: (value: Memory) => void = () => undefined;
    const createMemory = vi
      .fn<MemoriesHook['createMemory']>()
      .mockRejectedValueOnce(new Error('offline'))
      .mockImplementation(
        () =>
          new Promise(resolve => {
            settle = resolve;
          })
      );
    useMemories.mockReturnValue(hook({ createMemory }));
    const view = render();
    act(() => {
      handOff('owner', {
        kind: 'memory',
        memory: { content: 'Private proposal', category: 'preference' },
      });
    });
    await screen.findByLabelText('memories.field_content *');
    await view.user.click(screen.getByRole('button', { name: 'memories.create_button' }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('memories.create_error'));
    expect(screen.getByLabelText('memories.field_content *')).toHaveValue('Private proposal');
    const button = screen.getByRole('button', { name: 'memories.create_button' });
    act(() => {
      fireEvent.click(button);
      fireEvent.click(button);
    });
    expect(createMemory).toHaveBeenCalledTimes(2);
    useAuth.mockReturnValue({
      user: makeUser({ id: 'another', memory_enabled: true }),
      refreshUser: vi.fn(),
    });
    act(() => setHandoffOwner('another'));
    view.rerender(<MemorySettings lng="en" />);
    await act(async () => settle(memory()));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(toast.success).not.toHaveBeenCalled();
  });
  it('receives a proposal while already open, permits editing, and saves only on the person’s click', async () => {
    const createMemory = vi.fn().mockResolvedValue(memory());
    useMemories.mockReturnValue(hook({ createMemory }));
    const { user } = render();
    act(() => {
      handOff('owner', {
        kind: 'memory',
        memory: {
          content: 'Prefers green tea',
          category: 'preference',
          usage_nuance: 'At breakfast',
          importance: 0.6,
        },
      });
    });
    const field = await screen.findByLabelText('memories.field_content *');
    expect(field).toHaveValue('Prefers green tea');
    expect(screen.getByLabelText('memories.field_usage_nuance')).toHaveValue('At breakfast');
    expect(createMemory).not.toHaveBeenCalled();
    await user.clear(field);
    await user.type(field, 'Prefers jasmine tea');
    await user.click(screen.getByRole('button', { name: 'memories.create_button' }));
    await waitFor(() =>
      expect(createMemory).toHaveBeenCalledWith(
        expect.objectContaining({
          content: 'Prefers jasmine tea',
          category: 'preference',
          importance: 0.6,
        })
      )
    );
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(toast.error).not.toHaveBeenCalled();
  });
  it('keeps a dirty form intact and presents a waiting proposal after cancellation', async () => {
    const { user } = render();
    await user.click(screen.getByRole('button', { name: 'memories.create' }));
    const field = await screen.findByLabelText('memories.field_content *');
    await user.type(field, 'My own unfinished memory');
    act(() => {
      handOff('owner', {
        kind: 'memory',
        memory: { content: 'New proposal', category: 'personal' },
      });
    });
    expect(field).toHaveValue('My own unfinished memory');
    expect(handoffStore.getSnapshot()).not.toBeNull();
    await user.click(screen.getByRole('button', { name: 'common.cancel' }));
    await waitFor(() =>
      expect(screen.getByLabelText('memories.field_content *')).toHaveValue('New proposal')
    );
  });
});

describe('MemorySettings — list', () => {
  it('shows a loading spinner while memories load', () => {
    useMemories.mockReturnValue(hook({ loading: true, memories: [] }));
    render();
    expect(screen.getByRole('status')).toBeInTheDocument();
  });

  it('keeps a category collapsed until it is opened', async () => {
    const { user } = render();
    expect(screen.queryByText('Prefers concise answers')).not.toBeInTheDocument();
    await openCategory(user);
    expect(await screen.findByText('Prefers concise answers')).toBeInTheDocument();
  });
});

describe('MemorySettings — the rules and directives', () => {
  /** A rule as the API sends it: qualified and weighted like any memory, and always pinned. */
  const rule = (over: Partial<Memory> = {}) =>
    memory({ id: 'r1', category: 'procedural', content: 'Answer briefly', pinned: true, ...over });

  it('tells the person what LIA does with their rules, with no promise it never removes one', async () => {
    useMemories.mockReturnValue(hook({ memories: [rule()] }));
    const { user } = render();

    await openPart(user, 'directives');

    expect(screen.getByText('memories.procedural_note')).toBeInTheDocument();
    expect(screen.queryByText('memories.procedural_never_deleted')).not.toBeInTheDocument();
  });

  it('offers no pin on a directive, which is always pinned', async () => {
    useMemories.mockReturnValue(hook({ memories: [rule()] }));
    const { user } = render();

    await openPart(user, 'directives');

    expect(await screen.findByText('Answer briefly')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: PIN })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: UNPIN })).not.toBeInTheDocument();
    // What a row still offers: its edit and its deletion.
    expect(screen.getByRole('button', { name: 'memories.edit' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: DELETE })).toBeInTheDocument();
  });

  it('shows a rule as its text: nothing that qualifies it, nothing that weights it', async () => {
    useMemories.mockReturnValue(
      hook({
        memories: [
          rule({
            usage_nuance: 'when answering',
            trigger_topic: 'style',
            emotional_weight: 8,
            importance: 0.9,
            usage_count: 12,
          }),
        ],
      })
    );
    const { user } = render();

    await openPart(user, 'directives');

    const row = rowOf('Answer briefly');
    expect(row).not.toHaveTextContent('when answering');
    expect(row).not.toHaveTextContent('style');
    expect(row).not.toHaveTextContent('90%');
    expect(row).not.toHaveTextContent('12×');
    expect(within(row).queryByTitle(/memories\.field_emotional_weight/)).toBeNull();
    // The one detail kept: when the rule was set.
    expect(within(row).getByTitle('memories.created_at')).toBeInTheDocument();
  });

  it('edits a rule as its text alone: nothing else is asked, and nothing else is sent', async () => {
    const updateMemory = vi.fn().mockResolvedValue(undefined);
    useMemories.mockReturnValue(
      hook({
        memories: [rule({ usage_nuance: 'when answering', trigger_topic: 'style' })],
        updateMemory,
      })
    );
    const { user } = render();
    await openPart(user, 'directives');

    await user.click(screen.getByRole('button', { name: 'memories.edit' }));
    const text = await screen.findByLabelText('memories.field_content');
    expect(screen.queryByLabelText('memories.field_usage_nuance')).toBeNull();
    expect(screen.queryByLabelText('memories.field_trigger_topic')).toBeNull();
    expect(screen.queryByRole('slider')).toBeNull();
    await user.clear(text);
    await user.type(text, 'Answer in three lines');
    await user.click(screen.getByRole('button', { name: 'common.save' }));

    // What the row holds of the rest stays as the API has it: a field left out of the
    // change is left as it is.
    await waitFor(() =>
      expect(updateMemory).toHaveBeenCalledWith('r1', {
        content: 'Answer in three lines',
        category: 'procedural',
      })
    );
  });

  it('never holds a rule’s save for a value its form does not show', async () => {
    // A nuance past its bound, on a row that became a rule: hidden, it would hold Save
    // for a reason the form never states. It is neither judged nor sent.
    const updateMemory = vi.fn().mockResolvedValue(undefined);
    useMemories.mockReturnValue(
      hook({
        memories: [rule({ usage_nuance: 'x'.repeat(LIMITS.usage_nuance_max_chars + 1) })],
        updateMemory,
      })
    );
    const { user } = render();
    await openPart(user, 'directives');

    await user.click(screen.getByRole('button', { name: 'memories.edit' }));
    await screen.findByLabelText('memories.field_content');
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    const save = screen.getByRole('button', { name: 'common.save' });
    expect(save).toBeEnabled();
    await user.click(save);

    await waitFor(() =>
      expect(updateMemory).toHaveBeenCalledWith('r1', {
        content: 'Answer briefly',
        category: 'procedural',
      })
    );
  });

  it('creates a rule from its text alone', async () => {
    const createMemory = vi.fn().mockResolvedValue(rule({ id: 'r2' }));
    useMemories.mockReturnValue(hook({ createMemory }));
    const { user } = render();
    // A proposal arrives as a rule, with a qualification a rule does not carry.
    act(() => {
      handOff('owner', {
        kind: 'memory',
        memory: { content: 'Answer in French', category: 'procedural', usage_nuance: 'always' },
      });
    });

    await screen.findByLabelText('memories.field_content *');
    expect(screen.queryByLabelText('memories.field_usage_nuance')).toBeNull();
    await user.click(screen.getByRole('button', { name: 'memories.create_button' }));

    await waitFor(() =>
      expect(createMemory).toHaveBeenCalledWith({
        content: 'Answer in French',
        category: 'procedural',
      })
    );
  });

  it('says when the directives are too long to be all read, and only then', async () => {
    useMemories.mockReturnValue(hook({ memories: [rule()] }));
    const { user, rerender } = render();
    await openPart(user, 'directives');
    expect(screen.queryByText('memories.directives_over_budget')).not.toBeInTheDocument();

    useMemoryLifetimes.mockReturnValue(
      lifetimesHook({
        lifetimes: {
          ...LIFETIMES,
          directives: { count: 40, total_chars: 15000, max_chars: 12000, read_whole: false },
        },
      })
    );
    rerender(<MemorySettings lng="en" />);

    expect(screen.getByText('memories.directives_over_budget')).toBeInTheDocument();
  });

  it('reads the lifetimes again when the directives of the list change', () => {
    const first = memory({ id: 'r1', category: 'procedural', content: 'Answer briefly' });
    useMemories.mockReturnValue(hook({ memories: [first, memory()] }));
    const { rerender } = render();
    const before = useMemoryLifetimes.mock.lastCall?.[0];

    // A fact edited: the directives did not move, the key stays.
    useMemories.mockReturnValue(
      hook({ memories: [first, memory({ content: 'Prefers bullet points' })] })
    );
    rerender(<MemorySettings lng="en" />);
    expect(useMemoryLifetimes.mock.lastCall?.[0]).toBe(before);

    // A directive rewritten: its size moved, the key follows.
    useMemories.mockReturnValue(
      hook({ memories: [{ ...first, content: 'Answer in three lines at most' }, memory()] })
    );
    rerender(<MemorySettings lng="en" />);
    expect(useMemoryLifetimes.mock.lastCall?.[0]).not.toBe(before);
  });
});

describe('MemorySettings — a passing fact and the day it fades', () => {
  it('says the day on an unpinned fact, and nothing on a memory that lasts', async () => {
    useMemories.mockReturnValue(
      hook({
        memories: [
          memory({ id: 'passing', content: 'A trip in April', fades_at: '2099-04-07T15:00:00Z' }),
          memory({ id: 'lasting', content: 'Born in spring', pinned: true, fades_at: null }),
        ],
      })
    );
    const { user, container } = render();
    const [, lasting, passing] = Array.from(container.querySelectorAll('details'));
    await openPart(user, 'lasting');
    await user.click(within(lasting).getByRole('button', { name: /preference/i }));
    await openPart(user, 'passing');
    await user.click(within(passing).getByRole('button', { name: /preference/i }));

    await screen.findByText('A trip in April');
    expect(within(rowOf('A trip in April')).getByText('memories.fades_on')).toBeInTheDocument();
    expect(within(rowOf('Born in spring')).queryByText('memories.fades_on')).toBeNull();
    expect(screen.queryByText('memories.fades_next_pass')).not.toBeInTheDocument();
  });

  it('says a day already passed as the next nightly pass, never as a past date', async () => {
    useMemories.mockReturnValue(
      hook({ memories: [memory({ content: 'An old plan', fades_at: '2020-01-01T00:00:00Z' })] })
    );
    const { user } = render();
    await openCategory(user);

    expect(await screen.findByText('memories.fades_next_pass')).toBeInTheDocument();
    expect(screen.queryByText('memories.fades_on')).not.toBeInTheDocument();
  });
});

/** The screen with the passing facts' part open: their count of days, their trail. */
async function passingOpened() {
  const view = render();
  await openPart(view.user, 'passing');
  return view;
}

describe('MemorySettings — the count of days of passing facts', () => {
  const field = () => screen.getByLabelText('memories.lifetimes.days_label');
  const save = () => screen.getByRole('button', { name: 'common.save' });

  it('stands with the facts it makes fade: in their part, nowhere while it is folded', async () => {
    const { user } = render();

    expect(screen.queryByLabelText('memories.lifetimes.days_label')).not.toBeInTheDocument();
    await openPart(user, 'passing');

    expect(field()).toHaveValue(180);
  });

  it('shows the count the API holds, and refuses a save that changes nothing', async () => {
    const setRetentionDays = vi.fn().mockResolvedValue(undefined);
    useMemoryLifetimes.mockReturnValue(lifetimesHook({ setRetentionDays }));
    const { user } = await passingOpened();

    expect(field()).toHaveValue(180);
    expect(save()).toHaveAttribute('aria-disabled', 'true');
    await user.click(save());

    expect(setRetentionDays).not.toHaveBeenCalled();
  });

  it('saves a new count, says so, and reads the list again for its new days', async () => {
    const setRetentionDays = vi.fn().mockResolvedValue(undefined);
    const refetch = vi.fn().mockResolvedValue(undefined);
    useMemories.mockReturnValue(hook({ refetch }));
    useMemoryLifetimes.mockReturnValue(lifetimesHook({ setRetentionDays }));
    const { user } = await passingOpened();

    await user.clear(field());
    await user.type(field(), '30');
    // A shorter count is announced with what it does that night.
    expect(screen.getByText('memories.lifetimes.shorter_note')).toBeInTheDocument();
    await user.click(save());

    await waitFor(() => expect(setRetentionDays).toHaveBeenCalledWith(30));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('memories.lifetimes.saved'));
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it.each(['0', '36501', '12.5', ''])(
    'withholds the save of « %s » and says the bounds',
    async typed => {
      const setRetentionDays = vi.fn().mockResolvedValue(undefined);
      useMemoryLifetimes.mockReturnValue(lifetimesHook({ setRetentionDays }));
      const { user } = await passingOpened();

      await user.clear(field());
      if (typed) await user.type(field(), typed);
      await user.click(save());

      expect(setRetentionDays).not.toHaveBeenCalled();
      expect(screen.getByRole('alert')).toHaveTextContent('memories.lifetimes.days_invalid');
      expect(field()).toHaveAttribute('aria-invalid', 'true');
    }
  );

  it('reports a count the API refused, and keeps what was typed', async () => {
    const setRetentionDays = vi.fn().mockRejectedValue(new Error('boom'));
    const refetch = vi.fn().mockResolvedValue(undefined);
    useMemories.mockReturnValue(hook({ refetch }));
    useMemoryLifetimes.mockReturnValue(lifetimesHook({ setRetentionDays }));
    const { user } = await passingOpened();

    await user.clear(field());
    await user.type(field(), '365');
    await user.click(save());

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('memories.lifetimes.save_error'));
    expect(field()).toHaveValue(365);
    expect(refetch).not.toHaveBeenCalled();
  });

  it('says a failed read of the lifetimes, with its retry, and keeps the list', async () => {
    const retry = vi.fn();
    useMemoryLifetimes.mockReturnValue(
      lifetimesHook({ lifetimes: undefined, failed: true, retry })
    );
    const { user, container } = await passingOpened();

    // Unread, the count is promised nowhere: the part's own line says no number of days.
    expect(container.querySelectorAll('details > summary')[2]).toHaveTextContent(
      'memories.parts.passing_description_unknown'
    );
    expect(screen.getByRole('alert')).toHaveTextContent('memories.lifetimes.load_error');
    expect(screen.queryByLabelText('memories.lifetimes.days_label')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'common.retry' }));

    expect(retry).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('button', { name: /preference/i })).toBeInTheDocument();
  });
});

describe('MemorySettings — the facts that faded', () => {
  it('shows nothing while no fact has faded', async () => {
    await passingOpened();
    expect(screen.queryByText('memories.forgotten.title')).not.toBeInTheDocument();
  });

  it('lists a faded fact under its exact total, and restores it', async () => {
    const restore = vi.fn().mockResolvedValue(undefined);
    const refetch = vi.fn().mockResolvedValue(undefined);
    useMemories.mockReturnValue(hook({ refetch }));
    useMemoryLifetimes.mockReturnValue(
      lifetimesHook({ forgotten: [faded()], forgottenTotal: 12, restore })
    );
    const { user } = await passingOpened();

    // Folded: the total is what the person chooses from.
    expect(screen.queryByText('A trip planned for the spring')).not.toBeInTheDocument();
    await user.click(screen.getByText('memories.forgotten.title'));
    expect(await screen.findByText('A trip planned for the spring')).toBeInTheDocument();
    // The page is shorter than the total: said, never a silent cut.
    expect(screen.getByText('memories.forgotten.shown_of_total')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'memories.forgotten.restore' }));

    await waitFor(() => expect(restore).toHaveBeenCalledWith('f1'));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('memories.forgotten.restored'));
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it('reports a restore that failed and reads nothing again', async () => {
    const refetch = vi.fn().mockResolvedValue(undefined);
    useMemories.mockReturnValue(hook({ refetch }));
    useMemoryLifetimes.mockReturnValue(
      lifetimesHook({
        forgotten: [faded()],
        forgottenTotal: 1,
        restore: vi.fn().mockRejectedValue(new Error('boom')),
      })
    );
    const { user } = await passingOpened();

    await user.click(screen.getByText('memories.forgotten.title'));
    await user.click(await screen.findByRole('button', { name: 'memories.forgotten.restore' }));

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('memories.forgotten.restore_error')
    );
    expect(refetch).not.toHaveBeenCalled();
  });

  it('reads the trail again once every memory is deleted: the faded facts went with them', async () => {
    const rereadForgotten = vi.fn().mockResolvedValue(undefined);
    const deleteAllMemories = vi.fn().mockResolvedValue(undefined);
    useMemories.mockReturnValue(hook({ deleteAllMemories }));
    useMemoryLifetimes.mockReturnValue(lifetimesHook({ rereadForgotten }));
    const { user } = render();

    await user.click(await screen.findByRole('button', { name: 'memories.delete_all' }));
    await user.click(
      await screen.findByRole('button', { name: 'memories.delete_all_including_pinned' })
    );

    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('memories.delete_all_success'));
    expect(rereadForgotten).toHaveBeenCalledTimes(1);
  });

  it('leaves the trail as it is when the deletion failed', async () => {
    const rereadForgotten = vi.fn().mockResolvedValue(undefined);
    const deleteAllMemories = vi.fn().mockRejectedValue(new Error('boom'));
    useMemories.mockReturnValue(hook({ deleteAllMemories }));
    useMemoryLifetimes.mockReturnValue(lifetimesHook({ rereadForgotten }));
    const { user } = render();

    await user.click(await screen.findByRole('button', { name: 'memories.delete_all' }));
    await user.click(
      await screen.findByRole('button', { name: 'memories.delete_all_including_pinned' })
    );

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('memories.delete_all_error'));
    expect(rereadForgotten).not.toHaveBeenCalled();
  });

  it('alternates its grounds: a part on the page’s ground, the trail on the card, a faded fact on the page’s again', async () => {
    // The section is the card. Colours as the browser paints them, in light and in
    // dark: e2e/smoke/settings-memory-grounds.spec.ts.
    useMemoryLifetimes.mockReturnValue(lifetimesHook({ forgotten: [faded()], forgottenTotal: 1 }));
    const { user, container } = await passingOpened();

    const part = container.querySelectorAll('details')[2];
    expect(part).toHaveClass('bg-background');
    // The count draws no panel of its own: it stands on its part's ground.
    const count = screen.getByLabelText('memories.lifetimes.days_label').closest('form');
    expect(count?.closest('.bg-card, .bg-background')).toBe(part);
    const trail = screen.getByText('memories.forgotten.title').closest('details');
    expect(trail).toHaveClass('bg-card');
    await user.click(screen.getByText('memories.forgotten.title'));
    expect((await screen.findByText(faded().content)).closest('li')).toHaveClass('bg-background');
    // A fact's row, in its category, is the card on the part's ground.
    await user.click(screen.getByRole('button', { name: /preference/i }));
    expect(rowOf('Prefers concise answers')).toHaveClass('bg-card');
  });
});

describe('MemorySettings — the search over every memory', () => {
  const none = { items: [], total: 0 };

  it('finds in place of the parts, and an act on a memory found reads the search again', async () => {
    const togglePin = vi.fn().mockResolvedValue(undefined);
    const found = memory({ id: 'far', content: 'A gravel bike, past the page', pinned: false });
    useMemories.mockReturnValue(hook({ togglePin, searchBounds: { min: 2, max: 200 } }));
    useMemorySearch.mockReturnValue(
      searchHook({
        found: {
          query: 'gravel',
          directives: none,
          lasting: none,
          passing: { items: [found], total: 1 },
          exchanges: none,
          journal: none,
        },
      })
    );
    const { user, container } = render();
    expect(container.querySelectorAll('details > summary').length).toBeGreaterThan(0);

    await user.type(screen.getByRole('searchbox', { name: 'memories.search.label' }), 'gravel');
    await waitFor(() =>
      expect(useMemorySearch).toHaveBeenLastCalledWith('gravel', expect.any(String))
    );
    // The parts make way for what the words found.
    expect(container.querySelectorAll('details > summary')).toHaveLength(0);
    expect(screen.getByRole('region', { name: 'memories.search.region' })).toBeInTheDocument();
    const before = useMemorySearch.mock.lastCall?.[1];

    // The memory found keeps the screen's acts, and acting reads the search again.
    await user.click(screen.getByRole('button', { name: PIN }));
    await waitFor(() => expect(togglePin).toHaveBeenCalledWith('far', true));
    await waitFor(() => expect(useMemorySearch.mock.lastCall?.[1]).not.toBe(before));
  });

  it('offers no search to an API that publishes no bounds', () => {
    render();
    expect(screen.queryByRole('searchbox', { name: 'memories.search.label' })).toBeNull();
  });
});

describe('MemorySettings — pinning', () => {
  it('pins an unpinned memory and confirms accordingly', async () => {
    const togglePin = vi.fn().mockResolvedValue(undefined);
    useMemories.mockReturnValue(hook({ memories: [memory({ pinned: false })], togglePin }));
    const { user } = render();
    await openCategory(user);
    await user.click(await screen.findByRole('button', { name: PIN }));
    await waitFor(() => expect(togglePin).toHaveBeenCalledWith('m1', true));
    expect(toast.success).toHaveBeenCalledWith('memories.pin_success');
  });

  it('unpins a pinned memory with the opposite wording', async () => {
    const togglePin = vi.fn().mockResolvedValue(undefined);
    useMemories.mockReturnValue(hook({ memories: [memory({ pinned: true })], togglePin }));
    const { user } = render();
    await openCategory(user, 'lasting');
    await user.click(await screen.findByRole('button', { name: UNPIN }));
    await waitFor(() => expect(togglePin).toHaveBeenCalledWith('m1', false));
    expect(toast.success).toHaveBeenCalledWith('memories.unpin_success');
  });

  it('keeps the keyboard in the part a fact left: on the fact now at its place', async () => {
    const first = memory({
      id: 'p1',
      content: 'A trip in April',
      created_at: '2026-04-02T00:00:00Z',
    });
    const second = memory({
      id: 'p2',
      content: 'A course in May',
      created_at: '2026-04-01T00:00:00Z',
    });
    useMemories.mockReturnValue(hook({ memories: [first, second], total: 2 }));
    const { user, rerender } = render();
    await openCategory(user);
    const pin = within(rowOf('A trip in April')).getByRole('button', { name: PIN });
    await user.click(pin);
    expect(pin).toHaveFocus();

    // The API confirmed: the fact now lasts, and its row leaves the passing facts.
    useMemories.mockReturnValue(hook({ memories: [{ ...first, pinned: true }, second], total: 2 }));
    rerender(<MemorySettings lng="en" />);

    await waitFor(() =>
      expect(within(rowOf('A course in May')).getByRole('button', { name: PIN })).toHaveFocus()
    );
    expect(screen.queryByText('A trip in April')).not.toBeInTheDocument();
  });

  it('hands the keyboard to the part itself when its last fact left it', async () => {
    const only = memory({ id: 'p1', content: 'A trip in April' });
    useMemories.mockReturnValue(hook({ memories: [only], total: 1 }));
    const { user, rerender, container } = render();
    await openCategory(user);
    await user.click(within(rowOf('A trip in April')).getByRole('button', { name: PIN }));

    useMemories.mockReturnValue(hook({ memories: [{ ...only, pinned: true }], total: 1 }));
    rerender(<MemorySettings lng="en" />);

    const passing = container.querySelectorAll('details > summary')[2];
    await waitFor(() => expect(passing).toHaveFocus());
    // The part now says it holds nothing, where its rows stood.
    expect(screen.getByText('memories.parts.passing_empty')).toBeInTheDocument();
  });

  it('reports a failed pin toggle', async () => {
    useMemories.mockReturnValue(
      hook({ memories: [memory()], togglePin: vi.fn().mockRejectedValue(new Error('boom')) })
    );
    const { user } = render();
    await openCategory(user);
    await user.click(await screen.findByRole('button', { name: PIN }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('memories.pin_error'));
  });
});

describe('MemorySettings — asymmetric deletion', () => {
  it('deletes an ordinary memory on the spot', async () => {
    const deleteMemory = vi.fn().mockResolvedValue(undefined);
    useMemories.mockReturnValue(hook({ memories: [memory({ pinned: false })], deleteMemory }));
    const { user } = render();
    await openCategory(user);
    await user.click(await screen.findByRole('button', { name: DELETE }));
    await waitFor(() => expect(deleteMemory).toHaveBeenCalledWith('m1'));
    expect(toast.success).toHaveBeenCalledWith('memories.delete_success');
  });

  it('never deletes a pinned memory without a confirmation', async () => {
    const deleteMemory = vi.fn().mockResolvedValue(undefined);
    useMemories.mockReturnValue(hook({ memories: [memory({ pinned: true })], deleteMemory }));
    const { user } = render();
    await openCategory(user, 'lasting');
    await user.click(await screen.findByRole('button', { name: DELETE }));
    // The click only arms the confirmation — nothing is destroyed yet.
    expect(deleteMemory).not.toHaveBeenCalled();
  });

  it('reports a failed deletion', async () => {
    useMemories.mockReturnValue(
      hook({
        memories: [memory({ pinned: false })],
        deleteMemory: vi.fn().mockRejectedValue(new Error('boom')),
      })
    );
    const { user } = render();
    await openCategory(user);
    await user.click(await screen.findByRole('button', { name: DELETE }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('memories.delete_error'));
  });
});

describe('MemorySettings — memory switch', () => {
  it('persists the memory preference and refreshes the user', async () => {
    const ctx = { user: makeUser({ memory_enabled: true }), refreshUser: vi.fn() };
    useAuth.mockReturnValue(ctx);
    const { user } = render();
    await user.click(screen.getByRole('switch'));
    await waitFor(() =>
      expect(patch).toHaveBeenCalledWith('/auth/me/memory-preference', { memory_enabled: false })
    );
    expect(ctx.refreshUser).toHaveBeenCalled();
    expect(toast.success).toHaveBeenCalledWith('memories.disabled_success');
  });

  it('reports a failed preference change', async () => {
    patch.mockRejectedValue(new Error('boom'));
    const refetch = vi.fn().mockResolvedValue(undefined);
    useMemories.mockReturnValue(hook({ refetch }));
    const { user } = render();
    await user.click(screen.getByRole('switch'));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('common.error'));
    expect(refetch).not.toHaveBeenCalled();
  });

  it('reads the list again once the switch is written: the days the rows show depend on it', async () => {
    const refetch = vi.fn().mockResolvedValue(undefined);
    useMemories.mockReturnValue(hook({ refetch }));
    const { user } = render();

    await user.click(screen.getByRole('switch'));

    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('memories.disabled_success'));
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it('says that nothing fades while memory is off, and nothing of the kind while it is on', async () => {
    const view = await passingOpened();
    const folded = () => view.container.querySelectorAll('details > summary')[2];
    expect(screen.queryByText('memories.lifetimes.paused_note')).not.toBeInTheDocument();
    expect(folded()).toHaveTextContent(/memories\.parts\.passing_description$/);

    useAuth.mockReturnValue({
      user: makeUser({ id: 'owner', memory_enabled: false }),
      refreshUser: vi.fn(),
    });
    view.rerender(<MemorySettings lng="en" />);

    expect(screen.getByText('memories.lifetimes.paused_note')).toBeInTheDocument();
    // The part's own line, read while it is folded, promises no count that is not running.
    expect(folded()).toHaveTextContent(/memories\.parts\.passing_description_paused$/);
  });
});

/**
 * Export stays a VISIBLE button at every size (owner request 2026-08-05):
 * folded into the phone "⋯" menu it read as absent. With export pinned and
 * nothing else foldable, the "⋯" trigger must not render at all.
 */
describe('MemorySettings — pinned export', () => {
  it('keeps Export inline with no size gating and no "⋯" menu', async () => {
    render();
    const exportBtn = await screen.findByRole('button', { name: 'memories.export' });
    expect(exportBtn.closest('.hidden')).toBeNull();
    expect(screen.queryByRole('button', { name: 'common.more_actions' })).toBeNull();
  });
});

describe('MemorySettings — importing an export', () => {
  const exported = () => new File(['content,category\nA fact,personal\n'], 'memories.csv');
  const picker = () => screen.findByLabelText('memories.import_file');

  it('offers Import beside Export, at every size, even with no memory yet', async () => {
    useMemories.mockReturnValue(hook({ memories: [], total: 0 }));
    render();

    const action = await screen.findByRole('button', { name: 'memories.import' });
    expect(action.closest('.hidden')).toBeNull();
    expect(action).toBeEnabled();
  });

  it('sends the picked export and says what became of every entry', async () => {
    const importMemories = vi.fn<MemoriesHook['importMemories']>().mockResolvedValue({
      total: 3,
      imported: 2,
      already_present: 1,
      duplicates: 0,
      invalid: 0,
    });
    useMemories.mockReturnValue(hook({ importMemories }));
    const { user } = render();
    const file = exported();

    await user.upload(await picker(), file);

    await waitFor(() => expect(importMemories).toHaveBeenCalledWith(file));
    expect(toast.success).toHaveBeenCalledWith(
      'memories.import_imported · memories.import_already_present'
    );
    // The same file picked again is a new choice, not no change.
    expect(await picker()).toHaveValue('');
  });

  it('does not call a file that brought nothing new a success', async () => {
    const importMemories = vi.fn<MemoriesHook['importMemories']>().mockResolvedValue({
      total: 2,
      imported: 0,
      already_present: 2,
      duplicates: 0,
      invalid: 0,
    });
    useMemories.mockReturnValue(hook({ importMemories }));
    const { user } = render();

    await user.upload(await picker(), exported());

    await waitFor(() =>
      expect(toast.info).toHaveBeenCalledWith(
        'memories.import_imported · memories.import_already_present'
      )
    );
    expect(toast.success).not.toHaveBeenCalled();
  });

  it('says why the API refused the file, in the API’s own words', async () => {
    const importMemories = vi
      .fn<MemoriesHook['importMemories']>()
      .mockRejectedValue(new Error('This file is not a LIA memories export (CSV or JSON)'));
    useMemories.mockReturnValue(hook({ importMemories }));
    const { user } = render();

    await user.upload(await picker(), exported());

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        'This file is not a LIA memories export (CSV or JSON)'
      )
    );
  });

  it('does not send a file larger than the import reads: the bound is published', async () => {
    const importMemories = vi.fn<MemoriesHook['importMemories']>();
    useMemories.mockReturnValue(hook({ importMemories }));
    const { user } = render();
    const oversized = exported();
    Object.defineProperty(oversized, 'size', { value: 64 * 1024 + 1 });

    await user.upload(await picker(), oversized);

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('memories.import_too_large'));
    expect(importMemories).not.toHaveBeenCalled();
  });

  it('opens the file picker from the action', async () => {
    const { user } = render();
    const opened = vi.spyOn(await picker(), 'click');

    await user.click(await screen.findByRole('button', { name: 'memories.import' }));

    expect(opened).toHaveBeenCalledTimes(1);
  });

  it('holds the action while an import runs, without dropping it from the page', async () => {
    useMemories.mockReturnValue(hook({ importing: true }));
    const { user } = render();
    const opened = vi.spyOn(await picker(), 'click');

    const action = await screen.findByRole('button', { name: 'memories.import' });
    // Busy, never natively disabled: a control disabled while it holds the
    // focus drops the keyboard user who just activated it back on the page top.
    expect(action).toHaveAttribute('aria-busy', 'true');
    expect(action).toBeEnabled();
    // The guard, not the attribute, is what refuses a second file meanwhile.
    await user.click(action);
    expect(opened).not.toHaveBeenCalled();
  });
});

describe('MemorySettings — a busy control keeps the keyboard, never disabled', () => {
  it('holds Delete all while a deletion runs: the closing confirmation hands the focus back to it', async () => {
    useMemories.mockReturnValue(hook({ deletingAll: true }));
    const { user } = render();

    const action = await screen.findByRole('button', { name: 'memories.delete_all' });
    expect(action).toHaveAttribute('aria-busy', 'true');
    expect(action).toBeEnabled();
    await user.click(action);
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
  });

  it('holds Delete all once nothing is left, refusing it, the focus kept', async () => {
    useMemories.mockReturnValue(hook());
    const { user, rerender } = render();
    const action = await screen.findByRole('button', { name: 'memories.delete_all' });
    action.focus();

    // The mass deletion landed: nothing left to delete, its very result.
    useMemories.mockReturnValue(hook({ memories: [], total: 0 }));
    rerender(<MemorySettings lng="en" />);

    expect(action).toHaveAttribute('aria-disabled', 'true');
    expect(action).not.toBeDisabled();
    expect(action).toHaveFocus();
    await user.click(action);
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
  });

  it('holds Save while an edit is saved, focus kept, a second save refused', async () => {
    const updateMemory = vi.fn();
    useMemories.mockReturnValue(hook({ updateMemory }));
    const { user, rerender } = render();
    await openCategory(user);
    await user.click(await screen.findByRole('button', { name: 'memories.edit' }));
    const save = await screen.findByRole('button', { name: 'common.save' });
    save.focus();

    useMemories.mockReturnValue(hook({ updateMemory, updating: true }));
    rerender(<MemorySettings lng="en" />);

    expect(save).toHaveAttribute('aria-disabled', 'true');
    expect(save).not.toBeDisabled();
    expect(save).toHaveFocus();
    await user.click(save);
    expect(updateMemory).not.toHaveBeenCalled();
  });

  it('holds the create button while a memory is created, focus kept, a second one refused', async () => {
    let settle: (value: Memory) => void = () => undefined;
    const createMemory = vi.fn<MemoriesHook['createMemory']>(
      () =>
        new Promise(resolve => {
          settle = resolve;
        })
    );
    useMemories.mockReturnValue(hook({ createMemory }));
    const { user } = render();
    await user.click(screen.getByRole('button', { name: 'memories.create' }));
    await user.type(
      await screen.findByLabelText('memories.field_content *'),
      'Prefers jasmine tea'
    );
    const create = screen.getByRole('button', { name: 'memories.create_button' });

    await user.click(create);

    await waitFor(() => expect(create).toHaveAttribute('aria-disabled', 'true'));
    expect(create).not.toBeDisabled();
    expect(create).toHaveFocus();
    await user.click(create);
    expect(createMemory).toHaveBeenCalledTimes(1);
    await act(async () => settle(memory()));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('holds the pinned memory’s confirmation while a deletion runs, refusing, then acting on its own memory', async () => {
    let release: () => void = () => {};
    const deleteMemory = vi.fn(
      (id: string) =>
        new Promise<void>(resolve => {
          if (id === 'm1') release = resolve;
          else resolve();
        })
    );
    const pinned = [
      memory({ pinned: true }),
      memory({ id: 'm2', pinned: true, content: 'Lives in Lyon' }),
    ];
    useMemories.mockReturnValue(hook({ memories: pinned, deleteMemory }));
    const { user, rerender } = render();
    await openCategory(user, 'lasting');
    const [first, second] = await screen.findAllByRole('button', { name: DELETE });
    await user.click(first);
    await user.click(
      within(await screen.findByRole('alertdialog')).getByRole('button', {
        name: /memories\.delete/,
      })
    );
    expect(deleteMemory).toHaveBeenCalledWith('m1');

    // The other pinned memory's deletion is asked while the first is on its way.
    await user.click(second);
    const dialog = await screen.findByRole('alertdialog');
    useMemories.mockReturnValue(hook({ memories: pinned, deleteMemory, deleting: true }));
    rerender(<MemorySettings lng="en" />);

    // Its spinner joins the name while it runs: the confirm is the dialog's button saying delete.
    const confirm = within(dialog).getByRole('button', { name: /memories\.delete/ });
    expect(confirm).toHaveAttribute('aria-disabled', 'true');
    expect(confirm).not.toBeDisabled();
    await user.click(confirm);
    expect(confirm).toHaveFocus();
    expect(deleteMemory).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('alertdialog')).toBeInTheDocument();

    // The first deletion lands: the question asked about the other memory stays open.
    await act(async () => release());
    useMemories.mockReturnValue(hook({ memories: pinned, deleteMemory }));
    rerender(<MemorySettings lng="en" />);
    expect(screen.getByRole('alertdialog')).toHaveTextContent('Lives in Lyon');
    await user.click(within(dialog).getByRole('button', { name: /memories\.delete/ }));
    expect(deleteMemory).toHaveBeenLastCalledWith('m2');
  });
});

describe('MemorySettings — the form says what the API would refuse', () => {
  // Measured in production on 2026-11-06: a 495-character memory, a few words added,
  // and five saves answered the same bare error, while the API refused the text for
  // its length. The person tried unpinning it, a reason the screen never gave.
  const SAVE = 'common.save';
  const CONTENT = 'memories.field_content';

  async function openEdit(user: ReturnType<typeof render>['user']) {
    await openCategory(user);
    await user.click(await screen.findByRole('button', { name: 'memories.edit' }));
    return screen.findByLabelText(CONTENT);
  }

  it('says why, and holds Save, the moment a memory outgrows its bound', async () => {
    const updateMemory = vi.fn();
    useMemories.mockReturnValue(
      hook({ memories: [memory({ content: 'x'.repeat(495) })], updateMemory })
    );
    const { user } = render();
    const field = await openEdit(user);

    await user.type(field, 'plus !');

    expect(await screen.findByRole('alert')).toHaveTextContent('memories.text_too_long');
    expect(field).toHaveAttribute('aria-invalid', 'true');
    const save = screen.getByRole('button', { name: SAVE });
    expect(save).toBeDisabled();
    await user.click(save);
    expect(updateMemory).not.toHaveBeenCalled();
  });

  it('saves again once the text is back within its bound', async () => {
    const updateMemory = vi.fn().mockResolvedValue(undefined);
    useMemories.mockReturnValue(
      hook({ memories: [memory({ content: 'x'.repeat(495) })], updateMemory })
    );
    const { user } = render();
    const field = await openEdit(user);

    await user.type(field, 'plus !{Backspace}');

    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: SAVE }));
    await waitFor(() =>
      expect(updateMemory).toHaveBeenCalledWith(
        'm1',
        expect.objectContaining({ content: `${'x'.repeat(495)}plus ` })
      )
    );
    expect(toast.success).toHaveBeenCalledWith('memories.update_success');
  });

  it.each([
    ['a text the API refused', 422, 'memories.text_refused'],
    ['any other failure', 500, 'memories.update_error'],
  ])('says so for %s', async (_case, status, expected) => {
    const updateMemory = vi.fn().mockRejectedValue(Object.assign(new Error('refused'), { status }));
    useMemories.mockReturnValue(hook({ updateMemory }));
    const { user } = render();
    await openEdit(user);

    await user.click(screen.getByRole('button', { name: SAVE }));

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(expected));
  });

  it('counts an emoji once, as the API does', async () => {
    useMemories.mockReturnValue(hook({ memories: [memory({ content: '😀'.repeat(500) })] }));
    const { user } = render();
    await openEdit(user);

    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: SAVE })).toBeEnabled();
  });

  it('attaches the count to the field, for whoever cannot see it', async () => {
    const { user } = render();
    const field = await openEdit(user);

    expect(field).toHaveAccessibleDescription('memories.characters');
  });

  it.each([
    ['memories.field_trigger_topic', LIMITS.trigger_topic_max_chars],
    ['memories.field_usage_nuance', LIMITS.usage_nuance_max_chars],
  ])('holds %s to its own bound', async (label, ceiling) => {
    const { user } = render();
    await openEdit(user);

    fireEvent.change(screen.getByLabelText(label), { target: { value: 'x'.repeat(ceiling) } });
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: SAVE })).toBeEnabled();

    fireEvent.change(screen.getByLabelText(label), {
      target: { value: 'x'.repeat(ceiling + 1) },
    });
    expect(await screen.findByRole('alert')).toHaveTextContent('memories.text_too_long');
    expect(screen.getByRole('button', { name: SAVE })).toBeDisabled();
  });

  it('clears a nuance and a trigger for real: an emptied field reaches the API', async () => {
    const updateMemory = vi.fn().mockResolvedValue(undefined);
    useMemories.mockReturnValue(hook({ updateMemory }));
    const { user } = render();
    await openEdit(user);

    await user.clear(screen.getByLabelText('memories.field_usage_nuance'));
    await user.clear(screen.getByLabelText('memories.field_trigger_topic'));
    await user.click(screen.getByRole('button', { name: SAVE }));

    await waitFor(() =>
      expect(updateMemory).toHaveBeenCalledWith(
        'm1',
        expect.objectContaining({ usage_nuance: '', trigger_topic: '' })
      )
    );
  });

  it('keeps working before the limits are known: the API still decides', async () => {
    useMemories.mockReturnValue(hook({ limits: undefined }));
    const { user } = render();
    const field = await openEdit(user);

    expect(field).not.toHaveAccessibleDescription();
    expect(screen.getByRole('button', { name: SAVE })).toBeEnabled();
  });

  describe('the create dialog', () => {
    const CREATE = 'memories.create_button';

    async function openCreate(user: ReturnType<typeof render>['user']) {
      await user.click(await screen.findByRole('button', { name: 'memories.create' }));
      return screen.findByLabelText(`${CONTENT} *`);
    }

    it('does not scold a form nobody has filled yet', async () => {
      const { user } = render();
      await openCreate(user);

      expect(screen.queryByRole('alert')).not.toBeInTheDocument();
      expect(screen.getByRole('button', { name: CREATE })).toBeDisabled();
    });

    it('states the floor as soon as a too-short text is typed', async () => {
      const { user } = render();
      const field = await openCreate(user);

      await user.type(field, 'ab');
      expect(await screen.findByRole('alert')).toHaveTextContent('memories.text_too_short');
      expect(screen.getByRole('button', { name: CREATE })).toBeDisabled();

      await user.type(field, 'c');
      expect(screen.queryByRole('alert')).not.toBeInTheDocument();
      expect(screen.getByRole('button', { name: CREATE })).toBeEnabled();
    });

    it('names a text the API refused, with the limits still unknown', async () => {
      const createMemory = vi
        .fn()
        .mockRejectedValue(Object.assign(new Error('refused'), { status: 422 }));
      useMemories.mockReturnValue(hook({ limits: undefined, createMemory }));
      const { user } = render();
      const field = await openCreate(user);

      await user.type(field, 'abc');
      await user.click(screen.getByRole('button', { name: CREATE }));

      await waitFor(() => expect(toast.error).toHaveBeenCalledWith('memories.text_refused'));
    });

    it('holds a new memory to the same ceiling', async () => {
      const { user } = render();
      const field = await openCreate(user);

      fireEvent.change(field, { target: { value: 'x'.repeat(LIMITS.content_max_chars + 1) } });

      expect(await screen.findByRole('alert')).toHaveTextContent('memories.text_too_long');
      expect(screen.getByRole('button', { name: CREATE })).toBeDisabled();
    });
  });
});

describe('procedural category (ADR-236) — the learned-rules admin surface', () => {
  it('every category of the type is offered by the edit selector', async () => {
    const { MEMORY_CATEGORIES } = await import('@/hooks/useMemories');

    // The single source the selectors must render from — `procedural`
    // missing here is how learned rules became invisible to their owner.
    expect(MEMORY_CATEGORIES).toContain('procedural');
    // Icons stay complete by type, but assert the runtime map too.
    const { CATEGORY_ICONS } = await import('../MemoryFormFields');
    for (const category of MEMORY_CATEGORIES) {
      expect(CATEGORY_ICONS[category], `icon for ${category}`).toBeTruthy();
    }
  });
});

describe('category labels exist in the REAL locales', () => {
  // The i18n mock echoes keys, so a label landing under the wrong JSON
  // parent is invisible to every component test — the user saw
  // `memories.categories.procedural` raw on screen (2026-08-20). This
  // loads the actual locale files: every category of the type must have
  // its translation at the exact path getCategoryLabel reads.
  it.each(['en', 'fr', 'de', 'es', 'it', 'zh'])('%s covers every category', async lng => {
    const { MEMORY_CATEGORIES } = await import('@/hooks/useMemories');
    const translation = (await import(`../../../../locales/${lng}/translation.json`)).default;

    for (const category of MEMORY_CATEGORIES) {
      expect(
        translation.memories?.categories?.[category],
        `${lng}: memories.categories.${category}`
      ).toBeTruthy();
    }
  });

  // The stub echoes keys, so only the real files can say a refusal carries its figures:
  // without its placeholder, the reason reads as a bare sentence with no number in it.
  it.each(['en', 'fr', 'de', 'es', 'it', 'zh'])('%s words every refusal', async lng => {
    const translation = (await import(`../../../../locales/${lng}/translation.json`)).default;
    const { memories } = translation;

    expect(memories.characters, `${lng}: characters`).toContain('{{count}}');
    expect(memories.characters, `${lng}: characters`).toContain('{{max}}');
    expect(memories.text_too_long, `${lng}: too long`).toContain('{{max}}');
    // An alert is announced again whenever its text changes: no moving figure here.
    expect(memories.text_too_long, `${lng}: too long`).not.toContain('{{count}}');
    expect(memories.text_too_short, `${lng}: too short`).toContain('{{min}}');
    expect(memories.text_refused, `${lng}: refused`).toBeTruthy();
  });

  // A part says, folded, how long it keeps what it holds: the figure is the API's, and
  // only the real files can say each plural form carries it.
  it.each(['en', 'fr', 'de', 'es', 'it', 'zh'])(
    '%s says a part’s days with its figure',
    async lng => {
      const translation = (await import(`../../../../locales/${lng}/translation.json`)).default;
      const { memories } = translation;

      for (const form of ['one', 'other']) {
        expect(memories.parts[`passing_description_${form}`], `${lng}: passing ${form}`).toContain(
          '{{formatted}}'
        );
        expect(memories.exchanges[`summary_${form}`], `${lng}: exchanges ${form}`).toContain(
          '{{formatted}}'
        );
      }
      // The count unread, the line promises no number.
      expect(memories.parts.passing_description_unknown).not.toContain('{{');
      expect(memories.exchanges.summary_off).not.toContain('{{');
    }
  );
});
