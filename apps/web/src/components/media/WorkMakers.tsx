'use client';

/**
 * « Films of the director » in a work's sheet (owner request 2026-12-17, ADR-401 amendment):
 * beside « Why watch it », the works of the people who made it — a film's directors, a series'
 * creators —, the latest first. A fold (`Disclosure`), closed on arrival: its first opening reads
 * them (no model, nothing billed), and it folds again and reopens on what was read, the press
 * that showed the others kept (owner request: « the directors' films must fold »).
 *
 * Each maker's works stand on the shelf the section's lists use (`POSTER_GRID`, `PosterCard`):
 * two posters across a phone (one in the narrowest sheet, as the grid gives way), more as the
 * sheet widens, never a row to scroll sideways. A poster opens its work's own sheet
 * (`useMediaOpener`); the work shown here is marked and opens nothing.
 * The latest twelve first, the others on a press. A maker TMDB could not read is said, never
 * « no work »; a cut is said with its total.
 */
import { useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Disclosure } from '@/components/ui/disclosure';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import type { UseApiQueryResult } from '@/hooks/useApiQuery';
import { focusInto, focusIsLost } from '@/hooks/useFocusKeeper';
import { useWorkMakers } from '@/hooks/useWorkMakers';
import { languageOf, type Language } from '@/i18n/settings';
import { formatList, formatNumber } from '@/lib/format';
import { Clapperboard, LoaderCircle, RefreshCw, UserRound } from '@/lib/icons';
import {
  releaseYear,
  type Maker,
  type MakerRole,
  type MakerWork,
  type WorkMakers as Answer,
} from '@/lib/media/makers';
import type { WorkRef } from '@/types/media-stream';

import { PosterCard } from './CinemaFilmCard';
import { useMediaOpener, type MediaOpener } from './media-opener';
import { MediaImage } from './MediaImage';
import { POSTER_GRID } from './poster-layout';

/** The works drawn first: whole rows at two, three, four or six posters across. */
export const FIRST_WORKS_SHOWN = 12;

interface WorkMakersProps {
  work: WorkRef;
  /** The served country the sheet reads, or null for the person's own. */
  country: string | null;
  /** What the work's makers are to it: the words of the fold's title. */
  role: MakerRole;
  /** How many makers the sheet names: one, or several. */
  count: number;
}

export function WorkMakers(props: WorkMakersProps) {
  // Another work drawn in the same sheet starts folded and unread: its own opening reads it.
  const identity = `${props.work.kind}:${props.work.tmdb_id}:${props.country ?? ''}`;
  return <MakersFold key={identity} {...props} />;
}

function MakersFold({ work, country, role, count }: WorkMakersProps) {
  const { t } = useTranslation();
  const [asked, setAsked] = useState(false);
  const read = useWorkMakers(work, country, asked);
  const loading = asked && read.loading;
  return (
    <Disclosure
      icon={loading ? LoaderCircle : Clapperboard}
      iconClassName={loading ? 'animate-spin motion-reduce:animate-none' : undefined}
      title={t(role === 'creator' ? 'media.makers.ask_creator' : 'media.makers.ask_director', {
        count,
      })}
      // A label is never cut, whatever the language or the text size: it wraps.
      titleClassName="whitespace-normal"
      // Once read, what was read stays drawn while folded: reopening reads nothing again.
      keepMounted={asked}
      onOpenChange={open => {
        if (open) setAsked(true);
      }}
    >
      <MakersBody read={read} />
    </Disclosure>
  );
}

/** What the fold holds: the works read, the failure said, or their place while they come. */
function MakersBody({ read }: { read: UseApiQueryResult<Answer> }) {
  const { t } = useTranslation();
  if (read.data && !read.loading) return <MakersShelf answer={read.data} />;
  if (read.error) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <span>{t('media.makers.failed')}</span>
        <RetryButton
          size="sm"
          busy={read.loading || read.refreshing}
          onRetry={() => void read.refetch()}
        >
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          {t('media.cinema.states.retry')}
        </RetryButton>
      </div>
    );
  }
  return (
    <div aria-busy="true" className="space-y-3">
      <div className="flex items-center gap-3">
        <Skeleton className="h-10 w-10 rounded-full" />
        <Skeleton className="h-4 w-32" />
      </div>
      <div className={POSTER_GRID}>
        <Skeleton className="aspect-[2/3] w-full rounded-surface" />
        <Skeleton className="aspect-[2/3] w-full rounded-surface" />
      </div>
    </div>
  );
}

function MakersShelf({ answer }: { answer: Answer }) {
  const { t, i18n } = useTranslation();
  const language = languageOf(i18n.language);
  const opener = useMediaOpener();
  if (answer.makers.length === 0) {
    return <p className="text-sm text-muted-foreground">{t('media.makers.none')}</p>;
  }
  return (
    <div className="space-y-4">
      {answer.makers.map(maker => (
        <MakerShelf key={maker.tmdb_id} maker={maker} language={language} opener={opener} />
      ))}
    </div>
  );
}

interface MakerShelfProps {
  maker: Maker;
  language: Language;
  opener: MediaOpener | null;
}

function MakerShelf({ maker, language, opener }: MakerShelfProps) {
  const { t } = useTranslation();
  const name = useId();
  const [whole, setWhole] = useState(false);
  const shelf = useRef<HTMLElement>(null);
  const grid = useRef<HTMLDivElement>(null);
  const shown = whole ? maker.works : maker.works.slice(0, FIRST_WORKS_SHOWN);
  const hidden = maker.works.length - shown.length;
  // The press that showed the others leaves with its button: the keyboard goes to the first
  // work it brought that opens (the work shown here opens nothing), else to the maker's shelf.
  useEffect(() => {
    const last = grid.current?.querySelectorAll('article')[FIRST_WORKS_SHOWN - 1];
    if (!whole || !last || !grid.current || !focusIsLost()) return;
    if (!focusInto(grid.current, { fields: false, after: last })) shelf.current?.focus();
  }, [whole]);
  return (
    <section
      ref={shelf}
      tabIndex={-1}
      aria-labelledby={name}
      className="space-y-3 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <div className="flex min-w-0 items-center gap-3">
        <MediaImage
          src={maker.photo_url}
          icon={UserRound}
          className="h-10 w-10 shrink-0 rounded-full"
        />
        <div className="min-w-0">
          <h3 id={name} className="break-words text-sm font-semibold">
            {maker.name}
          </h3>
          {maker.status === 'used' && maker.total !== null ? (
            <p className="text-xs text-muted-foreground tabular-nums">
              {t('media.makers.count', {
                count: maker.total,
                total: formatNumber(maker.total, language),
              })}
            </p>
          ) : null}
        </div>
      </div>
      {maker.status === 'unavailable' ? (
        <p className="text-sm text-muted-foreground">{t('media.makers.unavailable')}</p>
      ) : null}
      {maker.status === 'empty' ? (
        <p className="text-sm text-muted-foreground">{t('media.makers.empty')}</p>
      ) : null}
      {shown.length > 0 ? (
        <div ref={grid} className={POSTER_GRID}>
          {shown.map(work => (
            <MakerPoster
              key={`${work.kind}:${work.tmdb_id}`}
              work={work}
              language={language}
              opener={opener}
            />
          ))}
        </div>
      ) : null}
      {hidden > 0 ? (
        <Button variant="outline" onClick={() => setWhole(true)}>
          {t('media.makers.more', { count: hidden, total: formatNumber(hidden, language) })}
        </Button>
      ) : null}
      {maker.truncated && maker.total !== null ? (
        <p className="text-xs text-muted-foreground">
          {t('media.makers.cut', {
            shown: formatNumber(maker.works.length, language),
            total: formatNumber(maker.total, language),
          })}
        </p>
      ) : null}
    </section>
  );
}

interface MakerPosterProps {
  work: MakerWork;
  language: Language;
  opener: MediaOpener | null;
}

/** One work: its poster opening its sheet, its title, its year and genres, what it is. */
function MakerPoster({ work, language, opener }: MakerPosterProps) {
  const { t } = useTranslation();
  const year = releaseYear(work.release_date);
  const line = [
    year === null ? null : String(year),
    work.genres.length ? formatList(work.genres, language) : null,
  ]
    .filter(part => part !== null)
    .join(' · ');
  const open =
    work.current || !opener
      ? undefined
      : () =>
          opener.openWork({
            ref: { kind: work.kind, tmdb_id: work.tmdb_id },
            title: work.title,
            posterUrl: work.poster_url,
          });
  return (
    <PosterCard
      tmdbId={work.tmdb_id}
      identity={`${work.kind}:${work.tmdb_id}`}
      title={work.title}
      posterUrl={work.poster_url}
      eager={false}
      writer={null}
      heading="h4"
      onOpen={open}
    >
      {line ? <p className="text-xs text-muted-foreground">{line}</p> : null}
      {work.kind === 'tv' || work.current ? (
        <div className="flex flex-wrap gap-1">
          {work.kind === 'tv' ? <Badge variant="outline">{t('media.makers.series')}</Badge> : null}
          {work.current ? (
            <Badge>
              {t(work.kind === 'tv' ? 'media.makers.this_series' : 'media.makers.this_film')}
            </Badge>
          ) : null}
        </div>
      ) : null}
    </PosterCard>
  );
}
