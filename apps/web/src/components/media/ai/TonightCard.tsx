'use client';

/**
 * « Tonight for me »: deterministic TV, cinema and cached Stream picks,
 * explained by one curator pass.
 *
 * The picks are chosen by rule on the server (the person's favourite channels, else the main
 * ones; a well-rated film first, then the guide's own order); a model only writes their
 * reasons, and the cost is said under them. A pick opens its own dialog in its tab. What
 * could not be read is said apart from what had nothing: a guide being prepared, a cinema TMDB
 * did not answer.
 *
 * The question is asked from a tab's AI corner (`TonightAsk`), beside the search in plain
 * words: folded, it takes no room on the first screen. The answer is shown above all tabs
 * (`TonightCard`) and takes the keyboard when it arrives (`useArrivalFocus`); its close
 * button, leaving with the keyboard, hands it on (`useHandOnLeave`).
 */

import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { focusInto } from '@/hooks/useFocusKeeper';
import { useHandOnLeave } from '@/hooks/useHandOnLeave';
import { useAuth } from '@/hooks/useAuth';
import { MEDIA_AI_PATHS, useTonightForMe } from '@/hooks/useMediaAi';
import { Clock, Film, Moon, Star, X } from '@/lib/icons';
import { languageOf } from '@/i18n/settings';
import { guideTime, ratingLabel, sameWallClock, zoneName } from '@/lib/media/format';
import type {
  CinemaFilm,
  TonightAnswer,
  TonightBroadcastPick,
  TonightFilmPick,
  TonightResponse,
} from '@/types/media';
import { GENRE_ICONS } from '../media-chrome';
import { MediaImage } from '../MediaImage';
import { StreamTonightBlock } from '../StreamTonightBlock';
import type { WorkRef } from '@/types/media-stream';
import { MediaAiCost } from './MediaAiCost';
import { MediaAiFailure } from './MediaAiFailure';

interface TonightCardProps {
  onOpenBroadcast: (pick: TonightBroadcastPick, zone: string | null) => void;
  onOpenFilm: (film: CinemaFilm) => void;
  onOpenWork?: (ref: WorkRef, country: string) => void;
}

/** What could not be read, or had nothing, said beside the picks. */
function notes(t: ReturnType<typeof useTranslation>['t'], answer: TonightAnswer): string[] {
  const said: string[] = [];
  if (answer.guide_state === 'preparing') said.push(t('media.ai.tonight.guide_preparing'));
  else if (answer.guide_state === 'unavailable') said.push(t('media.ai.tonight.guide_unavailable'));
  else if (answer.broadcasts.length === 0) said.push(t('media.ai.tonight.guide_over'));
  if (answer.cinema_state === 'unavailable') said.push(t('media.ai.tonight.cinema_unavailable'));
  else if (answer.cinema_state === 'empty') said.push(t('media.ai.tonight.cinema_empty'));
  return said;
}

/** A pick's picture: a thumbnail beside the words on a phone, the card's top from `sm`. */
const PICTURE = 'aspect-video w-28 shrink-0 self-start rounded-lg sm:w-full';

/**
 * One pick: its picture, what airs when, its title (the button that opens it) and its reason.
 * Below `sm` a compact row — a thumbnail beside its words — so the evening reads on one phone
 * screen; from `sm` a card, the picture above.
 */
function PickShell({
  picture,
  meta,
  title,
  reason,
  onOpen,
}: {
  picture: ReactNode;
  meta: ReactNode;
  title: string;
  reason: string | null;
  onOpen: () => void;
}) {
  return (
    <li className="flex min-w-0 gap-3 rounded-lg border bg-background p-3 sm:flex-col sm:gap-2">
      {picture}
      {/* Beside a phone's thumbnail the column is narrow: a long word breaks where its language
          allows, never past the pick. */}
      <div className="min-w-0 flex-1 space-y-1 break-words hyphens-auto sm:space-y-2">
        {meta}
        <h3 className="text-sm font-semibold leading-snug">
          <button
            type="button"
            onClick={onOpen}
            className="text-left transition-colors hover:text-primary focus-visible:rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            {title}
          </button>
        </h3>
        {reason ? <p className="text-sm leading-relaxed">{reason}</p> : null}
      </div>
    </li>
  );
}

function BroadcastPick({
  pick,
  zone,
  onOpen,
}: {
  pick: TonightBroadcastPick;
  zone: string | null;
  onOpen: () => void;
}) {
  const { t, i18n } = useTranslation();
  const lang = languageOf(i18n.language);
  const { broadcast, channel } = pick;
  return (
    <PickShell
      picture={
        <MediaImage
          src={broadcast.image_url ?? broadcast.film?.poster_url ?? null}
          icon={GENRE_ICONS[broadcast.genre]}
          className={PICTURE}
        />
      }
      meta={
        <p className="text-xs text-muted-foreground tabular-nums">
          {t('media.ai.tonight.airs', {
            channel: channel.name,
            time: guideTime(broadcast.start_at, lang, zone),
          })}
        </p>
      }
      title={broadcast.title}
      reason={pick.reason}
      onOpen={onOpen}
    />
  );
}

function FilmPick({ pick, onOpen }: { pick: TonightFilmPick; onOpen: () => void }) {
  const { t, i18n } = useTranslation();
  const lang = languageOf(i18n.language);
  const { film } = pick;
  return (
    <PickShell
      picture={
        <MediaImage src={film.backdrop_url ?? film.poster_url} icon={Film} className={PICTURE} />
      }
      meta={
        <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <span>{t('media.ai.tonight.at_cinema')}</span>
          {film.vote_average !== null ? (
            <span className="inline-flex items-center gap-1 tabular-nums">
              <Star className="h-3.5 w-3.5 fill-current text-primary" aria-hidden="true" />
              {ratingLabel(film.vote_average, lang)}
            </span>
          ) : null}
        </p>
      }
      title={film.title}
      reason={pick.reason}
      onOpen={onOpen}
    />
  );
}

/** Where the picks come from, and the guide's clock when it is not the reader's. */
function Provenance({ answer }: { answer: TonightAnswer }) {
  const { t, i18n } = useTranslation();
  const { user } = useAuth();
  const lang = languageOf(i18n.language);
  const at = new Date();
  const clock =
    answer.zone && !sameWallClock(answer.zone, user?.timezone ?? null, at)
      ? t('media.tv.zone', { zone: zoneName(answer.zone, lang, at) })
      : null;
  if (!answer.pool && !clock) return null;
  return (
    <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
      {answer.pool ? (
        <span>
          {t(
            answer.pool === 'favorites'
              ? 'media.ai.tonight.from_favorites'
              : 'media.ai.tonight.from_main'
          )}
        </span>
      ) : null}
      {clock ? (
        <span className="inline-flex items-center gap-1">
          <Clock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          {clock}
        </span>
      ) : null}
    </p>
  );
}

function Picks({
  response,
  onOpenBroadcast,
  onOpenFilm,
  onOpenWork,
}: { response: TonightResponse } & TonightCardProps) {
  const { t } = useTranslation();
  // The answer arrives above the tabs, away from the corner that asked for it: it comes
  // into view and takes the keyboard on its first pick, so that asking leads to the answer.
  const region = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const root = region.current;
    if (!root) return;
    root.scrollIntoView?.({ block: 'nearest' });
    focusInto(root);
  }, []);
  const { answer } = response;
  const said = notes(t, answer);
  const empty = answer.broadcasts.length === 0 && answer.film === null;
  return (
    <div ref={region} className="space-y-3">
      <Provenance answer={answer} />
      {empty && !answer.stream?.picks.length ? (
        <p className="text-sm">{t('media.ai.tonight.nothing')}</p>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {answer.broadcasts.map(pick => (
            <BroadcastPick
              key={`${pick.channel.source_id}|${pick.broadcast.start_at}`}
              pick={pick}
              zone={answer.zone}
              onOpen={() => onOpenBroadcast(pick, answer.zone)}
            />
          ))}
          {answer.film ? (
            <FilmPick
              pick={answer.film}
              onOpen={() => answer.film && onOpenFilm(answer.film.film)}
            />
          ) : null}
        </ul>
      )}
      {said.length > 0 ? (
        <ul className="space-y-0.5 text-xs text-muted-foreground">
          {said.map(note => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      ) : null}
      <StreamTonightBlock data={answer.stream} country={answer.country} onOpenWork={onOpenWork} />
      <MediaAiCost costed={response} />
    </div>
  );
}

/** Tonight's picks: asked once, kept while the page lives, shown until closed. */
export function useTonightPicks() {
  const tonight = useTonightForMe();
  const [closed, setClosed] = useState<string | null>(null);
  const shown = tonight.receipt !== null && tonight.receipt.request_id !== closed;
  const ask = async () => {
    setClosed(null);
    try {
      await tonight.mutate(MEDIA_AI_PATHS.tonight, {});
    } catch {
      // Said by the card (`tonight.error`).
    }
  };
  return { tonight, shown, ask, close: () => setClosed(tonight.receipt?.request_id ?? null) };
}

export type TonightPicks = ReturnType<typeof useTonightPicks>;

/** The question, in a tab's AI corner: what it will answer, and the button that asks. */
export function TonightAsk({ picks }: { picks: TonightPicks }) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
      <p className="text-sm text-muted-foreground">{t('media.ai.tonight.description')}</p>
      <Button
        isLoading={picks.tonight.loading}
        onClick={() => void picks.ask()}
        className="shrink-0"
      >
        <Moon aria-hidden="true" />
        {t('media.ai.tonight.ask')}
      </Button>
    </div>
  );
}

/** The answer's close button: leaving with the keyboard, it hands it on. */
function CloseAnswer({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const button = useRef<HTMLButtonElement>(null);
  useHandOnLeave(button);
  return (
    <Button
      ref={button}
      variant="ghost"
      size="icon"
      aria-label={t('media.ai.tonight.close')}
      onClick={onClose}
      className="-my-1.5 shrink-0"
    >
      <X aria-hidden="true" />
    </Button>
  );
}

interface TonightCardOwnProps extends TonightCardProps {
  picks: TonightPicks;
  enabled?: boolean;
}

/** An existing receipt remains readable when the capability to ask is switched off. */
export function TonightCard({
  picks,
  onOpenBroadcast,
  onOpenFilm,
  onOpenWork,
  enabled = true,
}: TonightCardOwnProps) {
  const { t } = useTranslation();
  const heading = useId();
  const { tonight } = picks;
  const answer = picks.shown ? tonight.data : null;
  if (!answer && !tonight.error) return null;
  return (
    <section
      aria-labelledby={heading}
      className="space-y-3 rounded-surface border bg-card p-3 sm:p-4"
    >
      <div className="flex items-center justify-between gap-3">
        <h2 id={heading} className="flex min-w-0 items-center gap-2 text-base font-semibold">
          <Moon className="h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
          <span className="min-w-0 truncate">{t('media.ai.tonight.title')}</span>
        </h2>
        {answer ? <CloseAnswer onClose={picks.close} /> : null}
      </div>
      {tonight.error && !answer ? (
        <MediaAiFailure
          error={tonight.error}
          onRetry={() => void picks.ask()}
          retrying={tonight.loading}
          canRetry={enabled}
        />
      ) : null}
      {answer ? (
        <Picks
          response={answer}
          onOpenBroadcast={onOpenBroadcast}
          onOpenFilm={onOpenFilm}
          onOpenWork={onOpenWork}
        />
      ) : null}
    </section>
  );
}
