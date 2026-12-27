/**
 * The board's lanes, as a pure model (ADR-276).
 *
 * A lane is where a ticket is FILED. The board draws one row per lane across
 * its columns, and every board carries three kinds of them, in this order:
 * the lane of tickets filed nowhere, the CATEGORIES — names the owner of a
 * board files tickets under —, and the two BUILT-IN lanes, « ideas » and
 * « bugs », whose tickets the administration holds. The server sends the lanes
 * with their exact counts (`BoardPage.lanes`); everything here turns that into
 * what the screen draws, with no I/O and no React, so each rule is a test.
 *
 * A lane is named by ONE key wherever it travels — the DOM, the device's
 * memory of a fold, a drop: `unfiled`, a category's id, or a built-in lane's
 * own value. None of the three can be mistaken for another, and none holds a
 * colon (a cell's droppable id is `lane:column`).
 *
 * Five rules, each of them a way the lanes would otherwise lie or lose
 * something:
 *
 * - **A board is always drawn in lanes.** A page that leaves none to draw — it
 *   carries no lane at all, as an API that predates them sends it — is drawn
 *   as ONE: what is filed nowhere, counted as the board is (`boardLanes`).
 * - **An empty lane stays, unless a filter emptied it.** With nothing
 *   narrowing the board an empty lane is a drop target and a reminder that
 *   the lane exists; under a filter it is a row that says « no match »
 *   six times, so it is not drawn.
 * - **A ticket never falls between two lanes.** One whose lane is not on the
 *   board — a category deleted a moment ago, a lane this build cannot name —
 *   is shown in the unfiled lane, where the server is about to put it.
 * - **Where a ticket is filed is its OWNER's** (owner arbitration,
 *   2026-11-11). A ticket moves freely inside its own lane; it changes lane
 *   only when the reader owns it, and only towards the unfiled lane, a
 *   category of their own or a built-in lane. This mirrors the service's
 *   refusal: a lane the server would refuse is never offered.
 * - **A built-in lane is named by the locale, never by a stored name**, like
 *   the unfiled lane: it is the same lane on every board of the instance.
 */
import { FEEDBACK_LANES, type FeedbackLane } from '@/types/workboard';
import type { CategoryOption, LaneRow, TicketRow } from '@/types/workboard';

/** The key of the lane of tickets filed nowhere. */
export const UNFILED_LANE = 'unfiled';

/** Whether a value names one of the two built-in lanes. */
export function isFeedbackLane(value: string | null | undefined): value is FeedbackLane {
  return (FEEDBACK_LANES as readonly string[]).includes(value ?? '');
}

/** What a lane's key is read from: a lane of the page, or a ticket. */
type Filed = Pick<TicketRow, 'category_id'> & { feedback_lane?: string | null };

/**
 * The key of the lane something is filed in, as the SERVER files it.
 *
 * A built-in lane first: a ticket filed there has no category.
 *
 * @param filed - A lane of the page, or a ticket.
 * @returns `unfiled`, the category's id, or the built-in lane's value.
 */
export function laneKey(filed: Filed): string {
  return filed.feedback_lane || filed.category_id || UNFILED_LANE;
}

/** One lane as the board draws it. */
export interface LaneView {
  key: string;
  /** The category; null for the unfiled lane and for a built-in one. */
  categoryId: string | null;
  /** The built-in lane; null for the unfiled lane and for a category. */
  feedbackLane: FeedbackLane | null;
  /** The category's name; null for a lane the locale names. */
  name: string | null;
  /** Whose category; null for a lane that is nobody's. */
  ownerUserId: string | null;
  /** The reader may file their own tickets here, and manage it when it is their category. */
  mine: boolean;
  /** EXACT count per column, from the server's aggregate (ADR-185). */
  countsByStatus: Record<string, number>;
  /** EXACT number of tickets in the lane — the sum of its columns. */
  total: number;
  /** Index among the lanes DRAWN: the alternating ground reads its parity. */
  stripe: number;
}

/**
 * The lanes to draw, in the server's order.
 *
 * A lane this build cannot name — a built-in lane it does not know — is not
 * drawn: its tickets are shown in the unfiled lane rather than under a blank.
 *
 * @param lanes - The lanes of the page, as the API sent them.
 * @param meId - The reader.
 * @param narrowed - Whether a filter narrows the board.
 * @returns One view per lane drawn; empty when the page carries no lane, or a
 *   filter left none to draw (`boardLanes` is what a board then draws).
 */
export function laneViews(
  lanes: readonly LaneRow[],
  meId: string | undefined,
  narrowed: boolean
): LaneView[] {
  return lanes
    .filter(lane => !lane.feedback_lane || isFeedbackLane(lane.feedback_lane))
    .map(lane => {
      const feedbackLane = isFeedbackLane(lane.feedback_lane) ? lane.feedback_lane : null;
      const categoryId = feedbackLane === null ? lane.category_id : null;
      return {
        key: laneKey(lane),
        categoryId,
        feedbackLane,
        name: categoryId === null ? null : lane.name,
        ownerUserId: categoryId === null ? null : lane.owner_user_id,
        // The unfiled lane and the built-in ones are everybody's to file in.
        mine: categoryId === null || lane.owner_user_id === meId,
        countsByStatus: lane.counts_by_status,
        total: totalOf(lane.counts_by_status),
      };
    })
    .filter(lane => !narrowed || lane.total > 0)
    .map((lane, stripe) => ({ ...lane, stripe }));
}

/** The EXACT number of tickets a count per column adds up to. */
function totalOf(countsByStatus: Record<string, number>): number {
  return Object.values(countsByStatus).reduce((sum, count) => sum + count, 0);
}

/**
 * The lanes the BOARD draws: the page's own, or ONE when none is left.
 *
 * A board has one shape — lanes — so there is always one to draw. Two pages
 * leave none: one from an API that predates the lanes, which carries no lane
 * at all, and one a filter narrowed to tickets of a lane this build cannot
 * name, whose cards fall in the unfiled lane the filter had emptied. Either
 * board is then one lane, what is filed nowhere, counted as the board is.
 *
 * @param lanes - The lanes of the page, as the API sent them.
 * @param meId - The reader.
 * @param narrowed - Whether a filter narrows the board.
 * @param countsByStatus - The board's own count per column, every lane together.
 * @returns At least one view.
 */
export function boardLanes(
  lanes: readonly LaneRow[],
  meId: string | undefined,
  narrowed: boolean,
  countsByStatus: Record<string, number>
): LaneView[] {
  const drawn = laneViews(lanes, meId, narrowed);
  if (drawn.length > 0) return drawn;
  return [
    {
      key: UNFILED_LANE,
      categoryId: null,
      feedbackLane: null,
      name: null,
      ownerUserId: null,
      mine: true,
      countsByStatus,
      total: totalOf(countsByStatus),
      stripe: 0,
    },
  ];
}

/**
 * Whether the READER has a category to file a ticket under.
 *
 * What the unfiled lane is CALLED depends on it: « to categorize » says
 * something only to somebody who has a category of their own. Somebody
 * else's category in sight — the lane of a ticket they hold — is nowhere
 * the reader can file.
 *
 * @param lanes - The lanes of the page, as the API sent them.
 * @param meId - The reader.
 * @returns True when one of the lanes is a category of theirs.
 */
export function readerHasCategories(lanes: readonly LaneRow[], meId: string | undefined): boolean {
  return ownCategories(lanes, meId).length > 0;
}

/**
 * How the lane of tickets filed nowhere reads — ONE wording for the lane's
 * header and for every list that offers it.
 *
 * @param t - The translator.
 * @param categorized - Whether the reader has a category (`readerHasCategories`).
 * @returns « To categorize » for a reader with a category, « tickets » otherwise.
 */
export function unfiledLabel(t: (key: string) => string, categorized: boolean): string {
  return t(categorized ? 'workboard.lanes.unfiled' : 'workboard.lanes.tickets');
}

/**
 * How a lane reads.
 *
 * @param lane - The lane.
 * @param t - The translator.
 * @param categorized - Whether the reader has a category (`readerHasCategories`).
 * @returns The category's own name, or the locale's name for the lane.
 */
export function laneLabel(
  lane: Pick<LaneView, 'name' | 'feedbackLane'>,
  t: (key: string) => string,
  categorized: boolean
): string {
  if (lane.name !== null) return lane.name;
  if (lane.feedbackLane !== null) return t(`workboard.lanes.${lane.feedbackLane}`);
  return unfiledLabel(t, categorized);
}

/** Between a category and whose it is; the mark the cards put between two facts. */
const JOIN = ' · ';

/** A lane that is a category — the other lanes have no id and no name. */
function isCategory(lane: LaneRow): lane is LaneRow & { category_id: string; name: string } {
  return !lane.feedback_lane && lane.category_id !== null && lane.name !== null;
}

/**
 * The reader's OWN categories, in their order.
 *
 * The only categories one of their tickets may be filed under (the category is
 * the owner's), read from the board's own payload: the lanes name every
 * category in sight, empty ones included.
 *
 * @param lanes - The lanes of the page, as the API sent them.
 * @param meId - The reader.
 * @returns Their categories; empty for a reader the page cannot identify.
 */
export function ownCategories(
  lanes: readonly LaneRow[],
  meId: string | undefined
): CategoryOption[] {
  return lanes
    .filter(isCategory)
    .filter(lane => lane.owner_user_id === meId)
    .map(lane => ({ id: lane.category_id, name: lane.name }));
}

/**
 * Every category the board can be narrowed to.
 *
 * Somebody else's category says whose it is: two people may both have a
 * « Home », and a list offering the same word twice is a coin toss.
 *
 * @param lanes - The lanes of the page, as the API sent them.
 * @param meId - The reader.
 * @param ownerName - How the owner of a category reads.
 * @returns One option per category, in the lanes' order.
 */
export function laneOptions(
  lanes: readonly LaneRow[],
  meId: string | undefined,
  ownerName: (userId: string) => string
): CategoryOption[] {
  return lanes.filter(isCategory).map(lane => ({
    id: lane.category_id,
    name:
      lane.owner_user_id === null || lane.owner_user_id === meId
        ? lane.name
        : `${lane.name}${JOIN}${ownerName(lane.owner_user_id)}`,
  }));
}

/**
 * The built-in lanes the page carries, in the server's order.
 *
 * @param lanes - The lanes of the page, as the API sent them.
 * @returns Their values — those this build can name.
 */
export function feedbackLanesOf(lanes: readonly LaneRow[]): FeedbackLane[] {
  return lanes.flatMap(lane => (isFeedbackLane(lane.feedback_lane) ? [lane.feedback_lane] : []));
}

/**
 * The name of a category of the board.
 *
 * @param lanes - The lanes of the page, as the API sent them.
 * @returns A lookup answering undefined for a category the board does not carry.
 */
export function categoryNamer(
  lanes: readonly LaneRow[]
): (categoryId: string) => string | undefined {
  return categoryId =>
    lanes.filter(isCategory).find(lane => lane.category_id === categoryId)?.name ?? undefined;
}

/**
 * The lanes the board draws, by key.
 *
 * @param lanes - The lanes drawn.
 * @returns Their keys.
 */
export function knownLanes(lanes: readonly Pick<LaneView, 'key'>[]): Set<string> {
  return new Set(lanes.map(lane => lane.key));
}

/**
 * The lane a ticket is DRAWN in.
 *
 * @param ticket - The row.
 * @param known - The lanes on the board (`knownLanes`).
 * @returns The key of its lane — the unfiled one for a ticket filed nowhere,
 *   and for one whose lane the board does not draw.
 */
export function laneOf(ticket: Filed, known: ReadonlySet<string>): string {
  const key = laneKey(ticket);
  return known.has(key) ? key : UNFILED_LANE;
}

/**
 * The cards of one cell — one lane of one column — in the column's own order.
 *
 * @param column - The cards of the column, in board order.
 * @param lane - The lane's key.
 * @param known - The lanes on the board.
 * @returns The lane's share of the column.
 */
export function ticketsOfCell(
  column: readonly TicketRow[],
  lane: string,
  known: ReadonlySet<string>
): TicketRow[] {
  return column.filter(row => laneOf(row, known) === lane);
}

/**
 * Whether a ticket may land in a lane.
 *
 * @param from - The key of the lane the ticket is drawn in.
 * @param ownsTicket - Whether the reader owns the ticket.
 * @param lane - The lane it would land in.
 * @returns True for its own lane, and for the reader's lanes when they own it.
 */
export function canFile(
  from: string,
  ownsTicket: boolean,
  lane: Pick<LaneView, 'key' | 'mine'>
): boolean {
  return lane.key === from || (ownsTicket && lane.mine);
}

/**
 * Whether filing a ticket in a lane HANDS IT to the administration.
 *
 * The one move of a board that gives a ticket to other people: every
 * administrator of the instance reads it from then on, and is told. A gesture
 * that makes it asks first. Between the two built-in lanes nothing is handed
 * over — they hold it already — and leaving them only takes it back.
 *
 * @param ticket - The ticket, filed where it is now.
 * @param lane - The key of the lane it would land in.
 * @returns True when it enters a built-in lane from outside them.
 */
export function handsToAdministration(ticket: Filed, lane: string): boolean {
  return isFeedbackLane(lane) && !ticket.feedback_lane;
}

/**
 * The board narrowed to one lane.
 *
 * @param lane - The lane.
 * @returns The lane filter that keeps its tickets alone.
 */
export function laneFilter(
  lane: Pick<LaneView, 'categoryId' | 'feedbackLane'>
): { category: string[] } | { uncategorized: true } | { feedback_lane: FeedbackLane[] } {
  if (lane.feedbackLane !== null) return { feedback_lane: [lane.feedbackLane] };
  return lane.categoryId === null ? { uncategorized: true } : { category: [lane.categoryId] };
}

/** What files a ticket in a lane, as a write says it. */
export type LanePatch =
  { category_id: string } | { clear_category: true } | { feedback_lane: FeedbackLane };

/**
 * The write that files a ticket in a lane.
 *
 * `null` and « unchanged » are the same wire value, so leaving a category — or
 * a built-in lane — is said explicitly: the dates' own convention.
 *
 * @param lane - The lane's key.
 * @returns The fields to send.
 */
export function lanePatch(lane: string): LanePatch {
  if (lane === UNFILED_LANE) return { clear_category: true };
  return isFeedbackLane(lane) ? { feedback_lane: lane } : { category_id: lane };
}

/**
 * Where a ticket is filed once it lands in a lane — the two fields of the row.
 *
 * What the board shows before the server answers: a built-in lane and a
 * category never go together.
 *
 * @param lane - The lane's key.
 * @returns The row's category and built-in lane.
 */
export function filedIn(lane: string): Pick<TicketRow, 'category_id' | 'feedback_lane'> {
  if (lane === UNFILED_LANE) return { category_id: null, feedback_lane: null };
  return isFeedbackLane(lane)
    ? { category_id: null, feedback_lane: lane }
    : { category_id: lane, feedback_lane: null };
}
