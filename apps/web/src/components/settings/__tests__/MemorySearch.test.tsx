/**
 * MemorySearch — the search over every memory at the head of the memory screen (owner
 * request 2026-12-12). Fewer characters than the API reads leave the parts as they were;
 * words replace them with what they find, part by part from the strongest memory to the
 * weakest then LIA's journal, each with its exact count, its rows the screen's own (a
 * memory keeps its acts), the words marked, a further page on demand. The pages' contract
 * lives in `useMemorySearch.test.tsx`; here is what the screen shows and what it asks.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import type { Memory } from '@/hooks/useMemories';
import type { useMemorySearch as useMemorySearchFn } from '@/hooks/useMemorySearch';
import type { ExchangeItem } from '@/lib/memories/exchange-history';
import type { MemorySearch as Found, SearchedJournalEntry } from '@/lib/memories/memory-search';

const { useMemorySearch } = vi.hoisted(() => ({ useMemorySearch: vi.fn() }));
vi.mock('@/hooks/useMemorySearch', () => ({ useMemorySearch }));

import { MemorySearch } from '../MemorySearch';
import type { MemoryRowActs } from '../MemoryParts';

type SearchHook = ReturnType<typeof useMemorySearchFn>;

function memory(over: Partial<Memory> = {}): Memory {
  return {
    id: 'm1',
    content: 'Mon vélo est un gravel bleu',
    category: 'personal',
    emotional_weight: 0,
    trigger_topic: '',
    usage_nuance: '',
    importance: 0.7,
    pinned: true,
    created_at: '2026-12-01T09:00:00Z',
    ...over,
  };
}

function exchange(over: Partial<ExchangeItem> = {}): ExchangeItem {
  return {
    id: 'e1',
    author: 'person',
    written_at: '2026-12-01T09:30:00Z',
    words: 'Je répare mon vélo ce soir',
    cut_before: false,
    cut_after: false,
    automated: false,
    ...over,
  };
}

function entry(over: Partial<SearchedJournalEntry> = {}): SearchedJournalEntry {
  return {
    id: 'j1',
    title: 'Le vélo compte',
    content: 'Ses sorties à vélo le détendent.',
    theme: 'user_observations',
    mood: 'reflective',
    level: 'L1',
    status: 'active',
    created_at: '2026-12-02T08:00:00Z',
    ...over,
  };
}

function found(over: Partial<Found> = {}): Found {
  const none = { items: [], total: 0 };
  return {
    query: 'velo',
    directives: none,
    lasting: { items: [memory()], total: 1 },
    passing: none,
    exchanges: { items: [exchange()], total: 1 },
    journal: {
      items: [entry(), entry({ id: 'j2', title: 'Sorties', status: 'archived' })],
      total: 2,
    },
    ...over,
  };
}

function searchHook(over: Partial<SearchHook> = {}): SearchHook {
  return {
    found: found(),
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

function acts(): MemoryRowActs {
  return {
    pinBusyId: null,
    editBusy: false,
    deleteBusy: false,
    onTogglePin: vi.fn(),
    onEdit: vi.fn(),
    onDelete: vi.fn(),
  };
}

function render(
  props: { bounds?: { min: number; max: number } | undefined; acts?: MemoryRowActs } = {}
) {
  return renderWithProviders(
    <MemorySearch
      lng="fr"
      bounds={'bounds' in props ? props.bounds : { min: 2, max: 200 }}
      revision="r1"
      nowMs={Date.parse('2026-12-12T09:00:00Z')}
      acts={props.acts ?? acts()}
    >
      <p>les parties</p>
    </MemorySearch>
  );
}

const searchbox = () => screen.getByRole('searchbox', { name: 'memories.search.label' });

beforeEach(() => {
  vi.clearAllMocks();
  useMemorySearch.mockReturnValue(searchHook({ found: undefined }));
});

describe('MemorySearch — nothing searched', () => {
  it('leaves the parts where they are, and asks no words', () => {
    render();
    expect(screen.getByText('les parties')).toBeInTheDocument();
    expect(useMemorySearch).toHaveBeenLastCalledWith('', 'r1');
  });

  it('offers no search to an API that publishes no bounds', () => {
    render({ bounds: undefined });
    expect(screen.queryByRole('searchbox')).not.toBeInTheDocument();
    expect(screen.getByText('les parties')).toBeInTheDocument();
  });

  it('keeps the parts for fewer characters than the API reads', async () => {
    const { user } = render();
    await user.type(searchbox(), 'v');
    await waitFor(() => expect(useMemorySearch).toHaveBeenLastCalledWith('', 'r1'));
    expect(screen.getByText('les parties')).toBeInTheDocument();
  });
});

describe('MemorySearch — what it finds', () => {
  it('replaces the parts with every part found, each with its exact count, in order', async () => {
    useMemorySearch.mockReturnValue(searchHook());
    const { user } = render();
    await user.type(searchbox(), 'velo');

    await waitFor(() => expect(useMemorySearch).toHaveBeenLastCalledWith('velo', 'r1'));
    expect(screen.queryByText('les parties')).not.toBeInTheDocument();
    const region = screen.getByRole('region', { name: 'memories.search.region' });
    const headings = within(region)
      .getAllByRole('heading')
      .map(node => node.textContent);
    expect(headings).toEqual([
      expect.stringContaining('memories.parts.lasting_title'),
      expect.stringContaining('memories.exchanges.list.title'),
      expect.stringContaining('journals.title'),
    ]);
    // The total of every part, said once for the whole search.
    expect(within(region).getByRole('status')).toHaveTextContent('memories.search.results');
  });

  it('marks the words where they stand, whatever their case and accents', async () => {
    useMemorySearch.mockReturnValue(searchHook());
    const { user } = render();
    await user.type(searchbox(), 'velo');

    await waitFor(() => expect(screen.getAllByText('vélo', { selector: 'mark' }).length).toBe(5));
  });

  it('marks every word of the search, wherever each stands', async () => {
    // The server finds a row holding EVERY word, in any order (ADR-417): the page
    // marks the words, never the search as the one string it was typed as.
    useMemorySearch.mockReturnValue(
      searchHook({
        found: found({
          query: 'gravel velo',
          exchanges: { items: [exchange({ words: 'Un gravel ? Oui, mon vélo.' })], total: 1 },
          journal: {
            items: [entry({ title: 'Le vélo compte', content: 'Son gravel bleu.' })],
            total: 1,
          },
        }),
      })
    );
    const { user } = render();
    await user.type(searchbox(), 'gravel velo');
    await waitFor(() => expect(useMemorySearch).toHaveBeenLastCalledWith('gravel velo', 'r1'));

    const region = screen.getByRole('region', { name: 'memories.search.region' });
    const marksOf = (words: string): Array<string | null> => {
      const [shown] = within(region).getAllByText((_text, node) => node?.textContent === words);
      return Array.from(shown.querySelectorAll('mark'), mark => mark.textContent);
    };
    // A memory, an exchange, a journal entry's title and its content: each word found
    // is marked on its own characters, in the order of the text.
    await waitFor(() => expect(marksOf('Mon vélo est un gravel bleu')).toEqual(['vélo', 'gravel']));
    expect(marksOf('Un gravel ? Oui, mon vélo.')).toEqual(['gravel', 'vélo']);
    expect(marksOf('Le vélo compte')).toEqual(['vélo']);
    expect(marksOf('Son gravel bleu.')).toEqual(['gravel']);
  });

  it('keeps a memory’s acts on its row', async () => {
    const memoryActs = acts();
    useMemorySearch.mockReturnValue(searchHook());
    const { user } = render({ acts: memoryActs });
    await user.type(searchbox(), 'velo');

    await user.click(await screen.findByRole('button', { name: 'memories.delete' }));
    expect(memoryActs.onDelete).toHaveBeenCalledWith(expect.objectContaining({ id: 'm1' }));
  });

  it('says an archived journal entry, and leads to the journal', async () => {
    useMemorySearch.mockReturnValue(searchHook());
    const { user } = render();
    await user.type(searchbox(), 'velo');

    expect(await screen.findByText('memories.search.archived')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'memories.search.open_journal' })).toHaveAttribute(
      'href',
      '/fr/dashboard/settings?section=journals'
    );
  });

  it('says plainly that nothing holds the words', async () => {
    const none = { items: [], total: 0 };
    useMemorySearch.mockReturnValue(
      searchHook({
        found: found({ lasting: none, exchanges: none, journal: none }),
      })
    );
    const { user } = render();
    await user.type(searchbox(), 'zzz');

    expect(await screen.findByRole('status')).toHaveTextContent('memories.search.none');
    expect(screen.queryByRole('heading')).not.toBeInTheDocument();
  });

  it('reads a part further on demand, and says a further page that failed', async () => {
    const loadMore = vi.fn().mockResolvedValue(undefined);
    useMemorySearch.mockReturnValue(
      searchHook({
        hasMore: part => part === 'exchanges',
        moreFailed: part => part === 'exchanges',
        loadMore,
      })
    );
    const { user } = render();
    await user.type(searchbox(), 'velo');

    await user.click(await screen.findByRole('button', { name: 'memories.search.more' }));
    expect(loadMore).toHaveBeenCalledWith('exchanges');
    expect(screen.getByRole('alert')).toHaveTextContent('memories.search.more_error');
  });
});

describe('MemorySearch — reading', () => {
  it('announces the first answer on its way in place of the parts', async () => {
    useMemorySearch.mockReturnValue(searchHook({ found: undefined, loading: true }));
    const { user } = render();
    await user.type(searchbox(), 'velo');

    expect(await screen.findByRole('status', { name: 'common.loading' })).toBeInTheDocument();
  });

  it('says a search that could not be read, and reads it again on request', async () => {
    const retry = vi.fn();
    useMemorySearch.mockReturnValue(searchHook({ found: undefined, failed: true, retry }));
    const { user } = render();
    await user.type(searchbox(), 'velo');

    expect(await screen.findByRole('alert')).toHaveTextContent('memories.search.load_error');
    await user.click(screen.getByRole('button', { name: 'common.retry' }));
    expect(retry).toHaveBeenCalled();
  });

  it('keeps what it found while it reads it again in place, and says it is busy', async () => {
    useMemorySearch.mockReturnValue(searchHook({ refreshing: true }));
    const { user } = render();
    await user.type(searchbox(), 'velo');

    const region = await screen.findByRole('region', { name: 'memories.search.region' });
    expect(region).toHaveAttribute('aria-busy', 'true');
  });
});
