/**
 * When everything happens in « Tes espaces à toi », in frames: ONE source for the scenes and for
 * the sound plan (`sound.ts`, which the render script imports without the scenes' JSX).
 *
 * The section lasts 80 beats (2400 frames, `SECTIONS.spaces`): a two-second opener, then five
 * spaces on bar lines (a 4/4 bar is 120 frames): four of eight seconds, Focus of six.
 */

/** A space's window starts flying in this many frames before its slot, over the previous exit. */
export const LEAD = 12;

/** Where each slot starts in the section, and how long it lasts. */
export const SLOTS = {
  opener: { at: 0, length: 120 },
  writing: { at: 120, length: 480 },
  media: { at: 600, length: 480 },
  theatre: { at: 1080, length: 480 },
  languages: { at: 1560, length: 480 },
  focus: { at: 2040, length: 360 },
} as const;

/** The gestures of each space, in frames from its slot. */
export const WRITING = { ask: 118, marks: 176, markStep: 9, markCount: 10, accept: 338 } as const;
export const MEDIA = { star: 132, remind: 222, cinema: 316 } as const;
export const THEATRE = { asked: 30, typeFrom: 70, typeTo: 132, send: 150, pushback: 190, review: 268, coach: 290 } as const;
export const LANGUAGES = { greet: 26, typeFrom: 62, typeTo: 128, send: 142, correct: 172, answer: 214, notebook: 300 } as const;
export const FOCUS = { runFrom: 26, runTo: 196, done: 232, people: [30, 40, 50] } as const;
/** The opener's five tiles, one every eighteen frames. */
export const OPENER = { title: 4, tiles: [20, 38, 56, 74, 92] } as const;
