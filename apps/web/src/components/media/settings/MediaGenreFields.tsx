'use client';

/**
 * What a tab opens on and the genres a person prefers there, for TV and for the cinema
 * (Media, lot O; one panel per tab since 2026-12-02: a tab's choices stand together).
 *
 * Chips that wrap: the guide's own genres, and the cinema's as TMDB names them in the
 * person's language. A press keeps or drops a genre, saved at once like every choice of the
 * section, the whole list each time. What they are for is said under them: « My genres »,
 * in the filters of the guide or of the cinema, shows them in one press.
 *
 * The cinema's genres are read from TMDB through the section's own route, which the
 * operator's switch closes: switched off, nothing is asked (a refusal with a Retry that could
 * never work) and the record says how many genres are kept. An instance with no cinema set up
 * says so, with no Retry either (its refusal is coded: `SERVICE_NOT_SET_UP`). A read that
 * fails is said quietly with its Retry (which hands the keyboard to the chips it read:
 * `RetryButton`), and the TV ones stay.
 */

import { FilterChip } from '@/components/ui/filter-chip';
import { FormSection } from '@/components/ui/form-section';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import { useCinemaGenres } from '@/hooks/useMedia';
import { useTranslation } from '@/i18n/client';
import { getApiErrorCode, SERVICE_NOT_SET_UP } from '@/lib/api-error';
import type { Language } from '@/i18n/settings';
import { Heart } from '@/lib/icons';
import {
  CINEMA_VIEWS,
  TV_GENRES,
  TV_VIEWS,
  type CinemaGenre,
  type MediaPreferences,
  type MediaPreferencesChange,
} from '@/types/media';
import { MediaOpeningView } from './MediaChoiceFields';

interface MediaGenreFieldsProps {
  lng: Language;
  shown: MediaPreferences;
  /** Whether a change can be made (the operator's switch). */
  open: boolean;
  onChange: (change: MediaPreferencesChange) => void;
}

/** The genres offered: every genre but adult content, which no chip invites. */
const TV_CHOICES = TV_GENRES.filter(genre => genre !== 'adult');

function flip<T>(values: readonly T[], value: T): T[] {
  return values.includes(value) ? values.filter(kept => kept !== value) : [...values, value];
}

/** The cinema's genres as chips, a full list only letting go. */
function CinemaChips({
  genres,
  kept,
  max,
  onChange,
}: {
  genres: readonly CinemaGenre[];
  kept: readonly number[];
  max: number;
  onChange: (change: MediaPreferencesChange) => void;
}) {
  const full = kept.length >= max;
  return (
    <div className="flex flex-wrap gap-1.5">
      {genres.map(genre => {
        const active = kept.includes(genre.id);
        return (
          <FilterChip
            key={genre.id}
            size="compact"
            active={active}
            // The API holds the list to its published size: a full one only lets go.
            disabled={full && !active}
            label={genre.name}
            onToggle={() => onChange({ favorite_cinema_genres: flip(kept, genre.id) })}
          />
        );
      })}
    </div>
  );
}

/** What the TV tab opens on, and the genres preferred on TV. */
export function MediaTvFields({ lng, shown, open, onChange }: MediaGenreFieldsProps) {
  const { t } = useTranslation(lng);
  const tv = shown.favorite_tv_genres;
  return (
    <FormSection icon={Heart} title={t('media.settings.display_title')} surface="nested">
      <div className="space-y-4">
        <MediaOpeningView
          label={t('media.settings.tv_view')}
          views={TV_VIEWS}
          value={shown.tv_view}
          open={open}
          name={view => t(`media.tv.views.${view}`)}
          onChoose={view => onChange({ tv_view: view })}
        />
        <div role="group" aria-label={t('media.settings.genres_tv')} className="space-y-1.5">
          <p className="text-sm font-medium" aria-hidden="true">
            {t('media.settings.genres_tv')}
          </p>
          <div className="flex flex-wrap gap-1.5">
            {TV_CHOICES.map(genre => (
              <FilterChip
                key={genre}
                size="compact"
                active={tv.includes(genre)}
                disabled={!open}
                label={t(`media.tv.genres.${genre}`)}
                onToggle={() => onChange({ favorite_tv_genres: flip(tv, genre) })}
              />
            ))}
          </div>
        </div>
        <p className="text-xs text-muted-foreground">{t('media.settings.genres_hint_tv')}</p>
      </div>
    </FormSection>
  );
}

/** What the cinema tab opens on, and the genres preferred at the cinema. */
export function MediaCinemaFields({ lng, shown, open, onChange }: MediaGenreFieldsProps) {
  const { t } = useTranslation(lng);
  // The section's reads close with the operator's switch: asking would only be refused.
  const cinema = useCinemaGenres(open);
  const films = shown.favorite_cinema_genres;
  return (
    <FormSection icon={Heart} title={t('media.settings.display_title')} surface="nested">
      <div className="space-y-4">
        <MediaOpeningView
          label={t('media.settings.cinema_view')}
          views={CINEMA_VIEWS}
          value={shown.cinema_view}
          open={open}
          name={view => t(`media.cinema.views.${view}`)}
          onChoose={view => onChange({ cinema_view: view })}
        />
        <div role="group" aria-label={t('media.settings.genres_cinema')} className="space-y-1.5">
          <p className="text-sm font-medium" aria-hidden="true">
            {t('media.settings.genres_cinema')}
          </p>
          {!open ? (
            <p className="text-sm text-muted-foreground">
              {t('media.settings.genres_kept', { count: films.length })}
            </p>
          ) : getApiErrorCode(cinema.error) === SERVICE_NOT_SET_UP ? (
            // No cinema on this instance: a retry cannot change that, the operator can.
            <p className="text-sm text-muted-foreground">{t('media.cinema.states.unavailable')}</p>
          ) : cinema.error ? (
            <div className="flex flex-wrap items-center gap-3">
              <p className="text-sm text-muted-foreground">
                {t('media.settings.genres_unavailable')}
              </p>
              <RetryButton size="sm" busy={cinema.refreshing} onRetry={() => void cinema.refetch()}>
                {t('media.tv.states.retry')}
              </RetryButton>
            </div>
          ) : cinema.data ? (
            <CinemaChips
              genres={cinema.data}
              kept={films}
              max={shown.favorite_cinema_genres_max}
              onChange={onChange}
            />
          ) : (
            <div className="flex flex-wrap gap-1.5" aria-hidden="true">
              {Array.from({ length: 8 }, (_, index) => (
                <Skeleton key={index} className="h-8 w-20 rounded-lg" />
              ))}
            </div>
          )}
        </div>
        <p className="text-xs text-muted-foreground">{t('media.settings.genres_hint_cinema')}</p>
      </div>
    </FormSection>
  );
}
