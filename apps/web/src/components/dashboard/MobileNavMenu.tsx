'use client';

/**
 * The way out of a page, on a phone (A2).
 *
 * Below `lg` (raised from `md` by R01: five destinations clip in fr/de/es/it
 * between 768 and 1024 px) the header's `<nav>` is hidden and nothing once
 * replaced it: from the chat, a phone user could reach the dashboard through
 * the logo and NOTHING else — settings and help were unreachable without
 * typing a URL. The logo was already the only interactive landmark up there,
 * so it becomes the entry point rather than adding a burger that would cost
 * width the header does not have (measured: the trailing controls already
 * clip below 380 px).
 *
 * The logo therefore has two forms, mounted exclusively:
 *  - a LINK on `lg` and up, where the nav is visible — a menu would duplicate
 *    it and steal the plain "go home" gesture;
 *  - a BUTTON below `lg`, opening this menu, whose first item is that same
 *    "go home" destination so nothing is lost.
 *
 * Two elements rather than one element changing role: an element that is a link
 * at one width and a button at another cannot state its role to assistive
 * technology, and would hydrate differently from what the server rendered.
 *
 * ADR-259: the menu carries the header's ACTIONS after the destinations — on a
 * phone the header has no width for another control (measured: 26 px over at
 * 390 px), so « Record a meeting » / « Stop the recording » lives here, and the
 * trigger itself pulses red while a recording is live (`live`). ADR-324 added
 * the radio's « Start / Stop the radio » beside it: the actions are a list, in
 * the order the header shows its controls.
 *
 * A group of the row (owner, 2026-11-21; three rubrics since 2026-12-01:
 * « S'informer », « Documenter », « S'entraîner ») is ONE entry
 * here, at the place the row gives it, opening its members as a sub-menu: the
 * group exists so that the menu stays short. The sub-menu unfolds IN PLACE,
 * under its entry, never beside it: a side sub-menu has no room on a phone,
 * where this menu already holds the screen's left edge. It opens by itself
 * while one of its pages is on screen, so the current page is never folded away.
 */

import { useId, useState } from 'react';
import { ChevronDown, Menu, type LucideIcon } from '@/lib/icons';
import { MonochromeIcons } from '@/lib/icon-style-context';

import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { DASHBOARD_DESTINATIONS, navEntries, type DashboardNavEntry } from '@/lib/dashboard-nav';
import { NAV_GROUP_ICONS } from '@/lib/dashboard-nav-icons';
import { cn } from '@/lib/utils';

import {
  DestinationMenuLink,
  NavGroupMembers,
  type NavGroupEntry,
  type NavMenuLinking,
} from './NavMenuItems';

/** The whole table, every group with all its members: the menu with no instance to ask. */
const EVERY_ENTRY = navEntries(DASHBOARD_DESTINATIONS, () => true);

/** One action the menu offers after the destinations (already translated). */
export interface MobileNavAction {
  label: string;
  icon: LucideIcon;
  /** `destructive` carries red at rest — Stop, never Record. */
  tone?: 'default' | 'destructive';
  disabled?: boolean;
  onSelect: () => void;
}

export interface MobileNavMenuProps extends NavMenuLinking {
  /** Accessible name of the trigger, e.g. "Menu". */
  triggerLabel: string;
  /**
   * The row this instance offers (`offeredNavEntries`); defaults to the whole
   * table with every group member. The layout passes the same entries to the
   * desktop nav, and the same `linkTo`, so a link that carries the screen the
   * reader is leaving (`?from=`, `lib/back-origin.ts`) does so from here too.
   */
  entries?: readonly DashboardNavEntry[];
  /** The actions rendered after the destinations, behind one separator, in order. */
  actions?: readonly MobileNavAction[];
  /**
   * A live state the trigger must show: red, pulsing, and NAMED after the
   * state (`label` replaces `triggerLabel`) so a screen reader hears it too.
   */
  live?: { label: string };
}

export function MobileNavMenu({
  triggerLabel,
  entries = EVERY_ENTRY,
  actions = [],
  live,
  ...linking
}: MobileNavMenuProps) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          aria-label={live ? live.label : triggerLabel}
          // `h-11` (44 px), not the desktop logo's `h-10`: this is now a
          // CONTROL, and 40 px fails the touch-target floor the header
          // reachability spec enforces — it caught exactly that. The two forms
          // never show together, so the 4 px difference is invisible.
          className={cn(
            'flex h-11 w-12 gap-0.5 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br shadow-md transition-all hover:shadow-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2',
            live ? 'from-destructive to-destructive/80 animate-pulse' : 'from-primary to-primary/80'
          )}
        >
          <span
            className={cn(
              'text-sm font-bold',
              live ? 'text-destructive-foreground' : 'text-primary-foreground'
            )}
          >
            LIA
          </span>
          <MonochromeIcons>
            <Menu aria-hidden="true" className="h-3 w-3 text-primary-foreground" />
          </MonochromeIcons>
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="min-w-48">
        {entries.map(entry =>
          entry.kind === 'group' ? (
            <NavGroupSubmenu key={entry.group.id} entry={entry} {...linking} />
          ) : (
            <DestinationMenuLink
              key={entry.destination.segment || 'home'}
              destination={entry.destination}
              {...linking}
            />
          )
        )}
        {actions.length > 0 && <DropdownMenuSeparator />}
        {actions.map(action => {
          const ActionIcon = action.icon;
          return (
            <DropdownMenuItem
              key={action.label}
              disabled={action.disabled}
              onSelect={action.onSelect}
              className={cn(
                'cursor-pointer',
                action.tone === 'destructive' && 'text-destructive focus:text-destructive'
              )}
            >
              <ActionIcon className="mr-2 h-4 w-4 [&.app-icon]:size-[18px]" aria-hidden="true" />
              {action.label}
            </DropdownMenuItem>
          );
        })}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/**
 * A group as a sub-menu that unfolds in place: one entry naming the group, and
 * its members under it, set in on a line. Unfolding is not choosing, so the
 * entry keeps the menu open, and it says whether it is unfolded.
 */
function NavGroupSubmenu({ entry, ...linking }: NavMenuLinking & { entry: NavGroupEntry }) {
  const holdsCurrent = entry.destinations.some(destination =>
    linking.isActiveRoute(destination.segment)
  );
  // The menu's content mounts at each opening, so the fold starts over each
  // time: folded, unless the page on screen is one of the group's.
  const [open, setOpen] = useState(holdsCurrent);
  const membersId = useId();
  const label = linking.translate(entry.group.labelKey);
  const GroupIcon = NAV_GROUP_ICONS[entry.group.id];
  return (
    <>
      <DropdownMenuItem
        aria-expanded={open}
        aria-controls={open ? membersId : undefined}
        onSelect={event => {
          event.preventDefault();
          setOpen(current => !current);
        }}
        className={cn('cursor-pointer', holdsCurrent && 'font-medium text-primary')}
      >
        <GroupIcon className="mr-2 h-4 w-4 shrink-0 [&.app-icon]:size-[18px]" aria-hidden="true" />
        {label}
        <MonochromeIcons>
          <ChevronDown
            aria-hidden="true"
            className={cn('ml-auto h-4 w-4 transition-transform', open && 'rotate-180')}
          />
        </MonochromeIcons>
      </DropdownMenuItem>
      {open && (
        <DropdownMenuGroup id={membersId} aria-label={label} className="ml-4 border-l pl-1">
          <NavGroupMembers entry={entry} {...linking} />
        </DropdownMenuGroup>
      )}
    </>
  );
}
