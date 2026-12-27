'use client';

/**
 * « Figure to check »: said beside an article's words when their translation holds a figure its
 * checks could not find in the publisher's text (ADR-402 (t)).
 *
 * A reserve, never a verdict: the words stay what is shown, and the article's own page sets the
 * publisher's words under them (`NewsBlockNotes`). It stands beside the words it concerns and
 * nowhere else: a surface that shows a title alone says nothing of a doubt in the lead.
 * `figure-doubt.guard.test.ts` holds every module of the page that shows an article's words.
 */

import { useTranslation } from 'react-i18next';
import { Badge } from '@/components/ui/badge';
import { cn } from '@/lib/utils';
import type { NewsEvidenceArticle } from '@/types/news';

export function NewsFigureSign({ className }: { className?: string }) {
  const { t } = useTranslation();
  return (
    // Beside words that may be cut, never cut itself; alone on a narrow line, its own words wrap,
    // broken as the words around it are where one of them is longer than the line.
    <Badge
      variant="warning"
      size="sm"
      className={cn('max-w-full shrink-0 [overflow-wrap:anywhere]', className)}
    >
      {t('news.article.figures_to_check')}
    </Badge>
  );
}

/** The sign, for the words an answer shows of ONE block of an article it read; else nothing. */
export function QuotedFigureSign({
  article,
  block,
  className,
}: {
  /** The article the words come from; none when they are not an article's (a public page). */
  article: NewsEvidenceArticle | undefined;
  /** The block they were read in: `NEWS_TITLE_BLOCK` for the title. */
  block: string;
  className?: string;
}) {
  const doubtful = article?.marks?.some(mark => mark.block_id === block) ?? false;
  return doubtful ? <NewsFigureSign className={className} /> : null;
}
