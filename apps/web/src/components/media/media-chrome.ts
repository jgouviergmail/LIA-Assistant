/**
 * What the Media section's pieces share: the glyph of a genre, a duration's words,
 * the clock's step.
 */
import {
  Activity,
  Baby,
  BookOpen,
  Clapperboard,
  Drama,
  Eye,
  Film,
  Globe,
  type LucideIcon,
  Music,
  Newspaper,
  Rows3,
  Sparkles,
  Users,
} from '@/lib/icons';
import type { TextTranslator } from '@/i18n/types';
import { durationParts } from '@/lib/media/format';
import type { TvGenre } from '@/types/media';

/** How often the page re-reads the present: a live broadcast's progress moves on its own. */
export const MEDIA_CLOCK_STEP_MS = 30_000;

/** How long a guide being prepared waits before it is read again, and how many times. */
export const MEDIA_PREPARING_RETRY_MS = 8_000;
export const MEDIA_PREPARING_RETRIES_MAX = 15;

export const GENRE_ICONS: Readonly<Record<TvGenre, LucideIcon>> = {
  movie: Film,
  tv_movie: Film,
  series: Rows3,
  documentary: Globe,
  news: Newspaper,
  sport: Activity,
  kids: Baby,
  entertainment: Sparkles,
  magazine: BookOpen,
  music: Music,
  reality: Users,
  culture: Drama,
  adult: Eye,
  other: Clapperboard,
};

/** A duration in words ("1 h 05", "2 h", "45 min"), for a broadcast or a film alike. */
export function durationText(t: TextTranslator, totalMinutes: number): string {
  const { hours, minutes } = durationParts(totalMinutes);
  if (hours === 0) return t('media.duration.minutes', { minutes: Number(minutes) });
  return minutes === '00'
    ? t('media.duration.hours', { hours })
    : t('media.duration.hours_minutes', { hours, minutes });
}
