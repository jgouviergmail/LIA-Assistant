/**
 * The first step greets the person by name. The account holds ONE string, in
 * the order the sign-up form asks for (« Jean Dupont »): its first word is the
 * name to say. A name the account does not hold is not guessed.
 */
import { describe, expect, it } from 'vitest';

import { firstNameOf } from '../steps/first-name';

describe('firstNameOf', () => {
  it.each([
    ['Alex Martin', 'Alex'],
    ['  Alex  ', 'Alex'],
    ['Alex\u00a0Martin', 'Alex'],
    ['Jean-Pierre Dupont', 'Jean-Pierre'],
    ['王小明', '王小明'],
  ])('reads the first word of %j', (name, expected) => {
    expect(firstNameOf(name)).toBe(expected);
  });

  it.each([[''], ['   '], [null], [undefined]])('finds no name in %j', name => {
    expect(firstNameOf(name)).toBeNull();
  });
});
