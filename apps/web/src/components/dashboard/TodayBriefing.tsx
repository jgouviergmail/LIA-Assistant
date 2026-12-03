'use client';

import { DashboardLink as Link } from './DashboardNavigation';
import { Fragment, useRef, type ReactNode } from 'react';
import { Sunrise } from '@/lib/icons';
import { useTranslation } from 'react-i18next';
import type { UseBriefingResult } from '@/hooks/useBriefing';
import { useBriefingPreferences } from '@/hooks/useBriefingPreferences';
import type {
  BriefingPreferences,
  BriefingSection,
  BriefingWindows,
  CardsBundle,
} from '@/types/briefing';
import { BriefingError } from './BriefingError';
import { BriefingSynthesis } from './BriefingSynthesis';
import { DashboardDateHeading } from './DashboardDateHeading';
import { HeroLiaCard } from './HeroLiaCard';
import { PortraitHint } from './PortraitHint';
import { StarterChecklistCard } from './StarterChecklistCard';
import { InstallHint } from '@/components/pwa/InstallHint';
import { HeadingRule } from '@/components/ui/heading-rule';
import { QuickAccessCompact } from './QuickAccessCompact';
import { RefreshAllButton } from './RefreshAllButton';
import { CustomizeBriefingButton } from './CustomizeBriefingButton';
import { BriefingSetupHint } from './BriefingSetupHint';
import { unconfiguredCards } from '@/lib/briefing-setup';
import { settingsSectionHref } from '@/lib/settings-sections';
import { AgendaCard } from './cards/AgendaCard';
import { BirthdaysCard } from './cards/BirthdaysCard';
import { DocumentsCard } from './cards/DocumentsCard';
import { ForYouCard } from './cards/ForYouCard';
import { TasksCard } from './cards/TasksCard';
import { HealthCard } from './cards/HealthCard';
import { SmsCard } from './cards/SmsCard';
import { MailsCard } from './cards/MailsCard';
import { RemindersCard } from './cards/RemindersCard';
import { WeatherCard } from './cards/WeatherCard';
import { WorkboardCard } from './cards/WorkboardCard';
import { MediaCard } from './cards/MediaCard';
import { NewsCard } from './cards/NewsCard';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { CardSkeleton, CardsGridSkeleton, SynthesisSkeleton } from './BriefingSkeleton';
import { BriefingTextRecovery } from './BriefingTextRecovery';

/**
 * Today briefing — orchestrates the full home page flow with NON-BLOCKING rendering.
 *
 * Two independent network queries (see useBriefing) — the page renders progressively:
 *  1. Cards arrive first (fast, no LLM) → grid + Quick Access + Hero shown immediately
 *  2. Greeting + synthesis arrive later (LLM-bound) → swap from fallback to LLM text
 *
 * Layout (top → bottom):
 *   1. Civil date, then compact welcome with greeting and Chat/Services
 *   2. Independent radio (`aboveBriefing`, ADR-324), still available on briefing failure
 *   3. Quick Access (Help, Capabilities, LIA World where offered, Registers, Settings)
 *   4. "Mon dashboard" commands, synthesis and preference-ordered, scrollable cards
 */
/**
 * Ordered VISIBLE sections (UXR Lot 5, B4) — pure, pinned by tests: the
 * stored order filtered by the hidden set; a `hidden` status from the
 * backend is skipped too (belt and braces — the two must agree).
 */
export function visibleOrderedSections(
  preferences: BriefingPreferences | null,
  cards: CardsBundle
): BriefingSection[] {
  const order = preferences?.order?.length
    ? preferences.order
    : (Object.keys(CARD_RENDERERS) as BriefingSection[]);
  const hidden = new Set(preferences?.hidden ?? []);
  return order.filter(name => !hidden.has(name) && cards[name]?.status !== 'hidden');
}

/** One renderer per section — completeness vs the section names pinned by test. */
const CARD_RENDERERS: Record<
  BriefingSection,
  (
    cards: CardsBundle,
    common: {
      isRefreshing: boolean;
      onRefresh: () => void;
      onInvalidate: () => void;
      staggerIndex: number;
    },
    windows: BriefingWindows
  ) => React.ReactElement
> = {
  weather: (c, p) => <WeatherCard section={c.weather} {...p} />,
  birthdays: (c, p, w) => <BirthdaysCard section={c.birthdays} windows={w} {...p} />,
  reminders: (c, p) => <RemindersCard section={c.reminders} {...p} />,
  health: (c, p) => <HealthCard section={c.health} {...p} />,
  sms: (c, p) => <SmsCard section={c.sms} {...p} />,
  agenda: (c, p) => <AgendaCard section={c.agenda} {...p} />,
  mails: (c, p) => <MailsCard section={c.mails} {...p} />,
  for_you: (c, p) => <ForYouCard section={c.for_you} {...p} />,
  tasks: (c, p) => <TasksCard section={c.tasks} {...p} />,
  documents: (c, p) => <DocumentsCard section={c.documents} {...p} />,
  workboard: (c, p) => <WorkboardCard section={c.workboard} {...p} />,
  media: (c, p) => <MediaCard section={c.media} {...p} />,
  news: (c, p) => <NewsCard section={c.news} {...p} />,
};

/**
 * The preference-ordered grid (extracted — CC discipline). All cards hidden
 * → a discreet CTA to the settings instead of an empty grid.
 */
function BriefingCardsGrid({
  cards,
  windows,
  sections,
  refreshingSections,
  refetchSection,
  invalidateSection,
  settingsHref,
  lng,
}: {
  cards: CardsBundle;
  windows: BriefingWindows;
  sections: BriefingSection[];
  refreshingSections: Set<string>;
  refetchSection: (section: BriefingSection) => void;
  invalidateSection: (section: BriefingSection) => void;
  settingsHref: string;
  lng: string;
}) {
  const { t } = useTranslation();
  if (sections.length === 0) {
    return (
      <p className="px-1 text-sm italic text-muted-foreground">
        {t('dashboard.briefing.all_hidden')}{' '}
        <Link
          href={settingsHref}
          className="font-semibold text-primary underline decoration-primary/40 hover:text-primary/80"
        >
          {t('dashboard.briefing.all_hidden_cta')}
        </Link>
      </p>
    );
  }
  return (
    <>
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 sm:gap-5">
        {sections.map((name, index) => (
          <div key={name} className="contents">
            {/* A pending section is read on its own request: its tile holds the
                card's geometry, never a missing source (D3). */}
            {cards[name]?.status === 'pending' ? (
              <CardSkeleton />
            ) : (
              CARD_RENDERERS[name](
                cards,
                {
                  isRefreshing: refreshingSections.has(name) || refreshingSections.has('all'),
                  onRefresh: () => refetchSection(name),
                  onInvalidate: () => invalidateSection(name),
                  staggerIndex: index,
                },
                windows
              )
            )}
          </div>
        ))}
      </div>
      {sections.some(name => cards[name]?.status === 'pending') && <LoadingAnnouncement />}
      {/* W7: a card with no source renders NOTHING (BriefingCard returns null),
          so an unconfigured account used to face silent holes. Name them once,
          below the grid, each linking to the settings that fill it. */}
      <BriefingSetupHint cards={unconfiguredCards(cards, sections)} lng={lng} />
    </>
  );
}

interface TodayBriefingProps {
  /** Independent page content below the welcome, kept available on briefing failure. */
  aboveBriefing?: ReactNode;
  /** The briefing controller its host owns (`useBriefing`), so a suspended host keeps it. */
  briefing: UseBriefingResult;
}
export function TodayBriefing({ aboveBriefing, briefing }: TodayBriefingProps) {
  const { t, i18n } = useTranslation();
  const heading = useRef<HTMLHeadingElement>(null);
  const {
    cards,
    windows,
    text,
    cardsLoading,
    textLoading,
    textUnavailable,
    error,
    refetchAll,
    refetchSection,
    invalidateSection,
    refreshingSections,
  } = briefing;
  // UXR Lot 5 (B4): grid preferences (visibility + order) — NULL/loading
  // falls back to the historical layout inside visibleOrderedSections.
  const { preferences } = useBriefingPreferences();
  const lng = (i18n.language || 'fr').split('-')[0];

  // Page-level error only when BOTH queries fail without any data — otherwise
  // each section renders independently (errors handled per-card). Quick Access
  // stays: it is NAVIGATION, not briefing content, and it is the ONLY
  // always-visible door to Relations (no nav slot — R01 header clips at 5), so
  // a briefing outage must not strand that destination.
  if (error && !cards && !text) {
    return (
      <div className="space-y-5 sm:space-y-6">
        <DashboardDateHeading lng={lng} />
        <Fragment key="independent-content">{aboveBriefing}</Fragment>
        <QuickAccessCompact lng={lng} />
        <BriefingError onRetry={refetchAll} />
      </div>
    );
  }

  return (
    <div className="space-y-5 sm:space-y-6">
      <DashboardDateHeading lng={lng} />
      <HeroLiaCard greeting={text?.greeting ?? null} isLoadingGreeting={textLoading} />
      <Fragment key="independent-content">{aboveBriefing}</Fragment>

      {/* QW-10: discreet "I refined my understanding of you" line when the
          portrait was recompiled recently (renders nothing otherwise). */}
      <PortraitHint />

      {/* UXR Lot 6 (A10): dismissible "getting started" checklist — renders
          nothing once dismissed or celebrated. */}
      <StarterChecklistCard />

      {/* UXR Lot 9 (A6): contextual PWA install nudge (≥3 visits, never in
          standalone, dismissible forever). */}
      <InstallHint />

      {/* Quick Access — placed ABOVE the cards grid as requested */}
      <QuickAccessCompact lng={lng} />

      <section className="space-y-4" aria-labelledby="briefing-section-heading">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2
            ref={heading}
            tabIndex={-1}
            id="briefing-section-heading"
            className="flex items-center gap-2 text-base sm:text-lg font-semibold tracking-tight text-foreground"
          >
            <Sunrise className="h-5 w-5 text-primary shrink-0" aria-hidden="true" />
            {t('dashboard.briefing.section_title')}
          </h2>
          {/* The rubrique hairline every screen draws (owner request
              2026-10-21), between the heading and its own controls. */}
          <HeadingRule />
          <div className="flex items-center gap-1">
            {/* UX P10: the grid is customizable (UXR Lot 5) — say it HERE. */}
            <CustomizeBriefingButton lng={lng} />
            <RefreshAllButton
              onClick={() => refetchSection('all')}
              isRefreshing={refreshingSections.size > 0}
            />
          </div>
        </div>

        {(text || textLoading) && (
          <div className="rounded-surface border border-primary/15 bg-card p-4 sm:p-5">
            <BriefingPoint text={text} loading={textLoading} />
          </div>
        )}
        <BriefingTextRecovery
          unavailable={textUnavailable}
          loading={textLoading}
          onRetry={refetchAll}
          onRecovered={() => heading.current?.focus()}
        />

        {error && cards && (
          <p
            role="alert"
            className="rounded-surface border border-warning/30 bg-warning/5 px-4 py-3 text-sm text-foreground"
          >
            {t('dashboard.briefing.refresh_error')}
          </p>
        )}

        {/* Cards (UXR Lot 5, B4): ordered by the user's preferences, hidden
            cards never rendered (and never fetched backend-side). */}
        {cards && windows ? (
          <BriefingCardsGrid
            cards={cards}
            windows={windows}
            sections={visibleOrderedSections(preferences, cards)}
            refreshingSections={refreshingSections}
            refetchSection={refetchSection}
            invalidateSection={invalidateSection}
            // UX P10: land on the briefing-grid section, not the bare page.
            settingsHref={settingsSectionHref(lng, 'briefing-grid')}
            lng={lng}
          />
        ) : cardsLoading ? (
          <CardsGridSkeleton />
        ) : null}
      </section>
    </div>
  );
}

/** Progressive synthesis has one owner, independent of the card grid. */
function BriefingPoint({ text, loading }: { text: UseBriefingResult['text']; loading: boolean }) {
  const { t } = useTranslation();
  if (text?.synthesis) return <BriefingSynthesis synthesis={text.synthesis} />;
  if (loading) return <SynthesisSkeleton />;
  if (!text) return null;
  return (
    <p className="text-sm italic text-muted-foreground" role="status">
      {t('dashboard.briefing.synthesis_unavailable')}
    </p>
  );
}
