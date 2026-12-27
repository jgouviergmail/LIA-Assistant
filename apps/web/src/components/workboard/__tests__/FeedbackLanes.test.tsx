/**
 * The two built-in lanes of a board, on screen (ADR-276, 2026-12-24).
 *
 * « Ideas » and « Bugs » are on every board; what is filed there is held by the
 * administration and read by every administrator of the instance. Each case
 * below is a way the screen could mislead somebody about that:
 *
 * - a lane with no translated name, or two lanes drawn as one;
 * - a control offering to rename or delete a lane nobody administers;
 * - a form letting a ticket be filed there without saying who will read it, or
 *   still offering a holder the server will refuse;
 * - a card that says a person holds a ticket the administration holds;
 * - an administrator reading « somebody else » where the page names the
 *   author, or offered the author's words to edit.
 *
 * The harness echoes translation keys, so an assertion reads the key a label
 * resolves to. What only a browser can measure — the 390 px layout, the drag —
 * is in `e2e/smoke/workboard-feedback-lanes.spec.ts`.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';

import { makeTicket } from '@/__tests__/factories';
import { renderWithProviders, screen, waitFor, within } from '@/__tests__/test-utils';
import { Board, type BoardProps } from '@/components/workboard/Board';
import { CategoryManager, type CategorySource } from '@/components/workboard/CategoryManager';
import { TicketCard, type TicketCardProps } from '@/components/workboard/TicketCard';
import {
  TicketDetailPanel,
  type TicketDetailPanelProps,
} from '@/components/workboard/TicketDetailPanel';
import { TicketForm, type TicketFormProps } from '@/components/workboard/TicketForm';
import { UNFILED_LANE } from '@/lib/workboard/lanes';
import { useWorkboardLanesStore } from '@/stores/workboardLanesStore';
import { FEEDBACK_LANES, type LaneRow, type TicketDetail, type TicketRow } from '@/types/workboard';

const wide = vi.hoisted(() => ({ value: true }));
vi.mock('@/hooks/useMediaQuery', () => ({ useMediaQuery: () => wide.value }));

const api = vi.hoisted(() => ({ detail: vi.fn() }));
vi.mock('@/lib/workboard/api', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/workboard/api')>()),
  workboardApi: api,
}));

const account = vi.hoisted(() => ({ value: { id: 'me', tokens_display_enabled: false } }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: account.value }) }));

const ME = 'me';
const AUTHOR = 'author';
const COUNTS = { idea: 0, todo: 0, in_progress: 0, waiting: 0, validating: 0, done: 0 };

function lane(
  category_id: string | null,
  name: string | null,
  counts: Record<string, number> = {},
  feedback_lane?: string
): LaneRow {
  return {
    category_id,
    name,
    owner_user_id: category_id === null ? null : ME,
    counts_by_status: { ...COUNTS, ...counts },
    ...(feedback_lane ? { feedback_lane } : {}),
  };
}

/** A board as every account receives it: unfiled, its categories, then the built-in two. */
const LANES: LaneRow[] = [
  lane(null, null, { todo: 1 }),
  lane('home', 'Maison', { todo: 1 }),
  lane(null, null, {}, 'ideas'),
  lane(null, null, { todo: 2 }, 'bugs'),
];

/** A report the reader filed, and one another account filed (an administrator reads both). */
const MINE = makeTicket({
  id: 'b1',
  title: 'Le rappel ne sonne pas',
  status: 'todo',
  position: 2,
  owner_user_id: ME,
  category_id: null,
  feedback_lane: 'bugs',
  assignee_kind: 'admin',
  assignee_user_id: null,
  effective_assignee_id: ME,
});
const THEIRS = makeTicket({
  ...MINE,
  id: 'b2',
  title: 'La carte ne charge pas',
  position: 3,
  owner_user_id: AUTHOR,
  effective_assignee_id: AUTHOR,
});
const ROWS: TicketRow[] = [
  makeTicket({ id: 'u1', title: 'Courses', status: 'todo', position: 0, owner_user_id: ME }),
  makeTicket({
    id: 'h1',
    title: 'Repeindre',
    status: 'todo',
    position: 1,
    owner_user_id: ME,
    category_id: 'home',
  }),
  MINE,
  THEIRS,
];

const boardHandlers = {
  onOpen: vi.fn(),
  onMove: vi.fn(),
  onFollowChange: vi.fn(),
  onDelete: vi.fn(),
  onAdd: vi.fn(),
};

function renderBoard(overrides: Partial<BoardProps> = {}) {
  const props: BoardProps = {
    column: (status: string) => ROWS.filter(row => row.status === status),
    countsByStatus: { ...COUNTS, todo: 4 },
    loaded: ROWS,
    total: 4,
    meId: ME,
    peers: [],
    lng: 'fr',
    lanes: LANES,
    ...boardHandlers,
    ...overrides,
  };
  return renderWithProviders(<Board {...props} />);
}

/** The reader's own categories, as a card, a panel or a form receives them. */
const OWN = [{ id: 'home', name: 'Maison' }];

const cardHandlers = {
  onOpen: vi.fn(),
  onFollowChange: vi.fn(),
  onDelete: vi.fn(),
  onStatusChange: vi.fn(),
  onAssigneeChange: vi.fn(),
  onFile: vi.fn(),
};

function renderCard(overrides: Partial<TicketCardProps> = {}) {
  const props: TicketCardProps = {
    ticket: MINE,
    loaded: [MINE],
    total: 1,
    meId: ME,
    peers: [],
    lng: 'fr',
    categories: [],
    ...cardHandlers,
    ...overrides,
  };
  return renderWithProviders(<TicketCard {...props} />);
}

const onCreate = vi.fn(async (_body: unknown) => ({ ok: true }));

function renderForm(overrides: Partial<TicketFormProps> = {}) {
  const props: TicketFormProps = {
    open: true,
    lng: 'fr',
    peers: [{ peer_id: 'peer-1', peer_display_name: 'Marie' }],
    onClose: vi.fn(),
    onCreate,
    ...overrides,
  };
  return renderWithProviders(<TicketForm {...props} />);
}

const panelHandlers = {
  onClose: vi.fn(),
  onPatch: vi.fn(async (_id: string, _body: unknown) => ({ ok: true })),
  onFile: vi.fn(),
  onComment: vi.fn(async () => ({ ok: true })),
  onRunNow: vi.fn(async () => ({ ok: true })),
  onSetAfter: vi.fn(async (_id: string, _after: readonly string[]) => ({ ok: true })),
  onDelete: vi.fn(),
};

function renderPanel(detail: TicketDetail, overrides: Partial<TicketDetailPanelProps> = {}) {
  api.detail.mockResolvedValue(detail);
  return renderWithProviders(
    <TicketDetailPanel
      ticketId={detail.ticket.id}
      meId={ME}
      peers={[]}
      lng="fr"
      {...panelHandlers}
      {...overrides}
    />
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  wide.value = true;
  useWorkboardLanesStore.setState({ collapsed: [] });
});

describe('the board', () => {
  it('draws the two built-in lanes after the reader’s own, each under its translated name', () => {
    renderBoard();

    const names = screen
      .getAllByRole('region')
      .map(region => region.getAttribute('aria-label'))
      .filter((name): name is string => name !== null && name.startsWith('workboard.lanes.label'));
    // The harness drops the values: the four lanes are told apart by their headings.
    expect(names).toHaveLength(4);
    expect(screen.getByRole('heading', { name: 'workboard.lanes.ideas' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'workboard.lanes.bugs' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Maison' })).toBeInTheDocument();
  });

  it('puts a ticket in the lane it is filed in, and nowhere else', () => {
    renderBoard();

    const cards = (testId: string) =>
      within(screen.getByTestId(testId)).queryAllByTestId('ticket-card').length;
    // Three lanes have no category: each holds its own tickets, never the others'.
    expect(cards('cell-bugs-todo')).toBe(2);
    expect(cards('cell-unfiled-todo')).toBe(1);
    expect(cards('cell-home-todo')).toBe(1);
    // An empty lane is its header alone: no cell is drawn for it.
    expect(screen.queryByTestId('cell-ideas-todo')).toBeNull();
  });

  it('says on a built-in lane’s header that the administrators read it', () => {
    renderBoard();

    for (const key of FEEDBACK_LANES) {
      expect(screen.getByTestId(`lane-holder-${key}`)).toHaveTextContent(
        'workboard.lanes.read_by_admins'
      );
    }
    expect(screen.queryByTestId('lane-holder-home')).toBeNull();
    expect(screen.queryByTestId('lane-holder-unfiled')).toBeNull();
  });

  it('creates a ticket straight into a built-in lane from its « + »', async () => {
    const { user } = renderBoard();

    const header = within(screen.getByTestId('lane-bugs'));
    await user.click(header.getByRole('button', { name: 'workboard.lanes.add_ticket' }));
    expect(boardHandlers.onAdd).toHaveBeenLastCalledWith('bugs');
  });

  it('calls the unfiled lane « to categorize » only for a reader who has a category', () => {
    const first = renderBoard();
    expect(screen.getByRole('heading', { name: 'workboard.lanes.unfiled' })).toBeInTheDocument();
    first.unmount();

    const second = renderBoard({ lanes: LANES.filter(row => row.category_id === null) });
    expect(screen.getByRole('heading', { name: 'workboard.lanes.tickets' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'workboard.lanes.unfiled' })).toBeNull();
    second.unmount();

    // Somebody else's category in sight is nowhere the reader can file.
    renderBoard({
      lanes: LANES.map(row =>
        row.category_id === 'home' ? { ...row, owner_user_id: AUTHOR } : row
      ),
    });
    expect(screen.getByRole('heading', { name: 'workboard.lanes.tickets' })).toBeInTheDocument();
  });
});

describe('the categories dialog', () => {
  const source: CategorySource = {
    own: [{ id: 'home', owner_user_id: ME, name: 'Maison', position: 0, ticket_count: 1 }],
    maxCategories: 20,
    nameMaxChars: 60,
    firstLoad: false,
    error: false,
    create: vi.fn(),
    update: vi.fn(),
    remove: vi.fn(),
  };

  it('lists the built-in lanes and offers nothing to change about them', () => {
    renderWithProviders(
      <CategoryManager
        open
        source={source}
        feedbackLanes={FEEDBACK_LANES}
        onClose={vi.fn()}
        onChanged={vi.fn()}
      />
    );

    const builtIn = within(screen.getByTestId('built-in-lanes'));
    expect(builtIn.getByText('workboard.lanes.ideas')).toBeInTheDocument();
    expect(builtIn.getByText('workboard.lanes.bugs')).toBeInTheDocument();
    expect(builtIn.getByText('workboard.categories.built_in_note')).toBeInTheDocument();
    // Neither a name to rewrite nor an action: nobody administers them.
    expect(builtIn.queryByRole('textbox')).toBeNull();
    expect(builtIn.queryByRole('button')).toBeNull();
    // The reader's own category keeps its field beside them.
    expect(screen.getByDisplayValue('Maison')).toBeInTheDocument();
  });

  it('says nothing of them on a board that carries none', () => {
    renderWithProviders(
      <CategoryManager open source={source} onClose={vi.fn()} onChanged={vi.fn()} />
    );
    expect(screen.queryByTestId('built-in-lanes')).toBeNull();
  });
});

describe('the creation form', () => {
  const laneList = () => screen.getByRole('combobox', { name: 'workboard.form.lane' });
  const holderList = () => screen.getByRole('combobox', { name: 'workboard.form.assignee' });

  it('offers the two built-in lanes beside « no category »', async () => {
    const { user } = renderForm();

    await user.click(laneList());
    // The lanes of the board, under the names the board gives them: with no
    // category of their own, what is filed nowhere is just « tickets ».
    const options = await screen.findAllByRole('option');
    expect(options.map(option => option.textContent)).toEqual([
      'workboard.lanes.tickets',
      'workboard.lanes.ideas',
      'workboard.lanes.bugs',
    ]);
  });

  it('names the unfiled lane « to categorize » once the reader has a category', async () => {
    const { user } = renderForm({ categories: [{ id: 'home', name: 'Maison' }] });

    expect(laneList()).toHaveTextContent('workboard.lanes.unfiled');
    await user.click(laneList());
    const options = await screen.findAllByRole('option');
    expect(options.map(option => option.textContent)).toEqual([
      'workboard.lanes.unfiled',
      'Maison',
      'workboard.lanes.ideas',
      'workboard.lanes.bugs',
    ]);
  });

  it('states the holder as a fact in a built-in lane, and says who will read the ticket', async () => {
    const { user } = renderForm();
    expect(screen.queryByRole('note')).toBeNull();

    await user.click(laneList());
    await user.click(await screen.findByRole('option', { name: 'workboard.lanes.bugs' }));

    expect(screen.getByRole('note')).toHaveTextContent('workboard.lanes.admins_will_read');
    // The lane decides who holds it: a fact, never a list nobody can open.
    expect(screen.getByTestId('wb-holder-fact')).toHaveTextContent('workboard.party.admin');
    expect(screen.queryByRole('combobox', { name: 'workboard.form.assignee' })).toBeNull();
    // Its author is told what becomes of it and LIA never runs it: the note
    // says the first, and neither is a choice to offer here.
    expect(screen.queryByRole('switch', { name: 'workboard.form.follow' })).toBeNull();
    expect(screen.queryByRole('combobox', { name: 'workboard.form.execution_mode' })).toBeNull();
  });

  it('sends the lane and names no holder', async () => {
    const { user } = renderForm({ initialLane: 'ideas' });

    await user.type(screen.getByLabelText('workboard.form.title'), 'Un mode sombre');
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    const body = onCreate.mock.calls[0]?.[0] as Record<string, unknown>;
    expect(body).toMatchObject({ title: 'Un mode sombre', feedback_lane: 'ideas', follow: true });
    expect(body).not.toHaveProperty('assignee');
    expect(body).not.toHaveProperty('assignee_user_id');
    expect(body).not.toHaveProperty('category_id');
  });

  it('gives the holder, the mode and the follow switch back when the lane is left', async () => {
    const { user } = renderForm({ initialLane: 'bugs' });
    expect(screen.queryByRole('combobox', { name: 'workboard.form.assignee' })).toBeNull();

    await user.click(laneList());
    await user.click(await screen.findByRole('option', { name: 'workboard.lanes.tickets' }));

    expect(holderList()).toBeEnabled();
    expect(holderList()).toHaveTextContent('workboard.party.me');
    expect(screen.queryByRole('note')).toBeNull();
    expect(screen.queryByTestId('wb-holder-fact')).toBeNull();
    expect(screen.getByRole('switch', { name: 'workboard.form.follow' })).not.toBeChecked();
    expect(
      screen.getByRole('combobox', { name: 'workboard.form.execution_mode' })
    ).toBeInTheDocument();
  });

  it('keeps what was chosen before the lane, for a ticket that leaves it', async () => {
    const { user } = renderForm();
    await user.click(screen.getByRole('switch', { name: 'workboard.form.follow' }));
    await user.click(holderList());
    await user.click(await screen.findByRole('option', { name: 'workboard.party.lia' }));

    await user.click(laneList());
    await user.click(await screen.findByRole('option', { name: 'workboard.lanes.ideas' }));
    await user.click(laneList());
    await user.click(await screen.findByRole('option', { name: 'workboard.lanes.tickets' }));

    expect(holderList()).toHaveTextContent('workboard.party.lia');
    expect(screen.getByRole('switch', { name: 'workboard.form.follow' })).toBeChecked();
  });
});

describe('a card of a built-in lane', () => {
  it('says the administration holds it — never « me »', () => {
    renderCard();

    const card = screen.getByTestId('ticket-card');
    expect(within(card).getByText('workboard.party.admin')).toBeInTheDocument();
    expect(within(card).queryByText('workboard.party.me')).toBeNull();
  });

  it('names its author to an administrator, from the names the page carries', () => {
    renderCard({ ticket: THEIRS, loaded: [THEIRS], authors: { [AUTHOR]: 'Marie Curie' } });

    const card = screen.getByTestId('ticket-card');
    expect(within(card).getByText('workboard.party.owned_by')).toBeInTheDocument();
    expect(within(card).getByText('workboard.party.admin')).toBeInTheDocument();
  });

  it('offers an administrator the column and nothing that is the author’s', () => {
    renderCard({ ticket: THEIRS, loaded: [THEIRS], authors: { [AUTHOR]: 'Marie Curie' } });

    expect(screen.getByRole('combobox', { name: 'workboard.card.column_of' })).toBeInTheDocument();
    expect(screen.queryByRole('combobox', { name: 'workboard.card.holder_of' })).toBeNull();
    expect(screen.queryByRole('combobox', { name: 'workboard.card.lane_of' })).toBeNull();
  });

  it('lets its author take it out of the lane, and offers no holder while it is in', async () => {
    const { user } = renderCard({ categories: OWN });

    // The lane decides who holds it: no list of holders the server would refuse.
    expect(screen.queryByRole('combobox', { name: 'workboard.card.holder_of' })).toBeNull();
    const lanes = screen.getByRole('combobox', { name: 'workboard.card.lane_of' });
    expect(lanes).toHaveTextContent('workboard.lanes.bugs');

    await user.click(lanes);
    await user.click(await screen.findByRole('option', { name: 'workboard.lanes.unfiled' }));
    expect(cardHandlers.onFile).toHaveBeenCalledWith(MINE, UNFILED_LANE);
  });

  it('keeps the card light for a reader with no category: the lane is the panel’s to change', () => {
    // A third list on every card of a phone, for two lanes a ticket is
    // rarely moved to: the list comes with the reader's first category.
    const plain = makeTicket({ id: 'p1', title: 'Courses', owner_user_id: ME });
    const first = renderCard({ ticket: plain, loaded: [plain] });
    expect(screen.queryByRole('combobox', { name: 'workboard.card.lane_of' })).toBeNull();
    expect(screen.getByRole('combobox', { name: 'workboard.card.holder_of' })).toBeInTheDocument();
    first.unmount();

    renderCard();
    expect(screen.queryByRole('combobox', { name: 'workboard.card.lane_of' })).toBeNull();
    expect(screen.getByRole('combobox', { name: 'workboard.card.column_of' })).toBeInTheDocument();
  });

  it('files an ordinary ticket in a built-in lane from the same list', async () => {
    const plain = makeTicket({ id: 'p1', title: 'Courses', owner_user_id: ME });
    const { user } = renderCard({ ticket: plain, loaded: [plain], categories: OWN });

    await user.click(screen.getByRole('combobox', { name: 'workboard.card.lane_of' }));
    await user.click(await screen.findByRole('option', { name: 'workboard.lanes.ideas' }));
    // The card says where, and the page asks before it writes (`WorkboardPage.test.tsx`).
    expect(cardHandlers.onFile).toHaveBeenCalledWith(plain, 'ideas');
  });
});

describe('the detail of a ticket the administration holds', () => {
  const detail = (ticket: TicketRow, extra: Partial<TicketDetail> = {}): TicketDetail => ({
    ticket,
    children: [],
    comments: [],
    events: [],
    ...extra,
  });

  it('shows an administrator the author’s words as words, never as fields', async () => {
    renderPanel(
      detail(
        { ...THEIRS, description: 'Elle reste grise.' },
        { authors: { [AUTHOR]: 'Marie Curie' } }
      )
    );

    await waitFor(() => expect(screen.getByText('Elle reste grise.')).toBeInTheDocument());
    expect(screen.getByText('workboard.detail.read_only_admin')).toBeInTheDocument();
    // The author's words are theirs alone: no title field, no description field.
    expect(screen.queryByLabelText('workboard.form.title')).toBeNull();
    expect(screen.queryByLabelText('workboard.form.description')).toBeNull();
    expect(screen.queryByRole('button', { name: 'workboard.card.delete' })).toBeNull();
  });

  it('gives an administrator a holder’s controls: the column, the priority, the dates', async () => {
    renderPanel(detail(THEIRS, { authors: { [AUTHOR]: 'Marie Curie' } }));

    expect(await screen.findByRole('combobox', { name: 'workboard.form.status' })).toBeEnabled();
    expect(screen.getByRole('combobox', { name: 'workboard.form.priority' })).toBeEnabled();
    expect(screen.getByLabelText('workboard.form.due_at')).toBeEnabled();
    // LIA never runs such a ticket: there is no mode to choose.
    expect(screen.queryByRole('combobox', { name: 'workboard.form.execution_mode' })).toBeNull();
  });

  it('keeps the mode on an ordinary ticket', async () => {
    renderPanel(detail(makeTicket({ id: 'p1', title: 'Courses', owner_user_id: ME })));

    expect(
      await screen.findByRole('combobox', { name: 'workboard.form.execution_mode' })
    ).toBeInTheDocument();
  });

  it('tells an administrator that the follow switch is the whole administration’s', async () => {
    // One flag for every administrator: whoever switches it off silences them
    // all, and a switch that looks personal would never say so.
    renderPanel(
      detail({ ...THEIRS, follow_assignee: true }, { authors: { [AUTHOR]: 'Marie Curie' } })
    );

    const follow = await screen.findByRole('switch', { name: 'workboard.form.follow' });
    expect(follow).toBeChecked();
    expect(follow).toHaveAccessibleDescription('workboard.form.follow_shared');
  });

  it('says nothing of the kind to its author, whose switch is their own', async () => {
    renderPanel(detail({ ...MINE, follow_owner: true }));

    const follow = await screen.findByRole('switch', { name: 'workboard.form.follow' });
    expect(follow).toBeChecked();
    expect(follow).not.toHaveAccessibleDescription();
    expect(screen.queryByText('workboard.form.follow_shared')).toBeNull();
  });

  it('says nothing of the kind to a connection who holds somebody’s ticket', async () => {
    const held = makeTicket({
      id: 'p2',
      title: 'Courses',
      owner_user_id: AUTHOR,
      assignee_user_id: ME,
      effective_assignee_id: ME,
    });
    renderPanel(detail(held));

    const follow = await screen.findByRole('switch', { name: 'workboard.form.follow' });
    expect(follow).not.toHaveAccessibleDescription();
    expect(screen.queryByText('workboard.form.follow_shared')).toBeNull();
  });

  it('states the holder and the lane to an administrator as facts, with nothing to hand back', async () => {
    renderPanel(detail(THEIRS, { authors: { [AUTHOR]: 'Marie Curie' } }));

    expect(await screen.findByTestId('wb-holder-fact')).toHaveTextContent('workboard.party.admin');
    expect(screen.getByTestId('category-badge')).toHaveTextContent('workboard.lanes.bugs');
    // The administration hands nothing back: the ticket leaves when its author takes it out.
    expect(screen.queryByRole('button', { name: 'workboard.form.hand_back' })).toBeNull();
    expect(screen.queryByRole('combobox', { name: 'workboard.form.lane' })).toBeNull();
  });

  it('states the holder to its author as a fact, why, and the way out of the lane', async () => {
    const { user } = renderPanel(detail(MINE));

    expect(await screen.findByTestId('wb-holder-fact')).toHaveTextContent('workboard.party.admin');
    // A fact, never a list nobody can open.
    expect(screen.queryByRole('combobox', { name: 'workboard.form.assignee' })).toBeNull();
    expect(screen.getByText('workboard.lanes.holder_fixed')).toBeInTheDocument();
    expect(screen.getByText('workboard.lanes.admins_will_read')).toBeInTheDocument();

    await user.click(screen.getByRole('combobox', { name: 'workboard.form.lane' }));
    await user.click(await screen.findByRole('option', { name: 'workboard.lanes.tickets' }));
    expect(panelHandlers.onFile).toHaveBeenCalledWith(MINE, UNFILED_LANE);
    // Where a ticket is filed goes through ONE door: never a patch beside it.
    expect(panelHandlers.onPatch).not.toHaveBeenCalled();
  });

  it('names who handed it to the administration in its history', async () => {
    renderPanel(
      detail(MINE, {
        events: [
          {
            id: 'e1',
            actor_kind: 'user',
            actor_user_id: ME,
            kind: 'assigned',
            payload: { from_kind: 'human', from_user: null, to_kind: 'admin', to_user: null },
            created_at: '2026-12-24T10:00:00Z',
          },
        ],
      })
    );

    const entry = (await screen.findByText('workboard.events.assigned')).closest('li');
    // « held by: me → the administration », in the entry itself.
    expect(entry).toHaveTextContent('workboard.party.me');
    expect(entry).toHaveTextContent('workboard.party.admin');
  });

  it('reads a ticket taken out of the lane as back with its owner', async () => {
    renderPanel(
      detail(makeTicket({ id: 'b1', title: 'Le rappel ne sonne pas', owner_user_id: ME }), {
        events: [
          {
            id: 'e2',
            actor_kind: 'user',
            actor_user_id: ME,
            kind: 'assigned',
            payload: { from_kind: 'admin', from_user: null, to_kind: 'human', to_user: null },
            created_at: '2026-12-24T11:00:00Z',
          },
        ],
      })
    );

    expect(await screen.findByText('workboard.events.returned')).toBeInTheDocument();
  });
});
