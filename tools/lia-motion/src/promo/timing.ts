/**
 * Clock of the promotional film.
 *
 * The soundtrack (`public/audio/promo/lia-promo-music.mp3`, an original
 * instrumental generated for this film) was measured, not assumed: kick
 * attacks land on whole and half seconds and a dynamic-programming beat
 * tracker reads 120.0 BPM with a 2-3 ms spread per 8-second window
 * (`exports/lia-motion/promo/audio-takes/`). One beat is therefore exactly
 * 30 frames at 60 fps and one 4/4 bar 120 frames, with beat 0 at frame 0.
 *
 * Measured landmarks of that recording (seconds): filtered intro 0-8, drop
 * 8.0, full groove 8-40 with a fill at 23-24, riser 39-40, breakdown 40-48,
 * full 48-55, fill 55-57, full 57-71, riser 71-72, build 72-76, final hit
 * 76.0, ring-out to silence at 82.
 *
 * The film plays the recording with bars repeated on bar lines (`MUSIC_EDIT`):
 * the groove of 22-38 s twice more after 38 s (seam 0.996 similar), and the
 * two-bar alternation of 58-66 s twice after 66 s (0.997). The inbox keeps the
 * riser of 38-40 s, which now opens the spaces' forty seconds on the full bars
 * of 58-66 s, twice, then the groove of 16-40 s, whose own riser leads into the
 * breakdown. Seams measured as the cosine of the second after each cut against
 * the second after its jump (2026-11-29: 40 -> 58 0.963 with the +2.6 dB lift a
 * riser releases into, 66 -> 58 0.992, 66 -> 16 0.972; the accepted 38 -> 22
 * reads 0.937 on that measure). The film lasts 170 s; its landmarks: drop 8,
 * the groove's fill 55-56 into the inbox scene (56-72), riser 71-72 into the
 * spaces (72-112), the groove's fill 95-96, riser 111-112 into the breakdown
 * 112-120 (« Elle anticipe »), fill 127-129 into « Partout avec toi », riser
 * 159-160, build 160-164 under « Tout est relié », final hit 164.0 on the
 * closing line, silence at 170.
 */

export const FPS = 60;
export const WIDTH = 1920;
export const HEIGHT = 1080;
/** Frames per beat at 120 BPM and 60 fps. */
export const BEAT = 30;
export const BAR = 4 * BEAT;
export const DURATION_SECONDS = 170;
export const TOTAL_FRAMES = DURATION_SECONDS * FPS;

/** Frame of a beat counted from the start of the film (fractions allowed). */
export const beat = (n: number): number => Math.round(n * BEAT);

export type SectionId =
  | 'hook'
  | 'reveal'
  | 'context'
  | 'know'
  | 'action'
  | 'act'
  | 'inbox'
  | 'spaces'
  | 'anticipate'
  | 'foresee'
  | 'devices'
  | 'channels'
  | 'circle'
  | 'control'
  | 'linked'
  | 'outro';

/** Start beat and length in beats of each section, on the measured grid. */
export const SECTIONS: Record<SectionId, { start: number; beats: number }> = {
  hook: { start: 0, beats: 16 },
  reveal: { start: 16, beats: 8 },
  context: { start: 24, beats: 24 },
  know: { start: 48, beats: 16 },
  action: { start: 64, beats: 32 },
  act: { start: 96, beats: 16 },
  inbox: { start: 112, beats: 32 },
  spaces: { start: 144, beats: 80 },
  anticipate: { start: 224, beats: 16 },
  foresee: { start: 240, beats: 16 },
  devices: { start: 256, beats: 8 },
  channels: { start: 264, beats: 16 },
  circle: { start: 280, beats: 12 },
  control: { start: 292, beats: 16 },
  linked: { start: 308, beats: 20 },
  outro: { start: 328, beats: 12 },
};

export const sectionFrom = (id: SectionId): number => beat(SECTIONS[id].start);
export const sectionLength = (id: SectionId): number => beat(SECTIONS[id].beats);

/** Source spans of the soundtrack in playback order (seconds of the recording). */
export const MUSIC_EDIT: ReadonlyArray<{ from: number; to: number | null }> = [
  { from: 0, to: 38 },
  { from: 22, to: 38 },
  // The inbox scene's pass: the same groove once more, its fill landing on the cut, and the
  // riser that opens the spaces.
  { from: 22, to: 40 },
  // The spaces: the full bars twice, then the groove to its riser into the breakdown.
  { from: 58, to: 66 },
  { from: 58, to: 66 },
  { from: 16, to: 40 },
  { from: 40, to: 66 },
  { from: 58, to: 66 },
  { from: 58, to: 66 },
  { from: 66, to: null },
];

/**
 * The illustrated enumerations, in frames from their section's start: the
 * first tile, the spacing (one tile every two beats for six tiles, every
 * beat and a half for seven or for the short circle chapter, so the full grid
 * always holds at least two seconds), the tile count, and when it leaves.
 * Read by the scenes (`scenes/Chapters.tsx`) and by the sound cues.
 */
export const ENUMERATIONS = {
  know: { first: 30, step: 45, tiles: 7, exit: 452 },
  act: { first: 30, step: 45, tiles: 7, exit: 452 },
  foresee: { first: 30, step: 60, tiles: 6, exit: 452 },
  channels: { first: 30, step: 45, tiles: 7, exit: 452 },
  circle: { first: 30, step: 45, tiles: 5, exit: 334 },
  control: { first: 30, step: 45, tiles: 7, exit: 452 },
} as const;
export type EnumerationId = keyof typeof ENUMERATIONS;
