'use client';

import { useId, useState, type ReactNode } from 'react';
import {
  Compass,
  Dumbbell,
  MapPin,
  MessagesSquare,
  PenLine,
  Repeat,
  Sparkles,
  type LucideIcon,
} from '@/lib/icons';
import { Badge } from '@/components/ui/badge';
import { FilterChip } from '@/components/ui/filter-chip';
import { HeadingRule } from '@/components/ui/heading-rule';
import { SectionHeader } from '@/components/ui/section-header';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import { CEFR_LEVELS, levelFit } from '@/lib/language-quarter/session';
import { levelFitTone } from '@/lib/status-tone';
import { cn } from '@/lib/utils';
import type {
  LanguageCatalog,
  LanguageLearner,
  SituationEntry,
  SituationTheme,
  VenueId,
} from '@/types/language';
import { THEME_ICONS } from './themeIcons';

/** What the person picked in the catalogue; the preparation asks the rest. */
export type CatalogueChoice =
  | { activity: 'situation'; situation: SituationEntry; venue: VenueId }
  | { activity: 'custom' }
  /** A conversation with a character of the quarter; `npc`, the one the person came to meet. */
  | { activity: 'encounter'; npc?: string }
  | { activity: 'review' }
  | { activity: 'drill' };

type Placed = SituationEntry & { venue: VenueId; order: number };

function placed(catalog: LanguageCatalog): Placed[] {
  return catalog.venues
    .flatMap(venue => venue.situations.map(situation => ({ ...situation, venue: venue.id })))
    .map((situation, order) => ({ ...situation, order }));
}

/** One tile of the gallery: a native button the size of its row's tallest. */
function Tile({
  icon: Icon,
  title,
  description,
  foot,
  unavailable,
  onChoose,
}: {
  icon: LucideIcon;
  title: string;
  description: string;
  foot?: ReactNode;
  unavailable?: string;
  onChoose: () => void;
}) {
  const id = useId();
  return (
    <button
      type="button"
      aria-describedby={`${id}-description`}
      aria-disabled={unavailable ? true : undefined}
      onClick={() => {
        if (!unavailable) onChoose();
      }}
      className={cn(
        'flex h-full w-full min-w-0 flex-col gap-2 rounded-lg border bg-card p-4 text-start shadow-sm transition-colors',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background',
        unavailable ? 'cursor-not-allowed bg-muted' : 'hover:border-primary/40 hover:bg-primary/5'
      )}
    >
      <span className={cn('flex items-start gap-2', unavailable && 'opacity-60')}>
        <Icon className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
        <span className="min-w-0 break-words font-semibold">{title}</span>
      </span>
      <span
        id={`${id}-description`}
        className={cn('text-sm text-muted-foreground', unavailable && 'opacity-60')}
      >
        {unavailable ?? description}
      </span>
      {foot && (
        <span className="mt-auto flex w-full flex-wrap items-center gap-2 border-t pt-2 text-sm">
          {foot}
        </span>
      )}
    </button>
  );
}

/**
 * What to practise: the person's own ways in (their own situation, a chat with someone of the
 * quarter, a conversation built on the words due for review), then the everyday situations of
 * the quarter, each with the level it suits first against the learner's own.
 */
export function LanguageCatalogue({
  lng,
  catalog,
  learner,
  dueCount,
  venue,
  onChoose,
}: {
  lng: Language;
  catalog: LanguageCatalog;
  learner: LanguageLearner;
  /** Entries due for review now; null while they are read. */
  dueCount: number | null;
  /** A venue of the World the quarter was entered from. */
  venue?: VenueId | null;
  onChoose: (choice: CatalogueChoice) => void;
}) {
  const { t } = useTranslation(lng);
  const headingId = useId();
  const [theme, setTheme] = useState<SituationTheme | null>(null);
  const [onlyVenue, setOnlyVenue] = useState<VenueId | null>(venue ?? null);
  const situations = placed(catalog);
  const themes = Array.from(new Set(situations.map(situation => situation.theme)));
  const visible = situations
    .filter(item => (!theme || item.theme === theme) && (!onlyVenue || item.venue === onlyVenue))
    .sort(
      (a, b) => CEFR_LEVELS.indexOf(a.level) - CEFR_LEVELS.indexOf(b.level) || a.order - b.order
    );
  const language = t(`languageQuarter.names.${learner.language}`);
  return (
    <section className="space-y-6" aria-labelledby={headingId}>
      <SectionHeader
        id={headingId}
        level={2}
        icon={Compass}
        title={t('languageQuarter.catalogue.title')}
        description={t('languageQuarter.catalogue.intro', { language })}
      />
      <div className="space-y-3">
        <div className="flex items-center gap-3">
          <h3 className="flex shrink-0 items-center gap-2 text-sm font-semibold">
            <Sparkles className="size-4 shrink-0 text-primary" aria-hidden="true" />
            {t('languageQuarter.catalogue.yourWay')}
          </h3>
          <HeadingRule />
        </div>
        <ul className="grid auto-rows-fr gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <li>
            <Tile
              icon={PenLine}
              title={t('languageQuarter.catalogue.custom.title')}
              description={t('languageQuarter.catalogue.custom.description')}
              onChoose={() => onChoose({ activity: 'custom' })}
            />
          </li>
          <li>
            <Tile
              icon={MessagesSquare}
              title={t('languageQuarter.catalogue.encounter.title')}
              description={t('languageQuarter.catalogue.encounter.description')}
              // Opened at a venue's door, the conversation is with its keeper, until cleared.
              onChoose={() =>
                onChoose(
                  onlyVenue
                    ? { activity: 'encounter', npc: `keeper.${onlyVenue}` }
                    : { activity: 'encounter' }
                )
              }
            />
          </li>
          <li>
            <Tile
              icon={Repeat}
              title={t('languageQuarter.catalogue.review.title')}
              description={t('languageQuarter.catalogue.review.description')}
              unavailable={dueCount === 0 ? t('languageQuarter.catalogue.review.empty') : undefined}
              foot={
                dueCount ? (
                  <Badge variant="info">
                    {t('languageQuarter.catalogue.review.due', { count: dueCount })}
                  </Badge>
                ) : undefined
              }
              onChoose={() => onChoose({ activity: 'review' })}
            />
          </li>
          <li>
            <Tile
              icon={Dumbbell}
              title={t('languageQuarter.catalogue.drill.title')}
              description={t('languageQuarter.catalogue.drill.description')}
              onChoose={() => onChoose({ activity: 'drill' })}
            />
          </li>
        </ul>
      </div>
      <div className="space-y-3">
        <div className="flex items-center gap-3">
          <h3 className="flex shrink-0 items-center gap-2 text-sm font-semibold">
            <MapPin className="size-4 shrink-0 text-primary" aria-hidden="true" />
            {t('languageQuarter.catalogue.situations')}
          </h3>
          <HeadingRule />
        </div>
        <div
          role="group"
          aria-label={t('languageQuarter.catalogue.filters')}
          className="flex flex-wrap gap-2"
        >
          <FilterChip
            className={theme === null ? undefined : 'bg-card'}
            active={theme === null}
            label={t('languageQuarter.catalogue.allThemes')}
            onToggle={() => setTheme(null)}
          />
          {themes.map(value => (
            <FilterChip
              key={value}
              className={theme === value ? undefined : 'bg-card'}
              active={theme === value}
              icon={THEME_ICONS[value]}
              label={t(`languageQuarter.themes.${value}`)}
              onToggle={() => setTheme(theme === value ? null : value)}
            />
          ))}
          {onlyVenue && (
            <FilterChip
              active
              icon={MapPin}
              label={t('languageQuarter.catalogue.onlyVenue', {
                venue: t(`languageQuarter.venues.${onlyVenue}`),
              })}
              onToggle={() => setOnlyVenue(null)}
            />
          )}
        </div>
        <ul className="grid auto-rows-fr gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
          {visible.map(item => {
            const fit = levelFit(learner.level, item.level);
            return (
              <li key={item.id}>
                <Tile
                  icon={THEME_ICONS[item.theme]}
                  title={t(`languageQuarter.situations.${item.id}.title`)}
                  description={t(`languageQuarter.situations.${item.id}.goal`)}
                  foot={
                    <>
                      <span className="flex min-w-0 items-center gap-1 text-muted-foreground">
                        <MapPin className="size-3.5 shrink-0" aria-hidden="true" />
                        <span className="break-words">
                          {t(`languageQuarter.venues.${item.venue}`)}
                        </span>
                      </span>
                      <Badge variant={levelFitTone(fit)} className="ms-auto">
                        {item.level} · {t(`languageQuarter.catalogue.fit.${fit}`)}
                      </Badge>
                    </>
                  }
                  onChoose={() =>
                    onChoose({ activity: 'situation', situation: item, venue: item.venue })
                  }
                />
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}
