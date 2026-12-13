/**
 * ExchangeList — what the person's exchange history holds, on the memory screen
 * (ADR-416): who said it, when, and the words; the words searched marked; a long text
 * read whole on demand; older pages on demand. The pages' own contract lives in
 * `useExchangeList.test.tsx`; here is what a row shows and what each control asks.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';

const { useExchangeList } = vi.hoisted(() => ({ useExchangeList: vi.fn() }));
vi.mock('@/hooks/useExchangeList', () => ({ useExchangeList }));
const { toast } = vi.hoisted(() => ({
  toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() },
}));
vi.mock('sonner', () => ({ toast }));

import { ExchangeList } from '../ExchangeList';
import type { useExchangeList as useExchangeListFn } from '@/hooks/useExchangeList';
import type { ExchangeItem } from '@/lib/memories/exchange-history';

type ListHook = ReturnType<typeof useExchangeListFn>;

function exchange(over: Partial<ExchangeItem> = {}): ExchangeItem {
  return {
    id: 'e1',
    author: 'person',
    written_at: '2026-12-01T09:30:00Z',
    words: 'Which lantern suits the terrace?',
    cut_before: false,
    cut_after: false,
    automated: false,
    ...over,
  };
}

function listHook(over: Partial<ListHook> = {}): ListHook {
  return {
    items: [exchange()],
    loading: false,
    refreshing: false,
    failed: false,
    retry: vi.fn(),
    hasMore: false,
    loadingMore: false,
    moreFailed: false,
    loadMore: vi.fn().mockResolvedValue(undefined),
    readWhole: vi.fn(),
    ...over,
  };
}

function render() {
  return renderWithProviders(
    <ExchangeList lng="en" revision={3} searchBounds={{ min: 2, max: 200 }} />
  );
}

const rows = () => screen.getAllByRole('listitem');
const searchbox = () =>
  screen.getByRole('searchbox', { name: 'memories.exchanges.list.search_label' });

beforeEach(() => {
  vi.clearAllMocks();
  useExchangeList.mockReturnValue(listHook());
});

describe('ExchangeList — a row', () => {
  it('says who said it and when, then the words, and nothing else', () => {
    useExchangeList.mockReturnValue(
      listHook({
        items: [
          exchange(),
          exchange({ id: 'e2', author: 'lia', words: 'The copper one, **for its light**.' }),
        ],
      })
    );
    render();

    const [asked, answered] = rows();
    expect(within(asked).getByText('chat.search.said_by_person')).toBeInTheDocument();
    expect(within(answered).getByText('chat.search.said_by_lia')).toBeInTheDocument();
    // The instant is the API's, exposed to a machine as it came.
    expect(asked.querySelector('time')).toHaveAttribute('datetime', '2026-12-01T09:30:00Z');
    expect(within(asked).getByText('Which lantern suits the terrace?')).toBeInTheDocument();
    // An answer is kept as Markdown: its marks are not words.
    expect(within(answered).getByText('The copper one, for its light.')).toBeInTheDocument();
    // What was said is not a fact LIA holds: no act stands on a row that is whole.
    expect(within(asked).queryByRole('button')).not.toBeInTheDocument();
  });

  it('names a routine’s instruction for what it is, and only that one', () => {
    useExchangeList.mockReturnValue(
      listHook({ items: [exchange({ automated: true }), exchange({ id: 'e2' })] })
    );
    render();

    const [replayed, typed] = rows();
    expect(within(replayed).getByText('memories.exchanges.list.routine')).toBeInTheDocument();
    expect(within(typed).queryByText('memories.exchanges.list.routine')).not.toBeInTheDocument();
  });
});

describe('ExchangeList — a long text', () => {
  const cut = exchange({ words: 'the middle of a long answer', cut_before: true, cut_after: true });

  it('says the cut on each side, and reads the whole on demand, then folds it back', async () => {
    const readWhole = vi
      .fn()
      .mockResolvedValue(
        exchange({ words: 'A first line\n\nthe middle of a long answer\nits end' })
      );
    useExchangeList.mockReturnValue(listHook({ items: [cut], readWhole }));
    const { user } = render();

    const [row] = rows();
    expect(row).toHaveTextContent('… the middle of a long answer …');
    const more = within(row).getByRole('button', { name: 'memories.exchanges.list.read_whole' });
    expect(more).toHaveAttribute('aria-expanded', 'false');
    await user.click(more);

    await waitFor(() => expect(row).toHaveTextContent('A first line'));
    expect(readWhole).toHaveBeenCalledWith('e1');
    expect(row).toHaveTextContent('its end');
    expect(row).not.toHaveTextContent('…');
    // The same control, which kept the keyboard, now folds the text back.
    const less = within(row).getByRole('button', { name: 'memories.exchanges.list.read_less' });
    expect(less).toHaveAttribute('aria-expanded', 'true');
    expect(less).toHaveFocus();
    await user.click(less);

    expect(row).toHaveTextContent('… the middle of a long answer …');
    // Folded and opened again: what was read is not asked twice.
    expect(readWhole).toHaveBeenCalledTimes(1);
  });

  it('says a whole text that could not be read, and keeps the piece', async () => {
    const readWhole = vi.fn().mockRejectedValue(new Error('gone'));
    useExchangeList.mockReturnValue(listHook({ items: [cut], readWhole }));
    const { user } = render();

    await user.click(screen.getByRole('button', { name: 'memories.exchanges.list.read_whole' }));

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('memories.exchanges.list.read_error')
    );
    expect(rows()[0]).toHaveTextContent('… the middle of a long answer …');
    expect(
      screen.getByRole('button', { name: 'memories.exchanges.list.read_whole' })
    ).toHaveAttribute('aria-expanded', 'false');
  });
});

describe('ExchangeList — the search', () => {
  it('marks the words searched where they stand, whatever their case and accents', async () => {
    useExchangeList.mockReturnValue(
      listHook({ items: [exchange({ words: 'La Référence du devis est notée.' })] })
    );
    const { user } = render();

    await user.type(searchbox(), 'reference');

    await waitFor(() => expect(useExchangeList).toHaveBeenLastCalledWith('reference', 3));
    const mark = rows()[0].querySelector('mark');
    expect(mark).toHaveTextContent('Référence');
  });

  it('tells an empty history from a search that found nothing', async () => {
    useExchangeList.mockReturnValue(listHook({ items: [] }));
    const { user } = render();

    expect(screen.getByText('memories.exchanges.empty')).toBeInTheDocument();
    await user.type(searchbox(), 'lantern');

    expect(await screen.findByText('memories.exchanges.list.no_match')).toBeInTheDocument();
    expect(screen.queryByText('memories.exchanges.empty')).not.toBeInTheDocument();
  });
});

describe('ExchangeList — reading', () => {
  it('announces a first page on its way in place of the rows', () => {
    useExchangeList.mockReturnValue(listHook({ items: [], loading: true }));
    render();

    expect(screen.getByRole('status', { name: 'common.loading' })).toBeInTheDocument();
    expect(screen.queryByRole('listitem')).not.toBeInTheDocument();
  });

  it('keeps the rows while the list is read again in place, and says it is busy', () => {
    useExchangeList.mockReturnValue(listHook({ refreshing: true }));
    const { container } = render();

    expect(rows()).toHaveLength(1);
    expect(container.querySelector('[aria-busy="true"]')).not.toBeNull();
  });

  it('says a list that could not be read, withdraws the rows, and reads again on request', async () => {
    const retry = vi.fn();
    useExchangeList.mockReturnValue(listHook({ items: [], failed: true, retry }));
    const { user } = render();

    expect(screen.getByRole('alert')).toHaveTextContent('memories.exchanges.list.load_error');
    expect(screen.queryByRole('listitem')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'common.retry' }));

    expect(retry).toHaveBeenCalledTimes(1);
  });

  it('offers the older exchanges only while some follow, and asks for them', async () => {
    const loadMore = vi.fn().mockResolvedValue(undefined);
    useExchangeList.mockReturnValue(listHook({ hasMore: true, loadMore }));
    const { user, rerender } = render();

    await user.click(screen.getByRole('button', { name: 'memories.exchanges.list.older' }));
    expect(loadMore).toHaveBeenCalledTimes(1);

    useExchangeList.mockReturnValue(listHook({ hasMore: false }));
    rerender(<ExchangeList lng="en" revision={3} searchBounds={{ min: 2, max: 200 }} />);

    expect(
      screen.queryByRole('button', { name: 'memories.exchanges.list.older' })
    ).not.toBeInTheDocument();
  });

  it('holds the older-exchanges control while a page is on its way, and says a page that failed', async () => {
    const loadMore = vi.fn().mockResolvedValue(undefined);
    useExchangeList.mockReturnValue(
      listHook({ hasMore: true, loadingMore: true, moreFailed: true, loadMore })
    );
    const { user } = render();

    const older = screen.getByRole('button', { name: 'memories.exchanges.list.older' });
    expect(older).toHaveAttribute('aria-busy', 'true');
    expect(older).not.toBeDisabled();
    await user.click(older);

    expect(loadMore).not.toHaveBeenCalled();
    expect(screen.getByRole('alert')).toHaveTextContent('memories.exchanges.list.more_error');
  });
});
