/**
 * A page of the News feed composed as a magazine's front page (owner, 2026-12-03).
 *
 * Pure: the page's articles and the sheet's column count in, the modules the sheet draws out.
 * Every article is placed once and in the feed's order: a layout varies sizes, never the order
 * (owner's choice, 2026-12-03). A module is rows; a row has its tracks and its cells; a cell, a
 * place in its row and a stack of stories; a story, an article, the role it plays and where its
 * visual stands.
 *
 * - The front opens the page: the lead across two columns, its visual above its words; a side
 *   cell per remaining column, its first story with a visual, the others headlines; a row of
 *   columns, each with its visual, closes it. A selection too short to fill the side cells
 *   opens with its lead across the sheet, its visual beside its words, the rest following as a
 *   tail.
 * - Then a rhythm until the page ends: a feature (its first story across two columns, its
 *   visual beside its words, the others stacked headlines), columns, text-only briefs.
 * - What remains when a module cannot be filled is a row of columns when it holds exactly one
 *   per column, else briefs, joining the briefs just before it: a row of one or two pictures
 *   would stretch them across a sheet made for three or four.
 * - The composition reads the order and the places alone, never what a source declares: the
 *   sheet draws an article's picture in its visual's place, or a plate holding its title when
 *   the source has none.
 *
 * The counts below were tuned at the image (1 024 to 1 920 px); the sheet lets the visual of a
 * story alone in its cell take what its row leaves, so no column ends on a hole.
 */

import type { NewsItem } from '@/types/news';

/** The columns of the sheet: three on a wide screen, four from `NEWS_MAGAZINE_WIDE_QUERY`. */
export type MagazineColumns = 3 | 4;
/** `stack` is a feature's stacked headline, `side` a front's side story. */
export type MagazineRole = 'lead' | 'side' | 'feature' | 'stack' | 'column' | 'brief';
/** Where a story's visual stands (its picture, or its plate), or `null` for words alone. */
export type MagazineVisual = 'above' | 'beside' | null;

export interface MagazineStory {
  item: NewsItem;
  role: MagazineRole;
  visual: MagazineVisual;
}

export interface MagazineCell {
  /** The first track the cell stands on, from 1. */
  start: number;
  span: number;
  /** Read top to bottom. */
  stories: MagazineStory[];
}

export interface MagazineRow {
  /** Equal tracks: a row of fewer stories than the sheet has columns has as many as it holds. */
  tracks: number;
  cells: MagazineCell[];
}

export type MagazineModuleKind = 'front' | 'feature' | 'columns' | 'briefs';

export interface MagazineModule {
  kind: MagazineModuleKind;
  rows: MagazineRow[];
}

/** The columns the lead and a feature's first story span. */
const WIDE_SPAN = 2;
/** The stories of each side cell of the front. */
const FRONT_SIDE_STORIES = 3;
/** The headlines of each stacked cell of a feature. */
const FEATURE_STACK = 2;
/** The briefs of each column. */
const BRIEFS_PER_COLUMN = 2;
/** What follows the front, again and again until the page ends. */
const RHYTHM = ['feature', 'columns', 'briefs'] as const;
type Beat = (typeof RHYTHM)[number];

const BEAT_SIZES: Readonly<Record<Beat, (columns: MagazineColumns) => number>> = {
  feature: columns => 1 + (columns - WIDE_SPAN) * FEATURE_STACK,
  columns: columns => columns,
  briefs: columns => columns * BRIEFS_PER_COLUMN,
};

function story(item: NewsItem, role: MagazineRole, visual: MagazineVisual): MagazineStory {
  return { item, role, visual };
}

/** One story per column of the sheet, each with its visual above its words. */
function columnsRow(items: readonly NewsItem[]): MagazineRow {
  return {
    tracks: items.length,
    cells: items.map((item, index) => ({
      start: index + 1,
      span: 1,
      stories: [story(item, 'column', 'above')],
    })),
  };
}

/**
 * Briefs in rows as wide as the sheet, one per column, read across then down; the last row as
 * wide as it holds (10 on 4: 4, 4, 2), so that no column of briefs ends above another.
 */
function briefsRows(items: readonly NewsItem[], columns: MagazineColumns): MagazineRow[] {
  const rows: MagazineRow[] = [];
  for (let from = 0; from < items.length; from += columns) {
    const row = items.slice(from, from + columns);
    rows.push({
      tracks: row.length,
      cells: row.map((item, index) => ({
        start: index + 1,
        span: 1,
        stories: [story(item, 'brief', null)],
      })),
    });
  }
  return rows;
}

/** What remains of a page: a row of columns when it holds one per column, else briefs. */
function remainderRows(items: readonly NewsItem[], columns: MagazineColumns): MagazineRow[] {
  return items.length === columns ? [columnsRow(items)] : briefsRows(items, columns);
}

/** The cells beside a wide first story, each a stack of `size` stories of one role. */
function stacks(
  items: readonly NewsItem[],
  columns: MagazineColumns,
  size: number,
  role: 'side' | 'stack'
): MagazineCell[] {
  return Array.from({ length: columns - WIDE_SPAN }, (_, index) => ({
    start: WIDE_SPAN + 1 + index,
    span: 1,
    stories: items
      .slice(index * size, (index + 1) * size)
      // A front's side cell opens on a story with its visual; a feature's stack is headlines.
      .map((item, place) => story(item, role, role === 'side' && place === 0 ? 'above' : null)),
  }));
}

/** The front, and how many articles it holds. */
function front(
  items: readonly NewsItem[],
  columns: MagazineColumns
): { module: MagazineModule; used: number } {
  const [lead, ...rest] = items;
  const sideCount = (columns - WIDE_SPAN) * FRONT_SIDE_STORIES;
  if (rest.length < sideCount) {
    // Too short to fill its side cells: the lead across the sheet, the rest as a tail.
    const across = { start: 1, span: columns, stories: [story(lead, 'lead', 'beside')] };
    const after = rest.length > 0 ? remainderRows(rest, columns) : [];
    return {
      module: { kind: 'front', rows: [{ tracks: columns, cells: [across] }, ...after] },
      used: items.length,
    };
  }
  const opening: MagazineRow = {
    tracks: columns,
    cells: [
      { start: 1, span: WIDE_SPAN, stories: [story(lead, 'lead', 'above')] },
      ...stacks(rest, columns, FRONT_SIDE_STORIES, 'side'),
    ],
  };
  const closing = rest.slice(sideCount, sideCount + columns);
  const rows = [opening, ...(closing.length > 0 ? remainderRows(closing, columns) : [])];
  return { module: { kind: 'front', rows }, used: 1 + sideCount + closing.length };
}

function feature(items: readonly NewsItem[], columns: MagazineColumns): MagazineModule {
  const [first, ...rest] = items;
  return {
    kind: 'feature',
    rows: [
      {
        tracks: columns,
        cells: [
          { start: 1, span: WIDE_SPAN, stories: [story(first, 'feature', 'beside')] },
          ...stacks(rest, columns, FEATURE_STACK, 'stack'),
        ],
      },
    ],
  };
}

const BEATS: Readonly<
  Record<Beat, (items: readonly NewsItem[], columns: MagazineColumns) => MagazineModule>
> = {
  feature,
  columns: items => ({ kind: 'columns', rows: [columnsRow(items)] }),
  briefs: (items, columns) => ({ kind: 'briefs', rows: briefsRows(items, columns) }),
};

/**
 * @param items - One page of the feed, in its order.
 * @param columns - The sheet's columns.
 * @returns The modules the sheet draws, holding every article once, in order.
 */
export function composeMagazine(
  items: readonly NewsItem[],
  columns: MagazineColumns
): MagazineModule[] {
  if (items.length === 0) return [];
  const opening = front(items, columns);
  const modules = [opening.module];
  // The articles of the last module when it is briefs: a remainder joins them.
  let briefed: readonly NewsItem[] = [];
  let from = opening.used;
  for (let beat = 0; from < items.length; beat += 1) {
    const kind = RHYTHM[beat % RHYTHM.length];
    const size = BEAT_SIZES[kind](columns);
    const next = items.slice(from, from + size);
    from += next.length;
    if (next.length === size || next.length === columns) {
      const full = next.length === size ? kind : 'columns';
      modules.push(BEATS[full](next, columns));
      briefed = full === 'briefs' ? next : [];
      continue;
    }
    if (briefed.length > 0) modules.pop();
    briefed = [...briefed, ...next];
    modules.push(BEATS.briefs(briefed, columns));
  }
  return modules;
}
