'use client';

/**
 * News on the home page: what is unread, what LIA made of the feed, and the newest articles.
 *
 * Reworked on 2026-12-01 (owner): the card opens on the one figure that matters — how many
 * articles wait — then « the essentials », LIA's newest brief of the feed when the person
 * switched it on (its first points, each beside the picture of the article it rests on and
 * opening it; a retained record with its date, the page holds the whole of it), then the
 * newest articles as the feed draws them: the first with its
 * picture wide, the next ones as illustrated rows, each with its source and its hour.
 *
 * The card is passive: it shows what was already read, prepared and written. It starts no
 * collection, no preparation and no model call; what could not be read is said under the
 * articles, in a sentence each. Every article opens its own record, and nothing is marked
 * read by being listed here.
 */

import { useId } from 'react';
import { useTranslation } from 'react-i18next';
import { ArticleMeta } from '@/components/news/NewsArticleMeta';
import { NewsBriefPoint } from '@/components/news/NewsBriefPoint';
import { NewsFigureSign } from '@/components/news/NewsFigureSign';
import { NewsIllustration } from '@/components/news/NewsIllustration';
import { useAuth } from '@/hooks/useAuth';
import { homeLanguage } from '@/lib/briefing-tools';
import { accountTimezone } from '@/lib/account-timezone';
import { formatDate, formatNumber } from '@/lib/format';
import { Bookmark, Newspaper, SlidersHorizontal, Sparkles } from '@/lib/icons';
import { sameLanguage } from '@/lib/language-match';
import { newsArticleHref, newsSettingsHref } from '@/lib/news/navigation';
import { untranslatedCounts } from '@/lib/news/translation-counts';
import { cn } from '@/lib/utils';
import type { Language } from '@/i18n/settings';
import type { CardSection, NewsBrief, NewsData } from '@/types/briefing';
import type { NewsItem } from '@/types/news';
import { BriefingCard } from '../BriefingCard';
import { DashboardLink } from '../DashboardNavigation';
import { CardItemRow } from './CardItemRow';

interface NewsCardProps {
  section?: CardSection<NewsData>;
  isRefreshing: boolean;
  onRefresh: () => void;
  staggerIndex?: number;
}
const KEY = 'dashboard.briefing.cards.news';
const NAV_LINK =
  'inline-flex min-h-9 items-center gap-1.5 rounded-lg px-2 py-1 text-xs font-medium text-primary hover:bg-muted/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring';
/** How many points of the brief the card shows; the page holds the others. */
const BRIEF_POINTS = 2;

export function NewsCard({ section, ...props }: NewsCardProps) {
  if (!section) return null;
  return (
    <BriefingCard<NewsData>
      kind="news"
      {...props}
      section={section}
      titleKey={`${KEY}.title`}
      icon={<Newspaper className="h-5 w-5" />}
      tone="indigo"
      contentSizedOnMobile
      emptyStateKey={`${KEY}.empty`}
      renderContent={data => <NewsContent data={data} />}
    />
  );
}

function NewsContent({ data }: { data: NewsData }) {
  const { t, i18n } = useTranslation();
  const lng = homeLanguage(i18n.language);
  const { page } = data;
  const localized = !!page.language && sameLanguage(page.language, lng);
  const articles = page.items.filter(item => item.translation === 'ready' && item.title);
  return (
    <div className="min-w-0 space-y-3">
      {localized ? (
        <>
          <Unread data={data} lng={lng} />
          {data.brief && sameLanguage(data.brief.language, lng) ? (
            <Brief brief={data.brief} lng={lng} />
          ) : null}
          {articles.length > 0 ? (
            <ul className="@container">
              {articles.map((item, index) => (
                <NewsPreview key={item.id} item={item} lng={lng} featured={index === 0} />
              ))}
            </ul>
          ) : null}
          <NewsStatus data={data} />
        </>
      ) : (
        <p className="text-sm text-muted-foreground">{t('news.feed.language_pending')}</p>
      )}
      <nav aria-label={t(`${KEY}.explore`)} className="flex flex-wrap gap-1 border-t pt-2">
        <DashboardLink className={NAV_LINK} href={`/${lng}/dashboard/news`}>
          <Newspaper className="size-3.5 shrink-0" aria-hidden="true" />
          {t(`${KEY}.open`)}
        </DashboardLink>
        <DashboardLink className={NAV_LINK} href={`/${lng}/dashboard/news?view=saved`}>
          <Bookmark className="size-3.5 shrink-0" aria-hidden="true" />
          {t(`${KEY}.saved`)}
        </DashboardLink>
        <DashboardLink className={NAV_LINK} href={newsSettingsHref(lng)}>
          <SlidersHorizontal className="size-3.5 shrink-0" aria-hidden="true" />
          {t(`${KEY}.sources`)}
        </DashboardLink>
      </nav>
    </div>
  );
}

/** The figure the card opens on: how many articles wait, a link to exactly those. */
function Unread({ data, lng }: { data: NewsData; lng: Language }) {
  const { t } = useTranslation();
  const { page, sources } = data;
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
      <DashboardLink
        href={`/${lng}/dashboard/news?read=unread`}
        className="-mx-1.5 inline-flex min-h-9 items-baseline gap-1.5 rounded-lg px-1.5 transition-colors hover:text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <span className="text-2xl font-semibold tabular-nums leading-none">
          {formatNumber(page.unread, lng)}
        </span>
        <span className="text-sm text-muted-foreground">
          {t(`${KEY}.unread`, { count: page.unread })}
        </span>
      </DashboardLink>
      {sources.last_success_at ? (
        <p className="text-xs text-muted-foreground">
          {t(`${KEY}.last_collection`)} <Instant instant={sources.last_success_at} />
        </p>
      ) : null}
    </div>
  );
}

/** LIA's newest brief: its first points, its date; the page holds the whole of it. */
function Brief({ brief, lng }: { brief: NewsBrief; lng: Language }) {
  const { t } = useTranslation();
  const heading = useId();
  const { points } = brief;
  if (points.length === 0) return null;
  const more = points.length - BRIEF_POINTS;
  return (
    <section aria-labelledby={heading} className="space-y-2 rounded-lg border bg-background p-3">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
        <h4 id={heading} className="flex items-center gap-1.5 text-xs font-semibold">
          <Sparkles className="size-3.5 shrink-0 text-primary" aria-hidden="true" />
          {t('news.ai.essentials')}
        </h4>
        <p className="text-px-10 text-muted-foreground">
          <Instant instant={brief.created_at} />
        </p>
      </div>
      <ul className="space-y-0.5">
        {points.slice(0, BRIEF_POINTS).map((point, index) => (
          // The same line as on the News page: the picture of the article the point rests
          // on, and its words, which open that article.
          <NewsBriefPoint
            key={index}
            text={point.text}
            reference={point.ref}
            hasImage={point.has_image}
            lng={lng}
            link={DashboardLink}
            preview
          />
        ))}
      </ul>
      <DashboardLink className={cn(NAV_LINK, '-mx-2')} href={`/${lng}/dashboard/news`}>
        {more > 0 ? t(`${KEY}.brief_more`, { count: more }) : t(`${KEY}.brief_open`)}
      </DashboardLink>
    </section>
  );
}

function NewsStatus({ data }: { data: NewsData }) {
  const { t } = useTranslation();
  const { page, sources } = data;
  const { waiting, untranslatable } = untranslatedCounts(page);
  const notes = [
    data.collection !== 'active' ? t(`${KEY}.${data.collection}`) : null,
    sources.unavailable > 0 ? t(`${KEY}.unavailable`, { count: sources.unavailable }) : null,
    sources.unread > 0 ? t(`${KEY}.waiting`, { count: sources.unread }) : null,
    waiting > 0 ? t(`${KEY}.unprepared`, { count: waiting }) : null,
    untranslatable > 0 ? t(`${KEY}.untranslatable`, { count: untranslatable }) : null,
    page.total === 0 ? t(`${KEY}.empty`) : null,
  ].filter((note): note is string => note !== null);
  if (notes.length === 0) return null;
  return (
    // The list keeps its own semantics: the live region is the frame around it.
    <div role="status">
      <ul className="space-y-0.5 text-xs text-muted-foreground">
        {notes.map(note => (
          <li key={note}>{note}</li>
        ))}
      </ul>
    </div>
  );
}

/**
 * An article as the feed draws it: its picture, its source and hour, its title — and, under a
 * title holding a figure to check, the sign that says so. Its lead is not shown here.
 */
function NewsPreview({
  item,
  lng,
  featured,
}: {
  item: NewsItem;
  lng: Language;
  featured: boolean;
}) {
  const title = item.title ?? '';
  const meta = useId();
  const sign = useId();
  const doubtful = item.figures_to_check?.includes('title') ?? false;
  return (
    <CardItemRow
      href={newsArticleHref(lng, item.ref)}
      ariaLabel={title}
      // Who published it and when is read after the title, which names the link; then what is
      // reserved about that title.
      descriptionId={doubtful ? `${meta} ${sign}` : meta}
      tooltip={title}
      // By the card's own width, in the reader's text size: where a picture would leave the
      // words no room (a phone at the largest text), the first article keeps its picture
      // above its words and the others give theirs up.
      contentClassName={cn(
        'grid grid-cols-1 items-start gap-3',
        featured
          ? '@[13rem]:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]'
          : '@[13rem]:grid-cols-[5.5rem_minmax(0,1fr)]'
      )}
    >
      <NewsIllustration
        reference={item.ref}
        available={item.has_image}
        className={cn('aspect-video w-full rounded-lg', !featured && 'hidden @[13rem]:block')}
      />
      {/* The row is a link inside a list item: its words may be blocks. */}
      <div className="min-w-0 space-y-1">
        <div id={meta}>
          <ArticleMeta source={item.source_label} published={item.published_at} lng={lng} />
        </div>
        <p
          className={cn(
            'break-words font-semibold leading-snug [overflow-wrap:anywhere]',
            featured ? 'line-clamp-4 text-base' : 'line-clamp-3 text-sm'
          )}
        >
          {title}
        </p>
        {doubtful ? (
          <div id={sign} className="flex">
            <NewsFigureSign />
          </div>
        ) : null}
      </div>
    </CardItemRow>
  );
}

function Instant({ instant }: { instant: string }) {
  const { i18n } = useTranslation();
  const { user } = useAuth();
  return (
    <time dateTime={instant}>
      {formatDate(instant, homeLanguage(i18n.language), {
        dateStyle: 'medium',
        timeStyle: 'short',
        timeZone: accountTimezone(user),
      })}
    </time>
  );
}
