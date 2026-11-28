'use client';

/**
 * The items of the dashboard's navigation menus, shared by both renderers: the
 * logo's menu below `lg` and a group's menu in the header row from `lg`.
 *
 * A group's members (owner, 2026-11-20) are its destinations first, then the
 * settings sections it declares, each wearing the title and the icon of its own
 * section (`NavGroupMembers`). In the row's own menu they stand under a heading
 * naming the group (`NavGroupSection`); in the logo's menu, in a sub-menu that
 * unfolds under the group's entry (`MobileNavMenu`).
 */

import Link from 'next/link';
import { useId } from 'react';

import {
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
} from '@/components/ui/dropdown-menu';
import {
  destinationPath,
  type DashboardDestination,
  type DashboardNavEntry,
} from '@/lib/dashboard-nav';
import { DESTINATION_ICONS, NAV_GROUP_ICONS } from '@/lib/dashboard-nav-icons';
import type { LucideIcon } from '@/lib/icons';
import { SETTINGS_SECTION_ICONS } from '@/lib/settings-section-icons';
import { SETTINGS_SEARCH_META } from '@/lib/settings-search';
import { settingsSectionRoute } from '@/lib/settings-sections';
import { cn } from '@/lib/utils';

/** A group entry of the header row. */
export type NavGroupEntry = Extract<DashboardNavEntry, { kind: 'group' }>;

/** What a menu needs to link a destination: the layout's own builders and predicate. */
export interface NavMenuLinking {
  /** Builds the localized href of a route (the layout's own builder). */
  buildHref: (route: string) => string;
  /** Translates a label key (the layout's `t`). */
  translate: (key: string) => string;
  /** The layout's active-route predicate — single source of truth (no copy). */
  isActiveRoute: (segment: string) => boolean;
  /**
   * Route of one destination, before localization (`?from=` included where the
   * destination draws a way back). Absent, a destination is linked plainly.
   */
  linkTo?: (destination: DashboardDestination) => string;
}

/** One link of a navigation menu. */
export function NavMenuLink({
  href,
  icon: Icon,
  label,
  current = false,
}: {
  href: string;
  icon: LucideIcon;
  label: string;
  /** The page this link leads to is the one on screen. */
  current?: boolean;
}) {
  return (
    <DropdownMenuItem asChild>
      <Link
        href={href}
        // `aria-current` states the active page; the tint alone would convey it
        // to sighted users only.
        aria-current={current ? 'page' : undefined}
        className={cn('w-full cursor-pointer', current && 'bg-primary/15 font-medium text-primary')}
      >
        <Icon className="mr-2 h-4 w-4 shrink-0 [&.app-icon]:size-[18px]" aria-hidden="true" />
        {label}
      </Link>
    </DropdownMenuItem>
  );
}

/** A destination of the table as a menu link. */
export function DestinationMenuLink({
  destination,
  buildHref,
  translate,
  isActiveRoute,
  linkTo,
}: NavMenuLinking & { destination: DashboardDestination }) {
  const { segment, labelKey } = destination;
  return (
    <NavMenuLink
      href={buildHref(linkTo ? linkTo(destination) : destinationPath(segment))}
      icon={DESTINATION_ICONS[segment]}
      label={translate(labelKey)}
      current={isActiveRoute(segment)}
    />
  );
}

/** A group's members as menu links: its destinations, then its settings sections. */
export function NavGroupMembers({ entry, ...linking }: NavMenuLinking & { entry: NavGroupEntry }) {
  return (
    <>
      {entry.destinations.map(destination => (
        <DestinationMenuLink key={destination.segment} destination={destination} {...linking} />
      ))}
      {entry.settingsSections.map(token => (
        <NavMenuLink
          key={token}
          href={linking.buildHref(settingsSectionRoute(token))}
          icon={SETTINGS_SECTION_ICONS[token]}
          label={linking.translate(SETTINGS_SEARCH_META[token].titleKey)}
        />
      ))}
    </>
  );
}

/** A group's heading and members, as a named group of the menu that holds them. */
export function NavGroupSection({ entry, ...linking }: NavMenuLinking & { entry: NavGroupEntry }) {
  const headingId = useId();
  const GroupIcon = NAV_GROUP_ICONS[entry.group.id];
  return (
    <DropdownMenuGroup aria-labelledby={headingId}>
      {/* A title always carries an icon, in the theme colour (owner rule 2026-08-05). */}
      <DropdownMenuLabel id={headingId} className="flex items-center gap-2">
        <GroupIcon className="h-4 w-4 shrink-0 text-primary" aria-hidden="true" />
        {linking.translate(entry.group.labelKey)}
      </DropdownMenuLabel>
      <NavGroupMembers entry={entry} {...linking} />
    </DropdownMenuGroup>
  );
}
