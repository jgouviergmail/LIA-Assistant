'use client';

/**
 * Who published an article, and when: the hour first, then the date (owner, 2026-12-01) —
 * and, apart, what it is filed under, where the reading says so (2026-12-02).
 *
 * A module of its own, calling no route: the home card draws this line too, and a surface
 * outside the News section must not carry the section's writers with it.
 */

import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Badge } from '@/components/ui/badge';
import { useAuth } from '@/hooks/useAuth';
import type { Language } from '@/i18n/settings';
import { accountTimezone } from '@/lib/account-timezone';
import { newsCategoryKey, type NewsCategory } from '@/lib/news/categories';
import { newsMoment } from '@/lib/news/presentation';
import { cn } from '@/lib/utils';

/**
 * One fact of the line, a drawn point before it. The line stands one point's width to the
 * left of its frame, which clips: the fact that opens a line shows no point, so a line that
 * wraps on a phone never ends, nor begins, on a dangling separator. The point is a drawing,
 * not a character: nothing reads it, and no word stands outside the line's frame.
 */
function Fact({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <span className={cn('relative min-w-0 pl-3', className)}>
      <span
        aria-hidden="true"
        className="absolute left-[0.3125rem] top-1/2 size-[0.1875rem] -translate-y-1/2 rounded-full bg-current"
      />
      {children}
    </span>
  );
}

/**
 * What an article is filed under, as chips of their own under its line (owner, 2026-12-02:
 * words at the end of the line were not read). Nothing is drawn for an article nobody judged.
 */
export function ArticleCategories({
  categories,
  className,
}: {
  categories: readonly NewsCategory[];
  className?: string;
}) {
  const { t } = useTranslation();
  if (categories.length === 0) return null;
  return (
    <ul
      aria-label={t('news.filters.categories')}
      className={cn('flex min-w-0 flex-wrap gap-1.5', className)}
    >
      {categories.map(category => (
        <li key={category} className="flex min-w-0">
          {/* A live trait with no state of its own: the theme's tint, never grey. */}
          <Badge size="sm">{t(newsCategoryKey(category))}</Badge>
        </li>
      ))}
    </ul>
  );
}

/** Never an invented date: an article its publisher did not date says so. */
export function ArticleMeta({
  source,
  published,
  lng,
  className,
}: {
  source: string;
  published: string | null;
  lng: Language;
  className?: string;
}) {
  const { t } = useTranslation();
  const { user } = useAuth();
  const moment = published ? newsMoment(published, lng, accountTimezone(user)) : null;
  return (
    <p className={cn('min-w-0 overflow-x-clip text-xs text-muted-foreground', className)}>
      <span className="-ml-3 flex flex-wrap items-center gap-y-0.5">
        <Fact className="break-words font-medium text-foreground/80 [overflow-wrap:anywhere]">
          {source}
        </Fact>
        {/* Spaces of their own: a name or a description computed from this line (a card's
            row described by it) must not read two facts as one word. */}{' '}
        {moment && published ? (
          <time dateTime={published} className="contents tabular-nums">
            {moment.time ? (
              <>
                <Fact>{moment.time}</Fact>{' '}
              </>
            ) : null}
            <Fact>{moment.date}</Fact>
          </time>
        ) : (
          <Fact>{t('news.article.date_unknown')}</Fact>
        )}
      </span>
    </p>
  );
}
