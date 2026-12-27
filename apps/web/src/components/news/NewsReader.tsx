'use client';

/**
 * An article, read in the reader's language.
 *
 * A bar opens the page: the way back at its start, the article's acts at its end as icons
 * (read or not, keep, the publisher's page, and for a kept copy its removal). Then who
 * published it and when — the hour first —, the headline, its lead and its picture. LIA's
 * help stands beside the text where the frame is wide enough for two columns (its own width,
 * by container query, never the window's), and between the lead and the text otherwise.
 *
 * The sheet runs the page as the other screens do (owner, 2026-12-02): the text keeps the
 * reading width, and what the window has beyond it goes to LIA's column. With no such column
 * the sheet is the reading width, centred: nothing would fill the rest.
 *
 * The text is drawn only in the reader's language: what is not prepared yet says so, with
 * the state and the cost of its preparation; a publisher's words are never shown in place of
 * a missing translation, nor a model's as a publisher's. Where a check could not vouch for a
 * block (a figure in doubt, words left in another language), the translation stays shown and
 * what was found is said right after it, the publisher's words named as such
 * (`NewsBlockNotes`, ADR-402 amendment (t)).
 */

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect, useRef, type RefObject } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import { useFeedArrivalReturn } from '@/components/feed/FeedVisit';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { InfoBox } from '@/components/ui/info-box';
import { LoadingAnnouncement } from '@/components/ui/loading-announcement';
import { ReadFailure } from '@/components/ui/read-failure';
import { Skeleton } from '@/components/ui/skeleton';
import { useConfirm } from '@/components/ui/use-confirm';
import { useAppConfig } from '@/hooks/useAppConfig';
import { useNewsLimits } from '@/hooks/useNews';
import { useNewsArticle } from '@/hooks/useNewsArticle';
import { useNewsMutation } from '@/hooks/useNewsMutation';
import type { Language } from '@/i18n/settings';
import { ArrowLeft, Trash2 } from '@/lib/icons';
import {
  newsAvailable,
  newsRecordsAvailable,
  newsAiAvailable,
  newsAiRecordsAvailable,
} from '@/lib/news/availability';
import { newsErrorKey } from '@/lib/news/errors';
import { sameLanguage } from '@/lib/language-match';
import { cn } from '@/lib/utils';
import {
  NEWS_PREVIEW_BLOCK,
  NEWS_TITLE_BLOCK,
  type NewsArticleView,
  type NewsContentRef,
  type NewsLocaleView,
} from '@/types/news';
import { ArticleCategories, ArticleMeta } from './NewsArticleMeta';
import { NewsArticleAssist } from './NewsArticleAssist';
import { leftIn, marksOf, NewsBlockNotes } from './NewsBlockNotes';
import { NewsBlocks } from './NewsBlocks';
import { NewsIllustration } from './NewsIllustration';
import { NewsKeepAction } from './NewsKeepAction';
import { NewsPreparation } from './NewsPreparation';
import { NewsReadFailure, NewsReadToggle, useNewsReading } from './NewsReadingState';
import { NewsSourceLink } from './NewsSourceLink';
import { useNewsReturnHref } from './NewsVisit';

function localized(view: NewsLocaleView | null, lng: Language): NewsLocaleView | null {
  return view?.language && sameLanguage(view.language, lng) ? view : null;
}

/**
 * The way back to the list the reader came from; an article a card of the feed opened goes back
 * to the feed, at the card (ADR-422 amendment 2026-12-17).
 */
function BackLink({ lng }: { lng: Language }) {
  const { t } = useTranslation();
  const feed = useFeedArrivalReturn();
  const back = useNewsReturnHref() ?? `/${lng}/dashboard/news`;
  return (
    <Button
      variant="ghost"
      asChild
      className="-ml-3 h-auto min-h-10 max-w-full whitespace-normal text-left"
    >
      <Link href={feed?.href ?? back} scroll={false}>
        <ArrowLeft aria-hidden="true" />
        {feed?.label ?? t('news.reader.back')}
      </Link>
    </Button>
  );
}

export function NewsReader({ reference, lng }: { reference: NewsContentRef; lng: Language }) {
  const { t } = useTranslation();
  const { config } = useAppConfig();
  const read = useNewsArticle(reference, lng, newsRecordsAvailable(config));
  const readerRef = useRef<HTMLDivElement>(null);
  return (
    <div
      ref={readerRef}
      tabIndex={-1}
      className="@container min-w-0 space-y-4 pb-10"
      aria-busy={read.refreshing}
    >
      {/* Until the article is read its bar holds the way back alone. */}
      {read.data && !read.error ? null : <BackLink lng={lng} />}
      <ReadFailure
        reads={[read]}
        message={t(newsErrorKey(read.error))}
        retryLabel={t('common.retry')}
        onRecovered={() => readerRef.current?.focus()}
      />
      {read.loading ? (
        <>
          <LoadingAnnouncement />
          <div className="max-w-reading space-y-4" aria-hidden="true">
            <Skeleton className="h-5 w-1/3" />
            <Skeleton className="h-10 w-11/12" />
            <Skeleton className="aspect-video w-full" />
            <Skeleton className="h-64 w-full" />
          </div>
        </>
      ) : null}
      {config && !newsRecordsAvailable(config) ? (
        <InfoBox>{t('news.settings.unavailable')}</InfoBox>
      ) : null}
      {read.data ? (
        <div hidden={Boolean(read.error)}>
          <ReaderContent
            key={`${read.ownerId}:${JSON.stringify(reference)}:${lng}`}
            article={read.data}
            lng={lng}
            allowed={newsAvailable(config) && !read.error}
            onReload={read.refetch}
          />
        </div>
      ) : null}
    </div>
  );
}

/** A kept copy's removal: confirmed, then back to what the person keeps. */
function RemoveSaved({ savedId, title, lng }: { savedId: string; title: string; lng: Language }) {
  const { t } = useTranslation();
  const router = useRouter();
  const { confirm, confirmDialog } = useConfirm();
  const remove = useNewsMutation<never, void>('DELETE');
  const discard = async () => {
    if (
      !(await confirm({
        title: t('news.reader.remove_title'),
        description: t('news.reader.remove_help'),
        confirmLabel: t('common.delete'),
      }))
    )
      return;
    const result = await remove.run(`/news/saved/${savedId}`);
    if (result) router.push(`/${lng}/dashboard/news?view=saved`);
  };
  const label = t('news.reader.remove_named', { title });
  const failure = remove.error;
  useEffect(() => {
    // An icon has no room for a sentence: a refusal is said once, as a notice.
    if (failure) toast.error(t(newsErrorKey(failure)));
  }, [failure, t]);
  return (
    <>
      <Button
        type="button"
        variant="ghost"
        size="icon"
        aria-label={label}
        title={label}
        isLoading={remove.loading}
        onClick={() => void discard()}
        className="text-destructive"
      >
        <Trash2 aria-hidden="true" />
      </Button>
      {confirmDialog}
    </>
  );
}

function ReaderContent({
  article,
  lng,
  allowed,
  onReload,
}: {
  article: NewsArticleView;
  lng: Language;
  allowed: boolean;
  onReload: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const { config } = useAppConfig();
  const aiPublished = newsAiRecordsAvailable(config);
  const limits = useNewsLimits(aiPublished);
  const metadata = localized(article.metadata, lng);
  const body = localized(article.body, lng);
  const view = metadata ?? body;
  const title = view?.title ?? t('news.translation.pending');
  const bodyRef = useRef<HTMLDivElement>(null);
  const reading = useNewsReading({
    article: article.ref.article_id ?? null,
    revision: article.ref.revision_id ?? null,
    version: article.state_version,
    read: article.is_read,
    bodyRef,
    presented: Boolean(body),
  });
  return (
    // The article stands on ONE surface, as every reading of the application does: never
    // words laid over the page's decorated ground. LIA's help is a block of that sheet,
    // between the head and the text on a narrow page, beside them on a wide one. There the
    // head keeps its own height and the text's row takes what a longer panel adds: two rows
    // sharing it would open a hole between the picture and the first paragraph.
    <article
      className={cn(
        'space-y-4 rounded-surface border bg-card p-3 shadow-[var(--lia-shadow-sm)] sm:p-6',
        aiPublished
          ? '@4xl:grid @4xl:grid-cols-[minmax(0,var(--container-reading))_minmax(20rem,1fr)] @4xl:grid-rows-[auto_1fr] @4xl:items-start @4xl:gap-x-8 @4xl:gap-y-4 @4xl:space-y-0'
          : 'mx-auto max-w-reading'
      )}
    >
      <div className="min-w-0 space-y-4 @4xl:col-start-1">
        {/* Where the page cannot hold them on one line (a phone at the largest text), the
            acts take the next one, then wrap: none is pushed off screen. */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <BackLink lng={lng} />
          <ReaderActs
            article={article}
            title={title}
            lng={lng}
            allowed={allowed}
            reading={reading}
            onReload={onReload}
          />
        </div>
        <NewsReadFailure reading={reading} onReload={onReload} />
        <ReaderHeading article={article} lng={lng} view={view} title={title} />
        {article.has_image ? (
          <NewsIllustration
            reference={article.ref}
            available
            eager
            // At the reading width a 16:9 picture would fill the first screen: past this
            // height it keeps its width and its upper part, and the text stays in sight.
            className="aspect-video max-h-[26rem] w-full rounded-surface border"
          />
        ) : null}
      </div>
      {aiPublished ? (
        // Beside the text the help stays in sight whatever the reading's scroll, and scrolls on
        // its own: its end never waits for the article's (owner, 2026-12-05).
        <aside className="min-w-0 @4xl:sticky @4xl:top-[calc(5rem+var(--dashboard-bars-h,0px))] @4xl:col-start-2 @4xl:row-span-2 @4xl:row-start-1 @4xl:max-h-[calc(100dvh-6rem-var(--dashboard-bars-h,0px))] @4xl:overflow-y-auto @4xl:overscroll-contain">
          <NewsArticleAssist
            reference={article.ref}
            lng={lng}
            ready={Boolean(body)}
            allowed={allowed && newsAiAvailable(config)}
            questionLimit={limits.data?.question_characters}
          />
        </aside>
      ) : null}
      <ReaderText
        article={article}
        headed={metadata !== null}
        body={body}
        bodyRef={bodyRef}
        lng={lng}
        allowed={allowed}
        onReload={onReload}
      />
    </article>
  );
}

/** The article's acts, as icons: read or not, keep, the publisher's page, a kept copy's removal. */
function ReaderActs({
  article,
  title,
  lng,
  allowed,
  reading,
  onReload,
}: {
  article: NewsArticleView;
  title: string;
  lng: Language;
  allowed: boolean;
  reading: ReturnType<typeof useNewsReading>;
  onReload: () => Promise<void>;
}) {
  return (
    <div className="-mr-2 ml-auto flex min-w-0 flex-wrap items-center justify-end">
      {reading.available ? <NewsReadToggle reading={reading} /> : null}
      {article.ref.article_id ? (
        <NewsKeepAction
          reference={article.ref}
          savedId={article.saved_id}
          allowed={allowed}
          title={title}
          onKept={onReload}
        />
      ) : null}
      {article.source_url ? <NewsSourceLink reference={article.ref} title={title} /> : null}
      {article.ref.saved_id ? (
        <RemoveSaved savedId={article.ref.saved_id} title={title} lng={lng} />
      ) : null}
    </div>
  );
}

/** The text in the reader's language; what is not prepared yet says so, with its state. */
function ReaderText({
  article,
  headed,
  body,
  bodyRef,
  lng,
  allowed,
  onReload,
}: {
  article: NewsArticleView;
  /** Whether the title and the lead are already shown in the reader's language. */
  headed: boolean;
  body: NewsLocaleView | null;
  bodyRef: RefObject<HTMLDivElement | null>;
  lng: Language;
  allowed: boolean;
  onReload: () => Promise<void>;
}) {
  return (
    <div className="min-w-0 space-y-4 @4xl:col-start-1">
      {headed ? null : (
        <NewsPreparation
          reference={article.ref}
          preparation={article.preparations.metadata}
          part="metadata"
          lng={lng}
          allowed={allowed}
          onReady={onReload}
        />
      )}
      {body ? (
        <div ref={bodyRef}>
          <NewsBlocks view={body} lng={lng} sourceLanguage={article.source_language} />
        </div>
      ) : (
        <NewsPreparation
          reference={article.ref}
          preparation={article.preparations.body}
          part="body"
          lng={lng}
          allowed={allowed}
          onReady={onReload}
        />
      )}
    </div>
  );
}

/** How the words shown were obtained: the publisher's own, or a rendering of them. */
function shownTreatment(view: NewsLocaleView | null) {
  return view?.treatment ?? (view ? 'translated' : null);
}

/**
 * What an article says of itself under its title: advertising, kept, updated, a text that
 * could not be read, a translation. A feed's excerpt is not marked (owner, 2026-12-02): the
 * link to the publisher stands under the text either way.
 */
function ReaderMarks({ article, view }: { article: NewsArticleView; view: NewsLocaleView | null }) {
  const { t } = useTranslation();
  const kind = view?.content_kind ?? article.content_kind;
  const treatment = shownTreatment(view);
  const marks = [
    article.commercial ? (
      <Badge key="commercial" variant="warning">
        {t('news.article.commercial')}
      </Badge>
    ) : null,
    article.ref.saved_id ? <Badge key="saved">{t('news.article.saved')}</Badge> : null,
    article.updated_since_read ? (
      <Badge key="updated" variant="info">
        {t('news.article.updated')}
      </Badge>
    ) : null,
    kind === 'unavailable' ? (
      <Badge key="kind" variant="outline">
        {t('news.article.unavailable')}
      </Badge>
    ) : null,
    treatment !== null && treatment !== 'original' ? (
      <Badge key="treatment" variant="outline">
        {t(`news.article.language_${treatment}`)}
      </Badge>
    ) : null,
  ].filter(mark => mark !== null);
  if (marks.length === 0) return null;
  return <div className="flex flex-wrap gap-1.5">{marks}</div>;
}

/** Attribution remains separate from translated prose and never invents a publication date. */
function ReaderHeading({
  article,
  lng,
  view,
  title,
}: {
  article: NewsArticleView;
  lng: Language;
  view: NewsLocaleView | null;
  title: string;
}) {
  const { t } = useTranslation();
  // The marks of the view whose words are shown here: a doubt on other words is not its own.
  const titleMarks = marksOf(view?.marks, NEWS_TITLE_BLOCK);
  const previewMarks = marksOf(view?.marks, NEWS_PREVIEW_BLOCK);
  return (
    <header className="space-y-3">
      {/* What it is filed under, then who published it and when (owner, 2026-12-05). */}
      <ArticleCategories categories={article.categories} />
      <ArticleMeta
        source={article.source_label}
        published={article.published_at}
        lng={lng}
        className="text-sm"
      />
      <h1
        lang={leftIn(titleMarks)}
        className="break-words text-2xl font-semibold leading-tight tracking-tight [overflow-wrap:anywhere] sm:text-3xl"
      >
        {title}
      </h1>
      <NewsBlockNotes marks={titleMarks} lng={lng} sourceLanguage={article.source_language} />
      {article.authors.length > 0 ? (
        <p className="break-words text-sm text-muted-foreground [overflow-wrap:anywhere]">
          {t('news.reader.by', { authors: article.authors.join(', ') })}
        </p>
      ) : null}
      <ReaderMarks article={article} view={view} />
      {view?.preview ? (
        <p
          lang={leftIn(previewMarks)}
          className="break-words text-lg leading-relaxed text-muted-foreground [overflow-wrap:anywhere]"
        >
          {view.preview}
          {view.preview_truncated ? (
            <span className="sr-only"> {t('news.reader.preview_cut')}</span>
          ) : null}
        </p>
      ) : null}
      <NewsBlockNotes marks={previewMarks} lng={lng} sourceLanguage={article.source_language} />
    </header>
  );
}
