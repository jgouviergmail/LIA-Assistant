'use client';

/**
 * A broadcast, whole: its picture, its channel and times, what it is about in
 * full, who made it and who is in it, and — for a film TMDB knows — its rating,
 * its page and its trailer.
 *
 * The list's own copy of the broadcast is shown at once; the whole one replaces
 * it when its read lands. A read that fails says so and offers to try again, the
 * list's copy staying in view. It can be set as a reminder or handed to the calendar
 * (`TvBroadcastActions`). With the section's AI, LIA says why it may be worth watching,
 * and a description its guide wrote in another language can be read in the person's.
 *
 * It is a sheet on a phone and a dialog from `sm` (`media-sheet.ts`), led by its picture
 * from edge to edge; a broadcast with no picture starts on its title.
 */

import { Fragment } from 'react';
import { useTranslation } from 'react-i18next';
import { Badge } from '@/components/ui/badge';
import { RetryButton } from '@/components/ui/retry-button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Skeleton } from '@/components/ui/skeleton';
import { useFilmDetail, useTvBroadcast, type BroadcastRef } from '@/hooks/useMedia';
import { ApiError } from '@/lib/api-client';
import { PlayCircle, RefreshCw, Star } from '@/lib/icons';
import { languageOf, type Language } from '@/i18n/settings';
import { formatDate } from '@/lib/format';
import { guideTime, minutesBetween, ratingLabel } from '@/lib/media/format';
import { tmdbFilmUrl } from '@/lib/media/links';
import {
  CREDIT_ROLES,
  type TvBroadcast,
  type TvBroadcastDetail,
  type TvFilmMatch,
} from '@/types/media';
import { TranslatableText } from './ai/TranslatableText';
import { WhyWatch } from './ai/WhyWatch';
import { ExternalLinkText } from './ExternalLinkText';
import { GENRE_ICONS, durationText } from './media-chrome';
import { MEDIA_SHEET, MEDIA_SHEET_BODY, MEDIA_SHEET_HERO } from './media-sheet';
import { MediaImage } from './MediaImage';
import { TvBroadcastActions } from './TvBroadcastActions';
import type { SeenBroadcast } from './open-request';
import type { BroadcastReminders } from './use-broadcast-reminders';
import { WorkMakers } from './WorkMakers';

interface TvBroadcastDialogProps {
  /**
   * The broadcast asked for, with a list's copy of it when the page holds one (an address names
   * a broadcast nothing showed yet: it is read whole first); `null` closes the dialog.
   */
  target: { ref: BroadcastRef; seen: SeenBroadcast | null } | null;
  zone: string | null;
  reminders: BroadcastReminders;
  /** Whether the section's AI is offered: « why watch it » and the translation then. */
  ai?: boolean;
  onClose: () => void;
}

/** The day and the hours of a broadcast: two parts, each read whole. */
/** One fact of the dialog's line. */
interface LinePart {
  text: string;
  /** Held on one line: an hour cut from its range, or a duration cut in two, reads as two facts. */
  whole?: 'hours' | 'duration';
}

function whenParts(broadcast: TvBroadcast, lang: Language, zone: string | null): LinePart[] {
  const day = formatDate(broadcast.start_at, lang, {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    ...(zone ? { timeZone: zone } : {}),
  });
  return [
    { text: day },
    {
      text: `${guideTime(broadcast.start_at, lang, zone)} – ${guideTime(broadcast.stop_at, lang, zone)}`,
      whole: 'hours',
    },
  ];
}

/**
 * The broadcast's facts, parted as the chat's card parts them (`.lia-broadcast__when`): a row
 * that wraps with a gap between two facts, never a « · » a wrapped line would leave at its end,
 * and never a margin that would shift a centred line. A long fact (a regional channel's name)
 * breaks inside; a fact held `whole` never does. The spaces between the facts are not drawn in
 * the row: they are what a screen reader hears between them.
 */
function PartedLine({ parts }: { parts: LinePart[] }) {
  return parts.map((part, index) => (
    <Fragment key={`${index}:${part.text}`}>
      {index > 0 ? ' ' : null}
      <span className={part.whole ? 'whitespace-nowrap' : undefined} data-part={part.whole}>
        {part.text}
      </span>
    </Fragment>
  ));
}

function Marks({ broadcast }: { broadcast: TvBroadcast }) {
  const { t } = useTranslation();
  const marks = [
    broadcast.is_new ? t('media.tv.broadcast.new') : null,
    broadcast.is_rerun ? t('media.tv.broadcast.rerun') : null,
    broadcast.has_subtitles ? t('media.tv.broadcast.subtitles') : null,
    broadcast.audio_described ? t('media.tv.broadcast.audio_described') : null,
    // « All audiences » is stored as the age 0: no restriction, so nothing to warn about.
    broadcast.age_rating !== null && broadcast.age_rating > 0
      ? t('media.tv.broadcast.age', { age: broadcast.age_rating })
      : null,
  ].filter((mark): mark is string => mark !== null);
  return (
    <div className="flex flex-wrap gap-1.5">
      <Badge variant="outline">{t(`media.tv.genres.${broadcast.genre}`)}</Badge>
      {marks.map(mark => (
        <Badge key={mark}>{mark}</Badge>
      ))}
    </div>
  );
}

function Credits({ credits }: { credits: TvBroadcastDetail['credits'] }) {
  const { t } = useTranslation();
  const roles = CREDIT_ROLES.filter(role => (credits[role]?.length ?? 0) > 0);
  if (roles.length === 0) return null;
  return (
    <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 text-sm">
      {roles.map(role => (
        <div key={role} className="contents">
          <dt className="text-muted-foreground">{t(`media.tv.credits.${role}`)}</dt>
          <dd>{credits[role]?.join(', ')}</dd>
        </div>
      ))}
    </dl>
  );
}

function FilmBlock({ film }: { film: TvFilmMatch }) {
  const { t, i18n } = useTranslation();
  const lang = languageOf(i18n.language);
  const detail = useFilmDetail(film.tmdb_id);
  // Only an answer to THIS film: the previous one stays in `data` while the next is read.
  const answer = detail.loading || detail.error ? undefined : detail.data;
  const trailer = answer?.film.tmdb_id === film.tmdb_id ? answer.trailer : null;
  return (
    <div className="flex gap-3 rounded-lg border bg-background p-3">
      <MediaImage
        src={film.poster_url}
        icon={GENRE_ICONS.movie}
        className="aspect-[2/3] w-16 shrink-0 rounded-lg"
      />
      <div className="min-w-0 space-y-1.5 text-sm">
        {film.vote_average !== null ? (
          <p className="flex items-center gap-1.5">
            <Star className="h-4 w-4 fill-current text-primary" aria-hidden="true" />
            {t('media.tv.broadcast.film_rating', { rating: ratingLabel(film.vote_average, lang) })}
          </p>
        ) : null}
        <p>
          <ExternalLinkText href={tmdbFilmUrl(film.tmdb_id)}>
            {t('media.film_on_tmdb')}
          </ExternalLinkText>
        </p>
        {trailer ? (
          <p>
            <ExternalLinkText href={trailer.url} opensIn={t('media.cinema.film.opens_youtube')}>
              <PlayCircle className="h-4 w-4" aria-hidden="true" />
              {t(
                trailer.kind === 'Teaser' ? 'media.cinema.film.teaser' : 'media.cinema.film.trailer'
              )}
            </ExternalLinkText>
          </p>
        ) : null}
      </div>
    </div>
  );
}

/** The read's answer when it answers THIS broadcast (the previous one lingers in `data`). */
function answerFor(
  detail: ReturnType<typeof useTvBroadcast>,
  ref: BroadcastRef
): TvBroadcastDetail | undefined {
  const answer = detail.loading || detail.error ? undefined : detail.data;
  // Several channels start a broadcast at the same minute: the channel names it too.
  return answer &&
    answer.channel.source_id === ref.channel &&
    Date.parse(answer.broadcast.start_at) === Date.parse(ref.start)
    ? answer
    : undefined;
}

/** What the broadcast is about: the whole description once read, the list's copy before. */
function About({
  description,
  answer,
  target,
  detail,
  ai,
}: {
  description: string | null;
  answer: TvBroadcastDetail | undefined;
  target: NonNullable<TvBroadcastDialogProps['target']>;
  detail: ReturnType<typeof useTvBroadcast>;
  ai: boolean;
}) {
  if (description) {
    return (
      <TranslatableText
        text={description}
        // The guide's language is known once the whole broadcast is read.
        language={answer?.description ? answer.language : null}
        work={target.ref}
        ai={ai}
      />
    );
  }
  return detail.loading ? (
    <div className="space-y-2" aria-hidden="true">
      <Skeleton className="h-4 w-full" />
      <Skeleton className="h-4 w-5/6" />
    </div>
  ) : null;
}

/**
 * A broadcast an address names, before its read answers: its title waits; a broadcast the
 * guide no longer holds says so (a re-timed or a removed one), any other failure offers a
 * read again.
 */
function Pending({ detail }: { detail: ReturnType<typeof useTvBroadcast> }) {
  const { t } = useTranslation();
  const gone = detail.error instanceof ApiError && detail.error.status === 404;
  const title = gone
    ? t('media.tv.broadcast.gone')
    : detail.error
      ? t('media.tv.states.error_title')
      : t('media.tv.broadcast.loading');
  return (
    <div className={MEDIA_SHEET_BODY}>
      <DialogHeader className="text-left">
        <DialogTitle>{title}</DialogTitle>
      </DialogHeader>
      {detail.error ? (
        gone ? null : (
          <RetryButton
            size="sm"
            busy={detail.loading || detail.refreshing}
            onRetry={() => void detail.refetch()}
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            {t('media.tv.states.retry')}
          </RetryButton>
        )
      ) : (
        <div className="space-y-3" aria-hidden="true">
          <Skeleton className="h-4 w-2/3" />
          <Skeleton className="aspect-video w-full rounded-lg" />
        </div>
      )}
    </div>
  );
}

/** The whole broadcast could not be read: said, with a way to read it again. */
function DetailFailure({ detail }: { detail: ReturnType<typeof useTvBroadcast> }) {
  const { t } = useTranslation();
  if (!detail.error) return null;
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3 text-sm">
      <span>{t('media.tv.states.error_title')}</span>
      <RetryButton
        size="sm"
        busy={detail.loading || detail.refreshing}
        onRetry={() => void detail.refetch()}
      >
        <RefreshCw className="h-4 w-4" aria-hidden="true" />
        {t('media.tv.states.retry')}
      </RetryButton>
    </div>
  );
}

function Body({
  target,
  zone,
  reminders,
  detail,
  ai,
}: {
  target: NonNullable<TvBroadcastDialogProps['target']>;
  zone: string | null;
  reminders: BroadcastReminders;
  detail: ReturnType<typeof useTvBroadcast>;
  ai: boolean;
}) {
  const { t, i18n } = useTranslation();
  const lang = languageOf(i18n.language);
  const answer = answerFor(detail, target.ref);
  const seen = answer
    ? { preview: answer.broadcast, channelName: answer.channel.name }
    : target.seen;
  if (!seen) return <Pending detail={detail} />;
  const whole = seen.preview;
  const channelName = seen.channelName;
  const description = answer ? (answer.description ?? whole.synopsis) : whole.synopsis;
  const picture = whole.image_url ?? whole.film?.poster_url ?? null;
  return (
    <>
      {/* The picture leads, from edge to edge; the close control floats on it. A broadcast
          with none starts on its title, which then leaves the control its room. */}
      {picture ? (
        <MediaImage
          src={picture}
          icon={GENRE_ICONS[whole.genre]}
          variant="hero"
          eager
          className={MEDIA_SHEET_HERO}
        />
      ) : null}
      <div className={MEDIA_SHEET_BODY}>
        <DialogHeader className={picture ? 'pr-0 text-left' : 'text-left'}>
          <DialogTitle className="text-xl leading-snug">{whole.title}</DialogTitle>
          {/* The card's rhythm: 12 px between two facts, 2 px between two lines. */}
          <DialogDescription className="flex flex-wrap justify-start gap-x-3 gap-y-0.5">
            <PartedLine
              parts={[
                { text: channelName },
                ...whenParts(whole, lang, zone),
                {
                  text: durationText(t, minutesBetween(whole.start_at, whole.stop_at)),
                  whole: 'duration',
                },
              ]}
            />
          </DialogDescription>
        </DialogHeader>
        <Marks broadcast={whole} />
        <TvBroadcastActions
          broadcast={whole}
          channelName={channelName}
          description={description}
          guideZone={zone}
          lead={reminders.lead}
          nowMs={reminders.nowMs}
          personZone={reminders.zone}
          remindedAt={reminders.remindedAt(target.ref)}
          busy={reminders.busy(target.ref)}
          onRemind={() => void reminders.remind(target.ref, whole, channelName)}
        />
        {whole.subtitle ? <p className="text-sm font-medium">{whole.subtitle}</p> : null}
        <About description={description} answer={answer} target={target} detail={detail} ai={ai} />
        <DetailFailure detail={detail} />
        <WhyWatch work={target.ref} enabled={ai} />
        {/* A film the guide matched to TMDB names its directors there; a series, a documentary
            or a film the guide could not match names none by id (ADR-401 amendment 2026-12-17). */}
        {whole.film ? (
          <WorkMakers
            work={{ kind: 'movie', tmdb_id: whole.film.tmdb_id }}
            country={null}
            role="director"
            count={1}
          />
        ) : null}
        {answer ? <Credits credits={answer.credits} /> : null}
        {whole.film ? <FilmBlock film={whole.film} /> : null}
      </div>
    </>
  );
}

export function TvBroadcastDialog({
  target,
  zone,
  reminders,
  ai = false,
  onClose,
}: TvBroadcastDialogProps) {
  const detail = useTvBroadcast(target?.ref ?? null);
  // Nothing of the broadcast is held yet: the waiting dialog has a title and nothing to describe.
  const waiting = target !== null && !target.seen && answerFor(detail, target.ref) === undefined;
  return (
    <Dialog open={target !== null} onOpenChange={open => (open ? undefined : onClose())}>
      <DialogContent
        className={MEDIA_SHEET}
        {...(waiting ? { 'aria-describedby': undefined } : {})}
      >
        {target ? (
          <Body
            // One broadcast's actions are its own: another one opened starts afresh.
            key={`${target.ref.channel}|${Date.parse(target.ref.start)}`}
            target={target}
            zone={zone}
            reminders={reminders}
            detail={detail}
            ai={ai}
          />
        ) : null}
      </DialogContent>
    </Dialog>
  );
}
