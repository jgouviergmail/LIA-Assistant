'use client';

/**
 * The cinema's bar: three modes on one row (in cinemas, soon, the person's list), what
 * « in cinemas » selects, and what narrows the films folded behind « Filters »: their genres
 * (the person's own in one press) and where they come from.
 *
 * The origin is ONE choice in a native list — a country among the ones a person asks for, or
 * a part of the world for a wider cut — never a wall of chips: thirteen countries and six
 * parts of the world would bury the genres on a phone. What is applied shows under the bar,
 * each filter taken away by a press.
 */

import { useId, useRef, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { FilterChip } from '@/components/ui/filter-chip';
import { NativeSelect } from '@/components/ui/native-select';
import { useFocusKeeper } from '@/hooks/useFocusKeeper';
import { languageOf } from '@/i18n/settings';
import { Drama, Globe2 } from '@/lib/icons';
import {
  CINEMA_MODES,
  NOW_SELECTIONS,
  cinemaModeOf,
  cinemaViewOfMode,
  isNowSelection,
} from '@/lib/media/modes';
import { isCinemaOrigin, originLabel } from '@/lib/media/origins';
import {
  CINEMA_ORIGIN_AREAS,
  CINEMA_ORIGIN_COUNTRIES,
  type CinemaCut,
  type CinemaGenre,
  type CinemaTabView,
} from '@/types/media';
import {
  AppliedFilters,
  FILTERS_BUTTON_FOCUS,
  FilterField,
  FilterGroup,
  FiltersButton,
  FiltersPanel,
  MyGenresButton,
  type AppliedFilter,
} from './MediaFilters';
import { FittedSelect } from './FittedSelect';
import { Segmented } from '@/components/ui/segmented';
import { MediaQueryBar } from './MediaQueryBar';

/** No filter at all: every film of the view. */
export const WHOLE_CINEMA: CinemaCut = { genres: [], origin: null };

interface CinemaChoicesProps {
  shownView: CinemaTabView | null;
  /** Whether the view shown can be narrowed (the person's own list cannot). */
  filterable: boolean;
  /** TMDB's genres, in the person's language (none while unread). */
  genreList?: readonly CinemaGenre[];
  /** The genres the person prefers (Settings › Media); none while unread. */
  preferredGenres?: readonly number[];
  cut: CinemaCut;
  onView: (view: CinemaTabView) => void;
  onCut: (cut: CinemaCut) => void;
  /** What sits beside the selection (the section's AI). */
  beside?: ReactNode;
  search?: ReactNode;
  searching?: boolean;
}

/**
 * What narrows the view, each filter with the press that takes it away. A view that reads
 * no filter (the person's list) shows none: a filter is never shown where it does not act.
 */
function appliedTo(
  cut: CinemaCut,
  filterable: boolean,
  genreList: readonly CinemaGenre[],
  originName: (origin: NonNullable<CinemaCut['origin']>) => string,
  onCut: (cut: CinemaCut) => void
): AppliedFilter[] {
  if (!filterable) return [];
  const applied: AppliedFilter[] = genreList
    .filter(genre => cut.genres.includes(genre.id))
    .map(genre => ({
      key: `genre:${genre.id}`,
      label: genre.name,
      onRemove: () => onCut({ ...cut, genres: cut.genres.filter(kept => kept !== genre.id) }),
    }));
  if (cut.origin) {
    applied.push({
      key: `origin:${cut.origin}`,
      label: originName(cut.origin),
      onRemove: () => onCut({ ...cut, origin: null }),
    });
  }
  return applied;
}

/** The countries offered, in the alphabet of the reader's language. */
export function useOriginChoices() {
  const { t, i18n } = useTranslation();
  const lang = languageOf(i18n.language);
  const named = (origins: readonly (typeof CINEMA_ORIGIN_COUNTRIES)[number][]) =>
    origins
      .map(origin => ({ origin, label: originLabel(origin, t, lang) }))
      .sort((left, right) => left.label.localeCompare(right.label, lang));
  return {
    countries: named(CINEMA_ORIGIN_COUNTRIES),
    areas: CINEMA_ORIGIN_AREAS.map(origin => ({ origin, label: originLabel(origin, t, lang) })),
    label: (origin: NonNullable<CinemaCut['origin']>) => originLabel(origin, t, lang),
  };
}

/**
 * The genres one by one, as the filters' panel offers them: none pressed means every genre.
 * « My genres » is not among them: it stands on the page (owner, 2026-12-02).
 */
function GenreChips({
  genreList,
  genres,
  onGenres,
}: {
  /** The genres the source names: none, and the group is not drawn. */
  genreList: readonly CinemaGenre[];
  genres: readonly number[];
  onGenres: (next: readonly number[]) => void;
}) {
  const { t } = useTranslation();
  if (genreList.length === 0) return null;
  const flip = (id: number) =>
    onGenres(genres.includes(id) ? genres.filter(genre => genre !== id) : [...genres, id]);
  return (
    <FilterGroup icon={Drama} label={t('media.cinema.filters.genres')}>
      <FilterChip
        size="compact"
        active={genres.length === 0}
        label={t('media.cinema.filters.all_genres')}
        onToggle={() => onGenres([])}
      />
      {genreList.map(genre => (
        <FilterChip
          key={genre.id}
          size="compact"
          active={genres.includes(genre.id)}
          label={genre.name}
          onToggle={() => flip(genre.id)}
        />
      ))}
    </FilterGroup>
  );
}

export function CinemaChoices({
  shownView,
  filterable,
  genreList = [],
  preferredGenres = [],
  cut,
  onView,
  onCut,
  beside,
  search,
  searching = false,
}: CinemaChoicesProps) {
  const { t } = useTranslation();
  const panel = useId();
  const originField = useId();
  const [open, setOpen] = useState(false);
  const bar = useRef<HTMLDivElement>(null);
  // A filter taken away: the keyboard goes to the next one, else to the filters' button.
  useFocusKeeper(bar, {
    fallbacks: () => [bar.current?.querySelector<HTMLElement>(FILTERS_BUTTON_FOCUS)],
  });
  const origins = useOriginChoices();
  const mode = cinemaModeOf(shownView);
  const selection = isNowSelection(shownView) ? shownView : 'all';
  const genres = cut.genres;
  const setGenres = (next: readonly number[]) => onCut({ ...cut, genres: next });
  const applied = appliedTo(cut, filterable, genreList, origins.label, onCut);
  // The person's genres this list can read: a genre TMDB no longer lists filters nothing.
  const offered = new Set(genreList.map(genre => genre.id));
  const preferred = preferredGenres.filter(id => offered.has(id));
  return (
    <div ref={bar} className="space-y-2.5">
      <Segmented
        label={t('media.cinema.filters.views')}
        segments={CINEMA_MODES.map(value => ({
          value,
          label: value === 'now' ? t('media.cinema.modes.now') : t(`media.cinema.views.${value}`),
        }))}
        value={mode}
        onChange={next => onView(cinemaViewOfMode(next, shownView))}
        className="lg:w-[30rem]"
      />
      {mode === 'now' && !searching ? (
        <FittedSelect
          aria-label={t('media.cinema.filters.selection')}
          value={selection}
          chosen={t(`media.cinema.views.${selection}`)}
          onChange={event => {
            const next = NOW_SELECTIONS.find(option => option === event.target.value);
            if (next) onView(next);
          }}
          className="sm:max-w-sm"
        >
          {NOW_SELECTIONS.map(option => (
            <option key={option} value={option}>
              {t(`media.cinema.views.${option}`)}
            </option>
          ))}
        </FittedSelect>
      ) : null}
      {search || beside || filterable ? (
        <MediaQueryBar
          search={search}
          actions={
            <>
              {beside}
              {/* Where this list takes a genre and the source named some: never a filter that
                  would filter nothing. */}
              {filterable && genreList.length > 0 ? (
                <MyGenresButton preferred={preferred} applied={genres} onApply={setGenres} />
              ) : null}
              {filterable ? (
                <FiltersButton
                  open={open}
                  count={applied.length}
                  controls={panel}
                  onToggle={() => setOpen(current => !current)}
                />
              ) : null}
            </>
          }
        />
      ) : null}
      <AppliedFilters
        filters={applied}
        clearLabel={t('media.tv.filters.reset')}
        onClear={() => onCut(WHOLE_CINEMA)}
      />
      <FiltersPanel id={panel} open={open && filterable}>
        <GenreChips genreList={genreList} genres={genres} onGenres={setGenres} />
        {/* One control, so no group around it: its own label, written as the groups' are. */}
        <FilterField icon={Globe2} label={t('media.cinema.filters.origin')} htmlFor={originField}>
          <NativeSelect
            id={originField}
            value={cut.origin ?? ''}
            className="w-full sm:w-72"
            onChange={event => {
              const chosen = event.target.value;
              onCut({ ...cut, origin: isCinemaOrigin(chosen) ? chosen : null });
            }}
          >
            <option value="">{t('media.cinema.filters.all_origins')}</option>
            <optgroup label={t('media.cinema.filters.origin_countries')}>
              {origins.countries.map(({ origin, label }) => (
                <option key={origin} value={origin}>
                  {label}
                </option>
              ))}
            </optgroup>
            <optgroup label={t('media.cinema.filters.origin_areas')}>
              {origins.areas.map(({ origin, label }) => (
                <option key={origin} value={origin}>
                  {label}
                </option>
              ))}
            </optgroup>
          </NativeSelect>
        </FilterField>
      </FiltersPanel>
    </div>
  );
}
