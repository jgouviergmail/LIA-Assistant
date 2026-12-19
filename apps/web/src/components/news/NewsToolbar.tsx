'use client';

/**
 * The feed's bar: a search, what the articles shown offer, and what narrows the list folded
 * behind « Filters » (the application's filter bar, as Media's) — one line at every width.
 * How the list is drawn is the page head's (`NewsLayoutSwitch`).
 *
 * The filters are the ones a reader uses (owner, 2026-12-01): what was read; when it was
 * published — today, yesterday, the last seven days, or two dates when none fits; which
 * sources; which subjects; what the articles are filed under, where the instance files them
 * (2026-12-02); the original language; the articles put aside, and the advertising the
 * account's curation set aside. What is applied shows under the bar, each filter taken away
 * by a press. The translation's state, the
 * completeness of a text and the order were removed: none answered a question a reader has.
 */

import { useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { FilterChip } from '@/components/ui/filter-chip';
import {
  AppliedFilters,
  FILTERS_BUTTON_FOCUS,
  FilterField,
  FilterGroup,
  FiltersButton,
  FiltersPanel,
  type AppliedFilter,
} from '@/components/ui/filter-panel';
import { Input } from '@/components/ui/input';
import { NativeSelect } from '@/components/ui/native-select';
import { SearchInput } from '@/components/ui/search-input';
import { useFocusKeeper } from '@/hooks/useFocusKeeper';
import { getIntlLocale, languageOf, type Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { formatDate } from '@/lib/format';
import {
  BookOpenCheck,
  CalendarDays,
  CalendarRange,
  Hash,
  Languages,
  Newspaper,
  Tags,
} from '@/lib/icons';
import {
  NEWS_CATEGORIES,
  chosenNewsCategories,
  newsCategoryKey,
  toggledNewsCategories,
  type NewsCategory,
} from '@/lib/news/categories';
import {
  NEWS_PERIODS,
  NEWS_READ_CHOICES,
  newsSourceLanguage,
  type NewsFilters,
} from '@/lib/news/navigation';
import type { NewsSource, NewsTopic } from '@/types/news';

interface NewsToolbarProps {
  filters: NewsFilters;
  onFilters: (patch: Partial<NewsFilters>) => void;
  search: string;
  onSearch: (search: string) => void;
  searchLimit: number;
  sources: readonly NewsSource[];
  topics: readonly NewsTopic[];
  /** Whether articles are filed under categories for this account: the filter is theirs. */
  categoriesOffered: boolean;
  /** The account's favourite categories: the ones « my categories » shows as chosen. */
  favourites: readonly NewsCategory[];
  /** Whether the account sets advertising aside: what was set aside can then be shown. */
  curated: boolean;
  /**
   * Receives the bar's place for what the articles shown offer (« sum up »): the selection
   * draws it there, between the search and the filters (`NewsBarSlot`).
   */
  actsRef?: (place: HTMLElement | null) => void;
  reset: () => void;
}

/** The original languages offered: the application's six, then the press a reader meets most. */
const SOURCE_LANGUAGES = ['fr', 'en', 'de', 'es', 'it', 'zh', 'pt', 'nl', 'ja', 'ar', 'ru'];

/** A civil day moved by whole days. */
function shiftDay(day: string, days: number): string {
  const moved = new Date(`${day}T00:00:00Z`);
  moved.setUTCDate(moved.getUTCDate() + days);
  return moved.toISOString().slice(0, 10);
}

/** A language's name in the reader's language; its tag when the platform names none. */
function languageName(tag: string, lng: Language): string {
  try {
    const name = new Intl.DisplayNames([getIntlLocale(lng)], { type: 'language' }).of(tag);
    return name ? name.charAt(0).toLocaleUpperCase(getIntlLocale(lng)) + name.slice(1) : tag;
  } catch {
    return tag;
  }
}

/** One identity among a list's, toggled. */
function toggled(values: readonly string[], id: string): string[] {
  return values.includes(id) ? values.filter(value => value !== id) : [...values, id].sort();
}

/** The period's words on its applied chip: its name, or its two dates. */
function periodLabel(filters: NewsFilters, lng: Language, t: TextTranslator): string {
  if (filters.period !== 'custom') return t(`news.filters.periods.${filters.period}`);
  const day = (value: string) => formatDate(value, lng, { dateStyle: 'medium', timeZone: 'UTC' });
  // `before` is exclusive on the wire; a reader reads its last INCLUDED day.
  const last = filters.before ? day(shiftDay(filters.before, -1)) : null;
  if (filters.from && last) return t('news.filters.between', { from: day(filters.from), to: last });
  return filters.from
    ? t('news.filters.since', { from: day(filters.from) })
    : t('news.filters.until', { to: last });
}

function useApplied({
  filters,
  onFilters,
  sources,
  topics,
}: Pick<NewsToolbarProps, 'filters' | 'onFilters' | 'sources' | 'topics'>): AppliedFilter[] {
  const { t, i18n } = useTranslation();
  const lng = languageOf(i18n.language);
  const applied: AppliedFilter[] = [];
  if (filters.read !== 'all')
    applied.push({
      key: 'read',
      label: t(`news.filters.reads.${filters.read}`),
      onRemove: () => onFilters({ read: 'all' }),
    });
  if (filters.period !== 'all')
    applied.push({
      key: 'period',
      label: periodLabel(filters, lng, t),
      onRemove: () => onFilters({ period: 'all', from: '', before: '' }),
    });
  for (const id of filters.source_ids)
    applied.push({
      key: `source:${id}`,
      label: sources.find(source => source.id === id)?.label ?? t('news.filters.removed'),
      onRemove: () => onFilters({ source_ids: filters.source_ids.filter(kept => kept !== id) }),
    });
  for (const id of filters.topic_ids)
    applied.push({
      key: `topic:${id}`,
      label: topics.find(topic => topic.id === id)?.rules.label ?? t('news.filters.removed'),
      onRemove: () => onFilters({ topic_ids: filters.topic_ids.filter(kept => kept !== id) }),
    });
  for (const category of filters.categories)
    applied.push({
      key: `category:${category}`,
      label: t(newsCategoryKey(category)),
      onRemove: () =>
        onFilters({ categories: filters.categories.filter(kept => kept !== category) }),
    });
  if (filters.source_language)
    applied.push({
      key: 'language',
      label: languageName(filters.source_language, lng),
      onRemove: () => onFilters({ source_language: '' }),
    });
  if (filters.hidden)
    applied.push({
      key: 'hidden',
      label: t('news.filters.hidden'),
      onRemove: () => onFilters({ hidden: false }),
    });
  if (filters.set_aside)
    applied.push({
      key: 'set_aside',
      label: t('news.filters.set_aside'),
      onRemove: () => onFilters({ set_aside: false }),
    });
  return applied;
}

/** When it was published: a named period, or two dates. */
function PeriodFilter({ filters, onFilters }: Pick<NewsToolbarProps, 'filters' | 'onFilters'>) {
  const { t } = useTranslation();
  const id = useId();
  // « Dates » with no date yet narrows nothing: it is the panel's own state until a date is
  // typed, and only then an address's.
  const [picking, setPicking] = useState(false);
  const shown = picking ? 'custom' : filters.period;
  return (
    <>
      <FilterGroup icon={CalendarRange} label={t('news.filters.period')}>
        {NEWS_PERIODS.map(period => (
          <FilterChip
            key={period}
            size="compact"
            active={shown === period}
            label={t(`news.filters.periods.${period}`)}
            onToggle={() => {
              setPicking(period === 'custom');
              if (period !== 'custom') onFilters({ period, from: '', before: '' });
            }}
          />
        ))}
      </FilterGroup>
      {shown === 'custom' ? (
        <div className="grid gap-3 sm:max-w-[23rem] sm:grid-cols-2">
          <FilterField icon={CalendarDays} label={t('news.filters.from')} htmlFor={`${id}-from`}>
            <Input
              id={`${id}-from`}
              type="date"
              value={filters.from}
              max={filters.before ? shiftDay(filters.before, -1) : undefined}
              onChange={event => onFilters({ period: 'custom', from: event.target.value })}
            />
          </FilterField>
          <FilterField icon={CalendarDays} label={t('news.filters.to')} htmlFor={`${id}-to`}>
            <Input
              id={`${id}-to`}
              type="date"
              // Shown as the last day included; kept as the first day excluded.
              value={filters.before ? shiftDay(filters.before, -1) : ''}
              min={filters.from || undefined}
              onChange={event =>
                onFilters({
                  period: 'custom',
                  before: event.target.value ? shiftDay(event.target.value, 1) : '',
                })
              }
            />
          </FilterField>
        </div>
      ) : null}
    </>
  );
}

export function NewsToolbar({
  filters,
  onFilters,
  search,
  onSearch,
  searchLimit,
  sources,
  topics,
  categoriesOffered,
  favourites,
  curated,
  actsRef,
  reset,
}: NewsToolbarProps) {
  const { t, i18n } = useTranslation();
  const mine = filters.view === 'categories';
  const chosen = chosenNewsCategories(mine, filters.categories, favourites);
  const lng = languageOf(i18n.language);
  const panel = useId();
  const [open, setOpen] = useState(false);
  const bar = useRef<HTMLDivElement>(null);
  // A filter taken away: the keyboard goes to the next one, else to the filters' button.
  useFocusKeeper(bar, {
    fallbacks: () => [bar.current?.querySelector<HTMLElement>(FILTERS_BUTTON_FOCUS)],
  });
  const applied = useApplied({ filters, onFilters, sources, topics });
  const feed = filters.view !== 'saved';
  const followed = topics.filter(topic => topic.rules.enabled);
  const languages = SOURCE_LANGUAGES.includes(filters.source_language)
    ? SOURCE_LANGUAGES
    : [...SOURCE_LANGUAGES, ...(filters.source_language ? [filters.source_language] : [])];
  return (
    <div ref={bar} className="space-y-2.5">
      {/* ONE line on every phone (owner, 2026-12-02): the search gives way, the acts beside
          it do not leave for a line of their own. Only an enlarged text at the narrowest
          width breaks the row, rather than crush the search under its neighbours. */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="min-w-[6rem] flex-1">
          {/* The field says « Search » alone (owner, 2026-12-05); its name says what it reads. */}
          <SearchInput
            value={search}
            onSearchChange={onSearch}
            debounceMs={300}
            maxLength={searchLimit}
            placeholder={t('common.search')}
            aria-label={t('news.filters.search')}
          />
        </div>
        {/* What the articles shown offer (« sum up »), drawn here by their selection. */}
        <div ref={actsRef} className="contents" />
        <FiltersButton
          open={open}
          count={applied.length}
          controls={panel}
          onToggle={() => setOpen(current => !current)}
        />
      </div>
      <AppliedFilters filters={applied} onClear={reset} />
      <FiltersPanel id={panel} open={open}>
        {feed ? (
          <FilterGroup icon={BookOpenCheck} label={t('news.filters.read')}>
            {NEWS_READ_CHOICES.map(read => (
              <FilterChip
                key={read}
                size="compact"
                active={filters.read === read}
                label={t(`news.filters.reads.${read}`)}
                onToggle={() => onFilters({ read })}
              />
            ))}
          </FilterGroup>
        ) : null}
        <PeriodFilter filters={filters} onFilters={onFilters} />
        {sources.length > 0 ? (
          <FilterGroup icon={Newspaper} label={t('news.filters.sources')}>
            {sources.map(source => (
              <FilterChip
                key={source.id}
                size="compact"
                active={filters.source_ids.includes(source.id)}
                label={source.label}
                className="h-auto min-h-8 whitespace-normal py-1 text-start [overflow-wrap:anywhere] sm:min-h-9"
                onToggle={() => onFilters({ source_ids: toggled(filters.source_ids, source.id) })}
              />
            ))}
          </FilterGroup>
        ) : null}
        {followed.length > 0 ? (
          <FilterGroup icon={Hash} label={t('news.filters.topics')}>
            {followed.map(topic => (
              <FilterChip
                key={topic.id}
                size="compact"
                active={filters.topic_ids.includes(topic.id)}
                label={topic.rules.label}
                className="h-auto min-h-8 whitespace-normal py-1 text-start [overflow-wrap:anywhere] sm:min-h-9"
                onToggle={() => onFilters({ topic_ids: toggled(filters.topic_ids, topic.id) })}
              />
            ))}
          </FilterGroup>
        ) : null}
        {/* A filter already in the address stays drawn, so that it can be taken away. */}
        {feed && (categoriesOffered || filters.categories.length > 0) ? (
          <FilterGroup icon={Tags} label={t('news.filters.categories')}>
            {NEWS_CATEGORIES.map(category => (
              <FilterChip
                key={category}
                size="compact"
                active={chosen.includes(category)}
                label={t(newsCategoryKey(category))}
                onToggle={() =>
                  onFilters({
                    categories: toggledNewsCategories(
                      mine,
                      filters.categories,
                      favourites,
                      category
                    ),
                  })
                }
              />
            ))}
          </FilterGroup>
        ) : null}
        <div className="flex flex-wrap items-end gap-x-4 gap-y-3">
          <div className="w-full sm:w-[17.25rem]">
            <FilterField
              icon={Languages}
              label={t('news.filters.language')}
              htmlFor={`${panel}-language`}
            >
              <NativeSelect
                id={`${panel}-language`}
                value={filters.source_language}
                onChange={event =>
                  onFilters({ source_language: newsSourceLanguage(event.target.value) })
                }
              >
                <option value="">{t('news.filters.languages_all')}</option>
                {languages.map(tag => (
                  <option key={tag} value={tag}>
                    {languageName(tag, lng)}
                  </option>
                ))}
              </NativeSelect>
            </FilterField>
          </div>
          {feed ? (
            <FilterChip
              size="compact"
              active={filters.hidden}
              label={t('news.filters.hidden')}
              onToggle={() => onFilters({ hidden: !filters.hidden })}
              className="mb-0.5"
            />
          ) : null}
          {feed && (curated || filters.set_aside) ? (
            <FilterChip
              size="compact"
              active={filters.set_aside}
              label={t('news.filters.set_aside')}
              onToggle={() => onFilters({ set_aside: !filters.set_aside })}
              className="mb-0.5"
            />
          ) : null}
        </div>
      </FiltersPanel>
    </div>
  );
}
