'use client';

import { useTranslation } from 'react-i18next';
import { ArrowLeft, ArrowUpRight } from '@/lib/icons';

import { useEffect, useState } from 'react';

import { Button } from '@/components/ui/button';
import { DEMO_LIMITS } from '@/components/landing/demo-access/demo-limits';
import { DemoCapabilityLists } from '@/components/showroom/DemoCapabilityLists';
import { type PublicDemoLink, readPublicDemoLink } from '@/lib/public-demo-link';
import { trackShowroomEvent } from '@/lib/product-telemetry';
import { buildLocalizedPath } from '@/utils/i18n-path-utils';
import type { Language } from '@/i18n/settings';

interface LiveDemoInvitationProps {
  lng: string;
}

/**
 * Invitation to the live demonstrator — limitations first, link last.
 *
 * The reading order is the design: a visitor must know what the instance is
 * (and is not) BEFORE reaching it. Putting the button after the list is not
 * decoration; it is the commitment being kept.
 *
 * It sits next to the guided missions rather than on a page of its own: the
 * guided experience remains the base, the live instance is the complement,
 * and the choice happens in one place.
 */
export function LiveDemoInvitation({ lng }: LiveDemoInvitationProps) {
  const { t } = useTranslation();
  const [data, setData] = useState<PublicDemoLink | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const controller = new AbortController();
    // The one cookie-less door to the demonstrator's state (`lib/public-demo-link.ts`).
    void readPublicDemoLink(controller.signal).then(payload => {
      if (controller.signal.aborted) return;
      setData(payload);
      setLoading(false);
    });
    return () => controller.abort();
  }, []);

  // Nothing while unknown: a block that appears late would push the guided
  // missions down under the reader's eyes.
  if (loading || !data?.enabled || !data.url) return null;

  // Order is the message (`DEMO_LIMITS`, shared with the demo page).
  const limits = DEMO_LIMITS;

  return (
    <section
      className="mx-auto w-full max-w-5xl rounded-xl border border-border bg-muted/20 p-5 sm:p-6"
      aria-labelledby="live-demo-invitation-title"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2
          id="live-demo-invitation-title"
          className="flex items-center gap-2 text-lg font-semibold"
        >
          <ArrowUpRight className="h-5 w-5 text-primary" aria-hidden="true" />
          {t('showroom.live_invitation.title')}
        </h2>
        {/* Same way out as the guided missions: a visitor who lands here and
            changes their mind must not have to use the browser's back button.
            A plain anchor, like its twin — a client-side push would carry the
            unhydrated null session onto the landing. */}
        <Button asChild type="button" variant="ghost" size="sm">
          <a
            href={buildLocalizedPath('/', lng as Language)}
            data-testid="live-invitation-back-home"
          >
            <ArrowLeft className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
            {t('showroom.back_home')}
          </a>
        </Button>
      </div>

      <p className="mt-2 text-sm text-muted-foreground">{t('showroom.live_invitation.intro')}</p>

      <ul className="mt-4 grid grid-cols-1 gap-2.5 sm:grid-cols-2 sm:gap-x-8">
        {limits.map(({ key, icon: Icon }) => (
          <li key={key} className="flex items-start gap-2.5 text-sm">
            <Icon className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
            <span>{t(`showroom.live_invitation.limits.${key}`)}</span>
          </li>
        ))}
      </ul>

      {/* What the instance offers and what it does not, read from the instance
          itself: the "reduced edition" line above says SOME features are off,
          this says WHICH — before the link, like every other limitation. */}
      <DemoCapabilityLists capabilities={data.capabilities} />

      <div className="mt-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <a
          href={buildLocalizedPath('/terms', lng as Language)}
          className="text-xs text-muted-foreground underline underline-offset-4 hover:text-foreground"
        >
          {t('showroom.live_invitation.terms_link')}
        </a>
        <Button asChild className="sm:w-auto">
          <a
            href={data.url}
            target="_blank"
            rel="noopener noreferrer"
            aria-label={t('showroom.live_invitation.cta')}
            // Fire-and-forget, credential-less (same contract as the mission
            // events): the funnel's upstream rung — without it, "0 signups"
            // on the instance cannot be told apart from "nobody clicked".
            onClick={() => trackShowroomEvent('demo_live_clicked')}
          >
            {t('showroom.live_invitation.cta')}
            <ArrowUpRight className="ml-1.5 h-4 w-4" aria-hidden="true" />
          </a>
        </Button>
      </div>
    </section>
  );
}
