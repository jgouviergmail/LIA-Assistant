'use client';

/**
 * « Why watch it? » in a work's dialog: two or three sentences written from the facts the page
 * shows — a film's page, a broadcast's description and credits — once for everyone who asks
 * about the same work in the same language, its cost said under it.
 *
 * The brief arrives in place of the button that asked for it and takes the keyboard there; a
 * refusal is said in the page's words, with a way to ask again only where another click may get
 * past it.
 */

import { useId, useLayoutEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { focusIsLost } from '@/hooks/useFocusKeeper';
import { MEDIA_AI_PATHS, useWhyWatch } from '@/hooks/useMediaAi';
import { Lightbulb } from '@/lib/icons';
import type { MediaWorkRef, WhyResponse } from '@/types/media';
import { MediaAiCost } from './MediaAiCost';
import { MediaAiFailure } from './MediaAiFailure';

function Brief({ answer, heading }: { answer: WhyResponse; heading: string }) {
  const { t } = useTranslation();
  const region = useRef<HTMLElement>(null);
  // In the commit that took the button out, before a dialog's focus trap — which gives a lost
  // focus to the dialog once the commit is over (measured in Chrome) — finds it on <body>.
  useLayoutEffect(() => {
    if (focusIsLost()) region.current?.focus({ preventScroll: true });
  }, []);
  return (
    <section
      ref={region}
      tabIndex={-1}
      aria-labelledby={heading}
      className="space-y-1.5 rounded-lg border bg-background p-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <h3 id={heading} className="flex items-center gap-2 text-sm font-semibold">
        <Lightbulb className="h-4 w-4 text-primary" aria-hidden="true" />
        {t('media.ai.why.title')}
      </h3>
      <p className="text-sm leading-relaxed">{answer.answer.brief}</p>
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
