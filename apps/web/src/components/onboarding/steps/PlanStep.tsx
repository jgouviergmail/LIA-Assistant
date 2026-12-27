'use client';

/**
 * « Commence par l'essentiel » — the map of the application, and what each page
 * is for.
 *
 * The map is the header's own row for this account (`plan-map.ts`): a page the
 * instance does not offer is not on it. What a page is for is the guide's own
 * sentence (`plan-pages.ts`); the step writes none, and a page whose sentence is
 * not there keeps its name.
 *
 * At arrival the map walks through the pages a newcomer starts with, then comes
 * back to the home page; the first touch ends the walk. With reduced motion it
 * walks nowhere.
 */
import { useEffect, useRef, useState, type RefObject } from 'react';

import { offeredNavEntries } from '@/components/dashboard/offered-destinations';
import { FilterChip } from '@/components/ui/filter-chip';
import type { DashboardDestination } from '@/lib/dashboard-nav';
import { DESTINATION_ICONS } from '@/lib/dashboard-nav-icons';
import { MousePointerClick } from '@/lib/icons';
import type { PageSentences } from '@/lib/user-guide/page-sentences';
import { guidePageName } from '@/lib/user-guide/references';
import { prefersReducedMotion } from '@/lib/utils/motion';

import { useTour } from '../tour-context';
import { useTourText } from '../tour-text';
import { TourStepLayout } from '../TourStepLayout';
import { useTimeline } from '../useTimeline';
import { firstPages, planSections, type PlanSection } from './plan-map';
import { usePlanPages } from './plan-pages';

/** LIA says its line, then each of the first pages is shown for a moment. */
const WALK_START_MS = 900;
const WALK_PAGE_MS = 1500;
/**
 * The walk's last page is drawn, then the card becomes one a screen reader reads aloud: a
 * moment of its own, so that the card is live before its next words and not as its last ones
 * arrive (a region that becomes live as its words change is not reliably read, and the walk's
 * own pages are not to be read at all).
 */
const WALK_SETTLE_MS = 300;

type Segment = DashboardDestination['segment'];

/** A page of the map: its glyph, its name, and what it is for where the guide says it. */
function PageWords({ page, pages }: { page: DashboardDestination; pages: PageSentences | null }) {
  const { say } = useTourText();
  const Glyph = DESTINATION_ICONS[page.segment];
  const sentence = pages?.[guidePageName(page.segment)];
  return (
    <>
      <span className="tour-tile-icon" aria-hidden="true">
        <Glyph />
      </span>
      <div className="min-w-0">
        <strong className="block text-sm font-semibold">{say(page.labelKey)}</strong>
        {sentence ? <p className="tour-plan-sentence">{sentence}</p> : null}
      </div>
    </>
  );
}

/**
 * The page being shown, in the room of the longest one. Every page of the map is laid out
 * under it, unseen and unread, so that going from one page to the next moves nothing: a
 * sentence takes one line here and three there, in a language or at a width nobody measured.
 * A narrow frame gives that room back (the stylesheet): the card stands under the map there,
 * and grows over nothing.
 */
function ShownPage({
  shown,
  all,
  pages,
  spoken,
  cardRef,
}: {
  shown: DashboardDestination | undefined;
  all: readonly DashboardDestination[];
  pages: PageSentences | null;
  spoken: boolean;
  cardRef: RefObject<HTMLDivElement | null>;
}) {
  return (
    <div className="tour-plan-room">
      {all.map(page => (
        <div key={page.segment} className="tour-plan-detail" aria-hidden="true">
          <PageWords page={page} pages={pages} />
        </div>
      ))}
      {/* Read aloud once nothing moves it by itself: the walk is for the eye alone. */}
      <div
        ref={cardRef}
        className="tour-plan-detail"
        data-testid="plan-detail"
        aria-live={spoken ? 'polite' : 'off'}
      >
        {shown ? <PageWords key={shown.segment} page={shown} pages={pages} /> : null}
      </div>
    </div>
  );
}

/** One section of the map: its name, and its pages to touch. */
function MapSection({
  section,
  shown,
  onTouch,
}: {
  section: PlanSection;
  shown: Segment;
  onTouch: (segment: Segment) => void;
}) {
  const { say } = useTourText();
  const name = say(section.labelKey);
  const Icon = section.icon;
  return (
    <div className="tour-plan-group" role="group" aria-label={name}>
      <p className="tour-plan-name" aria-hidden="true">
        <Icon />
        {name}
      </p>
      <div className="tour-plan-pages">
        {section.pages.map(page => (
          <FilterChip
            key={page.segment}
            size="compact"
            icon={DESTINATION_ICONS[page.segment]}
            label={say(page.labelKey)}
            active={shown === page.segment}
            onClick={() => onTouch(page.segment)}
          />
        ))}
      </div>
    </div>
  );
}

export function PlanStep() {
  const { lng, offer, narrow } = useTour();
  const { say } = useTourText();
  const pages = usePlanPages(lng);
  const sections = planSections(offeredNavEntries(offer.config, offer.user?.is_superuser === true));
  const first = firstPages(sections);
  // The walk: the first page while LIA speaks, each of the first pages in turn, the first again.
  const stops = first.length > 0 ? [first[0], ...first, first[0]] : [];
  const waits = [WALK_START_MS, ...first.map(() => WALK_PAGE_MS), WALK_SETTLE_MS];
  const moment = useTimeline(waits);
  const [touched, setTouched] = useState<Segment | null>(null);
  const walking = touched === null && moment < stops.length - 1;
  // Nothing moves the card by itself any more: the walk has drawn its last page (and, with
  // reduced motion, never started), or the person took over.
  const settled = touched !== null || moment >= waits.length;
  const all = sections.flatMap(section => section.pages);
  const shown =
    all.find(page => page.segment === touched) ?? stops[Math.min(moment, stops.length - 1)];
  // The top of the map is never under the card: the card is held over the sections after it.
  const [top, ...rest] = sections;
  const card = useRef<HTMLDivElement>(null);
  // Counted, so that the same page touched again answers again.
  const [touches, setTouches] = useState(0);
  const touch = (segment: Segment) => {
    setTouched(segment);
    setTouches(count => count + 1);
  };

  // A page touched brings its card into sight, where a frame is too small to hold it there
  // (it does nothing where the card already shows), once the card holds the page's words. The
  // walk never scrolls: the page moves for the person alone.
  useEffect(() => {
    if (touches === 0) return;
    card.current?.scrollIntoView({
      block: 'nearest',
      behavior: prefersReducedMotion() ? 'auto' : 'smooth',
    });
  }, [touches]);

  return (
    <TourStepLayout
      line={say('onboarding.plan.line')}
      expression={walking ? 'attentive' : 'joy'}
      title={say('onboarding.plan.title')}
      lede={say('onboarding.plan.lede')}
      stageLabel={say('onboarding.plan.stage_label')}
      stage={
        <div className="tour-plan">
          {top ? <MapSection section={top} shown={shown?.segment ?? ''} onTouch={touch} /> : null}
          <div className="tour-plan-rest">
            {rest.map(section => (
              <MapSection
                key={section.id}
                section={section}
                shown={shown?.segment ?? ''}
                onTouch={touch}
              />
            ))}
            <ShownPage shown={shown} all={all} pages={pages} spoken={settled} cardRef={card} />
          </div>
          <p className="tour-stage-note">
            <MousePointerClick
              className="mr-1 inline h-3.5 w-3.5 align-[-2px] text-primary"
              aria-hidden="true"
            />
            {say('onboarding.plan.hint')}
          </p>
        </div>
      }
    >
      {/* Beside the map, where there is room: on a narrow frame the map says it all. */}
      {narrow || first.length === 0 ? null : (
        <ul className="tour-doors" data-testid="plan-doors">
          {first.map(page => (
            <li key={page.segment} className="tour-door">
              <PageWords page={page} pages={pages} />
            </li>
          ))}
        </ul>
      )}
    </TourStepLayout>
  );
}
