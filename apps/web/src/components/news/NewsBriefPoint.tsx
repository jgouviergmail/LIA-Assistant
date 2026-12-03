'use client';

/**
 * One point of « the essentials », as a line of a briefing (owner, 2026-12-02).
 *
 * A small picture — the illustration of the article the point rests on first — then the
 * point's sentences, one per line, then whatever its caller adds under them (its sources,
 * its passages). The sentences are the link to that article, stretched over the row so that
 * the picture opens it too; what the caller adds stands above the stretched link.
 *
 * A point whose article is gone keeps its words and wears the neutral cover: nothing is
 * linked that would not open.
 */

import Link from 'next/link';
import { Fragment, type ComponentType, type ReactNode } from 'react';
import type { Language } from '@/i18n/settings';
import { sentencesOf } from '@/lib/news/assist';
import { newsArticleHref } from '@/lib/news/navigation';
import { cn } from '@/lib/utils';
import type { NewsContentRef } from '@/types/news';
import { NewsCoverPlaceholder, NewsIllustration } from './NewsIllustration';

/** What opens the article: the application's link, or the home's own navigation. */
type RowLink = ComponentType<{
  href: string;
  className?: string;
  prefetch?: boolean;
  children: ReactNode;
}>;

const FRAME = 'aspect-square w-full self-start rounded-lg';
const STRETCHED =
  'transition-colors after:absolute after:inset-0 after:rounded-lg hover:text-primary focus-visible:outline-none focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-ring';

interface NewsBriefPointProps {
  text: string;
  /** The article the point rests on first: the one it pictures and opens; none when it left. */
  reference: NewsContentRef | null;
  /** Whether that article declared a picture; `null` when its record does not say. */
  hasImage: boolean | null;
  lng: Language;
  /** The link the row opens with (the dashboard's own, inside the home). */
  link?: RowLink;
  /** A preview: the point on a few lines, cut with an ellipsis; whole by default. */
  preview?: boolean;
  /** What stands under the sentences: sources, passages. */
  children?: ReactNode;
}

function Picture({ reference, hasImage }: Pick<NewsBriefPointProps, 'reference' | 'hasImage'>) {
  if (reference) {
    return <NewsIllustration reference={reference} available={hasImage} className={FRAME} />;
  }
  return (
    <span aria-hidden="true" className={cn('relative block overflow-hidden bg-muted', FRAME)}>
      <NewsCoverPlaceholder />
    </span>
  );
}

/** The point's words: one line per sentence, or a few lines of the whole in a preview. */
function Words({ text, lng, preview }: Pick<NewsBriefPointProps, 'text' | 'lng' | 'preview'>) {
  if (preview) return <>{text}</>;
  return (
    <>
      {sentencesOf(text, lng).map((sentence, index) => (
        <Fragment key={index}>
          {/* A space between two lines: read aloud, the sentences stay apart. */}
          {index > 0 ? ' ' : null}
          <span className={cn('block', index > 0 && 'mt-0.5 font-normal')}>{sentence}</span>
        </Fragment>
      ))}
    </>
  );
}

export function NewsBriefPoint({
  text,
  reference,
  hasImage,
  lng,
  link: RowAnchor = Link,
  preview = false,
  children,
}: NewsBriefPointProps) {
  const words = <Words text={text} lng={lng} preview={preview} />;
  return (
    <li className="relative -mx-2 grid min-w-0 grid-cols-[3.5rem_minmax(0,1fr)] items-start gap-x-3 rounded-lg p-2 transition-colors hover:bg-muted/40 sm:grid-cols-[4.5rem_minmax(0,1fr)]">
      <Picture reference={reference} hasImage={hasImage} />
      <div className="min-w-0 space-y-1">
        <p
          className={cn(
            'break-words text-sm font-medium leading-snug [overflow-wrap:anywhere]',
            preview && 'line-clamp-3'
          )}
        >
          {reference ? (
            <RowAnchor
              href={newsArticleHref(lng, reference)}
              prefetch={false}
              className={STRETCHED}
            >
              {words}
            </RowAnchor>
          ) : (
            words
          )}
        </p>
        {children}
      </div>
    </li>
  );
}
