/**
 * The board at two widths, on its smallest shape: a page that carries no lane.
 *
 * Such a page comes from an API that predates the lanes. The board has ONE
 * shape, so it is drawn as one lane — what is filed nowhere — and everything a
 * board does at either width is held here on that lane. From `lg` up: the
 * columns named once, drag AND keyboard, exact counters. Below it: one column
 * at a time and NO drag — a finger scrolling a list must never pick a card up,
 * and dragging across the columns on a 390 px screen is not a gesture anybody
 * wants. What several lanes add is `LaneBoard.test.tsx`'s.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';

import { fireEvent, renderWithProviders, screen, within } from '@/__tests__/test-utils';
import { Board, type BoardProps } from '@/components/workboard/Board';
import type { TicketRow } from '@/types/workboard';
import { makeTicket } from '@/__tests__/factories';

const wide = vi.hoisted(() => ({ value: true }));
vi.mock('@/hooks/useMediaQuery', () => ({ useMediaQuery: () => wide.value }));

function ticket(id: string, status: string, position = 0): TicketRow {
  return makeTicket({
    id,
    owner_user_id: 'me',
    title: `Ticket ${id}`,
    status,
    effective_assignee_id: 'me',
    position,
  });
}

const ROWS: Record<string, TicketRow[]> = {
  todo: [ticket('a', 'todo', 0), ticket('b', 'todo', 1)],
  done: [ticket('z', 'done', 0)],
};

const handlers = {
  onOpen: vi.fn(),
  onMove: vi.fn(),
  onFollowChange: vi.fn(),
  onDelete: vi.fn(),
};

function render(overrides: Partial<BoardProps> = {}) {
  return renderWithProviders(boardElement(overrides));
}

/**
 * The board with the harness defaults — and no lane, as an older API sends it.
 *
 * An ELEMENT rather than a render, so a test can hand the same tree back to
 * `rerender` — which is how a column that empties under the reader is
 * observed, and the only way to see it without remounting the component and
 * resetting the very state under test.
 */
function boardElement(overrides: Partial<BoardProps> = {}) {
  const props: BoardProps = {
    column: (status: string) => ROWS[status] ?? [],
    // The server's aggregate: `todo` holds 87, of which this page carries 2.
    countsByStatus: {
      idea: 0,
      todo: 87,
      in_progress: 0,
      waiting: 0,
      validating: 0,
      done: 1,
    },
    loaded: [...ROWS.todo, ...ROWS.done],
    total: 88,
    meId: 'me',
    peers: [],
    lng: 'fr',
    ...handlers,
    ...overrides,
  };
  return <Board {...props} />;
}

/** The columns named above the lane, in the order drawn. */
function columnsNamed(): string[] {
  return screen
    .getAllByTestId(/^column-header-/)
    .map(header => String(header.dataset.testid).replace('column-header-', ''));
}

/** The cells drawn under the one lane, by the column each stands for. */
function cellsDrawn(): string[] {
  return screen
    .queryAllByTestId(/^cell-unfiled-/)
    .map(cell => String(cell.dataset.testid).replace('cell-unfiled-', ''));
}

/** The list a phone names its column with: what it shows IS the column on screen. */
function columnPicker(): HTMLElement {
  return screen.getByRole('combobox', { name: 'workboard.board.pick_column' });
}

beforeEach(() => {
  vi.clearAllMocks();
  wide.value = true;
});

describe('a page that carries no lane', () => {
  it('is drawn as ONE lane, named for what it is: the tickets', () => {
    render();

    // A lane is a named region; the board around it is a group.
    const lanes = screen.getAllByRole('region');
    expect(lanes).toHaveLength(1);
    expect(lanes[0]).toBe(screen.getByTestId('lane-unfiled'));
    // « To categorize » would say something only to a reader with a category.
    expect(
      within(lanes[0]).getByRole('heading', { name: 'workboard.lanes.tickets' })
    ).toBeInTheDocument();
  });

  it('holds every card of the page in that lane, each in its column', () => {
    render();

    expect(
      within(screen.getByTestId('cell-unfiled-todo')).getAllByTestId('ticket-card')
    ).toHaveLength(2);
    expect(
      within(screen.getByTestId('cell-unfiled-done')).getAllByTestId('ticket-card')
    ).toHaveLength(1);
  });

  it('offers a ticket straight into it', async () => {
    const onAdd = vi.fn();
    const { user } = render({ onAdd });

    await user.click(screen.getByRole('button', { name: 'workboard.lanes.add_ticket' }));

    expect(onAdd).toHaveBeenCalledWith('unfiled');
  });
});

describe('from lg up', () => {
  it('carries no list on the cards: the column is the drag', () => {
    render({ onStatusChange: vi.fn(), onAssigneeChange: vi.fn() });

    expect(screen.queryByRole('combobox')).not.toBeInTheDocument();
  });

  it('never makes the card a button: its own buttons must stay reachable', () => {
    // The WHOLE card is what is picked up, and it holds the control that opens
    // the ticket and the one that opens its menu. A `button` hides what is
    // inside it from assistive technology, so the card is a named GROUP that
    // can be picked up — measured with axe in a browser (nested-interactive).
    render();

    for (const card of screen.getAllByTestId('ticket-card')) {
      expect(card).toHaveAttribute('role', 'group');
      expect(card).toHaveAttribute('aria-roledescription');
      expect(card).toHaveAttribute('tabindex', '0');
      expect(within(card).getAllByRole('button').length).toBeGreaterThan(0);
    }
  });

  it('names the six columns once, inside ONE scroll region', () => {
    render();

    expect(columnsNamed()).toEqual([
      'idea',
      'todo',
      'in_progress',
      'waiting',
      'validating',
      'done',
    ]);
    // The page body must never scroll sideways: the board does.
    expect(screen.getByTestId('lane-board').className).toContain('overflow-auto');
  });

  it('counts a column from the SERVER aggregate, never from the page', () => {
    // Two cards are on screen; the column holds 87. Deriving the header from
    // what the page carries would under-report every column past the first page.
    render();

    expect(screen.getByTestId('count-todo')).toHaveTextContent('workboard.board.column_count');
    expect(
      within(screen.getByTestId('cell-unfiled-todo')).getAllByTestId('ticket-card')
    ).toHaveLength(2);
  });

  it('names every column, and every cell, for a screen reader', () => {
    render();

    for (const status of ['todo', 'done']) {
      expect(
        within(screen.getByTestId(`column-header-${status}`)).getByRole('heading', {
          name: `workboard.columns.${status}`,
        })
      ).toBeInTheDocument();
      expect(screen.getByTestId(`cell-unfiled-${status}`)).toHaveAttribute('role', 'group');
      expect(screen.getByTestId(`cell-unfiled-${status}`)).toHaveAttribute(
        'aria-label',
        'workboard.lanes.cell'
      );
    }
  });

  it('says what a column holds that this page does not carry', () => {
    // The page is capped at 200 rows and an account may own 2 000, so a
    // column whose tickets all sit past the page is REAL — and an empty cell
    // under a header saying 87 is exactly the disagreement ADR-185 forbids.
    render({
      column: () => [],
      countsByStatus: {
        idea: 0,
        todo: 87,
        in_progress: 0,
        waiting: 0,
        validating: 0,
        done: 0,
      },
    });

    expect(
      within(screen.getByTestId('cell-unfiled-todo')).getByText('workboard.lanes.off_page')
    ).toBeInTheDocument();
    // A column that holds nothing claims nothing.
    expect(
      within(screen.getByTestId('cell-unfiled-done')).queryByText('workboard.lanes.off_page')
    ).toBeNull();
  });
});

describe('below lg', () => {
  beforeEach(() => {
    wide.value = false;
  });

  it('shows ONE column, chosen with the column list carrying its count', async () => {
    const { user } = render();

    expect(cellsDrawn()).toEqual(['todo']);
    const picker = columnPicker();
    // The count travels with the name, so choosing a column is an informed pick.
    expect(picker).toHaveTextContent('workboard.columns.todo (87)');
    await user.click(picker);
    expect(await screen.findAllByRole('option')).toHaveLength(6);
    expect(screen.getByRole('option', { name: 'workboard.columns.todo (87)' })).toBeInTheDocument();
    // The SAME list a card carries: each item wears its column's glyph (lot 20).
    expect(
      screen
        .getByRole('option', { name: /workboard.columns.done/ })
        .querySelector('.lucide-circle-check')
    ).not.toBeNull();
  });

  it('walks the columns with the two arrows, and stops at both ends', async () => {
    const { user } = render();

    // `todo` is the second column: previous is available, and lands on `idea`.
    const previous = screen.getByRole('button', { name: 'workboard.board.previous_column' });
    await user.click(previous);
    expect(columnPicker()).toHaveTextContent('workboard.columns.idea (0)');
    // The end is said without `disabled`, which would blur the arrow just pressed
    // and throw the keyboard to the page; a press there changes nothing.
    expect(previous).toHaveAttribute('aria-disabled', 'true');
    expect(previous).not.toBeDisabled();
    expect(previous).toHaveFocus();
    await user.click(previous);
    expect(columnPicker()).toHaveTextContent('workboard.columns.idea (0)');
  });

  it('draws a column that holds nothing as the lane’s name alone', async () => {
    // An empty lane is its header: a blank cell under it would say nothing.
    const { user } = render();

    await user.click(screen.getByRole('button', { name: 'workboard.board.previous_column' }));

    expect(cellsDrawn()).toEqual([]);
    expect(screen.getByTestId('lane-unfiled')).toBeInTheDocument();
  });

  it('never picks a card up on the narrow layout: a press is a tap that opens it', () => {
    // Nothing drags on a phone (owner, 2026-09-10): the panel is where the
    // column and the holder change, and a finger on a card opens it.
    render();

    const card = screen.getAllByTestId('ticket-card')[0];
    expect(card.className).not.toContain('cursor-grab');
    expect(card).not.toHaveAttribute('aria-roledescription');
  });

  it('carries the column and the holder as lists on every card, since nothing drags', () => {
    render({ onStatusChange: vi.fn(), onAssigneeChange: vi.fn() });

    expect(screen.getAllByRole('combobox', { name: /workboard\.card\.column_of/ })).toHaveLength(2);
    expect(screen.getAllByRole('combobox', { name: /workboard\.card\.holder_of/ })).toHaveLength(2);
  });

  it('keeps a gesture started inside an open list to the list, never to the board', async () => {
    // The list is portalled but the React tree runs through the portal: a
    // swipe across an item would otherwise reach the column swipe underneath
    // and turn a pick into a page turn.
    const { user } = render({ onStatusChange: vi.fn(), onAssigneeChange: vi.fn() });

    await user.click(screen.getAllByRole('combobox', { name: /workboard\.card\.column_of/ })[0]);
    const option = await screen.findByRole('option', { name: 'workboard.columns.done' });
    fireEvent.touchStart(option, { touches: [{ clientX: 300, clientY: 200 }] });
    fireEvent.touchEnd(option, { changedTouches: [{ clientX: 100, clientY: 200 }] });

    // Read back once the list is closed: while it is open, Radix hides the
    // rest of the page from the accessibility tree, the board included.
    await user.keyboard('{Escape}');
    expect(cellsDrawn()).toEqual(['todo']);
  });

  const swipe = (from: number, to: number, dy = 0) => {
    // Anywhere on the board: the gesture belongs to what wraps the lanes.
    const surface = screen.getByTestId('lane-unfiled');
    fireEvent.touchStart(surface, { touches: [{ clientX: from, clientY: 200 }] });
    fireEvent.touchEnd(surface, { changedTouches: [{ clientX: to, clientY: 200 + dy }] });
  };

  it('a swipe to the left shows the next column, a swipe to the right the previous', () => {
    render();

    swipe(300, 200);
    expect(columnPicker()).toHaveTextContent('workboard.columns.in_progress (0)');

    swipe(100, 220);
    expect(columnPicker()).toHaveTextContent('workboard.columns.todo (87)');
  });

  it('a short or a mostly vertical travel is a scroll, never a swipe', () => {
    render();

    swipe(300, 270);
    swipe(300, 200, 90);

    expect(columnPicker()).toHaveTextContent('workboard.columns.todo (87)');
  });

  it('stops at the last column instead of wrapping', () => {
    render();

    for (let i = 0; i < 8; i += 1) swipe(300, 100);

    expect(columnPicker()).toHaveTextContent('workboard.columns.done (1)');
  });
});

describe('the « to confirm » column', () => {
  // Lot 7: drawn only while it holds a ticket — an empty eighth column on
  // every board would be the price of a feature most boards never use.
  const holding = {
    idea: 0,
    todo: 87,
    in_progress: 0,
    waiting: 0,
    confirming: 1,
    validating: 0,
    done: 1,
  };
  const holdingProps: Partial<BoardProps> = {
    column: (status: string) =>
      status === 'confirming' ? [ticket('c', 'confirming', 0)] : (ROWS[status] ?? []),
    countsByStatus: holding,
  };

  it('is absent while nothing waits for a confirmation', () => {
    render();

    expect(columnsNamed()).toHaveLength(6);
    expect(columnsNamed()).not.toContain('confirming');
  });

  it('is absent when the server does not even count it', () => {
    // An older API answers without the key at all; `?? 0` reads that as empty.
    const { idea, todo, in_progress, waiting, validating, done } = {
      idea: 0,
      todo: 1,
      in_progress: 0,
      waiting: 0,
      validating: 0,
      done: 0,
    };
    render({ countsByStatus: { idea, todo, in_progress, waiting, validating, done } });

    expect(columnsNamed()).not.toContain('confirming');
  });

  it('appears, in its place, as soon as one ticket waits', () => {
    render(holdingProps);

    const names = columnsNamed();
    expect(names).toHaveLength(7);
    expect(names.indexOf('confirming')).toBe(names.indexOf('waiting') + 1);
    expect(
      within(screen.getByTestId('cell-unfiled-confirming')).getAllByTestId('ticket-card')
    ).toHaveLength(1);
  });

  it('is offered by the phone picker only then', async () => {
    wide.value = false;
    const { user } = render();
    await user.click(columnPicker());
    await screen.findAllByRole('option');
    expect(screen.queryByRole('option', { name: /workboard.columns.confirming/ })).toBeNull();
  });

  it('does not strand the phone on a column that has just emptied', async () => {
    // The one column that comes and goes. A person watching « À confirmer »
    // answers the ticket, the column stops being drawn — and the phone was
    // left showing a column no list offered any more: the picker had no
    // selected value and the « previous » arrow was dead.
    wide.value = false;
    const { user, rerender } = render(holdingProps);

    await user.click(columnPicker());
    await user.click(await screen.findByRole('option', { name: /workboard.columns.confirming/ }));
    expect(cellsDrawn()).toEqual(['confirming']);

    // The ticket is answered: the server stops counting the column, and the
    // board stops drawing it under the reader.
    rerender(boardElement({ ...holdingProps, countsByStatus: { ...holding, confirming: 0 } }));

    // The list names a column the board still draws…
    const shown = /workboard\.columns\.(\w+) \(/.exec(columnPicker().textContent ?? '')?.[1];
    expect(shown).toBeDefined();
    expect(shown).not.toBe('confirming');
    // …and what is on screen agrees with it: that column's cell, or none.
    expect(cellsDrawn().every(status => status === shown)).toBe(true);
    expect(cellsDrawn().length).toBeLessThanOrEqual(1);
  });
});

describe('a column that holds something is alive', () => {
  // Motion is the SIGNAL, so an empty column is still. Both animations are
  // `motion-safe`, so a reader who asked for stillness keeps it.
  it('breathes on a column that holds tickets', () => {
    render();

    const header = screen.getByTestId('column-header-todo');
    expect(header.querySelector('.motion-safe\\:animate-pulse')).not.toBeNull();
  });

  it('stays still on an empty one', () => {
    render();

    const header = screen.getByTestId('column-header-idea');
    expect(header.querySelector('[class*="motion-safe"]')).toBeNull();
  });

  it('spins « en cours », whose glyph IS a spinner', () => {
    render({
      column: (status: string) =>
        status === 'in_progress' ? [ticket('c', 'in_progress', 0)] : (ROWS[status] ?? []),
      countsByStatus: {
        idea: 0,
        todo: 87,
        in_progress: 1,
        waiting: 0,
        validating: 0,
        done: 1,
      },
    });

    const header = screen.getByTestId('column-header-in_progress');
    expect(header.querySelector('.motion-safe\\:animate-spin')).not.toBeNull();
  });
});
