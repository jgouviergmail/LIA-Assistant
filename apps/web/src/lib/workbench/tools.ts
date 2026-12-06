/**
 * The rail's model (ADR-369): the six tools in their order, the two groups the
 * rail draws, the tool the section opens on, and the tool a URL names.
 *
 * Pure: the rail, the shell and the landing page read it.
 */
import {
  BookUser,
  CalendarDays,
  FolderOpen,
  Lightbulb,
  ListChecks,
  Mail,
  type LucideIcon,
} from '@/lib/icons';

import type { WorkbenchAvailability, WorkbenchToolAvailability, WorkbenchToolId } from './types';

/** One tool as the rail draws it. */
export interface WorkbenchToolSpec {
  id: WorkbenchToolId;
  icon: LucideIcon;
  /** i18n key of its name. */
  labelKey: string;
}

/** Every tool's icon — completeness enforced by the type: a new tool needs one. */
const ICONS: Readonly<Record<WorkbenchToolId, LucideIcon>> = {
  mail: Mail,
  calendar: CalendarDays,
  tasks: ListChecks,
  contacts: BookUser,
  files: FolderOpen,
  lights: Lightbulb,
};

/** Rail order (spec §13). */
const ORDER: readonly WorkbenchToolId[] = [
  'mail',
  'calendar',
  'tasks',
  'contacts',
  'files',
  'lights',
];

/**
 * @param id - A tool.
 * @returns Its spec.
 */
export function toolSpec(id: WorkbenchToolId): WorkbenchToolSpec {
  return { id, icon: ICONS[id], labelKey: `workbench.tools.${id}.label` };
}

/** The six tools, in rail order. */
export const WORKBENCH_TOOLS: readonly WorkbenchToolSpec[] = ORDER.map(toolSpec);

/** The section's root, before localization. */
export const WORKBENCH_ROOT = '/dashboard/tools';

/** The `lg` breakpoint: from here a list and its detail stand side by side. */
export const WORKBENCH_DESKTOP = '(min-width: 1024px)';

/** From here a detail stands beside what it came from, which stays whole (Tailwind `xl`). */
export const WORKBENCH_SIDE_BY_SIDE = '(min-width: 1280px)';

/** The `sm` breakpoint: below it a screen is read as a phone. */
export const WORKBENCH_BEYOND_PHONE = '(min-width: 640px)';

/**
 * Below `sm`: a phone. The complement of `WORKBENCH_BEYOND_PHONE`, asked where the phone draws a
 * shape of its own (a mail's row), so that a screen nobody measured (the server's first render,
 * a test) draws the common one.
 */
export const WORKBENCH_PHONE = '(max-width: 639.98px)';

/** A square button of a tool's header row, whichever tool draws it. */
export const WORKBENCH_HEADER_ICON = 'size-10 shrink-0';

/**
 * A header button that is a square until `xl`, its words beside its icon from there (« Refresh »):
 * the button's box; its words wear `WORKBENCH_HEADER_WORDS`.
 */
export const WORKBENCH_HEADER_WORDED_ICON = 'min-h-10 min-w-10 px-0 xl:px-3';

/** The words of a `WORKBENCH_HEADER_WORDED_ICON`: for the ear always, for the eye from `xl`. */
export const WORKBENCH_HEADER_WORDS = 'sr-only xl:not-sr-only';

/** The act a tool leads with: last on the header row, as tall as the buttons beside it. */
export const WORKBENCH_HEADER_PRIMARY = 'ml-auto min-h-10';

/**
 * The height a block standing above a tool's pane claims (the mailbox's inbox analysis),
 * published while it is shown: the pane gives it up, so the page still does not scroll.
 */
export const WORKBENCH_LEAD_HEIGHT_VAR = '--workbench-lead-h';

/**
 * How short a tool's pane may become under such a block (its usual floor otherwise): what
 * stands above the pane is the person's choice, and both stay on screen.
 */
export const WORKBENCH_PANE_FLOOR_VAR = '--workbench-pane-floor';

/**
 * The most a block standing above a tool's pane may take, from `lg`: half the room it shares
 * with the pane (the viewport less the header, the tools' row, the banners and the gap between
 * them), so it is never taller than the pane under it — shorter when it holds less (owner rule
 * 2026-11-24). Past it, what the block holds scrolls inside it.
 */
export const WORKBENCH_LEAD_MAX_HEIGHT =
  'lg:max-h-[calc((100dvh-14rem-var(--connector-banner-h,0px)-var(--meeting-banner-h,0px)-var(--radio-banner-h,0px)-0.5rem)/2)]';

/**
 * A tool's pane height from `lg`: the viewport less the header, the row of the
 * tools above it, which also holds the tool's actions, the banners and the block
 * a tool shows above its pane — so a list and its detail scroll inside the pane,
 * never the page. ONE value for every tool.
 */
export const WORKBENCH_PANE_HEIGHT =
  'lg:h-[calc(100dvh-14rem-var(--connector-banner-h,0px)-var(--meeting-banner-h,0px)-var(--radio-banner-h,0px)-var(--workbench-lead-h,0px))]';

/** How long a screen goes unread before coming back to it re-reads it. */
export const WORKBENCH_RETURN_REREAD_MIN_MS = 60_000;

const TOOL_IDS: ReadonlySet<string> = new Set(ORDER);

function isToolId(value: string): value is WorkbenchToolId {
  return TOOL_IDS.has(value);
}

/** The vendors of the connectors: a brand reads the same in every language. */
const VENDORS: readonly (readonly [string, string])[] = [
  ['google_', 'Google'],
  ['microsoft_', 'Microsoft'],
  ['apple_', 'Apple'],
  ['philips_', 'Philips Hue'],
];

/**
 * @param provider - The active connector of a tool.
 * @returns Whose service the tool works on; null for one this page does not know.
 */
export function providerVendor(provider: string | null): string | null {
  return VENDORS.find(([prefix]) => provider?.startsWith(prefix))?.[1] ?? null;
}

/**
 * @param id - A tool.
 * @returns Its route, before localization.
 */
export function toolPath(id: WorkbenchToolId): string {
  return `${WORKBENCH_ROOT}/${id}`;
}

/** The rail's two groups (D6): usable or broken tools, and the ones to connect. */
export interface RailGroups {
  /** Ready tools and tools to reconnect (with a warning), in rail order. */
  tools: WorkbenchToolAvailability[];
  /** Tools a provider can be connected for, in rail order. */
  toConnect: WorkbenchToolAvailability[];
}

/**
 * @param availability - What `GET /workbench` answered.
 * @returns The two groups; a tool the instance offers no provider for is in neither.
 */
export function railGroups(availability: WorkbenchAvailability): RailGroups {
  const ordered = WORKBENCH_TOOLS.flatMap(spec =>
    availability.tools.filter(item => item.tool === spec.id)
  );
  return {
    tools: ordered.filter(item => item.state === 'ready' || item.state === 'reconnect_required'),
    toConnect: ordered.filter(item => item.state === 'not_connected'),
  };
}

/**
 * The tool a desktop opens on: the first READY one in rail order.
 *
 * @param availability - What `GET /workbench` answered, if it has.
 * @returns The tool, or null when none is ready (the rail then names the exit).
 */
export function landingTool(
  availability: WorkbenchAvailability | null | undefined
): WorkbenchToolId | null {
  if (!availability) return null;
  return railGroups(availability).tools.find(item => item.state === 'ready')?.tool ?? null;
}

/**
 * The tool a localized pathname shows (`/fr/dashboard/tools/calendar`).
 *
 * @param pathname - The current pathname.
 * @returns The tool, or null for the section's root or anything else.
 */
export function toolOfPathname(pathname: string | null | undefined): WorkbenchToolId | null {
  const match = /\/dashboard\/tools\/([a-z]+)(?:\/|$)/.exec(pathname ?? '');
  const candidate = match?.[1];
  return candidate !== undefined && isToolId(candidate) ? candidate : null;
}
