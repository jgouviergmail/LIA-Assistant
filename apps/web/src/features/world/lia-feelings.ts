/**
 * What may cross the companion's face in the world. A feeling is a passing show on its
 * visor, set off by where LIA is or by what just happened beside it: never a state of the
 * account, never stored, never sent.
 */
export const LIA_FEELINGS = [
  'plain',
  'glad',
  'love',
  'startled',
  'dizzy',
  'cross',
  'cheeky',
  'curious',
  'dozing',
  'music',
  'wonder',
] as const;
export type LiaFeeling = (typeof LIA_FEELINGS)[number];

/** A feeling asked of the presentation: what to show, and for how many seconds. */
export interface LiaFeelingCue {
  feeling: LiaFeeling;
  seconds: number;
}
