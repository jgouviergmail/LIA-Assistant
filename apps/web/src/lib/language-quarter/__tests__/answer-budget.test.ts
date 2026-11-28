import { describe, expect, it } from 'vitest';

import type { AnswerGrade } from '@/types/language';

import { grade } from '../answers';

function referenceDistance(left: string, right: string): number {
  const a = Array.from(left);
  const b = Array.from(right);
  const table = Array.from({ length: a.length + 1 }, () => Array<number>(b.length + 1).fill(0));
  for (let row = 0; row <= a.length; row++) table[row][0] = row;
  for (let column = 0; column <= b.length; column++) table[0][column] = column;
  for (let row = 1; row <= a.length; row++) {
    for (let column = 1; column <= b.length; column++) {
      table[row][column] = Math.min(
        table[row - 1][column] + 1,
        table[row][column - 1] + 1,
        table[row - 1][column - 1] + (a[row - 1] === b[column - 1] ? 0 : 1)
      );
    }
  }
  return table[a.length][b.length];
}

function forms(prefix: string): string[] {
  let layer = [''];
  const result = [prefix];
  for (let length = 1; length <= 3; length++) {
    layer = layer.flatMap(word => ['a', 'b', '𠀀'].map(letter => word + letter));
    result.push(...layer.map(word => prefix + word));
  }
  return result;
}

function expectedGrade(target: string, given: string): AnswerGrade {
  if (!given) return 'wrong';
  if (target === given) return 'exact';
  const length = Array.from(target).length;
  const allowance = length < 5 ? 0 : length < 12 ? 1 : 2;
  return referenceDistance(target, given) <= allowance ? 'typo' : 'wrong';
}

describe('local answer correction preserves its unrestricted edit-distance oracle', () => {
  it.each(['', 'prefix', 'longerprefix'])('covers every edit shape after %j', prefix => {
    for (const target of forms(prefix)) {
      for (const given of forms(prefix)) {
        expect(grade([target], given, 'en'), JSON.stringify({ target, given })).toBe(
          expectedGrade(target, given)
        );
      }
    }
  });
});
