import { expect, it } from 'vitest';
import {
  FOUR_COLUMNS,
  FOUR_ROWS,
  landingCell,
  pieceCounts,
  winningCells,
} from '../games/board-insight';

const four = (cells: Record<number, number>) => {
  const board = Array<number>(FOUR_COLUMNS * FOUR_ROWS).fill(0);
  for (const [cell, value] of Object.entries(cells)) board[Number(cell)] = value;
  return board;
};

it('finds the line of three, both lines of a double win, and none on an open board', () => {
  expect(winningCells('tic_tac_toe', Array(9).fill(0))).toEqual([]);
  expect(winningCells('tic_tac_toe', [1, 2, 1, 2, 1, 2, 2, 1, 2])).toEqual([]);
  expect(winningCells('tic_tac_toe', [2, 2, 2, 1, 1, 0, 0, 0, 1])).toEqual([0, 1, 2]);
  expect(winningCells('tic_tac_toe', [1, 2, 0, 2, 1, 0, 0, 2, 1])).toEqual([0, 4, 8]);
  // The last mark closed a row and a diagonal at once: the shared cell is given once.
  expect(winningCells('tic_tac_toe', [1, 1, 1, 2, 1, 2, 1, 2, 0])).toEqual([0, 1, 2, 4, 6]);
});

it('finds four in a row in each of the four directions, and five as one line', () => {
  expect(winningCells('four_in_row', four({}))).toEqual([]);
  expect(winningCells('four_in_row', four({ 35: 1, 36: 1, 37: 1, 38: 1 }))).toEqual([
    35, 36, 37, 38,
  ]);
  expect(winningCells('four_in_row', four({ 14: 2, 21: 2, 28: 2, 35: 2 }))).toEqual([
    14, 21, 28, 35,
  ]);
  expect(winningCells('four_in_row', four({ 14: 1, 22: 1, 30: 1, 38: 1 }))).toEqual([
    14, 22, 30, 38,
  ]);
  expect(winningCells('four_in_row', four({ 17: 2, 23: 2, 29: 2, 35: 2 }))).toEqual([
    17, 23, 29, 35,
  ]);
  expect(winningCells('four_in_row', four({ 35: 1, 36: 1, 37: 1, 38: 1, 39: 1 }))).toEqual([
    35, 36, 37, 38, 39,
  ]);
  // Three of a kind, or four broken by the other side, is no line.
  expect(winningCells('four_in_row', four({ 35: 1, 36: 1, 37: 1 }))).toEqual([]);
  expect(winningCells('four_in_row', four({ 35: 1, 36: 1, 37: 2, 38: 1, 39: 1 }))).toEqual([]);
});

it('never reads a line across the edge of the frame', () => {
  // The end of one row and the start of the next are neighbours in the list only.
  expect(winningCells('four_in_row', four({ 5: 1, 6: 1, 7: 1, 8: 1 }))).toEqual([]);
  // A diagonal that would leave by the left side, and one by the right.
  expect(winningCells('four_in_row', four({ 2: 2, 8: 2, 14: 2, 20: 2 }))).toEqual([]);
  expect(winningCells('four_in_row', four({ 4: 2, 12: 2, 20: 2, 28: 2 }))).toEqual([]);
});

it('reads no line where pieces are counted, and counts them', () => {
  const board = Array<number>(64).fill(1);
  expect(winningCells('reversi', board)).toEqual([]);
  expect(pieceCounts(board)).toEqual([64, 0]);
  board.fill(2, 0, 20);
  board[63] = 0;
  expect(pieceCounts(board)).toEqual([43, 20]);
  expect(pieceCounts([])).toEqual([0, 0]);
});

it('lands a dropped piece on the lowest empty cell of its column, or nowhere', () => {
  const board = four({ 35: 1, 28: 2, 21: 1 });
  expect(landingCell(board, 0)).toBe(14);
  expect(landingCell(board, 1)).toBe(36);
  expect(landingCell(board, 6)).toBe(41);
  for (let row = 0; row < FOUR_ROWS; row++) board[row * FOUR_COLUMNS + 3] = 1;
  expect(landingCell(board, 3)).toBeNull();
  for (const column of [-1, 7, 1.5, Number.NaN]) expect(landingCell(board, column)).toBeNull();
});
