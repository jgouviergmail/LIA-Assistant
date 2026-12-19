'use client';

/**
 * The TV guide's bar: what it shows (four modes on one row), for which day, a search,
 * and the filters folded behind one button.
 *
 * Phone first (owner, 2026-11-27): nothing scrolls sideways and nothing wraps into a wall.
 * The six views of the API are four modes (`lib/media/modes.ts`): an evening holds its two
 * parts, a day its list today or any covered day. A control appears only where it means
 * something: the day for every mode but what airs now, the parts for an evening. The
 * genres, the channels and the moments of the day wait behind « Filters », the person's own
 * genres one square before it (« My genres »); what is applied shows under the bar, each
 * filter taken away by a press.
 */

import { useId, useRef, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { FilterChip } from '@/components/ui/filter-chip';
import { SearchInput } from '@/components/ui/search-input';
import { SLICE_VIEWS } from '@/hooks/useMedia';
import { useFocusKeeper } from '@/hooks/useFocusKeeper';
import { Clock3, Drama, Monitor, Star } from '@/lib/icons';
import {
  EVENING_PARTS,
  TV_MODES,
  dayChoice,
  shownDay,
  tvModeOf,
  tvViewOfMode,
} from '@/lib/media/modes';
import {
  TIME_SLICES,
  TV_GENRES,
  type SearchChannel,
  type TimeSlice,
  type TvGenre,
  type TvView,
} from '@/types/media';
import { DayStepper } from './DayStepper';
import {
  AppliedFilters,
  FILTERS_BUTTON_FOCUS,
  FilterGroup,
  FiltersButton,
  FiltersPanel,
  MyGenresButton,
  type AppliedFilter,
} from './MediaFilters';
import { Segmented } from '@/components/ui/segmented';
import { MediaQueryBar } from './MediaQueryBar';

/** The genres offered as filters: every genre but adult content, which no chip invites. */
const GENRE_CHIPS = TV_GENRES.filter(genre => genre !== 'adult');
const OFFERED_GENRES: ReadonlySet<TvGenre> = new Set(GENRE_CHIPS);

export interface TvFilterState {
  view: TvView | null;
  day: string | null;
  search: string;
  onlyFavorites: boolean;
  /** Channels a search in plain words named (none: every channel, or the favourites). */
  channels: SearchChannel[];
  genres: TvGenre[];
  slices: TimeSlice[];
}

interface TvFiltersProps {
  state: TvFilterState;
  /** The view shown: the chosen one, else the person's default once the guide said it. */
  shownView: TvView | null;
  days: string[];
  genresAvailable: boolean;
  /** Whether the person's favourites were read: until then « mine » cannot be chosen. */
  favoritesReady: boolean;
  /** The genres the person prefers (Settings › Media), for « My genres ». */
  preferredGenres?: readonly TvGenre[];
  onChange: (change: Partial<TvFilterState>) => void;
  /** What sits beside the search (the section's AI). */
  beside?: ReactNode;
}

function flip<T>(values: readonly T[], value: T): T[] {
  return values.includes(value) ? values.filter(item => item !== value) : [...values, value];
}

/** What narrows the guide beyond the search words, each with the press that takes it away. */
function useApplied(
  state: TvFilterState,
  slicesApply: boolean,
  onChange: TvFiltersProps['onChange']
): AppliedFilter[] {
  const { t } = useTranslation();
  const applied: AppliedFilter[] = [];
  if (state.onlyFavorites) {
    applied.push({
      key: 'favorites',
      label: t('media.tv.filters.favorite_channels'),
      onRemove: () => onChange({ onlyFavorites: false }),
    });
  }
  for (const channel of state.channels) {
    applied.push({
      key: `channel:${channel.source_id}`,
      label: channel.name,
      onRemove: () =>
        onChange({
          channels: state.channels.filter(named => named.source_id !== channel.source_id),
        }),
    });
  }
  for (const genre of state.genres) {
    applied.push({
      key: `genre:${genre}`,
      label: t(`media.tv.genres.${genre}`),
      onRemove: () => onChange({ genres: state.genres.filter(kept => kept !== genre) }),
    });
  }
  if (slicesApply) {
    for (const slice of state.slices) {
      applied.push({
        key: `slice:${slice}`,
        label: t(`media.tv.slices.${slice}`),
        onRemove: () => onChange({ slices: state.slices.filter(kept => kept !== slice) }),
      });
    }
  }
  return applied;
}

export function TvFilters({
  state,
  shownView,
  days,
  genresAvailable,
  favoritesReady,
  preferredGenres = [],
  onChange,
  beside,
}: TvFiltersProps) {
  const { t } = useTranslation();
  const panel = useId();
  const [open, setOpen] = useState(false);
  const bar = useRef<HTMLDivElement>(null);
  // A filter taken away: the keyboard goes to the next one, else to the filters' button.
  useFocusKeeper(bar, {
    fallbacks: () => [bar.current?.querySelector<HTMLElement>(FILTERS_BUTTON_FOCUS)],
  });
  const mode = tvModeOf(shownView);
  const slicesApply = shownView !== null && SLICE_VIEWS.has(shownView);
  const applied = useApplied(state, slicesApply, onChange);
  const day = shownDay(shownView, state.day, days);
  return (
    <div ref={bar} className="space-y-2.5">
      {/* On a wide screen the modes keep a readable width and share their row with the day. */}
      <div className="flex flex-col gap-2.5 lg:flex-row lg:flex-wrap lg:items-center lg:gap-3">
        <Segmented
          label={t('media.tv.filters.views')}
          className="lg:w-[30rem]"
          segments={TV_MODES.map(value => ({
            value,
            label:
              value === 'evening'
                ? t('media.tv.modes.evening')
                : value === 'grid'
                  ? t('media.tv.modes.grid')
                  : t(`media.tv.views.${value}`),
          }))}
          value={mode}
          onChange={next => onChange({ view: tvViewOfMode(next, shownView) })}
        />
        <TvTimeChoices shownView={shownView} day={day} days={days} onChange={onChange} />
      </div>
      <MediaQueryBar
        search={
          <SearchInput
            value={state.search}
            onSearchChange={search => onChange({ search })}
            placeholder={t('media.tv.filters.search')}
            aria-label={t('media.tv.filters.search')}
            clearLabel={t('media.tv.filters.search_clear')}
          />
        }
        actions={
          <>
            {beside}
            {genresAvailable ? (
              <MyGenresButton
                // Those the guide's chips offer: a genre no chip invites is not applied unseen.
                preferred={preferredGenres.filter(genre => OFFERED_GENRES.has(genre))}
                applied={state.genres}
                onApply={genres => onChange({ genres })}
              />
            ) : null}
            <FiltersButton
              open={open}
              count={applied.length}
              controls={panel}
              onToggle={() => setOpen(current => !current)}
            />
          </>
        }
      />
      <AppliedFilters
        filters={applied}
        clearLabel={t('media.tv.filters.reset')}
        onClear={() => onChange({ onlyFavorites: false, channels: [], genres: [], slices: [] })}
      />
      <FiltersPanel id={panel} open={open}>
        <FilterGroup icon={Monitor} label={t('media.tv.filters.channels')}>
          <FilterChip
            size="compact"
            active={!state.onlyFavorites && state.channels.length === 0}
            label={t('media.tv.filters.all_channels')}
            onToggle={() => onChange({ onlyFavorites: false, channels: [] })}
          />
          <FilterChip
            size="compact"
            icon={Star}
            busy={!favoritesReady}
            active={state.onlyFavorites}
            label={t('media.tv.filters.favorite_channels')}
            onToggle={() => onChange({ onlyFavorites: !state.onlyFavorites, channels: [] })}
          />
        </FilterGroup>
        {genresAvailable ? (
          <FilterGroup icon={Drama} label={t('media.tv.filters.genres')}>
            {GENRE_CHIPS.map(genre => (
              <FilterChip
                key={genre}
                size="compact"
                active={state.genres.includes(genre)}
                label={t(`media.tv.genres.${genre}`)}
                onToggle={() => onChange({ genres: flip(state.genres, genre) })}
              />
            ))}
          </FilterGroup>
        ) : null}
        {slicesApply ? (
          <FilterGroup icon={Clock3} label={t('media.tv.filters.slices')}>
            {TIME_SLICES.map(slice => (
              <FilterChip
                key={slice}
                size="compact"
                active={state.slices.includes(slice)}
                label={t(`media.tv.slices.${slice}`)}
                onToggle={() => onChange({ slices: flip(state.slices, slice) })}
              />
            ))}
          </FilterGroup>
        ) : null}
      </FiltersPanel>
    </div>
  );
}

/** The selected TV mode determines which day and evening controls apply. */
function TvTimeChoices({
  shownView,
  day,
  days,
  onChange,
}: {
  shownView: TvFilterState['view'];
  day: ReturnType<typeof shownDay>;
  days: TvFiltersProps['days'];
  onChange: TvFiltersProps['onChange'];
}) {
  const { t } = useTranslation();
  const mode = tvModeOf(shownView);
  const dayApplies = shownView !== null && shownView !== 'live' && days.length > 1;
  return (
    <>
      {dayApplies || mode === 'evening' ? (
        // One row on a phone: beside an evening's two parts the day is its list alone
        // (the arrows wait for a wider screen). The parts take most of what the row has
        // left, the day keeping the room its name needs at the person's text size (`em`);
        // the parts are never narrower than their two labels. When the two do not fit side
        // by side — the narrowest phone, a long language, a wide font, a large text — the
        // parts take the next row, never a tighter cell; alone, the day takes the row with
        // its arrows.
        <div className="flex flex-wrap items-center gap-2">
          {dayApplies ? (
            <DayStepper
              days={days}
              day={day}
              onDay={iso => onChange(dayChoice(shownView, iso, days))}
              arrows={mode === 'evening' ? 'wide' : 'always'}
              className={
                mode === 'evening' ? 'min-w-[8.75em] flex-1 sm:flex-none' : 'w-full sm:w-auto'
              }
            />
          ) : null}
          {mode === 'evening' ? (
            <Segmented
              size="compact"
              label={t('media.tv.parts.label')}
              segments={EVENING_PARTS.map(value => ({
                value,
                label: t(`media.tv.parts.${value}`),
              }))}
              value={shownView === 'late' ? 'late' : 'prime'}
              onChange={view => onChange({ view })}
              className="min-w-fit flex-[2_1_0%] sm:min-w-56 sm:flex-none"
            />
          ) : null}
        </div>
      ) : null}
    </>
  );
}
