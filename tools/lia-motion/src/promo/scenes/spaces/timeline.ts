/**
 * When everything happens in « Tes espaces à toi », in frames: ONE source for the scenes and for
 * the sound plan (`sound.ts`, which the render script imports without the scenes' JSX).
 *
 * The section lasts 128 beats (3840 frames, `SECTIONS.spaces`): a four-second opener, then five
 * spaces of twelve seconds each, on bar lines (a 4/4 bar is 120 frames). Each space gives its
 * gestures room to be read and holds its result at least two seconds and a half before it
 * leaves (the owner, 2026-11-29: « trop rapide, on n'a pas le temps de lire »).
 */

/** A space's window starts flying in this many frames before its slot, over the previous exit. */
export const LEAD = 12;

/** Where each slot starts in the section, and how long it lasts. */
export const SLOTS = {
  opener: { at: 0, length: 240 },
  writing: { at: 240, length: 720 },
  media: { at: 960, length: 720 },
  theatre: { at: 1680, length: 720 },
  languages: { at: 2400, length: 720 },
  focus: { at: 3120, length: 720 },
} as const;

/** The gestures of each space, in frames from its slot. */
export const WRITING = { typeFrom: 70, typeTo: 150, ask: 200, marks: 250, markStep: 14, markCount: 10, accept: 520 } as const;
export const MEDIA = { star: 170, remind: 330, cinema: 470 } as const;
export const THEATRE = { asked: 30, typeFrom: 100, typeTo: 200, send: 220, pushback: 270, review: 370, coach: 400 } as const;
export const LANGUAGES = { greet: 36, typeFrom: 100, typeTo: 200, send: 225, correct: 275, answer: 380, notebook: 470 } as const;
export const FOCUS = { runFrom: 40, runTo: 380, done: 420, people: [40, 70, 100] } as const;
/** The opener's five tiles, one every twenty-four frames, read before the first window flies in. */
export const OPENER = { title: 4, tiles: [36, 60, 84, 108, 132] } as const;
