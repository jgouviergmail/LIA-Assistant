/**
 * The pages « Tools » holds beside its connector tools (owner, 2026-12-01).
 *
 * A connector tool is offered by what the account connected (`GET /workbench`). A section
 * is the person's own records in LIA, read and acted on by hand in the same place: its door
 * is its own capability, never a connector. The SMS come right after the mailbox in the row,
 * the reminders right after the tasks (owner, 2026-12-02).
 *
 * Pure: the rail and the shell read it.
 */
import { Bell, MessageSquareText, type LucideIcon } from '@/lib/icons';
import { smsAvailable } from '@/lib/sms/availability';

import { type SectionConfig, type WorkbenchSectionId } from './section-paths';
import { WORKBENCH_TOOLS } from './tools';
import type { WorkbenchToolAvailability, WorkbenchToolId } from './types';

// A section's address lives in `section-paths.ts`: a page that never draws the rail reaches
// it without this module's words.
export { remindersHref, sectionPath } from './section-paths';
export type { SectionConfig, WorkbenchSectionId } from './section-paths';

/** One section as the rail draws it. */
export interface WorkbenchSectionSpec {
  id: WorkbenchSectionId;
  icon: LucideIcon;
  /** i18n key of its name. */
  labelKey: string;
  /** The tool whose place in the row the section follows, whether or not that tool is offered. */
  after: WorkbenchToolId;
}

/** Every section, each with the tool it follows. */
export const WORKBENCH_SECTIONS: readonly WorkbenchSectionSpec[] = [
  { id: 'sms', icon: MessageSquareText, labelKey: 'navigation.sms', after: 'mail' },
  { id: 'reminders', icon: Bell, labelKey: 'reminders.settings.title', after: 'tasks' },
];

/** What decides each section's door: the capability the instance offers now. */
const DOORS: Readonly<Record<WorkbenchSectionId, (config: SectionConfig) => boolean>> = {
  sms: smsAvailable,
  // Reminders carry no switch of their own: they are offered wherever the configuration is known.
  reminders: config => Boolean(config),
};

/**
 * @param config - The app configuration, possibly not loaded (then nothing is offered).
 * @returns The sections this instance offers now, in declaration order.
 */
export function offeredSections(config: SectionConfig): readonly WorkbenchSectionSpec[] {
  return WORKBENCH_SECTIONS.filter(section => DOORS[section.id](config));
}

const SECTION_IDS: ReadonlySet<string> = new Set(WORKBENCH_SECTIONS.map(section => section.id));

function isSectionId(value: string): value is WorkbenchSectionId {
  return SECTION_IDS.has(value);
}

/**
 * The section a localized pathname shows (`/fr/dashboard/tools/sms`).
 *
 * @param pathname - The current pathname.
 * @returns The section, or null for a tool, the root or anything else.
 */
export function sectionOfPathname(pathname: string | null | undefined): WorkbenchSectionId | null {
  const match = /\/dashboard\/tools\/([a-z]+)(?:\/|$)/.exec(pathname ?? '');
  const candidate = match?.[1];
  return candidate !== undefined && isSectionId(candidate) ? candidate : null;
}

/** One pill of the rail's first group: a usable tool, or a section. */
export type RailEntry =
  | { kind: 'tool'; item: WorkbenchToolAvailability }
  | { kind: 'section'; section: WorkbenchSectionSpec };

/**
 * The rail's first group as it is drawn: the usable tools in rail order, each offered
 * section right after the place of the tool it follows.
 *
 * @param tools - The usable tools (`railGroups(...).tools`).
 * @param sections - The sections offered now.
 * @returns The pills, in display order.
 */
export function railEntries(
  tools: readonly WorkbenchToolAvailability[],
  sections: readonly WorkbenchSectionSpec[]
): RailEntry[] {
  return WORKBENCH_TOOLS.flatMap(spec => [
    ...tools
      .filter(item => item.tool === spec.id)
      .map((item): RailEntry => ({ kind: 'tool', item })),
    ...sections
      .filter(section => section.after === spec.id)
      .map((section): RailEntry => ({ kind: 'section', section })),
  ]);
}
