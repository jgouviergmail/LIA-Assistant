import { expect, it } from 'vitest';
import { reedStems } from '../art/garden-motion';

it('moves the same six reed tips while keeping every root fixed and restores the resting geometry', () => {
  const still = reedStems(10),
    breeze = reedStems(2),
    reduced = reedStems(2, true);
  expect(still).toHaveLength(6);
  expect(breeze.map(stem => stem.root)).toEqual(still.map(stem => stem.root));
  expect(breeze.some((stem, i) => stem.tip.x !== still[i].tip.x)).toBe(true);
  expect(reduced).toEqual(still);
});
