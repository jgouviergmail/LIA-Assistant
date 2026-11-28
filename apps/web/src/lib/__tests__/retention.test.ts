import { describe, expect, it } from 'vitest';
import { stillReadable } from '@/lib/retention';

const NOW = Date.parse('2026-11-18T14:00:00Z');

describe('stillReadable', () => {
  it('reads a record kept until its owner deletes it, whenever it is asked', () => {
    expect(stillReadable(null, NOW)).toBe(true);
    expect(stillReadable(null, NOW + 10 * 365 * 86_400_000)).toBe(true);
  });

  it('reads a record with a deadline until that deadline, never after', () => {
    expect(stillReadable('2026-11-18T14:00:01Z', NOW)).toBe(true);
    expect(stillReadable('2026-11-18T14:00:00Z', NOW)).toBe(false);
    expect(stillReadable('2026-11-17T14:00:00Z', NOW)).toBe(false);
  });
});
