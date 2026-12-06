'use client';

/**
 * « Why watch it? » in a work's dialog (owner request 2026-12-05: compiled, never the synopsis
 * again): why it is worth watching, what critics and viewers say of it and the anecdotes of its
 * making — each point beside its site and the site's own words —, who is behind the camera and
 * their other works on TMDB, and how to make the most of it. Written once for everyone who asks
 * about the same work in the same language, its cost said under it.
 *
 * The brief arrives in place of the button that asked for it and takes the keyboard there; a
 * refusal is said in the page's words, with a way to ask again only where another click may get
 * past it. Every word is drawn as text; a page of a site and TMDB open outside LIA.
 */

import { useId, useLayoutEffect, useRef, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { focusIsLost } from '@/hooks/useFocusKeeper';
import { MEDIA_AI_PATHS, useWhyWatch } from '@/hooks/useMediaAi';
import { languageOf } from '@/i18n/settings';
import { formatNumber } from '@/lib/format';
import {
  Clapperboard,
  Lightbulb,
  MessageSquareQuote,
  Sparkles,
  WandSparkles,
  type LucideIcon,
} from '@/lib/icons';
import { tmdbPersonUrl, tmdbWorkUrl } from '@/lib/media/links';
import { openableUrl } from '@/lib/web-address';
import type { MediaWorkRef, WhyCareer, WhyCited, WhyResponse, WhySource } from '@/types/media';
import { ExternalLinkText } from '../ExternalLinkText';
import { MediaAiCost } from './MediaAiCost';
import { MediaAiFailure } from './MediaAiFailure';

/** A part of the brief: its titled heading, then what it holds. */
function Part({
  icon: Icon,
  title,
  children,
}: {
  icon: LucideIcon;
  title: string;
  children: ReactNode;
}) {
  const heading = useId();
  return (
    <section aria-labelledby={heading} className="space-y-1.5">
      <h4 id={heading} className="flex items-center gap-2 text-sm font-semibold">
        <Icon className="h-4 w-4 text-primary" aria-hidden="true" />
        {title}
      </h4>
      {children}
    </section>
  );
}

/** A site's name, opening its page outside LIA only when a browser may open its address. */
function SourceName({ source }: { source: WhySource }) {
  const href = openableUrl(source.url);
  return href ? <ExternalLinkText href={href}>{source.site}</ExternalLinkText> : source.site;
}

/** Points of the specialised sites: what each says, its site, and the site's own words. */
function CitedPoints({
  points,
  sources,
}: {
  points: readonly WhyCited[];
  sources: ReadonlyMap<number, WhySource>;
}) {
  return (
    <ul className="space-y-2">
      {points.map((point, index) => {
        const source = sources.get(point.page);
        return (
          // Two points may cite the same words of one page: their place tells them apart.
          <li key={`${index}:${point.page}`} className="space-y-0.5 text-sm leading-relaxed">
            <p>{point.text}</p>
            <p className="text-xs text-muted-foreground">
              <q className="italic">{point.quote}</q>
              {source ? (
                <>
                  {' — '}
                  <SourceName source={source} />
                </>
              ) : null}
            </p>
          </li>
        );
      })}
    </ul>
  );
}

/** A maker's other works, as TMDB lists them, each opening TMDB's own page. */
function OtherWorks({ career }: { career: WhyCareer }) {
  const { t, i18n } = useTranslation();
  const lng = languageOf(i18n.language);
  const more = career.works_total - career.works.length;
  return (
    <div className="space-y-1">
      <p className="text-sm font-medium">
        <ExternalLinkText href={tmdbPersonUrl(career.tmdb_id)}>
          {t('media.ai.why.other_works', { name: career.name })}
        </ExternalLinkText>
      </p>
      {career.works.length > 0 ? (
        <ul className="flex flex-wrap gap-x-3 gap-y-1 text-sm">
          {career.works.map(work => (
            <li key={`${work.kind}:${work.tmdb_id}`}>
              <ExternalLinkText href={tmdbWorkUrl(work.kind, work.tmdb_id)}>
                {work.title}
              </ExternalLinkText>{' '}
              <span className="text-xs text-muted-foreground tabular-nums">
                {[
                  work.year ? String(work.year) : null,
                  work.kind === 'tv' ? t('media.ai.why.series') : null,
                  work.rating !== null
                    ? t('media.ai.why.rating', {
                        rating: formatNumber(Math.round(work.rating * 10) / 10, lng),
                      })
                    : null,
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      {more > 0 ? (
        <p className="text-xs text-muted-foreground">
          {t('media.ai.why.more_works', { count: more, total: formatNumber(more, lng) })}
        </p>
      ) : null}
    </div>
  );
}

function Brief({ answer, heading }: { answer: WhyResponse; heading: string }) {
  const { t } = useTranslation();
  const region = useRef<HTMLElement>(null);
  // In the commit that took the button out, before a dialog's focus trap — which gives a lost
  // focus to the dialog once the commit is over (measured in Chrome) — finds it on <body>.
  useLayoutEffect(() => {
    if (focusIsLost()) region.current?.focus({ preventScroll: true });
  }, []);
  const why = answer.answer;
  const sources = new Map((why.sources ?? []).map(source => [source.number, source]));
  const reception = why.reception ?? [];
  const anecdotes = why.anecdotes ?? [];
  const careers = why.careers ?? [];
  const tips = why.tips ?? [];
  const research = why.research;
  return (
    <section
      ref={region}
      tabIndex={-1}
      aria-labelledby={heading}
      className="space-y-3 rounded-lg border bg-background p-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <h3 id={heading} className="flex items-center gap-2 text-sm font-semibold">
        <Lightbulb className="h-4 w-4 text-primary" aria-hidden="true" />
        {t('media.ai.why.title')}
      </h3>
      <p className="text-sm leading-relaxed">{why.brief}</p>
      {reception.length > 0 ? (
        <Part icon={MessageSquareQuote} title={t('media.ai.why.reception')}>
          <CitedPoints points={reception} sources={sources} />
        </Part>
      ) : null}
      {anecdotes.length > 0 ? (
        <Part icon={Sparkles} title={t('media.ai.why.anecdotes')}>
          <CitedPoints points={anecdotes} sources={sources} />
        </Part>
      ) : null}
      {why.career || careers.length > 0 ? (
        <Part icon={Clapperboard} title={t('media.ai.why.behind_the_camera')}>
          {why.career ? <p className="text-sm leading-relaxed">{why.career}</p> : null}
          {careers.map(career => (
            <OtherWorks key={career.tmdb_id} career={career} />
          ))}
        </Part>
      ) : null}
      {tips.length > 0 ? (
        <Part icon={WandSparkles} title={t('media.ai.why.tips')}>
          <ul className="list-disc space-y-1 pl-5 text-sm leading-relaxed marker:text-primary">
            {tips.map((tip, index) => (
              <li key={index}>{tip}</li>
            ))}
          </ul>
        </Part>
      ) : null}
      {research && research !== 'used' ? (
        <p className="text-xs text-muted-foreground">{t(`media.ai.why.research_${research}`)}</p>
      ) : null}
      <MediaAiCost costed={answer} />
    </section>
  );
}

export function WhyWatch({ work, enabled = true }: { work: MediaWorkRef; enabled?: boolean }) {
  const { t } = useTranslation();
  const heading = useId();
  const why = useWhyWatch(work);
  // A failure is said below the button; the mutation's own catch keeps it out of the console.
  const ask = () => void why.mutate(MEDIA_AI_PATHS.why, work).catch(() => undefined);
  if (why.data) return <Brief answer={why.data} heading={heading} />;
  if (!enabled) return null;
  return (
    <div className="space-y-2">
      <Button variant="outline" size="sm" isLoading={why.loading} onClick={ask}>
        <Lightbulb className="h-4 w-4" aria-hidden="true" />
        {t('media.ai.why.ask')}
      </Button>
      {why.error ? <MediaAiFailure error={why.error} onRetry={ask} retrying={why.loading} /> : null}
    </div>
  );
}
