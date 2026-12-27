/**
 * The board's state, as a pure function (ADR-276).
 *
 * A kanban has to answer a drag before the server does, or every card lags a
 * round trip behind the finger. That optimism is exactly where a board starts
 * lying: a counter drifting one at a time, a card landing at the wrong index,
 * a rollback that restores membership but not ORDER. Keeping it here — pure,
 * no I/O, no React — is what makes each of those a test rather than a bug
 * report.
 *
 * Two rules the actions below are built around:
 *
 * - **A counter is the SERVER's aggregate** (ADR-185), never the length of the
 *   page: `counts_by_status` covers columns whose cards this page does not
 *   carry. So a move ADJUSTS the two counters it provably changed, and nothing
 *   else recomputes them from the rows. The lanes obey the same rule, one cell
 *   at a time: a card leaves one (lane, column) counter and joins another.
 * - **Creation and deletion do not live here.** They change rows this page
 *   cannot see (a child in another column, a row past the page), so they are
 *   followed by a refetch — a count nobody can compute exactly is a count that
 *   must be re-read. So is what each card WAITS ON (lot 29a): closing a ticket
 *   frees cards this action does not name, so no action adjusts those figures
 *   — the hook re-reads the board.
 */
import { filedIn, isFeedbackLane, laneKey } from '@/lib/workboard/lanes';
import type { BoardPage, ContractLimits, LaneRow, TicketRow } from '@/types/workboard';

export interface WorkboardState {
  tickets: TicketRow[];
  /** Exact count per column, from the server's aggregate over the same filter. */
  countsByStatus: Record<string, number>;
  /** Exact number of tickets the filter matches, page or no page. */
  total: number;
  /**
   * The board's lanes, each with its exact count per column — empty only for
   * a page that carries none, which the board draws as one lane.
   */
  lanes: LaneRow[];
  /**
   * Name of each account whose ticket the reader sees as an administrator, by
   * account id — empty for every other reader.
   */
  authors: Record<string, string>;
  /**
   * How many OPEN tickets each card comes after, by ticket id — the server's
   * exact aggregate; a card absent from it waits on nothing.
   */
  waitingOn: Record<string, number>;
  /**
   * The bounds a contract « Terminé quand… » is held to, as the page published
   * them (ADR-184); null while no page said them.
   */
  contractLimits: ContractLimits | null;
  /** How many tickets one ticket may come after, as the page published it. */
  maxAfter: number | null;
}

export type WorkboardAction =
  | { type: 'loaded'; page: BoardPage }
  | {
      type: 'moved';
      id: string;
      status: string;
      position: number;
      /**
       * The key of the lane the card lands in. ABSENT means the drop named
       * no lane, and the card stays filed where it was.
       */
      lane?: string;
    }
  | { type: 'restored'; snapshot: WorkboardState }
  | { type: 'patched'; ticket: TicketRow };

export const initialWorkboardState: WorkboardState = {
  tickets: [],
  countsByStatus: {},
  total: 0,
  lanes: [],
  authors: {},
  waitingOn: {},
  contractLimits: null,
  maxAfter: null,
};

/** The contract's bounds a page carries, or null when it carries none. */
function limitsOf(page: BoardPage): ContractLimits | null {
  const { done_when_max_chars, contract_max_criteria, contract_max_passes } = page;
  if (
    done_when_max_chars === undefined ||
    contract_max_criteria === undefined ||
    contract_max_passes === undefined
  ) {
    return null;
  }
  return {
    maxChars: done_when_max_chars,
    maxCriteria: contract_max_criteria,
    maxPasses: contract_max_passes,
  };
}

/**
 * The cards of one column, in board order.
 *
 * Ordered by `position` and then by `id`, so the order is TOTAL: two rows
 * sharing a position (a server that has not re-numbered yet, a page assembled
 * mid-move) would otherwise swap between two renders and make the list flicker.
 *
 * @param state - The board.
 * @param status - The column.
 * @returns Its cards, ordered; an empty list for a column with none.
 */
export function ticketsOf(state: WorkboardState, status: string): TicketRow[] {
  return state.tickets
    .filter(row => row.status === status)
    .sort((left, right) => left.position - right.position || left.id.localeCompare(right.id));
}

/** Shift a counter without ever letting it go negative. */
function bump(counts: Record<string, number>, status: string, delta: number): void {
  counts[status] = Math.max(0, (counts[status] ?? 0) + delta);
}

/** One cell of the board: a lane, by its key, and a column. */
interface Cell {
  lane: string;
  status: string;
}

/**
 * Move one card between two cells of the lanes' counters.
 *
 * The lanes carry the SERVER's counts, keyed by where a ticket is really
 * filed; a lane the page does not carry matches none, and nothing is counted
 * for it — the next read brings the truth.
 *
 * @param lanes - The lanes before.
 * @param from - The cell the card leaves.
 * @param to - The cell it joins.
 * @returns The lanes after; the SAME list when the card did not change cell.
 */
function shiftLanes(lanes: LaneRow[], from: Cell, to: Cell): LaneRow[] {
  if (from.lane === to.lane && from.status === to.status) return lanes;
  return lanes.map(row => {
    const key = laneKey(row);
    const leaving = key === from.lane;
    const joining = key === to.lane;
    if (!leaving && !joining) return row;
    const counts = { ...row.counts_by_status };
    if (leaving) bump(counts, from.status, -1);
    if (joining) bump(counts, to.status, 1);
    return { ...row, counts_by_status: counts };
  });
}

/**
 * Place a card at an index inside its (new) column and re-number that column.
 *
 * @param state - The board before the move.
 * @param id - The card being moved.
 * @param status - The column it lands in.
 * @param position - Where in that column, clamped to its length.
 * @param lane - The key of the lane it lands in; undefined leaves it filed
 *   where it was.
 * @returns The board after the move.
 */
function applyMove(
  state: WorkboardState,
  id: string,
  status: string,
  position: number,
  lane: string | undefined
): WorkboardState {
  const moving = state.tickets.find(row => row.id === id);
  // A card a peer deleted a second ago, or a stale drag: a move that invents a
  // row would put a ghost on the board.
  if (!moving) return state;

  const from = moving.status;

  // The destination column with the card inserted where it was dropped, and
  // the source column without it. Both are re-numbered DENSELY, which is what
  // makes the inverse move land the card exactly where it came from — the
  // property the rollback relies on.
  const destination = ticketsOf(state, status).filter(row => row.id !== id);
  destination.splice(Math.max(0, Math.min(position, destination.length)), 0, moving);
  const source = from === status ? [] : ticketsOf(state, from).filter(row => row.id !== id);

  const placement = new Map<string, { status: string; position: number }>();
  destination.forEach((row, index) => placement.set(row.id, { status, position: index }));
  source.forEach((row, index) => placement.set(row.id, { status: from, position: index }));

  const counts = { ...state.countsByStatus };
  if (from !== status) {
    bump(counts, from, -1);
    bump(counts, status, 1);
  }

  const before = laneKey(moving);
  const after = lane ?? before;

  return {
    ...state,
    tickets: state.tickets.map(row => {
      const placed = placement.get(row.id);
      if (!placed) return row;
      return row.id === id ? { ...refiled(row, before, after), ...placed } : { ...row, ...placed };
    }),
    countsByStatus: counts,
    lanes: shiftLanes(state.lanes, { lane: before, status: from }, { lane: after, status }),
  };
}

/**
 * The row as it reads once filed in another lane, before the server answers.
 *
 * A built-in lane decides who holds the ticket: entering one hands it to the
 * administration, leaving one hands it back to its owner (a NULL holder). The
 * server's own row replaces this one as soon as the write lands.
 *
 * @param row - The card.
 * @param before - The key of the lane it leaves.
 * @param after - The key of the lane it joins.
 * @returns The card, refiled; the SAME row when the lane does not change.
 */
function refiled(row: TicketRow, before: string, after: string): TicketRow {
  if (after === before) return row;
  const filed = { ...row, ...filedIn(after) };
  if (isFeedbackLane(after) === isFeedbackLane(before)) return filed;
  return {
    ...filed,
    assignee_kind: isFeedbackLane(after) ? 'admin' : 'human',
    // No account either way: the one the row can name is its owner.
    assignee_user_id: null,
    effective_assignee_id: row.owner_user_id,
  };
}

/**
 * Advance the board's state.
 *
 * @param state - Where the board is.
 * @param action - What happened.
 * @returns The new state; the SAME object when nothing applied, so React skips
 *   the render.
 */
export function workboardReducer(state: WorkboardState, action: WorkboardAction): WorkboardState {
  switch (action.type) {
    case 'loaded':
      return {
        tickets: action.page.tickets,
        countsByStatus: { ...action.page.counts_by_status },
        total: action.page.total,
        // Tolerant on purpose: an API that predates the lanes — a deploy in
        // progress, a page cached before it — answers without the field, and
        // the board must then draw what it holds as one lane, not crash.
        lanes: action.page.lanes ?? [],
        authors: action.page.authors ?? {},
        // Tolerant the same way: an API that predates the order says nothing.
        waitingOn: action.page.waiting_on ?? {},
        contractLimits: limitsOf(action.page),
        maxAfter: action.page.max_after ?? null,
      };

    case 'moved':
      return applyMove(state, action.id, action.status, action.position, action.lane);

    case 'restored':
      return action.snapshot;

    case 'patched': {
      const previous = state.tickets.find(row => row.id === action.ticket.id);
      if (!previous) return state;
      const counts = { ...state.countsByStatus };
      // The status `<select>` on a card goes through PATCH rather than move, so
      // the counters have to follow a patch exactly as they follow a drag.
      if (previous.status !== action.ticket.status) {
        bump(counts, previous.status, -1);
        bump(counts, action.ticket.status, 1);
      }
      return {
        ...state,
        tickets: state.tickets.map(row => (row.id === action.ticket.id ? action.ticket : row)),
        countsByStatus: counts,
        // A list on a card refiles through PATCH too, so the lanes follow a
        // patch exactly as they follow a drop.
        lanes: shiftLanes(
          state.lanes,
          { lane: laneKey(previous), status: previous.status },
          { lane: laneKey(action.ticket), status: action.ticket.status }
        ),
      };
    }
  }
}
