'use client';

/**
 * One page of the feed, drawn in the layout the device chose.
 *
 * - `list`: rows in one framed list, parted by hairlines — the densest reading; a phone's rows
 *   are their words alone;
 * - `cards`: a grid of cards, each picture across its card;
 * - `magazine`, on a wide screen only: the page composed as a front page on one sheet
 *   (`NewsMagazine`, owner 2026-12-03).
 *
 * The three read the same page and the same articles in the same order: a layout never
 * hides nor reorders anything.
 */

import { useTranslation } from 'react-i18next';
import { InfoBox } from '@/components/ui/info-box';
import { useMediaQuery } from '@/hooks/useMediaQuery';
import type { Language } from '@/i18n/settings';
import { sameLanguage } from '@/lib/language-match';
import { NEWS_PHONE_QUERY, type NewsLayout } from '@/lib/news/presentation';
import { untranslatedCounts } from '@/lib/news/translation-counts';
import type { NewsItem, NewsPageData } from '@/types/news';
import { NewsArticleRow, NewsArticleTile, type NewsArticleProps } from './NewsArticleCard';
import { NewsMagazine } from './NewsMagazine';

/** The first pictures of a page load at once: the ones the first screen shows. */
const EAGER_PICTURES = 4;

const CARD_GRID = 'grid min-w-0 gap-4 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4';

interface NewsFeedProps {
  page: NewsPageData;
  lng: Language;
  layout: NewsLayout;
  saveAllowed?: boolean;
  onOpen?: (id: string) => void;
}

type Shared = Omit<NewsArticleProps, 'item' | 'eager'>;

function Rows({ items, shared }: { items: readonly NewsItem[]; shared: Shared }) {
  // A phone's row is its words alone (owner, 2026-12-05): no picture is even asked for.
  const phone = useMediaQuery(NEWS_PHONE_QUERY);
  return (
    <ul className="min-w-0 divide-y overflow-hidden rounded-surface border bg-card">
      {items.map((item, index) => (
        <li key={item.id} className="min-w-0">
          <NewsArticleRow item={item} eager={index < EAGER_PICTURES} phone={phone} {...shared} />
        </li>
      ))}
    </ul>
  );
}

function Cards({ items, shared }: { items: readonly NewsItem[]; shared: Shared }) {
  return (
    <ul className={CARD_GRID}>
      {items.map((item, index) => (
        <li key={item.id} className="min-w-0">
          <NewsArticleTile item={item} eager={index < EAGER_PICTURES} {...shared} />
        </li>
      ))}
    </ul>
  );
}

export function NewsFeed({ page, lng, layout, onOpen, saveAllowed = false }: NewsFeedProps) {
  const { t } = useTranslation();
  if (!page.language || !sameLanguage(page.language, lng)) {
    return <InfoBox role="status">{t('news.feed.language_pending')}</InfoBox>;
  }
  const shared: Shared = { lng, saveAllowed, onOpen };
  const { waiting, untranslatable } = untranslatedCounts(page);
  return (
    <div className="min-w-0 space-y-3" data-news-layout={layout}>
      {waiting > 0 || untranslatable > 0 ? (
        // What waits for a translation, and what only the person can retry, said apart.
        <div className="space-y-0.5 text-xs text-muted-foreground" role="status">
          {waiting > 0 ? <p>{t('news.feed.unsearchable', { count: waiting })}</p> : null}
          {untranslatable > 0 ? (
            <p>{t('news.feed.untranslatable', { count: untranslatable })}</p>
          ) : null}
        </div>
      ) : null}
      {/* A page without an article draws no frame: the selection says it is empty. */}
      {page.items.length === 0 ? null : layout === 'list' ? (
        <Rows items={page.items} shared={shared} />
      ) : layout === 'magazine' ? (
        <NewsMagazine page={page} lng={lng} saveAllowed={saveAllowed} onOpen={onOpen} />
      ) : (
        <Cards items={page.items} shared={shared} />
      )}
    </div>
  );
}
