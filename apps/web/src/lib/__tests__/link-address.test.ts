/**
 * The address a link points at, as people type it: one reading for the mail composer and
 * Rédaction (owner request 2026-12-03).
 */
import { describe, expect, it } from 'vitest';

import { linkOf } from '../link-address';

describe('linkOf', () => {
  it.each([
    ['https://example.org/a', 'https://example.org/a'],
    ['HTTP://example.org', 'HTTP://example.org'],
    ['mailto:ana@example.org', 'mailto:ana@example.org'],
    ['example.org/a', 'https://example.org/a'],
    ['  example.org  ', 'https://example.org'],
    ['ana@example.org', 'mailto:ana@example.org'],
  ])('reads %s as an address people can follow', (typed, address) => {
    expect(linkOf(typed)).toBe(address);
  });

  it.each(['', '   ', 'javascript:alert(1)', 'data:text/html,x', 'vbscript:x', 'file:///etc'])(
    'refuses %j',
    typed => {
      expect(linkOf(typed)).toBeNull();
    }
  );
});
