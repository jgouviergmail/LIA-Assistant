'use client';

/**
 * Stream's bar: the catalogue or the person's list, what the catalogue selects, and what
 * narrows it folded behind « Filters ».
 *
 * The four lists keep the width of what they hold and stand two by two — the format over
 * the platform, the country over the origin — instead of four fields stretched across a
 * desktop (owner, 2026-12-01); on a phone they stack in that order. A platform is always
 * shown with its logo: in its list, and on the chip that says it is applied.
 */

import { useId, useRef, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { FilterChip } from '@/components/ui/filter-chip';
import { NativeSelect } from '@/components/ui/native-select';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { useFocusKeeper } from '@/hooks/useFocusKeeper';
import { languageOf } from '@/i18n/settings';
import { Drama, Film, Globe2, Layers, MapPin, PlayCircle } from '@/lib/icons';
import { countryName } from '@/lib/media/format';
import { isCinemaOrigin, originLabel } from '@/lib/media/origins';
import { oneOf } from '@/lib/media/url-state';
import { cn } from '@/lib/utils';
import type { MediaPreferences } from '@/types/media';
import {
  MEDIA_COUNTRY_CODES,
  STREAM_PLATFORMS,
  STREAM_VIEWS,
  WORK_KINDS,
  workKey,
  type StreamFilters,
  type StreamGenres,
  type StreamPlatform,
  type StreamTabView,
  type WorkRef,
} from '@/types/media-stream';
import { useOriginChoices } from './CinemaChoices';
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
import { PlatformLogo, PlatformMark, usePlatformLogo } from './PlatformMark';

interface StreamChoicesProps {
  filters: StreamFilters;
  view: StreamTabView;
  genres?: StreamGenres;
  preferences: MediaPreferences;
  onChange: (filters: StreamFilters) => void;
  onView: (view: StreamTabView) => void;
  beside?: ReactNode;
  search?: ReactNode;
  searching?: boolean;
}

/** The list value standing for « every platform » (an empty value is the list's placeholder). */
const EVERY_PLATFORM = 'all';

/** The platform's list: every brand with its logo, the chosen one shown the same way. */
function PlatformSelect({
  id,
  value,
  onChange,
}: {
  id: string;
  value: StreamPlatform | null;
  onChange: (platform: StreamPlatform | null) => void;
}) {
  const { t } = useTranslation();
  return (
    <Select
      value={value ?? EVERY_PLATFORM}
      onValueChange={next => onChange(oneOf(STREAM_PLATFORMS, next))}
    >
      <SelectTrigger id={id} className="shadow-sm hover:border-primary/50">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={EVERY_PLATFORM}>
          <span className="inline-flex items-center gap-1.5">
            <span
              aria-hidden="true"
              className="inline-flex size-5 shrink-0 items-center justify-center rounded-full border bg-muted text-muted-foreground"
            >
              <Layers className="size-3" />
            </span>
            {t('media.stream.all_platforms')}
          </span>
        </SelectItem>
        {STREAM_PLATFORMS.map(platform => (
          <SelectItem key={platform} value={platform}>
            <PlatformMark platform={platform} size="md" />
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

/** The applied platform's logo, read from the region's reference like its list's. */
function AppliedPlatformLogo({ platform }: { platform: StreamPlatform }) {
  const { t } = useTranslation();
  return (
    <PlatformLogo name={t(`media.stream.brands.${platform}`)} src={usePlatformLogo(platform)} />
  );
}

export function StreamChoices({
  filters,
  view,
  genres,
  preferences,
  onChange,
  onView,
  beside,
  search,
  searching = false,
}: StreamChoicesProps) {
  const { t, i18n } = useTranslation();
  const lang = languageOf(i18n.language);
  const id = useId();
  const bar = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const onList = view === 'watchlist';
  const selectedKind = filters.kind ?? 'all';
  const origins = useOriginChoices();
  useFocusKeeper(bar, {
    fallbacks: () => [bar.current?.querySelector<HTMLElement>(FILTERS_BUTTON_FOCUS)],
  });
  const { available, applied, preferred, flip } = useStreamFilterChips({
    filters,
    view,
    genres,
    preferences,
    onChange,
  });
  return (
    <div ref={bar} className="space-y-2.5">
      <div className="flex flex-wrap items-center gap-2">
        <Segmented
          label={t('media.stream.browse_label')}
          segments={[
            { value: 'catalogue', label: t('media.stream.catalogue') },
            { value: 'watchlist', label: t('media.cinema.views.watchlist') },
          ]}
          value={onList ? 'watchlist' : 'catalogue'}
          onChange={value => onView(value === 'watchlist' ? value : (filters.view ?? 'all'))}
          className="flex-1 lg:max-w-[30rem]"
        />
      </div>
      {!onList && !searching ? (
        <FittedSelect
          aria-label={t('media.stream.selection')}
          chosen={t(`media.stream.views.${view}`)}
          value={view}
          onChange={event => {
            const next = oneOf(STREAM_VIEWS, event.target.value);
            if (next) onView(next);
          }}
          className="sm:max-w-sm"
        >
          {STREAM_VIEWS.map(value => (
            <option key={value} value={value}>
              {t(`media.stream.views.${value}`)}
            </option>
          ))}
        </FittedSelect>
      ) : null}
      <MediaQueryBar
        search={search}
        actions={
          <>
            {beside}
            {/* The catalogue's own filter: « My list » holds what was kept, whatever its genre,
                and a title search reads no filter. */}
            {!onList && !searching ? (
              <MyGenresButton
                preferred={preferred.map(workKey)}
                applied={filters.genres.map(workKey)}
                onApply={keys =>
                  onChange({
                    ...filters,
                    genres: preferred.filter(ref => keys.includes(workKey(ref))),
                  })
                }
              />
            ) : null}
            {!searching ? (
              <FiltersButton
                open={open}
                controls={id}
                count={applied.length}
                onToggle={() => setOpen(value => !value)}
              />
            ) : null}
          </>
        }
      />
      <AppliedFilters
        filters={searching ? [] : applied}
        clearLabel={t('media.tv.filters.reset')}
        onClear={() =>
          onChange(
            onList
              ? { ...filters, kind: 'all' }
              : { ...filters, kind: 'all', platform: null, genres: [], origin: null }
          )
        }
      />
      <FiltersPanel id={id} open={open && !searching}>
        {/* Two columns read downwards: the format over the platform, the country over the
            origin. On a phone the four stack in that order. */}
        <div
          className={cn(
            'grid gap-3',
            onList
              ? 'sm:max-w-[17.25rem]'
              : 'sm:max-w-[35.25rem] sm:grid-flow-col sm:grid-cols-2 sm:grid-rows-2'
          )}
        >
          <FilterField icon={Film} label={t('media.stream.kind')} htmlFor={`${id}-kind`}>
            <NativeSelect
              id={`${id}-kind`}
              value={selectedKind}
              onChange={event => {
                const kind = oneOf(WORK_KINDS, event.target.value) ?? 'all';
                onChange({
                  ...filters,
                  kind,
                  genres: filters.genres.filter(g => kind === 'all' || g.kind === kind),
                });
              }}
            >
              <option value="all">{t('media.stream.kinds.all')}</option>
              {WORK_KINDS.map(kind => (
                <option key={kind} value={kind}>
                  {t(`media.stream.kinds.${kind}`)}
                </option>
              ))}
            </NativeSelect>
          </FilterField>
          {!onList ? (
            <>
              <FilterField
                icon={PlayCircle}
                label={t('media.stream.platform')}
                htmlFor={`${id}-platform`}
              >
                <PlatformSelect
                  id={`${id}-platform`}
                  value={filters.platform}
                  onChange={platform => onChange({ ...filters, platform })}
                />
              </FilterField>
              <FilterField
                icon={MapPin}
                label={t('media.settings.country')}
                htmlFor={`${id}-country`}
              >
                <NativeSelect
                  id={`${id}-country`}
                  value={filters.country}
                  onChange={event => onChange({ ...filters, country: event.target.value })}
                >
                  {MEDIA_COUNTRY_CODES.map(code => (
                    <option key={code} value={code}>
                      {countryName(code, lang)}
                    </option>
                  ))}
                </NativeSelect>
              </FilterField>
              <FilterField
                icon={Globe2}
                label={t('media.cinema.filters.origin')}
                htmlFor={`${id}-origin`}
              >
                <NativeSelect
                  id={`${id}-origin`}
                  value={filters.origin ?? ''}
                  onChange={event =>
                    onChange({
                      ...filters,
                      origin: isCinemaOrigin(event.target.value) ? event.target.value : null,
                    })
                  }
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
            </>
          ) : null}
        </div>
        {!onList ? (
          <>
            <p className="text-xs text-muted-foreground">{t('media.stream.genre_hint')}</p>
            {WORK_KINDS.filter(kind => selectedKind === 'all' || selectedKind === kind).map(
              kind => (
                <FilterGroup key={kind} icon={Drama} label={t(`media.stream.genre_groups.${kind}`)}>
                  {available
                    .filter(ref => ref.kind === kind)
                    .map(ref => (
                      <FilterChip
                        key={workKey(ref)}
                        size="compact"
                        label={ref.name}
                        active={filters.genres.some(g => workKey(g) === workKey(ref))}
                        onToggle={() => flip(ref)}
                      />
                    ))}
                </FilterGroup>
              )
            )}
          </>
        ) : null}
      </FiltersPanel>
    </div>
  );
}

/** The chips name both the genre and its format; hidden catalogue filters do not count on My list. */
function useStreamFilterChips({
  filters,
  view,
  genres,
  preferences,
  onChange,
}: Pick<StreamChoicesProps, 'filters' | 'view' | 'genres' | 'preferences' | 'onChange'>) {
  const { t, i18n } = useTranslation();
  const lang = languageOf(i18n.language);
  const onList = view === 'watchlist';
  const selectedKind = filters.kind ?? 'all';
  const available = WORK_KINDS.flatMap(kind =>
    (genres?.[kind] ?? []).map(genre => ({ kind, tmdb_id: genre.id, name: genre.name }))
  );
  const remove = (ref: WorkRef) =>
    onChange({ ...filters, genres: filters.genres.filter(g => workKey(g) !== workKey(ref)) });
  const applied: AppliedFilter[] = (onList ? [] : filters.genres).map(ref => ({
    key: workKey(ref),
    label: [
      available.find(g => workKey(g) === workKey(ref))?.name,
      t(`media.work_kinds.${ref.kind}`),
    ]
      .filter(Boolean)
      .join(' · '),
    onRemove: () => remove(ref),
  }));
  if (!onList && filters.origin)
    applied.push({
      key: 'origin',
      label: originLabel(filters.origin, t, lang),
      onRemove: () => onChange({ ...filters, origin: null }),
    });
  if (selectedKind !== 'all')
    applied.push({
      key: 'kind',
      label: t(`media.stream.kinds.${selectedKind}`),
      onRemove: () => onChange({ ...filters, kind: 'all' }),
    });
  if (!onList && filters.platform)
    applied.push({
      key: 'platform',
      label: t(`media.stream.brands.${filters.platform}`),
      lead: <AppliedPlatformLogo platform={filters.platform} />,
      onRemove: () => onChange({ ...filters, platform: null }),
    });
  const preferred = available.filter(
    ref =>
      (selectedKind === 'all' || selectedKind === ref.kind) &&
      preferences[
        ref.kind === 'movie' ? 'favorite_stream_movie_genres' : 'favorite_stream_tv_genres'
      ].includes(ref.tmdb_id)
  );
  const flip = (ref: WorkRef) =>
    filters.genres.some(g => workKey(g) === workKey(ref))
      ? remove(ref)
      : onChange({ ...filters, genres: [...filters.genres, ref] });
  return { available, applied, preferred, flip };
}
