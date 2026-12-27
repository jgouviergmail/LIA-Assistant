/**
 * The board's lanes, as a pure model.
 *
 * A lane is where a ticket is filed: nowhere yet, under a category, or in one
 * of the two built-in lanes the administration holds. Every case below is a
 * way the lanes could lie or lose something: an empty lane hidden while nothing
 * narrows the board (where would a card be dropped?), a ticket vanishing
 * because its category was deleted a second ago, three lanes drawn under one
 * key because two of them have no category, a holder offered a lane the server
 * will refuse, a stripe pattern that breaks when a lane is hidden.
 */
import { describe, it, expect } from 'vitest';

import { makeTicket } from '@/__tests__/factories';
import {
  UNFILED_LANE,
  boardLanes,
  canFile,
  categoryNamer,
  feedbackLanesOf,
  filedIn,
  handsToAdministration,
  isFeedbackLane,
  knownLanes,
  laneFilter,
  laneKey,
  laneLabel,
  laneOf,
  laneOptions,
  lanePatch,
  laneViews,
  ownCategories,
  readerHasCategories,
  ticketsOfCell,
  unfiledLabel,
} from '@/lib/workboard/lanes';
import { FEEDBACK_LANES, type LaneRow } from '@/types/workboard';

const ME = 'me';
const PEER = 'peer';

function lane(
  category_id: string | null,
  counts: Record<string, number> = {},
  owner_user_id: string | null = category_id === null ? null : ME
): LaneRow {
  return {
    category_id,
    name: category_id === null ? null : `Name of ${category_id}`,
    owner_user_id,
    counts_by_status: { idea: 0, todo: 0, done: 0, ...counts },
  };
}

/** A built-in lane, as the API sends one: no category, no name, nobody's. */
function builtIn(feedback_lane: string, counts: Record<string, number> = {}): LaneRow {
  return { ...lane(null, counts), feedback_lane };
}

/** A board as every account receives it: what is filed nowhere, its categories, the two built-in lanes. */
function board(...categories: LaneRow[]): LaneRow[] {
  return [lane(null), ...categories, builtIn('ideas'), builtIn('bugs')];
}

/** The translator of these tests: the key itself, so a wrong key is read. */
const t = (key: string) => key;

describe('a lane’s key', () => {
  it('is one of three things that cannot be mistaken for one another', () => {
    expect(laneKey(lane(null))).toBe(UNFILED_LANE);
    expect(laneKey(lane('home'))).toBe('home');
    expect(laneKey(builtIn('bugs'))).toBe('bugs');
  });

  it('reads a ticket the way it reads a lane', () => {
    expect(laneKey(makeTicket({ category_id: 'home' }))).toBe('home');
    expect(laneKey(makeTicket({ category_id: null }))).toBe(UNFILED_LANE);
    expect(laneKey(makeTicket({ category_id: null, feedback_lane: 'ideas' }))).toBe('ideas');
  });

  it('never holds the colon a cell’s droppable id is cut on', () => {
    for (const key of [UNFILED_LANE, ...FEEDBACK_LANES]) expect(key).not.toContain(':');
  });

  it('knows the two built-in lanes, and nothing else, as built-in', () => {
    expect(FEEDBACK_LANES.every(isFeedbackLane)).toBe(true);
    for (const other of [UNFILED_LANE, 'home', '', null, undefined, 'praise']) {
      expect(isFeedbackLane(other)).toBe(false);
    }
  });
});

describe('laneViews', () => {
  it('draws nothing for a page that carries no lane', () => {
    expect(laneViews([], ME, false)).toEqual([]);
  });

  it('gives each lane a key of its own — three lanes without a category are three lanes', () => {
    const views = laneViews(board(lane('home')), ME, false);
    expect(views.map(view => view.key)).toEqual([UNFILED_LANE, 'home', 'ideas', 'bugs']);
    expect(new Set(views.map(view => view.key)).size).toBe(views.length);
  });

  it('draws the two built-in lanes on a board with no category at all', () => {
    const views = laneViews(board(), ME, false);
    expect(views.map(view => view.key)).toEqual([UNFILED_LANE, 'ideas', 'bugs']);
  });

  it('says what each lane is: a category, a built-in lane, or neither', () => {
    const views = laneViews(board(lane('home')), ME, false);
    expect(views.map(view => [view.categoryId, view.feedbackLane, view.name])).toEqual([
      [null, null, null],
      ['home', null, 'Name of home'],
      [null, 'ideas', null],
      [null, 'bugs', null],
    ]);
  });

  it('keeps the order the server gave and sums each lane exactly', () => {
    const views = laneViews(
      [lane(null, { todo: 2 }), lane('home', { todo: 1, done: 3 }), builtIn('bugs', { todo: 5 })],
      ME,
      false
    );
    expect(views.map(view => view.total)).toEqual([2, 4, 5]);
  });

  it('keeps an empty lane while nothing narrows the board — it is where a card is dropped', () => {
    const views = laneViews(board(lane('home')), ME, false);
    expect(views.map(view => view.total)).toEqual([0, 0, 0, 0]);
  });

  it('hides the lanes a filter left empty, the built-in ones like the others', () => {
    const views = laneViews(
      [lane(null), lane('home', { todo: 1 }), lane('work'), builtIn('ideas'), builtIn('bugs')],
      ME,
      true
    );
    expect(views.map(view => view.key)).toEqual(['home']);
  });

  it('numbers the stripes over the lanes DRAWN, so the grounds keep alternating', () => {
    const views = laneViews(
      [lane(null), lane('a', { todo: 1 }), lane('b'), builtIn('bugs', { todo: 1 })],
      ME,
      true
    );
    expect(views.map(view => [view.key, view.stripe])).toEqual([
      ['a', 0],
      ['bugs', 1],
    ]);
  });

  it('marks as the reader’s the lanes they may file in: not somebody else’s category', () => {
    const views = laneViews(
      [lane(null), lane('home'), lane('shared', {}, PEER), builtIn('ideas'), builtIn('bugs')],
      ME,
      false
    );
    expect(views.map(view => view.mine)).toEqual([true, true, false, true, true]);
  });

  it('does not draw a built-in lane this build cannot name', () => {
    // Its tickets are then shown in the unfiled lane rather than under a blank.
    const views = laneViews([lane(null), builtIn('praise', { todo: 1 })], ME, false);
    expect(views.map(view => view.key)).toEqual([UNFILED_LANE]);
  });
});

describe('the lanes the board draws', () => {
  /** The board's own figures: what the page counts per column, every lane together. */
  const COUNTS = { idea: 0, todo: 3, done: 1 };

  it('are the page’s own lanes whenever one of them is drawn', () => {
    const page = board(lane('home', { todo: 3, done: 1 }));
    expect(boardLanes(page, ME, false, COUNTS)).toEqual(laneViews(page, ME, false));
    expect(boardLanes(page, ME, true, COUNTS)).toEqual(laneViews(page, ME, true));
  });

  it('are ONE lane when the page carries none: what is filed nowhere, counted as the board is', () => {
    // A page from an API that predates the lanes. The board has one shape, so
    // such a page is drawn as the lane every one of its tickets belongs to.
    expect(boardLanes([], ME, false, COUNTS)).toEqual([
      {
        key: UNFILED_LANE,
        categoryId: null,
        feedbackLane: null,
        name: null,
        ownerUserId: null,
        mine: true,
        countsByStatus: COUNTS,
        total: 4,
        stripe: 0,
      },
    ]);
  });

  it('are that one lane when a filter kept only tickets of a lane this build cannot name', () => {
    // The page counts them under a lane nothing draws, and their cards fall in
    // the unfiled lane (`laneOf`) — which the filter had emptied, so hidden.
    const page = [lane(null), builtIn('praise', { todo: 3, done: 1 })];
    expect(laneViews(page, ME, true)).toEqual([]);
    expect(boardLanes(page, ME, true, COUNTS).map(view => [view.key, view.total])).toEqual([
      [UNFILED_LANE, 4],
    ]);
  });
});

describe('how a lane reads', () => {
  const [unfiled, home, ideas, bugs] = laneViews(board(lane('home')), ME, false);

  it('names a category by its own name and a built-in lane by the locale', () => {
    expect(laneLabel(home!, t, true)).toBe('Name of home');
    expect(laneLabel(ideas!, t, true)).toBe('workboard.lanes.ideas');
    expect(laneLabel(bugs!, t, true)).toBe('workboard.lanes.bugs');
  });

  it('calls the unfiled lane « to categorize » only for a reader who has a category', () => {
    expect(laneLabel(unfiled!, t, true)).toBe('workboard.lanes.unfiled');
    expect(laneLabel(unfiled!, t, false)).toBe('workboard.lanes.tickets');
    // ONE wording for the lane and for every list that offers it.
    expect(unfiledLabel(t, true)).toBe(laneLabel(unfiled!, t, true));
    expect(unfiledLabel(t, false)).toBe(laneLabel(unfiled!, t, false));
  });

  it('says whether the READER has a category to file under', () => {
    expect(readerHasCategories(board(lane('home')), ME)).toBe(true);
    // The two built-in lanes are no category: such a board has none.
    expect(readerHasCategories(board(), ME)).toBe(false);
    expect(readerHasCategories([], ME)).toBe(false);
    // Somebody else's category in sight is nowhere the reader can file.
    expect(readerHasCategories(board(lane('site', {}, PEER)), ME)).toBe(false);
    expect(readerHasCategories(board(lane('home')), undefined)).toBe(false);
  });
});

describe('laneOf', () => {
  const known = knownLanes(laneViews(board(lane('home')), ME, false));

  it('reads where the ticket is filed', () => {
    expect(laneOf(makeTicket({ category_id: 'home' }), known)).toBe('home');
    expect(laneOf(makeTicket({ category_id: null }), known)).toBe(UNFILED_LANE);
    expect(laneOf(makeTicket({ category_id: null, feedback_lane: 'bugs' }), known)).toBe('bugs');
  });

  it('sends a ticket whose category is not on the board to the unfiled lane', () => {
    // The category was deleted a moment ago and the page has not been read
    // again yet: the card must stay on screen, never fall between two lanes.
    expect(laneOf(makeTicket({ category_id: 'gone' }), known)).toBe(UNFILED_LANE);
  });

  it('sends a ticket of a lane that is not drawn to the unfiled lane', () => {
    const narrowed = knownLanes(laneViews([lane(null, { todo: 1 }), builtIn('bugs')], ME, true));
    const filed = makeTicket({ category_id: null, feedback_lane: 'bugs' });
    expect(laneOf(filed, narrowed)).toBe(UNFILED_LANE);
  });
});

describe('ticketsOfCell', () => {
  const known = new Set([UNFILED_LANE, 'home', 'ideas', 'bugs']);
  const column = [
    makeTicket({ id: 'a', category_id: 'home' }),
    makeTicket({ id: 'b', category_id: null }),
    makeTicket({ id: 'c', category_id: 'home' }),
    makeTicket({ id: 'd', category_id: 'gone' }),
    makeTicket({ id: 'e', category_id: null, feedback_lane: 'bugs' }),
  ];

  it('keeps the column’s own order inside a lane', () => {
    expect(ticketsOfCell(column, 'home', known).map(row => row.id)).toEqual(['a', 'c']);
  });

  it('gathers the unfiled and the orphaned in the unfiled lane — and nothing filed elsewhere', () => {
    expect(ticketsOfCell(column, UNFILED_LANE, known).map(row => row.id)).toEqual(['b', 'd']);
  });

  it('shows a ticket of a built-in lane there, and only there', () => {
    expect(ticketsOfCell(column, 'bugs', known).map(row => row.id)).toEqual(['e']);
    expect(ticketsOfCell(column, 'ideas', known)).toEqual([]);
  });
});

describe('canFile', () => {
  const mine = { key: 'home', mine: true };
  const unfiled = { key: UNFILED_LANE, mine: true };
  const theirs = { key: 'shared', mine: false };
  const bugs = { key: 'bugs', mine: true };

  it('lets the owner file a ticket under their own lanes or under nothing', () => {
    expect(canFile(UNFILED_LANE, true, mine)).toBe(true);
    expect(canFile('home', true, unfiled)).toBe(true);
  });

  it('lets the owner file a ticket in a built-in lane, and take it back out', () => {
    expect(canFile('home', true, bugs)).toBe(true);
    expect(canFile('bugs', true, mine)).toBe(true);
    expect(canFile('bugs', true, unfiled)).toBe(true);
  });

  it('never offers somebody else’s lane, even to the owner of the ticket', () => {
    expect(canFile(UNFILED_LANE, true, theirs)).toBe(false);
  });

  it('lets a holder move a ticket inside its own lane and nowhere else', () => {
    expect(canFile('shared', false, theirs)).toBe(true);
    expect(canFile('shared', false, mine)).toBe(false);
    expect(canFile('shared', false, unfiled)).toBe(false);
  });

  it('lets an administrator move another account’s ticket inside its lane, never out of it', () => {
    expect(canFile('bugs', false, bugs)).toBe(true);
    expect(canFile('bugs', false, unfiled)).toBe(false);
    expect(canFile('bugs', false, { key: 'ideas', mine: true })).toBe(false);
  });
});

describe('the write that files a ticket', () => {
  it('names the category, or says to clear it — never a null the API reads as « unchanged »', () => {
    expect(lanePatch('home')).toEqual({ category_id: 'home' });
    expect(lanePatch(UNFILED_LANE)).toEqual({ clear_category: true });
  });

  it('names a built-in lane by its own field, and no category beside it', () => {
    expect(lanePatch('ideas')).toEqual({ feedback_lane: 'ideas' });
    expect(lanePatch('bugs')).toEqual({ feedback_lane: 'bugs' });
  });

  it('says where the row is filed once it lands: a category and a built-in lane never go together', () => {
    expect(filedIn('home')).toEqual({ category_id: 'home', feedback_lane: null });
    expect(filedIn('bugs')).toEqual({ category_id: null, feedback_lane: 'bugs' });
    expect(filedIn(UNFILED_LANE)).toEqual({ category_id: null, feedback_lane: null });
  });

  it('narrows the board to one lane, by the filter that lane has', () => {
    const [unfiled, home, ideas] = laneViews(board(lane('home')), ME, false);
    expect(laneFilter(unfiled!)).toEqual({ uncategorized: true });
    expect(laneFilter(home!)).toEqual({ category: ['home'] });
    expect(laneFilter(ideas!)).toEqual({ feedback_lane: ['ideas'] });
  });
});

describe('the one move that gives a ticket to other people', () => {
  const plain = makeTicket({ category_id: 'home' });
  const report = makeTicket({ category_id: null, feedback_lane: 'bugs' });

  it('is entering a built-in lane, from a category or from nowhere', () => {
    for (const key of FEEDBACK_LANES) {
      expect(handsToAdministration(plain, key)).toBe(true);
      expect(handsToAdministration(makeTicket({ category_id: null }), key)).toBe(true);
    }
  });

  it('is no other move: the administrators already read it, or never will', () => {
    expect(handsToAdministration(report, 'ideas')).toBe(false);
    expect(handsToAdministration(report, 'bugs')).toBe(false);
    expect(handsToAdministration(report, UNFILED_LANE)).toBe(false);
    expect(handsToAdministration(plain, UNFILED_LANE)).toBe(false);
    expect(handsToAdministration(plain, 'work')).toBe(false);
  });

  it('is not leaving a built-in lane this build cannot name: they hold it already', () => {
    const unknown = makeTicket({ category_id: null, feedback_lane: 'praise' });
    expect(handsToAdministration(unknown, 'bugs')).toBe(false);
  });
});

describe('knownLanes', () => {
  it('holds the lanes DRAWN, by key', () => {
    const drawn = laneViews(
      [lane(null, { todo: 1 }), lane('home', { todo: 1 }), lane('work'), builtIn('bugs')],
      ME,
      true
    );
    // `work` and `bugs` are empty under a filter: they are not drawn, so a
    // card filed there has no lane on screen and falls in the unfiled one.
    expect([...knownLanes(drawn)]).toEqual([UNFILED_LANE, 'home']);
  });
});

describe('what the lanes say of the categories', () => {
  // The board's own payload names every category in sight, so the lists that
  // offer them read it rather than asking the server a second time.
  const lanes = [
    lane(null, { todo: 1 }),
    lane('home', { todo: 2 }),
    lane('work'),
    lane('shared', { todo: 1 }, PEER),
    builtIn('ideas'),
    builtIn('bugs', { todo: 3 }),
  ];

  it('gives the reader’s OWN categories, in order — never a built-in lane', () => {
    expect(ownCategories(lanes, ME)).toEqual([
      { id: 'home', name: 'Name of home' },
      { id: 'work', name: 'Name of work' },
    ]);
  });

  it('gives nobody’s categories to a reader it cannot identify', () => {
    expect(ownCategories(lanes, undefined)).toEqual([]);
  });

  it('offers every category to narrow to, and says whose somebody else’s is', () => {
    const ownerName = (userId: string) => (userId === PEER ? 'Marie' : 'someone');
    expect(laneOptions(lanes, ME, ownerName)).toEqual([
      { id: 'home', name: 'Name of home' },
      { id: 'work', name: 'Name of work' },
      { id: 'shared', name: 'Name of shared · Marie' },
    ]);
  });

  it('names a category of the board, and nothing else', () => {
    const nameOf = categoryNamer(lanes);
    expect(nameOf('shared')).toBe('Name of shared');
    expect(nameOf('gone')).toBeUndefined();
    expect(nameOf('bugs')).toBeUndefined();
  });

  it('gives the built-in lanes the page carries, in its order', () => {
    expect(feedbackLanesOf(lanes)).toEqual(['ideas', 'bugs']);
    // A page from an API that predates them carries none.
    expect(feedbackLanesOf([lane(null), lane('home')])).toEqual([]);
    expect(feedbackLanesOf([builtIn('praise')])).toEqual([]);
  });
});
