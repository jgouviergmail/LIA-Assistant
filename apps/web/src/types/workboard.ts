/**
 * The workboard as the API speaks it (ADR-276).
 *
 * A mirror of `apps/api/src/domains/workboard/schemas.py`, field for field. The
 * two ordered vocabularies below are the ONE place the frontend spells the
 * columns and the priorities, and they are held to the backend enums by
 * `apps/api/tests/unit/domains/workboard/test_frontend_vocabulary_sync.py` —
 * a second ordering written by hand is how a column ends up in the wrong place
 * on one surface only.
 */

import type { ExecutionMode } from '@/lib/execution-mode';

/**
 * The seven columns, in board order.
 *
 * The order IS the board's left-to-right order (`STATUS_ORDER` backend side,
 * itself derived from the enum): a column list written a second time somewhere
 * else is a list that will disagree.
 */
export const TICKET_STATUSES = [
  'idea',
  'todo',
  'in_progress',
  'waiting',
  'confirming',
  'validating',
  'done',
] as const;

/** Columns the board draws only while they hold a ticket. */
export const CONDITIONAL_STATUSES: ReadonlySet<string> = new Set(['confirming']);

/**
 * How LIA executes a ticket nobody is watching.
 *
 * The TICKET's choice, never the chat header's menu: the loop is the default
 * because a ticket is a multi-step task with nobody there to steer a plan, and
 * the person may change it at any point of the ticket's life — the next run
 * reads what it says.
 */
// One vocabulary for the chat, the tickets and the routines (ADR-390: « auto » too).
export { EXECUTION_MODES, type ExecutionMode } from '@/lib/execution-mode';

export type TicketStatus = (typeof TICKET_STATUSES)[number];

/** The four priority levels, weakest first. */
export const TICKET_PRIORITIES = ['low', 'medium', 'high', 'urgent'] as const;

export type TicketPriority = (typeof TICKET_PRIORITIES)[number];

/**
 * Columns a ticket is no longer worked in.
 *
 * Mirrors `CLOSED_STATUSES`: the « hide closed older than N days » filter and
 * the retention sweep both read it, so the two sides must agree on which
 * columns end a ticket's life. One, since « Annulé » was dropped (lot 8) —
 * what was cancelled is finished, and the history says why.
 */
export const CLOSED_STATUSES: readonly TicketStatus[] = ['done'];

/**
 * The board's two built-in lanes, in board order (mirrors `FeedbackLane`). A
 * ticket filed in one is held by the administration; the locales name them.
 */
export const FEEDBACK_LANES = ['ideas', 'bugs'] as const;

export type FeedbackLane = (typeof FEEDBACK_LANES)[number];

/**
 * Who holds a ticket: a person, LIA running it out of turn, or the
 * administration — a role, held with every administrator of the instance.
 */
export type AssigneeKind = 'human' | 'lia' | 'admin';

/**
 * Who wrote a row: the account, LIA, the connected peer, or an administrator
 * acting on a ticket the administration holds.
 */
export type ActorKind = 'user' | 'lia' | 'peer' | 'admin';

/** How a run ended, as the ticket records it. */
export type RunOutcome =
  'success' | 'waiting' | 'confirming' | 'failed' | 'skipped_quota' | 'skipped_busy';

/**
 * What a check of a ticket's contract decided, in the rule's own order
 * (`ContractOutcome`): the panel words each decision, so a member the backend
 * adds must fail the sync guard rather than reach the screen as a raw key.
 */
export const CONTRACT_OUTCOMES = ['met', 'retry', 'unmet', 'blocked', 'unverified'] as const;

export type ContractOutcome = (typeof CONTRACT_OUTCOMES)[number];

/** What the check found for ONE point of the contract (`CriterionStatus`). */
export const CRITERION_STATUSES = ['met', 'missing', 'blocked'] as const;

export type CriterionStatus = (typeof CRITERION_STATUSES)[number];

/** Why a check could not judge (`UnverifiedReason`) — said, never guessed past. */
export const UNVERIFIED_REASONS = [
  'judge_failed',
  'quota',
  'record_unreadable',
  'malformed',
  'changed',
] as const;

export type UnverifiedReason = (typeof UNVERIFIED_REASONS)[number];

/** One point of a contract and what the last check found for it. */
export interface CriterionRow {
  /** The point, in the owner's words. */
  text: string;
  /** One of `CRITERION_STATUSES`. */
  status: string;
  /** What the check found: the proof, or what is missing. */
  evidence: string;
}

/** What the last check of a ticket's contract decided (`ContractVerdictRow`). */
export interface ContractVerdict {
  /** One of `CONTRACT_OUTCOMES`. */
  outcome: string;
  /** Each point judged, in the owner's order; empty when none could be. */
  criteria: CriterionRow[];
  /** What the person must answer, on a blocker; else empty. */
  question: string;
  /** One of `UNVERIFIED_REASONS` when nothing could be judged; else null. */
  reason: string | null;
  /** Automatic passes the current cycle has used. */
  passes: number;
}

/** One ticket, exactly as `TicketRow` publishes it. */
export interface TicketRow {
  id: string;
  owner_user_id: string;
  parent_id: string | null;
  title: string;
  description: string | null;
  /**
   * The contract « Terminé quand… »: the owner's points, one per line; null for
   * a ticket with none. LIA's run is checked against it before the ticket
   * comes back.
   */
  done_when: string | null;
  /** The owner's choice for THIS ticket: a kept contract closes it. */
  close_when_met: boolean;
  /** The last check; null when nothing was checked, or the contract changed since. */
  contract_verdict: ContractVerdict | null;
  status: string;
  priority: string;
  start_at: string | null;
  due_at: string | null;
  assignee_kind: string;
  assignee_user_id: string | null;
  /** The account that holds it — the owner when `assignee_user_id` is null. */
  effective_assignee_id: string;
  position: number;
  follow_owner: boolean;
  follow_assignee: boolean;
  created_by: string;
  /** `pipeline` | `react` | `auto` — how LIA runs THIS ticket, changeable at any time. */
  execution_mode: string;
  status_changed_at: string;
  run_count: number;
  /** Set while a run is IN FLIGHT: the only honest « LIA is on it ». */
  run_claimed_at: string | null;
  last_run_at: string | null;
  last_run_outcome: RunOutcome | null;
  last_run_error: string | null;
  last_run_tokens_in: number | null;
  last_run_tokens_out: number | null;
  /** The meter's two other figures for the same run; null when its ledger no longer says. */
  last_run_tokens_cache: number | null;
  last_run_google_requests: number | null;
  last_run_cost_eur: number | null;
  /**
   * What the ticket has cost SINCE IT WAS CREATED, in the vocabulary the chat
   * already shows. A ticket is run up to ten times, and « what did this cost
   * me » is a question about the ticket, not about its last minute.
   */
  total_tokens_in: number;
  total_tokens_out: number;
  total_tokens_cache: number;
  total_google_requests: number;
  total_cost_eur: number;
  /**
   * The OWNER's category, by id — the lane the ticket is filed under; null when
   * it is filed under nothing. The name travels with the board's lanes and the
   * category list, never on every row.
   */
  category_id: string | null;
  /**
   * The built-in lane it is filed in (`ideas` | `bugs`), or null. Such a ticket
   * has no category and is held by the administration (`assignee_kind` is
   * `admin`): every administrator of the instance reads it.
   */
  feedback_lane: string | null;
  created_at: string;
  updated_at: string;
}

/**
 * One lane of the board, and its EXACT count per column over the page's own
 * filter (ADR-185).
 *
 * Three kinds, told apart by two fields: a CATEGORY (`category_id`), a BUILT-IN
 * lane (`feedback_lane`), and the lane of tickets filed nowhere (neither). A
 * category whose `owner_user_id` is not the reader is somebody else's, on the
 * reader's board because they hold a ticket filed under it: they read it, and
 * cannot manage it. A built-in lane belongs to no account and has no stored
 * name: the locales name it, and nobody renames, reorders or deletes it.
 */
export interface LaneRow {
  category_id: string | null;
  name: string | null;
  owner_user_id: string | null;
  /** The built-in lane (`ideas` | `bugs`); absent or null for the two other kinds. */
  feedback_lane?: string | null;
  counts_by_status: Record<string, number>;
}

/**
 * One page of the board, with the EXACT totals beside it (ADR-185).
 *
 * `counts_by_status` covers every column, zero-filled — never derive a column's
 * count from the rows on the page, which under-reports the moment the board
 * outgrows one page.
 *
 * `lanes` leads with the unfiled lane, then the reader's own categories in
 * their order, then the others', then the two built-in lanes.
 */
export interface BoardPage {
  tickets: TicketRow[];
  total: number;
  counts_by_status: Record<string, number>;
  lanes: LaneRow[];
  /**
   * Name of each account whose ticket the reader sees as an ADMINISTRATOR (a
   * ticket the administration holds), by account id. Empty for every other
   * reader: a peer's name comes from the reader's own connections.
   */
  authors?: Record<string, string>;
  /**
   * How many OPEN tickets each ticket of the page comes after, by ticket id —
   * an exact aggregate; a ticket absent from it waits on nothing. Absent from
   * an API that predates the order between tickets.
   */
  waiting_on?: Record<string, number>;
  /**
   * The three bounds a contract « Terminé quand… » is held to (ADR-184): its
   * longest text, how many points it may list, and how many automatic passes
   * LIA takes toward it. They travel with the board because it is the read
   * every form has made by the time it opens. Absent from an API that predates
   * the contract.
   */
  done_when_max_chars?: number;
  contract_max_criteria?: number;
  contract_max_passes?: number;
  /** How many tickets one ticket may come after — the creation form's bound. */
  max_after?: number;
}

/** The contract's published bounds, as the forms read them. */
export interface ContractLimits {
  maxChars: number;
  maxCriteria: number;
  maxPasses: number;
}

/** One category, as `CategoryRow` publishes it. */
export interface CategoryRow {
  id: string;
  owner_user_id: string;
  name: string;
  /** Order among its owner's categories, dense from 0. */
  position: number;
  /** EXACT number of tickets on the reader's board filed under it. */
  ticket_count: number;
}

/**
 * A category as a list offers it: what it is, and what it is called.
 *
 * What the board's own lanes already say of every category in sight, so the
 * lists that file a ticket read the board rather than a second request.
 */
export type CategoryOption = Pick<CategoryRow, 'id' | 'name'>;

/**
 * Every category on the reader's board — their own first, then those of the
 * tickets they hold for somebody else — and the caps the instance enforces
 * (ADR-184): a bound the form cannot read is a bound the person walks into.
 */
export interface CategoryList {
  categories: CategoryRow[];
  max_categories: number;
  name_max_chars: number;
}

/** The body of `POST /workboard/categories`. */
export interface CategoryCreateBody {
  name: string;
  /** Index among the caller's categories; omitted appends. */
  position?: number;
}

/** The body of `PATCH /workboard/categories/{id}` — a name, a place, or both. */
export interface CategoryUpdateBody {
  name?: string;
  position?: number;
}

export interface CategoryDeleteResult {
  /** Tickets sent back to the unfiled lane. No ticket is ever deleted. */
  released: number;
}

export interface CommentRow {
  id: string;
  author_kind: string;
  author_user_id: string | null;
  body: string;
  run_id: string | null;
  created_at: string;
}

export interface EventRow {
  id: string;
  actor_kind: string;
  actor_user_id: string | null;
  kind: string;
  payload: Record<string, unknown> | null;
  created_at: string;
}

/** A ticket around another, as the detail names it. */
export interface LinkedTicket {
  id: string;
  title: string;
  /** Its column: it is done once it is closed. */
  status: string;
}

/**
 * The tickets around one ticket, as the READER sees them.
 *
 * A ticket on a board the reader cannot see is never named, only counted
 * (`*_hidden`, exact): a peer holding a ticket learns that it waits on two of
 * its owner's tickets, never what they are. `max_after` is the published bound
 * (ADR-184).
 */
export interface TicketLinks {
  /** Tickets it comes after, visible to the reader. */
  after: LinkedTicket[];
  after_hidden: number;
  /** Tickets that come after it, visible to the reader: the oldest, a bounded list. */
  then: LinkedTicket[];
  /** How many more come after it, in sight but past that list (exact). */
  then_more: number;
  then_hidden: number;
  /** Tickets one ticket may come after. */
  max_after: number;
}

export interface TicketDetail {
  ticket: TicketRow;
  children: TicketRow[];
  comments: CommentRow[];
  events: EventRow[];
  /**
   * For an ADMINISTRATOR reading a ticket the administration holds: the name
   * of the account that wrote it and of those who acted on it, by account id.
   * Empty for every other reader.
   */
  authors?: Record<string, string>;
  /** The order around it; absent from an API that predates it. */
  links?: TicketLinks;
}

export interface NeedsMePage {
  tickets: TicketRow[];
  total: number;
  /**
   * Name of every category a ticket of THIS page is filed under, by id. Off
   * the board there is no lane to say it, so the page carries the names;
   * absent from an API that predates categories.
   */
  categories?: Record<string, string>;
}

/**
 * The board at a glance (`GET /workboard/summary`): every figure an aggregate
 * over the WHOLE board (ADR-185), and the caps the instance enforces (ADR-184).
 */
export interface BoardSummary {
  /** Visible tickets — owned or held. */
  total: number;
  counts_by_status: Record<string, number>;
  overdue: number;
  held_by_lia: number;
  /** Visible tickets this account holds — « my tickets ». */
  held_by_me: number;
  /** Waiting on this account, or late on its board. */
  needs_me: number;
  /**
   * Exact count per category and per column over the WHOLE visible board, the
   * unfiled lane first. Empty with no category in sight; absent from an API
   * that predates categories.
   */
  lanes?: LaneRow[];
  /** Owned — what the cap counts. */
  owned: number;
  max_tickets: number;
  max_runs_per_ticket: number;
  /** Over the owned tickets: runs and what they spent. */
  runs_total: number;
  tokens_in: number;
  tokens_out: number;
  tokens_cache: number;
  google_requests: number;
  cost_eur: number;
}

export interface DeleteResult {
  /** Rows removed: the ticket and its children. */
  removed: number;
}

/** Which side of the board a filter keeps. */
export type BoardSide = 'me' | 'lia' | 'peer' | 'all';

/** How the board orders what it returns. */
export type BoardSort = 'position' | 'priority' | 'due' | 'updated' | 'created';

/**
 * What the board is asked for.
 *
 * Every field is optional and an absent one is NOT sent (the client drops
 * `undefined`), so an unset filter costs no query parameter and the server
 * keeps its own default.
 */
export interface BoardFilters {
  status?: readonly string[];
  assignee?: BoardSide;
  priority?: readonly string[];
  overdue?: boolean;
  due_before?: string;
  q?: string;
  closed_days?: number;
  sort?: BoardSort;
  limit?: number;
  offset?: number;
  /** Lanes to keep, by category id. */
  category?: readonly string[];
  /** Also keep the tickets filed under nothing — it WIDENS `category`. */
  uncategorized?: boolean;
  /** Built-in lanes to keep (`ideas` | `bugs`) — it widens the two above. */
  feedback_lane?: readonly string[];
}

/** The body of `POST /workboard/tickets`. */
export interface TicketCreateBody {
  title: string;
  description?: string | null;
  /** The contract « Terminé quand… », one point per line. */
  done_when?: string | null;
  /** Close the ticket once its contract is kept. */
  close_when_met?: boolean;
  /**
   * Tickets of the reader's own board this one comes after. Written WITH the
   * ticket, so one handed to LIA is never claimable before it is told what it
   * waits for.
   */
  after?: string[];
  priority?: string;
  status?: string;
  start_at?: string | null;
  due_at?: string | null;
  assignee?: 'me' | 'lia';
  assignee_user_id?: string | null;
  parent_id?: string | null;
  execution_mode?: ExecutionMode;
  follow?: boolean;
  /** One of the caller's OWN categories; omitted, a step takes its parent's. */
  category_id?: string | null;
  /**
   * File it in a built-in lane instead: the administration then holds it, so
   * the body names neither a category nor another holder.
   */
  feedback_lane?: FeedbackLane;
}

/**
 * The body of `PATCH /workboard/tickets/{id}`.
 *
 * An absent field means « not mentioned »; the `clear_*` flags are how a date
 * or the category is REMOVED, since `null` and « unchanged » would otherwise be
 * the same wire value.
 */
export interface TicketUpdateBody {
  title?: string;
  description?: string | null;
  /** Rewrite the contract (owner only); an EMPTY string removes it. */
  done_when?: string;
  /** Close the ticket once its contract is kept (owner only). */
  close_when_met?: boolean;
  /**
   * Replace the WHOLE list of tickets it comes after (owner only): an empty
   * list clears the order, an absent field leaves it.
   */
  after?: string[];
  priority?: string;
  status?: string;
  start_at?: string | null;
  due_at?: string | null;
  clear_start_at?: boolean;
  clear_due_at?: boolean;
  assignee?: 'me' | 'lia';
  assignee_user_id?: string | null;
  execution_mode?: ExecutionMode;
  follow?: boolean;
  /** File it under this category of the owner's (owner only). */
  category_id?: string;
  /** Take it out of its category, or out of a built-in lane (owner only). */
  clear_category?: boolean;
  /** File it in a built-in lane (owner only): the administration then holds it. */
  feedback_lane?: FeedbackLane;
}

/**
 * The body of the drag-and-drop write.
 *
 * A drop in another lane changes the column AND the category in one write; a
 * move that names no lane leaves the ticket filed where it was.
 */
export interface MoveBody {
  status: string;
  /** Index inside the column, 0 first. */
  position: number;
  category_id?: string;
  clear_category?: boolean;
  feedback_lane?: FeedbackLane;
}
