/** Small curves of time, shared by everything that moves around a 3D companion. */

export const TURN = Math.PI * 2;
export const DEGREES = Math.PI / 180;

export const finite = (value: number) => (Number.isFinite(value) ? value : 0);
/** Between two limits; what is no number counts for nothing. */
export const clamp = (value: number, low: number, high: number) =>
  Math.min(Math.max(finite(value), low), high);
/** No further than this, one way or the other. */
export const within = (value: number, most: number) => clamp(value, -most, most);
export const unit = (value: number) => clamp(value, 0, 1);
export const smooth = (value: number) => {
  const x = unit(value);
  return x * x * (3 - 2 * x);
};
/** Where a value stands between two others, from 0 to 1. */
export const between = (value: number, from: number, to: number) =>
  unit((value - from) / (to - from));
export const mix = (a: number, b: number, share: number) => a + (b - a) * share;

/** What is left of a phase once its whole turns are taken away. */
export const wrapped = (phase: number) => phase - Math.floor(phase);

/** Grow past the size, then settle: how a toy opens. */
export const pop = (value: number, spring = 0.14) => {
  const x = unit(value);
  return smooth(x) + spring * Math.sin(Math.PI * x) * x;
};

/** In, held, then out: 0 at both ends. */
export const visit = (t: number, into: number, out: number) =>
  Math.min(unit(t / into), unit((1 - t) / out));

/** A fixed, even scatter: the same seed always lands in the same place. */
export const scatter = (seed: number) => wrapped(Math.sin(seed * 127.1 + 11.7) * 43758.5453);
