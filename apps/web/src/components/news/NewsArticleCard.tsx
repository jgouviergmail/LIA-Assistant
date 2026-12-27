'use client';

/**
 * An article in the feed, in the shapes its layouts ask for: a row of a list, a card of a
 * grid; the magazine sets its stories from the same pieces (`NewsMagazineStory`).
 *
 * One vocabulary for the three (owner, 2026-12-01): what the article is filed under, then the
 * publisher and the moment — its hour first, then its date — over the title (owner,
 * 2026-12-05: the categories above the source); the title is the article's way in, a link
 * stretched over the whole card, which changes colour under the pointer and is never
 * underlined; what the person can do with the article (keep it, open the publisher's page) are
 * icons above that link — at a card's head, beside its categories and its source (owner,
 * 2026-12-05: a line saved under the summary). An unread article is said by a dot and the
 * weight of its title, a read one by its muted title — and in words for a screen reader. The
 * picture is the publisher's or the one neutral cover, so the cards of a list always line up;
 * an article judged advertising says so with its other marks, as does a translated title or
 * lead holding a figure to check.
 */

import Link from 'next/link';
import { useTranslation } from 'react-i18next';
import { Badge } from '@/components/ui/badge';
import type { Language } from '@/i18n/settings';
import { newsArticleHref } from '@/lib/news/navigation';
import { cn } from '@/lib/utils';
import type { NewsItem } from '@/types/news';
import { ArticleCategories, ArticleMeta } from './NewsArticleMeta';
import { NewsFigureSign } from './NewsFigureSign';
import { NewsIllustration } from './NewsIllustration';
import { NewsKeepAction } from './NewsKeepAction';
import { NewsSourceLink } from './NewsSourceLink';

export interface NewsArticleProps {
  item: NewsItem;
  lng: Language;
  saveAllowed?: boolean;
  /** Load its picture at once (the first articles of a page). */
  eager?: boolean;
  onOpen?: (id: string) => void;
}

/** The words an article can show: its prepared title, or the state of its preparation. */
export function useArticleWords(item: NewsItem) {
  const { t } = useTranslation();
  const ready = item.translation === 'ready';
  return {
    ready,
    titled: ready && Boolean(item.title),
    title: ready && item.title ? item.title : t(`news.translation.${item.translation}`),
  };
}

/** What the article is filed under, as chips of their own, then who published it and when. */
function ArticleLine({
  item,
  lng,
  className,
}: Pick<NewsArticleProps, 'item' | 'lng'> & { className?: string }) {
  return (
    <div className={cn('min-w-0 space-y-1.5', className)}>
      <ArticleCategories categories={item.categories} />
      <ArticleMeta source={item.source_label} published={item.published_at} lng={lng} />
    </div>
  );
}

/** The title: the card's one way in, stretched over it; colour under the pointer, no underline. */
export function ArticleTitle({
  item,
  lng,
  onOpen,
  level = 'h2',
  className,
}: Pick<NewsArticleProps, 'item' | 'lng' | 'onOpen'> & {
  level?: 'h2' | 'h3';
  className?: string;
}) {
  const { t } = useTranslation();
  const { title, titled } = useArticleWords(item);
  const Heading = level;
  return (
    <Heading
      className={cn(
        'min-w-0 break-words leading-snug [overflow-wrap:anywhere]',
        item.is_read ? 'font-medium text-muted-foreground' : 'font-semibold',
        !titled && 'italic text-muted-foreground',
        className
      )}
    >
      <Link
        id={`news-link-${item.id}`}
        href={newsArticleHref(lng, item.ref)}
        prefetch={false}
        onClick={() => onOpen?.(item.id)}
        className="transition-colors after:absolute after:inset-0 after:rounded-surface hover:text-primary focus-visible:outline-none focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-ring"
      >
        {!item.is_read ? (
          <>
            {/* The dot follows its title's size: unchanged up to 28 px, a magazine's large
                headline wears a dot of its own scale. */}
            <span
              aria-hidden="true"
              className="mr-[max(0.375rem,0.2em)] inline-block size-[max(0.5rem,0.28em)] -translate-y-px rounded-full bg-primary align-middle"
            />
            <span className="sr-only">{t('news.article.unread')} </span>
          </>
        ) : null}
        {title}
      </Link>
    </Heading>
  );
}

/**
 * What the article's state adds: advertising, a correction since it was read, a text that
 * could not be read — and, first, a figure to check in the words the card shows. A feed's
 * excerpt is not marked: nearly every feed gives one, and the mark told a reader nothing they
 * could act on (owner, 2026-12-02).
 */
export function ArticleMarks({
  item,
  withLead,
  className,
}: {
  item: NewsItem;
  /** Whether the card shows the article's lead: a figure to check there is said only then. */
  withLead: boolean;
  className?: string;
}) {
  const { t } = useTranslation();
  const unreadable = item.content_kind === 'unavailable';
  const doubtful = item.figures_to_check?.some(part => part === 'title' || withLead) ?? false;
  if (!doubtful && !item.commercial && !item.updated_since_read && !unreadable) return null;
  return (
    <span className={cn('flex min-w-0 flex-wrap gap-1.5', className)}>
      {doubtful ? <NewsFigureSign /> : null}
      {item.commercial ? (
        <Badge variant="warning" size="sm">
          {t('news.article.commercial')}
        </Badge>
      ) : null}
      {item.updated_since_read ? (
        <Badge variant="info" size="sm">
          {t('news.article.updated')}
        </Badge>
      ) : null}
      {unreadable ? (
        <Badge variant="outline" size="sm">
          {t('news.article.unavailable')}
        </Badge>
      ) : null}
    </span>
  );
}

/** Keep and the publisher's page: icons above the card's stretched link. */
export function ArticleActions({
  item,
  saveAllowed = false,
  className,
}: Pick<NewsArticleProps, 'item' | 'saveAllowed'> & { className?: string }) {
  const { title } = useArticleWords(item);
  return (
    <span className={cn('relative z-10 flex shrink-0 items-center', className)}>
      <NewsKeepAction
        reference={item.ref}
        savedId={item.saved_id}
        allowed={saveAllowed}
        title={title}
      />
      {item.has_source ? <NewsSourceLink reference={item.ref} title={title} /> : null}
    </span>
  );
}

export function ArticlePreview({ item, className }: { item: NewsItem; className?: string }) {
  const { ready } = useArticleWords(item);
  if (!ready || !item.preview) return null;
  return (
    <p
      className={cn(
        'break-words text-sm leading-relaxed text-muted-foreground [overflow-wrap:anywhere]',
        className
      )}
    >
      {item.preview}
    </p>
  );
}

/**
 * A row of the framed list (owner, 2026-12-05).
 *
 * On a phone the row is its words alone — no picture, and its acts wait in the article's page:
 * the list is read, not handled. From `sm` the picture stands as tall as the words beside it
 * (the source, the categories, two lines of title, two of the description), never shorter
 * than a frame a picture still reads in, and the acts close the row. What the article's state
 * adds (a figure to check, an advertisement, a correction, an unreadable text) lies under those
 * words, beside no picture: a mark never makes one taller than its row's standard (owner,
 * 2026-12-05).
 */
export function NewsArticleRow({
  item,
  lng,
  saveAllowed,
  eager,
  onOpen,
  phone = false,
}: NewsArticleProps & {
  /** Drawn on a phone: the words alone. */
  phone?: boolean;
}) {
  const { title } = useArticleWords(item);
  return (
    <article
      aria-label={title}
      className="relative grid min-w-0 gap-x-4 p-3 transition-colors hover:bg-muted/40 sm:grid-cols-[11rem_minmax(0,1fr)_auto] sm:p-4 lg:grid-cols-[13rem_minmax(0,1fr)_auto]"
    >
      {phone ? null : (
        <NewsIllustration
          reference={item.ref}
          available={item.has_image}
          eager={eager}
          className="min-h-[6.5rem] self-stretch rounded-lg"
        />
      )}
      <div className="min-w-0 space-y-1">
        <ArticleLine item={item} lng={lng} />
        <ArticleTitle
          item={item}
          lng={lng}
          onOpen={onOpen}
          className="line-clamp-3 text-[0.9375rem] sm:line-clamp-2 sm:text-base"
        />
        <ArticlePreview item={item} className="hidden sm:line-clamp-2" />
      </div>
      {phone ? null : (
        <ArticleActions
          item={item}
          saveAllowed={saveAllowed}
          className="-mr-2 self-center sm:row-span-2"
        />
      )}
      <ArticleMarks item={item} withLead={!phone} className="mt-1 sm:col-start-2" />
    </article>
  );
}

/**
 * A card: the picture across its top, the words under it — its categories and its source beside
 * its acts, centred on those two lines at the card's right edge, then its title and its summary.
 */
export function NewsArticleTile({ item, lng, saveAllowed, eager, onOpen }: NewsArticleProps) {
  const { title } = useArticleWords(item);
  return (
    <article
      aria-label={title}
      className="group relative flex h-full min-w-0 flex-col overflow-hidden rounded-surface border bg-card shadow-[var(--lia-shadow-sm)] transition-shadow hover:shadow-[var(--lia-shadow-md)]"
    >
      <NewsIllustration
        reference={item.ref}
        available={item.has_image}
        eager={eager}
        className="aspect-video w-full"
      />
      <div className="flex min-w-0 flex-1 flex-col gap-2 p-3 sm:p-4">
        <div className="flex min-w-0 items-center gap-2">
          <ArticleLine item={item} lng={lng} className="flex-1" />
          <ArticleActions item={item} saveAllowed={saveAllowed} className="-mr-2" />
        </div>
        <ArticleTitle item={item} lng={lng} onOpen={onOpen} className="line-clamp-3 text-base" />
        <ArticlePreview item={item} className="line-clamp-3" />
        <ArticleMarks item={item} withLead />
      </div>
    </article>
  );
}
