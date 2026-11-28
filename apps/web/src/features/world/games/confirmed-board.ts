/** Compare only snapshots belonging to the same uninterrupted round. */
export interface BoardFrame {
  generation: string;
  round: string;
  revision: number;
  board: readonly number[];
}
export function changedCells(previous: BoardFrame | null, next: BoardFrame): number[] {
  if (
    !previous ||
    previous.generation !== next.generation ||
    previous.round !== next.round ||
    next.revision !== previous.revision + 1 ||
    previous.board.length !== next.board.length
  )
    return [];
  return next.board.flatMap((value, index) => (value !== previous.board[index] ? [index] : []));
}
