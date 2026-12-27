/**
 * Creating a ticket: what the form actually sends.
 *
 * The assignee field carries three different things through one list —
 * the two keywords the API understands (`me`, `lia`) and a connected peer's
 * ID — and sending the wrong shape is refused server-side with a code the
 * person would read as a bug. The other rules pinned here: an empty title is
 * guarded by the HANDLER (never by `disabled` on a focused control), and a
 * dismissed form does not keep the previous draft.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';

import {
  act,
  fireEvent,
  renderWithProviders,
  screen,
  waitFor,
  within,
} from '@/__tests__/test-utils';
import { makeTicket } from '@/__tests__/factories';
import { TicketForm, type TicketFormProps } from '@/components/workboard/TicketForm';
import type { BoardPage, CategoryRow, TicketCreateBody, TicketRow } from '@/types/workboard';

const onCreate = vi.fn(async (_body: TicketCreateBody) => ({ ok: true }));
const onClose = vi.fn();

// The order's search asks the board's own endpoint; nothing is asked before
// the person typed, and the answer is whatever the test hands over.
const search = vi.hoisted(() => ({ found: [] as unknown[], enabled: false }));
vi.mock('@/hooks/useApiQuery', () => ({
  useApiQuery: (_endpoint: string, options: { enabled?: boolean }) => {
    search.enabled = !!options.enabled;
    const page = {
      tickets: search.found,
      total: search.found.length,
      counts_by_status: {},
      lanes: [],
    };
    return { data: options.enabled ? (page as BoardPage) : undefined, loading: false, error: null };
  },
}));

const PEERS = [{ peer_id: 'peer-1', peer_display_name: 'Marie' }];

const CATEGORIES: CategoryRow[] = [
  { id: 'home', owner_user_id: 'me', name: 'Maison', position: 0, ticket_count: 2 },
  { id: 'work', owner_user_id: 'me', name: 'Travail', position: 1, ticket_count: 0 },
];

function render(open = true, extra: Partial<TicketFormProps> = {}) {
  return renderWithProviders(
    <TicketForm
      open={open}
      lng="fr"
      peers={PEERS}
      onClose={onClose}
      onCreate={onCreate}
      {...extra}
    />
  );
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe('what it sends', () => {
  it('sends the keyword for me, and never an id', async () => {
    const { user } = render();
    await user.type(screen.getByLabelText('workboard.form.title'), 'Réserver la salle');
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    expect(onCreate).toHaveBeenCalledWith(
      expect.objectContaining({ title: 'Réserver la salle', assignee: 'me' })
    );
    expect(onCreate.mock.calls[0][0]).not.toHaveProperty('assignee_user_id');
  });

  it("stores a due DATE as the end of that day, in the reader's own zone", async () => {
    // Measured before this: `new Date('2026-09-15').toISOString()` is midnight
    // UTC, so the ticket was overdue at midday on its own due date, and a
    // reader west of Greenwich saw the day BEFORE the one they picked.
    const { user } = render();
    await user.type(screen.getByLabelText('workboard.form.title'), 'Réserver la salle');
    await user.type(screen.getByLabelText('workboard.form.due_at'), '2026-09-15');
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    const stored = onCreate.mock.calls[0][0].due_at as string;
    const instant = new Date(stored);
    // The day the person picked, read back the way the card reads it.
    expect(new Intl.DateTimeFormat('en-CA', { dateStyle: 'short' }).format(instant)).toBe(
      '2026-09-15'
    );
    // And still in the future at midday on that day.
    expect(instant.getTime()).toBeGreaterThan(new Date('2026-09-15T12:00:00').getTime());
  });

  it('sends no deadline at all when the field is left empty', async () => {
    const { user } = render();
    await user.type(screen.getByLabelText('workboard.form.title'), 'Sans échéance');
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    expect(onCreate.mock.calls[0][0].due_at).toBeNull();
  });

  it('sends the keyword for LIA', async () => {
    const { user } = render();
    await user.type(screen.getByLabelText('workboard.form.title'), 'Chercher un traiteur');
    await user.click(screen.getByRole('combobox', { name: 'workboard.form.assignee' }));
    await user.click(await screen.findByRole('option', { name: 'workboard.party.lia' }));
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    expect(onCreate).toHaveBeenCalledWith(expect.objectContaining({ assignee: 'lia' }));
  });

  it("sends a peer as an ID, because a peer's name is not a keyword", async () => {
    const { user } = render();
    await user.type(screen.getByLabelText('workboard.form.title'), 'Relire le devis');
    await user.click(screen.getByRole('combobox', { name: 'workboard.form.assignee' }));
    await user.click(await screen.findByRole('option', { name: 'Marie' }));
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    const body = onCreate.mock.calls[0][0];
    expect(body).toMatchObject({ assignee_user_id: 'peer-1' });
    expect(body).not.toHaveProperty('assignee');
  });

  it('trims the title and sends no description rather than an empty one', async () => {
    const { user } = render();
    await user.type(screen.getByLabelText('workboard.form.title'), '   Titre   ');
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    expect(onCreate).toHaveBeenCalledWith(
      expect.objectContaining({ title: 'Titre', description: null })
    );
  });

  it('carries the follow flag the person chose', async () => {
    const { user } = render();
    await user.type(screen.getByLabelText('workboard.form.title'), 'X');
    await user.click(screen.getByRole('switch', { name: 'workboard.form.follow' }));
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    expect(onCreate).toHaveBeenCalledWith(expect.objectContaining({ follow: true }));
  });
});

describe('the contract « Terminé quand… »', () => {
  // Lot 29b: written with the ticket, so LIA's very first run is checked.
  const LIMITS = { maxChars: 1500, maxCriteria: 10, maxPasses: 2 };

  it('carries the points the person wrote, and never closes on its own unless asked', async () => {
    const { user } = render();
    await user.type(screen.getByLabelText('workboard.form.title'), 'Préparer le dîner');
    await user.type(screen.getByLabelText('workboard.contract.title'), 'La salle est réservée');
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    expect(onCreate).toHaveBeenCalledWith(
      expect.objectContaining({ done_when: 'La salle est réservée', close_when_met: false })
    );
  });

  it('carries the choice to close the ticket once every point is met', async () => {
    const { user } = render();
    await user.type(screen.getByLabelText('workboard.form.title'), 'Préparer le dîner');
    await user.type(screen.getByLabelText('workboard.contract.title'), 'La salle est réservée');
    await user.click(screen.getByRole('switch', { name: 'workboard.contract.close_when_met' }));
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    expect(onCreate).toHaveBeenCalledWith(expect.objectContaining({ close_when_met: true }));
  });

  it('asks whether to close only once there is a contract to keep', async () => {
    const { user } = render();

    expect(screen.queryByRole('switch', { name: 'workboard.contract.close_when_met' })).toBeNull();
    await user.type(screen.getByLabelText('workboard.contract.title'), 'x');
    expect(
      screen.getByRole('switch', { name: 'workboard.contract.close_when_met' })
    ).toBeInTheDocument();
  });

  it('sends no contract at all for a field left blank', async () => {
    const { user } = render();
    await user.type(screen.getByLabelText('workboard.form.title'), 'Préparer le dîner');
    await user.type(screen.getByLabelText('workboard.contract.title'), '   ');
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    const sent = onCreate.mock.calls[0][0];
    expect(sent).not.toHaveProperty('done_when');
    expect(sent).not.toHaveProperty('close_when_met');
  });

  it('states the bound it is held to, and stops typing at it', () => {
    render(true, { contractLimits: LIMITS });

    const field = screen.getByLabelText('workboard.contract.title');
    expect(field).toHaveAttribute('maxlength', '1500');
    expect(field).toHaveAccessibleDescription('workboard.contract.hint');
  });
});

describe('the tickets it comes after', () => {
  // Lot 29: the order is written WITH the ticket. Set by a second request, a
  // ticket handed to LIA could be taken before it was told what it waits for.
  const mine = (over: Partial<TicketRow>): TicketRow =>
    makeTicket({ owner_user_id: 'me', ...over });

  async function choose(user: ReturnType<typeof render>['user'], words: string) {
    await user.type(screen.getByRole('searchbox', { name: 'workboard.order.search' }), words);
    await waitFor(() => expect(search.enabled).toBe(true));
    const results = within(screen.getByRole('list', { name: 'workboard.order.results' }));
    await user.click(results.getAllByRole('button', { name: 'workboard.order.add' })[0]);
  }

  beforeEach(() => {
    search.found = [];
    search.enabled = false;
  });

  it('creates the ticket already after the ones the person chose', async () => {
    search.found = [mine({ id: 'venue', title: 'Book the venue' })];
    const { user } = render(true, { meId: 'me' });
    await user.type(screen.getByLabelText('workboard.form.title'), 'Send the invitations');

    await choose(user, 'ven');
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    expect(onCreate).toHaveBeenCalledWith(expect.objectContaining({ after: ['venue'] }));
  });

  it('shows what was chosen, and lets the person take it back before creating', async () => {
    search.found = [mine({ id: 'venue', title: 'Book the venue' })];
    const { user } = render(true, { meId: 'me' });
    await user.type(screen.getByLabelText('workboard.form.title'), 'Send the invitations');
    await choose(user, 'ven');

    const chosen = within(screen.getByRole('list', { name: 'workboard.order.after' }));
    expect(chosen.getByText('Book the venue')).toBeInTheDocument();
    await user.click(chosen.getByRole('button', { name: 'workboard.order.remove' }));
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    expect(onCreate.mock.calls[0][0]).not.toHaveProperty('after');
  });

  it('sends no order at all for a ticket that follows none', async () => {
    const { user } = render(true, { meId: 'me' });
    await user.type(screen.getByLabelText('workboard.form.title'), 'Alone');
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    expect(onCreate.mock.calls[0][0]).not.toHaveProperty('after');
  });

  it('states the cap instead of a search once it is reached', async () => {
    search.found = [mine({ id: 'venue', title: 'Book the venue' })];
    const { user } = render(true, { meId: 'me', maxAfter: 1 });
    await choose(user, 'ven');

    expect(screen.queryByRole('searchbox', { name: 'workboard.order.search' })).toBeNull();
    expect(screen.getByText('workboard.order.full')).toBeInTheDocument();
  });

  it('starts the next ticket with no order once this one is created', async () => {
    search.found = [mine({ id: 'venue', title: 'Book the venue' })];
    const { user } = render(true, { meId: 'me' });
    await user.type(screen.getByLabelText('workboard.form.title'), 'Send the invitations');
    await choose(user, 'ven');
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    await waitFor(() =>
      expect(screen.queryByRole('list', { name: 'workboard.order.after' })).toBeNull()
    );
  });
});

describe('what it refuses to send', () => {
  it('claims a submission synchronously and keeps the form while it is pending', async () => {
    let finish: (result: { ok: boolean }) => void = () => undefined;
    onCreate.mockImplementationOnce(
      () =>
        new Promise(resolve => {
          finish = resolve;
        })
    );
    const { user } = render();
    await user.type(screen.getByLabelText('workboard.form.title'), 'Call Ana');
    const button = screen.getByRole('button', { name: 'workboard.actions.create' });
    act(() => {
      fireEvent.click(button);
      fireEvent.click(button);
    });
    expect(onCreate).toHaveBeenCalledOnce();
    await user.click(screen.getByRole('button', { name: 'workboard.actions.cancel' }));
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByLabelText('workboard.form.title')).toHaveValue('Call Ana');
    await act(async () => finish({ ok: false }));
    expect(screen.getByLabelText('workboard.form.title')).toHaveValue('Call Ana');
    await user.click(button);
    expect(onCreate).toHaveBeenCalledTimes(2);
  });
  it('sends nothing at all without a title, and keeps the button focusable', async () => {
    // The guard is in the HANDLER: `disabled` on a focused control blurs it and
    // drops the keyboard user back on `<body>`.
    const { user } = render();
    const submit = screen.getByRole('button', { name: 'workboard.actions.create' });

    await user.click(submit);

    expect(onCreate).not.toHaveBeenCalled();
    expect(submit).toHaveAttribute('aria-disabled', 'true');
    expect(submit).not.toBeDisabled();
  });

  it('sends nothing for a title made only of spaces', async () => {
    const { user } = render();
    await user.type(screen.getByLabelText('workboard.form.title'), '    ');
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    expect(onCreate).not.toHaveBeenCalled();
  });
});

describe('closing it', () => {
  it('clears the draft, so the next ticket starts empty', async () => {
    const { user } = render();
    await user.type(screen.getByLabelText('workboard.form.title'), 'Un brouillon');
    await user.click(screen.getByRole('button', { name: 'workboard.actions.cancel' }));

    expect(onClose).toHaveBeenCalled();
    expect(screen.getByLabelText('workboard.form.title')).toHaveValue('');
  });
});

describe('the category it is filed under', () => {
  const category = () => screen.queryByRole('combobox', { name: 'workboard.form.lane' });

  it('asks the lane of a reader who has no category, and files nowhere unless told', async () => {
    const { user } = render();
    // The two built-in lanes are on every board: there is always a choice.
    expect(category()).toBeInTheDocument();

    await user.type(screen.getByLabelText('workboard.form.title'), 'Sans couloir');
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    expect(onCreate.mock.calls[0][0]).not.toHaveProperty('category_id');
    expect(onCreate.mock.calls[0][0]).not.toHaveProperty('feedback_lane');
  });

  it('files the ticket under the category chosen', async () => {
    const { user } = render(true, { categories: CATEGORIES });

    await user.type(screen.getByLabelText('workboard.form.title'), 'Repeindre');
    await user.click(screen.getByRole('combobox', { name: 'workboard.form.lane' }));
    await user.click(await screen.findByRole('option', { name: 'Travail' }));
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    expect(onCreate).toHaveBeenCalledWith(expect.objectContaining({ category_id: 'work' }));
  });

  it('starts in the lane the form was opened from', async () => {
    const { user } = render(true, { categories: CATEGORIES, initialLane: 'home' });

    expect(category()).toHaveTextContent('Maison');
    await user.type(screen.getByLabelText('workboard.form.title'), 'Repeindre');
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    expect(onCreate).toHaveBeenCalledWith(expect.objectContaining({ category_id: 'home' }));
  });

  it('sends no category for a ticket left unfiled', async () => {
    const { user } = render(true, { categories: CATEGORIES });

    expect(category()).toHaveTextContent('workboard.lanes.unfiled');
    await user.type(screen.getByLabelText('workboard.form.title'), 'Plus tard');
    await user.click(screen.getByRole('button', { name: 'workboard.actions.create' }));

    expect(onCreate.mock.calls[0][0]).not.toHaveProperty('category_id');
  });
});
