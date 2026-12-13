/**
 * ExchangeHistorySettings — the person's exchange history, the fourth part of the
 * memory screen (ADR-416): folded, how much it holds and for how long; open, the
 * switch, their own count of days, the exact size of what is kept, the erasure that
 * asks first, and the list of what was said. The hooks' own contracts (routes,
 * schemas, pages) live in `useExchangeHistory.test.tsx` and `useExchangeList.test.tsx`,
 * the list's rows in `ExchangeList.test.tsx`; here is what the person sees and what
 * each act asks.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';

import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';

const { useExchangeHistory } = vi.hoisted(() => ({ useExchangeHistory: vi.fn() }));
vi.mock('@/hooks/useExchangeHistory', () => ({ useExchangeHistory }));
const { useExchangeList } = vi.hoisted(() => ({ useExchangeList: vi.fn() }));
vi.mock('@/hooks/useExchangeList', () => ({ useExchangeList }));
const { toast } = vi.hoisted(() => ({
  toast: { success: vi.fn(), error: vi.fn(), info: vi.fn() },
}));
vi.mock('sonner', () => ({ toast }));

import { ExchangeHistorySettings } from '../ExchangeHistorySettings';
import type { useExchangeHistory as useExchangeHistoryFn } from '@/hooks/useExchangeHistory';
import type { useExchangeList as useExchangeListFn } from '@/hooks/useExchangeList';
import type { ExchangeHistory } from '@/lib/memories/exchange-history';

type HistoryHook = ReturnType<typeof useExchangeHistoryFn>;
type ListHook = ReturnType<typeof useExchangeListFn>;

/** What `GET /exchange-history/settings` answers: on, the default count, 134 kept. */
const HISTORY: ExchangeHistory = {
  enabled: true,
  retention_days: 90,
  retention_days_min: 1,
  retention_days_max: 36500,
  search_min_chars: 2,
  search_max_chars: 200,
  total: 134,
};

function hook(over: Partial<HistoryHook> = {}): HistoryHook {
  return {
    history: HISTORY,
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

/** The list's hook once read: nothing listed, nothing on its way. */
function listHook(over: Partial<ListHook> = {}): ListHook {
  return {
    items: [],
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
  return renderWithProviders(<ExchangeHistorySettings lng="en" />);
}

/** The part, opened: what it holds is mounted only then. */
async function opened() {
  const view = render();
  await view.user.click(screen.getByText('memories.exchanges.title'));
  await screen.findByRole('switch', { name: 'memories.exchanges.keep_label' });
  return view;
}

const keep = () => screen.getByRole('switch', { name: 'memories.exchanges.keep_label' });
const field = () => screen.getByLabelText('memories.exchanges.days_label');
const save = () => screen.getByRole('button', { name: 'common.save' });
const empty = () => screen.getByRole('button', { name: 'memories.exchanges.erase' });

beforeEach(() => {
  vi.clearAllMocks();
  useExchangeHistory.mockReturnValue(hook());
  useExchangeList.mockReturnValue(listHook());
});

describe('ExchangeHistorySettings — reading', () => {
  it('shows nothing while the first read is on its way', () => {
    useExchangeHistory.mockReturnValue(hook({ history: undefined }));
    const { container } = render();

    expect(container).toBeEmptyDOMElement();
  });

  it('says a read that failed, and reads again on request', async () => {
    const retry = vi.fn();
    useExchangeHistory.mockReturnValue(hook({ history: undefined, failed: true, retry }));
    const { user } = render();

    expect(screen.getByRole('alert')).toHaveTextContent('memories.exchanges.load_error');
    await user.click(screen.getByRole('button', { name: 'common.retry' }));

    expect(retry).toHaveBeenCalledTimes(1);
  });

  it('says, folded, how much it holds and for how long — and reads no list yet', () => {
    const { container } = render();

    const summary = container.querySelector('summary');
    expect(summary).toHaveTextContent('memories.exchanges.title');
    expect(summary).toHaveTextContent('memories.exchanges.summary');
    // The exact size the API stated, written in the app's language.
    expect(summary).toHaveTextContent('134');
    // Folded, the part mounts nothing: its list costs no request until it is opened.
    expect(screen.queryByRole('switch')).not.toBeInTheDocument();
    expect(useExchangeList).not.toHaveBeenCalled();
  });

  it('says, folded, that a history switched off takes nothing new', () => {
    useExchangeHistory.mockReturnValue(hook({ history: { ...HISTORY, enabled: false } }));
    const { container } = render();

    expect(container.querySelector('summary')).toHaveTextContent('memories.exchanges.summary_off');
  });

  it('states the switch, the count and that exchanges are kept', async () => {
    await opened();

    expect(keep()).toBeChecked();
    expect(field()).toHaveValue(90);
    expect(screen.getByText('memories.exchanges.total')).toBeInTheDocument();
    expect(screen.queryByText('memories.exchanges.off_note')).not.toBeInTheDocument();
  });

  it('says an empty history for what it is, once, and asks for no list of it', async () => {
    useExchangeHistory.mockReturnValue(hook({ history: { ...HISTORY, total: 0 } }));
    await opened();

    expect(screen.getAllByText('memories.exchanges.empty')).toHaveLength(1);
    expect(screen.queryByText('memories.exchanges.total')).not.toBeInTheDocument();
    // Nothing to list, nothing to search: neither is drawn, and no page is read.
    expect(screen.queryByRole('searchbox')).not.toBeInTheDocument();
    expect(useExchangeList).not.toHaveBeenCalled();
  });
});

describe('ExchangeHistorySettings — what the history holds', () => {
  it('lists everything, read again in place whenever the size of the history changes', async () => {
    const { rerender } = await opened();

    expect(useExchangeList).toHaveBeenLastCalledWith('', 134);

    // An exchange aged out meanwhile: the same list is read again under the new size.
    useExchangeHistory.mockReturnValue(hook({ history: { ...HISTORY, total: 133 } }));
    rerender(<ExchangeHistorySettings lng="en" />);

    expect(useExchangeList).toHaveBeenLastCalledWith('', 133);
  });

  it('takes the list away once the history is emptied', async () => {
    const { rerender } = await opened();
    expect(screen.getByRole('searchbox')).toBeInTheDocument();

    useExchangeHistory.mockReturnValue(hook({ history: { ...HISTORY, total: 0 } }));
    rerender(<ExchangeHistorySettings lng="en" />);

    expect(screen.queryByRole('searchbox')).not.toBeInTheDocument();
    expect(screen.getAllByText('memories.exchanges.empty')).toHaveLength(1);
  });

  it('searches from the length the API accepts, and lists everything below it', async () => {
    const { user } = await opened();
    const search = screen.getByRole('searchbox', {
      name: 'memories.exchanges.list.search_label',
    });
    expect(search).toHaveAttribute('maxlength', '200');

    const renders = useExchangeList.mock.calls.length;
    await user.type(search, 'l');
    // The typed character reaches the list once its delay has run: one character is
    // fewer than the API searches by, so it is still the whole list.
    await waitFor(() => expect(useExchangeList.mock.calls.length).toBeGreaterThan(renders));
    expect(useExchangeList).toHaveBeenLastCalledWith('', 134);

    await user.type(search, 'antern ');
    await waitFor(() => expect(useExchangeList).toHaveBeenLastCalledWith('lantern', 134));
  });
});

describe('ExchangeHistorySettings — the switch', () => {
  it('switches the history off and says so', async () => {
    const setEnabled = vi.fn().mockResolvedValue(undefined);
    useExchangeHistory.mockReturnValue(hook({ setEnabled }));
    const { user } = await opened();

    await user.click(keep());

    await waitFor(() => expect(setEnabled).toHaveBeenCalledWith(false));
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith('memories.exchanges.disabled_success')
    );
  });

  it('says what a history that is off still does, and switches it back on', async () => {
    const setEnabled = vi.fn().mockResolvedValue(undefined);
    useExchangeHistory.mockReturnValue(
      hook({ history: { ...HISTORY, enabled: false }, setEnabled })
    );
    const { user } = await opened();

    expect(keep()).not.toBeChecked();
    expect(screen.getByText('memories.exchanges.off_note')).toBeInTheDocument();
    await user.click(keep());

    await waitFor(() => expect(setEnabled).toHaveBeenCalledWith(true));
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith('memories.exchanges.enabled_success')
    );
  });

  it('reports a switch the API refused', async () => {
    const setEnabled = vi.fn().mockRejectedValue(new Error('boom'));
    useExchangeHistory.mockReturnValue(hook({ setEnabled }));
    const { user } = await opened();

    await user.click(keep());

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('memories.exchanges.switch_error')
    );
    expect(toast.success).not.toHaveBeenCalled();
  });

  it('stays reachable and refuses a second toggle while its change is written', async () => {
    const setEnabled = vi.fn().mockResolvedValue(undefined);
    useExchangeHistory.mockReturnValue(hook({ switching: true, setEnabled }));
    const { user } = await opened();

    expect(keep()).toHaveAttribute('aria-busy', 'true');
    expect(keep()).not.toBeDisabled();
    await user.click(keep());

    expect(setEnabled).not.toHaveBeenCalled();
  });
});

describe('ExchangeHistorySettings — the count of days', () => {
  it('saves a shorter count, having said what it erases that night', async () => {
    const setRetentionDays = vi.fn().mockResolvedValue(undefined);
    useExchangeHistory.mockReturnValue(hook({ setRetentionDays }));
    const { user } = await opened();

    await user.clear(field());
    await user.type(field(), '30');
    expect(screen.getByText('memories.exchanges.shorter_note')).toBeInTheDocument();
    await user.click(save());

    await waitFor(() => expect(setRetentionDays).toHaveBeenCalledWith(30));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('memories.exchanges.saved'));
  });

  it('announces nothing for a longer count', async () => {
    const { user } = await opened();

    await user.clear(field());
    await user.type(field(), '365');

    expect(screen.queryByText('memories.exchanges.shorter_note')).not.toBeInTheDocument();
  });

  it.each(['0', '36501', '12.5', ''])(
    'withholds the save of « %s » and says the bounds',
    async typed => {
      const setRetentionDays = vi.fn().mockResolvedValue(undefined);
      useExchangeHistory.mockReturnValue(hook({ setRetentionDays }));
      const { user } = await opened();

      await user.clear(field());
      if (typed) await user.type(field(), typed);
      await user.click(save());

      expect(setRetentionDays).not.toHaveBeenCalled();
      expect(screen.getByRole('alert')).toHaveTextContent('memories.exchanges.days_invalid');
      expect(field()).toHaveAttribute('aria-invalid', 'true');
    }
  );

  it('refuses a save that changes nothing', async () => {
    const setRetentionDays = vi.fn().mockResolvedValue(undefined);
    useExchangeHistory.mockReturnValue(hook({ setRetentionDays }));
    const { user } = await opened();

    expect(save()).toHaveAttribute('aria-disabled', 'true');
    await user.click(save());

    expect(setRetentionDays).not.toHaveBeenCalled();
  });

  it('reports a count the API refused, and keeps what was typed', async () => {
    const setRetentionDays = vi.fn().mockRejectedValue(new Error('boom'));
    useExchangeHistory.mockReturnValue(hook({ setRetentionDays }));
    const { user } = await opened();

    await user.clear(field());
    await user.type(field(), '365');
    await user.click(save());

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('memories.exchanges.save_error'));
    expect(field()).toHaveValue(365);
  });
});

describe('ExchangeHistorySettings — emptying the history', () => {
  it('asks first, then erases and says so', async () => {
    const erase = vi.fn().mockResolvedValue(undefined);
    useExchangeHistory.mockReturnValue(hook({ erase }));
    const { user } = await opened();

    await user.click(empty());
    const dialog = await screen.findByRole('alertdialog');
    expect(dialog).toHaveTextContent('memories.exchanges.erase_confirm_title');
    expect(dialog).toHaveTextContent('memories.exchanges.erase_confirm_description');
    expect(erase).not.toHaveBeenCalled();
    await user.click(
      within(dialog).getByRole('button', { name: 'memories.exchanges.erase_confirm_action' })
    );

    await waitFor(() => expect(erase).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('memories.exchanges.erased'));
  });

  it('erases nothing when the person cancels', async () => {
    const erase = vi.fn().mockResolvedValue(undefined);
    useExchangeHistory.mockReturnValue(hook({ erase }));
    const { user } = await opened();

    await user.click(empty());
    const dialog = await screen.findByRole('alertdialog');
    await user.click(within(dialog).getByRole('button', { name: 'common.cancel' }));

    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
    expect(erase).not.toHaveBeenCalled();
  });

  it('refuses to empty a history that holds nothing, without leaving the keyboard', async () => {
    const erase = vi.fn().mockResolvedValue(undefined);
    useExchangeHistory.mockReturnValue(hook({ history: { ...HISTORY, total: 0 }, erase }));
    const { user } = await opened();

    expect(empty()).toHaveAttribute('aria-disabled', 'true');
    expect(empty()).not.toBeDisabled();
    await user.click(empty());

    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(erase).not.toHaveBeenCalled();
  });

  it('reports an erasure the API refused', async () => {
    const erase = vi.fn().mockRejectedValue(new Error('boom'));
    useExchangeHistory.mockReturnValue(hook({ erase }));
    const { user } = await opened();

    await user.click(empty());
    const dialog = await screen.findByRole('alertdialog');
    await user.click(
      within(dialog).getByRole('button', { name: 'memories.exchanges.erase_confirm_action' })
    );

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('memories.exchanges.erase_error'));
    expect(toast.success).not.toHaveBeenCalled();
  });
});
