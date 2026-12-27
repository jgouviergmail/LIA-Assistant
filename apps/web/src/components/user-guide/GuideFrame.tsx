'use client';

/**
 * What stays around a chapter while the reader goes from one to the next: the
 * list of chapters (a rail from `lg`, a fold on a phone) and the previous and
 * next ones. The guide's home shows through untouched.
 */

import Link from 'next/link';
import { useParams } from 'next/navigation';
import { useEffect, useRef, type ReactNode, type RefObject } from 'react';

import { Disclosure } from '@/components/ui/disclosure';
import { useGuideOffer } from '@/hooks/useGuideOffer';
import { useTranslation } from '@/i18n/client';
import type { Language } from '@/i18n/settings';
import type { TextTranslator } from '@/i18n/types';
import { ArrowLeft, ArrowRight, BookOpen } from '@/lib/icons';
import { GUIDE_GROUPS } from '@/lib/user-guide/chapters';
import { guideChapterHref, guideHomeHref } from '@/lib/user-guide/links';
import { offeredChapters } from '@/lib/user-guide/offer';
import type { GuideChapterCard } from '@/lib/user-guide/view';
import { GUIDE_CHAPTER_VISUALS } from '@/lib/user-guide/visuals';
import { cn } from '@/lib/utils';

const ROW =
  'flex min-h-10 items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring';

interface ChapterListProps {
  lng: Language;
  chapters: readonly GuideChapterCard[];
  /** The chapter being read, as the URL names it. */
  current: string;
  t: TextTranslator;
}

function ChapterList({ lng, chapters, current, t }: ChapterListProps) {
  return (
    <nav aria-label={t('user_guide.rail.label')} className="space-y-4">
      <Link href={guideHomeHref(lng)} className={cn(ROW, 'font-medium hover:bg-accent/50')}>
        <BookOpen aria-hidden="true" className="h-4 w-4 shrink-0 text-primary" />
        {t('user_guide.rail.home')}
      </Link>
      {GUIDE_GROUPS.map(group => {
        const members = chapters.filter(chapter => chapter.group === group);
        if (members.length === 0) return null;
        return (
          <div key={group}>
            <p className="px-2.5 pb-1 text-xs font-semibold text-muted-foreground">
              {t(`user_guide.groups.${group}.title`)}
            </p>
            <ul className="space-y-0.5">
              {members.map(chapter => {
                const Icon = GUIDE_CHAPTER_VISUALS[chapter.id].icon;
                const reading = chapter.id === current;
                return (
                  <li key={chapter.id}>
                    <Link
                      href={guideChapterHref(lng, chapter.id)}
                      aria-current={reading ? 'page' : undefined}
                      className={cn(
                        ROW,
                        reading
                          ? 'bg-primary/10 font-semibold text-primary'
                          : 'text-foreground/90 hover:bg-accent/50'
                      )}
                    >
                      <Icon aria-hidden="true" className="h-4 w-4 shrink-0 text-primary" />
                      <span className="min-w-0">{chapter.title}</span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </nav>
  );
}

function PagerLink({
  lng,
  chapter,
  direction,
  t,
}: {
  lng: Language;
  chapter: GuideChapterCard | undefined;
  direction: 'previous' | 'next';
  t: TextTranslator;
}) {
  if (!chapter) return null;
  const forward = direction === 'next';
  const Arrow = forward ? ArrowRight : ArrowLeft;
  return (
    <Link
      href={guideChapterHref(lng, chapter.id)}
      rel={forward ? 'next' : 'prev'}
      className={cn(
        'flex min-w-0 flex-1 basis-64 items-center gap-3 rounded-surface border border-border bg-card p-4 transition-colors hover:border-primary/60 hover:bg-accent/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
        forward && 'flex-row-reverse text-right sm:ml-auto'
      )}
    >
      <Arrow aria-hidden="true" className="h-5 w-5 shrink-0 text-primary" />
      <span className="min-w-0">
        <span className="block text-xs text-muted-foreground">
          {t(`user_guide.pager.${direction}`)}
        </span>
        <span className="block font-semibold">{chapter.title}</span>
      </span>
    </Link>
  );
}

/**
 * Keep the chapter being read in sight in the rail, which is longer than a laptop's
 * screen. The rail alone scrolls: `scrollIntoView` would move the page with it.
 */
function useCurrentInSight(
  current: string | undefined,
  rows: number
): RefObject<HTMLDivElement | null> {
  const rail = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const list = rail.current;
    const row = list?.querySelector<HTMLElement>('[aria-current="page"]');
    if (!list || !row) return;
    const above = row.offsetTop < list.scrollTop;
    const below = row.offsetTop + row.offsetHeight > list.scrollTop + list.clientHeight;
    if (above || below) list.scrollTop = row.offsetTop - (list.clientHeight - row.offsetHeight) / 2;
  }, [current, rows]);
  return rail;
}

export interface GuideFrameProps {
  lng: Language;
  chapters: readonly GuideChapterCard[];
  children: ReactNode;
}

export function GuideFrame({ lng, chapters, children }: GuideFrameProps) {
  const { t } = useTranslation(lng);
  const { chapter: current } = useParams<{ chapter?: string }>();
  const offered = offeredChapters(chapters, useGuideOffer());
  const rail = useCurrentInSight(current, offered.length);
  if (current === undefined) return children;

  const position = offered.findIndex(chapter => chapter.id === current);
  const list = <ChapterList lng={lng} chapters={offered} current={current} t={t} />;
  return (
    <div className="lg:flex lg:gap-8">
      {/* The aside is as tall as the row, so that its sticky child has room to travel. */}
      <aside className="hidden lg:block lg:w-64 lg:shrink-0">
        <div
          ref={rail}
          className="sticky top-[calc(5rem+var(--dashboard-bars-h,0px))] max-h-[calc(100dvh-6rem-var(--dashboard-bars-h,0px))] overflow-y-auto pb-4 pr-1"
        >
          {list}
        </div>
      </aside>
      <div className="min-w-0 flex-1 space-y-10">
        {/* Keyed by the chapter: choosing one folds the list again. */}
        <Disclosure
          key={current}
          icon={BookOpen}
          title={t('user_guide.rail.label')}
          className="lg:hidden"
        >
          <div className="pb-3">{list}</div>
        </Disclosure>
        {children}
        {position >= 0 && (
          // It keeps to the text's column: the one beside it is the outline's (`GuideRubrics`).
          <nav aria-label={t('user_guide.pager.label')} className="flex flex-wrap gap-3 xl:pr-52">
            <PagerLink lng={lng} chapter={offered[position - 1]} direction="previous" t={t} />
            <PagerLink lng={lng} chapter={offered[position + 1]} direction="next" t={t} />
          </nav>
        )}
      </div>
    </div>
  );
}
