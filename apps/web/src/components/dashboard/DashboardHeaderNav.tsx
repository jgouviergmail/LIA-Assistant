'use client';

/**
 * The header row's destinations from `dock`, 1184 px (complete-row proof, 2026-12-01; `lg`
 * since R01): the same entries the logo's menu writes out below it
 * (`offeredNavEntries`), drawn as ICONS ALONE at every width (owner,
 * 2026-10-31) — the label is the accessible name.
 *
 * A group (owner, 2026-11-20) is one icon of the row, in the slot every icon
 * takes, opening a menu of its members; it is tinted while one of its pages is
 * on screen, and the menu states which one.
 *
 * Under a mouse the row answers as a desktop dock does (owner, 2026-11-26): the
 * pointed icon is shown large with its title under it, its neighbours a little
 * less, and the wave follows the pointer (`useHeaderDock`). That title is the
 * sighted name of an icon, so no icon carries a browser tooltip, which would
 * double it a second later. An icon is three boxes with three jobs:
 *  - the link or button itself is the hit target and NEVER moves, so what
 *    stands under the pointer is what a click reaches; it answers over the
 *    whole height of the header, where the large icon is drawn;
 *  - the tile carries the hover, active and focus paint;
 *  - the glyph carries the illustration.
 * The wave transforms the last two alone, and neither transitions a transform:
 * the wave is written frame by frame and a transition would fight it.
 */

import Link from 'next/link';

import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import {
  destinationPath,
  HEADER_ICON_GAP,
  HEADER_ICON_SLOT,
  type DashboardNavEntry,
} from '@/lib/dashboard-nav';
import { DESTINATION_ICONS, NAV_GROUP_ICONS } from '@/lib/dashboard-nav-icons';
import type { LucideIcon } from '@/lib/icons';

import { NavGroupSection, type NavGroupEntry, type NavMenuLinking } from './NavMenuItems';
import { useHeaderDock } from './useHeaderDock';

/**
 * An icon of the row: its hit target, tinted when what it opens is on screen.
 * `muted-foreground` is the AA-proven de-emphasis token; an alpha of foreground
 * (/60) composites below 4.5:1 on the page background. The `after` box extends
 * the target over the header's height and half the gap on each side.
 */
function navIconClass(active: boolean): string {
  return `group/dock relative inline-flex shrink-0 items-center justify-center rounded-lg focus-visible:outline-none ${HEADER_ICON_SLOT} transition-colors hover:text-primary after:absolute after:-inset-x-0.5 after:-inset-y-3.5 after:content-[''] ${
    active ? 'text-primary' : 'text-muted-foreground'
  }`;
}

/** The tile behind the glyph: the hover wash, the active tint, the keyboard's ring. */
function navTileClass(active: boolean): string {
  return `pointer-events-none absolute inset-0 rounded-lg border transition-[background-color,border-color,box-shadow] duration-150 group-hover/dock:bg-primary/10 group-hover/dock:shadow-sm group-focus-visible/dock:ring-2 group-focus-visible/dock:ring-ring ${
    active ? 'border-primary/20 bg-primary/15 shadow-sm' : 'border-transparent'
  }`;
}

/** What an icon of the row draws inside its hit target. */
function NavIconArt({ icon: Icon, active }: { icon: LucideIcon; active: boolean }) {
  return (
    <>
      <span data-dock-tile="" className={navTileClass(active)} />
      <span data-dock-glyph="" className="pointer-events-none relative inline-flex">
        <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
      </span>
    </>
  );
}

/** The name of an entry of the row. */
function entryLabelKey(entry: DashboardNavEntry): string {
  return entry.kind === 'group' ? entry.group.labelKey : entry.destination.labelKey;
}

/** The identity of an entry of the row: its React key, and its word in the row's key. */
function entryKey(entry: DashboardNavEntry): string {
  return entry.kind === 'group' ? entry.group.id : entry.destination.segment || 'home';
}

export function DashboardHeaderNav({
  entries,
  ...linking
}: NavMenuLinking & { entries: readonly DashboardNavEntry[] }) {
  const { buildHref, translate, isActiveRoute, linkTo } = linking;
  const {
    rowRef,
    labelRef,
    active: pointedAt,
    setMenuOpen,
  } = useHeaderDock(entries.map(entryKey).join(' '));
  const pointed = pointedAt === null ? undefined : entries[pointedAt];
  return (
    <nav
      ref={rowRef}
      className={`relative hidden min-w-0 dock:flex items-center ${HEADER_ICON_GAP}`}
    >
      {entries.map(entry => {
        if (entry.kind === 'group') {
          return (
            <NavGroupMenu
              key={entryKey(entry)}
              entry={entry}
              onOpenChange={setMenuOpen}
              {...linking}
            />
          );
        }
        const { destination } = entry;
        const { segment, labelKey } = destination;
        const active = isActiveRoute(segment);
        return (
          <Link
            key={entryKey(entry)}
            href={buildHref(linkTo ? linkTo(destination) : destinationPath(segment))}
            className={navIconClass(active)}
            aria-current={active ? 'page' : undefined}
            aria-label={translate(labelKey)}
            data-dock-item=""
          >
            <NavIconArt icon={DESTINATION_ICONS[segment]} active={active} />
          </Link>
        );
      })}
      {/* The title of the pointed icon, on the surface every tip of the application
          wears (`ui/tooltip.tsx`). Decorative for assistive technology: the icon
          already carries this name. The wave alone places it (a `transform`,
          composed with the `translate` that centres it) and fades it. */}
      <span
        ref={labelRef}
        data-dock-label=""
        aria-hidden="true"
        className="pointer-events-none absolute left-0 top-full z-10 mt-5 -translate-x-1/2 whitespace-nowrap rounded-xl border border-border lia-overlay-surface lia-overlay-surface--compact px-3 py-1.5 text-xs font-medium text-popover-foreground opacity-0"
      >
        {pointed ? translate(entryLabelKey(pointed)) : null}
      </span>
    </nav>
  );
}

/** A group of the row: one icon, its members in a menu. */
function NavGroupMenu({
  entry,
  onOpenChange,
  ...linking
}: NavMenuLinking & { entry: NavGroupEntry; onOpenChange: (open: boolean) => void }) {
  const label = linking.translate(entry.group.labelKey);
  // The settings sections never tint the group: the Settings icon of the row
  // is the one that stands for a page of the settings.
  const active = entry.destinations.some(destination => linking.isActiveRoute(destination.segment));
  return (
    <DropdownMenu onOpenChange={onOpenChange}>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          className={navIconClass(active)}
          // The group holds the page on screen: said, not only tinted.
          aria-current={active ? 'true' : undefined}
          aria-label={label}
          data-dock-item=""
        >
          <NavIconArt icon={NAV_GROUP_ICONS[entry.group.id]} active={active} />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="min-w-48">
        <NavGroupSection entry={entry} {...linking} />
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
