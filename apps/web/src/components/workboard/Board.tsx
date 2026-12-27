'use client';
/**
 * The board: always in lanes (ADR-276).
 *
 * One row of the columns per lane — what is filed nowhere, each category, and
 * the two built-in lanes every board carries. The board has ONE shape: a page
 * that leaves no lane to draw, as an API that predates the lanes sends it, is
 * drawn as one lane, what is filed nowhere (`boardLanes`). The lanes are read
 * here, once, from what the SERVER sent; how they are drawn, at either width,
 * is `LaneBoard`'s.
 */
import { useMemo } from 'react';

import { LaneBoard } from '@/components/workboard/LaneBoard';
import type { CardHandlers } from '@/components/workboard/SortableCard';
import { boardLanes, laneKey, readerHasCategories } from '@/lib/workboard/lanes';
import type { LaneRow, TicketRow } from '@/types/workboard';

export { SWIPE_MIN_PX } from '@/components/workboard/board-gestures';

export interface BoardProps extends CardHandlers {
  /** The cards of one column, in board order. */
  column: (status: string) => readonly TicketRow[];
  /** The EXACT count per column, from the server's aggregate. */
  countsByStatus: Record<string, number>;
  /**
   * Told whenever a card is picked up or put down, so the page can hold the
   * background refresh while the gesture lasts.
   */
  onDragActive?: (active: boolean) => void;
  /**
   * The drop. `lane` is the key of the lane the card lands in and is ABSENT
   * when the drop names no lane: a move inside a lane never does.
   */
  onMove: (id: string, status: string, position: number, lane?: string) => void;
  /** The board's lanes, as the server sent them. */
  lanes?: readonly LaneRow[];
  /** Whether a filter narrows the board: an emptied lane is then not drawn. */
  narrowed?: boolean;
  /** Create a ticket straight into a lane, named by its key. */
  onAdd?: (lane: string) => void;
}

export function Board({ lanes, narrowed = false, onAdd, ...board }: BoardProps) {
  const { meId, countsByStatus } = board;
  const views = useMemo(
    () => boardLanes(lanes ?? [], meId, narrowed, countsByStatus),
    [lanes, meId, narrowed, countsByStatus]
  );
  // Every lane the server sent, drawn or not: a fold is remembered for a lane
  // a filter is hiding too. A page that carries none has the one lane drawn.
  const laneKeys = useMemo(
    () => (lanes?.length ? lanes.map(laneKey) : views.map(view => view.key)),
    [lanes, views]
  );
  // What the unfiled lane is called: « to categorize » only for a reader who
  // has a category of their own to file under.
  const categorized = useMemo(() => readerHasCategories(lanes ?? [], meId), [lanes, meId]);
  return (
    <LaneBoard
      {...board}
      lanes={views}
      laneKeys={laneKeys}
      categorized={categorized}
      onAdd={onAdd}
    />
  );
}
