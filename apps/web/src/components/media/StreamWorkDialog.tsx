'use client';

import { useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { Dialog, DialogContent } from '@/components/ui/dialog';
import { InfoBox } from '@/components/ui/info-box';
import { RetryButton } from '@/components/ui/retry-button';
import { Skeleton } from '@/components/ui/skeleton';
import { useStreamWorkDetail } from '@/hooks/useMediaStream';
import { languageOf } from '@/i18n/settings';
import { mediumDate, namedLanguage } from '@/lib/media/format';
import { workKey, type StreamDetail, type WorkRef, type WorkSnapshot } from '@/types/media-stream';
import { FilmRating } from './CinemaFilmCard';
import { ExternalLinkText } from './ExternalLinkText';
import { MediaWorkHeading } from './MediaWorkHeading';
import { MediaTrailerButton } from './MediaTrailerButton';
import { durationText } from './media-chrome';
import { MEDIA_SHEET, MEDIA_SHEET_BODY } from './media-sheet';
import { WorkWatchToggle } from './StreamWorkCard';
import { StreamOffers } from './StreamOffers';
import { WhyWatch } from './ai/WhyWatch';
import { TranslatableText } from './ai/TranslatableText';
import { WorkMakers } from './WorkMakers';

export type WorkPreview = { ref: WorkRef } & Partial<WorkSnapshot>;

function Synopsis({
  work,
  country,
  ai,
}: {
  work: StreamDetail['work'];
  country: string;
  ai: boolean;
}) {
  const { t, i18n } = useTranslation();
  const lang = languageOf(i18n.language);
  const other =
    work.overview_language && work.overview_language !== lang
      ? namedLanguage(work.overview_language, lang)
      : null;
  return (
    <TranslatableText
      text={work.overview || t('media.cinema.film.no_overview')}
      language={work.overview_language}
      work={{ work: work.ref, country }}
      ai={ai && Boolean(work.overview)}
      originalNote={other ? t('media.cinema.film.overview_language', { language: other }) : null}
    />
  );
}

/**
 * The works of who made it (no model, nothing billed: offered with or without the section's AI):
 * a series' creators, a film's directors — the rule « Why watch it » reads.
 */
function StreamMakers({ detail, country }: { detail: StreamDetail; country: string }) {
  const series = detail.work.ref.kind === 'tv';
  const makers = series ? detail.creators : detail.directors;
  if (makers.length === 0) return null;
  return (
    <WorkMakers
      work={detail.work.ref}
      country={country}
      role={series ? 'creator' : 'director'}
      count={makers.length}
    />
  );
}

function Facts({
  detail,
  country,
  ai,
  fresh,
}: {
  detail: StreamDetail;
  country: string;
  ai: boolean;
  fresh: boolean;
}) {
  const { t, i18n } = useTranslation();
  const work = detail.work;
  const duration =
    work.ref.kind === 'movie' ? detail.runtime_minutes : detail.episode_runtime_minutes;
  return (
    <>
      <p className="text-sm text-muted-foreground">
        {[
          t(`media.stream.kinds.${work.ref.kind}`),
          // The work's own release: the source carries no date of arrival on a platform.
          work.release_date
            ? t('media.cinema.film.release', {
                date: mediumDate(work.release_date, languageOf(i18n.language)),
              })
            : null,
          duration
            ? t(
                work.ref.kind === 'movie'
                  ? 'media.stream.duration'
                  : 'media.stream.episode_duration',
                { duration: durationText(t, duration) }
              )
            : null,
          work.ref.kind === 'tv' && detail.seasons !== null
            ? t('media.stream.seasons', { count: detail.seasons })
            : null,
          work.ref.kind === 'tv' && detail.episodes !== null
            ? t('media.stream.episodes', { count: detail.episodes })
            : null,
          detail.certification
            ? t('media.cinema.film.certification', { value: detail.certification })
            : null,
          ...detail.genres,
        ]
          .filter(Boolean)
          .join(' · ')}
      </p>
      <FilmRating film={work} />
      <StreamOffers detail={detail} fresh={fresh} />
      <Synopsis work={work} country={country} ai={ai} />
      <WhyWatch work={{ work: work.ref, country }} enabled={ai} />
      <StreamMakers detail={detail} country={country} />
      {(['creators', 'directors', 'producers', 'cast'] as const).map(role =>
        detail[role].length ? (
          <section key={role} className="space-y-1">
            <h3 className="text-sm font-semibold">
              {t(role === 'creators' ? 'media.stream.creators' : `media.cinema.film.${role}`)}
            </h3>
            <ul className="grid grid-cols-2 gap-2 text-sm">
              {detail[role].map((person, index) => (
                <li className="min-w-0 break-words" key={`${person.name}:${index}`}>
                  {person.name}
                  {person.role ? (
                    <span className="block text-xs text-muted-foreground">{person.role}</span>
                  ) : null}
                </li>
              ))}
            </ul>
          </section>
        ) : null
      )}
    </>
  );
}

function Body({ work, country, ai }: { work: WorkPreview; country: string; ai: boolean }) {
  const { t } = useTranslation();
  const read = useStreamWorkDetail(work.ref, country);
  const detail = read.data;
  const shown = detail?.work ?? work;
  const title = shown.title ?? t('media.stream.detail_title');
  return (
    <>
      <MediaWorkHeading
        workKey={workKey(work.ref)}
        title={title}
        originalTitle={shown.original_title}
        posterUrl={shown.poster_url}
        backdropUrl={detail?.work.backdrop_url}
      />
      <div className={MEDIA_SHEET_BODY}>
        <div className="flex flex-wrap items-center gap-2 [&>*]:flex-1 sm:[&>*]:flex-none">
          <WorkWatchToggle work={{ ref: work.ref, title }} shape="labelled" />
          {detail?.trailer ? <MediaTrailerButton trailer={detail.trailer} /> : null}
        </div>
        {read.loading ? <Skeleton className="h-24" /> : null}
        {read.error ? (
          <InfoBox variant="error" role="status" className="space-y-2 text-sm">
            <p>{t('media.stream.states.error')}</p>
            <RetryButton busy={read.refreshing} onRetry={() => void read.refetch()}>
              {t('media.cinema.states.retry')}
            </RetryButton>
          </InfoBox>
        ) : null}
        {detail ? <Facts detail={detail} country={country} ai={ai} fresh={read.fresh} /> : null}
        <ExternalLinkText href={`https://www.themoviedb.org/${work.ref.kind}/${work.ref.tmdb_id}`}>
          {t('media.stream.on_tmdb')}
        </ExternalLinkText>
      </div>
    </>
  );
}

export function StreamWorkDialog({
  work,
  country,
  onClose,
  ai = false,
}: {
  work: WorkPreview | null;
  country: string;
  onClose: () => void;
  ai?: boolean;
}) {
  const origin = useRef<HTMLElement | null>(null);
  return (
    <Dialog
      open={work !== null}
      onOpenChange={open => {
        if (!open) onClose();
      }}
    >
      <DialogContent
        className={MEDIA_SHEET}
        onOpenAutoFocus={() => {
          origin.current =
            document.activeElement instanceof HTMLElement ? document.activeElement : null;
        }}
        onCloseAutoFocus={event => {
          if (origin.current?.isConnected) {
            event.preventDefault();
            origin.current.focus();
          }
        }}
      >
        {work ? (
          <Body key={`${country}:${workKey(work.ref)}`} work={work} country={country} ai={ai} />
        ) : null}
      </DialogContent>
    </Dialog>
  );
}
