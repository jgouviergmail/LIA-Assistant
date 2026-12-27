/**
 * A workboard the mocks keep in memory, answering like the service (ADR-276).
 *
 * Shared by the journeys of the board in lanes: a fixture mirrors what the
 * SERVER sends, and two copies of it would drift from the server one at a
 * time. The oracle of every journey is what is ASKED of this world — its
 * `moves`, `patches`, `creations`, `reads` — never what a component holds.
 */
import type { Page, Route } from '@playwright/test';

import type { MockRoute } from './api-mock';

/** The id the auth fixture signs in with. */
export const ME = '00000000-0000-4000-8000-000000000001';
export const MARIE = '00000000-0000-4000-8000-0000000000a1';
export const HOME = '11111111-1111-4111-8111-111111111111';
export const WORK = '22222222-2222-4222-8222-222222222222';
export const SITE = '33333333-3333-4333-8333-333333333333';

export const CARD = '[data-testid="ticket-card"]';
export const STATUSES = [
  'idea',
  'todo',
  'in_progress',
  'waiting',
  'confirming',
  'validating',
  'done',
];

export interface Ticket {
  id: string;
  owner_user_id: string;
  title: string;
  status: string;
  position: number;
  category_id: string | null;
  /** The built-in lane it is filed in; the administration then holds it. */
  feedback_lane: string | null;
  [field: string]: unknown;
}

export interface Category {
  id: string;
  owner_user_id: string;
  name: string;
  position: number;
}

export function ticket(index: number, over: Partial<Ticket>): Ticket {
  return {
    id: `8f0e1d2c-1111-4000-8000-${String(index).padStart(12, '0')}`,
    owner_user_id: ME,
    parent_id: null,
    category_id: null,
    feedback_lane: null,
    title: `Ticket ${index}`,
    description: null,
    status: 'todo',
    priority: 'medium',
    start_at: null,
    due_at: null,
    assignee_kind: 'human',
    assignee_user_id: null,
    effective_assignee_id: ME,
    position: 0,
    follow_owner: false,
    follow_assignee: false,
    created_by: 'user',
    execution_mode: 'react',
    status_changed_at: '2026-11-10T10:00:00Z',
    run_count: 0,
    run_claimed_at: null,
    last_run_at: null,
    last_run_outcome: null,
    last_run_error: null,
    last_run_tokens_in: null,
    last_run_tokens_out: null,
    last_run_tokens_cache: null,
    last_run_google_requests: null,
    last_run_cost_eur: null,
    total_tokens_in: 0,
    total_tokens_out: 0,
    total_tokens_cache: 0,
    total_google_requests: 0,
    total_cost_eur: 0,
    created_at: '2026-11-10T10:00:00Z',
    updated_at: '2026-11-10T10:00:00Z',
    ...over,
  };
}

/** The board's two built-in lanes, in board order. */
export const FEEDBACK_LANES = ['ideas', 'bugs'];

/**
 * The lanes of a board whose tickets are all filed nowhere, as the server
 * sends them: what is filed nowhere, then the two built-in lanes — never an
 * empty list, on any board.
 *
 * @param counts - The board's exact count per column.
 * @returns The three lanes, the built-in two holding nothing.
 */
export function lanesOfPlainBoard(counts: Record<string, number>) {
  const none = Object.fromEntries(Object.keys(counts).map(status => [status, 0]));
  return [
    {
      category_id: null,
      name: null,
      owner_user_id: null,
      feedback_lane: null,
      counts_by_status: counts,
    },
    ...FEEDBACK_LANES.map(lane => ({
      category_id: null,
      name: null,
      owner_user_id: null,
      feedback_lane: lane,
      counts_by_status: none,
    })),
  ];
}

/**
 * Let the keyboard sensor hear the next key.
 *
 * dnd-kit picks a card up on « Space » and attaches the listener for the keys
 * that follow ONE TASK LATER. A key sent before that task ran is lost, and the
 * card stays where it was — a race a hand never wins and a script sometimes
 * does. A timer queued now runs after the sensor's own, queued at the pick-up.
 */
export async function sensorListening(page: Page) {
  await page.evaluate(() => new Promise<void>(resolve => setTimeout(resolve, 0)));
}

/** What a world knows beyond its tickets and its categories. */
export interface BoardWorldOptions {
  /**
   * Names the page carries for an ADMINISTRATOR, by account id: whose ticket
   * each one the administration holds is. The server sends none to anybody else.
   */
  authors?: Record<string, string>;
}

/**
 * A board the mocks keep in memory, answering like the service: one order per
 * column, exact counts per lane, a deleted category releasing its tickets —
 * and, as on every board, the two built-in lanes after the categories, whose
 * tickets the administration holds.
 */
export function boardWorld(
  tickets: Ticket[],
  categories: Category[],
  options: BoardWorldOptions = {}
) {
  const world = {
    tickets,
    categories,
    /** Every body asked of `POST /tickets`, in order. */
    creations: [] as Record<string, unknown>[],
    /** Every body asked of `POST /tickets/{id}/move`, in order. */
    moves: [] as Record<string, unknown>[],
    /** Every body asked of `PATCH /tickets/{id}`. */
    patches: [] as Record<string, unknown>[],
    /** Every write asked of the categories, as `METHOD body-or-id`. */
    categoryWrites: [] as { method: string; id?: string; body?: Record<string, unknown> }[],
    /** The query of every `GET /tickets`, in order — what the filters asked for. */
    reads: [] as string[],
    /** How many times the whole board's figures were asked for. */
    summaryReads: 0,
  };

  const column = (status: string) =>
    world.tickets.filter(row => row.status === status).sort((a, b) => a.position - b.position);
  const visibleCategories = () =>
    [...world.categories].sort(
      (a, b) =>
        Number(a.owner_user_id !== ME) - Number(b.owner_user_id !== ME) || a.position - b.position
    );
  const countsOf = (rows: Ticket[]) => {
    const counts: Record<string, number> = {};
    for (const status of STATUSES) counts[status] = 0;
    for (const row of rows) counts[row.status] += 1;
    return counts;
  };
  const boardPage = () => ({
    tickets: STATUSES.flatMap(column),
    total: world.tickets.length,
    counts_by_status: countsOf(world.tickets),
    // Never empty: what is filed nowhere, the categories, then the two
    // built-in lanes — the same on every board.
    lanes: [
      {
        category_id: null,
        name: null,
        owner_user_id: null,
        feedback_lane: null,
        counts_by_status: countsOf(
          world.tickets.filter(row => row.category_id === null && row.feedback_lane === null)
        ),
      },
      ...visibleCategories().map(category => ({
        category_id: category.id,
        name: category.name,
        owner_user_id: category.owner_user_id,
        feedback_lane: null,
        counts_by_status: countsOf(world.tickets.filter(row => row.category_id === category.id)),
      })),
      ...FEEDBACK_LANES.map(lane => ({
        category_id: null,
        name: null,
        owner_user_id: null,
        feedback_lane: lane,
        counts_by_status: countsOf(world.tickets.filter(row => row.feedback_lane === lane)),
      })),
    ],
    authors: options.authors ?? {},
  });
  const renumber = (status: string, rows: Ticket[]) =>
    rows.forEach((row, index) => {
      row.status = status;
      row.position = index;
    });
  /** Who holds a ticket once it is filed: a built-in lane decides it. */
  const hold = (row: Ticket, lane: string | null) => {
    if ((lane === null) === (row.feedback_lane === null)) return;
    row.assignee_kind = lane === null ? 'human' : 'admin';
    row.assignee_user_id = null;
    row.effective_assignee_id = row.owner_user_id;
    // The administration follows what it is handed; nobody inherits its subscription.
    row.follow_assignee = lane !== null;
    // Whoever files in a built-in lane is told what becomes of it.
    if (lane !== null) row.follow_owner = true;
  };
  const file = (row: Ticket, body: Record<string, unknown>) => {
    if (typeof body.feedback_lane === 'string') {
      hold(row, body.feedback_lane);
      row.category_id = null;
      row.feedback_lane = body.feedback_lane;
    } else if (body.clear_category === true || typeof body.category_id === 'string') {
      hold(row, null);
      row.feedback_lane = null;
      row.category_id = typeof body.category_id === 'string' ? body.category_id : null;
    }
  };
  const json = (route: Route, body: unknown, status = 200) =>
    route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
  const idOf = (route: Route, tail = '') => {
    const match = new RegExp(`/([0-9a-f-]{36})${tail}$`).exec(
      new URL(route.request().url()).pathname
    );
    return match ? match[1] : '';
  };

  const routes: MockRoute[] = [
    { url: '**/api/v1/notifications/hub-counts', json: { workboard: 0 } },
    {
      url: '**/api/v1/peers/connections',
      json: [
        {
          id: '00000000-0000-4000-8000-0000000000c1',
          peer_id: MARIE,
          peer_display_name: 'Marie',
          peer_email_hint: 'm***@example.org',
          peer_email: null,
          status: 'accepted',
          direction: 'outgoing',
          requested_at: '2026-11-01T10:00:00Z',
          responded_at: '2026-11-01T11:00:00Z',
          context_message: null,
          my_shares: [],
          their_shares: [],
        },
      ],
    },
    {
      url: /\/api\/v1\/workboard\/tickets(\?.*)?$/,
      method: 'GET',
      handler: route => {
        world.reads.push(new URL(route.request().url()).search);
        return json(route, boardPage());
      },
    },
    {
      // The whole board at a glance: aggregates over every ticket, whatever
      // the filters of the page under it.
      url: /\/api\/v1\/workboard\/summary$/,
      method: 'GET',
      handler: route => {
        world.summaryReads += 1;
        const whole = boardPage();
        return json(route, {
          total: whole.total,
          counts_by_status: whole.counts_by_status,
          overdue: 0,
          held_by_lia: 0,
          held_by_me: world.tickets.filter(row => row.effective_assignee_id === ME).length,
          needs_me: 0,
          owned: world.tickets.filter(row => row.owner_user_id === ME).length,
          max_tickets: 200,
          max_runs_per_ticket: 10,
          runs_total: 0,
          tokens_in: 0,
          tokens_out: 0,
          tokens_cache: 0,
          google_requests: 0,
          cost_eur: 0,
          lanes: whole.lanes,
        });
      },
    },
    {
      url: /\/api\/v1\/workboard\/tickets\/[0-9a-f-]{36}\/move$/,
      method: 'POST',
      handler: route => {
        const body = route.request().postDataJSON() as Record<string, unknown>;
        world.moves.push(body);
        const row = world.tickets.find(candidate => candidate.id === idOf(route, '/move'));
        if (!row) return json(route, { detail: 'workboard_not_found' }, 404);
        const from = row.status;
        const target = column(String(body.status)).filter(other => other.id !== row.id);
        target.splice(Number(body.position), 0, row);
        row.status = String(body.status);
        renumber(row.status, target);
        if (from !== row.status) renumber(from, column(from));
        file(row, body);
        return json(route, row);
      },
    },
    {
      url: /\/api\/v1\/workboard\/tickets\/[0-9a-f-]{36}$/,
      method: 'PATCH',
      handler: route => {
        const body = route.request().postDataJSON() as Record<string, unknown>;
        world.patches.push(body);
        const row = world.tickets.find(candidate => candidate.id === idOf(route));
        if (!row) return json(route, { detail: 'workboard_not_found' }, 404);
        file(row, body);
        return json(route, row);
      },
    },
    {
      url: /\/api\/v1\/workboard\/tickets$/,
      method: 'POST',
      handler: route => {
        const body = route.request().postDataJSON() as Record<string, unknown>;
        world.creations.push(body);
        const status = typeof body.status === 'string' ? body.status : 'todo';
        const created = ticket(900 + world.creations.length, {
          title: String(body.title),
          status,
          position: column(status).length,
          follow_owner: body.follow === true,
        });
        file(created, body);
        world.tickets.push(created);
        return json(route, created, 201);
      },
    },
    {
      url: /\/api\/v1\/workboard\/tickets\/[0-9a-f-]{36}$/,
      method: 'GET',
      handler: route =>
        json(route, {
          ticket: world.tickets.find(candidate => candidate.id === idOf(route)),
          children: [],
          comments: [],
          events: [],
          authors: options.authors ?? {},
        }),
    },
    {
      url: /\/api\/v1\/workboard\/categories$/,
      method: 'GET',
      handler: route =>
        json(route, {
          categories: visibleCategories().map(category => ({
            ...category,
            ticket_count: world.tickets.filter(row => row.category_id === category.id).length,
          })),
          max_categories: 20,
          name_max_chars: 40,
        }),
    },
    {
      url: /\/api\/v1\/workboard\/categories$/,
      method: 'POST',
      handler: route => {
        const body = route.request().postDataJSON() as Record<string, unknown>;
        world.categoryWrites.push({ method: 'POST', body });
        const created: Category = {
          id: `44444444-4444-4444-8444-${String(world.categories.length).padStart(12, '0')}`,
          owner_user_id: ME,
          name: String(body.name),
          position: world.categories.filter(category => category.owner_user_id === ME).length,
        };
        world.categories.push(created);
        return json(route, { ...created, ticket_count: 0 }, 201);
      },
    },
    {
      url: /\/api\/v1\/workboard\/categories\/[0-9a-f-]{36}$/,
      method: 'PATCH',
      handler: route => {
        const body = route.request().postDataJSON() as Record<string, unknown>;
        const id = idOf(route);
        world.categoryWrites.push({ method: 'PATCH', id, body });
        const mine = world.categories
          .filter(category => category.owner_user_id === ME)
          .sort((a, b) => a.position - b.position);
        const moved = mine.find(category => category.id === id);
        if (!moved) return json(route, { detail: 'not_found' }, 404);
        if (typeof body.name === 'string') moved.name = body.name;
        if (typeof body.position === 'number') {
          const rest = mine.filter(category => category.id !== id);
          rest.splice(body.position, 0, moved);
          rest.forEach((category, index) => (category.position = index));
        }
        return json(route, { ...moved, ticket_count: 0 });
      },
    },
    {
      url: /\/api\/v1\/workboard\/categories\/[0-9a-f-]{36}$/,
      method: 'DELETE',
      handler: route => {
        const id = idOf(route);
        world.categoryWrites.push({ method: 'DELETE', id });
        const released = world.tickets.filter(row => row.category_id === id);
        released.forEach(row => (row.category_id = null));
        world.categories = world.categories.filter(category => category.id !== id);
        world.categories
          .filter(category => category.owner_user_id === ME)
          .sort((a, b) => a.position - b.position)
          .forEach((category, index) => (category.position = index));
        return json(route, { released: released.length });
      },
    },
  ];
  return { world, routes };
}
