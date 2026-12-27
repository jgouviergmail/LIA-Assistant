'use client';

/** A sentence of the guide, its references drawn as the doors they name. */

import Link from 'next/link';
import { Fragment } from 'react';

import type { Language } from '@/i18n/settings';
import { DESTINATION_ICONS } from '@/lib/dashboard-nav-icons';
import { SETTINGS_SECTION_ICONS } from '@/lib/settings-section-icons';
import { guidePageHref, guideSettingHref } from '@/lib/user-guide/links';
import type { GuideRichText, GuideSegment } from '@/lib/user-guide/references';

function Reference({ lng, segment }: { lng: Language; segment: Exclude<GuideSegment, string> }) {
  // A button of the interface: drawn as one, since there is nowhere to go to press it.
  if (segment.kind === 'label') {
    return (
      <span className="rounded-lg border border-border bg-muted px-1.5 py-0.5 font-medium text-foreground">
        {segment.label}
      </span>
    );
  }
  const Icon =
    segment.kind === 'page'
      ? DESTINATION_ICONS[segment.page]
      : SETTINGS_SECTION_ICONS[segment.setting];
  return (
    <Link
      href={
        segment.kind === 'page'
          ? guidePageHref(lng, segment.page)
          : guideSettingHref(lng, segment.setting)
      }
      prefetch={false}
      // Above a tile that is a link itself (`GuideFirstSteps`).
      className="relative z-10 rounded-sm font-medium text-primary underline decoration-primary/40 underline-offset-4 hover:decoration-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <Icon aria-hidden="true" className="mr-1 inline h-[1em] w-[1em] align-[-0.125em]" />
      {segment.label}
    </Link>
  );
}

export function GuideText({ lng, text }: { lng: Language; text: GuideRichText }) {
  return text.map((segment, index) =>
    typeof segment === 'string' ? (
      <Fragment key={index}>{segment}</Fragment>
    ) : (
      <Reference key={index} lng={lng} segment={segment} />
    )
  );
}
