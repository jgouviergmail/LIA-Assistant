/**
 * The map of the application, as the plan of the tour draws it.
 *
 * The map is the header's own row (`offeredNavEntries`), read in sections: the
 * pages that stand before the first group are the essentials, each group keeps
 * its name and shows its pages (never the settings sections the header lists
 * with them), and what stands after is the rest. Nothing is listed here: a page
 * the instance does not offer this account is not on the map because it is not
 * in the row.
 */
import type {
  DashboardDestination,
  DashboardNavEntry,
  DashboardNavGroupId,
} from '@/lib/dashboard-nav';
import { NAV_GROUP_ICONS } from '@/lib/dashboard-nav-icons';
import { Ellipsis, Star, type LucideIcon } from '@/lib/icons';

export interface PlanSection {
  id: 'essentials' | DashboardNavGroupId | 'more';
  /** The i18n key of its name. */
  labelKey: string;
  icon: LucideIcon;
  pages: readonly DashboardDestination[];
}

/**
 * @param entries - The header's row for this account (`offeredNavEntries`).
 * @returns The sections of the map, in the order they are read; none is empty.
 */
export function planSections(entries: readonly DashboardNavEntry[]): readonly PlanSection[] {
  const essentials: DashboardDestination[] = [];
  const more: DashboardDestination[] = [];
  const groups: PlanSection[] = [];
  let pastEssentials = false;
  for (const entry of entries) {
    if (entry.kind === 'group') {
      pastEssentials = true;
      groups.push({
        id: entry.group.id,
        labelKey: entry.group.labelKey,
        icon: NAV_GROUP_ICONS[entry.group.id],
        pages: entry.destinations,
      });
      continue;
    }
    // A group this instance offers one door of is that door, in the group's place: it is past
    // the essentials all the same, and goes with the rest.
    if (entry.destination.group) pastEssentials = true;
    (pastEssentials ? more : essentials).push(entry.destination);
  }
  const sections: PlanSection[] = [
    { id: 'essentials', labelKey: 'onboarding.plan.essentials', icon: Star, pages: essentials },
    ...groups,
    { id: 'more', labelKey: 'onboarding.plan.more', icon: Ellipsis, pages: more },
  ];
  return sections.filter(section => section.pages.length > 0);
}

/** Where a newcomer starts: the home page, the chat, the tools. */
const FIRST_PAGES: readonly DashboardDestination['segment'][] = ['', 'chat', 'tools'];

/**
 * @param sections - The sections of the map.
 * @returns The pages a newcomer starts with, those the map holds, in their order.
 */
export function firstPages(sections: readonly PlanSection[]): readonly DashboardDestination[] {
  const pages = sections.flatMap(section => section.pages);
  return FIRST_PAGES.flatMap(segment => pages.find(page => page.segment === segment) ?? []);
}
