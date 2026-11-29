/**
 * The landing's beat map for the promotional film, derived from the film's own clock.
 *
 * The landing pulses its titles on `[ms, weight, bar]` entries (ADR-330, validated by
 * `apps/web/src/lib/landing/beats-schema.ts`). The map was written once for the 114-second
 * cut and reused; inserting the inbox scene moved the breakdown, the build and the final hit
 * by sixteen seconds, and the reused map would have pulsed the titles out of time from 56 s
 * on (measured 2026-11-29). It is therefore computed from `SECTIONS`, as the mix is from
 * `MUSIC_EDIT`, and `scripts/render-promo.mjs beats` writes it.
 *
 * One pulse a second (every other beat at 120 BPM), the bar flag on the bar lines (a 4/4 bar
 * lasts two seconds from beat 0), the drop and the final hit at full weight, and no pulse
 * through the breakdown (the `anticipate` section) nor through the build that holds the
 * final hit back: the recording's measured landmarks (`timing.ts`).
 */

import type { SectionId } from './timing.ts';

/** `[milliseconds, weight, bar]`, as the landing's schema reads it. */
export type LandingBeat = [number, number, boolean];

/** The recording's build lasts four seconds before its final hit (72-76 s of the recording). */
export const BUILD_SECONDS = 4;
/** The weight of an ordinary pulse; the drop and the final hit take 1. */
export const PULSE_WEIGHT = 0.7;

/**
 * The beat map of a cut of the film.
 *
 * @param sections - Start beat and length in beats of each section (`SECTIONS`).
 * @param beatFrames - Frames per beat (`BEAT`).
 * @param fps - Frames per second (`FPS`).
 * @returns The entries in ascending time, the final hit last.
 */
export function landingBeatMap(
  sections: Record<SectionId, { start: number; beats: number }>,
  beatFrames: number,
  fps: number,
): LandingBeat[] {
  const seconds = (beatCount: number): number => (beatCount * beatFrames) / fps;
  const drop = seconds(sections.reveal.start);
  const final = seconds(sections.outro.start);
  const breakdown = [
    seconds(sections.anticipate.start),
    seconds(sections.anticipate.start + sections.anticipate.beats),
  ] as const;
  const build = [final - BUILD_SECONDS, final] as const;
  const within = (s: number, [from, to]: readonly [number, number]): boolean => s >= from && s < to;
  const map: LandingBeat[] = [];
  for (let s = drop; s < final; s += 1) {
    if (within(s, breakdown) || within(s, build)) continue;
    map.push([s * 1000, s === drop ? 1 : PULSE_WEIGHT, s % 2 === 0]);
  }
  map.push([final * 1000, 1, true]);
  return map;
}
