import { describe, expect, it } from 'vitest';
import { untranslatedCounts } from '../translation-counts';

describe('what a page cannot search yet', () => {
  it('tells the titles a translation still waits for from those only the person retries', () => {
    expect(untranslatedCounts({ unsearchable: 103, untranslatable: 98 })).toEqual({
      waiting: 5,
      untranslatable: 98,
    });
  });

  it('says nothing waits when every unsearchable title is untranslatable', () => {
    expect(untranslatedCounts({ unsearchable: 2, untranslatable: 2 })).toEqual({
      waiting: 0,
      untranslatable: 2,
    });
  });

  it('never counts below zero, whatever a stale page says', () => {
    expect(untranslatedCounts({ unsearchable: 1, untranslatable: 3 }).waiting).toBe(0);
  });
});
