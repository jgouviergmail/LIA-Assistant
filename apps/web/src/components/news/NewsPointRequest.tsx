'use client';

/**
 * « A point on what I see »: LIA sums up the articles the page shows — a day, a subject, a
 * source, a search — in a few points (owner, 2026-12-01).
 *
 * The page's own filters choose what is read: no second selection. The act reads the
 * prepared previews of the first articles shown, up to its published number, never a body;
 * it is asked by a button, since it is paid, and its answer says how many articles it was
 * written from. The button and its panel are two pieces of one act, so that the button can
 * stand on the feed bar's line (`NewsBarSlot`) and the answer above the list.
 */

import { useId, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { useHandOnLeave } from '@/hooks/useHandOnLeave';
import type { NewsAssistAct } from '@/hooks/useNewsAssist';
import type { Language } from '@/i18n/settings';
import { Sparkles, X } from '@/lib/icons';
import { newsErrorKey } from '@/lib/news/errors';
import type { NewsContentRef, NewsItem } from '@/types/news';
import { NewsAssistOutcome } from './NewsAssistOutcome';

/** The fewest articles a point speaks of: one article is a summary's work. */
const POINT_MIN = 2;

/** The articles a point can read: those whose words are prepared, in the page's order. */
export function pointSelection(items: readonly NewsItem[], limit: number): NewsContentRef[] {
  return items
    .filter(item => item.translation === 'ready' && Boolean(item.title || item.preview))
    .slice(0, Math.max(0, limit))
    .map(item => item.ref);
}

export function NewsPointButton({
  act,
  refs,
  allowed,
}: {
  act: NewsAssistAct;
  refs: readonly NewsContentRef[];
  allowed: boolean;
}) {
  const { t } = useTranslation();
  const enough = refs.length >= POINT_MIN;
  const label = t('news.ai.point');
  // What the act reads is said on the button: the articles the page shows, never the
  // feed's day (that is « the essentials », written without being asked).
  const scope = t('news.ai.point_scope', { count: refs.length });
  return (
    <Button
      variant="outline"
      // Its mark alone, at every width (owner, 2026-12-02): it shares the search's line with
      // the filters. Named for a screen reader; what it reads is its title.
      size="icon"
      aria-label={label}
      isLoading={act.loading}
      // Refused in place, with its reason as a title: the button never leaves with the keyboard.
      aria-disabled={!allowed || !enough || undefined}
      title={!allowed ? t('news.ai.disabled') : !enough ? t('news.ai.point_too_few') : scope}
      onClick={() => {
        if (!allowed || !enough || act.loading) return;
        void act.ask({ action: 'digest', refs: [...refs], scope: 'preview' });
      }}
      className="shrink-0"
    >
      <Sparkles className="text-primary" aria-hidden="true" />
    </Button>
  );
}

interface PointPanelProps {
  act: NewsAssistAct;
  lng: Language;
  allowed: boolean;
}

/** The answer's panel, drawn only once a point was asked: nothing asked, nothing on the page. */
export function NewsPointPanel(props: PointPanelProps) {
  const { act } = props;
  if (!act.asked && !act.error && !act.storageFailed) return null;
  // Remounted when its « Close » appears (a refusal shown first has none).
  return <PointPanel key={act.asked ? 'asked' : 'refused'} {...props} />;
}

/**
 * Mounted with its « Close » and unmounted with it: a close pressed from the keyboard hands
 * the focus to what stands where the panel was, never to the page (`useHandOnLeave` reads
 * its control when it mounts).
 */
function PointPanel({ act, lng, allowed }: PointPanelProps) {
  const { t } = useTranslation();
  const heading = useId();
  const close = useRef<HTMLButtonElement>(null);
  useHandOnLeave(close);
  // How many articles the point was asked on: its title says its own perimeter.
  const read = act.asked?.intent.refs.length;
  return (
    <section
      aria-labelledby={heading}
      className="space-y-3 rounded-surface border bg-card p-3 shadow-[var(--lia-shadow-sm)] sm:p-4"
    >
      <div className="flex items-center justify-between gap-3">
        <h2 id={heading} className="flex min-w-0 items-center gap-2 text-base font-semibold">
          <Sparkles className="size-5 shrink-0 text-primary" aria-hidden="true" />
          <span className="min-w-0 truncate">
            {read === undefined
              ? t('news.ai.point_title')
              : t('news.ai.point_title_counted', { count: read })}
          </span>
        </h2>
        {act.asked ? (
          <Button
            ref={close}
            variant="ghost"
            size="icon"
            aria-label={t('news.ai.point_close')}
            title={t('news.ai.point_close')}
            onClick={act.clear}
            className="-my-1.5 shrink-0"
          >
            <X aria-hidden="true" />
          </Button>
        ) : null}
      </div>
      {act.storageFailed ? (
        <p role="alert" className="text-sm text-destructive">
          {t('news.reader.storage_failed')}
        </p>
      ) : null}
      {act.error ? (
        <p role="alert" className="text-sm text-destructive">
          {t(newsErrorKey(act.error))}
        </p>
      ) : null}
      <NewsAssistOutcome act={act} lng={lng} active allowed={allowed} />
    </section>
  );
}
