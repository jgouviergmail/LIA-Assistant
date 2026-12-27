/**
 * The rubrics of a page of the guide, and the short list that leads to them.
 *
 * One description draws both: a rubric is never listed without being there, and one
 * alone needs no list. The list stands from `xl`, in a column the page keeps free down
 * to its end, because the companion's own place is at the bottom of it (`EyesWidget`):
 * it hides neither a word nor an illustration, and no button of the page makes it move.
 * A screen too short for both keeps the companion's place (`.guide-outline`).
 *
 * The rubrics lay themselves out on the width of their column (`@container`), never
 * on the screen's: the rail and this list take their share of it.
 */

import type { ReactNode } from 'react';

import { GuideSection, type GuideSectionProps } from './GuideSection';

const OUTLINE_TITLE_ID = 'guide-outline';

export interface GuideRubricsProps {
  /** What heads the list: « On this page ». */
  label: string;
  /** What stands above the rubrics, from the top of the page: its title and its opening. */
  opening: ReactNode;
  /** In the page's order; the page leaves out those that have nothing to say. */
  rubrics: readonly GuideSectionProps[];
}

export function GuideRubrics({ label, opening, rubrics }: GuideRubricsProps) {
  return (
    <div className="xl:flex xl:gap-8">
      <div className="@container min-w-0 flex-1 space-y-12">
        {opening}
        {rubrics.map(rubric => (
          <GuideSection key={rubric.id} {...rubric} />
        ))}
      </div>
      <div className="hidden w-44 shrink-0 xl:block">
        {rubrics.length > 1 && (
          <nav
            aria-labelledby={OUTLINE_TITLE_ID}
            className="guide-outline sticky top-[calc(5rem+var(--dashboard-bars-h,0px))]"
          >
            <p id={OUTLINE_TITLE_ID} className="pb-2 text-xs font-semibold text-muted-foreground">
              {label}
            </p>
            <ul className="border-l border-border">
              {rubrics.map(({ id, title }) => (
                <li key={id}>
                  <a
                    href={`#${id}`}
                    className="-ml-px flex min-h-7 items-center border-l border-transparent py-1 pl-3 text-sm leading-snug text-muted-foreground transition-colors hover:border-primary hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
                  >
                    {title}
                  </a>
                </li>
              ))}
            </ul>
          </nav>
        )}
      </div>
    </div>
  );
}
