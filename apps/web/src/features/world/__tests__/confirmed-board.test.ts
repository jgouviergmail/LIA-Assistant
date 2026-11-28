import { expect, it } from 'vitest';
import { changedCells, type BoardFrame } from '../games/confirmed-board';

const frame: BoardFrame = { generation: 'owner:1', round: 'round', revision: 1, board: [0, 1, 2] };
it('reports only changes in a later continuous confirmed revision', () => {
  expect(changedCells(frame, { ...frame, revision: 2, board: [1, 2, 2] })).toEqual([0, 1]);
  expect(changedCells(frame, { ...frame, revision: 2 })).toEqual([]);
  expect(changedCells(frame, frame)).toEqual([]);
  expect(changedCells(frame, { ...frame, revision: 4, board: [1, 1, 2] })).toEqual([]);
});
it('settles initial, rejoined, replaced and older boards without animation', () => {
  expect(changedCells(null, frame)).toEqual([]);
  expect(
    changedCells(frame, { ...frame, generation: 'owner:2', revision: 2, board: [1, 1, 2] })
  ).toEqual([]);
  expect(changedCells(frame, { ...frame, round: 'next', revision: 2, board: [1, 1, 2] })).toEqual(
    []
  );
  expect(changedCells(frame, { ...frame, revision: 0, board: [1, 1, 2] })).toEqual([]);
});
