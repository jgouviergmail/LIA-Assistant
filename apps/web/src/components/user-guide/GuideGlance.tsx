'use client';

/**
 * LIA at a glance: every page the header offers, in its own order and under its
 * own name and icon, with what it is for.
 *
 * Built from the header's table (`navEntries`): a page added, moved or closed
 * there is added, moved or closed here, without a word to change.
 */

import Link from 'next/link';

import type { Language } from '@/i18n/settings';
import { useTranslation } from '@/i18n/client';
import { DASHBOARD_DESTINATIONS, navEntries, type DashboardDestination } from '@/lib/dashboard-nav';
import { DESTINATION_ICONS, NAV_GROUP_ICONS } from '@/lib/dashboard-nav-icons';
import { guidePageHref } from '@/lib/user-guide/links';
import type { GuideOffer } from '@/lib/user-guide/offer';
import { guidePageName } from '@/lib/user-guide/references';
import type { GuideHomeView } from '@/lib/user-guide/view';

export interface GuideGlanceProps {
  lng: Language;
  pages: GuideHomeView['pages'];
  offer: GuideOffer;
}

export function GuideGlance({ lng, pages, offer }: GuideGlanceProps) {
  const { t } = useTranslation(lng);
  const entries = navEntries(
    DASHBOARD_DESTINATIONS.filter(destination => offer.page(destination.segment)),
    offer.setting
  );

  const door = ({ segment, labelKey }: DashboardDestination) => {
    const Icon = DESTINATION_ICONS[segment];
    return (
      <Link
        href={guidePageHref(lng, segment)}
        prefetch={false}
        className="flex gap-3 rounded-lg p-2 transition-colors hover:bg-accent/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
      >
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary/10">
          <Icon aria-hidden="true" className="h-5 w-5 text-primary" />
        </span>
        <span className="min-w-0">
          <span className="block font-semibold leading-snug">{t(labelKey)}</span>
          <span className="mt-0.5 block text-sm leading-relaxed text-muted-foreground">
            {pages[guidePageName(segment)]}
          </span>
        </span>
      </Link>
    );
  };

  return (
    <ul className="gap-8 rounded-surface border border-border bg-card p-4 sm:p-6 @2xl:columns-2 @5xl:columns-3 [&>li]:mb-3 [&>li]:break-inside-avoid">
      {entries.map(entry => {
        if (entry.kind === 'destination') {
          return <li key={entry.destination.segment}>{door(entry.destination)}</li>;
        }
        const GroupIcon = NAV_GROUP_ICONS[entry.group.id];
        return (
          <li key={entry.group.id} className="rounded-lg border border-border p-2">
            <p className="flex items-center gap-2 px-2 pb-1 pt-1.5 text-sm font-semibold text-primary">
              <GroupIcon aria-hidden="true" className="h-4 w-4 shrink-0" />
              {t(entry.group.labelKey)}
            </p>
            <ul>
              {entry.destinations.map(destination => (
                <li key={destination.segment}>{door(destination)}</li>
              ))}
            </ul>
          </li>
        );
      })}
    </ul>
  );
}
