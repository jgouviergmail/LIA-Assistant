import { describe, expect, it } from 'vitest';

import type { QuarterView } from '@/types/language';
import { castName } from '../cast';

const QUARTER: QuarterView = {
  language: 'it',
  venues: [
    {
      id: 'cafe',
      sign: 'Bar Centrale',
      keeper: { id: 'keeper.cafe', name: 'Giulia', greeting: 'Ciao!' },
    },
  ],
  residents: [{ id: 'resident.painter', name: 'Marco', greeting: 'Salve!', role: 'painter' }],
};

describe('the name a character of the quarter goes by', () => {
  it('is the keeper of a venue or a resident of the square, in the practised language', () => {
    expect(castName(QUARTER, 'keeper.cafe')).toBe('Giulia');
    expect(castName(QUARTER, 'resident.painter')).toBe('Marco');
  });

  it('is unknown for nobody, for someone the quarter does not hold, or before it is read', () => {
    expect(castName(QUARTER, null)).toBeNull();
    expect(castName(QUARTER, 'resident.juggler')).toBeNull();
    expect(castName(undefined, 'keeper.cafe')).toBeNull();
  });
});
