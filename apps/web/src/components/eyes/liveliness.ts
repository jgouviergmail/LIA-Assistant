/**
 * How much of a life the person wants their companion to have, and what it remembers of them.
 * Both are the device's, like its size and its place (`stores/eyesWidgetStore.ts`): nothing of
 * this is the account's, nothing of it leaves the browser.
 */

/** It only answers the hand; it plays a little scene now and then; it loves the stage. */
export const LIVELINESS = ['discreet', 'lively', 'theatrical'] as const;
export type Liveliness = (typeof LIVELINESS)[number];
export const DEFAULT_LIVELINESS: Liveliness = 'lively';

export const isLiveliness = (value: unknown): value is Liveliness =>
  typeof value === 'string' && (LIVELINESS as readonly string[]).includes(value);

/** What a companion keeps of the person: how much they were kind to it. */
export interface Bond {
  /** One for a caress, three for a hand given. It never goes down: it bears no grudge. */
  readonly kindness: number;
}
export const NEW_BOND: Bond = { kindness: 0 };

/** Past this, one more caress changes nothing: they are old friends. */
const MOST_KINDNESS = 500;
/** Kindness after which it is two thirds of the way to an old friend. */
const FRIENDSHIP = 25;

export function kinder({ kindness }: Bond, by: number): Bond {
  return { kindness: Math.min(kindness + Math.max(by, 0), MOST_KINDNESS) };
}

/** From 0, never met, to 1, an old friend. */
export const closenessOf = ({ kindness }: Bond) => 1 - Math.exp(-kindness / FRIENDSHIP);

/** A stored value read back: anything unreadable is a first meeting. */
export function readBond(value: unknown): Bond {
  const kindness =
    typeof value === 'object' && value !== null && 'kindness' in value ? value.kindness : 0;
  return typeof kindness === 'number' && Number.isFinite(kindness)
    ? kinder(NEW_BOND, kindness)
    : NEW_BOND;
}
