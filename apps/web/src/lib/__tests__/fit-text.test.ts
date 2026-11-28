import { describe, expect, it } from 'vitest';

import { fitText } from '../fit-text';

describe('a text held to the bound the server enforces', () => {
  it('keeps a text that fits, unchanged', () => {
    expect(fitText('Order at the café', 17)).toBe('Order at the café');
  });

  it('cuts a longer one at a word, the cut marked and counted', () => {
    expect(fitText('Buy cheese and ask the seller for advice', 20)).toBe('Buy cheese and ask…');
    // Never a space before the mark, whatever spaces stood at the cut.
    expect(fitText('Buy cheese and  ask the seller', 20)).toBe('Buy cheese and…');
  });

  it('counts letters as the server does, never UTF-16 units', () => {
    const cheese = '🧀'.repeat(10);
    expect(fitText(cheese, 10)).toBe(cheese);
    expect(Array.from(fitText('🧀'.repeat(12), 10))).toHaveLength(10);
  });

  it('cuts inside a word when no word ends late enough to keep a useful title', () => {
    expect(fitText('Precipitevolissimevolmente', 10)).toBe('Precipite…');
    expect(fitText('A precipitevolissimevolmente', 10)).toBe('A precipi…');
  });
});
