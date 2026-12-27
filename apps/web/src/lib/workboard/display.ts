/**
 * What a ticket LOOKS like, decided once (ADR-276).
 *
 * Pure functions, no React: a card, a hub row and a detail panel all answer the
 * same four questions — who holds it, is it late, how far along are its steps,
 * what did its last run do — and three components answering them separately is
 * how the same ticket comes to read differently on two screens.
 */
import type { CommentRow, EventRow, TicketRow } from '@/types/workboard';
import { CLOSED_STATUSES, CONTRACT_OUTCOMES } from '@/types/workboard';

/** A connected peer, reduced to what a name lookup needs. */
export interface PeerName {
  peer_id: string;
  peer_display_name: string;
}

/**
 * Who a ticket names, once the ids have been resolved to people. `admin` is the
 * administration of the instance: a role, with no account and no name of its own.
 */
export type PartyLabel =
  | { kind: 'lia' }
  | { kind: 'me' }
  | { kind: 'peer'; name: string }
  | { kind: 'admin' }
  | { kind: 'unknown' };

/**
 * Names the page itself carries, by account id: those of the accounts whose
 * tickets an ADMINISTRATOR reads (`BoardPage.authors`, `TicketDetail.authors`).
 * Empty for every other reader.
 */
export type AccountNames = Readonly<Record<string, string>>;

/**
 * Who holds this ticket.
 *
 * The board payload carries ids, never names: a peer's name comes from the
 * accepted connections this account already fetched. A connection removed since
 * the ticket was assigned resolves to `unknown` rather than to a blank — the
 * reader must see that someone else holds it, even unnamed.
 *
 * The KIND is read first: a ticket the administration holds names no account
 * (its `effective_assignee_id` is its owner's, the one account the row can
 * name), and reading the id would say its author holds it.
 *
 * @param ticket - The row.
 * @param meId - The reading account.
 * @param peers - Accepted connections.
 * @returns Which party holds it, and their name when there is one.
 */
export function assigneeParty(
  ticket: Pick<TicketRow, 'assignee_kind' | 'effective_assignee_id'>,
  meId: string | undefined,
  peers: readonly PeerName[]
): PartyLabel {
  if (ticket.assignee_kind === 'lia') return { kind: 'lia' };
  if (ticket.assignee_kind === 'admin') return { kind: 'admin' };
  return partyOf(ticket.effective_assignee_id, meId, peers);
}

/**
 * Who owns the board a ticket was created on.
 *
 * A ticket a peer handed over shows on this account's board with the OTHER
 * person as its owner; naming them is what tells « my work » from « theirs ».
 *
 * An administrator reads tickets of accounts they are not connected to: the
 * page names those accounts itself (`names`), and the author then reads by
 * name instead of « somebody else ».
 *
 * @param ticket - The row.
 * @param meId - The reading account.
 * @param peers - Accepted connections.
 * @param names - The names the page carries, for an administrator.
 * @returns Which party owns it.
 */
export function ownerParty(
  ticket: Pick<TicketRow, 'owner_user_id'>,
  meId: string | undefined,
  peers: readonly PeerName[],
  names: AccountNames = {}
): PartyLabel {
  return partyOf(ticket.owner_user_id, meId, peers, names);
}

/**
 * Who an account is, from the reader's side.
 *
 * @param userId - The account.
 * @param meId - The reading account.
 * @param peers - Accepted connections.
 * @param names - The names the page carries, for an administrator.
 * @returns The reader, a named person, or somebody nobody names.
 */
export function partyOf(
  userId: string,
  meId: string | undefined,
  peers: readonly PeerName[],
  names: AccountNames = {}
): PartyLabel {
  if (meId && userId === meId) return { kind: 'me' };
  const peer = peers.find(connection => connection.peer_id === userId);
  if (peer) return { kind: 'peer', name: peer.peer_display_name };
  const named = Object.hasOwn(names, userId) ? names[userId] : undefined;
  return named ? { kind: 'peer', name: named } : { kind: 'unknown' };
}

/**
 * One end of a hand-over, as the history files it (`workboard/history.py`):
 * `human`, `lia` or `admin`, and the person's id — `null` meaning the ticket's
 * OWNER (ADR-276), never the person reading it, and nobody at all for LIA and
 * for the administration.
 */
export interface HolderRef {
  kind: string;
  user: string | null;
}

/**
 * Who an end of a hand-over names, from the reader's side.
 *
 * @param holder - The end, as the history filed it.
 * @param ownerId - The ticket's owner, whom a person-less end means.
 * @param meId - The reading account.
 * @param peers - Accepted connections.
 * @param names - The names the page carries, for an administrator.
 * @returns The party, `unknown` for somebody no longer connected.
 */
export function holderParty(
  holder: HolderRef,
  ownerId: string,
  meId: string | undefined,
  peers: readonly PeerName[],
  names: AccountNames = {}
): PartyLabel {
  if (holder.kind === 'lia') return { kind: 'lia' };
  if (holder.kind === 'admin') return { kind: 'admin' };
  return partyOf(holder.user ?? ownerId, meId, peers, names);
}

/**
 * Who wrote a comment, from the READER's side.
 *
 * The thread files each turn relative to the TICKET — its owner, LIA, a
 * connected holder, an administrator — and several people read it. « You »
 * is whoever is reading, never whoever owns the ticket: the owner's words
 * read to the person holding their ticket, or to an administrator, are
 * somebody else's, and are named as such.
 *
 * @param comment - The row.
 * @param meId - The reading account.
 * @param peers - Accepted connections.
 * @param names - The names the page carries, for an administrator.
 * @returns The party: the reader, LIA, a named person, the administration
 *   for an administrator nobody names to this reader, or somebody unknown.
 */
export function commentAuthor(
  comment: Pick<CommentRow, 'author_kind' | 'author_user_id'>,
  meId: string | undefined,
  peers: readonly PeerName[],
  names: AccountNames = {}
): PartyLabel {
  if (comment.author_kind === 'lia') return { kind: 'lia' };
  if (comment.author_user_id) {
    const party = partyOf(comment.author_user_id, meId, peers, names);
    if (party.kind !== 'unknown') return party;
  }
  return comment.author_kind === 'admin' ? { kind: 'admin' } : { kind: 'unknown' };
}

/** The thread's own word for each party that is not named. */
const AUTHOR_WORDING: Record<Exclude<PartyLabel['kind'], 'peer'>, string> = {
  me: 'workboard.detail.author_user',
  lia: 'workboard.detail.author_lia',
  admin: 'workboard.detail.author_admin',
  unknown: 'workboard.detail.author_peer',
};

/** How the author of a comment reads in the thread: a name, or the thread's word. */
export function commentAuthorLabel(party: PartyLabel, t: (key: string) => string): string {
  return party.kind === 'peer' ? party.name : t(AUTHOR_WORDING[party.kind]);
}

/** How a party reads: its name, or the wording of LIA, the reader, somebody else. */
export function partyLabel(party: PartyLabel, t: (key: string) => string): string {
  switch (party.kind) {
    case 'lia':
      return t('workboard.party.lia');
    case 'me':
      return t('workboard.party.me');
    case 'peer':
      return party.name;
    case 'admin':
      return t('workboard.party.admin');
    case 'unknown':
      return t('workboard.party.unknown');
  }
}

/** Whether a column means the work is over. */
export function isClosed(status: string): boolean {
  return (CLOSED_STATUSES as readonly string[]).includes(status);
}

/**
 * Whether a ticket is past its due date and still open.
 *
 * A closed ticket is never late: it is finished, and painting « en retard » on
 * something the person completed last month is a reproach, not a fact.
 *
 * @param ticket - The row.
 * @param now - The instant to compare against (injected, so the test owns time).
 * @returns True when it is overdue.
 */
export function isOverdue(
  ticket: Pick<TicketRow, 'due_at' | 'status'>,
  now: Date = new Date()
): boolean {
  if (!ticket.due_at || isClosed(ticket.status)) return false;
  const due = new Date(ticket.due_at).getTime();
  return Number.isFinite(due) && due < now.getTime();
}

/**
 * How far a ticket's steps have got — or nothing, when nobody can be sure.
 *
 * A count shown to the reader is EXACT or it does not exist (ADR-185). The
 * children are ordinary rows, so they are only all in hand when the page holds
 * the whole board; past that, the panel's own read is the authority and the
 * card says nothing rather than under-reporting.
 *
 * @param ticket - The parent.
 * @param loaded - Every row the board currently holds.
 * @param total - The EXACT number of rows the filter matches.
 * @returns `{done, total}`, or null when the page is not the whole board.
 */
export function childProgress(
  ticket: Pick<TicketRow, 'id'>,
  loaded: readonly TicketRow[],
  total: number
): { done: number; total: number } | null {
  if (loaded.length < total) return null;
  const children = loaded.filter(row => row.parent_id === ticket.id);
  if (children.length === 0) return null;
  return { done: children.filter(row => isClosed(row.status)).length, total: children.length };
}

/** What the last run of a ticket leaves on its card. */
export type RunState = 'running' | 'waiting' | 'failed' | 'succeeded' | null;

/**
 * What LIA's last run did, as the card states it.
 *
 * The COLUMN is read first: a ticket LIA is running right now is `in_progress`
 * with a claim, and the previous run's outcome must not describe it. A refusal
 * for quota or for a busy conversation is deliberately NOT a failure — it is a
 * run that did not happen, and the card says nothing rather than accusing.
 *
 * @param ticket - The row.
 * @returns The state to show, or null when there is nothing to say.
 */
export function runState(
  ticket: Pick<TicketRow, 'status' | 'assignee_kind' | 'last_run_outcome' | 'run_claimed_at'>
): RunState {
  if (ticket.assignee_kind !== 'lia') return null;
  // « Running » is the CLAIM, never the column. A failed run leaves the ticket
  // in the `in_progress` it was found in, so reading the status said « LIA y
  // travaille » for good on a ticket where nothing was going to happen, and
  // hid the error line, which only renders on `failed`. Reading the outcome
  // first would have been the opposite mistake: a run in flight still carries
  // the PREVIOUS run's outcome. The claim is the one thing that means « now ».
  if (ticket.run_claimed_at) return 'running';
  if (ticket.status === 'waiting') return 'waiting';
  if (ticket.last_run_outcome === 'failed') return 'failed';
  if (ticket.last_run_outcome === 'success') return 'succeeded';
  return null;
}

/**
 * Which wording the history shows for an event.
 *
 * The log stores one kind per fact, and « assigned » covers three facts a
 * reader must not confuse: a ticket handed to somebody, a ticket a holder
 * handed BACK, and a ticket that came back on its own because the connection
 * ended (ADR-276 lot 5). The first is progress, the other two are the ticket
 * returning to the owner — showing « Handed over » on a ticket that was just
 * handed back reads as the opposite of what happened.
 *
 * A column change that is the person's ANSWER to a confirmation (lot 7) is
 * named by the answer: « Action approuvée » says why the ticket moved, where
 * « Colonne changée » would hide that their word moved it. The hand-over to
 * LIA that follows keeps its own wording — it is the same hand-over as ever.
 *
 * A ticket that no longer comes after another (lot 29a) says why: the owner
 * removed the order, or the ticket before was deleted — « Ne vient plus après
 * un ticket » alone would hide that the wait ended with a deletion.
 *
 * A run whose contract was checked (lot 29b) says what the check DECIDED: «
 * LIA a terminé » alone would hide why the ticket went back to work, or who
 * closed it. A decision this build does not know keeps the run's plain wording
 * — never a key built from it.
 *
 * Reads the payload the service writes; an event with no payload keeps the
 * kind's own wording. One rule per kind (`DERIVED_WORDINGS`), each answering a
 * wording or nothing: the function itself only falls back.
 */
export function eventLabelKey(event: Pick<EventRow, 'kind' | 'payload'>): string {
  const derived = event.payload ? DERIVED_WORDINGS[event.kind]?.(event.payload) : null;
  return derived ?? `workboard.events.${event.kind}`;
}

/** What an event's payload makes of its wording; null keeps the kind's own. */
type WordingRule = (payload: Record<string, unknown>) => string | null;

/** A person's answer to a confirmation, by the reason the service filed. */
const ANSWER_WORDINGS: Record<string, string> = {
  approve: 'workboard.events.approved',
  amend: 'workboard.events.amended',
  refuse: 'workboard.events.refused',
};

/** A run whose contract was checked: the decision, and that it closed the ticket. */
function contractWording(payload: Record<string, unknown>): string | null {
  const decision = payload.contract;
  if (typeof decision !== 'string') return null;
  if (!(CONTRACT_OUTCOMES as readonly string[]).includes(decision)) return null;
  if (decision === 'met' && payload.closed === true) return 'workboard.events.contract_met_closed';
  return `workboard.events.contract_${decision}`;
}

/** The three ways a ticket comes BACK to its owner, told from a hand-over. */
function returnWording(payload: Record<string, unknown>): string | null {
  if (payload.reason === 'connection_removed') return 'workboard.events.released';
  // A run that stopped on a question, or delivered a result to validate, gave
  // the ticket back — « Confié » would say the opposite, and a bare « Rendu »
  // said nothing (owner, 2026-09-09): it names LIA and the reader.
  if (payload.reason === 'handed_back') return 'workboard.events.returned_by_run';
  // From a person, or from the administration (a ticket taken out of a
  // built-in lane): either way it is back in its owner's own hands.
  const fromSomebodyElse = !!payload.from_user || payload.from_kind === 'admin';
  const handedBack = fromSomebodyElse && !payload.to_user && payload.to_kind === 'human';
  return handedBack ? 'workboard.events.returned' : null;
}

const DERIVED_WORDINGS: Record<string, WordingRule> = {
  link_removed: payload => (payload.reason === 'deleted' ? 'workboard.events.link_deleted' : null),
  run_finished: contractWording,
  status_changed: payload =>
    (typeof payload.reason === 'string' && ANSWER_WORDINGS[payload.reason]) || null,
  assigned: returnWording,
};

/**
 * Which option of the « who holds it » control is the current one.
 *
 * `null` means « the owner holds it » (ADR-276) and the owner's own id means
 * the same thing, so both spellings of that one fact resolve to `me`. Anything
 * else is a connected peer, named by their id. The KIND is read first: LIA
 * and the administration store no account either.
 */
export function heldBy(
  ticket: Pick<TicketRow, 'assignee_kind' | 'assignee_user_id' | 'owner_user_id'>
): string {
  if (ticket.assignee_kind === 'lia') return 'lia';
  if (ticket.assignee_kind === 'admin') return 'admin';
  const holder = ticket.assignee_user_id ?? ticket.owner_user_id;
  return holder === ticket.owner_user_id ? 'me' : holder;
}

/**
 * The patch that hands a ticket to the chosen party.
 *
 * `me` and `lia` are KEYWORDS the service resolves; anything else is a peer's
 * id, and the two travel in different fields — sending a peer id as the
 * keyword would be refused, and sending `me` as an id would name nobody.
 */
export function assignPatch(choice: string): {
  assignee?: 'me' | 'lia';
  assignee_user_id?: string | null;
} {
  return choice === 'me' || choice === 'lia' ? { assignee: choice } : { assignee_user_id: choice };
}

/**
 * Whether an end of a hand-over is anything but the owner's own hands: LIA, the
 * administration, or a named person.
 */
function heldElsewhere(holder: HolderRef): boolean {
  return holder.kind !== 'human' || holder.user !== null;
}

/** One change a history entry records, as values rather than as a sentence. */
export type EventChange =
  | { field: 'status' | 'priority'; from: string | null; to: string | null }
  | { field: 'start' | 'due'; from: string | null; to: string | null }
  | { field: 'created_in'; to: string | null }
  | { field: 'follow'; on: boolean }
  | { field: 'holder'; from: HolderRef | null; to: HolderRef };

/**
 * What an entry actually changed, before → after.
 *
 * « Priorité modifiée » says a fact nobody can act on; « Priorité : moyenne →
 * urgente » says what happened. The values come back RAW — a status key, a
 * priority key, an ISO instant — because translating and formatting them is
 * the reader's business, not the log's: the same entry reads in six languages
 * and in the reader's own timezone.
 *
 * A date change carries two fields at once and yields one entry per field that
 * actually moved: setting only the due date must not claim the start date
 * changed too.
 *
 * A hand-over names both holders (« held by: me → LIA »); an entry filed
 * before both ends were recorded names the new one alone rather than invent
 * where the ticket came from. The creation names its first holder only when
 * it is not the owner's own hands — saying so on every ticket a person creates
 * for themselves would repeat the obvious.
 */
export function eventChanges(event: Pick<EventRow, 'kind' | 'payload'>): EventChange[] {
  const payload = event.payload;
  if (!payload) return [];
  const text = (key: string): string | null => {
    const value = payload[key];
    return typeof value === 'string' && value ? value : null;
  };
  const holder = (side: 'from' | 'to'): HolderRef | null => {
    const kind = text(`${side}_kind`);
    return kind ? { kind, user: text(`${side}_user`) } : null;
  };

  switch (event.kind) {
    case 'created': {
      // One value, not two: nothing preceded it, and « aucune → À faire »
      // would invent a state the ticket never had.
      const created: EventChange[] = [{ field: 'created_in', to: text('status') }];
      const first = holder('to');
      if (first && heldElsewhere(first)) {
        created.push({ field: 'holder', from: null, to: first });
      }
      return created;
    }
    case 'assigned': {
      const to = holder('to');
      return to ? [{ field: 'holder', from: holder('from'), to }] : [];
    }
    case 'status_changed':
      return [{ field: 'status', from: text('from'), to: text('to') }];
    case 'priority_changed':
      return [{ field: 'priority', from: text('from'), to: text('to') }];
    case 'follow_changed':
      return typeof payload.to === 'boolean' ? [{ field: 'follow', on: payload.to }] : [];
    case 'dates_changed': {
      const moved: EventChange[] = [];
      for (const [field, before, after] of [
        ['start', 'from_start', 'to_start'],
        ['due', 'from_due', 'to_due'],
      ] as const) {
        const from = text(before);
        const to = text(after);
        if (from !== to) moved.push({ field, from, to });
      }
      return moved;
    }
    default:
      return [];
  }
}

/** The wordings that only say WHICH field changed: the change line names that field too. */
const LABELS_THE_CHANGE_STATES: ReadonlySet<string> = new Set([
  'workboard.events.status_changed',
  'workboard.events.priority_changed',
  'workboard.events.dates_changed',
  'workboard.events.follow_changed',
  'workboard.events.assigned',
]);

/**
 * Whether an event's wording repeats what its change lines already say.
 *
 * « Colonne changée » above « Colonne : À faire → En cours » says one fact twice;
 * a phone draws the change alone so the entry keeps to one line (owner request
 * 2026-11-24), the wording still read to the ear. A wording that says MORE than
 * the change (an approval, a hand-back, a run, a creation) is always drawn, and
 * so is any wording of an event that carries no change line.
 */
export function eventLabelRepeatsChanges(event: Pick<EventRow, 'kind' | 'payload'>): boolean {
  return LABELS_THE_CHANGE_STATES.has(eventLabelKey(event)) && eventChanges(event).length > 0;
}

/**
 * When an event happened, as a phone writes it: day and month, the year only
 * when it is not the reader's current one, then the time. The same instant as
 * the full stamp, in fewer characters (owner request 2026-11-24).
 */
export function compactEventStamp(instant: string, locale: string, currentYear: number): string {
  const date = new Date(instant);
  return new Intl.DateTimeFormat(locale, {
    day: '2-digit',
    month: '2-digit',
    ...(date.getFullYear() === currentYear ? {} : { year: '2-digit' }),
    hour: '2-digit',
    minute: '2-digit',
  }).format(date);
}
