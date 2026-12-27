/**
 * The board's one hook: what it reads, what it re-reads, and what it says when
 * a write is refused.
 *
 * Four properties are pinned here because each is a defect this repository has
 * already paid for once:
 *
 * - a REFRESH is not a first load (`PeerConnectionsSettings`, 2026-07-31): the
 *   spinner flag is derived from the ABSENCE of data, never from `error`,
 *   which a refetch clears;
 * - a refused write must reach the caller as a CODE, never as an exception the
 *   caller may forget to catch;
 * - an optimistic move that the server refuses restores the board EXACTLY,
 *   order included;
 * - a tab left open sees a peer's change on its next focus, and the listener
 *   is removed on unmount (a leak here fires against a dead component).
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { act, renderHook, waitFor } from '@testing-library/react';

import { useWorkboard } from '@/hooks/useWorkboard';
import { ApiError } from '@/lib/api-client';
import type { BoardPage, TicketRow } from '@/types/workboard';
import { makeTicket } from '@/__tests__/factories';

const api = vi.hoisted(() => ({
  board: vi.fn(),
  move: vi.fn(),
  update: vi.fn(),
  create: vi.fn(),
  comment: vi.fn(),
  runNow: vi.fn(),
  remove: vi.fn(),
  detail: vi.fn(),
  needsMe: vi.fn(),
}));
const { useAuth } = vi.hoisted(() => ({ useAuth: vi.fn() }));
vi.mock('@/hooks/useAuth', () => ({ useAuth }));
vi.mock('@/lib/workboard/api', () => ({ workboardApi: api, boardParams: vi.fn(() => ({})) }));

function ticket(overrides: Partial<TicketRow> & { id: string }): TicketRow {
  return makeTicket({ title: overrides.id, ...overrides });
}

function page(): BoardPage {
  return {
    tickets: [
      ticket({ id: 'a', status: 'todo', position: 0 }),
      ticket({ id: 'b', status: 'todo', position: 1 }),
    ],
    total: 2,
    counts_by_status: { todo: 2, done: 0 },
    lanes: [],
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  api.board.mockReset();
  useAuth.mockReturnValue({ user: { id: 'account-one' } });
  api.board.mockResolvedValue(page());
});

it('rereads returned work after an addressed native connection change', async () => {
  const { publishApplicationResources } = await import('@/lib/application-resources');
  const { result } = renderHook(() => useWorkboard());
  await waitFor(() => expect(result.current.total).toBe(2));
  api.board.mockResolvedValue({ tickets: [], total: 0, counts_by_status: {} });
  act(() => publishApplicationResources('account-other', new Set(['workboard'])));
  expect(api.board).toHaveBeenCalledTimes(1);
  act(() => publishApplicationResources('account-one', new Set(['workboard'])));
  await waitFor(() => expect(result.current.total).toBe(0));
});

it('hides the previous account board immediately and refuses its retained write callback', async () => {
  const { result, rerender } = renderHook(() => useWorkboard());
  await waitFor(() => expect(result.current.total).toBe(2));
  const obsolete = result.current.move;
  api.board.mockReturnValueOnce(new Promise(() => {}));
  useAuth.mockReturnValue({ user: { id: 'account-two' } });
  rerender();
  expect(result.current.tickets).toEqual([]);
  await act(async () => {
    expect(await obsolete('a', 'done', 0)).toEqual({ ok: false, errorCode: null });
  });
  expect(api.move).not.toHaveBeenCalled();
});

it('a late old-account move cannot repaint the new account board', async () => {
  const { result, rerender } = renderHook(() => useWorkboard());
  await waitFor(() => expect(result.current.total).toBe(2));
  let finish: ((value: TicketRow) => void) | undefined;
  api.move.mockImplementationOnce(
    () =>
      new Promise<TicketRow>(resolve => {
        finish = resolve;
      })
  );
  let moving: Promise<unknown> | undefined;
  act(() => {
    moving = result.current.move('a', 'done', 0);
  });
  useAuth.mockReturnValue({ user: { id: 'account-two' } });
  api.board.mockResolvedValue({ tickets: [], total: 0, counts_by_status: {} });
  rerender();
  await waitFor(() => expect(result.current.firstLoad).toBe(false));
  await act(async () => {
    finish?.(ticket({ id: 'a', status: 'done' }));
    await moving;
  });
  expect(result.current.tickets).toEqual([]);
});

it('retains an addressed native refresh during dragging and applies it when dragging ends', async () => {
  const { publishApplicationResources } = await import('@/lib/application-resources');
  const { result, rerender } = renderHook(({ paused }) => useWorkboard({}, { paused }), {
    initialProps: { paused: true },
  });
  await waitFor(() => expect(result.current.total).toBe(2));
  api.board.mockResolvedValue({ tickets: [], total: 0, counts_by_status: {} });
  act(() => publishApplicationResources('account-one', new Set(['workboard'])));
  expect(api.board).toHaveBeenCalledTimes(1);
  rerender({ paused: false });
  await waitFor(() => expect(result.current.total).toBe(0));
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('reading the board', () => {
  it('reports a first load, then never again on a refetch', async () => {
    const { result } = renderHook(() => useWorkboard());

    expect(result.current.firstLoad).toBe(true);
    await waitFor(() => expect(result.current.firstLoad).toBe(false));
    expect(result.current.total).toBe(2);

    // A refetch keeps the content mounted: `firstLoad` must stay false even
    // while the request is in flight, or the list unmounts and takes the
    // reader's place with it.
    let resolve: (value: BoardPage) => void = () => {};
    api.board.mockReturnValueOnce(new Promise<BoardPage>(done => (resolve = done)));
    act(() => void result.current.refetch());
    expect(result.current.firstLoad).toBe(false);
    await act(async () => {
      resolve(page());
    });
  });

  it('keeps the EXACT totals the server sent, never the page length', async () => {
    api.board.mockResolvedValue({
      tickets: [ticket({ id: 'a' })],
      total: 87,
      counts_by_status: { todo: 87 },
    });
    const { result } = renderHook(() => useWorkboard());

    await waitFor(() => expect(result.current.total).toBe(87));
    expect(result.current.countsByStatus.todo).toBe(87);
    expect(result.current.tickets).toHaveLength(1);
  });

  it('reads a 404 as « the feature is off », not as an error to shout about', async () => {
    api.board.mockRejectedValue(new ApiError('not found', 404));
    const { result } = renderHook(() => useWorkboard());

    await waitFor(() => expect(result.current.isUnavailable).toBe(true));
    expect(result.current.error).toBeNull();
  });

  it('surfaces any other failure as an error', async () => {
    api.board.mockRejectedValue(new ApiError('boom', 500));
    const { result } = renderHook(() => useWorkboard());

    await waitFor(() => expect(result.current.error).not.toBeNull());
    expect(result.current.isUnavailable).toBe(false);
  });
});

describe('seeing what someone else changed', () => {
  it('re-reads the board when the tab comes back', async () => {
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));
    expect(api.board).toHaveBeenCalledTimes(1);

    await act(async () => {
      Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true });
      document.dispatchEvent(new Event('visibilitychange'));
    });

    await waitFor(() => expect(api.board).toHaveBeenCalledTimes(2));
  });

  it('does not re-read when the tab is being HIDDEN', async () => {
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));

    await act(async () => {
      Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true });
      document.dispatchEvent(new Event('visibilitychange'));
    });

    expect(api.board).toHaveBeenCalledTimes(1);
  });

  it('removes its listener on unmount', async () => {
    const { result, unmount } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));
    unmount();

    await act(async () => {
      Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true });
      document.dispatchEvent(new Event('visibilitychange'));
    });

    expect(api.board).toHaveBeenCalledTimes(1);
  });
});

describe('moving a card', () => {
  it('shows the move immediately and keeps it when the server agrees', async () => {
    // Into a column that closes nothing: closing a ticket is followed by a
    // re-read (see « the order between tickets »), and this mocked server never
    // changes what it answers.
    api.move.mockResolvedValue(ticket({ id: 'a', status: 'waiting', position: 0 }));
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));

    let outcome: { ok: boolean; errorCode: string | null } | undefined;
    await act(async () => {
      outcome = await result.current.move('a', 'waiting', 0);
    });

    expect(outcome).toEqual({ ok: true, errorCode: null });
    expect(result.current.countsByStatus.waiting).toBe(1);
    expect(result.current.tickets.find(row => row.id === 'a')?.status).toBe('waiting');
  });

  it('puts the board back EXACTLY when the server refuses', async () => {
    api.move.mockRejectedValue(
      new ApiError('refused', 400, { detail: 'workboard_status_invalid' })
    );
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));
    const before = result.current.tickets.map(row => `${row.id}:${row.status}:${row.position}`);

    let outcome: { ok: boolean; errorCode: string | null } | undefined;
    await act(async () => {
      outcome = await result.current.move('a', 'done', 0);
    });

    expect(outcome).toEqual({ ok: false, errorCode: 'workboard_status_invalid' });
    expect(result.current.tickets.map(row => `${row.id}:${row.status}:${row.position}`)).toEqual(
      before
    );
    expect(result.current.countsByStatus).toEqual({ todo: 2, done: 0 });
  });
});

describe('moving a card to another lane', () => {
  // The category travels in the SAME write as the column and the place: a
  // card dropped in another lane of another column is one move, not two.
  function lanedPage(): BoardPage {
    return {
      ...page(),
      lanes: [
        { category_id: null, name: null, owner_user_id: null, counts_by_status: { todo: 2 } },
        {
          category_id: 'home',
          name: 'Maison',
          owner_user_id: 'account-one',
          counts_by_status: { todo: 0 },
        },
      ],
    };
  }
  const todoOf = (lanes: BoardPage['lanes'], category: string | null) =>
    lanes.find(lane => lane.category_id === category)?.counts_by_status.todo;

  beforeEach(() => {
    api.board.mockResolvedValue(lanedPage());
  });

  it('files the card in the same write and shows it in its lane at once', async () => {
    let answer: ((row: TicketRow) => void) | undefined;
    api.move.mockReturnValue(new Promise<TicketRow>(resolve => (answer = resolve)));
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));
    expect(result.current.lanes.map(lane => lane.category_id)).toEqual([null, 'home']);

    let pending: Promise<unknown> | undefined;
    act(() => {
      pending = result.current.move('a', 'todo', 0, 'home');
    });

    // Before the server has answered: the card and both lanes' figures moved.
    expect(api.move).toHaveBeenCalledWith('a', {
      status: 'todo',
      position: 0,
      category_id: 'home',
    });
    expect(result.current.tickets.find(row => row.id === 'a')?.category_id).toBe('home');
    expect(todoOf(result.current.lanes, 'home')).toBe(1);
    expect(todoOf(result.current.lanes, null)).toBe(1);

    await act(async () => {
      answer?.(ticket({ id: 'a', status: 'todo', position: 0, category_id: 'home' }));
      await pending;
    });
    expect(todoOf(result.current.lanes, 'home')).toBe(1);
  });

  it('says « no category » explicitly: null and « unchanged » are one wire value', async () => {
    api.move.mockResolvedValue(ticket({ id: 'a', status: 'todo', position: 0 }));
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));

    await act(async () => {
      await result.current.move('a', 'todo', 0, 'unfiled');
    });

    expect(api.move).toHaveBeenCalledWith('a', {
      status: 'todo',
      position: 0,
      clear_category: true,
    });
  });

  it('names no lane when the drop names none, so the card stays filed where it was', async () => {
    api.move.mockResolvedValue(ticket({ id: 'a', status: 'done', position: 0 }));
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));

    await act(async () => {
      await result.current.move('a', 'done', 0);
    });

    expect(api.move).toHaveBeenCalledWith('a', { status: 'done', position: 0 });
  });

  it('puts the card AND the lanes back when the server refuses', async () => {
    api.move.mockRejectedValue(
      new ApiError('refused', 400, { detail: 'workboard_category_unknown' })
    );
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));

    let outcome: { ok: boolean; errorCode: string | null } | undefined;
    await act(async () => {
      outcome = await result.current.move('a', 'todo', 0, 'home');
    });

    expect(outcome).toEqual({ ok: false, errorCode: 'workboard_category_unknown' });
    expect(result.current.tickets.find(row => row.id === 'a')?.category_id).toBeNull();
    expect(todoOf(result.current.lanes, 'home')).toBe(0);
    expect(todoOf(result.current.lanes, null)).toBe(2);
  });
});

describe('every verb answers, and none of them throws', () => {
  it('reports a refusal as its stable code', async () => {
    api.update.mockRejectedValue(
      new ApiError('nope', 400, { detail: 'workboard_peer_cannot_edit_field' })
    );
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));

    let outcome: { ok: boolean; errorCode: string | null } | undefined;
    await act(async () => {
      outcome = await result.current.patch('a', { title: 'x' });
    });

    expect(outcome).toEqual({ ok: false, errorCode: 'workboard_peer_cannot_edit_field' });
  });

  it('answers a shapeless failure with no code rather than inventing one', async () => {
    api.comment.mockRejectedValue(new Error('network'));
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));

    let outcome: { ok: boolean; errorCode: string | null } | undefined;
    await act(async () => {
      outcome = await result.current.comment('a', 'hello');
    });

    expect(outcome).toEqual({ ok: false, errorCode: null });
  });

  it('re-reads the board after a creation and after a deletion', async () => {
    // Both change rows this page cannot see — a child in another column, a row
    // past the page — so the exact counts have to be re-read, never guessed.
    api.create.mockResolvedValue(ticket({ id: 'new' }));
    api.remove.mockResolvedValue({ removed: 2 });
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));

    await act(async () => {
      await result.current.create({ title: 'x' });
    });
    await waitFor(() => expect(api.board).toHaveBeenCalledTimes(2));

    await act(async () => {
      await result.current.remove('a');
    });
    await waitFor(() => expect(api.board).toHaveBeenCalledTimes(3));
  });

  it('applies what the server answered after a patch, without a refetch', async () => {
    // A patch returns the row itself, so the board takes the server's word and
    // spends no request: this is the path the status `<select>` uses.
    api.update.mockResolvedValue(ticket({ id: 'a', status: 'waiting', position: 0 }));
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));

    await act(async () => {
      await result.current.patch('a', { status: 'waiting' });
    });

    expect(result.current.tickets.find(row => row.id === 'a')?.status).toBe('waiting');
    expect(result.current.countsByStatus.waiting).toBe(1);
    expect(result.current.countsByStatus.todo).toBe(1);
    expect(api.board).toHaveBeenCalledTimes(1);
  });
});

describe('the order between tickets', () => {
  // Lot 29a: what a card waits on is the SERVER's exact aggregate. A write that
  // can change it for a card this write does not name is followed by a re-read.
  it('publishes what each card waits on, as the page says it', async () => {
    api.board.mockResolvedValue({ ...page(), waiting_on: { b: 1 } });
    const { result } = renderHook(() => useWorkboard());

    await waitFor(() => expect(result.current.waitingOn).toEqual({ b: 1 }));
  });

  it('writes the order with the ticket, then re-reads what the card waits on', async () => {
    // The order has no door of its own: it is the ticket's own write. The row it
    // answers says nothing of the wait, so the board is read again.
    api.update.mockResolvedValue(ticket({ id: 'b', status: 'todo', position: 1 }));
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));

    let outcome: { ok: boolean; errorCode: string | null } | undefined;
    await act(async () => {
      outcome = await result.current.patch('b', { after: ['a'] });
    });

    expect(api.update).toHaveBeenCalledWith('b', { after: ['a'] });
    expect(outcome).toEqual({ ok: true, errorCode: null });
    await waitFor(() => expect(api.board).toHaveBeenCalledTimes(2));
  });

  it('answers a refused order with its stable code, and reads nothing again', async () => {
    api.update.mockRejectedValue(new ApiError('refused', 400, { detail: 'workboard_link_cycle' }));
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));

    let outcome: { ok: boolean; errorCode: string | null } | undefined;
    await act(async () => {
      outcome = await result.current.patch('b', { after: ['a'] });
    });

    expect(outcome).toEqual({ ok: false, errorCode: 'workboard_link_cycle' });
    expect(api.board).toHaveBeenCalledTimes(1);
  });

  it('publishes how many tickets one may come after, as the board says it', async () => {
    api.board.mockResolvedValue({ ...page(), max_after: 10 });
    const { result } = renderHook(() => useWorkboard());

    await waitFor(() => expect(result.current.maxAfter).toBe(10));
  });

  it('re-reads once a ticket closes: the cards after it stop waiting', async () => {
    api.board.mockResolvedValue({ ...page(), waiting_on: { b: 1 } });
    api.update.mockResolvedValue(ticket({ id: 'a', status: 'done', position: 0 }));
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));
    api.board.mockResolvedValue({ ...page(), waiting_on: {} });

    await act(async () => {
      await result.current.patch('a', { status: 'done' });
    });

    await waitFor(() => expect(result.current.waitingOn).toEqual({}));
  });

  it('re-reads once a closed ticket is reopened too', async () => {
    api.board.mockResolvedValue({
      ...page(),
      tickets: [ticket({ id: 'a', status: 'done' }), ticket({ id: 'b', status: 'todo' })],
    });
    api.move.mockResolvedValue(ticket({ id: 'a', status: 'todo', position: 0 }));
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));

    await act(async () => {
      await result.current.move('a', 'todo', 0);
    });

    await waitFor(() => expect(api.board).toHaveBeenCalledTimes(2));
  });

  it('waits for the last write in flight before re-reading', async () => {
    // A read answering under a card still in the air would paint the board the
    // server knows, and the card would jump back before its own answer.
    let releaseSecond: (row: TicketRow) => void = () => {};
    api.move.mockImplementation((id: string) =>
      id === 'a'
        ? Promise.resolve(ticket({ id: 'a', status: 'done', position: 0 }))
        : new Promise<TicketRow>(resolve => {
            releaseSecond = resolve;
          })
    );
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));

    let second: Promise<unknown> = Promise.resolve();
    await act(async () => {
      second = result.current.move('b', 'waiting', 0);
      await result.current.move('a', 'done', 0);
    });
    expect(api.board).toHaveBeenCalledTimes(1);

    await act(async () => {
      releaseSecond(ticket({ id: 'b', status: 'waiting', position: 0 }));
      await second;
    });
    await waitFor(() => expect(api.board).toHaveBeenCalledTimes(2));
  });

  it('spends no request on a move that closes nothing', async () => {
    api.move.mockResolvedValue(ticket({ id: 'a', status: 'waiting', position: 0 }));
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));

    await act(async () => {
      await result.current.move('a', 'waiting', 0);
    });

    expect(api.board).toHaveBeenCalledTimes(1);
  });
});

describe('two moves before the first answer', () => {
  it('rolling back the refused one leaves the accepted one alone', async () => {
    // A reader dragging two cards quickly. A `move` closing over the state it
    // was BUILT with would snapshot the board as it was before BOTH moves, so
    // the second's rollback would silently undo the first.
    api.move.mockImplementation(async (id: string) => {
      if (id === 'b') throw new ApiError('refused', 400, { detail: 'workboard_status_invalid' });
      return ticket({ id: 'a', status: 'waiting', position: 0 });
    });
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));

    await act(async () => {
      await result.current.move('a', 'waiting', 0);
    });
    await act(async () => {
      await result.current.move('b', 'waiting', 0);
    });

    // 'a' stays where the server put it; 'b' is back in its column.
    expect(result.current.tickets.find(row => row.id === 'a')?.status).toBe('waiting');
    expect(result.current.tickets.find(row => row.id === 'b')?.status).toBe('todo');
    expect(result.current.countsByStatus.waiting).toBe(1);
    expect(result.current.countsByStatus.todo).toBe(1);
  });
});

describe('re-reading itself, without impact', () => {
  // The sweep runs a ticket a minute, so the board moves while nobody touches
  // it. « Without impact » is three separate promises, and each is tested.
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  const tick = async (ms = 30_000) => {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });
  };

  it('re-reads on its own after half a minute', async () => {
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));

    await tick();

    expect(api.board).toHaveBeenCalledTimes(2);
  });

  it('never raises the busy flag: the refresh button must not spin by itself', async () => {
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));

    await tick();

    expect(result.current.loading).toBe(false);
  });

  it('shows the last board the server confirmed when a poll fails', async () => {
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));
    const shown = result.current.tickets.length;
    api.board.mockRejectedValueOnce(new Error('a lost second'));

    await tick();

    // A minute-old board beats an error page for something nobody asked for.
    expect(result.current.error).toBeNull();
    expect(result.current.tickets).toHaveLength(shown);
  });

  it('stands aside while a card is in the air', async () => {
    const { result } = renderHook(({ paused }) => useWorkboard({}, { paused }), {
      initialProps: { paused: true },
    });
    await waitFor(() => expect(result.current.firstLoad).toBe(false));

    await tick();

    expect(api.board).toHaveBeenCalledTimes(1);
  });

  it('reads nothing at all in a hidden tab', async () => {
    Object.defineProperty(document, 'hidden', { value: true, configurable: true });
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));

    await tick();

    expect(api.board).toHaveBeenCalledTimes(1);
    Object.defineProperty(document, 'hidden', { value: false, configurable: true });
  });

  it('stops polling once unmounted', async () => {
    const { result, unmount } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));
    unmount();

    await tick(120_000);

    expect(api.board).toHaveBeenCalledTimes(1);
  });

  it('stands aside while a write has not answered, optimistic ones included', async () => {
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));
    let land: (row: TicketRow) => void = () => {};
    api.move.mockReturnValueOnce(
      new Promise<TicketRow>(resolve => {
        land = resolve;
      })
    );
    let moving: Promise<unknown> = Promise.resolve();
    await act(async () => {
      moving = result.current.move('t1', 'done', 0);
    });

    await tick();

    // A poll answering between the move's dispatch and its confirmation would
    // paint the board the server still knows, and the card would jump back.
    expect(api.board).toHaveBeenCalledTimes(1);
    // Awaited INSIDE act: a write still running when the test ends dispatches
    // into the next one's environment.
    await act(async () => {
      land(ticket({ id: 't1', status: 'done' }));
      await moving;
    });
  });

  it('reads again once the write has answered', async () => {
    // The counter is released in a `finally`, ONCE per write: a stray second
    // increment (a half-applied edit) would leave it above zero for good, and
    // the board would never re-read itself again.
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));
    api.move.mockResolvedValueOnce(ticket({ id: 't1', status: 'done' }));
    await act(async () => {
      await result.current.move('t1', 'done', 0);
    });

    await tick();

    expect(api.board).toHaveBeenCalledTimes(2);
  });

  it('releases the write even when the server refuses it', async () => {
    const { result } = renderHook(() => useWorkboard());
    await waitFor(() => expect(result.current.firstLoad).toBe(false));
    api.update.mockRejectedValueOnce(new Error('refused'));
    await act(async () => {
      await result.current.patch('t1', { title: 'x' });
    });

    await tick();

    expect(api.board).toHaveBeenCalledTimes(2);
  });
});
