/**
 * The order between tickets in a ticket's detail (lot 29a).
 *
 * Each test is a way the panel could mislead or leak: a ticket of another board
 * named to somebody who cannot see it, an order written by a holder, a list
 * REPLACED by one that silently drops what it did not show, a search offering
 * the ticket to itself. The harness echoes translation keys.
 */
import { useState } from 'react';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import userEvent from '@testing-library/user-event';

import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { makeTicket } from '@/__tests__/factories';
import {
  OrderPicker,
  TicketOrder,
  type TicketOrderProps,
} from '@/components/workboard/TicketOrder';
import type { BoardPage, LinkedTicket, TicketLinks, TicketRow } from '@/types/workboard';

const query = vi.hoisted(() => ({
  calls: [] as Array<{ endpoint: string; options: { enabled?: boolean; params?: unknown } }>,
  data: undefined as unknown,
  loading: false,
  error: null as Error | null,
}));
vi.mock('@/hooks/useApiQuery', () => ({
  useApiQuery: (endpoint: string, options: { enabled?: boolean; params?: unknown }) => {
    query.calls.push({ endpoint, options });
    return {
      data: options.enabled ? query.data : undefined,
      loading: !!options.enabled && query.loading,
      error: options.enabled ? query.error : null,
    };
  },
}));

const onSetAfter = vi.fn(async (_id: string, _after: readonly string[]) => ({ ok: true }));

function links(over: Partial<TicketLinks> = {}): TicketLinks {
  return {
    after: [],
    after_hidden: 0,
    then: [],
    then_more: 0,
    then_hidden: 0,
    max_after: 10,
    ...over,
  };
}

function found(rows: TicketRow[]): BoardPage {
  return { tickets: rows, total: rows.length, counts_by_status: {}, lanes: [] };
}

const VENUE = { id: 'venue', title: 'Book the venue', status: 'done' };
const GUESTS = { id: 'guests', title: 'Write the guest list', status: 'todo' };

function render(over: Partial<TicketOrderProps> = {}) {
  return renderWithProviders(
    <TicketOrder
      ticketId="dinner"
      links={links()}
      iAmOwner
      meId="me"
      onSetAfter={onSetAfter}
      {...over}
    />
  );
}

/** Type in the search box and wait for the debounce to hand the words over. */
async function search(user: ReturnType<typeof userEvent.setup>, words: string) {
  await user.type(screen.getByRole('searchbox', { name: 'workboard.order.search' }), words);
  await waitFor(() => expect(query.calls.at(-1)?.options.enabled).toBe(true));
}

beforeEach(() => {
  vi.clearAllMocks();
  query.calls.length = 0;
  query.data = undefined;
  query.loading = false;
  query.error = null;
});

describe('what a ticket comes after', () => {
  it('names each ticket with the column it is in', () => {
    render({ links: links({ after: [VENUE, GUESTS] }) });

    const rows = within(screen.getByRole('list', { name: 'workboard.order.after' })).getAllByRole(
      'listitem'
    );
    expect(rows[0]).toHaveTextContent('Book the venue');
    expect(rows[0]).toHaveTextContent('workboard.columns.done');
    expect(rows[1]).toHaveTextContent('Write the guest list');
    expect(rows[1]).toHaveTextContent('workboard.columns.todo');
  });

  it('says what the order does: LIA waits for them', () => {
    render({ links: links({ after: [VENUE] }) });

    expect(screen.getByText('workboard.order.after_hint')).toBeInTheDocument();
  });

  it('tells an owner whose ticket follows none that it follows none', () => {
    render();

    expect(screen.getByText('workboard.order.none')).toBeInTheDocument();
  });
});

describe('the owner changes the order', () => {
  it('takes a ticket out by writing the list WITHOUT it', async () => {
    const user = userEvent.setup();
    render({ links: links({ after: [VENUE, GUESTS] }) });

    const row = within(screen.getByRole('list', { name: 'workboard.order.after' })).getAllByRole(
      'listitem'
    )[0];
    await user.click(within(row).getByRole('button', { name: 'workboard.order.remove' }));

    expect(onSetAfter).toHaveBeenCalledWith('dinner', ['guests']);
  });

  it('searches their board by title, a few letters in', async () => {
    const user = userEvent.setup();
    render();

    expect(query.calls.at(-1)?.options.enabled).toBe(false);
    await search(user, 'gue');

    expect(query.calls.at(-1)).toMatchObject({
      endpoint: '/workboard/tickets',
      options: { enabled: true, params: { q: 'gue' } },
    });
  });

  it('adds the chosen ticket to the list it already had', async () => {
    const user = userEvent.setup();
    query.data = found([makeTicket({ id: 'guests', owner_user_id: 'me', title: 'Guest list' })]);
    render({ links: links({ after: [VENUE] }) });

    await search(user, 'gue');
    const results = within(screen.getByRole('list', { name: 'workboard.order.results' }));
    await user.click(results.getByRole('button', { name: 'workboard.order.add' }));

    expect(onSetAfter).toHaveBeenCalledWith('dinner', ['venue', 'guests']);
  });

  it('never offers the ticket itself, one it already follows, or one of another board', async () => {
    const user = userEvent.setup();
    query.data = found([
      makeTicket({ id: 'dinner', owner_user_id: 'me', title: 'The dinner itself' }),
      makeTicket({ id: 'venue', owner_user_id: 'me', title: 'Already before it' }),
      makeTicket({ id: 'held', owner_user_id: 'peer', title: 'Held for somebody' }),
      makeTicket({ id: 'free', owner_user_id: 'me', title: 'A ticket of mine' }),
    ]);
    render({ links: links({ after: [VENUE] }) });

    await search(user, 'tic');

    const results = within(screen.getByRole('list', { name: 'workboard.order.results' }));
    expect(results.getAllByRole('listitem')).toHaveLength(1);
    expect(results.getByText('A ticket of mine')).toBeInTheDocument();
  });

  it('says so when nothing of theirs matches', async () => {
    const user = userEvent.setup();
    query.data = found([makeTicket({ id: 'held', owner_user_id: 'peer' })]);
    render();

    await search(user, 'zzz');

    expect(screen.getByText('workboard.order.no_match')).toBeInTheDocument();
  });

  it('states the cap instead of a search that could only be refused', () => {
    render({ links: links({ after: [VENUE, GUESTS], max_after: 2 }) });

    expect(screen.queryByRole('searchbox')).toBeNull();
    expect(screen.getByText('workboard.order.full')).toBeInTheDocument();
  });

  it('ignores a second click while the first write has not answered', async () => {
    const user = userEvent.setup();
    let release: (value: { ok: boolean }) => void = () => {};
    onSetAfter.mockImplementationOnce(
      () =>
        new Promise<{ ok: boolean }>(resolve => {
          release = resolve;
        })
    );
    render({ links: links({ after: [VENUE, GUESTS] }) });

    const buttons = screen.getAllByRole('button', { name: 'workboard.order.remove' });
    await user.click(buttons[0]);
    await user.click(buttons[1]);
    release({ ok: true });

    await waitFor(() => expect(onSetAfter).toHaveBeenCalledTimes(1));
  });
});

describe('once a ticket is chosen', () => {
  /** A picker that keeps its own list, like the creation form does. */
  function Picker({ start, maxAfter }: { start: LinkedTicket[]; maxAfter: number }) {
    const [chosen, setChosen] = useState(start);
    return (
      <OrderPicker
        ticketId={null}
        meId="me"
        chosen={chosen}
        maxAfter={maxAfter}
        onChange={setChosen}
      />
    );
  }

  async function addTheGuestList(user: ReturnType<typeof userEvent.setup>) {
    query.data = found([makeTicket({ id: 'guests', owner_user_id: 'me', title: 'Guest list' })]);
    await search(user, 'gue');
    await user.click(
      within(screen.getByRole('list', { name: 'workboard.order.results' })).getByRole('button', {
        name: 'workboard.order.add',
      })
    );
  }

  it('starts a fresh search instead of saying that nothing matches', async () => {
    // The query has served; left in place, the only match being taken, the
    // list would answer « none of your tickets matches » to a success.
    const user = userEvent.setup();
    renderWithProviders(<Picker start={[VENUE]} maxAfter={10} />);

    await addTheGuestList(user);

    expect(screen.getByRole('searchbox', { name: 'workboard.order.search' })).toHaveValue('');
    expect(screen.queryByText('workboard.order.no_match')).not.toBeInTheDocument();
    expect(screen.queryByRole('list', { name: 'workboard.order.results' })).toBeNull();
    expect(
      within(screen.getByRole('list', { name: 'workboard.order.after' })).getByText('Guest list')
    ).toBeInTheDocument();
  });

  it('hands the focus back to the search, never to the page body', async () => {
    // The row that was clicked is gone with the results: a keyboard user must
    // not land back on the page.
    const user = userEvent.setup();
    renderWithProviders(<Picker start={[VENUE]} maxAfter={10} />);

    await addTheGuestList(user);

    expect(screen.getByRole('searchbox', { name: 'workboard.order.search' })).toHaveFocus();
  });

  it('moves the focus to the sentence saying why, once the list is full', async () => {
    const user = userEvent.setup();
    renderWithProviders(<Picker start={[VENUE]} maxAfter={2} />);

    await addTheGuestList(user);

    expect(screen.queryByRole('searchbox')).toBeNull();
    expect(screen.getByText('workboard.order.full')).toHaveFocus();
  });

  it('does not take the focus for a list that is full at first sight', () => {
    renderWithProviders(<Picker start={[VENUE, GUESTS]} maxAfter={2} />);

    expect(screen.getByText('workboard.order.full')).not.toHaveFocus();
    expect(document.body).toHaveFocus();
  });

  it('hands the focus to the search once a ticket is taken out', async () => {
    // The row whose button was used is gone: the keyboard must land on the
    // control that replaces it, never on the page.
    const user = userEvent.setup();
    renderWithProviders(<Picker start={[VENUE, GUESTS]} maxAfter={10} />);

    const row = within(screen.getByRole('list', { name: 'workboard.order.after' })).getAllByRole(
      'listitem'
    )[0];
    await user.click(within(row).getByRole('button', { name: 'workboard.order.remove' }));

    expect(screen.getByRole('searchbox', { name: 'workboard.order.search' })).toHaveFocus();
  });

  it('keeps what was typed when a ticket is taken OUT of the list', async () => {
    // Only an add ends a search: removing a ticket must not wipe the words
    // somebody is typing for the next one.
    const user = userEvent.setup();
    renderWithProviders(<Picker start={[VENUE, GUESTS]} maxAfter={10} />);

    await user.type(screen.getByRole('searchbox', { name: 'workboard.order.search' }), 'flo');
    const row = within(screen.getByRole('list', { name: 'workboard.order.after' })).getAllByRole(
      'listitem'
    )[0];
    await user.click(within(row).getByRole('button', { name: 'workboard.order.remove' }));

    expect(screen.getByRole('searchbox', { name: 'workboard.order.search' })).toHaveValue('flo');
  });
});

describe('the detail writes the order through the server', () => {
  function detail(after: LinkedTicket[]) {
    return (
      <TicketOrder
        ticketId="dinner"
        links={links({ after })}
        iAmOwner
        meId="me"
        onSetAfter={onSetAfter}
      />
    );
  }

  it('hands the focus to the search once the server has taken the ticket out', async () => {
    const user = userEvent.setup();
    const { rerender } = renderWithProviders(detail([VENUE, GUESTS]));

    const row = within(screen.getByRole('list', { name: 'workboard.order.after' })).getAllByRole(
      'listitem'
    )[0];
    await user.click(within(row).getByRole('button', { name: 'workboard.order.remove' }));
    expect(onSetAfter).toHaveBeenCalledWith('dinner', ['guests']);
    rerender(detail([GUESTS]));

    await waitFor(() =>
      expect(screen.getByRole('searchbox', { name: 'workboard.order.search' })).toHaveFocus()
    );
  });

  it('takes the focus once for a removal, never at a later re-read', async () => {
    const user = userEvent.setup();
    const { rerender } = renderWithProviders(detail([VENUE, GUESTS]));

    const row = within(screen.getByRole('list', { name: 'workboard.order.after' })).getAllByRole(
      'listitem'
    )[0];
    await user.click(within(row).getByRole('button', { name: 'workboard.order.remove' }));
    rerender(detail([GUESTS]));
    const search = screen.getByRole('searchbox', { name: 'workboard.order.search' });
    await waitFor(() => expect(search).toHaveFocus());
    search.blur();
    rerender(detail([GUESTS, { id: 'flowers', title: 'Order the flowers', status: 'todo' }]));

    expect(search).not.toHaveFocus();
  });

  it('leaves the focus where it is when the server refused the removal', async () => {
    const user = userEvent.setup();
    onSetAfter.mockResolvedValueOnce({ ok: false });
    const { rerender } = renderWithProviders(detail([VENUE, GUESTS]));

    const remove = within(
      within(screen.getByRole('list', { name: 'workboard.order.after' })).getAllByRole(
        'listitem'
      )[0]
    ).getByRole('button', { name: 'workboard.order.remove' });
    await user.click(remove);
    rerender(detail([VENUE, GUESTS]));

    expect(remove).toHaveFocus();
  });

  it('never takes the focus for an order changed from elsewhere', () => {
    // A re-read after somebody else's write is no gesture of the reader's.
    const { rerender } = renderWithProviders(detail([VENUE, GUESTS]));

    rerender(detail([GUESTS]));

    expect(screen.getByRole('searchbox', { name: 'workboard.order.search' })).not.toHaveFocus();
    expect(document.body).toHaveFocus();
  });
});

describe('a holder who does not own the board', () => {
  it('reads the order and how many tickets they cannot see, and changes nothing', () => {
    render({ iAmOwner: false, links: links({ after: [VENUE], after_hidden: 2 }) });

    expect(screen.getByText('Book the venue')).toBeInTheDocument();
    expect(screen.getByText('workboard.order.hidden')).toBeInTheDocument();
    expect(screen.queryByRole('searchbox')).toBeNull();
    expect(screen.queryByRole('button', { name: 'workboard.order.remove' })).toBeNull();
  });

  it('is shown nothing for a ticket no order touches', () => {
    const { container } = render({ iAmOwner: false });

    expect(container).toBeEmptyDOMElement();
  });
});

describe('what comes after the ticket', () => {
  it('lists the tickets waiting for it, and never as controls', () => {
    render({ links: links({ then: [GUESTS], then_hidden: 1 }) });

    const then = within(screen.getByRole('list', { name: 'workboard.order.then' }));
    expect(then.getByText('Write the guest list')).toBeInTheDocument();
    expect(then.queryByRole('button')).toBeNull();
    expect(screen.getByText('workboard.order.hidden')).toBeInTheDocument();
  });

  it('counts the tickets past the list it was sent, apart from those out of sight', () => {
    // The followers are a bounded list: the rest is said, never dropped.
    render({ links: links({ then: [GUESTS], then_more: 12, then_hidden: 1 }) });

    expect(screen.getByText('workboard.order.more')).toBeInTheDocument();
    expect(screen.getByText('workboard.order.hidden')).toBeInTheDocument();
  });

  it('says nothing more when the list holds every follower', () => {
    render({ links: links({ then: [GUESTS] }) });

    expect(screen.queryByText('workboard.order.more')).toBeNull();
  });
});

describe('what the panel refuses to do', () => {
  it('draws nothing against an API that predates the order', () => {
    const { container } = render({ links: undefined });

    expect(container).toBeEmptyDOMElement();
  });

  it('never rewrites a list it cannot see whole', () => {
    // The write REPLACES the list: sending the visible half would drop the rest.
    render({ links: links({ after: [VENUE], after_hidden: 1 }) });

    expect(screen.queryByRole('searchbox')).toBeNull();
    expect(screen.queryByRole('button', { name: 'workboard.order.remove' })).toBeNull();
  });
});
