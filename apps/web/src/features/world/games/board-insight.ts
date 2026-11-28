/**
 * What a board shows beyond its cells: the line that won, how many pieces each side
 * holds, where a dropped piece would land. Reading aids for the confirmed board only:
 * the server alone decides moves and results, and nothing here is sent anywhere.
 */
import type { GameKind } from '../game-catalogue';

export const FOUR_COLUMNS = 7;
export const FOUR_ROWS = 6;

const THREE_LINES: readonly (readonly number[])[] = [
  [0, 1, 2],
  [3, 4, 5],
  [6, 7, 8],
  [0, 3, 6],
  [1, 4, 7],
  [2, 5, 8],
  [0, 4, 8],
  [2, 4, 6],
];
/** Right, down, and the two diagonals: every line of four is read from its first cell. */
const FOUR_DIRECTIONS: readonly (readonly [column: number, row: number])[] = [
  [1, 0],
  [0, 1],
  [1, 1],
  [-1, 1],
];

function lineOfFour(
  board: readonly number[],
  start: number,
  [dc, dr]: readonly [number, number]
): number[] {
  const column = start % FOUR_COLUMNS,
    row = Math.floor(start / FOUR_COLUMNS);
  const cells: number[] = [];
  for (let step = 0; step < 4; step++) {
    const c = column + dc * step,
      r = row + dr * step;
    if (c < 0 || c >= FOUR_COLUMNS || r >= FOUR_ROWS) return [];
    cells.push(r * FOUR_COLUMNS + c);
  }
  return cells.every(cell => board[cell] === board[start]) ? cells : [];
}

/** The cells of every winning line on the board, each once; none while nobody has won. */
export function winningCells(kind: GameKind, board: readonly number[]): number[] {
  const found = new Set<number>();
  if (kind === 'tic_tac_toe') {
    for (const line of THREE_LINES)
      if (board[line[0]] && line.every(cell => board[cell] === board[line[0]]))
        line.forEach(cell => found.add(cell));
  } else if (kind === 'four_in_row') {
    board.forEach((value, start) => {
      if (!value) return;
      for (const direction of FOUR_DIRECTIONS)
        lineOfFour(board, start, direction).forEach(cell => found.add(cell));
    });
  }
  return [...found].sort((a, b) => a - b);
}

/** How many pieces the first and the second side hold. */
export function pieceCounts(board: readonly number[]): [first: number, second: number] {
  let first = 0,
    second = 0;
  for (const value of board) {
    if (value === 1) first++;
    else if (value === 2) second++;
  }
  return [first, second];
}

/** The cell a piece dropped in this column would come to rest in; null when the column is full. */
export function landingCell(board: readonly number[], column: number): number | null {
  if (!Number.isInteger(column) || column < 0 || column >= FOUR_COLUMNS) return null;
  for (let row = FOUR_ROWS - 1; row >= 0; row--) {
    const cell = row * FOUR_COLUMNS + column;
    if (!board[cell]) return cell;
  }
  return null;
}
