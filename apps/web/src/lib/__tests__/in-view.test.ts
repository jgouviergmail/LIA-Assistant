import { describe, expect, it } from 'vitest';
import { isInView, wasSeen } from '../in-view';

const told = (...crossings: boolean[]) => crossings.map(isIntersecting => ({ isIntersecting }));

describe('several crossings delivered at once', () => {
  it('the last one says where the element is', () => {
    expect(isInView(told(false, true))).toBe(true);
    expect(isInView(told(true, false))).toBe(false);
    expect(isInView(told(true))).toBe(true);
    expect(isInView([])).toBe(false);
  });

  it('any of them says it was seen', () => {
    expect(wasSeen(told(false, true))).toBe(true);
    expect(wasSeen(told(true, false))).toBe(true);
    expect(wasSeen(told(false, false))).toBe(false);
    expect(wasSeen([])).toBe(false);
  });
});
