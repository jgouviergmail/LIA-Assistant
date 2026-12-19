/**
 * « Films of the director » (ADR-401 amendment 2026-12-17): who made a work — a film's
 * directors, a series' creators — and the works each made, the latest first, read at the door
 * (ADR-411).
 *
 * Every closed list here mirrors the server's (`domains/media/makers_api.py`) and is declared in
 * `apps/api/tests/unit/test_web_closed_lists_guard.py`.
 */
import { z } from '@/lib/zod';

export const makerWorkSchema = z.object({
  /** The sheet it opens: a film's, or a series'. */
  kind: z.enum(['movie', 'tv']),
  tmdb_id: z.number().int(),
  title: z.string(),
  /** Its release (a series: its first airing), `YYYY-MM-DD`; the page writes the year. */
  release_date: z.string().nullable(),
  genres: z.array(z.string()),
  poster_url: z.string().nullable(),
  role: z.enum(['director', 'creator']),
  /** The work whose makers were asked for: shown in its place, not opened again. */
  current: z.boolean(),
});
export type MakerWork = z.infer<typeof makerWorkSchema>;

export const makerSchema = z.object({
  tmdb_id: z.number().int(),
  name: z.string(),
  role: z.enum(['director', 'creator']),
  photo_url: z.string().nullable(),
  /** Works listed, none to list, or a page TMDB could not read (never « no work »). */
  status: z.enum(['used', 'empty', 'unavailable']),
  works: z.array(makerWorkSchema),
  /** Every work they made; null when unread. */
  total: z.number().int().nullable(),
  truncated: z.boolean(),
});
export type Maker = z.infer<typeof makerSchema>;

export const workMakersSchema = z.object({ makers: z.array(makerSchema) });
export type WorkMakers = z.infer<typeof workMakersSchema>;

/** What a work's makers are to it: a film's directors, a series' creators. */
export type MakerRole = Maker['role'];

/**
 * @param release - A work's release, `YYYY-MM-DD`, or null.
 * @returns Its year, or null.
 */
export function releaseYear(release: string | null): number | null {
  const year = release ? Number.parseInt(release.slice(0, 4), 10) : Number.NaN;
  return Number.isFinite(year) ? year : null;
}
